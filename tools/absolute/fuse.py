"""ABSOLUTE fusion and quality arbitration.

views:   P* = Paddle block reading (content) + Paddle located lines (geometry, marks, figures)
arbiter: F  = for every question, independent readers must agree on characters (alnum), on mathematical structure
         (a multiset of structural tokens), on marks and on part labels before the question is auto-accepted.
         Native PDF: readers = TITAN glyph reading (T) and P*.  Scan / image: TITAN's OCR reading and P*;
         when TITAN has nothing, the two Paddle views (block, lines) are the only readers -> weaker evidence, recorded.
         Agreement is not proof: the accepted set's precision is measured, never assumed.
Output: bank JSON per document; each question carries status accepted|quarantine, reasons and the alternatives.
"""
import argparse, collections, glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from score_ab1 import canon, alnum_v2, full_v2  # noqa: E402

STRUCT = [r'\frac', r'\sqrt[', r'\sqrt', '^', '_', r'\int', r'\sum', r'\lim', r'\begin{matrix}', r'\begin{cases}', r'\\',
          r'\le', r'\ge', '<', '>', '=', '|', r'\infty', r'\cap', r'\cup', r'\to', r'\log', r'\sin', r'\cos', r'\Pr']


def struct(t):
    c = canon(t, False)
    c = c.replace('&lt;', '<').replace('&gt;', '>')
    c = re.sub(r'\\begin\{array\}\{[^{}]*\}.*?\\end\{array\}', ' ', c)  # tables are compared by alnum, not by markup
    out = collections.Counter()
    for tok in STRUCT:
        n = c.count(tok)
        if tok == r'\sqrt': n -= c.count(r'\sqrt[')
        if tok in ('<', '>'): n -= c.count(r'\le') * 0  # \le is its own token
        if n: out[tok] = n
    return out


def labels(q):
    return [(p.get('label') or '').strip('.() ').split('.')[0] for p in q.get('sub_parts') or []]


def load(d, sid):
    f = glob.glob(os.path.join(d, sid + '*.bank.json'))
    return json.load(open(f[0], encoding='utf-8')).get('questions') or [] if f else None


def by_num(qs):
    out = {}
    for q in qs or []: out.setdefault(str(q.get('question_number')), q)
    return out


def merge_views(block_qs, line_qs):
    """P*: content from the block reading, marks/part marks/figures from the located lines"""
    lb = by_num(line_qs); out = []
    for q in block_qs or []:
        q = json.loads(json.dumps(q)); l = lb.get(str(q['question_number']))
        q['views'] = {'block_alnum_equals_lines': bool(l) and alnum_v2(full_v2(q)) == alnum_v2(full_v2(l))}
        if l:
            if l.get('marks') is not None: q['marks'] = l['marks']
            lp = {lab: p for lab, p in zip(labels(l), l.get('sub_parts') or [])}
            for lab, p in zip(labels(q), q.get('sub_parts') or []):
                if lab in lp and lp[lab].get('marks') is not None: p['marks'] = lp[lab]['marks']
            if not q.get('figures') and l.get('figures'): q['figures'] = l['figures']
            if l.get('evidence'): q['evidence'] = l['evidence']  # per-line boxes from the located view
        out.append(q)
    for n, l in lb.items():
        if n not in {str(q['question_number']) for q in out}: out.append(dict(l, views={'lines_only': True}))
    return sorted(out, key=lambda q: int(q['question_number']) if str(q['question_number']).isdigit() else 999)


def agree(a, b):
    reasons = []
    if alnum_v2(full_v2(a)) != alnum_v2(full_v2(b)): reasons.append('characters differ')
    if struct(full_v2(a)) != struct(full_v2(b)): reasons.append('math structure differs')
    if a.get('marks') is None or a.get('marks') != b.get('marks'): reasons.append('marks differ or unknown')
    if labels(a) != labels(b): reasons.append('part labels differ')
    if bool(a.get('figures')) != bool(b.get('figures')): reasons.append('figure presence differs')
    return reasons


def text_layer_witness(pdf_path, q, dpi=200):
    """characters of the PDF text layer inside the question's evidence boxes versus the reading.
    Invented characters are never allowed; missing ones may only be the page furniture of a question
    (its number, 'Question', marks, part labels, 'continued')."""
    import unicodedata, pypdfium2 as pdfium
    if not q.get('evidence'): return ['no evidence boxes']
    pdf = pdfium.PdfDocument(pdf_path); s = 72 / dpi; layer = []
    for ev in q['evidence']:
        page = pdf[ev['page'] - 1]; tp = page.get_textpage(); H = page.get_height()
        for b in ev['boxes_px']:
            layer.append(tp.get_text_bounded(left=b[0] * s - 1, bottom=H - b[3] * s - 1, right=b[2] * s + 1, top=H - b[1] * s + 1))
    raw = unicodedata.normalize('NFKC', ' '.join(layer))
    if len(re.sub(r'\W', '', raw)) < 3: return ['no text layer']
    have = collections.Counter(alnum_v2(raw)); read = collections.Counter(alnum_v2(full_v2(q)))
    invented = read - have
    allowed = collections.Counter(alnum_v2('Question ' + str(q.get('question_number')) + ' continued marks mark ' + str(q.get('marks') or '') + ' '
                                        + ' '.join(f"{p.get('marks') or ''} " + (p.get('label') or '').replace('.', ' ') for p in q.get('sub_parts') or []) + ' i ii iii iv'))
    missing = (have - read) - allowed - allowed  # furniture may appear twice (header + continued header)
    out = []
    if invented: out.append('characters not on the page: ' + ''.join(sorted(invented.elements()))[:40])
    if missing: out.append('page characters not read: ' + ''.join(sorted(missing.elements()))[:40])
    return out


def self_check(q):
    """protocol section 8: reader-independent invariants. Only ever moves accepted -> quarantine; never edits text."""
    out = []
    parts = q.get('sub_parts') or []
    pm = [p.get('marks') for p in parts]
    if q.get('marks') is not None and parts and all(m is not None for m in pm):
        try:
            if sum(int(m) for m in pm) != int(q['marks']): out.append('self-check: part marks sum ≠ question marks')
        except (TypeError, ValueError):
            pass
    cells = []
    for line in full_v2(q).splitlines():
        c = line.split('|')
        if len(c) >= 3: cells += [x.strip() for x in c]
    if len(cells) >= 20 and sum(1 for x in cells if not x) >= 0.8 * len(cells): out.append('self-check: degenerate table')
    return out


def arbitrate(t_qs, p_qs, line_qs, scan, pdf_path=None, selfcheck=False):
    T, P, L = by_num(t_qs), by_num(p_qs), by_num(line_qs)
    out = []
    for n in sorted(set(T) | set(P), key=lambda x: int(x) if x.isdigit() else 999):
        t, p = T.get(n), P.get(n)
        cand = p or t
        q = json.loads(json.dumps(cand)); q['alternatives'] = {}
        layer = text_layer_witness(pdf_path, p) if (p and pdf_path and not scan) else None
        if t and p and not agree(t, p):
            reasons = []; witness = 'T-glyph' if not scan else 'T-ocr'
        elif p and layer is not None and not layer and L.get(n) and not [r for r in agree(p, L[n]) if r != 'characters differ']:
            # text layer conserves every character of P*, and P*'s two views agree on structure, marks, labels and figures
            reasons = []; witness = 'pdf text layer + P views'
        elif t and p:
            reasons = agree(t, p) + (['text layer: ' + '; '.join(layer)] if layer else []); witness = 'T' + ('-ocr' if scan else '-glyph')
            q['alternatives']['T'] = {'text': full_v2(t), 'marks': t.get('marks')}
        elif p and L.get(n):
            reasons = agree(p, L[n]); witness = 'P-lines (same model, weaker)'
            reasons = reasons + ['single model only']  # never auto-accept on one model's two views
        else:
            reasons, witness = ['only one reader'], None
        if '[unreadable]' in full_v2(q) or '无法识别' in full_v2(q): reasons.append('unreadable region')
        if selfcheck: reasons = reasons + self_check(q)
        q['status'] = 'accepted' if not reasons else 'quarantine'
        q['quality'] = {'witness': witness, 'reasons': reasons, 'candidate_from': 'P*' if p else 'T'}
        out.append(q)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--docs', required=True, help='json list [{id, scan}] or a manifest/scans json with docs[].sha')
    ap.add_argument('--T', required=True); ap.add_argument('--Pblock', required=True); ap.add_argument('--Plines', required=True)
    ap.add_argument('--out-pstar', required=True); ap.add_argument('--out-f', required=True)
    ap.add_argument('--selfcheck', action='store_true', help='protocol section 8 invariants S1/S2 (default off)')
    ap.add_argument('--seeds'); ap.add_argument('--bench', help='folder holding the documents (for the text-layer witness)')
    a = ap.parse_args()
    docs = json.load(open(a.docs, encoding='utf-8'))['docs']
    if a.seeds: docs = [d for d in docs if str(d.get('seed')) in a.seeds.split(',')]
    os.makedirs(a.out_pstar, exist_ok=True); os.makedirs(a.out_f, exist_ok=True)
    stat = collections.Counter()
    for d in docs:
        sid = d['sha'][:12]; scan = bool(d.get('source')) or d.get('scan', False)
        pstar = merge_views(load(a.Pblock, sid), load(a.Plines, sid))
        json.dump({'questions': pstar}, open(os.path.join(a.out_pstar, sid + '.bank.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        f = arbitrate(load(a.T, sid), pstar, load(a.Plines, sid), scan, os.path.join(a.bench, d['rel']) if a.bench else None, a.selfcheck)
        json.dump({'questions': f}, open(os.path.join(a.out_f, sid + '.bank.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        for q in f: stat[q['status']] += 1; [stat.update(['reason:' + r]) for r in q['quality']['reasons']]
    print(dict(stat))


if __name__ == '__main__':
    main()

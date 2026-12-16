"""ABSOLUTE AB1 scorer. Every dimension is scored per question; 'whole' = all pass.

Dimensions: located (question found by its number), formula (has), text (words), alnum (character conservation),
parts (labels + part words), marks, table (row cells in order), options (label -> its formula, in order),
figure (a figure on the truth page covering >= 95% of the true ink box, area <= 3x).
A missing document or question fails every dimension (no shrinking of the denominator).
Run with the vce-paddle venv (needs pypdfium2/numpy for the true figure ink boxes).
"""
import argparse, collections, glob, json, os, re, sys
import numpy as np, pypdfium2 as pdfium
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'hyperion'))
from score_bench import canon as hcanon, prose, alnum, full  # noqa: E402

DPI = 200
GREEK = r'alpha|beta|gamma|delta|theta|lambda|mu|pi|sigma|phi|omega'
SCORER = 'v2'  # protocol section 10: 'v3' also unbraces a single control word after ^ or _


def canon(t, delimiters=True):
    t = re.sub(r'\\begin\{[pbBvV]?matrix\}', r'\\begin{matrix}', t); t = re.sub(r'\\end\{[pbBvV]?matrix\}', r'\\end{matrix}', t)
    t = re.sub(r'\\(?:mid|vert|lvert|rvert)(?![A-Za-z])', '|', t)
    t = re.sub(r'\\mathbb\{R\}|\\R(?![A-Za-z])', 'R', t)
    t = re.sub(r'\\(?:operatorname|mathrm)\{Pr\}', r'\\Pr', t)
    t = re.sub(r'\\(?:mathbf|boldsymbol|bm|vec)\{([A-Za-z])\}', r'\1', t)
    t = t.replace('\\,', '').replace('\\!', '').replace('\\;', '')
    t = re.sub(r'\\mathrm\{d\}', 'd', t)
    t = re.sub(r'\\le(?:q|qslant)?(?![A-Za-z])', r'\\le ', t); t = re.sub(r'\\ge(?:q|qslant)?(?![A-Za-z])', r'\\ge ', t)
    t = re.sub(r'\.(?=\s*(?:\\\)|\$|\\\]|$))', '', t)  # trailing full stop inside a formula is punctuation
    t = hcanon(t, delimiters)
    if SCORER == 'v3':
        # ^{\pi} == ^\pi. Only a known single symbol: canon has already removed spaces, so ^{\pi x} reads ^{\pix} and
        # an arbitrary letter run would wrongly match (section 10.1); ^{\pi x}, ^{2\pi} keep their braces
        t = re.sub(r'(?<=[\^_])\{(\\(?:' + GREEK + r'|infty))\}', r'\1', t)
    return t



def alnum_v2(t):
    # v2 (dev seeds only, before held-out): Greek letters are content (\pi -> pi); an array column spec and \hline are layout
    t = re.sub(r'\\begin\{array\}\{[^{}]*\}', '', t).replace('\\hline', ' ')
    t = re.sub(r'\\(' + GREEK + r')(?![A-Za-z])', r' \1 ', t).replace('π', ' pi ')
    t = re.sub(r'\\text\{([^{}]*)\}', r' \1 ', t)
    return alnum(t)


def full_v2(q):
    # v2: nested labels (b.i, b.ii) carry the roman numerals that the page shows
    extra = [(p.get('label') or '').split('.')[-1] for p in q.get('sub_parts') or [] if '.' in (p.get('label') or '').strip('.')]
    return full(q) + ('\n' + ' '.join(extra) if extra else '')


def true_ink_boxes(bench, doc, scans):
    """figure ink boxes in page pixels at DPI (native) or in scan pixels (scan, via the recorded homography)"""
    src = doc.get('source') or doc['rel']
    base = next(d for d in json.load(open(os.path.join(bench, 'manifest.json'), encoding='utf-8'))['docs'] if d['rel'] == src)
    pdf = pdfium.PdfDocument(os.path.join(bench, src)); s = DPI / 72; out = []
    for f in base.get('figures_pt') or []:
        img = np.asarray(pdf[f['page']].render(scale=s).to_pil().convert('L'))
        x0, y0, x1, y1 = [int(v * s) for v in (f['x'], f['y'], f['x'] + f['w'], f['y'] + f['h'])]
        ys, xs = np.nonzero(img[y0:y1, x0:x1] < 200)
        box = [x0 + xs.min(), y0 + ys.min(), x0 + xs.max(), y0 + ys.max()]
        if doc.get('source'):
            H = np.array(doc['pages'][f['page']]['H_page_px_to_scan_px'])
            pts = [H @ np.array([x, y, 1.0]) for x in (box[0], box[2]) for y in (box[1], box[3])]
            pts = [(p[0] / p[2], p[1] / p[2]) for p in pts]
            box = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
        out.append({'page': f['page'], 'box': [float(v) for v in box], 'size': img.shape[::-1]})
    return out


def figure_ok(q, truth):
    for t in truth:
        W, H = t['size']; tb = t['box']; ta = (tb[2] - tb[0]) * (tb[3] - tb[1])
        for f in q.get('figures') or []:
            if f.get('page') != t['page'] + 1 or not f.get('box_2d'): continue  # v2: pages are 1-based (TITAN schema)
            y0, x0, y1, x1 = f['box_2d']; pb = [x0 * W / 1000, y0 * H / 1000, x1 * W / 1000, y1 * H / 1000]
            iw = max(0, min(pb[2], tb[2]) - max(pb[0], tb[0])); ih = max(0, min(pb[3], tb[3]) - max(pb[1], tb[1]))
            if iw * ih >= 0.95 * ta and (pb[2] - pb[0]) * (pb[3] - pb[1]) <= 3 * ta: return True
    return False


def check(q, c, truth_figs):
    res = {}
    if q is None:
        return {k: False for k in ('located', 'formula', 'text', 'alnum', 'parts', 'marks', 'table', 'options', 'figure')}
    t = full_v2(q); cn = canon(t, False); pr = prose(t)
    res['located'] = True
    res['formula'] = all(canon(h, False) in cn for h in c.get('has') or [])
    res['text'] = all(w in pr for w in c.get('words') or [])
    refs = [c['ref']] + ([c['ref_nofig']] if c.get('ref_nofig') else [])
    res['alnum'] = any(alnum_v2(t.replace(' | ', ' ')) == alnum(r) for r in refs)
    # v2: top-level labels only; nested sub-parts (b.i) belong to their parent
    parts = {}
    for p in q.get('sub_parts') or []:
        l = (p.get('label') or '').strip('.() ').split('.')[0]
        parts[l] = parts.get(l, '') + ' ' + (p.get('text') or '')
    labels = list(parts)
    res['parts'] = labels == c.get('parts', []) and all(w in prose(parts.get(l, '')) for l, w in (c.get('part') or {}).items())
    res['marks'] = q.get('marks') == c['marks']
    if c.get('table'):
        flat = canon(t, False)
        res['table'] = all(re.search('.*?'.join(re.escape(canon(cell, False)) for cell in row), flat) is not None for row in c['table'])
    else:
        res['table'] = True
    if c.get('options'):
        ok, pos = True, 0
        for L, f in c['options']:
            m = re.search(re.escape(L) + r'[.)]', t[pos:])
            if not m: ok = False; break
            seg_end = re.search(r'(?m)^\s*[A-E][.)]', t[pos + m.end():])
            seg = t[pos + m.end(): pos + m.end() + (seg_end.start() if seg_end else len(t))]
            if canon(f, False) not in canon(seg, False): ok = False; break
            pos += m.end()
        res['options'] = ok
    else:
        res['options'] = True
    res['figure'] = figure_ok(q, truth_figs) if c.get('figure') else True
    return res


def load(run_dir, sha):
    f = glob.glob(os.path.join(run_dir, sha[:12] + '*.bank.json'))
    return json.load(open(f[0], encoding='utf-8')).get('questions') if f else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bench', required=True)
    ap.add_argument('--docs', default='manifest.json', help='manifest.json (native) or scans.json')
    ap.add_argument('--run', action='append', required=True)
    ap.add_argument('--seeds', help='comma list; default all')
    ap.add_argument('--out', required=True)
    ap.add_argument('--scorer', default='v2', choices=['v2', 'v3'])
    a = ap.parse_args(); global SCORER; SCORER = a.scorer
    docs = json.load(open(os.path.join(a.bench, a.docs), encoding='utf-8'))['docs']
    if a.seeds: docs = [d for d in docs if str(d['seed']) in a.seeds.split(',')]
    truths = {d['rel']: true_ink_boxes(a.bench, d, None) for d in docs}
    report = {'docs': a.docs, 'seeds': a.seeds, 'runs': {}}
    dims = ('located', 'formula', 'text', 'alnum', 'parts', 'marks', 'table', 'options', 'figure')
    for spec in a.run:
        label, run_dir = spec.split('=', 1)
        rows = []
        for d in docs:
            qs = load(run_dir, d['sha'])
            by = {}
            for q in qs or []: by.setdefault(str(q.get('question_number')), q)
            for c in d['checks']:
                r = check(by.get(c['number']), c, [t for t in truths[d['rel']]] if c.get('figure') else [])
                r.update(doc=d['rel'], style=d['style'], tag=c['tag'], number=c['number'], whole=all(r[k] for k in dims))
                rows.append(r)
        n = len(rows)
        summ = {k: f"{sum(r[k] for r in rows)}/{n}" for k in dims + ('whole',)}
        summ['by_style'] = {s: f"{sum(r['whole'] for r in g)}/{len(g)}" for s, g in sorted(group(rows, 'style').items())}
        summ['by_tag'] = {s: f"{sum(r['whole'] for r in g)}/{len(g)}" for s, g in sorted(group(rows, 'tag').items())}
        summ['rows'] = rows
        report['runs'][label] = summ
        print(label, 'whole', summ['whole'], '|', ' '.join(f'{k} {summ[k]}' for k in dims))
    json.dump(report, open(a.out, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)


def group(rows, key):
    g = collections.defaultdict(list)
    for r in rows: g[r[key]].append(r)
    return g


if __name__ == '__main__':
    main()

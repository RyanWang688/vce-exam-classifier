"""PA-C1: SRCA v6 conservation audit with the source view anchored to page-confirmed glyph identity.

Only the source side changes (see docs/eval/AEGIS_PAC1_PROTOCOL.md). Output side, alignment and flag rules are
SRCA v6's own (tools/corpus/srca.py audit_question / cmd_audit), run unchanged on rewritten records.

  python tools/decipher/pa_audit.py prepare --run-dir R --verified V --out O
      -> O/base (records copied unchanged) and O/pa (records with page-anchored source), both with R's renders
  python tools/corpus/srca.py audit --dir O/base ; python tools/corpus/srca.py audit --dir O/pa
  python tools/decipher/pa_audit.py compare --out O [--labels docs/eval/AEGIS_SET_G_LABELS.json]

R, V and O hold exam text: all must be outside the repository.
"""
import argparse
import bisect
import json
import os
import pickle
import shutil
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'corpus'))
import witness as W  # noqa: E402
from dump_outlines import CidAggregator, REPO, SPLIT  # noqa: E402
import srca  # noqa: E402
from pdfminer.layout import LTChar  # noqa: E402
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager  # noqa: E402
from pdfminer.pdfpage import PDFPage  # noqa: E402

TOL = 0.6


def occurrences(path):
    """{page_index: {font: sorted [(x0, top, cid)]}} from pdfminer, top measured from the page's upper edge."""
    rm = PDFResourceManager()
    dev = CidAggregator(rm, laparams=None)
    it = PDFPageInterpreter(rm, dev)
    occ = {}
    with open(path, 'rb') as fh:
        for pi, page in enumerate(PDFPage.get_pages(fh)):
            it.process_page(page)
            lt = dev.get_result()
            by = defaultdict(list)
            for o in lt:
                if isinstance(o, LTChar):
                    by[o.fontname].append((o.x0, lt.y1 - o.y1, getattr(o, 'cid', None)))
            occ[pi] = {f: sorted(v) for f, v in by.items()}
    return occ


def find(occ, page, font, x0, top):
    """(font, cid) of the pdfminer glyph at this position; any font when the SRCA record has no font name."""
    names = list(occ.get(page, {}))
    # SRCA records may hold the font name without its subset tag (ABCDEF+)
    fonts = [f for f in names if f == font or f.split('+', 1)[-1] == font] if font else names
    for f in fonts:
        lst = occ.get(page, {}).get(f)
        if not lst:
            continue
        i = bisect.bisect_left(lst, (x0 - TOL, -1e9, -1))
        while i < len(lst) and lst[i][0] <= x0 + TOL:
            if abs(lst[i][1] - top) <= TOL:
                return f, lst[i][2]
            i += 1
    return None


def cmd_prepare(a):
    for p in (a.run_dir, a.verified, a.out):
        if os.path.abspath(p).lower().startswith(REPO.lower()):
            sys.exit('all directories must be outside the repository')
    meta = {p['rel']: p for p in json.load(open(SPLIT, encoding='utf8'))['papers']}
    recs = json.load(open(os.path.join(a.run_dir, 'records.json'), encoding='utf8'))
    docs = W.load(a.verified)

    class V:
        verified = True
        lib_folds = [0, 1]
    W.setup_v(docs, V)
    lib = W.build_library(docs, {0, 1})
    vdoc = {d['rel']: d for d in docs}
    changes = defaultdict(list)
    stats = Counter()
    out = []
    by_rel = defaultdict(list)
    for r in recs:
        by_rel[r['rel']].append(r)
    for rel, rs in by_rel.items():
        m = meta.get(rel)
        d = vdoc.get(rel)
        if not m or m['set'] != 'dev' or d is None:
            stats['papers_without_verified_dump'] += 1
            out += rs
            continue
        occ = occurrences(os.path.join(REPO, 'tmp-fixtures', m['base'], rel))
        # SRCA pages are 1-based or 0-based: choose the offset that matches more source characters
        sample = [c for r in rs for c in (r['source'] or [])[:200] if not c.get('drawn')][:2000]
        off = max((1, 0), key=lambda o: sum(find(occ, c['page'] - o, c.get('font', ''), c['x0'], c['top']) is not None for c in sample))
        for r in rs:
            r = json.loads(json.dumps(r))
            for c in (r['source'] or []):
                if c.get('drawn') or 'x0' not in c:
                    continue
                stats['source_chars'] += 1
                hit = find(occ, c['page'] - off, c.get('font', ''), c['x0'], c['top'])
                if hit is None:
                    stats['unmatched'] += 1
                    continue
                font, cid = hit
                t = d['types'].get((font, cid))
                if t is None or not W.verified(t):
                    stats['not_page_confirmed'] += 1
                    continue
                stats['page_confirmed'] += 1
                got, why = W.rule_L(lib, t['key'], exclude_family=d['family'])
                if got is None or not got.strip():
                    continue
                new = srca.norm(got)
                if W.ink_lie(t):
                    kind = 'pa:ink'
                elif new != c['ch'] and not (c['ch'].isspace() or c['ch'] == ''):
                    kind = 'pa:rewrite'
                else:
                    continue
                changes[r['key']].append({'raw': c.get('raw'), 'old': c['ch'], 'new': new, 'kind': kind,
                                          'font': font, 'cid': cid, 'drawing': t['key']})
                stats[kind] += 1
                c['ch'] = new
            out.append(r)
    for sub, rs in (('base', recs), ('pa', out)):
        o = os.path.join(a.out, sub)
        os.makedirs(o, exist_ok=True)
        json.dump(rs, open(os.path.join(o, 'records.json'), 'w', encoding='utf8'), ensure_ascii=False)
        for f in ('render-in.json', 'render-out.json'):
            shutil.copyfile(os.path.join(a.run_dir, f), os.path.join(o, f))
    json.dump(changes, open(os.path.join(a.out, 'pa-changes.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=0)
    stats['questions_changed'] = len(changes)
    stats['papers_changed'] = len({k.split('|')[0] for k in changes})
    print(json.dumps(stats, ensure_ascii=False))


def label_key(key):
    p = key.split('|')
    return p[0], p[1], p[2]


def cmd_compare(a):
    A = {x['key']: x for x in json.load(open(os.path.join(a.out, 'base', 'audit.json'), encoding='utf8'))}
    B = {x['key']: x for x in json.load(open(os.path.join(a.out, 'pa', 'audit.json'), encoding='utf8'))}
    ch = json.load(open(os.path.join(a.out, 'pa-changes.json'), encoding='utf8'))
    trans = Counter()
    new_loss, gone_loss = [], []
    for k in A:
        sa, sb = A[k]['status'], B[k]['status']
        trans[(sa, sb)] += 1
        la = sa == 'measured' and A[k]['flags']['loss']
        lb = sb == 'measured' and B[k]['flags']['loss']
        if lb and not la:
            new_loss.append(k)
        if la and not lb:
            gone_loss.append(k)
    res = {'questions': len(A), 'status_transitions': {f'{x}->{y}': n for (x, y), n in trans.items()},
           'new_loss': len(new_loss), 'cleared_loss': len(gone_loss), 'questions_with_rewrites': len(ch),
           'new_loss_keys': new_loss, 'cleared_loss_keys': gone_loss}
    if a.labels:
        L = {}
        for l in json.load(open(a.labels, encoding='utf8'))['labels']:
            L[(l['rel'], l.get('section', ''), str(l['question']))] = l
        def flagged(x):
            return x['status'] == 'measured' and any(x['flags'].values())
        tab = Counter()
        for k in A:
            lk = label_key(k)
            if lk not in L:
                continue
            lab = L[lk]['label']
            tab[(lab, 'srca', flagged(A[k]))] += 1
            tab[(lab, 'pa', flagged(B[k]))] += 1
            if flagged(A[k]) != flagged(B[k]):
                res.setdefault('label_changes', []).append({'id': L[lk]['id'], 'label': lab, 'srca': flagged(A[k]), 'pa': flagged(B[k]),
                                                             'pa_status': B[k]['status'], 'pa_missing': B[k]['missing'][:20]})
        res['label_table'] = {f'{l}|{w}|{"flag" if f else "noflag"}': n for (l, w, f), n in sorted(tab.items())}
    print(json.dumps(res, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['prepare', 'compare'])
    ap.add_argument('--run-dir')
    ap.add_argument('--verified')
    ap.add_argument('--out', required=True)
    ap.add_argument('--labels')
    a = ap.parse_args()
    {'prepare': cmd_prepare, 'compare': cmd_compare}[a.cmd](a)


if __name__ == '__main__':
    main()

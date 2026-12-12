"""Witness sidecar for the TITAN engine: per paper, page-confirmed broken-text glyphs whose identity is accepted by
WITNESS-V + rule L (leave own family out) + rule X, keyed by glyph origin so index.html can find them without knowing
PDF object numbers.

  python tools/decipher/witness_sidecar.py --dump OBJKEY_DUMP --out tmp-fixtures/witness-sidecar [--rels list.json]

Writes <out>/<sha12>.json = {version, rel, pages: {page(1-based): {box: [x0,y0,x1,y1], glyphs: [[ox, oy, ch], ...]}}}.
Only glyph identities (single characters) and coordinates; still exam-derived, so <out> must be git-ignored
(tmp-fixtures/) or outside the repository. Only Dev papers are written.
"""
import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
import witness as W  # noqa: E402
from objkey import ObjAggregator  # noqa: E402
from dump_outlines import REPO, SPLIT  # noqa: E402
from pdfminer.layout import LTChar  # noqa: E402
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager  # noqa: E402
from pdfminer.pdfpage import PDFPage  # noqa: E402

VERSION = 'witness-sidecar/v1 (OBJKEY a4311dd + WITNESS-V + rule L LOO + rule X 01b554a)'
PER_PAGE_TYPE = 3   # occurrences per (type, page): the engine resolves by font + char code, one hit is enough


def accepted(lib, d):
    """{(fkey, cid): ch} for broken, page-confirmed types with a single-character accepted witness."""
    out = {}
    for k, t in d['types'].items():
        if not W.broken(t) or not W.usable(t):
            continue
        got, why = W.rule_L(lib, t['key'], exclude_family=d['family'])
        if got is None or W.self_conflict(t, got) or len(got) != 1 or not got.strip():
            continue
        out[k] = got
    return out


def sidecar(path, acc):
    rm = PDFResourceManager()
    dev = ObjAggregator(rm, laparams=None)
    it = PDFPageInterpreter(rm, dev)
    pages = {}
    with open(path, 'rb') as fh:
        for pi, page in enumerate(PDFPage.get_pages(fh)):
            it.process_page(page)
            ids = {id(v): k for k, v in rm._cached_fonts.items()}
            per = defaultdict(int)
            rows = []
            for o in dev.get_result():
                if not isinstance(o, LTChar):
                    continue
                k = ('%s#%s' % (o.fontname, ids.get(id(getattr(o, 'fobj', None)), '?')), getattr(o, 'cid', None))
                ch = acc.get(k)
                if ch is None or per[k] >= PER_PAGE_TYPE:
                    continue
                per[k] += 1
                rows.append([round(o.matrix[4], 2), round(o.matrix[5], 2), ch])
            if rows:
                pages[pi + 1] = {'box': [round(v, 2) for v in page.cropbox], 'glyphs': rows}
    return pages


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dump', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rels')
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    if out.lower().startswith(REPO.lower()) and not out.lower().startswith(os.path.join(REPO, 'tmp-fixtures').lower()):
        sys.exit('--out must be under tmp-fixtures/ or outside the repository')
    os.makedirs(out, exist_ok=True)
    meta = {p['rel']: p for p in json.load(open(SPLIT, encoding='utf8'))['papers']}
    docs = W.load(a.dump)

    class V:
        verified = True
        selfcheck = True
        lib_folds = [0, 1]
    W.setup_v(docs, V)
    lib = W.build_library(docs, {0, 1})
    want = set(json.load(open(a.rels, encoding='utf8'))) if a.rels else None
    n = written = glyphs = 0
    for d in docs:
        m = meta[d['rel']]
        if m['set'] != 'dev' or (want is not None and d['rel'] not in want):
            continue
        n += 1
        acc = accepted(lib, d)
        if not acc:
            continue
        pages = sidecar(os.path.join(REPO, 'tmp-fixtures', m['base'], d['rel']), acc)
        if not pages:
            continue
        json.dump({'version': VERSION, 'rel': d['rel'], 'types': len(acc), 'pages': pages},
                  open(os.path.join(out, m['sha'][:12] + '.json'), 'w', encoding='utf8'), ensure_ascii=False)
        written += 1
        glyphs += sum(len(p['glyphs']) for p in pages.values())
    print(json.dumps({'papers_considered': n, 'sidecars_written': written, 'glyph_rows': glyphs}))


if __name__ == '__main__':
    main()

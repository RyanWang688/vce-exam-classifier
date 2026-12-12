"""OBJKEY: glyph types keyed by PDF font *object*, not font name (docs/eval/AEGIS_OBJKEY_PROTOCOL.md).

Checkpoint 9 found that one font name can name several distinct font objects in a PDF (Identity-H + WinAnsi copies,
one subset per page under one tag), so (name, char code) is not a glyph identity. Here a type is
('<name>#<objid>', code). Drawing, render-back and witness rules are unchanged (outline.py, renderback.py, witness.py).

  python tools/decipher/objkey.py dump OUT_DIR [--workers 6]          per Dev PDF, like dump_verified.py
  python tools/decipher/objkey.py collisions --new OUT_DIR

OUT_DIR holds exam text: it must be outside the repository.
"""
import ctypes
import glob
import json
import os
import pickle
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed

import pypdfium2 as pdfium
import pypdfium2.raw as R
from pdfminer.layout import LTChar
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage

sys.path.insert(0, os.path.dirname(__file__))
import outline  # noqa: E402
import renderback  # noqa: E402
from dump_outlines import CidAggregator, REPO, SPLIT  # noqa: E402


class ObjAggregator(CidAggregator):
    def render_char(self, matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate):
        adv = super().render_char(matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate)
        self.cur_item._objs[-1].fobj = font
        return adv


def name_of(fkey):
    return fkey.rsplit('#', 1)[0]


def canonical_obj(pdf_path, wanted, samples):
    """outline.canonical with one PDFium font per pdfminer font object. wanted: {fkey: {cid}};
    samples: {fkey: [(page, cx, cy)]}. All locating samples must agree on one PDFium font."""
    todo = {f: sorted(c for c in cs if isinstance(c, int) and c >= 0) for f, cs in wanted.items()}
    todo = {f: c for f, c in todo.items() if c}
    by_page = defaultdict(list)
    for f in todo:
        for pg, cx, cy in samples.get(f, [])[:12]:
            by_page[pg].append((f, cx, cy))
    out = {}
    doc = pdfium.PdfDocument(pdf_path)
    pages = []
    try:
        hits = defaultdict(dict)      # fkey -> {ptr: font}
        only = defaultdict(dict)      # fkey -> {ptr: font} when the page has exactly one same-name font
        for i in sorted(by_page):
            if i >= len(doc):
                continue
            page = doc[i]
            pages.append(page)
            objs = []
            for o in outline._text_objects(page.raw, R.FPDFPage_CountObjects, R.FPDFPage_GetObject):
                font = R.FPDFTextObj_GetFont(o)
                if font:
                    objs.append((outline._name(font), font, outline._bounds(o)))
            for f, cx, cy in by_page[i]:
                nm = name_of(f)
                cand = [(fo, bb) for n, fo, bb in objs if n == nm or (n == outline._base(nm) and n != nm)]
                exact = [(fo, bb) for fo, bb in cand if outline._name(fo) == nm]
                cand = exact or cand
                for fo, bb in cand:
                    if bb and bb[0] - 0.5 <= cx <= bb[2] + 0.5 and bb[1] - 0.5 <= cy <= bb[3] + 0.5:
                        hits[f][ctypes.cast(fo, ctypes.c_void_p).value] = fo
                ids = {ctypes.cast(fo, ctypes.c_void_p).value: fo for fo, _ in cand}
                if len(ids) == 1:
                    only[f].update(ids)
        chosen = {}
        for f in todo:
            h = hits.get(f) or {}
            if len(h) == 1:
                chosen[f] = next(iter(h.items()))
            elif not h and len(only.get(f) or {}) == 1:
                chosen[f] = next(iter(only[f].items()))
        users = Counter(p for p, _ in chosen.values())
        for f, (ptr, font) in chosen.items():
            if users[ptr] > 1:      # two pdfminer objects on one PDFium font: location failed, judge neither
                continue
            for c, v in outline._draw(doc, font, todo[f]).items():
                out[(f, c)] = v
    finally:
        for p in reversed(pages):
            p.close()
        doc.close()
    return out


def one(p):
    f = os.path.join(REPO, 'tmp-fixtures', p['base'], p['rel'])
    types, samples, pos = {}, {}, {}
    try:
        rm = PDFResourceManager()
        dev = ObjAggregator(rm, laparams=None)
        it = PDFPageInterpreter(rm, dev)
        with open(f, 'rb') as fh:
            for pi, page in enumerate(PDFPage.get_pages(fh)):
                it.process_page(page)
                ids = {id(v): k for k, v in rm._cached_fonts.items()}
                for o in dev.get_result():
                    if not isinstance(o, LTChar):
                        continue
                    fk = '%s#%s' % (o.fontname, ids.get(id(getattr(o, 'fobj', None)), '?'))
                    k = (fk, getattr(o, 'cid', None))
                    t = types.setdefault(k, {'texts': Counter(), 'n': 0, 'pages': set()})
                    t['texts'][o.get_text()] += 1
                    t['n'] += 1
                    t['pages'].add(pi)
                    if k not in pos and o.upright and o.size >= 6 and o.x1 > o.x0:
                        pos[k] = (pi, o.x0, o.y0, o.x1, o.y1, o.size)
                    sm = samples.setdefault(fk, [])
                    if len(sm) < 40 and (not sm or sm[-1][0] != pi or len(sm) < 4):
                        sm.append((pi, (o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2))
        want = defaultdict(set)
        for (fk, cid) in types:
            want[fk].add(cid)
        res = renderback.check_types(f, want, samples, pos, canon=canonical_obj)
        for k, t in types.items():
            v = res.get(k)
            t['key'] = v['key'] if v else 'NOFONT'
            t['rb'] = v['rb'] if v else {'status': 'nofont'}
            t['pos'] = pos.get(k)
    except Exception as e:  # recorded, never hidden
        return p['rel'], None, repr(e)[:200]
    return p['rel'], types, None


def cmd_dump(out, workers):
    if os.path.abspath(out).lower().startswith(REPO.lower()):
        sys.exit('OUT_DIR must be outside the repository (it holds exam text)')
    os.makedirs(out, exist_ok=True)
    papers = [p for p in json.load(open(SPLIT, encoding='utf8'))['papers']
              if p['set'] == 'dev' and p['rel'].lower().endswith('.pdf')]
    done = 0
    with ProcessPoolExecutor(workers) as ex:
        futs = {ex.submit(one, p): p for p in papers}
        for fu in as_completed(futs):
            p = futs[fu]
            rel, types, err = fu.result()
            name = (p['base'] + '__' + rel).replace('/', '__').replace('\\', '__') + '.pkl'
            pickle.dump({'rel': rel, 'base': p['base'], 'types': types, 'error': err}, open(os.path.join(out, name), 'wb'))
            done += 1
            if done % 25 == 0 or err:
                print(done, '/', len(papers), rel if err else '', err or '', flush=True)
    print('done', done, flush=True)


def cmd_collisions(new):
    """D1: old (name, cid) types that split into several font objects, and those whose objects draw differently."""
    meta = {p['rel']: p for p in json.load(open(SPLIT, encoding='utf8'))['papers']}
    st = Counter()
    paps, fams = set(), set()
    for fn in sorted(glob.glob(os.path.join(new, '*.pkl'))):
        d = pickle.load(open(fn, 'rb'))
        if not d['types']:
            continue
        groups = defaultdict(list)
        for (fk, cid), t in d['types'].items():
            groups[(name_of(fk), cid)].append(t)
        for g in groups.values():
            st['name_types'] += 1
            if len(g) < 2:
                continue
            st['split_types'] += 1
            keys = {t['key'] for t in g if t['key'] not in ('NOFONT',)}
            texts = {t['texts'].most_common(1)[0][0] for t in g}
            if len(keys) > 1:
                st['split_with_different_drawings'] += 1
                st['split_with_different_drawings_occ'] += sum(t['n'] for t in g)
                paps.add(d['rel'])
                fams.add(meta[d['rel']]['family'])
            if len(texts) > 1:
                st['split_with_different_texts'] += 1
    print(json.dumps({**st, 'papers_with_drawing_collisions': len(paps), 'families_with_drawing_collisions': len(fams)}, indent=1))


def main():
    if sys.argv[1] == 'dump':
        cmd_dump(sys.argv[2], int(sys.argv[sys.argv.index('--workers') + 1]) if '--workers' in sys.argv else 6)
    elif sys.argv[1] == 'collisions':
        cmd_collisions(sys.argv[sys.argv.index('--new') + 1])


if __name__ == '__main__':
    main()

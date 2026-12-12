"""dump_outlines.py plus the render-back check (renderback.py) for one occurrence of every glyph type.

  python tools/decipher/dump_verified.py OUT_DIR [--workers 6]

Per Dev PDF: {(font, cid): {'texts', 'n', 'pages', 'key', 'pos', 'rb'}}. Exam text: OUT_DIR must be outside the repo.
"""
import json
import os
import pickle
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed

from pdfminer.layout import LTChar
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage

sys.path.insert(0, os.path.dirname(__file__))
from dump_outlines import CidAggregator, REPO, SPLIT  # noqa: E402
import renderback  # noqa: E402


def one(p):
    f = os.path.join(REPO, 'tmp-fixtures', p['base'], p['rel'])
    types, samples, pos = {}, {}, {}
    try:
        rm = PDFResourceManager()
        dev = CidAggregator(rm, laparams=None)
        it = PDFPageInterpreter(rm, dev)
        with open(f, 'rb') as fh:
            for pi, page in enumerate(PDFPage.get_pages(fh)):
                it.process_page(page)
                for o in dev.get_result():
                    if not isinstance(o, LTChar):
                        continue
                    k = (o.fontname, getattr(o, 'cid', None))
                    t = types.setdefault(k, {'texts': Counter(), 'n': 0, 'pages': set()})
                    t['texts'][o.get_text()] += 1
                    t['n'] += 1
                    t['pages'].add(pi)
                    if k not in pos and o.upright and o.size >= 6 and o.x1 > o.x0:
                        pos[k] = (pi, o.x0, o.y0, o.x1, o.y1, o.size)
                    sm = samples.setdefault(o.fontname, [])
                    if len(sm) < 40 and (not sm or sm[-1][0] != pi or len(sm) < 4):
                        sm.append((pi, (o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2))
        want = {}
        for (font, cid) in types:
            want.setdefault(font, set()).add(cid)
        res = renderback.check_types(f, want, samples, pos)
        for k, t in types.items():
            v = res.get(k)
            t['key'] = v['key'] if v else 'NOFONT'
            t['rb'] = v['rb'] if v else {'status': 'nofont'}
            t['pos'] = pos.get(k)
    except Exception as e:  # recorded, never hidden
        return p['rel'], None, repr(e)[:200]
    return p['rel'], types, None


def main():
    out = sys.argv[1]
    workers = int(sys.argv[sys.argv.index('--workers') + 1]) if '--workers' in sys.argv else 6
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


if __name__ == '__main__':
    main()

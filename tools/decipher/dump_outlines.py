"""Per Dev PDF: every (font, char code) with its text-layer strings, occurrence count and glyph-outline identity.

  python tools/decipher/dump_outlines.py OUT_DIR [--workers 6]

Writes OUT_DIR/<base>__<rel>.pkl = {'rel', 'types': {(font, cid): {'texts': Counter, 'n': int, 'pages': set,
'fine': key, 'coarse': key}}}. Text-layer strings are exam text: OUT_DIR must be outside the repository.
Only papers with set == 'dev' in split v4 are opened.
"""
import json
import os
import pickle
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTChar
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage

sys.path.insert(0, os.path.dirname(__file__))
from outline import canonical  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SPLIT = os.path.join(REPO, 'tools', 'corpus', 'split-2026-12-01-v4.json')


class CidAggregator(PDFPageAggregator):
    """pdfminer drops the char code after decoding; keep it on the LTChar."""

    def render_char(self, matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate):
        adv = super().render_char(matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate)
        self.cur_item._objs[-1].cid = cid
        return adv


def one(p):
    f = os.path.join(REPO, 'tmp-fixtures', p['base'], p['rel'])
    types = {}
    samples = {}
    try:
        rm = PDFResourceManager()
        dev = CidAggregator(rm, laparams=None)
        it = PDFPageInterpreter(rm, dev)
        with open(f, 'rb') as fh:
            for pi, page in enumerate(PDFPage.get_pages(fh)):
                it.process_page(page)
                stack = [dev.get_result()]
                while stack:
                    o = stack.pop()
                    if isinstance(o, LTChar):
                        t = types.setdefault((o.fontname, getattr(o, 'cid', None)), {'texts': Counter(), 'n': 0, 'pages': set()})
                        t['texts'][o.get_text()] += 1
                        t['n'] += 1
                        t['pages'].add(pi)
                        sm = samples.setdefault(o.fontname, [])
                        if len(sm) < 40 and (not sm or sm[-1][0] != pi or len(sm) < 4):
                            sm.append((pi, (o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2))
                    elif hasattr(o, '__iter__'):
                        stack.extend(o)
        want = {}
        for (font, cid) in types:
            want.setdefault(font, set()).add(cid)
        ol = canonical(f, want, samples)
        for k, t in types.items():
            v = ol.get(k); t["key"] = v["key"] if v else "NOFONT"; t["feat"] = v["feat"] if v else None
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

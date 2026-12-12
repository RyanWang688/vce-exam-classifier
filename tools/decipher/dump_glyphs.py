"""Dump per-glyph records (page, font, cid, mapped text, x0, x1, y0, y1, size, upright) for every Dev PDF of split v4.

  python tools/decipher/dump_glyphs.py OUT_DIR

One pickle per paper. The records contain exam text: OUT_DIR must be outside the repository.
Val, holdout and blind sets are never opened.
"""
import json, sys, os, pickle
from concurrent.futures import ProcessPoolExecutor, as_completed
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTChar, LAParams
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')).replace(os.sep, '/')
OUT = sys.argv[1]
def one(p):
    f = f"{REPO}/tmp-fixtures/{p['base']}/{p['rel']}"
    recs = []
    try:
        for pi, pg in enumerate(extract_pages(f, laparams=LAParams())):
            stack = [pg]
            while stack:
                o = stack.pop()
                if isinstance(o, LTChar):
                    recs.append((pi, o.fontname, getattr(o, 'cid', None), o.get_text(), round(o.x0, 2), round(o.x1, 2), round(o.y0, 2), round(o.y1, 2), round(o.size, 2), o.upright))
                elif hasattr(o, '__iter__'):
                    stack.extend(reversed(list(o)))
    except Exception as e:
        return p['rel'], None, repr(e)[:200]
    return p['rel'], recs, None
if __name__ == '__main__':
    s = json.load(open(f'{REPO}/tools/corpus/split-2026-12-01-v4.json', encoding='utf8'))
    papers = [p for p in s['papers'] if p['set'] == 'dev' and p['format'] == 'pdf']
    if os.path.abspath(OUT).lower().startswith(os.path.abspath(REPO).lower()):
        sys.exit('OUT_DIR must be outside the repository (it holds exam text)')
    os.makedirs(OUT, exist_ok=True)
    done = 0; errs = []
    with ProcessPoolExecutor(8) as ex:
        futs = {ex.submit(one, p): p for p in papers}
        for fu in as_completed(futs):
            rel, recs, err = fu.result()
            done += 1
            if err: errs.append((rel, err)); continue
            key = rel.replace('/', '__')
            with open(f'{OUT}/{key}.pkl', 'wb') as fh: pickle.dump({'rel': rel, 'base': futs[fu]['base'], 'publisher': futs[fu]['publisher'], 'recs': recs}, fh)
            if done % 50 == 0: print(done, flush=True)
    json.dump(errs, open(f'{OUT}/_errors.json', 'w'))
    print('done', done, 'errors', len(errs))

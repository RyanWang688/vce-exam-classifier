"""Charter 15.4: seeded page order per RV1-val scan; renders pages for blind adjudication (local evidence only)."""
import json, random, sys, os
import pypdfium2 as pdfium

SPLIT = r'D:\workshop\vce-evidence\omnivision-2026-12-17\rv1-split.json'
FILES = r'D:\workshop\vce-omni\rv1-files'
OUT = r'D:\workshop\vce-evidence\omnivision-2026-12-17\t2val\pages'


def order(sha, n):
    pages = list(range(2, n)) if n >= 3 else list(range(1, n + 1))  # 1-indexed pages 2 .. N-1; all pages if N < 3
    random.Random('t2val-2026-12-18:' + sha[:12]).shuffle(pages)
    return pages


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    sp = json.load(open(SPLIT, encoding='utf8'))
    scans = [d for d in sp['val'] if d['kind'] == 'scan']
    if sys.argv[1] == 'order':
        res = {}
        for d in scans:
            n = len(pdfium.PdfDocument(os.path.join(FILES, d['sha'] + '.pdf')))
            res[d['sha'][:12]] = order(d['sha'], n)
            print(d['sha'][:12], n, res[d['sha'][:12]][:6])
        json.dump(res, open(os.path.join(OUT, '..', 'page-order.json'), 'w'), indent=0)
    else:  # render sha12 page [page ...]
        sha = [d['sha'] for d in scans if d['sha'].startswith(sys.argv[2])][0]
        doc = pdfium.PdfDocument(os.path.join(FILES, sha + '.pdf'))
        for p in map(int, sys.argv[3:]):
            im = doc[p - 1].render(scale=float(os.environ.get('DPI', '120')) / 72, grayscale=True).to_pil()
            path = os.path.join(OUT, '%s-p%02d.png' % (sha[:12], p)); im.save(path); print(path, im.size)

"""OMNIVISION local re-recognition (candidate, default off; charter section 16).

For every region where readers A and B disagree (omni_fuse.py --emit-jobs), crop that region from the original page
at 200 dpi and read it with a third reader R that shares no model with A or B: Pix2Text (its own text detector and
recogniser, CnSTD/CnOCR, plus its own formula detector and recogniser). The read is written to <sha12>.local.json as
{region key: text}. omni_fuse.py then takes a region from the side R agrees with, and only if R agrees with exactly
one side; otherwise the question goes to review. R's own text never enters the output.

  python -X utf8 omni_local.py --split <split.json> --files <dir> --jobs <dir> --out <dir>
"""
import argparse, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netguard  # noqa: E402,F401

PAD = 6  # pixels at 200 dpi around the region


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', required=True)
    ap.add_argument('--files', required=True)
    ap.add_argument('--jobs', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--dpi', type=int, default=200)
    ap.add_argument('--device', default='auto')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    import pypdfium2 as pdfium
    from pix2text import Pix2Text
    import onnxruntime as ort
    dev = a.device if a.device != 'auto' else ('cuda' if 'CUDAExecutionProvider' in ort.get_available_providers() else 'cpu')
    p2t = Pix2Text.from_config(enable_formula=True, enable_table=False, device=dev)
    t0 = time.time(); n = 0
    for p in json.load(open(a.split, encoding='utf8'))['papers']:
        s = p['sha'][:12]
        jf = os.path.join(a.jobs, s + '.jobs.json')
        if not os.path.exists(jf):
            continue
        jobs = json.load(open(jf, encoding='utf8'))
        doc = pdfium.PdfDocument(open(os.path.join(a.files, p['rel']), 'rb').read())
        pages, out = {}, {}
        for j in jobs:
            if j['key'] in out:
                continue
            if j['page'] not in pages:
                pages[j['page']] = doc[j['page']].render(scale=a.dpi / 72).to_pil().convert('RGB')
            im = pages[j['page']]
            W, H = im.size
            x0, y0, x1, y1 = j['bbox']
            crop = im.crop((max(0, int(x0 * W) - PAD), max(0, int(y0 * H) - PAD), min(W, int(x1 * W) + PAD), min(H, int(y1 * H) + PAD)))
            try:
                out[j['key']] = str(p2t.recognize_text_formula(crop, return_text=True))
            except Exception as e:  # recorded: an unread region stays unresolved
                out[j['key']] = None
                print(s, j['key'], 'ERR', type(e).__name__, str(e)[:120], flush=True)
            n += 1
        out = {k: v for k, v in out.items() if v is not None}
        json.dump(out, open(os.path.join(a.out, s + '.local.json'), 'w', encoding='utf8'), ensure_ascii=False)
        print(s, 'regions', len(out), flush=True)
    print('done local', n, round(time.time() - t0, 1), 'blocked', netguard.BLOCKED)


if __name__ == '__main__':
    main()

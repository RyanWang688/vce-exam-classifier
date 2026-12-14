"""ABSOLUTE: make image-only 'scans' of benchmark PDFs with recorded, reproducible degradations.

Each page: render at 200 dpi grey, small rotation + perspective (homography recorded), gaussian blur, noise, JPEG.
The truth figure boxes are mapped through the same homography. Output: <name>-scan.pdf (no text layer) + scan.json.
Run with the vce-paddle venv python.
"""
import argparse, hashlib, io, json, os, random
import numpy as np, pypdfium2 as pdfium
from PIL import Image, ImageFilter

DPI = 200


def homography(src, dst):
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
    h = np.linalg.solve(np.array(A, float), np.array([c for p in dst for c in p], float))
    return np.append(h, 1).reshape(3, 3)


def degrade(img, rng):
    w, h = img.size
    ang = np.deg2rad(rng.uniform(-2.5, 2.5)); j = lambda: rng.uniform(-0.012, 0.012) * w
    cx, cy = w / 2, h / 2
    rot = lambda x, y: (cx + (x - cx) * np.cos(ang) - (y - cy) * np.sin(ang), cy + (x - cx) * np.sin(ang) + (y - cy) * np.cos(ang))
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    dst = [(lambda p: (p[0] + j(), p[1] + j()))(rot(*c)) for c in corners]
    H = homography(corners, dst)                      # page -> scan
    Hi = np.linalg.inv(H)                             # PIL wants scan -> page
    coeff = (Hi / Hi[2, 2]).flatten()[:8]
    out = img.transform((w, h), Image.PERSPECTIVE, tuple(coeff), Image.BICUBIC, fillcolor=255)
    blur = rng.uniform(0.5, 1.2); noise = rng.uniform(5, 12); q = rng.randint(45, 75)
    out = out.filter(ImageFilter.GaussianBlur(blur))
    a = np.asarray(out, np.float32) + np.random.default_rng(rng.randint(0, 2**31)).normal(0, noise, (h, w))
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    buf = io.BytesIO(); out.save(buf, 'JPEG', quality=q)
    return Image.open(io.BytesIO(buf.getvalue())), H, {'rotation_deg': float(np.rad2deg(ang)), 'blur': blur, 'noise': noise, 'jpeg': q}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--bench', required=True); a = ap.parse_args()
    man = json.load(open(os.path.join(a.bench, 'manifest.json'), encoding='utf-8'))
    scans = []
    for d in man['docs']:
        rng = random.Random('scan-' + d['sha'])
        pdf = pdfium.PdfDocument(os.path.join(a.bench, d['rel']))
        pages, meta = [], []
        for i in range(len(pdf)):
            img = pdf[i].render(scale=DPI / 72).to_pil().convert('L')
            out, H, m = degrade(img, rng); pages.append(out); m['H_page_px_to_scan_px'] = H.tolist(); meta.append(m)
        name = d['rel'][:-4] + '-scan.pdf'
        pages[0].save(os.path.join(a.bench, name), save_all=True, append_images=pages[1:], resolution=DPI)
        figs = []
        for f in d.get('figures_pt') or []:
            H = np.array(meta[f['page']]['H_page_px_to_scan_px']); s = DPI / 72
            pts = [(f['x'] + dx) * s for dx in (0, f['w'])]; ys = [(f['y'] + dy) * s for dy in (0, f['h'])]
            mapped = [H @ np.array([x, y, 1.0]) for x in pts for y in ys]
            mapped = [(p[0] / p[2], p[1] / p[2]) for p in mapped]
            figs.append({'page': f['page'], 'box_px': [min(p[0] for p in mapped), min(p[1] for p in mapped), max(p[0] for p in mapped), max(p[1] for p in mapped)]})
        sha = hashlib.sha256(open(os.path.join(a.bench, name), 'rb').read()).hexdigest()
        scans.append({'rel': name, 'source': d['rel'], 'seed': d['seed'], 'style': d['style'] + '-scan', 'sha': sha, 'dpi': DPI, 'pages': meta, 'figures_scan_px': figs, 'checks': d['checks']})
    json.dump({'bench': man['bench'] + ' scans', 'degrade_sha256': hashlib.sha256(open(__file__, 'rb').read()).hexdigest(), 'docs': scans},
              open(os.path.join(a.bench, 'scans.json'), 'w', encoding='utf-8'), indent=1)
    print(len(scans), 'scans')


if __name__ == '__main__':
    main()

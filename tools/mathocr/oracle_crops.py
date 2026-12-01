"""Cut oracle formula crops from whole pages (layer A of the scan benchmark). Local only; crops stay out of git.

Usage: python -I tools/mathocr/oracle_crops.py --gt tests/groundtruth/mathocr-scan-oracle-2026-12-02.json
           --out <dir> [--dpi 300] [--pad 4]
The reference file holds, per item, the source page and a box chosen by hand on a grid page rendered at
`box_dpi` (tools/mathocr/grid_page.py). The box is scaled to --dpi, padded, and the page is rendered at --dpi,
so the same reference produces the same crops. Each source paper's SHA-256 is checked against the reference.
"""
import argparse, hashlib, json, os
import pdfplumber

ap = argparse.ArgumentParser()
ap.add_argument("--gt", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--dpi", type=int, default=300)
ap.add_argument("--pad", type=int, default=4)
args = ap.parse_args()
gt = json.load(open(args.gt, encoding="utf-8"))
roots = gt["roots"]
os.makedirs(args.out, exist_ok=True)
by_page = {}
for item, src in gt["sources"].items():
    by_page.setdefault((src["paper"], src["page"]), []).append(item)
checked = {}
for (paper, page), items in sorted(by_page.items()):
    info = gt["papers"][paper]
    path = os.path.join(roots[info["base"]], paper)
    if paper not in checked:
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if sha != info["sha256"]:
            raise SystemExit(f"input changed: {paper} {sha} != {info['sha256']}")
        checked[paper] = sha
    with pdfplumber.open(path) as pdf:
        im = pdf.pages[page - 1].to_image(resolution=args.dpi).original.convert("RGB")
    k = args.dpi / gt["box_dpi"]
    for item in items:
        x0, y0, x1, y1 = gt["sources"][item]["box"]
        box = (max(0, round(x0 * k) - args.pad), max(0, round(y0 * k) - args.pad),
               min(im.width, round(x1 * k) + args.pad), min(im.height, round(y1 * k) + args.pad))
        im.crop(box).save(os.path.join(args.out, item + ".png"))
print(f"{sum(len(v) for v in by_page.values())} crops from {len(by_page)} pages, {len(checked)} papers checked")

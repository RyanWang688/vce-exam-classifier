"""Render the reference pages of a math-OCR benchmark to PNG (project Python, which has pdfplumber), so the isolated
model environment needs no PDF library. Checks each paper's SHA-256 against the reference. Local only; images stay out of git.

Usage: python -I tools/mathocr/render_pages.py --gt <reference json> --out <dir> [--dpi 300]
Writes <out>/<sha12>_p<page>_<dpi>.png and <out>/pages.json (file -> paper, page, dpi, size).
"""
import argparse, hashlib, json, os
import pdfplumber

ap = argparse.ArgumentParser()
ap.add_argument("--gt", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--dpi", type=int, default=300)
args = ap.parse_args()
gt = json.load(open(args.gt, encoding="utf-8"))
os.makedirs(args.out, exist_ok=True)
pages = sorted({(s["paper"], s["page"]) for s in gt["sources"].values()})
index = {}
for paper, page in pages:
    info = gt["papers"][paper]
    path = os.path.join(gt["roots"][info["base"]], paper)
    if hashlib.sha256(open(path, "rb").read()).hexdigest() != info["sha256"]:
        raise SystemExit(f"input changed: {paper}")
    name = f"{info['sha256'][:12]}_p{page}_{args.dpi}.png"
    with pdfplumber.open(path) as pdf:
        im = pdf.pages[page - 1].to_image(resolution=args.dpi).original.convert("RGB")
    im.save(os.path.join(args.out, name))
    index[name] = {"paper": paper, "page": page, "dpi": args.dpi, "size": list(im.size)}
json.dump(index, open(os.path.join(args.out, "pages.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(index), "pages")

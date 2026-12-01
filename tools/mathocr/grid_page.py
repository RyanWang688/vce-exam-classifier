"""Render a page with a labelled pixel grid (for choosing oracle formula crops on scans by hand). Local only.

Usage: python -I tools/mathocr/grid_page.py --pdf <file> --page N --dpi 150 --out page.png [--step 50]
Coordinates in the grid are pixels of the rendered page at --dpi; crops are later cut at the same dpi
(tools/mathocr/oracle_crops.py), so a box chosen on the grid is reproducible.
"""
import argparse
import pdfplumber
from PIL import ImageDraw

ap = argparse.ArgumentParser()
ap.add_argument("--pdf", required=True)
ap.add_argument("--page", type=int, required=True)
ap.add_argument("--dpi", type=int, default=150)
ap.add_argument("--step", type=int, default=50)
ap.add_argument("--out", required=True)
args = ap.parse_args()
with pdfplumber.open(args.pdf) as pdf:
    im = pdf.pages[args.page - 1].to_image(resolution=args.dpi).original.convert("RGB")
d = ImageDraw.Draw(im)
for x in range(0, im.width, args.step):
    d.line((x, 0, x, im.height), fill=(255, 180, 180) if x % (args.step * 2) else (255, 120, 120), width=1)
    d.text((x + 2, 2), str(x), fill=(200, 0, 0))
for y in range(0, im.height, args.step):
    d.line((0, y, im.width, y), fill=(180, 180, 255) if y % (args.step * 2) else (120, 120, 255), width=1)
    d.text((2, y + 2), str(y), fill=(0, 0, 200))
im.save(args.out)
print(im.width, im.height)

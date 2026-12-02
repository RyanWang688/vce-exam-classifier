"""Audit sheet for glyph recovery (round 50-B): crops recovered / rejected glyphs from the ORIGINAL page and labels
each with what the parser decided, so a person can mark it right or wrong against the page itself.
Local only (contains exam content; never commit the images). Dev papers only.

Usage: python -I glyph_audit_sheet.py --results <run dir> --split <split json> --out <dir> [--per-source 24] [--seed 5002]

Reads paper.meta.glyph_evidence from every dev bank file, draws a seeded stratified sample per source
(font-code, shape outside Cambria, shape-relaxed, shape-variant, page-reference, digit, label, alternatives, rejected),
and writes sheet-<source>.png (numbered crops, glyph boxed in red, the decision printed under it) plus items.json
(number -> paper, page, position, raw label, decision) for recording the verdicts.
"""
import argparse, collections, glob, json, os, random, sys
import pdfplumber
from PIL import Image, ImageDraw, ImageFont

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--per-source", type=int, default=24)
ap.add_argument("--seed", type=int, default=5002)
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)
split = {p["sha"][:12]: p for p in json.load(open(args.split, encoding="utf-8"))["papers"]}
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tmp-fixtures")
pools = collections.defaultdict(list)
for f in sorted(glob.glob(os.path.join(args.results, "*.bank.json"))):
    p = split.get(os.path.basename(f)[:12])
    if not p or p["set"] != "dev" or p.get("format") == "docx":
        continue
    meta = json.load(open(f, encoding="utf-8")).get("paper", {}).get("meta") or {}
    for e in (meta.get("glyph_evidence") or {}).get("entries") or []:
        source = "alternatives" if e.get("alternatives") else e["source"]
        if source == "shape" and "Cambria" in e.get("font", ""):
            continue
        pools[source].append(dict(e, rel=p["rel"], base=p["base"]))
rng = random.Random(args.seed)
font = ImageFont.truetype("C:/Windows/Fonts/cambria.ttc", 22)
items = []
for source, pool in sorted(pools.items()):
    rng.shuffle(pool)
    pick = pool[: args.per_source]
    tiles = []
    for e in pick:
        n = len(items) + 1
        path = os.path.join(root, e["base"], e["rel"])
        try:
            with pdfplumber.open(path) as pdf:
                page = pdf.pages[e["page"] - 1]
                size = max(e.get("size") or 10, 6)
                box = (max(0, e["x0"] - size * 4), max(0, e["y"] - size * 1.6), min(page.width, e["x0"] + size * 5), min(page.height, e["y"] + size * 0.8))
                im = page.crop(box).to_image(resolution=220).original.convert("RGB")
                k = 220 / 72
                d = ImageDraw.Draw(im)
                gx, gy = (e["x0"] - box[0]) * k, (e["y"] - box[1]) * k
                d.rectangle((gx - 3, gy - size * 0.95 * k, gx + size * 0.75 * k, gy + size * 0.3 * k), outline=(220, 0, 0), width=2)
        except Exception as error:  # noqa: BLE001 - a missing fixture is reported, not fatal
            im = Image.new("RGB", (300, 80), "white")
            ImageDraw.Draw(im).text((5, 5), f"missing {error}"[:40], fill=(0, 0, 0))
        label = Image.new("RGB", (max(im.width, 300), im.height + 34), "white")
        label.paste(im, (0, 0))
        ImageDraw.Draw(label).text((4, im.height + 4), f"#{n} -> {e['ch']!r}  [{source}] raw={e.get('raw')!r}", fill=(0, 0, 160), font=font)
        tiles.append(label)
        items.append({"n": n, "source": source, "rel": e["rel"], "page": e["page"], "x0": e["x0"], "y": e["y"], "raw": e.get("raw"), "ch": e["ch"],
                      "alternatives": e.get("alternatives"), "count": e.get("count"), "font": e.get("font")})
    if tiles:
        cols = 3
        w = max(t.width for t in tiles)
        h = max(t.height for t in tiles)
        sheet = Image.new("RGB", (w * cols, h * ((len(tiles) + cols - 1) // cols)), "white")
        for i, t in enumerate(tiles):
            sheet.paste(t, ((i % cols) * w, (i // cols) * h))
        sheet.save(os.path.join(args.out, f"sheet-{source}.png"))
json.dump(items, open(os.path.join(args.out, "items.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print({s: len(p) for s, p in pools.items()}, "sampled", len(items))

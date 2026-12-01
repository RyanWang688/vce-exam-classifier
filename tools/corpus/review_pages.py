"""Render the full pages of selected questions with the parser's crop regions drawn on them (manual review aid).

Usage: python -I review_pages.py --results <run dir> --split <split json> --items <items.json> --out <dir> [--dpi 60]

items.json: [{"id": "...", "rel": "<paper rel>", "section": "...", "number": "..."}]. For each item the pages its
crop regions touch, plus the page after the last one, are rendered with every region outlined in red and other
questions' regions in grey, so content outside the crop (missed) or inside it but foreign (mixed in) is visible.
Writes <id>.jpg and <id>.txt (extracted text). Local only: contains exam content. dev papers only.
"""
import argparse, json, os, sys
import pdfplumber
from PIL import Image, ImageDraw

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--items", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--dpi", type=int, default=60)
args = ap.parse_args()
split = {p["rel"]: p for p in json.load(open(args.split, encoding="utf-8"))["papers"]}
os.makedirs(args.out, exist_ok=True)
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tmp-fixtures")
for item in json.load(open(args.items, encoding="utf-8")):
    p = split[item["rel"]]
    if p["set"] != "dev":
        print("skip non-dev", item["rel"])
        continue
    bank = json.load(open(os.path.join(args.results, p["sha"][:12] + ".bank.json"), encoding="utf-8"))
    qs = bank["questions"]
    q = next((x for x in qs if str(x["question_number"]) == str(item["number"]) and (x.get("section") or "") == (item.get("section") or "")), None)
    if q is None:
        print("question not found", item)
        continue
    regions = (q.get("crop") or {}).get("regions") or []
    pages = sorted({r["page"] for r in regions})
    if pages:
        pages.append(pages[-1] + 1)
    with pdfplumber.open(os.path.join(root, p.get("base", "corpus"), p["rel"])) as pdf:
        ims = []
        for n in pages:
            if n > len(pdf.pages):
                continue
            im = pdf.pages[n - 1].to_image(resolution=args.dpi).original.convert("RGB")
            d = ImageDraw.Draw(im)
            for other in qs:
                for r in (other.get("crop") or {}).get("regions") or []:
                    if r["page"] == n:
                        y0, y1 = (r.get("topRatio") or 0) * im.height, (r.get("cutBottom") or 1) * im.height
                        mine = other is q
                        d.rectangle([2, y0, im.width - 3, y1], outline=(220, 30, 30) if mine else (150, 150, 150), width=3 if mine else 1)
            d.text((6, 4), f"p{n}", fill=(0, 0, 200))
            ims.append(im)
    if not ims:
        continue
    w = sum(i.width for i in ims)
    h = max(i.height for i in ims)
    sheet = Image.new("RGB", (w, h), "white")
    x = 0
    for i in ims:
        sheet.paste(i, (x, 0))
        x += i.width
    sheet.save(os.path.join(args.out, f"{item['id']}.jpg"), quality=75)
    text = "\n".join([q.get("text") or ""] + [f"[{s['label']}] ({s.get('marks')}) {s.get('text') or ''}" for s in q.get("sub_parts") or []])
    open(os.path.join(args.out, f"{item['id']}.txt"), "w", encoding="utf-8").write(text)
    print("wrote", item["id"], pages)

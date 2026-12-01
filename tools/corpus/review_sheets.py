"""Review sheets for the fidelity sample: the ORIGINAL page evidence for each sampled question plus the parser's text.
Local only (contains exam content; never commit the output). dev papers only.

Usage: python -I review_sheets.py --plan <plan.json> --results <run dir> --split <split json> --out <dir>
           [--dpi 130] [--docx-pdf <dir of Word-exported PDFs, <sha12>.pdf>]

PDF questions: every page touched by the question's crop regions is rendered at --dpi and cut to the band from 12% of
a page above the first region to 12% below the last, full page width, with the parser's regions outlined in red and
other questions' regions in grey; so content the crop missed or wrongly included is visible.
Word questions: the original has no page geometry in the parser output, so the Word-exported PDF (made by Word itself
from the original file) is searched for the question heading and that page plus the next are rendered whole.
Writes <id>.jpg (all pages stacked) and <id>.txt (the parser's question text, sub-parts and marks).
"""
import argparse, json, os, re, sys
import pdfplumber
from PIL import Image, ImageDraw

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--plan", required=True)
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--dpi", type=int, default=130)
ap.add_argument("--docx-pdf")
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)
split = {p["rel"]: p for p in json.load(open(args.split, encoding="utf-8"))["papers"]}
plan = json.load(open(args.plan, encoding="utf-8"))
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tmp-fixtures")


def stack(images):
    w = max(i.width for i in images)
    out = Image.new("RGB", (w, sum(i.height + 8 for i in images)), "white")
    y = 0
    for i in images:
        out.paste(i, (0, y))
        y += i.height + 8
    return out


for item in plan["representative"] + plan["targeted"]:
    p = split[item["rel"]]
    assert p["set"] == "dev"
    bank = json.load(open(os.path.join(args.results, p["sha"][:12] + ".bank.json"), encoding="utf-8"))
    qs = [q for q in bank["questions"] if str(q["question_number"]) == item["number"] and (q.get("section") or "") == item["section"]]
    q = qs[0]
    lines = [f"{item['id']}  {item['rel']}  section={item['section'] or '-'}  Q{item['number']}  stratum={item['stratum']}  source={item['source']}",
             f"marks={q.get('marks')}", "", q.get("text") or ""]
    for s in q.get("sub_parts") or []:
        lines += ["", f"[{s.get('label')}] marks={s.get('marks')}", s.get("text") or ""]
    open(os.path.join(args.out, item["id"] + ".txt"), "w", encoding="utf-8").write("\n".join(lines))
    images = []
    if p["format"] == "docx":
        pdf_path = os.path.join(args.docx_pdf or "", p["sha"][:12] + ".pdf")
        if not os.path.exists(pdf_path):
            print("no Word export for", item["id"], item["rel"])
            continue
        with pdfplumber.open(pdf_path) as pdf:
            heads = [i for i, pg in enumerate(pdf.pages) if re.search(r"Question\s*" + re.escape(item["number"]) + r"\b", pg.extract_text() or "")]
            start = heads[0] if heads else 0
            for i in range(start, min(len(pdf.pages), start + 2)):
                images.append(pdf.pages[i].to_image(resolution=args.dpi).original.convert("RGB"))
    else:
        regions = (q.get("crop") or {}).get("regions") or []
        others = [r for oq in bank["questions"] if oq is not q for r in (oq.get("crop") or {}).get("regions") or []]
        pages = sorted({r["page"] for r in regions})
        path = os.path.join(root, p["base"], item["rel"])
        with pdfplumber.open(path) as pdf:
            for n in pages:
                im = pdf.pages[n - 1].to_image(resolution=args.dpi).original.convert("RGB")
                d = ImageDraw.Draw(im)
                W, H = im.size
                # regions: page, topRatio, cutBottom (fractions of the page height), optional left / right
                box = lambda r: (r.get("left", 0) * W + 2, r["topRatio"] * H, r.get("right", 1) * W - 2, r["cutBottom"] * H)
                for r, colour in [(r, (170, 170, 170)) for r in others if r["page"] == n] + [(r, (220, 0, 0)) for r in regions if r["page"] == n]:
                    d.rectangle(box(r), outline=colour, width=3)
                mine = [r for r in regions if r["page"] == n]
                top = max(0, min(r["topRatio"] for r in mine) - 0.12) * H
                bottom = min(1, max(r["cutBottom"] for r in mine) + 0.12) * H
                images.append(im.crop((0, int(top), W, int(bottom))))
    if images:
        stack(images).save(os.path.join(args.out, item["id"] + ".jpg"), quality=88)
print("sheets written to", args.out)

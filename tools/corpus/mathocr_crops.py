"""Crop multiple-choice option formulas from dev pages for the math-OCR screening benchmark (local only).

Usage: python -I mathocr_crops.py --spec <spec.json> --out <dir> [--dpi 300]

spec.json: [{"id": "...", "rel": "<dev paper rel>", "page": n, "question": "Question 11", "base": "corpus"}]
For each spec the option bands A..E under the question heading are cropped: vertically from one option label to
the next (so stacked fractions / limits are included), horizontally from just after the label to the right margin.
Writes <id>_<A..E>.png and crops.json (paper, page, label, crop box in PDF points). Reference LaTeX is written
separately by a person from the page image (never from the text layer).
"""
import argparse, json, os, re, sys
import pdfplumber

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--spec", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--dpi", type=int, default=300)
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tmp-fixtures")
split = {p["rel"]: p for p in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "split-2026-12-01-v4.json"), encoding="utf-8"))["papers"]}
records = []
for spec in json.load(open(args.spec, encoding="utf-8")):
    if split[spec["rel"]]["set"] != "dev":
        sys.exit(f"not a dev paper: {spec['rel']}")
    with pdfplumber.open(os.path.join(root, spec.get("base", "corpus"), spec["rel"])) as pdf:
        # the question heading decides the page (spec page is only a hint)
        order = [spec["page"] - 1] + [i for i in range(len(pdf.pages)) if i != spec["page"] - 1]
        found = None
        for i in order:
            lines = pdf.pages[i].extract_text_lines()
            hit = next((k for k, l in enumerate(lines) if re.match(re.escape(spec["question"]) + r"\b", l["text"].strip())), None)
            if hit is not None:
                found = (i, lines, hit)
                break
        if not found:
            print("heading not found", spec)
            continue
        page_index, lines, start = found
        page = pdf.pages[page_index]
        spec["page"] = page_index + 1
        end = next((i for i in range(start + 1, len(lines)) if re.match(r"^Question\s*\d", lines[i]["text"].strip())), len(lines))
        labels = []
        for l in lines[start:end]:
            m = re.match(r"^([A-E])\s*[.)]", l["text"].strip())
            if m and m.group(1) not in [x[0] for x in labels]:
                label_chars = [c for c in page.chars if abs(c["top"] - l["top"]) < 4 and c["x0"] < l["x0"] + 25 and c["text"] in m.group(1) + ".)"]
                right_of_label = max((c["x1"] for c in label_chars), default=l["x0"] + 15) + 2
                labels.append((m.group(1), l["top"], right_of_label))
        bottom_limit = lines[end]["top"] - 2 if end < len(lines) else page.height - 40
        # every character right of the labels, between the first label and the next question, goes to the label whose
        # line centre is vertically nearest; an option's crop is the box of its characters (+ padding). Midpoint bands cut
        # fractions whose label sits on the fraction bar.
        if not labels:
            continue
        x_min = min(l[2] for l in labels)
        region_top = labels[0][1] - 40
        chars = [c for c in page.chars if c["x0"] >= x_min - 1 and region_top <= c["top"] <= bottom_limit and c["text"].strip()]
        owner = {}
        gaps = sorted(labels[i + 1][1] - labels[i][1] for i in range(len(labels) - 1)) or [30]
        reach = gaps[len(gaps) // 2] * 0.75  # stem text above A and footers below E are further away than this
        for c in chars:
            cy = (c["top"] + c["bottom"]) / 2
            k = min(range(len(labels)), key=lambda i: abs(cy - (labels[i][1] + 5)))
            if abs(cy - (labels[k][1] + 5)) <= reach:
                owner.setdefault(k, []).append(c)
        for k, (label, top, x0) in enumerate(labels):
            mine = owner.get(k, [])
            if not mine:
                continue
            box = (x0, max(0, min(c["top"] for c in mine) - 4), min(page.width, max(c["x1"] for c in mine) + 6), min(page.height, max(c["bottom"] for c in mine) + 4))
            im = page.crop(box).to_image(resolution=args.dpi).original.convert("RGB")
            name = f"{spec['id']}_{label}.png"
            im.save(os.path.join(args.out, name))
            records.append({"file": name, "id": spec["id"], "rel": spec["rel"], "page": spec["page"], "question": spec["question"], "label": label,
                            "box_pt": [round(v, 1) for v in box]})
json.dump(records, open(os.path.join(args.out, "crops.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(records), "crops")

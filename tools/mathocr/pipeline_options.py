"""Collect the parser's own output for the multiple-choice options of the screening set (route: native pipeline).

Usage: python -I tools/mathocr/pipeline_options.py --results <run dir> --gt tests/groundtruth/mathocr-screen-*.json --out <pred.json>
Each option line "A. ..." of the question: the LaTeX segments of that line joined (prose is dropped), so the
same scorer can compare it with image-based routes.
"""
import argparse, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--gt", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__))
split = {p["rel"]: p for p in json.load(open(os.path.join(here, "..", "corpus", "split-2026-12-01-v4.json"), encoding="utf-8"))["papers"]}
gt = json.load(open(args.gt, encoding="utf-8"))
LABEL = re.compile(r"^([A-E])(?:\.|\\\(\\displaystyle\s*\.|\\\(\s*\.)")
SEG = re.compile(r"\\\((.*?)\\\)|\\\[(.*?)\\\]", re.S)
out = {}
for spec in gt["crop_spec"]:
    bank = json.load(open(os.path.join(args.results, split[spec["rel"]]["sha"][:12] + ".bank.json"), encoding="utf-8"))
    number = re.search(r"\d+", spec["question"]).group(0)
    cands = [q for q in bank["questions"] if str(q["question_number"]) == number]
    for q in cands:
        current = None
        for line in (q.get("text") or "").split("\n"):
            m = LABEL.match(line)
            if m:
                current = m.group(1)
                out.setdefault(f"{spec['id']}_{current}", [])
            if current:
                # the whole option line (prose and formulas): plain-text maths such as "[0,2]" must count too
                body = LABEL.sub("", line, count=1) if m else line
                body = re.sub(r"\\\(|\\\)|\\\[|\\\]", " ", body).replace("\\quad", " ")
                out[f"{spec['id']}_{current}"] += [body.strip()]
        if any(k.startswith(spec["id"] + "_") for k in out):
            break
preds = {k: {"latex": " ".join(v).replace("\\displaystyle", "").strip()} for k, v in out.items()}
json.dump({"route": "pipeline", "results": args.results, "predictions": preds}, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(preds), "option predictions")

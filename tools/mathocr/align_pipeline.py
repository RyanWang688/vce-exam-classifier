"""Best-case alignment of the parser's output to reference formulas (Layer B comparison for the existing parser).

For each reference item, take the parser's question record with the same question number (any section) and pick the
contiguous token window of its text (question + sub-parts) closest to the reference (edit distance over the frozen
scorer's tokens, window length L-3..L+3). This favours the parser: the window is chosen WITH knowledge of the answer,
so the result is an upper bound for the parser, not a fair estimate. Items whose question is missing get "".

Usage: python -I tools/mathocr/align_pipeline.py --gt <reference> --results <run dir with <sha12>.bank.json> --out <pred.json>
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_formulas import tokens, edit

ap = argparse.ArgumentParser()
ap.add_argument("--gt", required=True)
ap.add_argument("--results", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args()
gt = json.load(open(args.gt, encoding="utf-8"))
banks = {}
preds = {}
for item, ref in gt["items"].items():
    src = gt["sources"][item]
    sha = gt["papers"][src["paper"]]["sha256"][:12]
    if sha not in banks:
        path = os.path.join(args.results, sha + ".bank.json")
        banks[sha] = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"questions": []}
    number = re.search(r"q(\d+)", item.split("_")[0]).group(1)
    best = None
    for q in banks[sha]["questions"]:
        if str(q.get("question_number")) != number:
            continue
        text = q["text"] + " " + " ".join(s["text"] for s in q.get("sub_parts") or [])
        text = re.sub(r"\\[()]|\\displaystyle", " ", text)
        toks = tokens(text)
        rt = tokens(ref)
        L = len(rt)
        for n in range(max(1, L - 3), L + 4):
            for i in range(0, max(1, len(toks) - n + 1)):
                d = edit(toks[i:i + n], rt)
                if best is None or d < best[0]:
                    best = (d, " ".join(toks[i:i + n]))
    preds[item] = best[1] if best else ""
json.dump({"route": "parser output, best-case window alignment (upper bound)", "predictions": preds},
          open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(preds), "items aligned")

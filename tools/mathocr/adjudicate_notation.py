"""Adjudication helper (not a scorer): list items the frozen scorer marks wrong that become exact under notation
equivalences confirmed by a person on an independent set. Each listed item is then checked by eye and, only if
confirmed, recorded in the reference's "adjudication" with its reason. The frozen scorer itself is not changed.

Usage: python -I tools/mathocr/adjudicate_notation.py --gt <reference> --pred route=<pred.json> [...] --out <candidates.json>
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_formulas import score, SCORER_VERSION

# confirmed on the native Layer B set (2026-12-02); each one is a spelling of the same mark on the page
EQUIVALENCES = [
    ("operatorname* Pr = Pr", r"\\operatorname\*\s*\{\s*P\s*r\s*\}", r"\\Pr "),
    ("leq = le", r"\\leq(?![a-zA-Z])", r"\\le "),
    ("geq = ge", r"\\geq(?![a-zA-Z])", r"\\ge "),
]
BRACKET_ARRAY = re.compile(r"\\left\s*\[\s*\\begin\{(?:array\}\s*\{\s*c+\s*\}|matrix\})(.*?)\\end\{(?:array|matrix)\}(?:\s*\\!)*\s*\\right\s*\]", re.S)


def apply(tex):
    used = []
    for name, pat, rep in EQUIVALENCES:
        new = re.sub(pat, rep, tex)
        if new != tex:
            used.append(name)
            tex = new
    new = BRACKET_ARRAY.sub(lambda m: "\\begin{bmatrix}" + m.group(1) + "\\end{bmatrix}", tex)
    if new != tex:
        used.append("[array{c}] = bmatrix")
    return new, used


ap = argparse.ArgumentParser()
ap.add_argument("--gt", required=True)
ap.add_argument("--pred", action="append", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args()
sys.stdout.reconfigure(encoding="utf-8")
items = json.load(open(args.gt, encoding="utf-8"))["items"]
out = {}
for spec in args.pred:
    route, path = spec.split("=", 1)
    raw = json.load(open(path, encoding="utf-8"))
    preds = {k.replace(".png", ""): (v["latex"] if isinstance(v, dict) else v) for k, v in raw.get("predictions", raw).items()}
    for item, ref in items.items():
        pred = preds.get(item) or ""
        if not pred or score(ref, pred).get("norm_exact"):
            continue
        fixed, used = apply(pred)
        if used and score(ref, fixed).get("norm_exact"):
            out.setdefault(item, {})[route] = {"equivalences": used, "prediction": pred}
            print(route, item, used)
json.dump({"scorer_version": SCORER_VERSION, "candidates": out}, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

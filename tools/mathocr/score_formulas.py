"""Score formula predictions from several routes against one human reference, with one set of rules.

Usage: python -I tools/mathocr/score_formulas.py --gt tests/groundtruth/mathocr-screen-2026-12-02.json
           --route mfr=<pred.json> [--route pipeline=<pred.json> ...] [--out report.json]
pred.json: {"predictions": {"<item>.png" or "<item>": {"latex": "..."}}} (or {item: latex}).

Per item and route:
  exact      canonical structures equal (content_eval.latex_canon: frac / scripts / sqrt / delimiters normalised)
  symbols    multiset of digits, letters and operators (+ - = < > | etc.) equal  (order-free content check)
  severe     digits, operators or relations differ (wrong mathematics), as opposed to formatting only
  missing    no prediction (counted as a rejection, not as correct)
Reports exact / symbol accuracy, severe-error rate and coverage per route and per structure family (item prefix).
"""
import argparse, collections, importlib.util, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--gt", required=True)
ap.add_argument("--route", action="append", required=True)
ap.add_argument("--out")
args = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__))
sys.argv = ["x", "--results", ".", "--split", os.path.join(here, "..", "corpus", "split-2026-12-01-v4.json"), "--set", "none", "--corpus", ".", "--commit", "x"]
spec = importlib.util.spec_from_file_location("ce", os.path.join(here, "..", "corpus", "content_eval.py"))
ce = importlib.util.module_from_spec(spec)
import contextlib, io
with contextlib.redirect_stderr(io.StringIO()):
    spec.loader.exec_module(ce)


def notation(tex):
    """Equivalent LaTeX spellings -> one form (formatting differences are not errors)."""
    t = tex or ""
    t = re.sub(r"\\[cdt]frac", r"\\frac", t)
    t = re.sub(r"\\substack\s*\{", "{", t)
    t = re.sub(r"\\(big|Big|bigg|Bigg)[lr]?(?![a-zA-Z])", "", t)
    m = re.search(r"\\begin\{aligned\}(.*?)\\end\{aligned\}", t, re.S)
    if m:
        inner = re.sub(r"&", "", m.group(1))
        inner = re.sub(r"\\\\\s*$", "", inner.strip())
        t = t[:m.start()] + inner + t[m.end():]
    t = re.sub(r"\\(quad|qquad|,|:|;|!)(?![a-zA-Z])", " ", t)
    # \underset{a}{\overset{b}{\int}} -> \int_{a}^{b}
    t = re.sub(r"\\underset\s*\{([^{}]*)\}\s*\{\s*\\overset\s*\{([^{}]*)\}\s*\{\s*\\int\s*\}\s*\}", r"\\int_{\1}^{\2}", t)
    t = re.sub(r"\\left\s*\[\s*\\begin\{matrix\}", r"\\begin{bmatrix}", t)
    t = re.sub(r"\\end\{matrix\}\s*\\right\s*\]", r"\\end{bmatrix}", t)
    t = re.sub(r"\\\\\s*\\end\{(b?matrix)\}", r"\\end{\1}", t)  # trailing row separator
    t = re.sub(r"\{\s*\}", "", t)
    return t


def canon(tex):
    t = notation(tex)
    t = re.sub(r"\\(displaystyle|mathrm|mathit|operatorname|text)\s*", "", t)
    t = t.replace("\\left", "").replace("\\right", "").replace("\\,", "").replace("\\!", "").replace("\\;", "")
    t = re.sub(r"\\begin\{[pbv]?matrix\}|\\end\{[pbv]?matrix\}|\\begin\{array\}\{[^}]*\}|\\end\{array\}", "|M|", t)
    t = t.replace("&", " , ").replace("\\\\", " ; ")
    return ce.latex_canon(t).replace(" ", "")


SYM = re.compile(r"\d|[a-zA-Z]|[+\-=<>|]|\\(?:pi|infty|in|setminus|int|sqrt|le|ge)")


def symbols(tex):
    t = re.sub(r"\\(displaystyle|mathrm|mathit|operatorname|text|left|right|frac|begin|end|bmatrix|pmatrix|matrix|dfrac)(?![a-zA-Z])", " ", notation(tex))
    return collections.Counter(SYM.findall(t))


def critical(tex):
    """digits, operators and relations: changes here alter the mathematics"""
    return collections.Counter(re.findall(r"\d|[+\-=<>]|\\(?:in|setminus|le|ge|int)(?![a-zA-Z])", notation(tex)))


gt = json.load(open(args.gt, encoding="utf-8"))["items"]
report = {"items": len(gt), "routes": {}}
for spec_ in args.route:
    name, path = spec_.split("=", 1)
    raw = json.load(open(path, encoding="utf-8"))
    preds = raw.get("predictions", raw)
    preds = {k.replace(".png", ""): (v["latex"] if isinstance(v, dict) else v) for k, v in preds.items()}
    rows = []
    for item, ref in gt.items():
        p = preds.get(item)
        if p is None or not p.strip():
            rows.append({"item": item, "missing": True})
            continue
        rows.append({"item": item, "missing": False, "exact": canon(p) == canon(ref), "symbols": symbols(p) == symbols(ref),
                     "severe": critical(p) != critical(ref), "pred": p})
    fam = collections.defaultdict(list)
    for r in rows:
        fam[r["item"].split("_")[0]].append(r)
    summ = lambda rs: {"n": len(rs), "covered": sum(not r["missing"] for r in rs),
                       "exact": sum(r.get("exact", False) for r in rs), "symbols": sum(r.get("symbols", False) for r in rs),
                       "severe": sum(r.get("severe", False) for r in rs)}
    report["routes"][name] = {"overall": summ(rows), "by_family": {k: summ(v) for k, v in fam.items()}, "rows": rows}
    o = report["routes"][name]["overall"]
    print(f"{name}: covered {o['covered']}/{o['n']}, exact {o['exact']}, symbols {o['symbols']}, severe {o['severe']}  | "
          + "  ".join(f"{k} {v['exact']}/{v['n']} sev {v['severe']}" for k, v in report["routes"][name]["by_family"].items()))
if args.out:
    json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

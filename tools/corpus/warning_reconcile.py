"""Reconcile formula-warning changes between two runs (which questions gained / lost a warning, and why).

Usage: python -I warning_reconcile.py <old run dir> <new run dir> <split json> [--sets dev,val]

For questions that gained a warning: the new warning kinds, and whether U+FFFD sits inside an expression
(a character that used to vanish silently) or forms an isolated formula of its own (noise).
For questions that lost one: the old warning kinds and what disappeared from the text (e.g. a non-math character
that is now decoded). Counts by paper family. Signals, not accuracy.
"""
import argparse, collections, glob, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("old")
ap.add_argument("new")
ap.add_argument("split")
ap.add_argument("--sets", default="dev,val")
args = ap.parse_args()
sets = set(args.sets.split(","))
split = {p["sha"][:12]: p for p in json.load(open(args.split, encoding="utf-8"))["papers"]}
FORMULA = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]", re.S)
U = "�"


def text(q):
    return (q.get("text") or "") + "\n".join(s.get("text") or "" for s in q.get("sub_parts") or [])


gained = collections.Counter()
lost = collections.Counter()
lost_examples = []
for f in glob.glob(os.path.join(args.old, "*.bank.json")):
    key = os.path.basename(f)
    paper = split.get(key[:12])
    if not paper or paper["set"] not in sets:
        continue
    a = json.load(open(f, encoding="utf-8"))
    b = json.load(open(os.path.join(args.new, key), encoding="utf-8"))
    for x, y in zip(a["questions"], b["questions"]):
        wa, wb = x.get("math_problems") or [], y.get("math_problems") or []
        if not wa and wb:
            forms = [m[2:-2] for m in FORMULA.findall(text(y)) if U in m]
            isolated = forms and all(not f.replace("\\quad", "").replace(U, "").strip() for f in forms)
            kind = "fffd_isolated" if isolated else ("fffd_inside_expression" if forms else "other:" + "+".join(sorted(set(wb))))
            gained[kind] += 1
        elif wa and not wb:
            removed = sorted(set(text(x)) - set(text(y)))
            kind = "+".join(sorted(set(wa)))
            lost[kind] += 1
            if len(lost_examples) < 12:
                lost_examples.append((paper["rel"][:40], x["question_number"], kind, "".join(removed)[:20]))
print(json.dumps({"gained": dict(gained), "lost": dict(lost), "lost_examples": lost_examples}, ensure_ascii=False, indent=1))

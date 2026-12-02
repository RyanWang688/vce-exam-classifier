"""Seeded random sample of changed questions between two runs, with the changed spans (for judging by hand).

Usage: python -I diff_sample.py <old run> <new run> <split json> [--n 40] [--seed 5101] [--sets dev]
Questions are matched by position within the paper (not by number: Further Maths modules repeat numbers).
"""
import argparse, difflib, glob, json, os, random, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("old")
ap.add_argument("new")
ap.add_argument("split")
ap.add_argument("--n", type=int, default=40)
ap.add_argument("--seed", type=int, default=5101)
ap.add_argument("--sets", default="dev")
args = ap.parse_args()
split = {p["sha"][:12]: p for p in json.load(open(args.split, encoding="utf-8"))["papers"]}
sets = set(args.sets.split(","))


def text(q):
    return (q.get("text") or "") + "\n" + "\n".join(s.get("text") or "" for s in q.get("sub_parts") or [])


changed = []
for f in sorted(glob.glob(os.path.join(args.old, "*.bank.json"))):
    key = os.path.basename(f)
    paper = split.get(key[:12])
    if not paper or paper["set"] not in sets:
        continue
    a = json.load(open(f, encoding="utf-8"))["questions"]
    b = json.load(open(os.path.join(args.new, key), encoding="utf-8"))["questions"]
    if len(a) != len(b):
        continue
    for x, y in zip(a, b):
        if text(x) != text(y):
            changed.append((paper["rel"], (x.get("section") or "")[-1:] + str(x["question_number"]), text(x), text(y)))
random.Random(args.seed).shuffle(changed)
print("changed questions in sets", args.sets, ":", len(changed))
for i, (rel, q, ta, tb) in enumerate(changed[: args.n], 1):
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    spans = [(ta[max(0, i1 - 40):i2 + 25], tb[max(0, j1 - 40):j2 + 25]) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal"]
    print(f"#{i} {rel[:45]} Q{q}")
    for o, n in spans[:2]:
        print("   OLD", repr(o.replace("\n", " / ")))
        print("   NEW", repr(n.replace("\n", " / ")))

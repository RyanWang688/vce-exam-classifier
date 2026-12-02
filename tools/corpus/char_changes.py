"""List character-level changes between two runs for one character class (round 50-B "destroyed" check).

Usage: python -I char_changes.py <old run> <new run> <split json> <pattern> [--max 20]

Prints every question where the count of <pattern> (a regex) differs between the runs, with the changed spans,
plus question-number lists for papers whose question count changed. For deciding by hand whether a lost character
was a correct one destroyed or a wrong one corrected.
"""
import argparse, difflib, glob, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("old")
ap.add_argument("new")
ap.add_argument("split")
ap.add_argument("pattern")
ap.add_argument("--max", type=int, default=20)
args = ap.parse_args()
split = {p["sha"][:12]: p for p in json.load(open(args.split, encoding="utf-8"))["papers"]}
rx = re.compile(args.pattern)


def text(q):
    return (q.get("text") or "") + "\n".join(s.get("text") or "" for s in q.get("sub_parts") or [])


shown = 0
for f in sorted(glob.glob(os.path.join(args.old, "*.bank.json"))):
    key = os.path.basename(f)
    a = json.load(open(f, encoding="utf-8"))
    b = json.load(open(os.path.join(args.new, key), encoding="utf-8"))
    rel = split[key[:12]]["rel"]
    if len(a["questions"]) != len(b["questions"]):
        print("QUESTIONS", rel, [q["question_number"] for q in a["questions"]], "->", [q["question_number"] for q in b["questions"]])
    old = {((q.get("section") or ""), str(q["question_number"])): text(q) for q in a["questions"]}
    for q in b["questions"]:
        k = ((q.get("section") or ""), str(q["question_number"]))
        if k not in old:
            continue
        ta, tb = old[k], text(q)
        if len(rx.findall(ta)) == len(rx.findall(tb)) or shown >= args.max:
            continue
        shown += 1
        sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
        spans = [(ta[max(0, i1 - 30):i2 + 12], tb[max(0, j1 - 30):j2 + 12]) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal"]
        print(rel[:40], k, len(rx.findall(ta)), "->", len(rx.findall(tb)))
        for o, n in spans[:3]:
            print("   ", repr(o.replace("\n", " ")), "->", repr(n.replace("\n", " ")))

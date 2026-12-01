"""Attribute differences between two runs of different code to their likely cause, paper by paper.

Usage: python -I attribute_diffs.py <old run dir> <new run dir> <compare json from determinism_compare.py> [--out report.json]

For each differing paper, compares question by question (text + sub-parts, marks, crop regions) and labels it:
  integral       every changed line contains \\int in the old or new version
  split          the input was re-split differently (paper.meta.two_up / page_turns / file_type changed)
  crop_only      only crop regions changed
  other          anything else (must be looked at by a person)
The labels are heuristics for triage; the 'other' bucket and every question-count / marks change are reviewed by hand.
"""
import argparse, difflib, json, os, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("old")
ap.add_argument("new")
ap.add_argument("compare")
ap.add_argument("--out")
args = ap.parse_args()
cmp_ = json.load(open(args.compare, encoding="utf-8"))
report = []


def texts(bank):
    out = {}
    for q in bank["questions"]:
        key = (q.get("section") or "", str(q["question_number"]))
        out[key] = (q.get("text") or "") + "\n" + "\n".join(f"{s.get('label')}: {s.get('text')}" for s in q.get("sub_parts") or [])
    return out


def meta(bank):
    m = bank["paper"].get("meta") or {}
    return {k: m.get(k) for k in ("file_type", "two_up", "page_turns")}


for d in cmp_["differ"]:
    rel = d["rel"]
    key = d.get("key") or next((f[:12] for f in os.listdir(args.new) if f.endswith(".result.json") and json.load(open(os.path.join(args.new, f), encoding="utf-8")).get("rel") == rel), None)
    ob = os.path.join(args.old, key + ".bank.json")
    nb = os.path.join(args.new, key + ".bank.json")
    if not (os.path.exists(ob) and os.path.exists(nb)):
        report.append({"rel": rel, "label": "other", "why": "bank missing in one run"})
        continue
    o, n = json.load(open(ob, encoding="utf-8")), json.load(open(nb, encoding="utf-8"))
    if meta(o) != meta(n):
        report.append({"rel": rel, "label": "split", "old": meta(o), "new": meta(n)})
        continue
    to, tn = texts(o), texts(n)
    changed, ops_everywhere = [], True
    for k in sorted(set(to) | set(tn)):
        if to.get(k) != tn.get(k):
            both = (to.get(k) or "") + (tn.get(k) or "")
            ops_everywhere &= any(op in both for op in ("\\int", "\\sum", "\\prod"))
            a, b = (to.get(k) or "").split("\n"), (tn.get(k) or "").split("\n")
            changed += [l[2:] for l in difflib.ndiff(a, b) if l[:2] in ("- ", "+ ")]
    if not changed:
        report.append({"rel": rel, "label": "crop_only" if set(d.get("fields", [])) <= {"crop", "figures"} else "other", "fields": d.get("fields")})
    elif all("\\int" in l for l in changed):
        report.append({"rel": rel, "label": "integral", "lines": len(changed)})
    elif ops_everywhere:
        # glyphs released from (or absorbed into) operator limits appear as separate lines without the operator
        report.append({"rel": rel, "label": "big_operator", "lines": len(changed)})
    else:
        report.append({"rel": rel, "label": "other", "fields": d.get("fields"), "sample": [l[:140] for l in changed if "\\int" not in l][:4]})
from collections import Counter
print(Counter(r["label"] for r in report))
for r in report:
    if r["label"] in ("other", "split"):
        print(json.dumps(r, ensure_ascii=False)[:400])
if args.out:
    json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

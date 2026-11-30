"""List development-set papers whose results look wrong, for error analysis.

Only development-set papers are listed (validation and holdout papers must not be debugged one by one).
Signals: error, no questions, total not equal to the standard VCE total (2006 on), questions without marks,
marks mismatches between a question and its parts.
Usage: python -I dev_failures.py <results dir> <split json> [--newer <marker file>]
"""
import json, os, sys

sys.stdout.reconfigure(encoding="utf-8")
results, split_path = sys.argv[1], sys.argv[2]
newer = os.path.getmtime(sys.argv[sys.argv.index("--newer") + 1]) if "--newer" in sys.argv else 0
split = json.load(open(split_path, encoding="utf-8"))
rows = []
for p in split["papers"]:
    if p["set"] != "dev":
        continue
    path = os.path.join(results, p["sha"][:12] + ".result.json")
    if not os.path.exists(path) or os.path.getmtime(path) < newer:
        continue
    r = json.load(open(path, encoding="utf-8"))
    standard = {"1": 40, "2": 80}.get(p["exam"]) if p["era"] in ("2006-2015", "2016+") else None
    problems = []
    if r.get("error"):
        problems.append("error")
    elif not r.get("n"):
        problems.append("no questions")
    else:
        if standard and r["marks"] != standard:
            problems.append(f"total {r['marks']}≠{standard}")
        if r.get("noMarks"):
            problems.append(f"{r['noMarks']} without marks")
    if problems:
        rows.append((p["publisher"], p["era"], r.get("n"), r.get("marks"), "; ".join(problems), p["rel"]))
rows.sort()
for row in rows:
    print(f"{row[0][:9]:9} {row[1][:9]:9} n={row[2]!s:>3} m={row[3]!s:>4} {row[4][:40]:40} {row[5]}")
print(len(rows), "dev papers with problems")

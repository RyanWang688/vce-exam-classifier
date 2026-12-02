"""Count chosen characters in question text across runs (round 50-B wrong-recovery check).

Usage: python -I char_census.py <chars> <run dir> [<run dir> ...]
Example chars: ιθε⇑ (Greek / arrows that should not appear inside English words).
Also counts occurrences glued between Latin letters (a likely misread of a body-font letter).
"""
import glob, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
chars = sys.argv[1]
for run in sys.argv[2:]:
    total = {c: 0 for c in chars}
    inword = {c: 0 for c in chars}
    for f in glob.glob(os.path.join(run, "*.bank.json")):
        for q in json.load(open(f, encoding="utf-8"))["questions"]:
            t = (q.get("text") or "") + "\n".join(s.get("text") or "" for s in q.get("sub_parts") or [])
            for c in chars:
                total[c] += t.count(c)
                inword[c] += len(re.findall("[A-Za-z]" + re.escape(c) + "[A-Za-z]", t))
    print(os.path.basename(os.path.normpath(run)), "total", total, "inside words", inword)

"""Compare two runs of different code on glyph-decoding signatures (round 49, font decoding).

Usage: python -I decode_signatures.py <old run dir> <new run dir> <split json>

Counts, over question + sub-part text, signatures of decoding failures found in the ADR-002 acceptance review
(italic log losing its o, characters from non-math scripts, Symbol-font letters read as Latin, Symbol bytes read as
Latin-1, vector-arrow pieces, U+FFFD) and of their correct counterparts; reports question / marks changes and how
many questions gained or lost a formula warning. Counts of signatures, not accuracy.
"""
import collections, glob, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
old, new, split_path = sys.argv[1:4]
split = {p["sha"][:12]: p for p in json.load(open(split_path, encoding="utf-8"))["papers"]}
PATTERNS = {
    "log_o_lost": r"l\\ g_",
    "non_math_script": "[\u0700-\u07ff\u0900-\u0dff\u1100-\u137f]",
    "symbol_dq": r"d\\mathrm\{q\}",
    "latin1_in_math": "[\u00a5\u00b3\u00b4\u00b6\u00b8\u00b9\u00da\u00a3]",
    "arrow_piece": "\u20d7",
    "unrecognised_fffd": "\ufffd",
    "pi": r"\\pi\b",
    "theta": r"\\theta\b",
    "log": r"\\log\b",
}


def text(q):
    return (q.get("text") or "") + "\n".join(s.get("text") or "" for s in q.get("sub_parts") or [])


counts = collections.Counter()
structure, changed, papers = [], 0, set()
warned = [0, 0]
newly, cleared = 0, 0
for f in glob.glob(os.path.join(old, "*.bank.json")):
    key = os.path.basename(f)
    a = json.load(open(f, encoding="utf-8"))
    b = json.load(open(os.path.join(new, key), encoding="utf-8"))
    qa, qb = a["questions"], b["questions"]
    ma, mb = sum(q.get("marks") or 0 for q in qa), sum(q.get("marks") or 0 for q in qb)
    if len(qa) != len(qb) or ma != mb:
        structure.append((split[key[:12]]["rel"], len(qa), len(qb), ma, mb))
    for x, y in zip(qa, qb):
        ta, tb = text(x), text(y)
        warned[0] += bool(x.get("math_problems"))
        warned[1] += bool(y.get("math_problems"))
        newly += (not x.get("math_problems")) and bool(y.get("math_problems"))
        cleared += bool(x.get("math_problems")) and not y.get("math_problems")
        for name, rx in PATTERNS.items():
            counts[(name, 0)] += len(re.findall(rx, ta))
            counts[(name, 1)] += len(re.findall(rx, tb))
        if ta != tb:
            changed += 1
            papers.add(key)
print(json.dumps({"questions_changed": changed, "papers_changed": len(papers), "questions_with_warnings": warned,
                  "newly_warned": newly, "warning_cleared": cleared, "question_or_marks_changes": structure,
                  "signatures": {name: [counts[(name, 0)], counts[(name, 1)]] for name in PATTERNS}}, ensure_ascii=False, indent=1))

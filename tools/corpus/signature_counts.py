"""Corpus-wide counts of formula error signatures in a run (compare runs of different code).

Usage: python -I signature_counts.py <run dir> [<run dir> ...]
Counts occurrences in question + sub-part text and how many questions carry formula warnings. These are
signatures of known failure modes found in the fidelity review (e.g. a radical inside a radical, a radical whose
content starts with an overline, leftover dash runs, a binomial built from a broken fraction); a drop means the
failure mode got rarer, not that every remaining instance is wrong or every removed one was.
"""
import collections, glob, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
PATTERNS = {
    "sqrt": r"\\sqrt",
    "sqrt_in_sqrt": r"\\sqrt\{\\sqrt",
    "sqrt_overline": r"\\sqrt\{\\overline",
    "root_index_fraction": r"\\sqrt\[\\frac",
    "overline": r"\\overline",
    "frac": r"\\frac",
    "binom": r"\\binom",
    "dash_run": r"-{2,}",
    "integral_both_limits": r"\\int_\{[^{}]*\}\^",
    "empty_math": r"\\\(\s*\\\)",
}
for run in sys.argv[1:]:
    counts, questions, flagged = collections.Counter(), 0, 0
    for f in glob.glob(os.path.join(run, "*.bank.json")):
        bank = json.load(open(f, encoding="utf-8"))
        for q in bank["questions"]:
            questions += 1
            flagged += bool(q.get("math_problems"))
            text = (q.get("text") or "") + " " + " ".join(s.get("text") or "" for s in q.get("sub_parts") or [])
            for name, pat in PATTERNS.items():
                counts[name] += len(re.findall(pat, text))
    print(os.path.basename(os.path.normpath(run)), {"questions": questions, "with_formula_warnings": flagged, **counts})

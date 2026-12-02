"""Count exponent signatures in question text across runs (round 50-B P1).

Usage: python -I exponent_counts.py <run dir> [<run dir> ...]
  frac_exponent   ^{\\frac...}   (fraction exponents such as u^{3/2})
  group_exponent  \\right) ^ or \\right] ^   (exponents of tall brackets)
  stray_fraction  a formula that is only a small \\frac{a}{b} on its own line (the old symptom)
"""
import glob, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
PATTERNS = {
    "frac_exponent": re.compile(r"\^\{\\frac"),
    "group_exponent": re.compile(r"\\right[)\]]\^"),
    "stray_fraction": re.compile(r"(?:^|\n)\\\(\\displaystyle \\frac\{[^{}]{1,3}\}\{[^{}]{1,3}\}\\\)(?:\n|$)"),
}
for run in sys.argv[1:]:
    counts = {k: 0 for k in PATTERNS}
    for f in glob.glob(os.path.join(run, "*.bank.json")):
        for q in json.load(open(f, encoding="utf-8"))["questions"]:
            t = (q.get("text") or "") + "\n" + "\n".join(s.get("text") or "" for s in q.get("sub_parts") or [])
            for k, rx in PATTERNS.items():
                counts[k] += len(rx.findall(t))
    print(os.path.basename(os.path.normpath(run)), counts)

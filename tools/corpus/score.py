"""Stricter corpus stats: compare each paper's total marks with the expected VCE totals.

Since 2006 (current study design format) Methods/Specialist Exam 1 = 40 marks, Exam 2 = 80 marks
(Methods Exam 2 before 2023 also 80). Older papers (CAT format) and SACE have other totals, so they
are reported separately as "unchecked" unless the cover check matched.
Usage: python -I score.py <results_dir> [-v]
"""
import glob, json, os, re, sys, collections
sys.stdout.reconfigure(encoding="utf-8")
d = sys.argv[1]
rows = [json.load(open(f, encoding="utf-8")) for f in glob.glob(os.path.join(d, "*.result.json"))]
rows.sort(key=lambda r: r["i"])


def expected(r):
    name = r["rel"].split("/")[-1]
    years = re.findall(r"(?<!\d)(19[89]\d|20[0-3]\d)(?!\d)", r["rel"])
    year = int(years[0]) if years else None
    if re.search(r"sace", r["rel"], re.I) or (year and year < 2006):
        return None
    if re.search(r"_\d[AS]\.|solution|answer", name, re.I):
        return None
    m = re.search(r"exam[\s_-]*(\d)|_(?:mm|sm)\d\d_(\d)|(?:mm|sm)(\d)(?:-|_|\b)", name, re.I)
    number = next((g for g in m.groups() if g), None) if m else None
    if number == "1":
        return 40
    if number == "2":
        return 80
    return None


def status(r):
    if r.get("error"):
        return "error"
    if not r.get("n"):
        return "no questions"
    want = expected(r)
    if r.get("cover"):
        return "cover mismatch"
    if want is None:
        return "unchecked"
    return "marks ok" if r.get("marks") == want else f"marks off"


counts = collections.Counter(status(r) for r in rows)
print("papers", len(rows), "questions", sum(r.get("n", 0) for r in rows), "time", sum(r.get("ms", 0) for r in rows) // 60000, "min")
for k, v in counts.most_common():
    print(f"{v:4}  {k}")
checked = counts["marks ok"] + counts["marks off"]
if checked:
    print(f"marks exact on checkable papers: {counts['marks ok']}/{checked} = {counts['marks ok'] / checked:.1%}")
if "-v" in sys.argv:
    for r in rows:
        s = status(r)
        if s in ("marks ok",):
            continue
        p = r.get("paper") or {}
        print(f'{s[:14]:14} n={r.get("n", 0):3} m={r.get("marks", 0):4} want={expected(r)} {round(r.get("ms", 0) / 1000):3}s {r["rel"][:70]}  {(r.get("cover") or r.get("error") or "")[:60]}')

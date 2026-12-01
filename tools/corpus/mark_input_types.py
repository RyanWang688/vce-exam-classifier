"""New split version that marks inputs which are not exam papers (examination / assessment reports).

Usage: python -I mark_input_types.py --split tools/corpus/split-2026-12-01-v3.json --out tools/corpus/split-2026-12-01-v4.json

A paper is a report when the first two pages of its text layer say "Assessment Report" / "Examination Report"
(repeated letters collapsed, some text layers double them) and do not carry an exam cover ("Question and Answer Book").
File names are reported next to the decision only as a cross-check. Nothing moves between sets and nothing
is deleted: such papers get input_type "non_exam:report", stay in "all inputs" and leave the VCE-exam scope.
"""
import argparse, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--split", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--fixtures", default=os.path.join(os.path.dirname(__file__), "..", "..", "tmp-fixtures"))
args = ap.parse_args()

import pdfplumber
split = json.load(open(args.split, encoding="utf-8"))
# Some text layers double letters ("Assesssment Repport"): compare with repeated letters collapsed.
REPORT = re.compile(r"\b(asesment|examination)\s+report\b")
COVER = re.compile(r"\bquestion and answer bok\b")
changes = []
for p in split["papers"]:
    if p.get("input_type", "vce") != "vce" or p["format"] != "pdf":
        continue
    try:
        with pdfplumber.open(os.path.join(args.fixtures, p.get("base", "corpus"), p["rel"])) as pdf:
            head = "\n".join((pg.extract_text() or "") for pg in pdf.pages[:2])
    except Exception:
        continue
    norm = re.sub(r"([a-z])\1+", r"\1", head.lower())
    if REPORT.search(norm) and not COVER.search(norm):
        p["input_type"] = "non_exam:report"
        changes.append({"rel": p["rel"], "set": p["set"], "input_type": p["input_type"],
                        "name_says_report": bool(re.search(r"(?i)assessrep|report", p["rel"]))})
new = {k: v for k, v in split.items() if k not in ("papers", "changes")}
new.update({"version": split.get("version", 1) + 1, "supersedes": os.path.basename(args.split),
            "reason": "第 45 轮：新语料里混有考试报告（不是试卷），按原卷首页内容标为 non_exam:report；不删除、不换集合。",
            "changes_v3": split.get("changes", []), "changes": changes, "papers": split["papers"]})
json.dump(new, open(args.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
import collections
print(len(changes), "reports:", dict(collections.Counter(c["set"] for c in changes)),
      "| name disagrees:", [c["rel"] for c in changes if not c["name_says_report"]])

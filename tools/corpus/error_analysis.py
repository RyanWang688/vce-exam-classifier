"""Systematic error analysis over a whole set (normally dev): detect, cluster, size and rank problems.

Usage: python -I error_analysis.py --results <run dir> --split <split json> --set dev --commit <commit>
           [--content <content_eval per-paper json>] [--report docs/eval/<name>.md] [--json <out.json>]

No annotation is needed: every check is a structural invariant a correct parse must satisfy, or a
comparison with the original (crop coverage from content_eval --per-paper). Each paper gets error codes;
codes are grouped into clusters with: papers affected, breakdown by publisher / era / format / scan,
severity, and an estimated benefit (papers x severity). The ranked list is the backlog for choosing the
next round; examples (file names only) make every cluster reproducible. Writes no exam text.

Error codes (severity 1-5, 5 = wrong mathematical content or unusable paper):
  FAIL            paper failed or produced no questions                               5
  TOTAL_OVER      total marks above the standard Exam 1/2 total (answers / duplicates)   4
  TOTAL_UNDER     total marks below the standard total (lost questions / marks)          4
  NO_MARKS        some questions have no marks                                         3
  PART_SUM        sub-part marks do not add up to the question's marks                 2
  NUMBER_GAP      question numbers skip inside a section (missed question)             4
  NUMBER_DUP      the same section + number appears twice                              4
  BAD_SECTION     section label that is not A-F / 1-6                                  3
  NO_SNAPSHOT     PDF question without a crop                                          3
  CROP_GAP        original text inside the question area not covered by any crop        4
  COVER_MISMATCH  the paper's cover states a question count / total that differs        3
"""
import argparse, collections, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--set", default="dev")
ap.add_argument("--commit", required=True)
ap.add_argument("--content")
ap.add_argument("--report")
ap.add_argument("--json")
args = ap.parse_args()

SEVERITY = {"FAIL": 5, "TOTAL_OVER": 4, "TOTAL_UNDER": 4, "NO_MARKS": 3, "PART_SUM": 2, "NUMBER_GAP": 4, "NUMBER_DUP": 4,
            "BAD_SECTION": 3, "NO_SNAPSHOT": 3, "CROP_GAP": 4, "COVER_MISMATCH": 3}
split = json.load(open(args.split, encoding="utf-8"))
papers = [p for p in split["papers"] if p["set"] in args.set.split(",")]
content = json.load(open(args.content, encoding="utf-8")) if args.content else {}
scan_cache_path = os.path.join(os.path.dirname(__file__), "..", "..", "tmp-fixtures", "scan-cache.json")
scan_cache = json.load(open(scan_cache_path, encoding="utf-8")) if os.path.exists(scan_cache_path) else {}

rows = []
for p in papers:
    key = p["sha"][:12]
    rf = os.path.join(args.results, key + ".result.json")
    if not os.path.exists(rf):
        continue
    r = json.load(open(rf, encoding="utf-8"))
    bf = os.path.join(args.results, key + ".bank.json")
    qs = json.load(open(bf, encoding="utf-8"))["questions"] if os.path.exists(bf) else []
    codes = {}
    n, marks = int(r.get("n") or 0), int(r.get("marks") or 0)
    if r.get("error") or not n:
        codes["FAIL"] = 1
    standard = {"1": 40, "2": 80}.get(p["exam"]) if p["era"] in ("2006-2015", "2016+") and p.get("input_type", "vce") == "vce" and p.get("subject_hint", "?") not in ("Further Mathematics", "General Mathematics", "Foundation Mathematics") else None
    if standard and n:
        if marks > standard:
            codes["TOTAL_OVER"] = marks - standard
        elif marks < standard:
            codes["TOTAL_UNDER"] = standard - marks
    if qs:
        missing = [q for q in qs if q.get("marks") is None]
        if missing:
            codes["NO_MARKS"] = len(missing)
        sums = [q for q in qs if q.get("marks_mismatch") in (True, "True")]
        if sums:
            codes["PART_SUM"] = len(sums)
        by_section = collections.defaultdict(list)
        for q in qs:
            by_section[q.get("section") or ""].append(q.get("question_number"))
        gaps = dups = 0
        for sec, nums in by_section.items():
            ints = [int(x) for x in nums if str(x).isdigit()]
            dups += len(ints) - len(set(ints))
            if ints:
                expected = set(range(min(ints), max(ints) + 1))
                gaps += len(expected - set(ints))
        if gaps:
            codes["NUMBER_GAP"] = gaps
        if dups:
            codes["NUMBER_DUP"] = dups
        bad = [s for s in by_section if s and not re.fullmatch(r"(Section|Part) ([A-F]|[1-6]|I{1,3})", s)]
        if bad:
            codes["BAD_SECTION"] = len(bad)
        if p["format"] == "pdf":
            nosnap = int(r.get("noSnapshot") or 0)
            if nosnap:
                codes["NO_SNAPSHOT"] = nosnap
    if r.get("cover"):
        codes["COVER_MISMATCH"] = 1
    c = content.get(p["rel"]) or {}
    crop = c.get("crop")
    if crop and crop["questions"] - crop["complete_questions"] > 0:
        codes["CROP_GAP"] = crop["questions"] - crop["complete_questions"]
    rows.append({"rel": p["rel"], "publisher": p["publisher"], "era": p["era"], "format": p["format"],
                 "scan": scan_cache.get(p["sha"], "word" if p["format"] == "docx" else "unknown"),
                 "input_type": p.get("input_type", "vce"), "n": n, "marks": marks, "codes": codes, "ms": int(r.get("ms") or 0)})

# Cluster only VCE exam papers; unsupported formats and non-exam inputs (reports) are counted separately.
excluded = collections.Counter(r["input_type"] for r in rows if r["input_type"] != "vce")
all_rows, rows = rows, [r for r in rows if r["input_type"] == "vce"]
clusters = []
for code, sev in SEVERITY.items():
    hit = [r for r in rows if code in r["codes"]]
    if not hit:
        continue
    def dist(field):
        return dict(collections.Counter(r[field] for r in hit).most_common(6))
    clusters.append({"code": code, "severity": sev, "papers": len(hit), "share": round(100 * len(hit) / max(1, len(rows)), 1),
                     "instances": sum(r["codes"][code] for r in hit), "benefit": len(hit) * sev,
                     "publisher": dist("publisher"), "era": dist("era"), "format": dist("format"), "scan": dist("scan"),
                     "input_type": dist("input_type"), "examples": [r["rel"] for r in sorted(hit, key=lambda r: -r["codes"][code])[:8]]})
clusters.sort(key=lambda c: -c["benefit"])
clean = sum(1 for r in rows if not r["codes"])
summary = {"commit": args.commit, "set": args.set, "split": os.path.basename(args.split), "papers": len(rows), "clean_papers": clean, "excluded": dict(excluded),
           "clusters": clusters, "co_occurrence": dict(collections.Counter("+".join(sorted(r["codes"])) for r in rows if len(r["codes"]) > 1).most_common(10))}
if args.json:
    json.dump({**summary, "papers_detail": rows}, open(args.json, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)

md = [f"# 错误分析：{args.set}（`{args.commit}`）", "",
      f"- 清单 `{summary['split']}`；{len(rows)} 份 VCE 试卷，没有任何错误信号的 {clean} 份（{round(100 * clean / max(1, len(rows)), 1)}%）。另有不参与聚类的输入：{dict(excluded) or '无'}。",
      "- 信号都是不需要标注的结构约束或与原卷的对照，见 `tools/corpus/error_analysis.py` 开头。收益 = 影响卷数 × 严重度，用来排下一轮的优先级。", "",
      "| 排名 | 错误类型 | 严重度 | 影响卷数 | 占比% | 实例数 | 收益 | 主要出版方 | 主要年代 | 格式 / 扫描 |", "|---:|---|---:|---:|---:|---:|---:|---|---|---|"]
for i, c in enumerate(clusters, 1):
    top = lambda d: "、".join(f"{k} {v}" for k, v in list(d.items())[:3])
    md.append(f"| {i} | {c['code']} | {c['severity']} | {c['papers']} | {c['share']} | {c['instances']} | {c['benefit']} | {top(c['publisher'])} | {top(c['era'])} | {top(c['format'])} / {top(c['scan'])} |")
md += ["", "### 每类的例子（文件名，可直接复现）", ""]
for c in clusters:
    md.append(f"- **{c['code']}**：" + "；".join(c["examples"][:5]))
md += ["", "### 同时出现的错误组合", ""] + [f"- {k}：{v} 份" for k, v in summary["co_occurrence"].items()]
text = "\n".join(md) + "\n"
if args.report:
    open(args.report, "w", encoding="utf-8", newline="\n").write(text)
print(text)

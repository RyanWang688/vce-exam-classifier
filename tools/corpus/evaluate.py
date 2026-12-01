"""Evaluate a corpus run against independently annotated ground truth, with breakdowns.

Usage:
  python -I evaluate.py --results <run dir> --split <split json> --gt <ground-truth txt> --set val \
      --corpus <corpus dir> [--nested <dir>] --commit <git commit of the code that produced the run> \
      [--label <name>] [--report docs/eval/<name>.md] [--history docs/eval/history.json]

Measured against ground truth (only papers that have annotations):
  main-question precision / recall / F1, question marks accuracy, sub-part accuracy (papers annotated with
  parts: complete), total-marks match, subject accuracy.
Measured on every paper of the set (no ground truth needed):
  processing time, failure rate (error or no questions), review rate, and a proxy: total marks equal to the
  standard VCE total (Exam 1 = 40, Exam 2 = 80, papers from 2006 on). The proxy is NOT accuracy: a paper can
  hit the total with wrong questions.
Not measured yet (reported as unverified): crop completeness, question-text accuracy, CER / WER, formula
  semantic accuracy, figure completeness, strict topic accuracy.
Results from different code versions must not be mixed: every result file can carry a "version" field;
the commit given here is recorded with the metrics.
"""
import argparse, collections, datetime, difflib, glob, json, math, os, re, statistics, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--gt")
ap.add_argument("--set", default="val")
ap.add_argument("--corpus", required=True)
ap.add_argument("--nested")
ap.add_argument("--commit", required=True)
ap.add_argument("--label", default="")
ap.add_argument("--report")
ap.add_argument("--history")
ap.add_argument("--scan-cache", default=os.path.join(os.path.dirname(__file__), "..", "..", "tmp-fixtures", "scan-cache.json"))
args = ap.parse_args()

split = json.load(open(args.split, encoding="utf-8"))
papers = [p for p in split["papers"] if args.set == "all" or p["set"] in args.set.split(",")]  # "dev,val": several sets


# ---------- ground truth ----------
def parse_gt(path):
    gt = {}
    current = None
    for raw in open(path, encoding="utf-8"):
        line = raw.strip()
        if not line or line.startswith("#") and not line.startswith("## "):
            continue
        if line.startswith("## "):
            current = {"rel": line[3:].strip(), "questions": [], "parts_complete": False}
            gt[current["rel"]] = current
            continue
        if line.startswith("subject:"):
            for item in line.split(";"):
                k, _, v = item.partition(":")
                current[k.strip()] = v.strip()
            current["total"] = int(current["total"]) if current.get("total") else None
            continue
        if line.startswith("source:"):
            current["parts_complete"] = "parts: complete" in line
            continue
        m = re.match(r"^([A-Z]|-)(\d+)(?:-(\d+))?:\s*(\d+)\s*(?:\[(.*)\])?", line)
        if not m:
            raise ValueError(f"bad ground-truth line in {current and current['rel']}: {line}")
        section, start, end, marks, parts = m.groups()
        for n in range(int(start), int(end or start) + 1):
            items = []
            if parts and n == int(start):
                for part in parts.split(","):
                    label, _, value = part.strip().rpartition(" ")
                    items.append({"label": label, "marks": None if value == "?" else int(value)})
            current["questions"].append({"section": section, "number": str(n), "marks": int(marks), "parts": items})
    return gt


gt = parse_gt(args.gt) if args.gt else {}


# ---------- predictions ----------
def load_prediction(sha):
    key = sha[:12]
    result_path = os.path.join(args.results, f"{key}.result.json")
    if not os.path.exists(result_path):
        return None
    result = json.load(open(result_path, encoding="utf-8"))
    bank_path = os.path.join(args.results, f"{key}.bank.json")
    questions = json.load(open(bank_path, encoding="utf-8"))["questions"] if os.path.exists(bank_path) else []
    return result, questions


def norm_section(value):
    if not value:
        return ""
    last = str(value).strip().split()[-1].upper()
    return {"1": "A", "2": "B", "3": "C", "I": "A", "II": "B", "III": "C"}.get(last, last[-1:])


def norm_label(label):
    return re.sub(r"[^a-z.]", "", str(label).lower())


def keys(items, use_section):
    return [f"{s if use_section else ''}|{n}" for s, n in items]


# ---------- scan quality ----------
cache = json.load(open(args.scan_cache, encoding="utf-8")) if os.path.exists(args.scan_cache) else {}


def scan_kind(p):
    if p["format"] != "pdf":
        return "word"
    if p["sha"] in cache:
        return cache[p["sha"]]
    root = args.nested if p.get("base") == "nested" and args.nested else args.corpus if p.get("base", "corpus") == "corpus" else os.path.join(os.path.dirname(args.corpus), p["base"])
    try:
        import pdfplumber
        with pdfplumber.open(os.path.join(root, p["rel"])) as pdf:
            pages = pdf.pages[: min(len(pdf.pages), 8)]
            chars = [len((page.extract_text() or "").strip()) for page in pages]
        words = sum(chars) / max(1, len(chars))
        kind = "text" if words >= 300 else "scan"
    except Exception:
        kind = "unknown"
    cache[p["sha"]] = kind
    return kind


# ---------- evaluate ----------
rows = []
for p in papers:
    loaded = load_prediction(p["sha"])
    row = {"rel": p["rel"], "publisher": p["publisher"], "era": p["era"], "format": p["format"], "exam": p["exam"], "scan": scan_kind(p),
           # v1 manifests have no input_type; SACE (South Australia) is the one format the rules pipeline does not support.
           "input_type": p.get("input_type") or ("unsupported:sace" if p["publisher"] == "sace" else "vce")}
    if not loaded:
        row["missing"] = True
        rows.append(row)
        continue
    result, questions = loaded
    row.update({"ms": result.get("ms", 0), "error": bool(result.get("error")), "n": result.get("n", 0), "marks": result.get("marks", 0),
                "review": result.get("review", 0), "version": result.get("version"), "subject_pred": (result.get("paper") or {}).get("subject")})
    years_ok = p["era"] in ("2006-2015", "2016+")
    # 40/80 is the Methods / Specialist standard; Further, General and Foundation papers have other totals (not used).
    standard = {"1": 40, "2": 80}.get(p["exam"]) if years_ok and p.get("subject_hint", "?") not in ("Further Mathematics", "General Mathematics", "Foundation Mathematics") and p.get("input_type", "vce") == "vce" else None
    row["proxy_total_ok"] = None if standard is None or row["error"] else row["marks"] == standard
    truth = gt.get(p["rel"])
    if truth:
        use_section = any(q["section"] != "-" for q in truth["questions"])
        want = [(q["section"], q["number"]) for q in truth["questions"]]
        got_q = [q for q in questions]
        got = [(norm_section(q.get("section")), str(q.get("question_number"))) for q in got_q]
        a, b = keys(want, use_section), keys(got, use_section)
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        pairs = [(i + k, j + k) for i, j, size in sm.get_matching_blocks() for k in range(size)]
        tp = len(pairs)
        row.update({"gt": True, "tp": tp, "fp": len(b) - tp, "fn": len(a) - tp})
        row["marks_ok"] = sum(1 for i, j in pairs if got_q[j].get("marks") == truth["questions"][i]["marks"])
        row["marks_n"] = len(a)
        total_pred = sum(q.get("marks") or 0 for q in got_q)
        row["total_ok"] = total_pred == truth["total"]
        row["subject_ok"] = row["subject_pred"] == truth.get("subject")
        if truth["parts_complete"]:
            ok = 0
            for i, j in pairs:
                want_parts = [(norm_label(x["label"]), x["marks"]) for x in truth["questions"][i]["parts"]]
                got_parts = [(norm_label(x.get("label")), x.get("marks")) for x in got_q[j].get("sub_parts") or []]
                # a parent label without marks ("a" above "a.i") is a heading, not a part
                got_leaves = [x for x in got_parts if not any(y[0].startswith(x[0] + ".") for y in got_parts)]
                same = [w[0] for w in want_parts] == [g[0] for g in got_leaves] and all(w[1] is None or w[1] == g[1] for w, g in zip(want_parts, got_leaves))
                ok += same
            row["parts_ok"], row["parts_n"] = ok, len(a)
    rows.append(row)

if args.scan_cache:
    os.makedirs(os.path.dirname(os.path.abspath(args.scan_cache)), exist_ok=True)
    json.dump(cache, open(args.scan_cache, "w", encoding="utf-8"))


def pct(a, b):
    return None if not b else round(100 * a / b, 1)


def summarise(items):
    done = [r for r in items if not r.get("missing")]
    g = [r for r in done if r.get("gt")]
    tp, fp, fn = sum(r["tp"] for r in g), sum(r["fp"] for r in g), sum(r["fn"] for r in g)
    precision, recall = pct(tp, tp + fp), pct(tp, tp + fn)
    f1 = None if not precision or not recall else round(2 * precision * recall / (precision + recall), 1)
    proxy = [r for r in done if r.get("proxy_total_ok") is not None]
    parts = [r for r in g if "parts_n" in r]
    times = [r["ms"] for r in done if r.get("ms")]
    return {
        "papers": len(items), "processed": len(done), "with_gt": len(g),
        "question_precision": precision, "question_recall": recall, "question_f1": f1,
        "question_marks_accuracy": pct(sum(r["marks_ok"] for r in g), sum(r["marks_n"] for r in g)),
        "subpart_accuracy": pct(sum(r["parts_ok"] for r in parts), sum(r["parts_n"] for r in parts)),
        "subpart_papers": len(parts),
        "total_match_gt": pct(sum(r["total_ok"] for r in g), len(g)),
        "subject_accuracy": pct(sum(r["subject_ok"] for r in g), len(g)),
        "proxy_standard_total": pct(sum(r["proxy_total_ok"] for r in proxy), len(proxy)), "proxy_papers": len(proxy),
        "failure_rate": pct(sum(1 for r in done if r["error"] or not r["n"]), len(done)),
        "review_rate_questions": pct(sum(r["review"] for r in done), sum(r["n"] for r in done)),
        "mean_seconds": round(statistics.mean(times) / 1000, 1) if times else None,
        "median_seconds": round(statistics.median(times) / 1000, 1) if times else None,
    }


# Leave-One-Publisher-Out view: a rule system cannot be retrained without one publisher, so generalisation
# to unknown layouts is measured on publishers that have no paper in the development set at all.
dev_publishers = collections.Counter(p["publisher"] for p in split["papers"] if p["set"] == "dev")
for r in rows:
    r["publisher_in_dev"] = "开发集里有这个出版方" if dev_publishers.get(r["publisher"]) and r["publisher"] != "?" else "开发集里没有（未知排版）"
overall = summarise(rows)
# Unsupported inputs stay in "overall" (all inputs); the VCE scope is reported next to it, never instead of it.
overall_vce = summarise([r for r in rows if r["input_type"] == "vce"])
breakdowns = {}
for field in ("input_type", "publisher_in_dev", "publisher", "era", "format", "scan", "exam"):
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r[field]].append(r)
    breakdowns[field] = {k: summarise(v) for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))}
versions = collections.Counter(r.get("version") or "unrecorded" for r in rows if not r.get("missing"))

# Crop completeness, prose CER/WER (text PDFs, Word) and Word formula structure are measured by content_eval.py.
UNVERIFIED = ["扫描件的裁图完整性和 CER / WER", "PDF 公式", "公式完全语义等价", "图表提取完整性", "知识点严格分类准确率"]
entry = {"date": datetime.date.today().isoformat(), "label": args.label, "set": args.set, "commit": args.commit,
         "results": os.path.basename(os.path.normpath(args.results)), "result_versions": dict(versions),
         "split": os.path.basename(args.split), "split_version": split.get("version", 1),
         "overall": overall, "overall_vce": overall_vce, "breakdowns": breakdowns, "unverified": UNVERIFIED}

COLS = [("papers", "卷数"), ("processed", "已跑"), ("with_gt", "有标注"), ("question_f1", "主问题F1"), ("question_precision", "P"), ("question_recall", "R"),
        ("question_marks_accuracy", "题分值"), ("subpart_accuracy", "小问"), ("total_match_gt", "总分(标注)"), ("subject_accuracy", "科目"),
        ("proxy_standard_total", "总分=40/80(代理)"), ("failure_rate", "失败率"), ("review_rate_questions", "复核率"), ("mean_seconds", "平均秒")]


def table(title, data):
    lines = [f"### {title}", "", "| 分组 | " + " | ".join(c[1] for c in COLS) + " |", "|---|" + "---:|" * len(COLS)]
    for name, s in data.items():
        lines.append(f"| {name} | " + " | ".join("—" if s[c[0]] is None else str(s[c[0]]) for c in COLS) + " |")
    return "\n".join(lines)


md = [f"# 评估：{args.label or args.set}", "",
      f"- 数据集划分：`{entry['split']}`（版本 {entry['split_version']}）",
      f"- 日期：{entry['date']}；数据集：{args.set}；代码版本：`{args.commit}`；结果目录：`{entry['results']}`",
      f"- 结果里记录的版本：{dict(versions)}（没有记录的是加版本号之前跑的，以上面的提交为准）",
      f"- 标准标注：{len([r for r in rows if r.get('gt')])} 份（{args.gt}）。百分比都是 0–100；“—” 表示没有可算的样本。",
      "- “总分=40/80（代理）”只说明总分对上了，不说明每道题都切对了，不能当准确率。", "",
      table("总体（全部输入 / VCE 支持范围；SACE 等不支持的格式只从后者排除，不删除）", {"全部输入": overall, "VCE 支持范围": overall_vce})]
for field, title in (("input_type", "按输入类型"), ("publisher_in_dev", "未知出版方（Leave-One-Publisher-Out 视角）"), ("publisher", "按出版方"), ("era", "按年代"), ("format", "按文件格式"), ("scan", "按扫描情况（文字层每页字数 ≥ 300 为文字版）"), ("exam", "按第几卷")):
    md += ["", table(title, breakdowns[field])]
md += ["", "### 未验证的指标", "", "以下指标还没有可靠的标准答案，不报告数值：" + "、".join(UNVERIFIED) + "。补测方法见 `docs/eval/README.md`。"]
if args.gt:
    md += ["", "### 有标注的卷子", "", "| 卷子 | 题 TP/FP/FN | 题分值对 | 小问对 | 总分对 | 科目对 |", "|---|---|---|---|---|---|"]
    for r in rows:
        if r.get("gt"):
            md.append(f"| {r['rel']} | {r['tp']}/{r['fp']}/{r['fn']} | {r['marks_ok']}/{r['marks_n']} | "
                      f"{str(r['parts_ok']) + '/' + str(r['parts_n']) if 'parts_n' in r else '—'} | {'是' if r['total_ok'] else '否'} | {'是' if r['subject_ok'] else '否'} |")
text = "\n".join(md) + "\n"
if args.report:
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    open(args.report, "w", encoding="utf-8", newline="\n").write(text)
if args.history:
    history = json.load(open(args.history, encoding="utf-8")) if os.path.exists(args.history) else []
    history.append(entry)
    json.dump(history, open(args.history, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print(text)

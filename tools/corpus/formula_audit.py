"""Root-cause audit of formula problems (records flagged formula-unparsed), with breakdowns and a review sample.

Usage: python -I formula_audit.py --results <run dir> --split <split json> --set dev [--report <md>] [--sample <n> --sample-out <dir>]

Every formula problem the parser records (question.math_problems) comes from one detector in index.html; each
detector is mapped to a root-cause category (the parser's own words are kept as "detector"). A question can
have several. Counts are given per category with publisher / format / era / text-source breakdowns, plus
structural LaTeX checks the parser does not run itself (unbalanced braces / delimiters, replacement glyphs).
--sample writes, for a stratified random sample, the question crop and the extracted text side by side
(local only: contains exam content) so a person can judge whether each flag is a real error.
"""
import argparse, collections, json, os, random, re, shutil, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--set", default="dev")
ap.add_argument("--report")
ap.add_argument("--sample", type=int, default=0)
ap.add_argument("--sample-out")
ap.add_argument("--seed", type=int, default=5)
args = ap.parse_args()

# detector text (index.html) -> (category, what it means, severity 1-5)
DETECTORS = {
    "可能有没认出来的分数": ("fraction_structure_lost", "unused short horizontal rule with glyphs above and below: a fraction bar not built into \\frac (heuristic)", 4),
    "图片公式请对照截图": ("ocr_image_formula", "formula rebuilt from OCR glyphs of an image / outline page", 3),
    "上下标没有对应的字符": ("script_structure_uncertain", "superscript / subscript glyph with no unicode mapping: script placement guessed", 4),
    "扫描或无法解析的公式": ("ocr_no_math_structure", "scan path: OCR text only, no formula structure at all", 3),
    "有无法识别的符号": ("glyph_mapping_error", "PDF font glyph without a unicode mapping (custom math font / encoding)", 4),
    "有没认出来的竖线": ("vertical_bar_structure", "unused vertical rule: |x|, Pr(A|B), determinant or evaluation bar not recognised", 3),
    "公式解析失败": ("latex_serialisation_error", "the produced LaTeX does not render (KaTeX)", 4),
    "括号没有配对": ("delimiter_pairing", "stretched bracket pieces could not be paired (matrices, piecewise, large brackets)", 3),
    "根号范围不确定": ("radical_extent_uncertain", "radical sign found but its extent is uncertain (\\surd kept)", 4),
    "题号是推断的": ("not_a_formula_problem", "question number was inferred: a structure note stored among formula problems", 0),
}
LATEX = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]", re.S)


def latex_damage(text):
    if "�" in text or "(cid:" in text:
        return "replacement_glyph"
    depth = 0
    for piece in LATEX.findall(text):
        for ch in piece:
            depth += ch == "{"
            depth -= ch == "}"
            if depth < 0:
                return "unbalanced_brace"
        if depth:
            return "unbalanced_brace"
    if text.count("\\(") != text.count("\\)") or text.count("\\[") != text.count("\\]"):
        return "unbalanced_delimiters"
    return None


split = json.load(open(args.split, encoding="utf-8"))
scan_cache = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "tmp-fixtures", "scan-cache.json"), encoding="utf-8"))
rows = []
for p in split["papers"]:
    if p["set"] not in args.set.split(",") or p.get("input_type", "vce") != "vce":
        continue
    bf = os.path.join(args.results, p["sha"][:12] + ".bank.json")
    if not os.path.exists(bf):
        continue
    bank = json.load(open(bf, encoding="utf-8"))
    ocr_pages = {n for n, pg in (bank["paper"].get("crop") or {}).get("pages", []) if pg.get("ocrPage")}
    snaps = {a["owner"]: a["file"] for a in bank.get("assets", []) if a.get("kind") == "snapshot"}
    for q in bank["questions"]:
        text = "\n".join([q.get("text") or ""] + [x.get("text") or "" for x in q.get("sub_parts") or []])
        pages = {r["page"] for r in (q.get("crop") or {}).get("regions") or []}
        source = "docx" if p["format"] == "docx" else ("ocr" if pages and pages <= ocr_pages else "mixed" if pages & ocr_pages else "text-layer")
        cats = sorted({DETECTORS.get(m, ("other:" + m[:20], "", 2))[0] for m in q.get("math_problems") or []})
        damage = latex_damage(text)
        if damage:
            cats.append("latex_" + damage)
        n_formulas = len(LATEX.findall(text))
        rows.append({"rel": p["rel"], "publisher": p["publisher"], "format": p["format"], "era": p["era"], "source": source,
                     "scan": scan_cache.get(p["sha"], "word" if p["format"] == "docx" else "unknown"), "cats": cats,
                     "formulas": n_formulas, "q": f"{q.get('section') or ''} {q.get('question_number')}",
                     "snapshot": os.path.join(args.results, snaps[q["source_id"]]) if q.get("source_id") in snaps else None, "text": text})

total_q = len(rows)
with_formula = sum(1 for r in rows if r["formulas"])
flagged = [r for r in rows if any(c != "not_a_formula_problem" for c in r["cats"])]
cat_count = collections.Counter(c for r in rows for c in set(r["cats"]))
md = [f"# 公式问题根因审计：{args.set}", "",
      f"- {total_q} 道 VCE 试卷题，含公式的 {with_formula} 道；有公式问题标记的 {len(flagged)} 道（{round(100 * len(flagged) / max(1, total_q), 1)}%）。",
      "- 类别来自解析器记录问题的检测点（见 `tools/corpus/formula_audit.py` 的 DETECTORS），外加解析器自己不查的 LaTeX 结构损坏（花括号、分隔符、替换字符）。",
      "- 这些是**检测信号**，不等于确认的错误；每类的真实错误率见下方人工抽查。", "",
      "| 类别 | 题数 | 含义 | 严重度 | 文字来源 | 格式 | 年代 | 主要出版方 |", "|---|---:|---|---:|---|---|---|---|"]
for cat, n in cat_count.most_common():
    hit = [r for r in rows if cat in r["cats"]]
    meaning, sev = next(((m, s) for d, (c, m, s) in DETECTORS.items() if c == cat), ("parser output LaTeX damaged (checked independently of the parser)" if cat.startswith("latex_") else "", 4))
    dist = lambda f: "、".join(f"{k} {v}" for k, v in collections.Counter(r[f] for r in hit).most_common(3))
    md.append(f"| {cat} | {n} | {meaning} | {sev} | {dist('source')} | {dist('format')} | {dist('era')} | {dist('publisher')} |")
co = collections.Counter("+".join(r["cats"]) for r in flagged if len(r["cats"]) > 1)
md += ["", "### 常见组合", ""] + [f"- {k}：{v}" for k, v in co.most_common(8)]
text = "\n".join(md) + "\n"
print(text)
if args.report:
    open(args.report, "w", encoding="utf-8", newline="\n").write(text)

if args.sample and args.sample_out:
    rng = random.Random(args.seed)
    os.makedirs(args.sample_out, exist_ok=True)
    picked = []
    for cat, _ in cat_count.most_common():
        pool = [r for r in rows if cat in r["cats"] and r["snapshot"] and r not in picked]
        picked += [dict(r, sample_cat=cat) for r in rng.sample(pool, min(args.sample, len(pool)))]
    with open(os.path.join(args.sample_out, "sample.md"), "w", encoding="utf-8") as f:
        for i, r in enumerate(picked):
            img = f"{i:03d}.jpg"
            shutil.copy(r["snapshot"], os.path.join(args.sample_out, img))
            f.write(f"## {i:03d} [{r['sample_cat']}] {r['rel']} Q{r['q']} ({r['source']})\n![]({img})\n\n```\n{r['text'][:1500]}\n```\n\n")
    print(f"sample: {len(picked)} questions written to {args.sample_out}")

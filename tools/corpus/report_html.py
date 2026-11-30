"""Build the comparison report page (HTML) from docs/eval/history.json.

Usage: python -I report_html.py --history docs/eval/history.json --labels "<a>" "<b>" ["<c>"] \
           --corpus-label "<full-corpus baseline label>" --changes <compare json> [<compare json> ...] --out <file.html>
The page contains metrics, file names and question counts only; no exam text.
"""
import argparse, html, json

ap = argparse.ArgumentParser()
ap.add_argument("--history", required=True)
ap.add_argument("--labels", nargs="+", required=True)
ap.add_argument("--corpus-label")
ap.add_argument("--changes", nargs="*", default=[])
ap.add_argument("--out", required=True)
args = ap.parse_args()

history = json.load(open(args.history, encoding="utf-8"))
pick = lambda label: [h for h in history if h["label"] == label][-1]
runs = [pick(l) for l in args.labels]
corpus = pick(args.corpus_label) if args.corpus_label else None
changes = [json.load(open(p, encoding="utf-8")) for p in args.changes]
e = html.escape

TARGETS = {"question_f1": 99.5, "subpart_accuracy": 99, "question_marks_accuracy": 99, "total_match_gt": 99}
METRICS = [
    ("question_f1", "主问题切分 F1", "标注"), ("question_precision", "主问题 Precision", "标注"), ("question_recall", "主问题 Recall", "标注"),
    ("question_marks_accuracy", "题分值准确率", "标注"), ("subpart_accuracy", "小问识别准确率", "标注"),
    ("total_match_gt", "整卷总分匹配", "标注"), ("subject_accuracy", "科目准确率", "标注"),
    ("proxy_standard_total", "总分 = 40/80", "代理"), ("failure_rate", "失败率", "全部"),
    ("review_rate_questions", "需人工复核的题", "全部"), ("mean_seconds", "平均耗时（秒/份）", "全部"),
]
LOWER = {"failure_rate", "review_rate_questions", "mean_seconds"}


def fmt(v, key):
    if v is None:
        return "—"
    return f"{v:.1f}" + ("" if key == "mean_seconds" else "%")


def trend(key, a, b):
    if a is None or b is None or abs(b - a) < 0.05:
        return "same", "持平"
    good = (b < a) if key in LOWER else (b > a)
    return ("up", f"{'+' if b > a else ''}{b - a:.1f}") if good else ("down", f"{'+' if b > a else ''}{b - a:.1f}")


rows = []
for key, name, kind in METRICS:
    vals = [r["overall"].get(key) for r in runs]
    cls, text = trend(key, vals[0], vals[-1])
    target = TARGETS.get(key)
    status = "" if target is None or vals[-1] is None else ("met" if vals[-1] >= target else "miss")
    rows.append(f"<tr><th scope=\"row\">{e(name)}<span class=\"kind\">{e(kind)}</span></th>"
                + "".join(f"<td>{fmt(v, key)}</td>" for v in vals)
                + f"<td class=\"delta {cls}\">{e(text)}</td>"
                + f"<td>{'' if target is None else '≥' + str(target) + '%'}{' <span class=\"pill ' + status + '\">' + ('达标' if status == 'met' else '未达标') + '</span>' if status else ''}</td></tr>")

head_cols = "".join(f"<th scope=\"col\">{e(r['label'])}<span class=\"commit\">{e(r['commit'])}</span></th>" for r in runs)


def group_table(field, title, note=""):
    last, first = runs[-1]["breakdowns"].get(field, {}), runs[0]["breakdowns"].get(field, {})
    body = []
    for name, s in last.items():
        old = first.get(name, {})
        f1 = s.get("question_f1")
        proxy, proxy_old = s.get("proxy_standard_total"), old.get("proxy_standard_total")
        bar = "" if proxy is None else f"<span class=\"bar\"><span style=\"width:{proxy}%\"></span></span>"
        body.append(f"<tr><th scope=\"row\">{e(str(name))}</th><td>{s['papers']}</td><td>{s['with_gt']}</td><td>{fmt(f1, 'x')}</td>"
                    f"<td>{fmt(s.get('question_marks_accuracy'), 'x')}</td><td class=\"barcell\">{bar}{fmt(proxy, 'x')}"
                    f"{'' if proxy is None or proxy_old is None or abs(proxy - proxy_old) < 0.05 else ' <span class=\"small\">（基准 ' + fmt(proxy_old, 'x') + '）</span>'}</td>"
                    f"<td>{fmt(s.get('failure_rate'), 'x')}</td><td>{fmt(s.get('mean_seconds'), 'mean_seconds')}</td></tr>")
    return (f"<section class=\"group\"><h3>{e(title)}</h3>{('<p class=\"note\">' + e(note) + '</p>') if note else ''}<div class=\"scroll\"><table class=\"grid\">"
            "<thead><tr><th scope=\"col\">分组</th><th scope=\"col\">卷数</th><th scope=\"col\">有标注</th><th scope=\"col\">主问题 F1</th>"
            "<th scope=\"col\">题分值</th><th scope=\"col\">总分 = 40/80</th><th scope=\"col\">失败率</th><th scope=\"col\">秒/份</th></tr></thead><tbody>"
            + "".join(body) + "</tbody></table></div></section>")


groups = "".join([
    group_table("scan", "按扫描情况", "文字版：PDF 前 8 页文字层平均每页 300 字以上；Word 单列。"),
    group_table("format", "按文件格式"),
    group_table("era", "按年代"),
    group_table("exam", "按第几卷"),
    group_table("publisher_in_dev", "未知出版方", "开发集里一份都没有的出版方，衡量对陌生排版的泛化。样本很少，只作参考。"),
    group_table("publisher", "按出版方", "NEAP、TSFX 几乎全部在开发集，这两家在验证集里的样本不代表新卷子。"),
])

change_rows = []
for c in changes:
    for item in c["changes"]:
        b, a = item["before"], item["after"]
        change_rows.append(f"<tr><td>{e(c['before']['commit'])} → {e(c['after']['commit'])}</td><td class=\"file\">{e(item['rel'])}</td>"
                           f"<td>{b['n']} 题 {b['marks']} 分{' · 出错' if b['error'] else ''}</td><td>{a['n']} 题 {a['marks']} 分{' · 出错' if a['error'] else ''}</td></tr>")

corpus_block = ""
if corpus:
    pubs = corpus["breakdowns"]["publisher"]
    items = []
    for name, s in pubs.items():
        p = s.get("proxy_standard_total")
        items.append(f"<tr><th scope=\"row\">{e(str(name))}</th><td>{s['papers']}</td><td class=\"barcell\">"
                     f"{'' if p is None else '<span class=\"bar\"><span style=\"width:' + str(p) + '%\"></span></span>'}{fmt(p, 'x')}</td>"
                     f"<td>{fmt(s.get('failure_rate'), 'x')}</td><td>{fmt(s.get('mean_seconds'), 'mean_seconds')}</td></tr>")
    o = corpus["overall"]
    corpus_block = (f"<section><h2>全部语料的基准（{e(corpus['commit'])}，{o['papers']} 份）</h2>"
                    f"<p>没有标准标注的卷子只能看代理指标：2006 年以后的 Exam 1 / Exam 2 总分是否等于 40 / 80。总体 {fmt(o['proxy_standard_total'], 'x')}，"
                    f"失败率 {fmt(o['failure_rate'], 'x')}，平均 {fmt(o['mean_seconds'], 'mean_seconds')} 秒一份。这里包括开发集，所以比验证集乐观。</p>"
                    "<div class=\"scroll\"><table class=\"grid\"><thead><tr><th scope=\"col\">出版方</th><th scope=\"col\">卷数</th><th scope=\"col\">总分 = 40/80</th>"
                    "<th scope=\"col\">失败率</th><th scope=\"col\">秒/份</th></tr></thead><tbody>" + "".join(items) + "</tbody></table></div></section>")

last = runs[-1]["overall"]
page = f"""<title>切题质量对比</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Mono:wght@400;600&family=Noto+Sans+SC:wght@400;600;700&display=swap">
<style>
/* Layout: one reading column; the scorecard table first, groups below, each wide table scrolls in its own box. */
:root {{
  --bg: #f6f7f5; --panel: #ffffff; --ink: #1d2421; --muted: #5e6b65; --line: #d9dfdb;
  --accent: #1f6f5c; --good: #1f7a46; --bad: #b3412c; --bar: #9fc7b9;
  --sans: "IBM Plex Sans", "Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, "Cascadia Mono", Consolas, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #141917; --panel: #1b2220; --ink: #e3e9e6; --muted: #95a39d; --line: #2c3632;
  --accent: #6cc3a6; --good: #6fcf97; --bad: #f08a72; --bar: #2f6b58; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --bg: #141917; --panel: #1b2220; --ink: #e3e9e6; --muted: #95a39d; --line: #2c3632;
  --accent: #6cc3a6; --good: #6fcf97; --bad: #f08a72; --bar: #2f6b58; color-scheme: dark; }}
body {{ background: var(--bg); color: var(--ink); font: 15px/1.6 var(--sans); }}
main {{ max-width: 980px; margin: 0 auto; padding-block: 32px 64px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); display: grid; gap: 28px; }}
h1 {{ font-size: 1.7rem; line-height: 1.25; margin: 0; text-wrap: balance; }}
h2 {{ font-size: 1.15rem; margin: 0 0 8px; }}
h3 {{ font-size: 0.95rem; margin: 0 0 6px; }}
p {{ margin: 0 0 8px; max-width: 70ch; }}
.eyebrow {{ font: 600 12px/1 var(--mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--accent); margin-bottom: 8px; }}
.lede {{ color: var(--muted); }}
.facts {{ display: flex; flex-wrap: wrap; gap: 8px 20px; font: 13px var(--mono); color: var(--muted); margin-top: 10px; }}
.panel {{ background: var(--panel); border: 1px solid var(--line); border-radius: 6px; padding: 18px; min-width: 0; }}
.scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }}
th, td {{ text-align: right; padding: 7px 10px; border-bottom: 1px solid var(--line); white-space: nowrap; }}
th:first-child, td:first-child {{ text-align: left; }}
thead th {{ font-size: 12px; color: var(--muted); font-weight: 600; vertical-align: bottom; }}
tbody th {{ font-weight: 600; }}
.commit {{ display: block; font: 11px var(--mono); color: var(--muted); font-weight: 400; }}
.kind {{ margin-left: 8px; font: 11px var(--mono); color: var(--muted); font-weight: 400; }}
.delta.up {{ color: var(--good); font-weight: 600; }}
.delta.down {{ color: var(--bad); font-weight: 600; }}
.delta.same {{ color: var(--muted); }}
.pill {{ display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 999px; margin-left: 6px; border: 1px solid currentColor; }}
.pill.met {{ color: var(--good); }}
.pill.miss {{ color: var(--bad); }}
.grid {{ font-size: 13px; }}
.barcell {{ min-width: 150px; }}
.bar {{ display: inline-block; width: 80px; height: 8px; background: var(--line); border-radius: 4px; margin-right: 8px; vertical-align: middle; overflow: hidden; }}
.bar span {{ display: block; height: 100%; background: var(--bar); }}
.small {{ color: var(--muted); font-size: 12px; }}
.note {{ color: var(--muted); font-size: 13px; }}
.groups {{ display: grid; gap: 22px; }}
.file {{ font-family: var(--mono); font-size: 12px; white-space: normal; text-align: left; }}
ul {{ margin: 0; padding-left: 20px; max-width: 75ch; }}
li {{ margin-bottom: 6px; }}
code {{ font-family: var(--mono); font-size: 0.9em; }}
</style>
<main>
<header>
  <div class="eyebrow">VCE 试卷分类器 · 切题质量</div>
  <h1>验证集上的切题质量：基准和两轮优化</h1>
  <p class="lede">同一批验证集卷子，用三个代码版本各跑一遍。带“标注”的指标对照人工标准答案计算，“代理”和“全部”不需要标注。</p>
  <div class="facts"><span>验证集 {last['papers']} 份</span><span>其中有标准标注 {last['with_gt']} 份</span><span>划分清单 split-2026-12-01（冻结）</span><span>{e(runs[-1]['date'])}</span></div>
</header>

<section class="panel">
  <h2>总体指标</h2>
  <div class="scroll"><table>
    <thead><tr><th scope="col">指标</th>{head_cols}<th scope="col">变化（首→末）</th><th scope="col">目标</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table></div>
  <p class="note">小问准确率只算标注了全部小问的卷子（{runs[-1]['overall']['subpart_papers']} 份）。“总分 = 40/80” 只说明总分对上，不代表每道题都切对。</p>
</section>

<section>
  <h2>分组结果（最新版本，括号里是基准）</h2>
  <div class="groups">{groups}</div>
</section>

<section class="panel">
  <h2>结果有变化的验证集卷子</h2>
  <p class="note">只列题数或总分变了的卷子。验证集的卷子不逐份调试。</p>
  <div class="scroll"><table class="grid"><thead><tr><th scope="col">版本</th><th scope="col">卷子</th><th scope="col">之前</th><th scope="col">之后</th></tr></thead>
  <tbody>{''.join(change_rows) or '<tr><td colspan="4">没有变化</td></tr>'}</tbody></table></div>
</section>

{corpus_block}

<section class="panel">
  <h2>还没有测的指标</h2>
  <p>{'、'.join(e(x) for x in runs[-1].get('unverified', []))}：目前没有可靠的标准答案，不报数值。补测办法写在仓库的 <code>docs/eval/README.md</code>。</p>
  <h2>局限</h2>
  <ul>
    <li>划分在整批语料用于规则开发之后建立，盲测集只能算准盲测；本报告没有使用盲测集。</li>
    <li>标准标注由 Claude 对照原卷文字层完成，未经老师复核；扫描件还没有标注，多数卷子只标到题号和题分值。</li>
    <li>NEAP、TSFX 和 MAV 老卷大多在开发集，它们在验证集里的指标不代表新卷子。</li>
    <li>耗时在浏览器里测，受机器负载影响，几次运行之间有波动。</li>
  </ul>
</section>
</main>
"""
open(args.out, "w", encoding="utf-8", newline="\n").write(page)
print("written", args.out)

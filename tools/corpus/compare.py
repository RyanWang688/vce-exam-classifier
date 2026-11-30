"""Compare two evaluations of the same set (before / after a code change).

Usage: python -I compare.py --history docs/eval/history.json --before <label> --after <label>
           --before-results <dir> --after-results <dir> --split <split json> --set val [--out report.json]

Prints a markdown comparison (overall, per group) and writes a JSON with the same data plus per-paper
changes of the proxy total and question count, for the HTML report. Per-paper rows are for spotting
regressions in aggregate; validation papers are still not debugged one by one.
"""
import argparse, json, os, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--history", required=True)
ap.add_argument("--before", required=True)
ap.add_argument("--after", required=True)
ap.add_argument("--before-results", required=True)
ap.add_argument("--after-results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--set", default="val")
ap.add_argument("--out")
args = ap.parse_args()

history = json.load(open(args.history, encoding="utf-8"))
pick = lambda label: [h for h in history if h["label"] == label][-1]
before, after = pick(args.before), pick(args.after)
METRICS = [("question_f1", "主问题 F1"), ("question_precision", "主问题 Precision"), ("question_recall", "主问题 Recall"),
           ("question_marks_accuracy", "题分值准确率"), ("subpart_accuracy", "小问准确率"), ("total_match_gt", "总分匹配（标注）"),
           ("subject_accuracy", "科目准确率"), ("proxy_standard_total", "总分=40/80（代理）"), ("failure_rate", "失败率"),
           ("review_rate_questions", "复核率（题）"), ("mean_seconds", "平均秒/份"), ("median_seconds", "中位秒/份")]
LOWER_BETTER = {"failure_rate", "review_rate_questions", "mean_seconds", "median_seconds"}


def delta(key, a, b):
    if a is None or b is None:
        return None
    return round(b - a, 1)


def verdict(key, d):
    if d is None or abs(d) < 0.05:
        return "same"
    better = d < 0 if key in LOWER_BETTER else d > 0
    return "better" if better else "worse"


overall = [{"key": k, "name": n, "before": before["overall"].get(k), "after": after["overall"].get(k),
            "delta": delta(k, before["overall"].get(k), after["overall"].get(k))} for k, n in METRICS]
for row in overall:
    row["verdict"] = verdict(row["key"], row["delta"])

groups = {}
for field in after["breakdowns"]:
    groups[field] = []
    for name, stats in after["breakdowns"][field].items():
        old = before["breakdowns"].get(field, {}).get(name, {})
        groups[field].append({"group": name, "papers": stats["papers"], "with_gt": stats["with_gt"],
                              **{k: {"before": old.get(k), "after": stats.get(k)} for k, _ in METRICS}})

split = json.load(open(args.split, encoding="utf-8"))
papers = [p for p in split["papers"] if p["set"] == args.set]
changes = []
for p in papers:
    def load(d):
        path = os.path.join(d, p["sha"][:12] + ".result.json")
        return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None
    a, b = load(args.before_results), load(args.after_results)
    if not a or not b:
        continue
    if (a.get("n"), a.get("marks"), bool(a.get("error"))) != (b.get("n"), b.get("marks"), bool(b.get("error"))):
        changes.append({"rel": p["rel"], "publisher": p["publisher"], "exam": p["exam"], "era": p["era"],
                        "before": {"n": a.get("n"), "marks": a.get("marks"), "error": bool(a.get("error"))},
                        "after": {"n": b.get("n"), "marks": b.get("marks"), "error": bool(b.get("error"))}})

out = {"set": args.set, "before": {k: before[k] for k in ("label", "commit", "date", "results")},
       "after": {k: after[k] for k in ("label", "commit", "date", "results")}, "overall": overall, "groups": groups,
       "changes": changes, "unverified": after.get("unverified", [])}
if args.out:
    json.dump(out, open(args.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)

print(f"# 对比：{before['label']}（{before['commit']}）→ {after['label']}（{after['commit']}），数据集 {args.set}\n")
print("| 指标 | 之前 | 之后 | 变化 |\n|---|---:|---:|---:|")
for r in overall:
    print(f"| {r['name']} | {r['before']} | {r['after']} | {'' if r['delta'] is None else ('+' if r['delta'] > 0 else '') + str(r['delta'])} ({r['verdict']}) |")
print(f"\n分值或题数变化的卷子：{len(changes)} 份")
for c in changes:
    print(f"- {c['rel']}: {c['before']['n']}题{c['before']['marks']}分 → {c['after']['n']}题{c['after']['marks']}分")

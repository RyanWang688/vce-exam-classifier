"""Summarise the independent full-page fidelity review. The two groups are reported separately and never merged.

Usage: python -I fidelity_report.py --plan <sample plan json> --reviews <reviews.jsonl> --out <report.json>

Per group: question-level error rate (verdict formula_error or severe), severe rate, text-only rate, marks errors,
evidence sufficiency; formula-level error, severe and missing rates (errors / source formulas). Question-level rates
get a Wilson 95% interval and a paper-cluster bootstrap interval (questions from the same paper are correlated).
Targeted results are also given per stratum. Every sampled question is warning-free, so each error is a miss.
"""
import argparse, collections, json, math, random, sys
sys.stdout.reconfigure(encoding="utf-8")

ap = argparse.ArgumentParser()
ap.add_argument("--plan", required=True)
ap.add_argument("--reviews", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--boot", type=int, default=5000)
args = ap.parse_args()
plan = json.load(open(args.plan, encoding="utf-8"))
reviews = {json.loads(l)["id"]: json.loads(l) for l in open(args.reviews, encoding="utf-8") if l.strip()}
items = {x["id"]: x for x in plan["representative"] + plan["targeted"]}
assert set(reviews) == set(items), "every sampled question must have exactly one review"


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def cluster_boot(rows, pred, seed=4601):
    by = collections.defaultdict(list)
    for r in rows:
        by[items[r["id"]]["rel"]].append(r)
    papers = list(by)
    rng = random.Random(seed)
    stats = []
    for _ in range(args.boot):
        pick = [p for _ in papers for p in [rng.choice(papers)]]
        sel = [r for p in pick for r in by[p]]
        stats.append(sum(pred(r) for r in sel) / len(sel))
    stats.sort()
    return [round(stats[int(0.025 * len(stats))], 3), round(stats[int(0.975 * len(stats)) - 1], 3)]


def summarise(rows):
    n = len(rows)
    err = lambda r: r["verdict"] in ("formula_error", "severe")
    sev = lambda r: r["verdict"] == "severe"
    k_err, k_sev = sum(err(r) for r in rows), sum(sev(r) for r in rows)
    src = sum(r["source_formulas"] for r in rows)
    fe = [e for r in rows for e in r["formula_errors"]]
    return {
        "questions": n, "papers": len({items[r["id"]]["rel"] for r in rows}),
        "evidence": dict(collections.Counter(r["evidence"] for r in rows)),
        "verdicts": dict(collections.Counter(r["verdict"] for r in rows)),
        "question_error_rate": round(k_err / n, 3), "question_error_wilson95": wilson(k_err, n), "question_error_cluster95": cluster_boot(rows, err),
        "question_severe_rate": round(k_sev / n, 3), "question_severe_wilson95": wilson(k_sev, n), "question_severe_cluster95": cluster_boot(rows, sev),
        "miss_rate": round(k_err / n, 3),
        "marks_errors": sum(not r["marks_ok"] for r in rows),
        "text_error_questions": sum(r["text_errors"] > 0 for r in rows),
        "source_formulas": src, "formula_errors": len(fe), "formula_severe": sum(e["severe"] for e in fe),
        "formula_error_rate": round(len(fe) / src, 3) if src else None,
        "formula_severe_rate": round(sum(e["severe"] for e in fe) / src, 3) if src else None,
        "formula_missing_rate": round(sum(e["kind"] == "missing" for e in fe) / src, 3) if src else None,
        "error_kinds": dict(collections.Counter(e["kind"] for e in fe).most_common()),
        "severe_kinds": dict(collections.Counter(e["kind"] for e in fe if e["severe"]).most_common()),
        "causes": dict(collections.Counter(e["cause"] for e in fe).most_common()),
        "severe_causes": dict(collections.Counter(e["cause"] for e in fe if e["severe"]).most_common()),
        "questions_with_severe_by_cause": dict(collections.Counter(c for r in rows for c in {e["cause"] for e in r["formula_errors"] if e["severe"]}).most_common()),
    }


rep_rows = [reviews[x["id"]] for x in plan["representative"]]
tgt_rows = [reviews[x["id"]] for x in plan["targeted"]]
report = {"plan_seed": plan["seed"], "representative": summarise(rep_rows), "targeted": summarise(tgt_rows), "targeted_by_stratum": {}}
for stratum in sorted({x["stratum"] for x in plan["targeted"]}):
    rows = [reviews[x["id"]] for x in plan["targeted"] if x["stratum"] == stratum]
    report["targeted_by_stratum"][stratum] = {"n": len(rows), "error": sum(r["verdict"] in ("formula_error", "severe") for r in rows),
                                              "severe": sum(r["verdict"] == "severe" for r in rows)}
json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for g in ("representative", "targeted"):
    s = report[g]
    print(g, {k: s[k] for k in ("questions", "papers", "verdicts", "question_error_rate", "question_error_wilson95", "question_error_cluster95",
                               "question_severe_rate", "question_severe_wilson95", "question_severe_cluster95", "source_formulas", "formula_errors",
                               "formula_severe", "formula_error_rate", "formula_severe_rate", "formula_missing_rate", "evidence", "marks_errors")})
    print("   severe kinds", s["severe_kinds"], "| severe causes", s["severe_causes"], "| questions with severe by cause", s["questions_with_severe_by_cause"])
print("by stratum", report["targeted_by_stratum"])

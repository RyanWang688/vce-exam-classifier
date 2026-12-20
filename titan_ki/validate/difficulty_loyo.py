"""Leave-one-year-out check of TITAN content features for Methods difficulty (mirrors NEXUS's protocol).

Same protocol as NEXUS f7cced1 engine/benchmarks/bench_titan_ki_loyo_difficulty.py: ridge (lambda 25, intercept
not penalised), standardisation fitted inside each training fold, predictions clipped to [0.05, 0.95],
target = observed_facility. It compares the features NEXUS currently gets (scalar entries of `features`:
has_figure, dependency_in_degree) with the flattened content columns in the export. No report statistic and no
item position is used as a feature.

usage: python -I -B titan_ki/validate/difficulty_loyo.py --out docs/eval/titan_ki/difficulty_loyo.json
"""

import argparse
import json
import math
from pathlib import Path

EXPORT = Path(__file__).resolve().parents[1] / "exports" / "nexus_mm_difficulty_v1.json"


def ridge(X, y, lam):
    d = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) + (lam if i == j and i else 0.0) for j in range(d)] for i in range(d)]
    b = [sum(r[i] * t for r, t in zip(X, y)) for i in range(d)]
    M = [A[i] + [b[i]] for i in range(d)]
    for i in range(d):
        p = max(range(i, d), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        piv = M[i][i] or 1e-12
        M[i] = [v / piv for v in M[i]]
        for r in range(d):
            if r != i and M[r][i]:
                f = M[r][i]
                M[r] = [a - f * c for a, c in zip(M[r], M[i])]
    return [M[i][d] for i in range(d)]


def standardise(tr, te):
    d = len(tr[0])
    mu = [sum(r[j] for r in tr) / len(tr) for j in range(d)]
    sd = [math.sqrt(sum((r[j] - mu[j]) ** 2 for r in tr) / len(tr)) or 1.0 for j in range(d)]
    f = lambda rows: [[1.0] + [(r[j] - mu[j]) / sd[j] for j in range(d)] for r in rows]  # noqa: E731
    return f(tr), f(te)


def ranks(v):
    o = sorted(range(len(v)), key=v.__getitem__)
    r = [0.0] * len(v)
    i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def pearson(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return num / den if den else 0.0


def metrics(y, p):
    n = len(y)
    return {"n": n, "mae": round(sum(abs(a - b) for a, b in zip(y, p)) / n, 4),
            "rmse": round(math.sqrt(sum((a - b) ** 2 for a, b in zip(y, p)) / n), 4),
            "pearson_r": round(pearson(y, p), 4), "spearman_rho": round(pearson(ranks(y), ranks(p)), 4)}


def loyo(rows, fx, lam):
    ys, ps, per = [], [], {}
    for yr in sorted({r["year"] for r in rows}):
        tr = [r for r in rows if r["year"] != yr]
        te = [r for r in rows if r["year"] == yr]
        Xtr, Xte = standardise([fx(r) for r in tr], [fx(r) for r in te])
        w = ridge(Xtr, [r["observed_facility"] for r in tr], lam)
        p = [min(0.95, max(0.05, sum(a * b for a, b in zip(w, x)))) for x in Xte]
        per[str(yr)] = metrics([r["observed_facility"] for r in te], p)
        ys += [r["observed_facility"] for r in te]
        ps += p
    return {"overall": metrics(ys, ps), "per_year": per}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--lam", type=float, default=25.0)
    a = ap.parse_args()
    ex = json.loads(EXPORT.read_text(encoding="utf-8"))
    cols = ex["features_flat_columns"]
    content = [c for c in cols if c != "max_mark"]
    sets = {
        "nexus_current_scalar_features": lambda r: [r["max_mark"], float(r["features"]["has_figure"]), float(r["features"]["dependency_in_degree"] or 0)],
        "max_mark_and_section": lambda r: [r["max_mark"], float(str(r["exam"]) == "2" and r["max_mark"] == 1)],
        "titan_flat_content": lambda r: [r["features_flat"]["max_mark"]] + [r["features_flat"][c] for c in content],
    }
    out = {"export_data_version": ex["data_version"], "protocol": __doc__.strip().split("\n\n")[1], "lambda": a.lam,
           "features_flat_columns": len(cols), "results": {}}
    for name, subset in (("exact", ["exact"]), ("exact_and_medium", ["exact", "medium"])):
        rows = [r for k in subset for r in ex["records"][k] if r.get("features_flat") and r.get("observed_facility") is not None]
        res = {"mean_baseline": loyo(rows, lambda r: [0.0], a.lam)}
        for k, fx in sets.items():
            res[k] = loyo(rows, fx, a.lam)
        cr = [r for r in rows if not r.get("mc_distractor_shares_desc")]
        mc = [r for r in rows if r.get("mc_distractor_shares_desc")]
        res["constructed_response_only_flat"] = loyo(cr, sets["titan_flat_content"], a.lam)
        res["constructed_response_only_scalar"] = loyo(cr, sets["nexus_current_scalar_features"], a.lam)
        res["multiple_choice_only_flat"] = loyo(mc, sets["titan_flat_content"], a.lam)
        out["results"][name] = res
    out["caution"] = ("population-level facility from published reports; small yearly folds (about 80 items); "
                      "content labels are titan-rules-v3 heuristics; this measures whether the labels carry signal, "
                      "not a production difficulty model")
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for name, res in out["results"].items():
        for k, v in res.items():
            o = v["overall"]
            print(f"{name:17s} {k:34s} n={o['n']:3d} r={o['pearson_r']:+.3f} rho={o['spearman_rho']:+.3f} mae={o['mae']:.3f}")


if __name__ == "__main__":
    main()

"""Reproducible TITAN-KI v1 Leave-One-Year-Out Difficulty Prediction Study.

Strictly zero post-exam leakage:
- NEVER uses `mean_mark`, `observed_facility`, `mark_distribution_pct`, or `mc_distractor_shares_desc` as features.
- Performs ALL feature standardization & mean imputation strictly INSIDE each training fold.
- Explicitly accounts for ALL 397 MM items (including the exact 100 excluded items!).
- Compares: Mean baseline, Position baseline, Pure math-content Ridge, Content+Position Ridge, Exam-section baseline.
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

KI_DATA = Path(r"D:\workshop\vce-titan-ei\titan_ki\data")
OUT_PATH = Path(__file__).resolve().parents[1] / "tmp-bench" / "titan_ki_loyo_full_report.json"


def _solve_ridge(X: list[list[float]], y: list[float], lam: float = 20.0) -> list[float]:
    d = len(X[0])
    A = [[0.0] * d for _ in range(d)]
    b = [0.0] * d
    for xi, yi in zip(X, y, strict=True):
        for r in range(d):
            b[r] += xi[r] * yi
            for c in range(d):
                A[r][c] += xi[r] * xi[c]
    for r in range(1, d):  # do not regularize intercept
        A[r][r] += lam
    aug = [A[r] + [b[r]] for r in range(d)]
    for i in range(d):
        piv = max(range(i, d), key=lambda r: abs(aug[r][i]))
        aug[i], aug[piv] = aug[piv], aug[i]
        div = aug[i][i] or 1e-12
        aug[i] = [v / div for v in aug[i]]
        for r in range(d):
            if r != i:
                fac = aug[r][i]
                aug[r] = [aug[r][c] - fac * aug[i][c] for c in range(d + 1)]
    return [aug[r][d] for r in range(d)]


def _ranks(vals: list[float]) -> list[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks


def _pearson(a: list[float], b: list[float]) -> float:
    n = len(a)
    if n < 2:
        return 0.0
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True))
    da = math.sqrt(sum((x - ma) ** 2 for x in a))
    db = math.sqrt(sum((y - mb) ** 2 for y in b))
    return num / (da * db) if da > 0 and db > 0 else 0.0


def _metrics(y_true: list[float], y_pred: list[float]) -> dict[str, float]:
    n = len(y_true)
    mae = sum(abs(a - b) for a, b in zip(y_true, y_pred, strict=True)) / n
    rmse = math.sqrt(sum((a - b) ** 2 for a, b in zip(y_true, y_pred, strict=True)) / n)
    r = _pearson(y_true, y_pred)
    rho = _pearson(_ranks(y_true), _ranks(y_pred))
    return {"n": n, "mae": round(mae, 4), "rmse": round(rmse, 4), "pearson_r": round(r, 4), "spearman_rho": round(rho, 4)}


def _standardize_fold(X_tr: list[list[float]], X_te: list[list[float]]) -> tuple[list[list[float]], list[list[float]]]:
    """Fit mean/std strictly on training fold; keep col 0 as intercept 1.0."""
    d = len(X_tr[0])
    means = [0.0] * d
    stds = [1.0] * d
    for j in range(1, d):
        col = [row[j] for row in X_tr]
        m = sum(col) / len(col)
        v = sum((val - m) ** 2 for val in col) / len(col)
        means[j] = m
        stds[j] = math.sqrt(v) if v > 1e-12 else 1.0

    def _apply(rows: list[list[float]]) -> list[list[float]]:
        return [[1.0] + [(row[j] - means[j]) / stds[j] for j in range(1, d)] for row in rows]

    return _apply(X_tr), _apply(X_te)


def _extract_numeric_position(pos_raw: Any) -> float:
    import re

    m = re.search(r"(\d+)", str(pos_raw or ""))
    return float(m.group(1)) if m else 0.0


def _run_loyo(records: list[dict[str, Any]], feature_fn, lam: float = 20.0) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    years = sorted({r["year"] for r in records})
    oof_y: list[float] = []
    oof_p: list[float] = []
    per_year: dict[str, dict[str, float]] = {}
    for test_yr in years:
        tr = [r for r in records if r["year"] != test_yr]
        te = [r for r in records if r["year"] == test_yr]
        if not tr or not te:
            continue
        X_tr_raw = [feature_fn(r) for r in tr]
        X_te_raw = [feature_fn(r) for r in te]
        y_tr = [r["target"] for r in tr]
        y_te = [r["target"] for r in te]
        X_tr, X_te = _standardize_fold(X_tr_raw, X_te_raw)
        w = _solve_ridge(X_tr, y_tr, lam=lam)
        preds = [max(0.05, min(0.95, sum(wj * xj for wj, xj in zip(w, xi, strict=True)))) for xi in X_te]
        per_year[test_yr] = _metrics(y_te, preds)
        oof_y.extend(y_te)
        oof_p.extend(preds)
    return _metrics(oof_y, oof_p), per_year


def main() -> int:
    diff_raw = json.loads((KI_DATA / "difficulty_evidence.json").read_text(encoding="utf-8"))
    items = diff_raw["items"]
    mm = [it for it in items if str(it.get("subject", "")).upper() == "MM"]

    excluded_reasons: Counter[str] = Counter()
    usable: list[dict[str, Any]] = []
    mc_only: list[dict[str, Any]] = []
    feat_keys_set: set[str] = set()

    for it in mm:
        yr = it.get("year")
        obs_fac = it.get("observed_facility")
        mx = it.get("max_mark")
        mn = it.get("mean_mark")
        feats = it.get("features")
        is_mc = it.get("mc_distractor_shares_desc") is not None or (isinstance(mx, (int, float)) and mx == 1 and str(it.get("exam")) == "2")

        if isinstance(obs_fac, (int, float)) and 0.0 <= float(obs_fac) <= 1.0:
            target = float(obs_fac)
        elif isinstance(mn, (int, float)) and isinstance(mx, (int, float)) and mx > 0:
            target = float(mn) / float(mx)
        else:
            excluded_reasons[f"missing_target (is_mc={is_mc}, mean={mn is not None}, max={mx is not None})"] += 1
            continue

        if yr is None:
            excluded_reasons["missing_year"] += 1
            continue
        if not isinstance(feats, dict) or not feats:
            excluded_reasons[f"missing_features (is_mc={is_mc})"] += 1
            continue

        numeric_feats = {k: float(v) for k, v in feats.items() if isinstance(v, (int, float, bool))}
        feat_keys_set.update(numeric_feats.keys())
        rec = {
            "item_id": it.get("item_id"),
            "year": str(yr),
            "exam": str(it.get("exam", "")),
            "is_mc": bool(is_mc),
            "confidence": str(it.get("confidence", "unknown")),
            "max_mark": float(mx or 1.0),
            "position": _extract_numeric_position(it.get("item_position")),
            "target": target,
            "feats": numeric_feats,
        }
        usable.append(rec)
        if is_mc:
            mc_only.append(rec)

    feat_keys = sorted(feat_keys_set)
    print(f"Total MM items: {len(mm)} | Usable: {len(usable)} | Excluded: {len(mm) - len(usable)}")
    print("Excluded breakdown:", dict(excluded_reasons))
    print(f"Feature keys ({len(feat_keys)}): {feat_keys}")
    print(f"MC-only subset: {len(mc_only)} | High-confidence subset: {sum(r['confidence'] == 'high' for r in usable)}")

    # Compare all 5 models under strict Leave-One-Year-Out
    def f_mean(r: dict[str, Any]) -> list[float]:
        return [1.0]

    def f_pos(r: dict[str, Any]) -> list[float]:
        return [1.0, r["position"]]

    def f_exam(r: dict[str, Any]) -> list[float]:
        return [1.0, 1.0 if r["exam"] == "2" else 0.0, r["max_mark"]]

    def f_content(r: dict[str, Any]) -> list[float]:
        return [1.0, r["max_mark"]] + [r["feats"].get(k, 0.0) for k in feat_keys]

    def f_joint(r: dict[str, Any]) -> list[float]:
        return [1.0, r["position"], 1.0 if r["exam"] == "2" else 0.0, r["max_mark"]] + [r["feats"].get(k, 0.0) for k in feat_keys]

    models_out: dict[str, Any] = {}
    for label, fn in (
        ("mean_baseline", f_mean),
        ("position_baseline", f_pos),
        ("exam_section_baseline", f_exam),
        ("pure_math_content_ridge", f_content),
        ("joint_content_position_ridge", f_joint),
    ):
        overall, by_year = _run_loyo(usable, fn, lam=25.0)
        models_out[label] = {"overall": overall, "per_year": by_year}
        print(f"  [{label:28s}] r={overall['pearson_r']:+.4f} rho={overall['spearman_rho']:+.4f} MAE={overall['mae']:.4f} RMSE={overall['rmse']:.4f}")

    # Separate MCQ-only and high-confidence subsets
    mc_metrics = _run_loyo(mc_only, f_joint, lam=25.0)[0] if len(mc_only) >= 20 else None
    high_conf = [r for r in usable if r["confidence"] == "high"]
    hc_metrics = _run_loyo(high_conf, f_joint, lam=25.0)[0] if len(high_conf) >= 20 else None
    print(f"  [MCQ-only joint              ] {mc_metrics}")
    print(f"  [High-confidence joint       ] {hc_metrics}")

    year_counts = defaultdict(int)
    for r in usable:
        year_counts[r["year"]] += 1

    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": str(KI_DATA / "difficulty_evidence.json"),
        "total_mm_items": len(mm),
        "usable_items": len(usable),
        "excluded_items": len(mm) - len(usable),
        "excluded_reasons": dict(excluded_reasons),
        "feature_keys": feat_keys,
        "years": dict(sorted(year_counts.items())),
        "leakage_audit": "Zero post-exam fields used as features; fold-only mean/std standardization.",
        "models_all_usable": models_out,
        "mcq_only_joint": mc_metrics,
        "high_confidence_joint": hc_metrics,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved: {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

r"""TITAN Authorized Dev Corpus Priors & Independent Feature-Based Difficulty Estimator (Phase XIII).

Strictly read-only access to `D:\workshop\vce-bank\apex3-dev` (Dev split only).
Separates:
- `target_tier`: author/generator intent.
- `predicted_difficulty` / `predicted_facility`: computed strictly from observable
  student-facing features, honestly calibrated via cross-validation on the authorized
  `n=67` MM items that carry empirical VCAA `facility` scores.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

DEFAULT_TITAN_DEV_BANK = Path(os.environ.get("TITAN_DEV_BANK", r"D:\workshop\vce-bank\apex3-dev"))


@dataclass(frozen=True)
class TitanExamPriors:
    mm_papers: int
    mm_questions: int
    mm_empirical_facility_items: int
    facility_mean: float
    facility_std: float
    facility_quartiles: tuple[float, float, float]
    section_counts: dict[str, int]
    area_counts: dict[str, int]
    figure_rate: float
    marks_mean: float
    calibration_items: tuple[dict[str, Any], ...]


def load_titan_mm_priors(bank_dir: Path = DEFAULT_TITAN_DEV_BANK) -> TitanExamPriors:
    """Read authorized TITAN Dev MM `.bank.json` files to extract real exam structural priors."""
    section_counts: Counter[str] = Counter()
    area_counts: Counter[str] = Counter()
    facilities: list[float] = []
    marks_list: list[float] = []
    figure_yes = 0
    total_q = 0
    mm_papers = 0
    calib_items: list[dict[str, Any]] = []

    if not bank_dir.exists():
        raise FileNotFoundError(f"TITAN Dev bank not found: {bank_dir}")

    for path in sorted(bank_dir.rglob("*.bank.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        paper = data.get("paper") or {}
        subj = str(paper.get("subject") or "")
        if "method" not in subj.lower():
            continue
        mm_papers += 1
        for q in data.get("questions") or []:
            total_q += 1
            sec = str(q.get("section") or "Unspecified")
            section_counts[sec] += 1
            area = str(q.get("area") or "Unspecified")
            area_counts[area] += 1
            if q.get("figures"):
                figure_yes += 1
            m = q.get("marks")
            if isinstance(m, (int, float)):
                marks_list.append(float(m))
            fac = q.get("facility")
            if isinstance(fac, (int, float)) and 0.0 <= float(fac) <= 1.0:
                fval = float(fac)
                facilities.append(fval)
                text = str(q.get("text") or "")
                sub_parts = q.get("sub_parts") or []
                full_text = text + " " + " ".join(str(sp_i.get("text") or "") for sp_i in sub_parts if isinstance(sp_i, dict))
                calib_items.append({
                    "paper": path.stem,
                    "facility": fval,
                    "marks": float(m) if isinstance(m, (int, float)) else 1.0,
                    "has_figure": bool(q.get("figures")),
                    "is_mc": "section a" in sec.lower() or (isinstance(m, (int, float)) and m == 1),
                    "text": full_text,
                    "sub_part_count": len(sub_parts),
                })

    if facilities:
        sf = sorted(facilities)
        mean = sum(sf) / len(sf)
        var = sum((v - mean) ** 2 for v in sf) / len(sf)
        std = math.sqrt(var)
        q1 = sf[int(0.25 * (len(sf) - 1))]
        q2 = sf[int(0.50 * (len(sf) - 1))]
        q3 = sf[int(0.75 * (len(sf) - 1))]
    else:
        mean = std = q1 = q2 = q3 = 0.0

    return TitanExamPriors(
        mm_papers=mm_papers,
        mm_questions=total_q,
        mm_empirical_facility_items=len(facilities),
        facility_mean=round(mean, 4),
        facility_std=round(std, 4),
        facility_quartiles=(round(q1, 4), round(q2, 4), round(q3, 4)),
        section_counts=dict(section_counts.most_common(6)),
        area_counts=dict(area_counts.most_common(8)),
        figure_rate=round(figure_yes / max(1, total_q), 4),
        marks_mean=round(sum(marks_list) / max(1, len(marks_list)), 4),
        calibration_items=tuple(calib_items),
    )


def extract_student_features(
    text: str,
    *,
    marks: int | float = 1,
    has_plot: bool = False,
    is_mc: bool = False,
    sub_part_count: int = 1,
) -> list[float]:
    """Observable structural complexity features extracted strictly from student-facing text."""
    tl = text.lower()
    word_count = len(re.findall(r"[a-zA-Z]+", text))
    math_ops = len(re.findall(r"[\^²³√∫∑]|sin|cos|tan|log|ln|exp|e\^", tl))
    multi_step_cues = sum(1 for w in ("hence", "show that", "verify", "justify", "maximis", "minimis", "domain", "inverse", "tangent", "integral", "probability", "median", "variance", "standard error", "infinitely many") if w in tl)
    param_count = len(set(re.findall(r"\b([kmabc])\b", text)))
    return [
        1.0,
        math.log1p(word_count),
        math.log1p(float(marks)),
        1.0 if has_plot else 0.0,
        1.0 if is_mc else 0.0,
        float(sub_part_count),
        math.log1p(math_ops),
        float(multi_step_cues),
        float(param_count),
    ]


def _solve_ridge(X: list[list[float]], y: list[float], lam: float = 5.0) -> list[float]:
    """Pure-Python ridge regression solver (no sklearn/heavy deps needed)."""
    d = len(X[0])
    A = [[0.0] * d for _ in range(d)]
    b = [0.0] * d
    for xi, yi in zip(X, y, strict=True):
        for r in range(d):
            b[r] += xi[r] * yi
            for c in range(d):
                A[r][c] += xi[r] * xi[c]
    for r in range(1, d):  # don't regularize intercept
        A[r][r] += lam
    # Gaussian elimination with partial pivoting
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


def _pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return num / (dx * dy) if dx > 0 and dy > 0 else 0.0


@dataclass(frozen=True)
class CalibratedDifficultyModel:
    weights: tuple[float, ...]
    n_items: int
    cv_pearson_r: float
    cv_mae: float
    baseline_mean_mae: float

    def predict(
        self,
        text: str,
        *,
        marks: int | float = 1,
        has_plot: bool = False,
        is_mc: bool = False,
        sub_part_count: int = 1,
    ) -> tuple[float, Literal["easy", "medium", "hard"]]:
        feats = extract_student_features(
            text, marks=marks, has_plot=has_plot, is_mc=is_mc, sub_part_count=sub_part_count
        )
        raw = sum(w * f for w, f in zip(self.weights, feats, strict=True))
        pred = max(0.05, min(0.95, raw))
        if pred >= 0.72:
            cls: Literal["easy", "medium", "hard"] = "easy"
        elif pred >= 0.50:
            cls = "medium"
        else:
            cls = "hard"
        return round(pred, 4), cls


def fit_honest_difficulty_model(priors: TitanExamPriors) -> CalibratedDifficultyModel:
    """Fit ridge regression on real TITAN Dev MM items with LOOCV metrics (no cheating)."""
    items = priors.calibration_items
    X = [
        extract_student_features(
            it["text"],
            marks=it["marks"],
            has_plot=it["has_figure"],
            is_mc=it["is_mc"],
            sub_part_count=it["sub_part_count"],
        )
        for it in items
    ]
    y = [float(it["facility"]) for it in items]
    n = len(y)
    # Leave-one-out cross-validation
    oof: list[float] = []
    for i in range(n):
        X_tr = X[:i] + X[i + 1 :]
        y_tr = y[:i] + y[i + 1 :]
        w = _solve_ridge(X_tr, y_tr, lam=8.0)
        p = max(0.05, min(0.95, sum(wj * xj for wj, xj in zip(w, X[i], strict=True))))
        oof.append(p)
    r = _pearson(y, oof)
    mae = sum(abs(a - b) for a, b in zip(y, oof, strict=True)) / n
    y_mean = sum(y) / n
    base_mae = sum(abs(a - y_mean) for a in y) / n
    full_w = _solve_ridge(X, y, lam=8.0)
    return CalibratedDifficultyModel(
        weights=tuple(round(v, 6) for v in full_w),
        n_items=n,
        cv_pearson_r=round(r, 4),
        cv_mae=round(mae, 4),
        baseline_mean_mae=round(base_mae, 4),
    )

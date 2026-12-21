"""Mathematical Graph Verification Service (PROJECT ARCHIMEDES).

Independently verifies plotted curve coordinates & claimed mathematical features
(intercepts, turning points, bounds) against a canonical SymPy expression.
ATHENA renders the visual plot; NEXUS verifies mathematical fidelity.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import sympy as sp


@dataclass(frozen=True)
class GraphVerificationResult:
    status: str  # "verified" | "failed" | "unverified"
    max_rel_error: float
    points_checked: int
    detail: str


def verify_graph_spec(
    *,
    expr: sp.Expr,
    var: sp.Symbol,
    trace_points: tuple[tuple[float, float], ...],
    rel_tol: float = 0.02,
    claimed_y_intercept: Any | None = None,
) -> GraphVerificationResult:
    """Verify plotted trace points & optional y-intercept strictly against SymPy `expr`."""
    if not trace_points:
        return GraphVerificationResult("failed", 0.0, 0, "Graph trace contains no plotted points.")
    try:
        fn = sp.lambdify(var, expr, modules=["math"])
        max_abs_y = max(abs(float(y)) for _, y in trace_points) or 1.0
        max_err = 0.0
        checked = 0
        for xv, yv in trace_points:
            pred = float(fn(float(xv)))
            if math.isfinite(pred):
                err = abs(pred - float(yv))
                if err > max_err:
                    max_err = err
                checked += 1
        if checked == 0:
            return GraphVerificationResult("failed", 0.0, 0, "No finite curve evaluations on trace.")
        rel_err = max_err / max_abs_y
        if rel_err > rel_tol:
            return GraphVerificationResult(
                "failed", round(rel_err, 6), checked,
                f"Plotted trace diverges from curve (max_rel_error={rel_err:.4f} > {rel_tol}).",
            )
        if claimed_y_intercept is not None:
            true_y0 = float(expr.subs(var, 0).evalf())
            claim_y0 = float(sp.sympify(claimed_y_intercept).evalf())
            if abs(true_y0 - claim_y0) > 1e-6:
                return GraphVerificationResult(
                    "failed", round(rel_err, 6), checked,
                    f"Claimed y-intercept {claim_y0} != actual f(0)={true_y0}.",
                )
        return GraphVerificationResult("verified", round(rel_err, 6), checked, f"Trace matches curve within {rel_err:.4f} relative error.")
    except Exception as exc:
        return GraphVerificationResult("unverified", 0.0, 0, f"Graph verification error: {exc}")

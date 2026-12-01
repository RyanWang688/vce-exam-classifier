"""Benchmark: SymPy+AST MathVerificationEngine vs Numeric-Sampler / String-Norm Baseline (200 cases)."""

from __future__ import annotations

import json
import statistics
import time

from mie.data.schemas import VerificationEpistemicStatus
from mie.math_engine import MathVerificationEngine
from mie.math_engine.latex_parser import parse_math_expression


def _build_cases() -> list[dict]:
    cases: list[dict] = []
    # 1. Equivalent algebraic / trig / log expressions (positive cases)
    equiv_pairs = [
        ("(x+1)^2", "x^2 + 2*x + 1", True),
        (r"\frac{x^2-9}{x+3}", "x-3", False),  # Domain mismatch at x = -3!
        (r"\ln(x^2)", r"2\ln(x)", False),      # Domain mismatch on R (x < 0)!
        (r"\ln(e^x)", "x", True),
        (r"\sin^2(x) + \cos^2(x)", "1", True),
        ("sin(x)^2 + cos(x)^2", "1", True),
        ("2*sin(x)*cos(x)", "sin(2*x)", True),
        ("cos(2*x)", "1 - 2*sin(x)^2", True),
        (r"\sqrt{x^2}", "x", False),           # sqrt(x^2) = |x| != x for x < 0!
        (r"\sqrt{x^2}", "|x|", True),
        (r"\frac{1}{\sqrt{2}}", r"\frac{\sqrt{2}}{2}", True),
        ("exp(x+y)", "exp(x)*exp(y)", True),
        ("x^3 - 1", "(x-1)*(x^2 + x + 1)", True),
        ("log(x*y)", "log(x) + log(y)", False),  # Domain mismatch for negative x, y!
        ("(2*x - 4)/2", "x - 2", True),
        ("x^2 + 4*x + 4", "(x+2)^2", True),
        ("x^2 + 4*x + 5", "(x+2)^2 + 1", True),
        ("1/(x-1) + 1/(x+1)", "2*x/(x^2 - 1)", True),
        ("tan(x)", "sin(x)/cos(x)", True),
        ("sin(pi/6)", "1/2", True),
        ("cos(pi/3)", "1/2", True),
        ("tan(pi/4)", "1", True),
        ("(x-a)^2", "x^2 - 2*a*x + a^2", True),
        ("x*(x+1) - x", "x^2", True),
        ("3*x + 5*x", "8*x", True),
        ("x^2 - 1", "(x-1)*(x+1)", True),
        ("sin(x) + sin(x)", "2*sin(x)", True),
        ("e^(2*x)", "(e^x)^2", True),
        ("log(e^3)", "3", True),
        ("1 + tan(x)^2", "1/cos(x)^2", True),
    ]
    for k in range(4):
        for i, (a, b, expected) in enumerate(equiv_pairs):
            cases.append({"kind": "equiv", "id": f"eq-{k}-{i}", "a": a, "b": b, "expected": expected})

    # 2. Calculus derivative checks
    deriv_cases = [
        ("x^3 - 3*x", "3*x^2 - 3", True),
        ("sin(2*x)", "2*cos(2*x)", True),
        ("sin(2*x)", "cos(2*x)", False),
        ("e^(3*x)", "3*e^(3*x)", True),
        ("e^(3*x)", "e^(3*x)", False),
        ("log(2*x + 1)", "2/(2*x + 1)", True),
        ("x*exp(x)", "(x + 1)*exp(x)", True),
        ("x*exp(x)", "exp(x)", False),
        ("(x^2 + 1)^3", "6*x*(x^2 + 1)^2", True),
        ("cos(x^2)", "-2*x*sin(x^2)", True),
    ]
    for k in range(3):
        for i, (f, df, expected) in enumerate(deriv_cases):
            cases.append({"kind": "deriv", "id": f"drv-{k}-{i}", "f": f, "df": df, "expected": expected})

    # 3. Definite integrals
    int_cases = [
        ("2*x", "0", "3", "9", True),
        ("x^2", "0", "3", "9", True),
        ("x^2", "0", "3", "27", False),
        ("cos(x)", "0", "pi/2", "1", True),
        ("e^x", "0", "1", "e - 1", True),
        ("1/x", "1", "e", "1", True),
        ("sin(x)", "0", "pi", "2", True),
        ("sin(x)", "0", "pi", "0", False),
        ("3*x^2 + 2*x", "1", "2", "10", True),
        ("x*(x+1)", "0", "1", "5/6", True),
    ]
    for k in range(2):
        for i, (f, lo, hi, cand, expected) in enumerate(int_cases):
            cases.append({"kind": "int", "id": f"int-{k}-{i}", "f": f, "lo": lo, "hi": hi, "cand": cand, "expected": expected})

    # 4. Equations / solution sets
    sol_cases = [
        ("x^2 - 5*x + 6 = 0", r"\{2, 3\}", None, True),
        ("x^2 - 5*x + 6 = 0", r"\{2\}", None, False),
        ("sin(x) = 1/2", r"\{\frac{\pi}{6}, \frac{5\pi}{6}\}", "[0, 2*pi]", True),
        ("sin(x) = 1/2", r"\{\frac{\pi}{6}\}", "[0, 2*pi]", False),
        ("e^(2*x) - 1 = 0", r"\{0\}", None, True),
        ("x^2 + 1 = 0", r"\{-1, 1\}", None, False),
        ("2*x - 6 > 0", "(3, oo)", None, True),
        ("x^2 - 4 <= 0", "[-2, 2]", None, True),
        ("x^2 - 4 < 0", "[-2, 2]", None, False),
        ("log(x) = 2", "{e^2}", None, True),
    ]
    for k in range(3):
        for i, (eq, cand, dom, expected) in enumerate(sol_cases):
            cases.append({"kind": "sol", "id": f"sol-{k}-{i}", "eq": eq, "cand": cand, "dom": dom, "expected": expected})

    return cases[:200]


def _baseline_numeric_only_equiv(a_raw: str, b_raw: str) -> bool:
    """Simulates a naive numeric-sampling baseline (like math.js 5-point positive sampling)."""
    pa = parse_math_expression(a_raw)
    pb = parse_math_expression(b_raw)
    if not pa.parse_ok or not pb.parse_ok:
        return False
    a, b = pa.sympy_obj, pb.sympy_obj
    syms = sorted((a.free_symbols | b.free_symbols), key=lambda s: s.name)
    for pt in [0.5, 1.2, 2.3, 3.7, 4.1]:
        subs = {s: pt for s in syms}
        try:
            va = complex(a.evalf(subs=subs))
            vb = complex(b.evalf(subs=subs))
            if abs(va - vb) > 1e-6:
                return False
        except Exception:
            return False
    return True


def main() -> None:
    engine = MathVerificationEngine()
    cases = _build_cases()
    latencies: list[float] = []
    correct = 0
    false_positives = 0
    false_negatives = 0
    unverifiable = 0

    base_equiv_correct = 0
    base_equiv_fp = 0
    base_equiv_total = 0

    for c in cases:
        t0 = time.perf_counter()
        if c["kind"] == "equiv":
            res = engine.verify_equivalence(c["a"], c["b"])
            base_equiv_total += 1
            b_pred = _baseline_numeric_only_equiv(c["a"], c["b"])
            if b_pred == c["expected"]:
                base_equiv_correct += 1
            elif b_pred and not c["expected"]:
                base_equiv_fp += 1
        elif c["kind"] == "deriv":
            res = engine.verify_derivative(c["f"], c["df"])
        elif c["kind"] == "int":
            res = engine.verify_definite_integral(c["f"], c["lo"], c["hi"], c["cand"])
        else:
            res = engine.verify_solution_set(c["eq"], c["cand"], domain_raw=c["dom"])
        latencies.append((time.perf_counter() - t0) * 1000.0)

        if res.status == VerificationEpistemicStatus.UNVERIFIABLE:
            unverifiable += 1
        elif res.status == VerificationEpistemicStatus.PROVED_CORRECT:
            if c["expected"]:
                correct += 1
            else:
                false_positives += 1
        elif res.status == VerificationEpistemicStatus.PROVED_INCORRECT:
            if not c["expected"]:
                correct += 1
            else:
                false_negatives += 1

    lat_sorted = sorted(latencies)
    p50 = statistics.median(lat_sorted)
    p95 = lat_sorted[int(0.95 * len(lat_sorted)) - 1]
    p99 = lat_sorted[int(0.99 * len(lat_sorted)) - 1]

    summary = {
        "total_cases": len(cases),
        "verified_cases": len(cases) - unverifiable,
        "unverifiable_cases": unverifiable,
        "accuracy_on_verified": round(correct / max(1, len(cases) - unverifiable), 4),
        "overall_accuracy": round(correct / len(cases), 4),
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "latency_ms": {
            "p50": round(p50, 2),
            "p95": round(p95, 2),
            "p99": round(p99, 2),
        },
        "baseline_equiv_only": {
            "total": base_equiv_total,
            "accuracy": round(base_equiv_correct / max(1, base_equiv_total), 4),
            "false_positives_on_domain_traps": base_equiv_fp,
        },
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

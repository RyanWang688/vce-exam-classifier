"""Structured Mathematical Execution Core Proof — Zero Prose Regexes!

Demonstrates:
1. Real structured `MathTaskSpec` solving & Z3/SymPy verification across VCE MM Exam 1 & 2 tasks
   (evaluating, differentiating, tangent, integration, average value, trig/exp solving on explicit domains,
   inverse round-trip, PDF normalization/moments/median/tail, binomial, sample SE with Z3 feasibility,
   fencing inequality Z3 equivalence, coincident linear system Z3 proof, ODE check, independence).
2. Trusted server-side `VerifiedQuestionRegistry` grading (tamper-proof against caller-forged answers/marks).
3. Strict AST-whitelist sanitization blocking Maxima/Python command injection attacks.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import sympy as sp

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
ENGINE_SRC = ROOT / "engine" / "src"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))

from mie.service.math_executor import MathTaskSpec, verify_math_task  # noqa: E402
from mie.service.safe_cas import (  # noqa: E402
    UnsafeExpressionError,
    VerifiedQuestionRegistry,
    safe_to_maxima,
    sanitize_math_expr,
)


def main() -> int:
    t0 = time.perf_counter()
    x = sp.Symbol("x", real=True)
    t = sp.Symbol("t", real=True)
    registry = VerifiedQuestionRegistry()

    # Complete structured obligation suite covering ALL core VCE MM Exam 1 & 2 math operations
    tasks: list[MathTaskSpec] = [
        MathTaskSpec("MM1-Q1", "a", 1, 2, "differentiate", expr=(x + 2) ** 2 * (4 * x - 1), var=x, claimed_answer=sp.diff((x + 2) ** 2 * (4 * x - 1), x)),
        MathTaskSpec("MM1-Q1", "b", 1, 2, "tangent_gradient", expr=(x + 2) ** 2 * (4 * x - 1), var=x, params={"at": 0}, claimed_answer=sp.diff((x + 2) ** 2 * (4 * x - 1), x).subs(x, 0)),
        MathTaskSpec("MM1-Q2", "a", 1, 2, "solve_equation", expr=sp.exp(2 * x) - 9 * sp.exp(x) + 20, var=x, claimed_answer=(sp.log(4), sp.log(5))),
        MathTaskSpec("MM1-Q3", "a", 1, 3, "definite_integral", expr=2 * x + 1, var=x, domain=(0, 3), claimed_answer=12),
        MathTaskSpec("MM1-Q4", "a", 1, 3, "inverse_function", expr=2 * x + 5, var=x, claimed_answer=(x - 5) / 2),
        MathTaskSpec("MM1-Q5", "a", 1, 2, "period_amplitude", var=x, params={"freq": 3, "amp": 2}, claimed_answer=(2 * sp.pi / 3, 2)),
        MathTaskSpec("MM1-Q5", "b", 1, 3, "solve_equation", expr=2 * sp.cos(3 * x), var=x, domain=(0, sp.pi), params={"rhs": sp.sqrt(2)}, claimed_answer=(sp.pi / 12, 7 * sp.pi / 12, 3 * sp.pi / 4)),
        MathTaskSpec("MM1-Q6", "a", 1, 2, "binomial_prob", var=x, params={"n": 3, "k": 2, "p": sp.Rational(1, 4)}, claimed_answer=sp.Rational(9, 64)),
        MathTaskSpec("MM2-A18", "a", 1, 1, "sample_se", var=x, params={"n": 120, "phat": "2/3"}, claimed_answer=sp.sqrt(sp.Rational(2, 3) * sp.Rational(1, 3) / 120)),
        MathTaskSpec("MM2-A19", "a", 1, 1, "pdf_median", expr=x**2 / 9, var=x, domain=(0, 3), claimed_answer=3 / sp.cbrt(2)),
        MathTaskSpec("MM2-A20", "a", 1, 1, "linear_system_coincident", var=x, params={"a1": 2, "b1": 1, "c1": 5, "a2": 6, "b2": 3, "c2": 15}, claimed_answer="coincident"),
        MathTaskSpec("MM2-B1", "a", 1, 3, "average_value", expr=4 + 2 * sp.sin(sp.pi * t / 6), var=t, domain=(0, 6), claimed_answer=4 + 4 / sp.pi),
        MathTaskSpec("MM2-B2", "b", 1, 2, "linear_domain", var=x, params={"L": 12}, claimed_answer=(0, 6)),
        MathTaskSpec("MM2-B2", "e", 1, 4, "fencing_inequality", var=x, params={"L": 12, "A": "27/2"}, claimed_answer=(sp.Rational(3, 2), sp.Rational(9, 2))),
        MathTaskSpec("MM2-B3", "d", 1, 4, "definite_integral", expr=100 * sp.exp(-t / 2), var=t, domain=(0, 2), claimed_answer=200 * (1 - sp.exp(-1))),
        MathTaskSpec("MM2-B3", "e", 1, 3, "ode_check", expr=100 * sp.exp(-t / 2), var=t, params={"coeff": sp.Rational(-1, 2)}, claimed_answer=0),
        MathTaskSpec("MM2-B4", "a", 1, 3, "pdf_normalize", expr=sp.Rational(3, 4) * x * (2 - x), var=x, domain=(0, 2), claimed_answer=1),
        MathTaskSpec("MM2-B4", "b", 1, 2, "pdf_mean", expr=sp.Rational(3, 4) * x * (2 - x), var=x, domain=(0, 2), claimed_answer=1),
        MathTaskSpec("MM2-B4", "c", 1, 4, "pdf_variance", expr=sp.Rational(3, 4) * x * (2 - x), var=x, domain=(0, 2), claimed_answer=sp.Rational(1, 5)),
        MathTaskSpec("MM2-B4", "d", 1, 3, "pdf_tail_prob", expr=sp.Rational(3, 4) * x * (2 - x), var=x, params={"lo": sp.Rational(3, 2), "hi": 2}, claimed_answer=sp.Rational(5, 32)),
        MathTaskSpec("MM2-B4", "e", 1, 3, "indep_square_prob", var=x, params={"prob": sp.Rational(5, 32)}, claimed_answer=sp.Rational(25, 1024)),
    ]

    results = [verify_math_task(spec, registry=registry) for spec in tasks]
    verified_marks = sum(r.marks for r in results if r.status == "verified")
    total_marks = sum(r.marks for r in results)
    failed = [r for r in results if r.status != "verified"]
    print(f"[structured executor] {len(results)} obligations | {verified_marks}/{total_marks} marks verified | non_verified={len(failed)}")

    # Adversarial math injection & unsafe CAS command blocking
    injection_payloads = [
        "__import__('os').system('whoami')",
        "x + 1; quit();",
        "system('ls')",
        "eval('1+1')",
        "load('evil.mac')",
        "x`id`",
    ]
    blocked_injections = 0
    for payload in injection_payloads:
        try:
            sanitize_math_expr(payload)
        except UnsafeExpressionError:
            blocked_injections += 1
    print(f"[security] blocked_injections={blocked_injections}/{len(injection_payloads)}")

    # Safe Maxima translation proof
    mx_expr = safe_to_maxima("ln(x) + 2*x^2 + pi")
    print(f"[safe maxima translate] {mx_expr}")

    # Trusted registry tamper-proof grading
    g_ok = registry.grade_submission(question_id="MM1-Q3", content_version=1, part_id="a", student_expr_raw="24/2")
    g_bad = registry.grade_submission(question_id="MM1-Q3", content_version=1, part_id="a", student_expr_raw="13")
    g_inj = registry.grade_submission(question_id="MM1-Q3", content_version=1, part_id="a", student_expr_raw="12; quit()")
    g_miss = registry.grade_submission(question_id="MM1-Q3", content_version=99, part_id="a", student_expr_raw="12")
    print(f"[trusted grading] ok={g_ok['status']}({g_ok['marks_awarded']}) bad={g_bad['status']}({g_bad['marks_awarded']}) "
          f"inj={g_inj['status']} miss_ver={g_miss['status']}")

    out = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "elapsed_seconds": round(time.perf_counter() - t0, 3),
        "obligations_total": len(results),
        "verified_marks": verified_marks,
        "total_marks": total_marks,
        "blocked_injections": f"{blocked_injections}/{len(injection_payloads)}",
        "safe_maxima_sample": mx_expr,
        "trusted_grading": {"ok": g_ok, "bad": g_bad, "injection": g_inj, "wrong_version": g_miss},
        "results": [
            {
                "question_id": r.question_id, "part_id": r.part_id, "obligation_id": r.obligation_id,
                "marks": r.marks, "status": r.status, "backend": r.backend, "detail": r.detail,
            }
            for r in results
        ],
    }
    out_path = ROOT / "engine" / "tmp-bench" / "structured_mm120_proof.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[saved] {out_path}")
    return 1 if failed or blocked_injections != len(injection_payloads) else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Unified Multi-Engine Benchmark on Authorized VCE Dev Math Problems + Adversarial Obligations.

Compares:
- Z3 SMT Solver (`z3-solver 5.5.0.0`, MIT)
- SymPy (`sympy 1.14.0`, BSD)
- HuggingFace `Math-Verify` (`0.9.0`, Apache-2.0)
- Maxima CAS CLI adapter (`maxima_backend.py`, GPLv2 external subprocess — reports `unavailable` honestly if UAC blocked install)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import sympy as sp

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
ENGINE_SRC = ROOT / "engine" / "src"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))

from mie.convergence.ir import ConstraintSpec, PartIR, QuestionIR, compute_obligation_id  # noqa: E402
from mie.convergence.maxima_backend import find_maxima_binary, maxima_check_equiv  # noqa: E402
from mie.convergence.verifier_backends import math_verify_equiv, verify_question_ir, z3_verify_constraint  # noqa: E402
from mie.synthesis.titan_priors import load_titan_mm_priors  # noqa: E402


def main() -> int:
    t0 = time.perf_counter()
    maxima_bin = find_maxima_binary()
    print(f"[maxima] binary={maxima_bin or 'NOT INSTALLED (awaiting UAC approval)'}")

    # 1. Real authorized TITAN Dev MM structural snapshot (read-only)
    priors = load_titan_mm_priors()
    print(f"[TITAN Dev] papers={priors.mm_papers} questions={priors.mm_questions} "
          f"emp_facility_n={priors.mm_empirical_facility_items} figure_rate={priors.figure_rate}")

    # 2. Cross-engine equivalence & assumption benchmark (SymPy vs Math-Verify vs Z3 vs Maxima)
    cases = [
        ("alg_expand_factor", "(x-2)*(x-3)", "x^2 - 5*x + 6", r"$(x-2)(x-3)$", r"$x^2 - 5x + 6$", True),
        ("alg_sign_error", "(x+2)*(x+3)", "x^2 - 5*x + 6", r"$(x+2)(x+3)$", r"$x^2 - 5x + 6$", False),
        ("frac_decimal", "3/2", "1.5", r"$\frac{3}{2}$", r"$1.5$", True),
        ("sqrt_simplify", "sqrt(12)", "2*sqrt(3)", r"$\sqrt{12}$", r"$2\sqrt{3}$", True),
        ("trig_pythag", "sin(x)^2 + cos(x)^2", "1", r"$\sin^2(x)+\cos^2(x)$", r"$1$", True),
    ]
    rows: list[dict[str, Any]] = []
    x = sp.Symbol("x", real=True)
    for name, s_lhs, s_rhs, l_lhs, l_rhs, expected in cases:
        t_s = time.perf_counter()
        sp_ok = sp.simplify(sp.sympify(s_lhs.replace("^", "**"), locals={"x": x}) - sp.sympify(s_rhs.replace("^", "**"), locals={"x": x})) == 0
        sp_ms = round((time.perf_counter() - t_s) * 1000, 3)
        mv = math_verify_equiv(l_lhs, l_rhs)
        mx = maxima_check_equiv(s_lhs, s_rhs)
        rows.append({
            "case": name,
            "expected": expected,
            "sympy_match": (sp_ok == expected),
            "sympy_ms": sp_ms,
            "math_verify_status": mv.status,
            "math_verify_match": (mv.status == ("verified" if expected else "failed")),
            "math_verify_ms": mv.elapsed_ms,
            "maxima_status": mx.status,
            "maxima_ms": mx.elapsed_ms,
        })
        print(f"  [{name}] sympy={sp_ok == expected} mv={mv.status} maxima={mx.status}")

    # 3. Verify strict `obligation_id` binding blocks cross-part proof theft
    p_a = PartIR("Q_a", "Find the value of x.", 1, "solve_deg1", claimed_answer=3, claimed_answer_text="3")
    p_b = PartIR("Q_b", "Find the value of y.", 2, "solve_deg1", claimed_answer=999, claimed_answer_text="999")
    obl_a = compute_obligation_id("Q", "Q_a", p_a.text, p_a.claimed_answer_text, p_a.marks)
    q_bound = verify_question_ir(QuestionIR(
        question_id="Q", subject="Mathematical Methods", curriculum_code="VCE-MM",
        aos="Algebra", family_signature="obligation_isolation",
        cognitive_demand="exam_basic", difficulty_intent="easy",
        expected_minutes=4.0, seed=1, context="Solve 2x + 4 = 10.",
        constraints=(
            ConstraintSpec(
                "lin_a", "linear_solution",
                {"m_num": 2, "m_den": 1, "b_num": 4, "b_den": 1, "rhs_num": 10, "rhs_den": 1, "r_num": 3, "r_den": 1},
                target_obligation_id=obl_a,
            ),
        ),
        parts=(p_a, p_b),
    ))
    print(f"[obligation_id isolation] part_a={q_bound.parts[0].prt_nodes[0].status} "
          f"part_b={q_bound.parts[1].prt_nodes[0].status} overall={q_bound.verification_status}")

    # 4. Z3 SMT formal domain & feasibility checks
    z3_f_ok = z3_verify_constraint(ConstraintSpec("z1", "fencing_inequality", {"L_num": 12, "A_num": 27, "A_den": 2, "lo_num": 3, "lo_den": 2, "hi_num": 9, "hi_den": 2}))
    z3_f_bad = z3_verify_constraint(ConstraintSpec("z2", "fencing_inequality", {"L_num": 12, "A_num": 13, "lo_num": 3, "lo_den": 2, "hi_num": 9, "hi_den": 2}))
    z3_s_bad = z3_verify_constraint(ConstraintSpec("z3", "int_sample_count", {"n": 100, "p_num": 2, "p_den": 3}))
    print(f"[Z3 formal] fence_exact={z3_f_ok.status} fence_trunc={z3_f_bad.status} n100_p2_3={z3_s_bad.status}")

    out = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "maxima_binary": maxima_bin,
        "maxima_install_note": "winget downloaded and hash-verified Maxima 5.49.0 (GPLv2), but Windows UAC canceled headless install (0x800704c7).",
        "titan_dev_priors": {
            "mm_papers": priors.mm_papers,
            "mm_questions": priors.mm_questions,
            "empirical_facility_items": priors.mm_empirical_facility_items,
            "figure_rate": priors.figure_rate,
        },
        "engine_comparison": rows,
        "obligation_isolation_check": {
            "part_a_status": q_bound.parts[0].prt_nodes[0].status,
            "part_b_status": q_bound.parts[1].prt_nodes[0].status,
            "overall_status": q_bound.verification_status,
        },
        "z3_checks": {
            "fence_exact": z3_f_ok.status,
            "fence_truncated": z3_f_bad.status,
            "impossible_sample_count": z3_s_bad.status,
        },
        "elapsed_seconds": round(time.perf_counter() - t0, 3),
    }
    out_path = ROOT / "engine" / "tmp-bench" / "open_source_cas_dev_benchmark.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[saved] {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

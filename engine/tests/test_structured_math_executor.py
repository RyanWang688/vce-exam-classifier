"""Tests for the zero-regex structured MathExecutor, AST-safe CAS sanitizer, and trusted registry."""

from __future__ import annotations

import pytest
import sympy as sp

from mie.service.math_executor import MathTaskSpec, verify_math_task
from mie.service.safe_cas import (
    TrustedPartRecord,
    UnsafeExpressionError,
    VerifiedQuestionRegistry,
    safe_parse_sympy,
    safe_to_maxima,
    sanitize_math_expr,
)


def test_safe_cas_blocks_injections_and_translates_maxima() -> None:
    for bad in (
        "__import__('os').system('id')",
        "x + 1; quit();",
        "system('ls')",
        "eval('1+1')",
        "load('evil.mac')",
        "x`whoami`",
        "",
        "x" * 250,
    ):
        with pytest.raises(UnsafeExpressionError):
            sanitize_math_expr(bad)

    assert safe_to_maxima("ln(x) + 2*x^2 + pi") == "log(x) + 2*x^2 + %pi"
    assert sp.simplify(safe_parse_sympy("2*x + 4") - (2 * sp.Symbol("x", real=True) + 4)) == 0


def test_structured_executor_verifies_and_rejects_counterexamples() -> None:
    x = sp.Symbol("x", real=True)
    reg = VerifiedQuestionRegistry()

    # Correct structured solve over explicit trig interval
    ok_trig = verify_math_task(MathTaskSpec(
        "Q1", "a", 1, 3, "solve_equation",
        expr=2 * sp.cos(3 * x), var=x, domain=(0, sp.pi), params={"rhs": sp.sqrt(2)},
        claimed_answer=(sp.pi / 12, 7 * sp.pi / 12, 3 * sp.pi / 4),
    ))
    assert ok_trig.status == "verified"

    # Missing root MUST fail!
    bad_trig = verify_math_task(MathTaskSpec(
        "Q1", "a_bad", 1, 3, "solve_equation",
        expr=2 * sp.cos(3 * x), var=x, domain=(0, sp.pi), params={"rhs": sp.sqrt(2)},
        claimed_answer=(sp.pi / 12, 7 * sp.pi / 12),
    ))
    assert bad_trig.status == "failed"

    # Impossible sample count n=100, p=2/3 MUST fail via Z3!
    bad_se = verify_math_task(MathTaskSpec(
        "A18", "a", 1, 1, "sample_se", var=x,
        params={"n": 100, "phat": "2/3"}, claimed_answer=sp.sqrt(2) / 30,
    ))
    assert bad_se.status == "failed"

    # Truncated fencing inequality L=12, A=13 vs [3/2, 9/2] MUST fail via Z3!
    bad_fence = verify_math_task(MathTaskSpec(
        "B2", "e", 1, 4, "fencing_inequality", var=x,
        params={"L": 12, "A": "13"}, claimed_answer=(sp.Rational(3, 2), sp.Rational(9, 2)),
    ))
    assert bad_fence.status == "failed"

    # Register verified integral & test tamper-proof grading
    ok_int = verify_math_task(MathTaskSpec(
        "Q3", "a", 1, 3, "definite_integral",
        expr=2 * x + 1, var=x, domain=(0, 3), claimed_answer=12,
    ), registry=reg)
    assert ok_int.status == "verified"
    assert reg.grade_submission(question_id="Q3", content_version=1, part_id="a", student_expr_raw="24/2")["marks_awarded"] == 3
    assert reg.grade_submission(question_id="Q3", content_version=1, part_id="a", student_expr_raw="11")["status"] == "failed"
    assert reg.grade_submission(question_id="Q3", content_version=1, part_id="a", student_expr_raw="12; quit()")["status"] == "failed"
    assert reg.grade_submission(question_id="Q3", content_version=2, part_id="a", student_expr_raw="12")["status"] == "unverified"

    with pytest.raises(ValueError, match="Cannot register non-verified"):
        reg.register(TrustedPartRecord("X", 1, "a", "obl", "1", 1, "unverified"))

    # Immutability: overwriting an already-registered (question_id, content_version, part_id) MUST fail!
    with pytest.raises(ValueError, match="Immutable version violation"):
        reg.register(TrustedPartRecord("Q3", 1, "a", "obl_forged", "999", 3, "verified"))

    # Unified math_service_v1 entry point wires structured execution + immutable registry
    from mie.service.math_service_v1 import grade_trusted_submission, verify_structured_task

    fresh_reg = VerifiedQuestionRegistry()
    u_res = verify_structured_task(
        MathTaskSpec("U1", "a", 1, 2, "evaluate", expr=x**2 + 1, var=x, params={"at": 3}, claimed_answer=10),
        registry=fresh_reg,
    )
    assert u_res.status == "verified"
    assert grade_trusted_submission(question_id="U1", content_version=1, part_id="a", student_expr_raw="10", registry=fresh_reg)["marks_awarded"] == 2
    assert grade_trusted_submission(question_id="U1", content_version=1, part_id="a", student_expr_raw="11", registry=fresh_reg)["status"] == "failed"

    # Duplicate MCQ option MUST fail!
    bad_mcq = verify_math_task(MathTaskSpec(
        "MC1", "a", 1, 1, "evaluate",
        expr=x**2, var=x, params={"at": 2}, claimed_answer=4,
        options=(4, sp.Rational(8, 2), 3, 5, 6), key="A",
    ))
    assert bad_mcq.status == "failed"

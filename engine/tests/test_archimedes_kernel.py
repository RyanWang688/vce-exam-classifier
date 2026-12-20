"""PROJECT ARCHIMEDES Kernel, Persistent Registry, Graph Verifier & Hypothesis Property Tests."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import sympy as sp
from hypothesis import given, settings
from hypothesis import strategies as st

from mie.archimedes import (
    CanonicalDomain,
    ObligationBundle,
    PersistentVerifiedRegistry,
    canonical_content_hash,
    solve_and_verify,
    verify_graph_spec,
    verify_proof_token,
)
from mie.service.math_executor import MathTaskSpec, verify_math_task


def test_all_7_core_semantic_defects_rejected_by_general_invariants() -> None:
    x = sp.Symbol("x", real=True)
    t = sp.Symbol("t", real=True)

    # 1. PDF integral=1, claimed=999
    assert verify_math_task(MathTaskSpec("D1", "a", 1, 3, "pdf_normalize", expr=sp.Rational(3, 4) * x * (2 - x), var=x, domain=(0, 2), claimed_answer=999)).status == "failed"
    # 2. ODE residual=0, claimed=999
    assert verify_math_task(MathTaskSpec("D2", "a", 1, 3, "ode_check", expr=100 * sp.exp(-t / 2), var=t, params={"coeff": sp.Rational(-1, 2)}, claimed_answer=999)).status == "failed"
    # 3. Binomial p > 1
    assert verify_math_task(MathTaskSpec("D3", "a", 1, 2, "binomial_prob", var=x, params={"n": 3, "k": 2, "p": sp.Rational(3, 2)}, claimed_answer=sp.Rational(-27, 8))).status == "failed"
    # 4. sin(x)=0 on Reals with finite 2-element tuple
    assert verify_math_task(MathTaskSpec("D4", "a", 1, 2, "solve_equation", expr=sp.sin(x), var=x, domain=None, claimed_answer=(0, sp.pi))).status == "failed"
    # 5. Unnormalized PDF mean
    assert verify_math_task(MathTaskSpec("D5", "a", 1, 2, "pdf_mean", expr=x**2, var=x, domain=(0, 3), claimed_answer=sp.Rational(81, 4))).status == "failed"
    # 6. MCQ duplicate options & missing key
    assert verify_math_task(MathTaskSpec("D6", "a", 1, 1, "evaluate", expr=x**2, var=x, params={"at": 2}, claimed_answer=4, options=(4, 4, 2, 3, 5), key=None)).status == "failed"
    # 7. Negative frequency giving negative period
    assert verify_math_task(MathTaskSpec("D7", "a", 1, 2, "period_amplitude", var=x, params={"freq": -3, "amp": 2}, claimed_answer=(-2 * sp.pi / 3, 2))).status == "failed"

    # Valid counterparts MUST pass!
    assert verify_math_task(MathTaskSpec("OK1", "a", 1, 3, "pdf_normalize", expr=sp.Rational(3, 4) * x * (2 - x), var=x, domain=(0, 2), claimed_answer=1)).status == "verified"
    assert verify_math_task(MathTaskSpec("OK2", "a", 1, 3, "ode_check", expr=100 * sp.exp(-t / 2), var=t, params={"coeff": sp.Rational(-1, 2)}, claimed_answer=0)).status == "verified"
    assert verify_math_task(MathTaskSpec("OK3", "a", 1, 2, "binomial_prob", var=x, params={"n": 3, "k": 2, "p": sp.Rational(1, 4)}, claimed_answer=sp.Rational(9, 64))).status == "verified"
    assert verify_math_task(MathTaskSpec("OK4", "a", 1, 2, "solve_equation", expr=sp.sin(x), var=x, domain=(0, sp.pi), claimed_answer=(0, sp.pi))).status == "verified"
    assert verify_math_task(MathTaskSpec("OK5", "a", 1, 2, "period_amplitude", var=x, params={"freq": -3, "amp": 2}, claimed_answer=(2 * sp.pi / 3, 2))).status == "verified"
    assert verify_math_task(MathTaskSpec("OK6", "a", 1, 1, "evaluate", expr=x**2, var=x, params={"at": 2}, claimed_answer=4, options=(1, 2, 3, 4, 5), key="D")).status == "verified"


def test_canonical_hash_sensitivity_to_options_key_domain_and_graph() -> None:
    x = sp.Symbol("x", real=True)
    base = ObligationBundle(
        exam_id="E1", question_id="Q1", part_id="a", content_version=1,
        expr=x**2, var=x, domain=CanonicalDomain("closed", 0, 2),
        goal="evaluate", params={"at": 2}, options=(1, 2, 3, 4, 5), key="D",
        graph_hash="g1", claimed_answer=4, rubric=("Eval at 2.",), marks=1,
    )
    h0 = canonical_content_hash(base)
    assert canonical_content_hash(replace(base, options=(4, 1, 2, 3, 5), key="A")) != h0
    assert canonical_content_hash(replace(base, key="E")) != h0
    assert canonical_content_hash(replace(base, domain=CanonicalDomain("open", 0, 2))) != h0
    assert canonical_content_hash(replace(base, graph_hash="g2")) != h0
    assert canonical_content_hash(replace(base, rubric=("Different criterion.",))) != h0


def test_persistent_registry_token_auth_idempotency_and_immutability(tmp_path: Path) -> None:
    x = sp.Symbol("x", real=True)
    reg = PersistentVerifiedRegistry(db_path=tmp_path / "arch.sqlite")

    proof = solve_and_verify(ObligationBundle(
        question_id="R1", part_id="a", content_version=1,
        expr=2 * x + 1, var=x, goal="evaluate", params={"at": 3}, claimed_answer=7, marks=2,
    ))
    assert proof.status == "verified"
    assert verify_proof_token(proof) is True

    # Register once + idempotent second call
    rec1 = reg.register_proof(proof)
    rec2 = reg.register_proof(proof)
    assert rec1["obligation_id"] == rec2["obligation_id"]

    # Forged proof token MUST be rejected!
    forged = replace(proof, proof_token="0" * 64)
    with pytest.raises(ValueError, match="Invalid proof_token"):
        reg.register_proof(forged)

    # Different answer on same (question_id, content_version, part_id) MUST be rejected!
    proof_diff = solve_and_verify(ObligationBundle(
        question_id="R1", part_id="a", content_version=1,
        expr=2 * x + 2, var=x, goal="evaluate", params={"at": 3}, claimed_answer=8, marks=2,
    ))
    with pytest.raises(ValueError, match="Immutable version violation"):
        reg.register_proof(proof_diff)

    # Tamper-proof grading strictly from SQLite
    assert reg.grade_submission(question_id="R1", content_version=1, part_id="a", student_expr_raw="14/2")["marks_awarded"] == 2
    assert reg.grade_submission(question_id="R1", content_version=1, part_id="a", student_expr_raw="8")["status"] == "failed"
    assert reg.grade_submission(question_id="R1", content_version=1, part_id="a", student_expr_raw="7; quit()")["status"] == "failed"
    assert reg.grade_submission(question_id="R1", content_version=9, part_id="a", student_expr_raw="7")["status"] == "requires_human_review"


def test_graph_verifier_and_unsupported_goal() -> None:
    x = sp.Symbol("x", real=True)
    ok_g = verify_graph_spec(expr=x**2 + 1, var=x, trace_points=((0.0, 1.0), (1.0, 2.0), (2.0, 5.0)), claimed_y_intercept=1)
    assert ok_g.status == "verified"
    bad_g = verify_graph_spec(expr=x**2 + 1, var=x, trace_points=((0.0, 9.0), (1.0, 2.0)))
    assert bad_g.status == "failed"
    bad_y0 = verify_graph_spec(expr=x**2 + 1, var=x, trace_points=((0.0, 1.0), (1.0, 2.0)), claimed_y_intercept=5)
    assert bad_y0.status == "failed"
    assert verify_graph_spec(expr=x**2, var=x, trace_points=()).status == "failed"

    # Unsupported goal returns explicit 'unsupported'
    unsup = solve_and_verify(ObligationBundle(question_id="U1", part_id="a", goal="magic_theorem"))
    assert unsup.status == "unsupported"


@settings(max_examples=25, deadline=None)
@given(
    freq=st.integers(min_value=-10, max_value=10).filter(lambda v: v != 0),
    amp=st.integers(min_value=-10, max_value=10).filter(lambda v: v != 0),
)
def test_property_period_is_always_positive(freq: int, amp: int) -> None:
    """Property test: any claimed negative period must be rejected; 2π/|freq| must pass."""
    x = sp.Symbol("x", real=True)
    pos_period = sp.simplify(2 * sp.pi / abs(freq))
    ok = solve_and_verify(ObligationBundle(
        question_id="PROP", part_id="a", var=x, goal="period_amplitude",
        params={"freq": freq, "amp": amp}, claimed_answer=(pos_period, abs(amp)),
    ))
    assert ok.status == "verified"
    bad = solve_and_verify(ObligationBundle(
        question_id="PROP", part_id="a", var=x, goal="period_amplitude",
        params={"freq": freq, "amp": amp}, claimed_answer=(-pos_period, abs(amp)),
    ))
    assert bad.status == "failed"


def test_out_of_domain_eval_and_symbolic_pdf_nonneg_and_student_bridge() -> None:
    from mie.archimedes import (
        normalize_pdf_math,
        solve_anonymous_student_problem,
        strip_exam_cover_boilerplate,
    )

    x = sp.Symbol("x", real=True)

    # Out-of-domain evaluation & tangent MUST fail!
    assert solve_and_verify(ObligationBundle(
        question_id="OOD1", part_id="a", expr=x**2, var=x,
        domain=CanonicalDomain("closed", 0, 2), goal="evaluate", params={"at": 5}, claimed_answer=25,
    )).status == "failed"
    assert solve_and_verify(ObligationBundle(
        question_id="OOD2", part_id="a", expr=x**2, var=x,
        domain=CanonicalDomain("closed", 0, 2), goal="tangent_gradient", params={"at": -1}, claimed_answer=-2,
    )).status == "failed"

    # Negative PDF region MUST be rejected by exact symbolic minimum (NOT finite sampling!)
    assert solve_and_verify(ObligationBundle(
        question_id="PDF-NEG", part_id="a", expr=sp.Rational(3, 4) * x * (2 - x), var=x,
        domain=CanonicalDomain("closed", -1, 2), goal="pdf_mean", claimed_answer=0,
    )).status == "failed"

    # Student-facing semantic bridge (zero teacher answers!)
    raw_cover = "Mathematical Methods Diagrams with numbered axes are drawn to scale. Name Independent practice paper · 80 marks For f(x) = 5x+ 2 and g(x) = x ^3 , the value of f(g(4)) is"
    assert strip_exam_cover_boilerplate(raw_cover).startswith("For f(x)")
    assert "exp(-3*x)" in normalize_pdf_math("5e -3x + 1")

    s_comp = solve_anonymous_student_problem(problem_id="S1", student_text=raw_cover, options=["320", "66", "8002", "10648", "322"])
    assert s_comp.status == "solved" and s_comp.selected_option == "E"
    assert s_comp.obligation_id.startswith("arch_")

    # Duplicate CORRECT MCQ options MUST fail closed (never solved!)
    s_dup_ok = solve_anonymous_student_problem(problem_id="S1-DUP", student_text=raw_cover, options=["322", "644/2", "8002", "10648", "66"])
    assert s_dup_ok.status == "failed"

    # Duplicate DISTRACTOR MCQ options MUST also fail closed!
    s_dup_dist = solve_anonymous_student_problem(problem_id="S1-DIST", student_text=raw_cover, options=["322", "1", "2/2", "4", "5"])
    assert s_dup_dist.status == "failed"

    # Separated student input contract v2 schema
    from mie.archimedes import SeparatedStudentProblem, export_student_input_schema
    schema = export_student_input_schema()
    props = schema["schema"]["properties"]
    for field_name in ("exam_instructions", "question_context", "student_stem", "mathematical_expressions", "question_parts", "options", "visual_evidence", "marks"):
        assert field_name in props
    assert SeparatedStudentProblem(problem_id="P1", student_stem="Solve 2x = 4", marks=1).marks == 1

    s_eq = solve_anonymous_student_problem(problem_id="S2", student_text="The solution of ln(x-3) = 4 ln 6 is", options=["1296", "1299", "6561", "27", "1293"])
    assert s_eq.status == "solved" and s_eq.selected_option == "B"

    s_area = solve_anonymous_student_problem(problem_id="S3", student_text="The area under the graph of f(x) = 5x ^2 + 1 on [0, 3] is", options=["141/2", "45", "48", "138", "16"])
    assert s_area.status == "solved" and s_area.selected_option == "C"

    s_vis = solve_anonymous_student_problem(problem_id="S4", student_text="Find the area of the shaded fin.", has_figure=True)
    assert s_vis.status == "requires_visual"

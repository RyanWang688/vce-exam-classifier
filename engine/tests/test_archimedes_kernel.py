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


def test_student_bridge_domain_enforcement_and_v2_entry() -> None:
    from mie.archimedes import (
        SeparatedStudentProblem,
        StudentPartInput,
        parse_domain_qualifier,
        solve_anonymous_student_problem,
        solve_separated_student_problem,
    )

    # 1. Exact review defect: "For x in [0,1], the solution of 2x = 6 is" MUST NOT return solved: 3!
    s_ood = solve_anonymous_student_problem(
        problem_id="DOM-OOD",
        student_text="For x in [0,1], the solution of 2x = 6 is",
    )
    assert s_ood.status == "failed"
    assert s_ood.computed_answer == "∅"

    # 2. In-domain equation with Unicode ∈ succeeds and binds domain in proof
    s_in = solve_anonymous_student_problem(
        problem_id="DOM-IN",
        student_text="For x ∈ [0, 5], the solution of 2x = 6 is",
    )
    assert s_in.status == "solved"
    assert s_in.computed_answer == "3"
    assert s_in.obligation_id.startswith("arch_")

    # 3. Single-sided inequality domain
    dom, has_q, err = parse_domain_qualifier("For x >= 4, the solution of 2x = 6 is")
    assert has_q and dom is not None and not err
    s_ineq = solve_anonymous_student_problem(
        problem_id="DOM-INEQ",
        student_text="For x >= 4, the solution of 2x = 6 is",
    )
    assert s_ineq.status == "failed" and s_ineq.computed_answer == "∅"

    # 4. Unparsed explicit domain qualifier fails closed (never defaults to R!)
    s_unparsed = solve_anonymous_student_problem(
        problem_id="DOM-UNPARSED",
        student_text="For x in R \\ {0}, the solution of 2x = 6 is",
    )
    assert s_unparsed.status == "abstained"
    assert s_unparsed.category == "domain_unparsed"

    # 5. Multiple solutions must abstain rather than dropping a root
    s_multi = solve_anonymous_student_problem(
        problem_id="EQ-MULTI",
        student_text="The solution of x^2 = 4 is",
    )
    assert s_multi.status == "abstained"

    # 6. Official student-problem-input/v2 entry point consumes all 8 fields
    p_ok = SeparatedStudentProblem(
        problem_id="V2-OK",
        exam_instructions="Answer in exact form. No calculator allowed.",
        question_context="Consider a linear equation.",
        student_stem="For x in [0, 5], the solution of 2x = 6 is",
        options=["1", "2", "3", "4", "5"],
        marks=1,
    )
    r_ok = solve_separated_student_problem(p_ok)
    assert r_ok.status == "solved" and r_ok.selected_option == "C"

    # Missing stem -> abstained
    r_empty = solve_separated_student_problem(
        SeparatedStudentProblem(problem_id="V2-EMPTY", student_stem="   ", marks=1)
    )
    assert r_empty.status == "abstained" and r_empty.category == "incomplete_input"

    # Contradictory marks -> failed
    r_marks = solve_separated_student_problem(
        SeparatedStudentProblem(
            problem_id="V2-MARKS",
            student_stem="The solution of 2x = 6 is",
            question_parts=[StudentPartInput(label="a", text="Solve", marks=2)],
            marks=3,
        )
    )
    assert r_marks.status == "failed" and r_marks.category == "contradictory_marks"

    # Visual dependency without trace_points -> requires_visual
    r_vis = solve_separated_student_problem(
        SeparatedStudentProblem(
            problem_id="V2-VIS",
            student_stem="Using the graph shown below, find the turning point.",
            marks=2,
        )
    )
    assert r_vis.status == "requires_visual"


def test_olympus_domain_propagation_instructions_visual_and_service_v1() -> None:
    from mie.archimedes import (
        CanonicalDomain,
        ObligationBundle,
        SeparatedStudentProblem,
        VisualEvidenceInput,
        solve_and_verify,
        solve_anonymous_student_problem,
        solve_separated_student_problem,
    )
    from mie.service.math_service_v1 import (
        estimate_difficulty,
        solve_student_problem,
        verify_visual_evidence,
    )

    # 1. Exact OLYMPUS review defect: gradient MUST enforce active domain!
    g_ood = solve_anonymous_student_problem(
        problem_id="GRAD-OOD",
        student_text="For x in [0,1], the gradient of f(x) = x² at x = 2 is",
    )
    assert g_ood.status == "failed"
    assert g_ood.computed_answer != "4"

    # In-domain gradient still succeeds
    g_in = solve_anonymous_student_problem(
        problem_id="GRAD-IN",
        student_text="For x in [0,3], the gradient of f(x) = x² at x = 2 is",
    )
    assert g_in.status == "solved" and g_in.computed_answer == "4"

    # 2. exam_instructions domain constraint MUST be enforced just like question_context!
    inst_ood = solve_student_problem(
        SeparatedStudentProblem(
            problem_id="INST-OOD",
            exam_instructions="All variables satisfy x in [0, 1]. Exact values required.",
            student_stem="The solution of 2x = 6 is",
            marks=1,
        )
    )
    assert inst_ood.status == "failed" and inst_ood.computed_answer == "∅"

    # Conflicting domains between exam_instructions and student_stem -> domain_conflict
    inst_conflict = solve_separated_student_problem(
        SeparatedStudentProblem(
            problem_id="INST-CONF",
            exam_instructions="For x in [0, 2].",
            student_stem="For x in [4, 6], the solution of 2x = 6 is",
            marks=1,
        )
    )
    assert inst_conflict.status == "failed" and inst_conflict.category == "domain_conflict"

    # 3. visual_evidence enters solving/verification kernel & respects scale_status
    vis_ok = solve_separated_student_problem(
        SeparatedStudentProblem(
            problem_id="VIS-OK",
            student_stem="For x in [0,3], the gradient of f(x) = x^2 at x = 2 is",
            visual_evidence=[
                VisualEvidenceInput(
                    figure_id="fig1",
                    scale_status="to_scale",
                    trace_points=[(0.0, 0.0), (1.0, 1.0), (2.0, 4.0), (3.0, 9.0)],
                    claimed_y_intercept=0,
                )
            ],
            marks=1,
        )
    )
    assert vis_ok.status == "solved" and "trace verified" in vis_ok.reason

    vis_bad = solve_separated_student_problem(
        SeparatedStudentProblem(
            problem_id="VIS-BAD",
            student_stem="For x in [0,3], the gradient of f(x) = x^2 at x = 2 is",
            visual_evidence=[
                VisualEvidenceInput(
                    figure_id="fig2",
                    scale_status="to_scale",
                    trace_points=[(0.0, 5.0), (1.0, 6.0), (2.0, 9.0)],
                )
            ],
            marks=1,
        )
    )
    assert vis_bad.status == "failed" and vis_bad.category == "visual_contradiction"

    # not_to_scale diagram MUST NOT be treated as exact numerical proof
    nts = verify_visual_evidence(
        expr_str="x**2",
        visual=VisualEvidenceInput(
            figure_id="fig3",
            scale_status="not_to_scale",
            trace_points=[(0.0, 0.0), (2.0, 4.0)],
        ),
    )
    assert nts.status == "unverified"

    # 4. definite_integral out-of-domain guard in kernel
    import sympy as sp

    x = sp.Symbol("x", real=True)
    int_ood = solve_and_verify(
        ObligationBundle(
            question_id="INT-OOD",
            part_id="a",
            expr=x**2,
            var=x,
            domain=CanonicalDomain("closed", 0, 1),
            goal="definite_integral",
            params={"lo": 0, "hi": 2},
            claimed_answer=sp.Rational(8, 3),
        )
    )
    assert int_ood.status == "failed" and int_ood.computed == "OUT_OF_DOMAIN"

    # 5. Unified estimate_difficulty refuses position-gaming for MCQ
    d_mcq = estimate_difficulty(question_type="mcq")
    assert d_mcq["estimated_facility"] is None
    assert d_mcq["applicability"] == "low_confidence_content_only"
    assert d_mcq["production_status"] == "HOLD"

    d_er = estimate_difficulty(question_type="exam2_er", dependency_in_degree=2, has_figure=True, n_steps=3)
    assert isinstance(d_er["estimated_facility"], float)
    assert d_er["production_status"] == "HOLD"

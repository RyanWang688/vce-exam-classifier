"""Tests for the canonical `nexus-math-service/v1` contract and stateless math service facade."""

from __future__ import annotations

from mie.service.contract_v1 import (
    CONTRACT_VERSION,
    ConstraintInput,
    PartInput,
    QuestionVerificationRequest,
    StudentAnswerEvalRequest,
    export_contract_json_schema,
)
from mie.service.math_service_v1 import (
    check_feasibility,
    evaluate_student_answer,
    verify_exam_bundle,
    verify_question_parts,
)


def test_contract_schema_export() -> None:
    bundle = export_contract_json_schema()
    assert bundle["contract_version"] == CONTRACT_VERSION
    assert "QuestionVerificationRequest" in bundle["schemas"]
    assert "ExamBundleVerificationResponse" in bundle["schemas"]


def test_math_service_feasibility_verification_and_grading() -> None:
    feas = check_feasibility([
        ConstraintInput(name="ok", kind="int_sample_count", params={"n": 120, "p_num": 2, "p_den": 3}),
        ConstraintInput(name="bad", kind="int_sample_count", params={"n": 100, "p_num": 2, "p_den": 3}),
    ])
    assert [f.status for f in feas] == ["verified", "failed"]

    q_ok = QuestionVerificationRequest(
        question_id="SVC-1",
        subject="Mathematical Methods",
        aos="Algebra",
        context="Solve 2x + 4 = 10.",
        constraints=[ConstraintInput(
            name="lin", kind="linear_solution",
            params={"m_num": 2, "m_den": 1, "b_num": 4, "b_den": 1, "rhs_num": 10, "rhs_den": 1, "r_num": 3, "r_den": 1},
        )],
        parts=[PartInput(
            part_id="SVC-1_a", prompt_text="Find the value of x.", marks=2,
            target="solve_deg1", claimed_answer_text="3", claimed_answer_latex="3", claimed_answer_value=3,
        )],
        is_mock_fixture=True,
    )
    res_ok = verify_question_parts(q_ok)
    assert res_ok.overall_status == "verified"
    assert res_ok.verified_marks == 2
    assert res_ok.parts[0].obligation_id.startswith("obl_")

    q_unver = QuestionVerificationRequest(
        question_id="SVC-2",
        subject="Mathematical Methods",
        aos="Algebra",
        context="Open-ended modelling question.",
        parts=[PartInput(
            part_id="SVC-2_a", prompt_text="Justify your choice of model.", marks=3,
            target="prose_justify", claimed_answer_text="Matches asymptotic behaviour.",
        )],
        is_mock_fixture=True,
    )
    bundle = verify_exam_bundle("Mini", [q_ok, q_unver])
    assert bundle.total_marks == 5
    assert bundle.verified_marks == 2
    assert bundle.unverified_marks == 3
    assert bundle.failed_marks == 0
    assert bundle.complete_verified is False

    g_ok = evaluate_student_answer(StudentAnswerEvalRequest(
        question_id="SVC-1", part_id="SVC-1_a", gold_latex=r"\frac{3}{2}",
        student_answer_latex="1.5", marks_possible=2,
    ))
    assert g_ok.status == "verified"
    assert g_ok.marks_awarded == 2

    g_bad = evaluate_student_answer(StudentAnswerEvalRequest(
        question_id="SVC-1", part_id="SVC-1_a", gold_latex=r"\frac{3}{2}",
        student_answer_latex="2.5", marks_possible=2,
    ))
    assert g_bad.status == "failed"
    assert g_bad.marks_awarded == 0

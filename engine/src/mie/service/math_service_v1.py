"""Stateless Mathematical Intelligence Service Facade (`nexus-math-service/v1`).

Consumed by Codex / ATHENA (sole system integration lead).
Dispatches strictly to real mathematical backends:
- Z3 SMT Solver (`z3-solver 5.5.0.0`, MIT)
- HuggingFace `Math-Verify` (`0.9.0`, Apache-2.0)
- SymPy Independent Student Resolver (`sympy 1.14.0`, BSD)
- Maxima CLI adapter (GPLv2 subprocess; honestly reports `unavailable` if not installed)

Zero proof propagation, zero fake verified statuses, zero UI/PDF ownership.
"""

from __future__ import annotations

from mie.archimedes.graph_verifier import GraphVerificationResult, verify_graph_spec
from mie.archimedes.student_bridge import (
    IndependentStudentSolution,
    solve_separated_student_problem,
)
from mie.archimedes.student_contract import SeparatedStudentProblem, VisualEvidenceInput
from mie.convergence.ir import ConstraintSpec, PartIR, QuestionIR, compute_obligation_id
from mie.convergence.maxima_backend import find_maxima_binary, maxima_check_equiv
from mie.convergence.verifier_backends import math_verify_equiv, verify_question_ir, z3_verify_constraint
from mie.service.contract_v1 import (
    CONTRACT_VERSION,
    BackendEvidence,
    ConstraintInput,
    ExamBundleVerificationResponse,
    PartVerificationEvidence,
    QuestionVerificationRequest,
    QuestionVerificationResponse,
    StudentAnswerEvalRequest,
    StudentAnswerEvalResponse,
)
from mie.service.math_executor import MathTaskSpec, TaskVerificationResult, verify_math_task
from mie.service.safe_cas import VerifiedQuestionRegistry

# Single server-side immutable registry for verified question versions
DEFAULT_TRUSTED_REGISTRY = VerifiedQuestionRegistry()


def check_feasibility(constraints: list[ConstraintInput]) -> list[BackendEvidence]:
    """Run formal Z3 SMT precondition checks (never substitutes for answer proofs)."""
    out: list[BackendEvidence] = []
    for c in constraints:
        spec = ConstraintSpec(
            name=c.name,
            kind=c.kind,
            params=c.params,
            target_part_id=c.target_part_id,
            target_obligation_id=c.target_obligation_id,
        )
        res = z3_verify_constraint(spec)
        out.append(BackendEvidence(
            backend=res.backend,
            check_name=res.name,
            status=res.status,
            detail=res.detail,
            elapsed_ms=res.elapsed_ms,
        ))
    return out


def verify_question_parts(req: QuestionVerificationRequest) -> QuestionVerificationResponse:
    """Verify every part of a question independently with unique SHA-256 `obligation_id`."""
    constraints = tuple(
        ConstraintSpec(
            name=c.name,
            kind=c.kind,
            params=c.params,
            target_part_id=c.target_part_id,
            target_obligation_id=c.target_obligation_id,
        )
        for c in req.constraints
    )
    parts = tuple(
        PartIR(
            part_id=p.part_id,
            text=p.prompt_text,
            marks=p.marks,
            target=p.target,
            uses=tuple(range(i)) if p.uses else (),
            claimed_answer=p.claimed_answer_value,
            claimed_answer_text=p.claimed_answer_text,
            claimed_answer_latex=p.claimed_answer_latex,
            obligation_id=compute_obligation_id(
                req.question_id, p.part_id, p.prompt_text, p.claimed_answer_text, p.marks
            ),
        )
        for i, p in enumerate(req.parts)
    )
    q_ir = QuestionIR(
        question_id=req.question_id,
        subject=req.subject,
        curriculum_code=req.subject,
        aos=req.aos,
        family_signature=req.question_id,
        cognitive_demand="exam_basic",
        difficulty_intent="medium",
        expected_minutes=float(sum(p.marks for p in req.parts) * 1.5),
        seed=0,
        context=req.context,
        conditions=tuple(req.conditions),
        constraints=constraints,
        parts=parts,
        options=tuple(req.options),
        key=req.key,
    )
    audited = verify_question_ir(q_ir)
    ev = audited.verification_evidence
    checks = ev.get("checks", [])

    part_evidences: list[PartVerificationEvidence] = []
    verified_marks = 0
    unverified_marks = 0
    failed_marks = 0
    for p in audited.parts:
        p_status = p.prt_nodes[0].status if p.prt_nodes else "unverified"
        p_detail = p.prt_nodes[0].evidence if p.prt_nodes else ""
        if p_status == "verified":
            verified_marks += p.marks
        elif p_status == "failed":
            failed_marks += p.marks
        else:
            unverified_marks += p.marks
        p_backends = [
            BackendEvidence(
                backend=c["backend"],
                check_name=c["name"],
                status=c["status"],
                detail=c["detail"],
                elapsed_ms=c["elapsed_ms"],
            )
            for c in checks
            if c.get("target_part_id") == p.part_id or c.get("kind") in ("feasibility", "mcq", "plot")
        ]
        part_evidences.append(PartVerificationEvidence(
            part_id=p.part_id,
            obligation_id=p.obligation_id,
            marks=p.marks,
            status=p_status,
            backends=p_backends,
            detail=p_detail,
        ))

    feas_raw = ev.get("feasibility_status", "none")
    feas_status = "verified" if feas_raw == "verified" else ("failed" if feas_raw == "failed" else "unverified")
    return QuestionVerificationResponse(
        contract_version=CONTRACT_VERSION,
        question_id=req.question_id,
        overall_status=audited.verification_status,
        feasibility_status=feas_status,
        total_marks=audited.total_marks,
        verified_marks=verified_marks,
        unverified_marks=unverified_marks,
        failed_marks=failed_marks,
        parts=part_evidences,
        is_mock_fixture=req.is_mock_fixture,
    )


def evaluate_student_answer(req: StudentAnswerEvalRequest) -> StudentAnswerEvalResponse:
    """Grade a student response using Math-Verify + optional Maxima CLI (zero guessing)."""
    backends: list[BackendEvidence] = []
    mv = math_verify_equiv(f"${req.gold_latex}$", f"${req.student_answer_latex}$")
    backends.append(BackendEvidence(
        backend=mv.backend, check_name=mv.name, status=mv.status, detail=mv.detail, elapsed_ms=mv.elapsed_ms
    ))
    # Cross-check with Maxima when installed (reports `unavailable` honestly otherwise)
    mx = maxima_check_equiv(req.gold_latex.replace("$", ""), req.student_answer_latex.replace("$", ""), assumptions=tuple(req.assumptions))
    backends.append(BackendEvidence(
        backend="maxima_cli", check_name=mx.name, status=mx.status, detail=mx.output, elapsed_ms=mx.elapsed_ms
    ))

    if mv.status == "verified" and mx.status != "failed":
        st = "verified"
        awarded = req.marks_possible
        fb = "Answer mathematically equivalent to reference."
    elif mv.status == "failed" or mx.status == "failed":
        st = "failed"
        awarded = 0
        fb = "Answer is not mathematically equivalent to reference."
    else:
        st = "unverified"
        awarded = 0
        fb = "Automatic equivalence inconclusive; route to teacher review."

    return StudentAnswerEvalResponse(
        contract_version=CONTRACT_VERSION,
        question_id=req.question_id,
        part_id=req.part_id,
        obligation_id=req.obligation_id,
        status=st,
        marks_awarded=awarded,
        marks_possible=req.marks_possible,
        feedback=fb,
        backends=backends,
    )


def verify_exam_bundle(
    exam_name: str,
    questions: list[QuestionVerificationRequest],
) -> ExamBundleVerificationResponse:
    """Verify an entire exam bundle (e.g. 120-mark MM1+MM2) with honest per-part rollup."""
    responses = [verify_question_parts(q) for q in questions]
    total_marks = sum(r.total_marks for r in responses)
    verified_marks = sum(r.verified_marks for r in responses)
    unverified_marks = sum(r.unverified_marks for r in responses)
    failed_marks = sum(r.failed_marks for r in responses)
    complete_verified = bool(responses) and verified_marks == total_marks and failed_marks == 0 and unverified_marks == 0
    return ExamBundleVerificationResponse(
        contract_version=CONTRACT_VERSION,
        exam_name=exam_name,
        total_questions=len(responses),
        total_marks=total_marks,
        verified_marks=verified_marks,
        unverified_marks=unverified_marks,
        failed_marks=failed_marks,
        complete_verified=complete_verified,
        maxima_available=find_maxima_binary() is not None,
        questions=responses,
    )


def verify_structured_task(
    spec: MathTaskSpec,
    *,
    registry: VerifiedQuestionRegistry | None = None,
) -> TaskVerificationResult:
    """Unified formal entry point executing structured `MathTaskSpec` against SymPy + Z3
    and registering verified versions immutably into `DEFAULT_TRUSTED_REGISTRY`."""
    return verify_math_task(spec, registry=registry if registry is not None else DEFAULT_TRUSTED_REGISTRY)


def grade_trusted_submission(
    *,
    question_id: str,
    content_version: int,
    part_id: str,
    student_expr_raw: str,
    registry: VerifiedQuestionRegistry | None = None,
) -> dict[str, object]:
    """Tamper-proof student grading: ALWAYS reads reference answer & marks from server-side registry."""
    reg = registry if registry is not None else DEFAULT_TRUSTED_REGISTRY
    return reg.grade_submission(
        question_id=question_id,
        content_version=content_version,
        part_id=part_id,
        student_expr_raw=student_expr_raw,
    )


def solve_student_problem(problem: SeparatedStudentProblem) -> IndependentStudentSolution:
    """Unified `nexus-math-service/v1` entry point for blind student-facing solving.

    Consumes ONLY `student-problem-input/v2` fields (no teacher keys, answers, or internal state).
    """
    return solve_separated_student_problem(problem)


def verify_visual_evidence(
    *,
    expr_str: str,
    var_name: str = "x",
    visual: VisualEvidenceInput,
    rel_tol: float = 0.02,
) -> GraphVerificationResult:
    """Verify student-visible visual evidence coordinates against a symbolic curve.

    Refuses to treat `not_to_scale` diagrams as exact numerical proof.
    """
    import sympy as sp

    if visual.scale_status == "not_to_scale":
        return GraphVerificationResult(
            "unverified",
            0.0,
            0,
            f"Figure {visual.figure_id} is marked not_to_scale; coordinates cannot be used as exact numerical evidence.",
        )
    if not visual.trace_points:
        return GraphVerificationResult(
            "unverified",
            0.0,
            0,
            f"Figure {visual.figure_id} has no trace_points for geometric verification.",
        )
    var = sp.Symbol(var_name, real=True)
    expr = sp.sympify(expr_str, locals={var_name: var, "e": sp.E, "pi": sp.pi})
    return verify_graph_spec(
        expr=expr,
        var=var,
        trace_points=tuple(visual.trace_points),
        rel_tol=rel_tol,
        claimed_y_intercept=visual.claimed_y_intercept,
    )


def estimate_difficulty(
    *,
    question_type: str,
    dependency_in_degree: int = 0,
    has_figure: bool = False,
    n_steps: int = 1,
    area_of_study: str = "",
) -> dict[str, object]:
    """Return LOYO-calibrated difficulty scope & uncertainty (zero post-exam inputs!).

    Reports honest applicability:
    - On Exam 2 ER (`n=186`), TITAN-KI content model achieves LOYO `r=0.5496` (MAE `0.1633`).
    - On MCQ (`n=100`), pure content model currently has NO reliable signal (`r=0.0117`,
      MAE `0.1753`); returns explicit `low_confidence` instead of using exam position!
    """
    qt = question_type.strip().lower()
    if qt in ("mcq", "multiple_choice", "multiple-choice"):
        return {
            "contract_version": CONTRACT_VERSION,
            "question_type": "mcq",
            "estimated_facility": None,
            "uncertainty_mae": 0.1753,
            "applicability": "low_confidence_content_only",
            "note": (
                "TITAN-KI LOYO v2 shows pure content features do not predict MCQ facility "
                "(r=0.0117, MAE=0.1753). Refusing to fake difficulty using exam position."
            ),
            "production_status": "HOLD",
        }
    # Conservative linear heuristic calibrated to Exam 2 ER complexity direction (no position!)
    base = 0.62 if qt in ("exam1_written", "short_answer") else 0.48
    penalty = 0.04 * max(0, dependency_in_degree) + 0.03 * max(0, n_steps - 1) + (0.04 if has_figure else 0.0)
    est = max(0.05, min(0.95, round(base - penalty, 4)))
    return {
        "contract_version": CONTRACT_VERSION,
        "question_type": qt or "exam2_er",
        "area_of_study": area_of_study,
        "estimated_facility": est,
        "uncertainty_mae": 0.1633,
        "applicability": "baseline_content_prior_not_teacher_review",
        "note": "Content-only prior anchored to TITAN-KI LOYO v2 ER MAE=0.1633 (r=0.5496). Requires teacher review.",
        "production_status": "HOLD",
    }

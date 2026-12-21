"""Phase IV Full Assessment & Generation Acceptance Benchmark:
1. Compositional Generator (18 Structural Families) + IndependentCandidateSolver Audit + Originality Separation
2. Official 4-Subject Full VCAA Exams Assembly (MM E1 40m, MM E2 80m, SM E1 40m, GM E1 40m, FM 80m) + Printable Output Check
3. Guarded Gemini A/B Harness Offline Readiness (0 live API calls)
"""

from __future__ import annotations

import json
import tempfile

from mie.benchmarks.gemini_ab_harness import run_guarded_gemini_ab_experiment
from mie.data.schemas import Difficulty, QuestionType, Subject
from mie.data.storage import SQLiteQuestionRepository
from mie.exam_assembler import (
    ApprovalOrigin,
    AssemblyPurpose,
    ExamAssemblyEngine,
    build_purpose_blueprint,
    build_vcaa_exam_blueprint,
    render_exam_latex_booklet,
    render_exam_printable_html,
)
from mie.generation import (
    CompositionalQuestionGenerator,
    IndependentCandidateSolver,
    audit_question_set_originality,
)
from mie.vcaa import ExamMode


def run_compositional_and_solver_audit() -> dict:
    comp = CompositionalQuestionGenerator()
    solver = IndependentCandidateSolver()
    specs = [
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", QuestionType.SHORT_ANSWER, 4, "inverse_cubic"),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", QuestionType.SHORT_ANSWER, 4, "tangent_disc"),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", QuestionType.SHORT_ANSWER, 4, "product_exp"),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", QuestionType.MULTIPLE_CHOICE, 1, None),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", QuestionType.EXTENDED_RESPONSE, 5, "by_recognition"),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", QuestionType.EXTENDED_RESPONSE, 5, "signed_area"),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", QuestionType.MULTIPLE_CHOICE, 1, None),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", QuestionType.SHORT_ANSWER, 4, "piecewise_c1"),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", QuestionType.SHORT_ANSWER, 4, "log_inverse"),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", QuestionType.MULTIPLE_CHOICE, 1, None),
        (Subject.MATHEMATICAL_METHODS, "Algebra, number and structure", QuestionType.SHORT_ANSWER, 4, None),
        (Subject.MATHEMATICAL_METHODS, "Algebra, number and structure", QuestionType.MULTIPLE_CHOICE, 1, None),
        (Subject.MATHEMATICAL_METHODS, "Probability: continuous random variables", QuestionType.SHORT_ANSWER, 4, None),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables", QuestionType.SHORT_ANSWER, 4, None),
        (Subject.SPECIALIST_MATHEMATICS, "Differential equations", QuestionType.SHORT_ANSWER, 4, None),
        (Subject.SPECIALIST_MATHEMATICS, "Complex numbers", QuestionType.SHORT_ANSWER, 4, None),
        (Subject.SPECIALIST_MATHEMATICS, "Vectors", QuestionType.SHORT_ANSWER, 4, None),
        (Subject.GENERAL_MATHEMATICS, "Transition matrices", QuestionType.SHORT_ANSWER, 4, None),
        (Subject.GENERAL_MATHEMATICS, "Reducing balance loans", QuestionType.SHORT_ANSWER, 4, None),
        (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics", QuestionType.SHORT_ANSWER, 4, None),
    ]
    qs = [
        comp.synthesize(subject=s, topic=t, question_type=qt, marks=m, difficulty=Difficulty.MEDIUM, seed_key=f"p4-{i}", family_hint=h)
        for i, (s, t, qt, m, h) in enumerate(specs)
    ]
    ind_reports = [solver.verify_question(q) for q in qs]
    orig = audit_question_set_originality(qs)
    return {
        "total_generated": len(qs),
        "independent_solver_passed": sum(1 for r in ind_reports if r.passed),
        "independent_solver_pass_rate": round(sum(1 for r in ind_reports if r.passed) / len(qs), 4),
        "originality_audit": orig.model_dump(),
    }


def run_four_subject_exam_assembly_audit() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/p4_exams.db")
        asm = ExamAssemblyEngine(repo=repo)
        configs = [
            ("MM_Exam1_40m_TechFree", build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE)),
            ("MM_Exam2_80m_CAS", build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_2_CAS_ACTIVE)),
            ("SM_Exam1_40m_TechFree", build_vcaa_exam_blueprint(Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE)),
            ("GM_Exam1_40m_CAS", build_vcaa_exam_blueprint(Subject.GENERAL_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE)),
            ("FM_Written_80m", build_vcaa_exam_blueprint(Subject.FOUNDATION_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE)),
            ("MM_TopicSpecialist_Differentiation", build_purpose_blueprint(Subject.MATHEMATICAL_METHODS, purpose=AssemblyPurpose.TOPIC_SPECIALIST, focus_topic="Calculus: differentiation")),
        ]
        exams_summary = {}
        for label, bp in configs:
            paper = asm.assemble(bp, seed_prefix=f"acc-{label}")
            sim_app = asm.approve_exam(paper, reviewer_id="ci_simulated_teacher", approval_origin=ApprovalOrigin.SIMULATED_TEST)
            tex = render_exam_latex_booklet(sim_app)
            html_b = render_exam_printable_html(sim_app)
            exams_summary[label] = {
                "subject": sim_app.subject.value,
                "duration_min": sim_app.duration_minutes,
                "reading_min": sim_app.reading_minutes,
                "total_marks": sim_app.summary.total_marks,
                "question_count": sim_app.summary.question_count,
                "distinct_structural_ir_count": sim_app.summary.distinct_structural_ir_count,
                "cross_leaks": sim_app.summary.cross_question_leaks_count,
                "det_pass_rate": sim_app.summary.deterministic_pass_rate,
                "ind_solver_pass_rate": sim_app.summary.independent_solver_pass_rate,
                "api_calls_used": sim_app.summary.api_calls_used,
                "approval_origin": sim_app.approval_origin.value,
                "real_teacher_approved": sim_app.counts_toward_real_teacher_acceptance,
                "latex_bytes": len(tex),
                "html_bytes": len(html_b),
            }

        ab_rep = run_guarded_gemini_ab_experiment(cache_db_path=f"{tmp}/gem_ab.db", allow_mock_fallback=True)
        return {
            "assembled_exams": exams_summary,
            "guarded_gemini_ab_mock_check": ab_rep.model_dump(mode="json"),
        }


def main() -> None:
    out = {
        "compositional_and_independent_solver": run_compositional_and_solver_audit(),
        "four_subject_exam_assembly": run_four_subject_exam_assembly_audit(),
    }
    print(json.dumps(out, indent=2), flush=True)


if __name__ == "__main__":
    main()

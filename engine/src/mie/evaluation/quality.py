"""Independent 13-Dimension Quality Evaluator separating deterministic checks from human judgment."""

from __future__ import annotations

import re

from pydantic import Field

from mie.data.dedupe import QuestionDeduplicator
from mie.data.schemas import (
    CanonicalQuestion,
    QuestionType,
    StrictModel,
    VerificationEpistemicStatus,
)
from mie.data.taxonomy import is_valid_topic, syllabus_violations
from mie.math_engine import MathVerificationEngine
from mie.vcaa.intelligence import (
    ExamMode,
    check_historical_applicability,
    estimate_cognitive_workload,
)


class TeacherSubjectiveRubric(StrictModel):
    """4 quality dimensions that MUST only come from human teachers (never self-scored by LLMs)."""

    difficulty_appropriateness: int | None = Field(default=None, ge=1, le=5)
    language_naturalness: int | None = Field(default=None, ge=1, le=5)
    vce_exam_style_fidelity: int | None = Field(default=None, ge=1, le=5)
    multipart_pedagogical_scaffolding: int | None = Field(default=None, ge=1, le=5)
    reviewer_id: str | None = None
    notes: str = ""


class QuestionQualityReport(StrictModel):
    source_id: str
    evaluated_by_model_independent_of_generator: bool = True
    subjective_status: str = "Unverified"

    # 9 Programmatic Deterministic Dimensions
    math_correctness: float = Field(..., ge=0.0, le=1.0)
    condition_sufficiency: bool
    solution_uniqueness_completeness: bool
    domain_boundary_integrity: bool
    syllabus_alignment: bool
    marks_workload_consistency: bool
    solution_step_completeness: bool
    originality_score: float = Field(..., ge=0.0, le=1.0)
    figure_and_multipart_coherence: bool

    deterministic_score: float = Field(..., ge=0.0, le=1.0)
    deterministic_pass: bool
    defects: list[str] = Field(default_factory=list)

    # 4 Human Teacher Dimensions (Strictly Unverified / None until reviewed by human teacher)
    subjective: TeacherSubjectiveRubric = Field(default_factory=TeacherSubjectiveRubric)


class QuestionQualityEvaluator:
    """Evaluates VCE questions independently using SymPy verification, Study Design rules, and dedupe."""

    def __init__(
        self,
        *,
        verifier: MathVerificationEngine | None = None,
        deduper: QuestionDeduplicator | None = None,
    ) -> None:
        self.verifier = verifier or MathVerificationEngine()
        self.deduper = deduper or QuestionDeduplicator()

    def evaluate(
        self,
        q: CanonicalQuestion,
        *,
        exam_mode: ExamMode = ExamMode.EXAM_1_TECH_FREE,
        teacher_rubric: TeacherSubjectiveRubric | None = None,
    ) -> QuestionQualityReport:
        defects: list[str] = []

        # 1. Mathematical correctness
        pkg_ver = self.verifier.verify_question_package(q)
        if pkg_ver.status == VerificationEpistemicStatus.PROVED_CORRECT:
            math_score = 1.0
        elif pkg_ver.status == VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED:
            math_score = 0.5
            defects.append("Math verification only numerically plausible, not symbolically proved")
        else:
            math_score = 0.0
            defects.extend(pkg_ver.proof_trace or ["Mathematical verification failed or unverifiable"])

        # 2. Condition sufficiency
        cond_ok = bool(q.stem.strip()) and (bool(q.parts) or q.question_type == QuestionType.MULTIPLE_CHOICE or bool(q.answers))
        if not cond_ok:
            defects.append("Insufficient question stem/part problem specification")

        # 3. Solution uniqueness & completeness
        sol_uniq_ok = bool(q.answers)
        if q.question_type == QuestionType.MULTIPLE_CHOICE:
            sol_uniq_ok = sol_uniq_ok and len(q.options) >= 4 and pkg_ver.status != VerificationEpistemicStatus.PROVED_INCORRECT
        elif q.parts:
            part_labels = {p.label for p in q.parts}
            ans_labels = {a.label for a in q.answers}
            if not part_labels.issubset(ans_labels):
                sol_uniq_ok = False
                defects.append("Not every sub-part has a matching structured answer")

        # 4. Domain & Tech-Free boundary integrity
        dom_ok = True
        if exam_mode == ExamMode.EXAM_1_TECH_FREE:
            # In VCE Exam 1 (Technology-Free), answers must be exact (flag suspicious multi-digit rounded decimals)
            for a in q.answers:
                if re.search(r"\b\d+\.\d{3,}\b", a.value_latex):
                    dom_ok = False
                    defects.append(f"Approximate decimal '{a.value_latex}' violates Exam 1 Tech-Free exact-value convention")

        # 5. Syllabus & historical Study Design alignment
        hist_warn = check_historical_applicability(q.subject, q.topic + " " + q.stem, q.provenance.year)
        syl_errs = syllabus_violations(q.subject, q.stem + " " + q.solution)
        syl_ok = is_valid_topic(q.subject, q.unit, q.topic) and not syl_errs and not hist_warn
        defects.extend(syl_errs)
        defects.extend(hist_warn)

        # 6. Marks & cognitive workload consistency
        wk = estimate_cognitive_workload(q.stem, q.parts, q.marks, exam_mode)
        marks_ok = wk.workload_aligned
        defects.extend(wk.notes)

        # 7. Worked solution & marking scheme completeness
        steps_ok = bool(q.solution.strip()) and (q.question_type == QuestionType.MULTIPLE_CHOICE or bool(q.marking.strip()))
        if not steps_ok:
            defects.append("Worked solution or marking guide incomplete")

        # 8. Originality / non-duplication
        dup = self.deduper.check(q)
        orig_score = 0.0 if dup is not None else 1.0
        if dup is not None:
            defects.append(f"Duplicate/template clone detected against {dup.matched_source_id} ({dup.reason})")

        # 9. Figure & sub-part structural coherence
        coherence_ok = True
        if q.figure is not None:
            fig_res = self.verifier.verify_figure_consistency(q.figure, [a.value_latex for a in q.answers])
            if fig_res.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                coherence_ok = False
                defects.extend(fig_res.proof_trace)
        if q.parts:
            labels = [p.label.strip().lower() for p in q.parts]
            if len(labels) != len(set(labels)):
                coherence_ok = False
                defects.append("Duplicate sub-part labels")

        bool_dims = [cond_ok, sol_uniq_ok, dom_ok, syl_ok, marks_ok, steps_ok, coherence_ok]
        det_score = round((math_score + orig_score + sum(1.0 for b in bool_dims if b)) / 9.0, 4)
        det_pass = math_score == 1.0 and orig_score == 1.0 and all(bool_dims)

        rubric = teacher_rubric or TeacherSubjectiveRubric()
        subj_status = "TeacherReviewed" if rubric.reviewer_id else "Unverified"

        return QuestionQualityReport(
            source_id=q.source_id,
            evaluated_by_model_independent_of_generator=True,
            subjective_status=subj_status,
            math_correctness=math_score,
            condition_sufficiency=cond_ok,
            solution_uniqueness_completeness=sol_uniq_ok,
            domain_boundary_integrity=dom_ok,
            syllabus_alignment=syl_ok,
            marks_workload_consistency=marks_ok,
            solution_step_completeness=steps_ok,
            originality_score=orig_score,
            figure_and_multipart_coherence=coherence_ok,
            deterministic_score=det_score,
            deterministic_pass=det_pass,
            defects=defects,
            subjective=rubric,
        )

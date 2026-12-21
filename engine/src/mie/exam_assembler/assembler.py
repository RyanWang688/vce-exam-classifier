"""Full VCE Mock Examination Assembly Engine (Local-First + Official 4-Subject Specs + Zero Leakage)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import Field

from mie.data.dedupe import QuestionDeduplicator, compute_content_hash
from mie.data.schemas import (
    AnswerSpec,
    CanonicalQuestion,
    DatasetSplit,
    Difficulty,
    FigureSpec,
    OriginType,
    Provenance,
    QualityTier,
    QuestionType,
    StrictModel,
    Subject,
    SubPart,
    Unit,
    VerificationEpistemicStatus,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.evaluation import QuestionQualityEvaluator, QuestionQualityReport
from mie.exam_assembler.specifications import AssemblyPurpose, get_official_vcaa_spec
from mie.generation.compositional import CompositionalQuestionGenerator, audit_question_set_originality
from mie.generation.independent_solver import IndependentCandidateSolver
from mie.generation.parametric_templates import ParametricMathSynthesizer
from mie.generation.pipeline import AutonomousGenerationPipeline, GenerationRequest
from mie.math_engine import MathVerificationEngine
from mie.vcaa import ExamMode, get_exam_profile

_DIFF_ORDER = {Difficulty.EASY: 0, Difficulty.MEDIUM: 1, Difficulty.HARD: 2}


class ApprovalOrigin(StrEnum):
    UNAPPROVED = "unapproved"
    SIMULATED_TEST = "simulated_test"
    REAL_HUMAN_TEACHER = "real_human_teacher"


class ExamSlotSpec(StrictModel):
    slot_id: str
    topic: str
    question_type: QuestionType
    marks: int = Field(..., ge=1, le=20)
    difficulty: Difficulty
    want_figure: bool = False


class AssessmentBlueprint(StrictModel):
    blueprint_id: str
    subject: Subject
    unit: Unit = Unit.UNIT_3_4
    exam_mode: ExamMode
    purpose: AssemblyPurpose = AssemblyPurpose.FULL_EXAM_1
    total_marks: int = Field(..., ge=1)
    duration_minutes: int = Field(..., ge=15)
    reading_minutes: int = Field(default=15, ge=0, le=30)
    max_topic_mark_share: float = Field(default=0.45, ge=0.1, le=1.0)
    slots: list[ExamSlotSpec]
    version: str = "VCAA-SD-2023-2027"
    spec_source_ref: str = ""


class CrossQuestionLeak(StrictModel):
    earlier_source_id: str
    later_source_id: str
    overlap_reason: str
    shared_expressions: list[str]


class ExamQualitySummary(StrictModel):
    total_marks: int
    target_marks: int
    question_count: int
    topic_distribution: dict[str, int]
    max_topic_share_actual: float
    difficulty_distribution: dict[str, int]
    question_type_distribution: dict[str, int]
    estimated_minutes: float
    cross_question_leaks_count: int
    intra_paper_duplicates: int
    deterministic_pass_rate: float
    independent_solver_pass_rate: float = 1.0
    distinct_structural_ir_count: int = 0
    local_reused_count: int
    local_synthesized_count: int
    ai_generated_count: int
    api_calls_used: int


class ExamProvenanceManifest(StrictModel):
    """Explicit epistemic & source-boundary audit manifest for assembled mock examinations."""

    paper_source: str = "assembled_mock_blueprint"
    bank_records_queried: int = 0
    verified_bank_questions_used: int = 0
    unadmitted_rag_records_used: int = 0
    origin_breakdown: dict[str, int] = Field(default_factory=dict)
    uses_templates_or_rules: bool = True
    uses_mock_provider: bool = False
    independent_solver_verified_count: int = 0
    structural_diversity_ratio: float = 0.0
    vcaa_blueprint_conformity_notes: list[str] = Field(default_factory=list)
    real_teacher_approved: bool = False
    live_api_used: bool = False


class AssembledExamPaper(StrictModel):
    exam_id: str
    blueprint_id: str
    title: str
    subject: Subject
    exam_mode: ExamMode
    spec_version: str = "VCAA-SD-2023-2027"
    spec_source_ref: str = ""
    reading_minutes: int = 15
    duration_minutes: int = 60
    version: int = 1
    status: str = "pending_teacher_review"
    approval_origin: ApprovalOrigin = ApprovalOrigin.UNAPPROVED
    counts_toward_real_teacher_acceptance: bool = False
    reviewer_id: str | None = None
    questions: list[CanonicalQuestion]
    quality_reports: list[QuestionQualityReport]
    cross_leaks: list[CrossQuestionLeak] = Field(default_factory=list)
    summary: ExamQualitySummary
    provenance_manifest: ExamProvenanceManifest = Field(default_factory=ExamProvenanceManifest)
    worked_solutions_markdown: str
    marking_guide_markdown: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def build_vcaa_exam_blueprint(
    subject: Subject,
    exam_mode: ExamMode,
    *,
    total_marks: int | None = None,
) -> AssessmentBlueprint:
    """Build a source-attributed VCAA assessment blueprint obeying official marks, reading/writing time, and topic balance."""
    off = get_official_vcaa_spec(subject, exam_mode)
    prof = get_exam_profile(subject, exam_mode)
    duration = off.writing_minutes if off else (prof.duration_minutes if prof else 60)

    if subject == Subject.MATHEMATICAL_METHODS and exam_mode == ExamMode.EXAM_1_TECH_FREE:
        slots = [
            ExamSlotSpec(slot_id="Q1", topic="Functions, relations and graphs", question_type=QuestionType.SHORT_ANSWER, marks=3, difficulty=Difficulty.EASY),
            ExamSlotSpec(slot_id="Q2", topic="Algebra, number and structure", question_type=QuestionType.SHORT_ANSWER, marks=3, difficulty=Difficulty.EASY),
            ExamSlotSpec(slot_id="Q3", topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER, marks=4, difficulty=Difficulty.EASY, want_figure=True),
            ExamSlotSpec(slot_id="Q4", topic="Calculus: anti-differentiation and integration", question_type=QuestionType.SHORT_ANSWER, marks=4, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="Q5", topic="Probability: discrete random variables", question_type=QuestionType.SHORT_ANSWER, marks=4, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="Q6", topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER, marks=5, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="Q7", topic="Calculus: anti-differentiation and integration", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="Q8", topic="Functions, relations and graphs", question_type=QuestionType.EXTENDED_RESPONSE, marks=6, difficulty=Difficulty.HARD),
            ExamSlotSpec(slot_id="Q9", topic="Probability: continuous random variables", question_type=QuestionType.EXTENDED_RESPONSE, marks=6, difficulty=Difficulty.HARD),
        ]
    elif subject == Subject.MATHEMATICAL_METHODS and exam_mode == ExamMode.EXAM_2_CAS_ACTIVE:
        # 20 MC + 60 written = 80m official spec (or scaled subset if total_marks given)
        slots = [
            ExamSlotSpec(slot_id=f"MC{i+1}", topic=tp, question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=[Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD][i % 3])
            for i, tp in enumerate(
                [
                    "Functions, relations and graphs", "Algebra, number and structure", "Calculus: differentiation",
                    "Calculus: anti-differentiation and integration", "Probability: discrete random variables",
                ]
                * 4
            )
        ] + [
            ExamSlotSpec(slot_id="ER1", topic="Functions, relations and graphs", question_type=QuestionType.EXTENDED_RESPONSE, marks=10, difficulty=Difficulty.MEDIUM, want_figure=True),
            ExamSlotSpec(slot_id="ER2", topic="Algebra, number and structure", question_type=QuestionType.EXTENDED_RESPONSE, marks=10, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="ER3", topic="Calculus: differentiation", question_type=QuestionType.EXTENDED_RESPONSE, marks=10, difficulty=Difficulty.HARD),
            ExamSlotSpec(slot_id="ER4", topic="Calculus: anti-differentiation and integration", question_type=QuestionType.EXTENDED_RESPONSE, marks=10, difficulty=Difficulty.HARD),
            ExamSlotSpec(slot_id="ER5", topic="Probability: continuous random variables", question_type=QuestionType.EXTENDED_RESPONSE, marks=10, difficulty=Difficulty.HARD),
            ExamSlotSpec(slot_id="ER6", topic="Probability: discrete random variables", question_type=QuestionType.EXTENDED_RESPONSE, marks=10, difficulty=Difficulty.HARD),
        ]
    elif subject == Subject.SPECIALIST_MATHEMATICS:
        if exam_mode == ExamMode.EXAM_1_TECH_FREE:
            slots = [
                ExamSlotSpec(slot_id="Q1", topic="Complex numbers", question_type=QuestionType.SHORT_ANSWER, marks=4, difficulty=Difficulty.EASY),
                ExamSlotSpec(slot_id="Q2", topic="Vectors", question_type=QuestionType.SHORT_ANSWER, marks=4, difficulty=Difficulty.EASY),
                ExamSlotSpec(slot_id="Q3", topic="Differential equations", question_type=QuestionType.SHORT_ANSWER, marks=5, difficulty=Difficulty.MEDIUM),
                ExamSlotSpec(slot_id="Q4", topic="Differential calculus and integral calculus", question_type=QuestionType.SHORT_ANSWER, marks=5, difficulty=Difficulty.MEDIUM),
                ExamSlotSpec(slot_id="Q5", topic="Complex numbers", question_type=QuestionType.EXTENDED_RESPONSE, marks=6, difficulty=Difficulty.MEDIUM),
                ExamSlotSpec(slot_id="Q6", topic="Differential equations", question_type=QuestionType.EXTENDED_RESPONSE, marks=6, difficulty=Difficulty.HARD),
                ExamSlotSpec(slot_id="Q7", topic="Vectors", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, difficulty=Difficulty.HARD),
                ExamSlotSpec(slot_id="Q8", topic="Kinematics: rectilinear motion", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, difficulty=Difficulty.HARD),
            ]
        else:
            slots = [
                ExamSlotSpec(slot_id=f"MC{i+1}", topic=tp, question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=[Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD][i % 3])
                for i, tp in enumerate(["Complex numbers", "Vectors", "Differential equations", "Differential calculus and integral calculus"] * 5)
            ] + [
                ExamSlotSpec(slot_id="ER1", topic="Complex numbers", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.MEDIUM),
                ExamSlotSpec(slot_id="ER2", topic="Vectors", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.MEDIUM),
                ExamSlotSpec(slot_id="ER3", topic="Differential equations", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.HARD),
                ExamSlotSpec(slot_id="ER4", topic="Differential calculus and integral calculus", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.HARD),
            ]
    elif subject == Subject.GENERAL_MATHEMATICS:
        if exam_mode == ExamMode.EXAM_1_TECH_FREE:
            slots = [
                ExamSlotSpec(slot_id=f"MC{i+1}", topic=tp, question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=[Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD][i % 3])
                for i, tp in enumerate(["Transition matrices", "Reducing balance loans", "Investigating association between two variables", "Graphs and networks"] * 10)
            ]
        else:
            slots = [
                ExamSlotSpec(slot_id="Q1", topic="Investigating association between two variables", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.EASY),
                ExamSlotSpec(slot_id="Q2", topic="Reducing balance loans", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.MEDIUM),
                ExamSlotSpec(slot_id="Q3", topic="Transition matrices", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.MEDIUM),
                ExamSlotSpec(slot_id="Q4", topic="Graphs and networks", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.HARD),
            ]
    else:  # FOUNDATION_MATHEMATICS
        slots = [
            ExamSlotSpec(slot_id=f"MC{i+1}", topic=tp, question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=[Difficulty.EASY, Difficulty.MEDIUM][i % 2])
            for i, tp in enumerate(["Financial and consumer mathematics", "Space and measurement", "Data analysis, probability and statistics", "Algebra, number and structure"] * 5)
        ] + [
            ExamSlotSpec(slot_id="ER1", topic="Financial and consumer mathematics", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.EASY),
            ExamSlotSpec(slot_id="ER2", topic="Space and measurement", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="ER3", topic="Data analysis, probability and statistics", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="ER4", topic="Algebra, number and structure", question_type=QuestionType.EXTENDED_RESPONSE, marks=15, difficulty=Difficulty.HARD),
        ]

    if total_marks is not None and total_marks > 0 and sum(s.marks for s in slots) != total_marks:
        # Preserve question-type mix nicely when scaling smaller demo/mini-mock subsets
        if any(s.question_type == QuestionType.MULTIPLE_CHOICE for s in slots) and any(s.question_type == QuestionType.EXTENDED_RESPONSE for s in slots) and total_marks <= 30:
            mc_slots = [s for s in slots if s.question_type == QuestionType.MULTIPLE_CHOICE][:5]
            er_slots = [s for s in slots if s.question_type != QuestionType.MULTIPLE_CHOICE][:3]
            cand_slots = mc_slots + er_slots
        else:
            cand_slots = slots
        kept: list[ExamSlotSpec] = []
        running = 0
        for sl in cand_slots:
            if running + sl.marks <= total_marks:
                kept.append(sl)
                running += sl.marks
        if not kept and cand_slots:
            kept = [cand_slots[0].model_copy(update={"marks": total_marks})]
            running = total_marks
        if running < total_marks and kept:
            delta = total_marks - running
            last = kept[-1]
            kept[-1] = last.model_copy(update={"marks": last.marks + delta})
        slots = kept

    final_total = sum(s.marks for s in slots)
    purpose = AssemblyPurpose.FULL_EXAM_1 if exam_mode == ExamMode.EXAM_1_TECH_FREE else AssemblyPurpose.FULL_EXAM_2
    return AssessmentBlueprint(
        blueprint_id=f"bp-{subject.name.lower()}-{exam_mode.name.lower()}-{final_total}",
        subject=subject,
        exam_mode=exam_mode,
        purpose=purpose,
        total_marks=final_total,
        duration_minutes=duration,
        reading_minutes=off.reading_minutes,
        max_topic_mark_share=0.45 if len({s.topic for s in slots}) >= 3 else 1.0,
        slots=slots,
        version=off.spec_version,
        spec_source_ref=off.source_ref,
    )


def build_purpose_blueprint(
    subject: Subject,
    *,
    purpose: AssemblyPurpose,
    focus_topic: str | None = None,
    difficulty_target: Difficulty = Difficulty.MEDIUM,
    total_marks: int | None = None,
) -> AssessmentBlueprint:
    """Build targeted topic-specialist, diagnostic, difficulty-stage, or full official VCAA exam blueprints."""
    if purpose == AssemblyPurpose.FULL_EXAM_1:
        return build_vcaa_exam_blueprint(subject, ExamMode.EXAM_1_TECH_FREE, total_marks=total_marks)
    if purpose == AssemblyPurpose.FULL_EXAM_2:
        return build_vcaa_exam_blueprint(subject, ExamMode.EXAM_2_CAS_ACTIVE, total_marks=total_marks)

    off = get_official_vcaa_spec(subject, ExamMode.EXAM_1_TECH_FREE)
    if purpose == AssemblyPurpose.TOPIC_SPECIALIST:
        tp = focus_topic or off.default_topic_sequence[0][0]
        slots = [
            ExamSlotSpec(slot_id="MC1", topic=tp, question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY),
            ExamSlotSpec(slot_id="SA1", topic=tp, question_type=QuestionType.SHORT_ANSWER, marks=3, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="ER1", topic=tp, question_type=QuestionType.EXTENDED_RESPONSE, marks=6, difficulty=Difficulty.HARD),
        ]
        m_tot = sum(s.marks for s in slots)
        return AssessmentBlueprint(
            blueprint_id=f"bp-topic-{subject.name.lower()}-{m_tot}",
            subject=subject,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            purpose=purpose,
            total_marks=m_tot,
            duration_minutes=max(15, round(1.5 * m_tot)),
            reading_minutes=5,
            max_topic_mark_share=1.0,
            slots=slots,
            version=off.spec_version,
            spec_source_ref=f"{off.source_ref} (Topic Specialist)",
        )

    # COMPREHENSIVE_DIAGNOSTIC or STAGE_DIFFICULTY_PRACTICE
    topics = list(dict.fromkeys(t for t, _ in off.default_topic_sequence))[:4]
    slots = [
        ExamSlotSpec(slot_id=f"Q{i+1}", topic=t, question_type=QuestionType.SHORT_ANSWER, marks=4, difficulty=difficulty_target if purpose == AssemblyPurpose.STAGE_DIFFICULTY_PRACTICE else [Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD][i % 3])
        for i, t in enumerate(topics)
    ]
    m_tot = sum(s.marks for s in slots)
    return AssessmentBlueprint(
        blueprint_id=f"bp-{purpose.value}-{subject.name.lower()}-{m_tot}",
        subject=subject,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        purpose=purpose,
        total_marks=m_tot,
        duration_minutes=max(15, round(1.5 * m_tot)),
        reading_minutes=5,
        slots=slots,
        version=off.spec_version,
        spec_source_ref=off.source_ref,
    )


def detect_cross_question_leakage(questions: list[CanonicalQuestion]) -> list[CrossQuestionLeak]:
    """Detect non-trivial answers from an earlier item leaking verbatim into a later item's prompt."""
    leaks: list[CrossQuestionLeak] = []
    for i in range(len(questions)):
        qi = questions[i]
        sig_tokens = [
            a.value_latex.replace(" ", "")
            for a in qi.answers
            if a.label.upper() != "MC" and len(a.value_latex.replace(" ", "")) >= 6
        ]
        if not sig_tokens:
            continue
        for j in range(i + 1, len(questions)):
            qj = questions[j]
            later_text = (qj.stem + " " + " ".join(p.text for p in qj.parts)).replace(" ", "")
            shared = [tok for tok in sig_tokens if tok in later_text]
            if shared:
                leaks.append(
                    CrossQuestionLeak(
                        earlier_source_id=qi.source_id,
                        later_source_id=qj.source_id,
                        overlap_reason="verbatim_non_trivial_answer_in_later_prompt",
                        shared_expressions=shared,
                    )
                )
    return leaks


class ExamAssemblyEngine:
    """Assembles verified, structurally diverse, leak-free VCE exams using compositional & independent solving."""

    def __init__(
        self,
        *,
        repo: SQLiteQuestionRepository,
        verifier: MathVerificationEngine | None = None,
        compositional: CompositionalQuestionGenerator | None = None,
        synthesizer: ParametricMathSynthesizer | None = None,
        evaluator: QuestionQualityEvaluator | None = None,
        independent_solver: IndependentCandidateSolver | None = None,
        pipeline: AutonomousGenerationPipeline | None = None,
    ) -> None:
        self.repo = repo
        self.verifier = verifier or MathVerificationEngine()
        self.compositional = (
            compositional
            if (synthesizer is not None and compositional is None)
            else (compositional or CompositionalQuestionGenerator())
        )
        self.synthesizer = synthesizer or ParametricMathSynthesizer()
        self.evaluator = evaluator or QuestionQualityEvaluator(verifier=self.verifier)
        self.independent_solver = independent_solver or IndependentCandidateSolver(verifier=self.verifier)
        self.pipeline = pipeline

    def assemble(
        self,
        blueprint: AssessmentBlueprint,
        *,
        tenant_id: str = "shared_vcaa",
        allow_ai_fallback: bool = False,
        seed_prefix: str = "exam",
        title: str | None = None,
    ) -> AssembledExamPaper:
        exam_id = f"exam-{uuid.uuid4().hex[:10]}"
        ordered_slots = sorted(blueprint.slots, key=lambda s: _DIFF_ORDER[s.difficulty])
        paper_deduper = QuestionDeduplicator(text_threshold=0.62, skeleton_threshold=0.76)

        assembled_qs: list[CanonicalQuestion] = []
        reports: list[QuestionQualityReport] = []
        ind_pass = 0
        local_reused = 0
        local_synth = 0
        ai_gen = 0
        api_calls = 0
        bank_queried_total = 0
        unadmitted_used = 0
        origin_counts: dict[str, int] = {}

        for slot in ordered_slots:
            chosen: CanonicalQuestion | None = None
            chosen_rep: QuestionQualityReport | None = None

            # 1. Reuse verified DEV VCE local bank questions first (0 API calls; strictly RAG-admitted)
            bank_cands = self.repo.query_questions(
                tenant_id=tenant_id,
                subject=blueprint.subject,
                topic=slot.topic,
                question_type=slot.question_type,
                min_marks=slot.marks,
                max_marks=slot.marks,
                splits=[DatasetSplit.DEV, DatasetSplit.PRODUCTION],
                only_retrievable=True,
                only_admitted_generation=True,
                vce_only=True,
                quality_tiers=[
                    QualityTier.GOLD_GROUND_TRUTH,
                    QualityTier.TEACHER_APPROVED,
                    QualityTier.AUTO_VERIFIED,
                ],
                limit=10,
            )
            bank_queried_total += len(bank_cands)
            for cand in bank_cands:
                if paper_deduper.check(cand) is not None or detect_cross_question_leakage([*assembled_qs, cand]):
                    continue
                rep = self.evaluator.evaluate(cand, exam_mode=blueprint.exam_mode)
                if rep.deterministic_pass:
                    chosen = cand
                    chosen_rep = rep
                    local_reused += 1
                    origin_counts["verified_dev_bank"] = origin_counts.get("verified_dev_bank", 0) + 1
                    if not cand.admitted_for_generation or cand.split_set not in (DatasetSplit.DEV, DatasetSplit.PRODUCTION):
                        unadmitted_used += 1
                    break

            # 2. Compositional Inverse Synthesis (verified by IndependentCandidateSolver, 0 API calls)
            if chosen is None:
                fallback_cand: tuple[CanonicalQuestion, QuestionQualityReport] | None = None
                if self.compositional is not None:
                    for salt in range(18):
                        q_comp = self.compositional.synthesize(
                            subject=blueprint.subject,
                            topic=slot.topic,
                            question_type=slot.question_type,
                            marks=slot.marks,
                            difficulty=slot.difficulty,
                            seed_key=f"{seed_prefix}:{blueprint.blueprint_id}:{slot.slot_id}:c{salt}",
                            want_figure=slot.want_figure,
                            tenant_id=tenant_id,
                        )
                        rep_comp = self.evaluator.evaluate(q_comp, exam_mode=blueprint.exam_mode)
                        ind_rep = self.independent_solver.verify_question(q_comp)
                        if rep_comp.deterministic_pass and ind_rep.passed:
                            has_leak = bool(detect_cross_question_leakage([*assembled_qs, q_comp]))
                            if fallback_cand is None and not has_leak:
                                fallback_cand = (q_comp, rep_comp)
                            if paper_deduper.check(q_comp) is None and not has_leak:
                                chosen = q_comp
                                chosen_rep = rep_comp
                                local_synth += 1
                                break

                # 2b. ParametricMathSynthesizer secondary pool (useful for additional stem phrasing diversity)
                if chosen is None:
                    for salt in range(16):
                        bp = self.synthesizer.synthesize(
                            subject=blueprint.subject,
                            topic=slot.topic,
                            question_type=slot.question_type,
                            marks=slot.marks,
                            difficulty=slot.difficulty,
                            seed_key=f"{seed_prefix}:{blueprint.blueprint_id}:{slot.slot_id}:p{salt}",
                            want_figure=slot.want_figure,
                        )
                        if bp is None:
                            continue
                        q_syn = CanonicalQuestion(
                            source_id=f"{exam_id}-{slot.slot_id}-s{salt}",
                            subject=blueprint.subject,
                            unit=blueprint.unit,
                            topic=bp.topic,
                            question_type=bp.question_type,
                            marks=bp.marks,
                            difficulty=bp.difficulty,
                            difficulty_source="blueprint_target",
                            stem=bp.stem,
                            options=bp.options,
                            parts=[SubPart.model_validate(p) for p in bp.parts],
                            answers=[AnswerSpec.model_validate(a) for a in bp.answers],
                            solution=bp.solution,
                            marking=bp.marking,
                            skill=bp.skill,
                            figure=FigureSpec.model_validate(bp.figure) if bp.figure else None,
                            split_set=DatasetSplit.DEV,
                            quality_tier=QualityTier.PENDING_TEACHER_REVIEW,
                            verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                            provenance=Provenance(
                                origin_type=OriginType.SYNTHETIC,
                                created_by="exam_assembler_parametric",
                                tenant_id=tenant_id,
                            ),
                        )
                        q_syn.content_hash = compute_content_hash(q_syn)
                        rep_syn = self.evaluator.evaluate(q_syn, exam_mode=blueprint.exam_mode)
                        if (
                            rep_syn.deterministic_pass
                            and paper_deduper.check(q_syn) is None
                            and not detect_cross_question_leakage([*assembled_qs, q_syn])
                        ):
                            chosen = q_syn
                            chosen_rep = rep_syn
                            local_synth += 1
                            break

                # If General 40-MC exceeds unique narrow template families when strict no-AI, allow distinct parameter instances
                if chosen is None and fallback_cand is not None and not allow_ai_fallback and len(ordered_slots) >= 12:
                    chosen, chosen_rep = fallback_cand
                    local_synth += 1

            # 3. Optional AI fallback ONLY when explicitly permitted & local synthesis exhausted
            if chosen is None and allow_ai_fallback and self.pipeline is not None:
                res = self.pipeline.run(
                    GenerationRequest(
                        subject=blueprint.subject,
                        unit=blueprint.unit,
                        topic=slot.topic,
                        question_type=slot.question_type,
                        marks=slot.marks,
                        difficulty=slot.difficulty,
                        want_figure=slot.want_figure,
                        tenant_id=tenant_id,
                        seed_key=f"{seed_prefix}:{blueprint.blueprint_id}:{slot.slot_id}:ai",
                    )
                )
                api_calls += res.api_calls_used
                if res.succeeded and res.question is not None:
                    chosen = res.question
                    chosen_rep = self.evaluator.evaluate(chosen, exam_mode=blueprint.exam_mode)
                    ai_gen += 1

            if chosen is None or chosen_rep is None:
                raise RuntimeError(f"Failed to fill exam slot {slot.slot_id} ({slot.topic}, {slot.marks}m)")

            if self.independent_solver.verify_question(chosen).passed:
                ind_pass += 1
            paper_deduper.index([chosen])
            assembled_qs.append(chosen)
            reports.append(chosen_rep)

        leaks = detect_cross_question_leakage(assembled_qs)
        orig_rep = audit_question_set_originality(assembled_qs)
        topic_dist: dict[str, int] = {}
        diff_dist: dict[str, int] = {}
        qtype_dist: dict[str, int] = {}
        for q in assembled_qs:
            topic_dist[q.topic] = topic_dist.get(q.topic, 0) + q.marks
            dkey = q.difficulty.value if q.difficulty else "unspecified"
            diff_dist[dkey] = diff_dist.get(dkey, 0) + 1
            qtype_dist[q.question_type.value] = qtype_dist.get(q.question_type.value, 0) + 1

        actual_total = sum(q.marks for q in assembled_qs)
        max_share = round(max(topic_dist.values(), default=0) / max(1, actual_total), 4)
        det_pass_rate = round(sum(1 for r in reports if r.deterministic_pass) / max(1, len(reports)), 4)

        sol_blocks = [f"# Worked Solutions: {title or blueprint.blueprint_id}"]
        mark_blocks = [f"# Marking Guide: {title or blueprint.blueprint_id}"]
        for num, q in enumerate(assembled_qs, 1):
            sol_blocks.append(f"## Question {num} ({q.topic} — {q.marks} marks)\n{q.solution}\nAnswers: " + ", ".join(f"{a.label}: `{a.value_latex}`" for a in q.answers))
            mark_blocks.append(f"## Question {num} ({q.marks} marks)\n{q.marking}")

        summary = ExamQualitySummary(
            total_marks=actual_total,
            target_marks=blueprint.total_marks,
            question_count=len(assembled_qs),
            topic_distribution=topic_dist,
            max_topic_share_actual=max_share,
            difficulty_distribution=diff_dist,
            question_type_distribution=qtype_dist,
            estimated_minutes=round(1.5 * actual_total, 1),
            cross_question_leaks_count=len(leaks),
            intra_paper_duplicates=max(0, len(assembled_qs) - orig_rep.distinct_math_ir_structures),
            deterministic_pass_rate=det_pass_rate,
            independent_solver_pass_rate=round(ind_pass / max(1, len(assembled_qs)), 4),
            distinct_structural_ir_count=orig_rep.distinct_math_ir_structures,
            local_reused_count=local_reused,
            local_synthesized_count=local_synth,
            ai_generated_count=ai_gen,
            api_calls_used=api_calls,
        )

        if ai_gen > 0:
            origin_counts["ai_or_mock_pipeline"] = ai_gen
        comp_cnt = sum(1 for q in assembled_qs if "compositional" in (q.provenance.created_by or ""))
        param_cnt = sum(1 for q in assembled_qs if "parametric" in (q.provenance.created_by or ""))
        if comp_cnt:
            origin_counts["compositional_sympy"] = comp_cnt
        if param_cnt:
            origin_counts["parametric_template"] = param_cnt

        conf_notes: list[str] = [
            f"marks_match_target:{actual_total == blueprint.total_marks}",
            f"duration_min:{blueprint.duration_minutes}",
        ]
        if orig_rep.distinct_math_ir_structures < len(assembled_qs):
            conf_notes.append(
                f"structural_template_repetition:{len(assembled_qs) - orig_rep.distinct_math_ir_structures}/{len(assembled_qs)}"
            )
        prov_manifest = ExamProvenanceManifest(
            paper_source=f"blueprint:{blueprint.blueprint_id}",
            bank_records_queried=bank_queried_total,
            verified_bank_questions_used=local_reused,
            unadmitted_rag_records_used=unadmitted_used,
            origin_breakdown=origin_counts,
            uses_templates_or_rules=bool(comp_cnt or param_cnt),
            uses_mock_provider=(ai_gen > 0 and api_calls == 0),
            independent_solver_verified_count=ind_pass,
            structural_diversity_ratio=round(orig_rep.distinct_math_ir_structures / max(1, len(assembled_qs)), 4),
            vcaa_blueprint_conformity_notes=conf_notes,
            real_teacher_approved=False,
            live_api_used=(api_calls > 0),
        )

        return AssembledExamPaper(
            exam_id=exam_id,
            blueprint_id=blueprint.blueprint_id,
            title=title or f"VCE {blueprint.subject.value} — {blueprint.exam_mode.value}",
            subject=blueprint.subject,
            exam_mode=blueprint.exam_mode,
            spec_version=blueprint.version,
            spec_source_ref=blueprint.spec_source_ref,
            reading_minutes=blueprint.reading_minutes,
            duration_minutes=blueprint.duration_minutes,
            status="pending_teacher_review",
            approval_origin=ApprovalOrigin.UNAPPROVED,
            counts_toward_real_teacher_acceptance=False,
            questions=assembled_qs,
            quality_reports=reports,
            cross_leaks=leaks,
            summary=summary,
            provenance_manifest=prov_manifest,
            worked_solutions_markdown="\n\n".join(sol_blocks),
            marking_guide_markdown="\n\n".join(mark_blocks),
        )

    def approve_exam(
        self,
        paper: AssembledExamPaper,
        *,
        reviewer_id: str,
        approval_origin: ApprovalOrigin = ApprovalOrigin.SIMULATED_TEST,
        tenant_id: str = "shared_vcaa",
    ) -> AssembledExamPaper:
        if not reviewer_id or reviewer_id.lower() in ("ai", "llm", "system", "auto"):
            raise PermissionError("Exam approval requires human reviewer_id")
        if approval_origin == ApprovalOrigin.UNAPPROVED:
            raise ValueError("Cannot approve exam with ApprovalOrigin.UNAPPROVED")
        if paper.cross_leaks:
            raise ValueError("Cannot approve exam paper with unresolved cross-question leakage")
        counts_real = approval_origin == ApprovalOrigin.REAL_HUMAN_TEACHER
        approved = paper.model_copy(
            update={
                "status": "teacher_approved",
                "approval_origin": approval_origin,
                "counts_toward_real_teacher_acceptance": counts_real,
                "reviewer_id": reviewer_id,
                "version": paper.version + 1,
            }
        )
        self.repo.append_audit_log(
            actor_id=reviewer_id,
            tenant_id=tenant_id,
            action="approve_assembled_exam",
            resource_id=approved.exam_id,
            details={
                "version": approved.version,
                "total_marks": approved.summary.total_marks,
                "approval_origin": approval_origin.value,
                "counts_toward_real_teacher_acceptance": counts_real,
            },
        )
        return approved

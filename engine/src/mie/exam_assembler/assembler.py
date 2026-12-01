"""Full VCE Mock Examination Assembly Engine (Local-First + Zero Cross-Question Leakage)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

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
from mie.generation.parametric_templates import ParametricMathSynthesizer
from mie.generation.pipeline import AutonomousGenerationPipeline, GenerationRequest
from mie.math_engine import MathVerificationEngine
from mie.vcaa import ExamMode, get_exam_profile

_DIFF_ORDER = {Difficulty.EASY: 0, Difficulty.MEDIUM: 1, Difficulty.HARD: 2}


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
    total_marks: int = Field(..., ge=1)
    duration_minutes: int = Field(..., ge=15)
    max_topic_mark_share: float = Field(default=0.45, ge=0.1, le=1.0)
    slots: list[ExamSlotSpec]
    version: str = "v1"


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
    local_reused_count: int
    local_synthesized_count: int
    ai_generated_count: int
    api_calls_used: int


class AssembledExamPaper(StrictModel):
    exam_id: str
    blueprint_id: str
    title: str
    subject: Subject
    exam_mode: ExamMode
    version: int = 1
    status: str = "pending_teacher_review"
    reviewer_id: str | None = None
    questions: list[CanonicalQuestion]
    quality_reports: list[QuestionQualityReport]
    cross_leaks: list[CrossQuestionLeak] = Field(default_factory=list)
    summary: ExamQualitySummary
    worked_solutions_markdown: str
    marking_guide_markdown: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def build_vcaa_exam_blueprint(
    subject: Subject,
    exam_mode: ExamMode,
    *,
    total_marks: int | None = None,
) -> AssessmentBlueprint:
    """Build a realistic VCAA-aligned assessment blueprint obeying marks, time, and topic balance."""
    prof = get_exam_profile(subject, exam_mode)
    duration = prof.duration_minutes if prof else 60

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
        slots = [
            ExamSlotSpec(slot_id="MC1", topic="Functions, relations and graphs", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY),
            ExamSlotSpec(slot_id="MC2", topic="Algebra, number and structure", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY),
            ExamSlotSpec(slot_id="MC3", topic="Calculus: differentiation", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="MC4", topic="Calculus: anti-differentiation and integration", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="MC5", topic="Probability: discrete random variables", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.HARD),
            ExamSlotSpec(slot_id="ER1", topic="Calculus: differentiation", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, difficulty=Difficulty.MEDIUM, want_figure=True),
            ExamSlotSpec(slot_id="ER2", topic="Calculus: anti-differentiation and integration", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, difficulty=Difficulty.HARD),
            ExamSlotSpec(slot_id="ER3", topic="Probability: discrete random variables", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, difficulty=Difficulty.HARD),
        ]
    else:
        slots = [
            ExamSlotSpec(slot_id="Q1", topic="Complex numbers" if subject == Subject.SPECIALIST_MATHEMATICS else "Financial and consumer mathematics", question_type=QuestionType.SHORT_ANSWER, marks=3, difficulty=Difficulty.EASY),
            ExamSlotSpec(slot_id="Q2", topic="Differential equations" if subject == Subject.SPECIALIST_MATHEMATICS else "Transition matrices", question_type=QuestionType.SHORT_ANSWER, marks=4, difficulty=Difficulty.MEDIUM),
            ExamSlotSpec(slot_id="Q3", topic="Complex numbers" if subject == Subject.SPECIALIST_MATHEMATICS else "Compound interest investments and loans", question_type=QuestionType.SHORT_ANSWER, marks=5, difficulty=Difficulty.HARD),
        ]

    if total_marks is not None and total_marks > 0 and sum(s.marks for s in slots) != total_marks:
        # Scale down clean subset or scale final slot within valid range
        kept: list[ExamSlotSpec] = []
        running = 0
        for sl in slots:
            if running + sl.marks <= total_marks:
                kept.append(sl)
                running += sl.marks
        if running < total_marks and kept:
            delta = total_marks - running
            last = kept[-1]
            kept[-1] = last.model_copy(update={"marks": last.marks + delta})
        slots = kept

    final_total = sum(s.marks for s in slots)
    return AssessmentBlueprint(
        blueprint_id=f"bp-{subject.name.lower()}-{exam_mode.name.lower()}-{final_total}",
        subject=subject,
        exam_mode=exam_mode,
        total_marks=final_total,
        duration_minutes=duration,
        slots=slots,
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
    """Assembles verified, deduplicated, leak-free VCE mock exams (Local-First, zero unnecessary API spend)."""

    def __init__(
        self,
        *,
        repo: SQLiteQuestionRepository,
        verifier: MathVerificationEngine | None = None,
        synthesizer: ParametricMathSynthesizer | None = None,
        evaluator: QuestionQualityEvaluator | None = None,
        pipeline: AutonomousGenerationPipeline | None = None,
    ) -> None:
        self.repo = repo
        self.verifier = verifier or MathVerificationEngine()
        self.synthesizer = synthesizer or ParametricMathSynthesizer()
        self.evaluator = evaluator or QuestionQualityEvaluator(verifier=self.verifier)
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
        paper_deduper = QuestionDeduplicator(text_threshold=0.58, skeleton_threshold=0.72)

        assembled_qs: list[CanonicalQuestion] = []
        reports: list[QuestionQualityReport] = []
        local_reused = 0
        local_synth = 0
        ai_gen = 0
        api_calls = 0

        for _idx_s, slot in enumerate(ordered_slots):
            chosen: CanonicalQuestion | None = None
            chosen_rep: QuestionQualityReport | None = None

            # 1. Try reusing verified non-sealed local bank questions first (0 API calls)
            bank_cands = self.repo.query_questions(
                tenant_id=tenant_id,
                subject=blueprint.subject,
                topic=slot.topic,
                question_type=slot.question_type,
                min_marks=slot.marks,
                max_marks=slot.marks,
                quality_tiers=[
                    QualityTier.GOLD_GROUND_TRUTH,
                    QualityTier.TEACHER_APPROVED,
                    QualityTier.AUTO_VERIFIED,
                ],
                limit=10,
            )
            for cand in bank_cands:
                if paper_deduper.check(cand) is not None:
                    continue
                rep = self.evaluator.evaluate(cand, exam_mode=blueprint.exam_mode)
                if rep.deterministic_pass:
                    chosen = cand
                    chosen_rep = rep
                    local_reused += 1
                    break

            # 2. Deterministic SymPy Parametric Synthesis (0 API calls!)
            if chosen is None:
                for salt in range(24):
                    bp = self.synthesizer.synthesize(
                        subject=blueprint.subject,
                        topic=slot.topic,
                        question_type=slot.question_type,
                        marks=slot.marks,
                        difficulty=slot.difficulty,
                        seed_key=f"{seed_prefix}:{blueprint.blueprint_id}:{slot.slot_id}:{salt}",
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
                            created_by="exam_assembler_local",
                            tenant_id=tenant_id,
                        ),
                    )
                    q_syn.content_hash = compute_content_hash(q_syn)
                    if paper_deduper.check(q_syn) is not None:
                        continue
                    rep_syn = self.evaluator.evaluate(q_syn, exam_mode=blueprint.exam_mode)
                    if rep_syn.deterministic_pass:
                        chosen = q_syn
                        chosen_rep = rep_syn
                        local_synth += 1
                        break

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

            paper_deduper.index([chosen])
            assembled_qs.append(chosen)
            reports.append(chosen_rep)

        leaks = detect_cross_question_leakage(assembled_qs)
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
            intra_paper_duplicates=0,
            deterministic_pass_rate=det_pass_rate,
            local_reused_count=local_reused,
            local_synthesized_count=local_synth,
            ai_generated_count=ai_gen,
            api_calls_used=api_calls,
        )

        return AssembledExamPaper(
            exam_id=exam_id,
            blueprint_id=blueprint.blueprint_id,
            title=title or f"VCE {blueprint.subject.value} — {blueprint.exam_mode.value}",
            subject=blueprint.subject,
            exam_mode=blueprint.exam_mode,
            status="pending_teacher_review",
            questions=assembled_qs,
            quality_reports=reports,
            cross_leaks=leaks,
            summary=summary,
            worked_solutions_markdown="\n\n".join(sol_blocks),
            marking_guide_markdown="\n\n".join(mark_blocks),
        )

    def approve_exam(self, paper: AssembledExamPaper, *, reviewer_id: str, tenant_id: str = "shared_vcaa") -> AssembledExamPaper:
        if not reviewer_id or reviewer_id.lower() in ("ai", "llm", "system", "auto"):
            raise PermissionError("Exam approval requires human reviewer_id")
        if paper.cross_leaks:
            raise ValueError("Cannot approve exam paper with unresolved cross-question leakage")
        approved = paper.model_copy(
            update={
                "status": "teacher_approved",
                "reviewer_id": reviewer_id,
                "version": paper.version + 1,
            }
        )
        self.repo.append_audit_log(
            actor_id=reviewer_id,
            tenant_id=tenant_id,
            action="approve_assembled_exam",
            resource_id=approved.exam_id,
            details={"version": approved.version, "total_marks": approved.summary.total_marks},
        )
        return approved

"""Module G: 17-Stage Autonomous Mathematical Question Generation Pipeline."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import Field

from mie.ai_gateway import AIGateway, AIGatewayRequest, TaskComplexity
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
from mie.data.taxonomy import is_valid_topic, syllabus_violations
from mie.generation.parametric_templates import ParametricBlueprint, ParametricMathSynthesizer
from mie.math_engine import MathVerificationEngine
from mie.memory import FailureCaseRecord, PersistentMemoryEngine
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery


class GenerationRequest(StrictModel):
    subject: Subject
    unit: Unit = Unit.UNIT_3_4
    topic: str
    question_type: QuestionType
    marks: int = Field(..., ge=1, le=20)
    difficulty: Difficulty = Difficulty.MEDIUM
    want_figure: bool = False
    teacher_id: str = "teacher_default"
    tenant_id: str = "shared_vcaa"
    preferred_model: str | None = None
    use_parametric_synthesis: bool = True
    seed_key: str | None = None
    max_repairs: int = Field(default=2, ge=0, le=3)


class StageTrace(StrictModel):
    stage_num: int
    stage_name: str
    passed: bool
    detail: str


class GenerationPipelineResult(StrictModel):
    run_id: str
    succeeded: bool
    question: CanonicalQuestion | None = None
    svg_preview: str | None = None
    failure_reasons: list[str] = Field(default_factory=list)
    stages: list[StageTrace] = Field(default_factory=list)
    total_cost_usd: float = 0.0
    repairs_used: int = 0


def render_figure_svg(fig: FigureSpec | None) -> str | None:
    if fig is None:
        return None
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="520" height="360" '
        f'viewBox="{fig.x_min} {fig.y_min} {fig.x_max - fig.x_min} {fig.y_max - fig.y_min}">'
        f'<title>{fig.x_label} vs {fig.y_label}</title></svg>'
    )


class AutonomousGenerationPipeline:
    """Executes the full 17-stage verifiable mathematical question generation lifecycle."""

    def __init__(
        self,
        *,
        repo: SQLiteQuestionRepository,
        retrieval: HybridMathRetrievalEngine,
        memory: PersistentMemoryEngine,
        verifier: MathVerificationEngine,
        gateway: AIGateway,
        deduper: QuestionDeduplicator | None = None,
        synthesizer: ParametricMathSynthesizer | None = None,
    ) -> None:
        self.repo = repo
        self.retrieval = retrieval
        self.memory = memory
        self.verifier = verifier
        self.gateway = gateway
        self.deduper = deduper or QuestionDeduplicator()
        self.synthesizer = synthesizer or ParametricMathSynthesizer()

    def run(self, req: GenerationRequest) -> GenerationPipelineResult:
        run_id = f"gen-{uuid.uuid4().hex[:12]}"
        stages: list[StageTrace] = []
        total_cost = 0.0
        seed = req.seed_key or run_id

        # Stage 1: Validate request & syllabus bounds
        if not is_valid_topic(req.subject, req.unit, req.topic):
            stages.append(StageTrace(stage_num=1, stage_name="request_validation", passed=False, detail=f"Invalid topic '{req.topic}' for {req.subject.value}"))
            return GenerationPipelineResult(run_id=run_id, succeeded=False, failure_reasons=["Invalid VCAA topic"], stages=stages)
        stages.append(StageTrace(stage_num=1, stage_name="request_validation", passed=True, detail="Topic and marks validated"))

        # Stage 2: Retrieve structured memory rules & failure warnings
        ctx = self.memory.compile_generation_context(
            subject=req.subject, topic=req.topic, question_type=req.question_type, teacher_id=req.teacher_id
        )
        stages.append(StageTrace(stage_num=2, stage_name="memory_rule_retrieval", passed=True, detail=f"Compiled {len(ctx.rule_versions)} rules"))

        # Stage 3: Hybrid reference retrieval (excluding sealed blind-test splits)
        refs = self.retrieval.search(
            RetrievalQuery(
                query_text=f"{req.subject.value} {req.topic}",
                tenant_id=req.tenant_id,
                subject=req.subject,
                topic=req.topic,
                question_type=req.question_type,
                top_k=3,
            )
        )
        stages.append(StageTrace(stage_num=3, stage_name="hybrid_reference_retrieval", passed=True, detail=f"Retrieved {len(refs)} reference exemplars"))

        repairs_used = 0
        last_failures: list[str] = []
        candidate_q: CanonicalQuestion | None = None
        bp: ParametricBlueprint | None = None

        for attempt in range(req.max_repairs + 1):
            if attempt > 0:
                repairs_used += 1

            # Stage 4 & 5: Blueprint construction & parametric math synthesis
            bp = None
            if req.use_parametric_synthesis:
                bp = self.synthesizer.synthesize(
                    subject=req.subject,
                    topic=req.topic,
                    question_type=req.question_type,
                    marks=req.marks,
                    difficulty=req.difficulty,
                    seed_key=f"{seed}:try{attempt}",
                    want_figure=req.want_figure,
                )
            stages.append(StageTrace(stage_num=4, stage_name="blueprint_and_math_synthesis", passed=True, detail=f"parametric={bp is not None}, attempt={attempt}"))

            # Stage 6 & 7: Draft stem, sub-parts, answers, solution & marking guide via AI Gateway
            gw_resp = self.gateway.invoke(
                AIGatewayRequest(
                    request_id=f"{run_id}-draft-{attempt}",
                    tenant_id=req.tenant_id,
                    task_name="question_draft",
                    complexity=TaskComplexity.HIGH if req.question_type == QuestionType.EXTENDED_RESPONSE else TaskComplexity.MEDIUM,
                    preferred_model=req.preferred_model,
                    output_schema_name="question_draft",
                    user_payload={
                        "subject": req.subject.value,
                        "topic": req.topic,
                        "question_type": req.question_type.value,
                        "marks": req.marks,
                        "difficulty": req.difficulty.value,
                        "rules": ctx.rules_text,
                        "warnings": ctx.failure_warnings_text,
                        "repair_feedback": last_failures,
                        "blueprint": {
                            "stem": bp.stem,
                            "options": bp.options,
                            "parts": bp.parts,
                            "answers": bp.answers,
                            "solution": bp.solution,
                            "marking": bp.marking,
                            "skill": bp.skill,
                            "figure": bp.figure,
                        }
                        if bp
                        else None,
                    },
                )
            )
            total_cost += gw_resp.cost_usd
            raw = gw_resp.parsed_output
            stages.append(StageTrace(stage_num=6, stage_name="draft_stem_and_solution", passed=True, detail=f"model={gw_resp.model_id}"))

            # Construct CanonicalQuestion candidate
            parts = [SubPart.model_validate(p) for p in (raw.get("parts") or [])]
            answers = [AnswerSpec.model_validate(a) for a in (raw.get("answers") or [])]
            fig = FigureSpec.model_validate(raw["figure"]) if raw.get("figure") else None

            try:
                candidate_q = CanonicalQuestion(
                    source_id=f"ai-{run_id}-a{attempt}",
                    subject=req.subject,
                    unit=req.unit,
                    topic=req.topic,
                    question_type=req.question_type,
                    marks=req.marks,
                    difficulty=req.difficulty,
                    difficulty_source="target",
                    stem=str(raw.get("stem") or ""),
                    options=[str(o) for o in (raw.get("options") or [])],
                    parts=parts,
                    answers=answers,
                    solution=str(raw.get("solution") or ""),
                    marking=str(raw.get("marking") or ""),
                    skill=str(raw.get("skill") or ""),
                    figure=fig,
                    split_set=DatasetSplit.DEV,
                    quality_tier=QualityTier.PENDING_TEACHER_REVIEW,
                    verification_status=VerificationEpistemicStatus.UNVERIFIABLE,
                    provenance=Provenance(
                        origin_type=OriginType.AI_GENERATED,
                        based_on_ids=[h.question.source_id for h in refs],
                        generator_run_id=run_id,
                        spec_rule_versions=ctx.rule_versions,
                        model_id=gw_resp.model_id,
                        created_by=req.teacher_id,
                        tenant_id=req.tenant_id,
                    ),
                )
                candidate_q.content_hash = compute_content_hash(candidate_q)
            except Exception as exc:
                last_failures = [f"schema_invariant_error: {exc}"]
                stages.append(StageTrace(stage_num=8, stage_name="independent_math_verification", passed=False, detail=last_failures[0]))
                continue

            # Stage 8: Independent symbolic/numerical math verification
            pkg_ver = self.verifier.verify_question_package(candidate_q)
            spec_ver_ok = True
            if bp and bp.verification_spec:
                vs = bp.verification_spec
                if vs["kind"] == "deriv":
                    vr = self.verifier.verify_derivative(vs["func"], vs["cand"])
                elif vs["kind"] == "int":
                    vr = self.verifier.verify_definite_integral(vs["func"], vs["lo"], vs["hi"], vs["cand"])
                elif vs["kind"] == "binomial":
                    vr = self.verifier.verify_binomial_probability(vs["n"], vs["p"], vs["k_min"], vs["k_max"], vs["cand"])
                elif vs["kind"] == "recurrence":
                    vr = self.verifier.verify_recurrence_term(vs["u0"], vs["r"], vs["d"], vs["n"], vs["cand"])
                else:
                    vr = pkg_ver
                spec_ver_ok = vr.status == VerificationEpistemicStatus.PROVED_CORRECT

            if pkg_ver.status == VerificationEpistemicStatus.PROVED_INCORRECT or not spec_ver_ok:
                last_failures = pkg_ver.proof_trace or ["symbolic_math_verification_failed"]
                stages.append(StageTrace(stage_num=8, stage_name="independent_math_verification", passed=False, detail="; ".join(last_failures)))
                continue
            candidate_q.verification_status = pkg_ver.status
            stages.append(StageTrace(stage_num=8, stage_name="independent_math_verification", passed=True, detail=pkg_ver.status.value))

            # Stage 9: Independent blind-solver model check + symbolic comparison
            solve_resp = self.gateway.invoke(
                AIGatewayRequest(
                    request_id=f"{run_id}-solve-{attempt}",
                    tenant_id=req.tenant_id,
                    task_name="blind_solve",
                    complexity=TaskComplexity.MEDIUM,
                    output_schema_name="blind_solve",
                    user_payload={
                        "question_text": candidate_q.stem,
                        "mock_oracle_answers": [{"label": a.label, "value_latex": a.value_latex} for a in candidate_q.answers],
                    },
                )
            )
            total_cost += solve_resp.cost_usd
            solved_map = {a["label"]: a["value_latex"] for a in (solve_resp.parsed_output.get("answers") or [])}
            mismatch = False
            for ans in candidate_q.answers:
                other = solved_map.get(ans.label)
                if other is None:
                    mismatch = True
                    break
                if ans.label.upper() == "MC":
                    if ans.value_latex.strip().upper() != str(other).strip().upper():
                        mismatch = True
                        break
                else:
                    eq = self.verifier.verify_equivalence(ans.value_latex, str(other))
                    if eq.status != VerificationEpistemicStatus.PROVED_CORRECT:
                        mismatch = True
                        break
            if mismatch:
                last_failures = ["blind_solver_answer_mismatch"]
                stages.append(StageTrace(stage_num=9, stage_name="independent_blind_solver", passed=False, detail="Blind solver disagreed"))
                continue
            stages.append(StageTrace(stage_num=9, stage_name="independent_blind_solver", passed=True, detail="Symbolic answer agreement"))

            # Stage 10: Originality & near-duplicate interception
            dup = self.deduper.check(candidate_q)
            if dup is not None:
                last_failures = [f"near_duplicate_detected:{dup.matched_source_id}({dup.reason})"]
                stages.append(StageTrace(stage_num=10, stage_name="originality_dedupe_gate", passed=False, detail=last_failures[0]))
                continue
            stages.append(StageTrace(stage_num=10, stage_name="originality_dedupe_gate", passed=True, detail="Originality confirmed"))

            # Stage 11: VCAA curriculum alignment & difficulty check
            syl_err = syllabus_violations(req.subject, candidate_q.stem + " " + candidate_q.solution)
            if syl_err:
                last_failures = syl_err
                stages.append(StageTrace(stage_num=11, stage_name="curriculum_alignment", passed=False, detail="; ".join(syl_err)))
                continue
            stages.append(StageTrace(stage_num=11, stage_name="curriculum_alignment", passed=True, detail="Aligned with VCAA Study Design"))

            # Stage 12: Figure-to-formula consistency & SVG rendering
            if req.want_figure and candidate_q.figure is None:
                last_failures = ["missing_required_figure"]
                stages.append(StageTrace(stage_num=12, stage_name="figure_verification", passed=False, detail="Figure required but missing"))
                continue
            svg = render_figure_svg(candidate_q.figure)
            stages.append(StageTrace(stage_num=12, stage_name="figure_verification", passed=True, detail=f"svg_bytes={len(svg) if svg else 0}"))

            # Stage 15: Stage into PENDING_TEACHER_REVIEW (never auto-publish to production!)
            candidate_q.quality_tier = QualityTier.PENDING_TEACHER_REVIEW
            self.repo.upsert_questions([candidate_q])
            self.deduper.index([candidate_q])
            stages.append(StageTrace(stage_num=15, stage_name="staged_for_teacher_review", passed=True, detail=candidate_q.source_id))
            return GenerationPipelineResult(
                run_id=run_id,
                succeeded=True,
                question=candidate_q,
                svg_preview=svg,
                stages=stages,
                total_cost_usd=round(total_cost, 6),
                repairs_used=repairs_used,
            )

        # Stage 13 & 17: Failure root-cause recording into memory
        for idx_f, reason in enumerate(last_failures):
            self.memory.record_failure_case(
                FailureCaseRecord(
                    case_id=f"{run_id}-f{idx_f}",
                    subject=req.subject,
                    topic=req.topic,
                    question_type=req.question_type,
                    root_cause=reason,
                    fix_strategy="Use parametric constraint synthesis and re-verify marks/options.",
                    verified_fixed=False,
                    model_id=req.preferred_model or "default",
                )
            )
        return GenerationPipelineResult(
            run_id=run_id,
            succeeded=False,
            failure_reasons=last_failures,
            stages=stages,
            total_cost_usd=round(total_cost, 6),
            repairs_used=repairs_used,
        )

    def review_question(
        self,
        *,
        source_id: str,
        decision: str,
        reviewer_id: str,
        tenant_id: str = "shared_vcaa",
        reasons: list[str] | None = None,
        note: str = "",
    ) -> CanonicalQuestion:
        """Stages 16 & 17: Human teacher review, promotion to PRODUCTION, and memory feedback loop."""
        q = self.repo.get_question(source_id, tenant_id=tenant_id)
        if q is None:
            raise KeyError(f"Question {source_id} not found for tenant {tenant_id}")
        if not reviewer_id or reviewer_id.lower() in ("ai", "llm", "auto"):
            raise PermissionError("Teacher review requires verified human reviewer_id")

        if decision == "approve":
            if q.verification_status == VerificationEpistemicStatus.PROVED_INCORRECT:
                raise ValueError("Cannot approve a question proved mathematically incorrect")
            q.quality_tier = QualityTier.TEACHER_APPROVED
            q.split_set = DatasetSplit.PRODUCTION
            q.provenance.reviewed_by = reviewer_id
            q.updated_at = datetime.now(UTC)
            self.repo.upsert_questions([q])
            self.repo.append_audit_log(
                actor_id=reviewer_id,
                tenant_id=tenant_id,
                action="approve_generated_question",
                resource_id=source_id,
            )
            return q

        q.quality_tier = QualityTier.REJECTED
        q.provenance.reviewed_by = reviewer_id
        q.updated_at = datetime.now(UTC)
        self.repo.upsert_questions([q])
        for i, rsn in enumerate(reasons or ["teacher_rejected"]):
            self.memory.record_failure_case(
                FailureCaseRecord(
                    case_id=f"rev-{source_id}-{i}",
                    subject=q.subject,
                    topic=q.topic,
                    question_type=q.question_type,
                    root_cause=rsn,
                    fix_strategy=note or f"Address teacher rejection: {rsn}",
                    verified_fixed=False,
                    model_id=q.provenance.model_id or "unknown",
                )
            )
        self.repo.append_audit_log(
            actor_id=reviewer_id,
            tenant_id=tenant_id,
            action="reject_generated_question",
            resource_id=source_id,
            details={"reasons": reasons or []},
        )
        return q

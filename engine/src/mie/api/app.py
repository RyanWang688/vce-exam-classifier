"""FastAPI REST service & Wix compatibility bridge for VCE Mathematical Intelligence Engine."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from mie.ai_gateway import AIGateway, DeterministicMockProvider
from mie.data.migration import VceBankAdapter
from mie.data.schemas import DatasetLeakageError, DatasetSplit, QuestionType, Subject
from mie.data.storage import SQLiteQuestionRepository
from mie.generation import AutonomousGenerationPipeline, GenerationRequest
from mie.math_engine import MathVerificationEngine, SandboxedMathVerifier
from mie.memory import MemoryRule, PersistentMemoryEngine
from mie.reasoning import SolverInputQuestion
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery, RetrievalUsageContext
from mie.service import BlindSolveRequest, PedagogicalMathService


@dataclass(frozen=True)
class AuthContext:
    actor_id: str
    tenant_id: str
    role: str  # "Admin" | "Teacher" | "Student"


class VerifyEquivalencePayload(BaseModel):
    expr_a: str = Field(..., min_length=1, max_length=4096)
    expr_b: str = Field(..., min_length=1, max_length=4096)
    var_name: str = "x"
    positive_assumptions: bool = False


class SearchPayload(BaseModel):
    query_text: str = ""
    subject: Subject | None = None
    topic: str | None = None
    question_type: QuestionType | None = None
    difficulty: str | None = None
    min_marks: int | None = None
    max_marks: int | None = None
    top_k: int = Field(default=10, ge=1, le=50)


class ReviewPayload(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject)$")
    reasons: list[str] = Field(default_factory=list)
    note: str = ""


class RuleApprovePayload(BaseModel):
    force_override_conflicts: bool = False


class PedagogicalParsePayload(BaseModel):
    latex_text: str = Field(..., min_length=1, max_length=8192)
    source_id: str = "pedagogical:formula"


class PedagogicalEquivPayload(BaseModel):
    expr_a: str = Field(..., min_length=1, max_length=4096)
    expr_b: str = Field(..., min_length=1, max_length=4096)
    var_name: str = "x"
    domain_constraints: list[str] | None = None


class PedagogicalVerifySolutionPayload(BaseModel):
    question: SolverInputQuestion
    candidate_answer: str = Field(..., max_length=4096)
    part_label: str = ""


class PedagogicalVerifyConstraintsPayload(BaseModel):
    original_expr: str = Field(..., min_length=1, max_length=4096)
    transformed_expr: str = Field(..., min_length=1, max_length=4096)
    domain_constraints: list[str] | None = None
    var_name: str = "x"


class PedagogicalRetrievePayload(BaseModel):
    query_text: str = Field(..., min_length=1, max_length=2048)
    subject: Subject | None = None
    top_k: int = Field(default=10, ge=1, le=50)
    splits: list[DatasetSplit] | None = None
    enable_mri3_reasoning: bool = True


class PedagogicalValidateGeneratedPayload(BaseModel):
    question: SolverInputQuestion
    proposed_answer: str = Field(..., max_length=4096)
    expected_subject: Subject | None = None


class PedagogicalValidateReasoningPayload(BaseModel):
    question: SolverInputQuestion
    reasoning_steps: list[str]
    final_answer: str = Field(..., max_length=4096)


class SophiaDiagnosePayload(BaseModel):
    question: BlindSolveRequest
    student_work: str = Field(..., min_length=1, max_length=8192)
    marking_rubric: str | None = None


class SophiaVetItemPayload(BaseModel):
    question: BlindSolveRequest
    proposed_solution: str | None = None
    exam_mode: str | None = None


class SophiaDifficultyPayload(BaseModel):
    question: BlindSolveRequest
    position_fraction: float | None = Field(default=None, ge=0.0, le=1.0)
    use_pairwise: bool = True


class SophiaExamBlueprintPayload(BaseModel):
    exam_id: str = Field(..., min_length=1, max_length=128)
    exam_mode: str = "Exam 1 (Technology-Free)"
    questions: list[BlindSolveRequest]
    use_llm_for_per_item_aos: bool = False


class FrontierPedagogyPayload(BaseModel):
    question: BlindSolveRequest
    grade_level: str = "VCE Year 12 Mathematical Methods"
    intended_tier: str = "vce_formal_exam"
    exam_mode: str | None = "Exam 1 (Technology-Free)"


def create_app(
    *,
    db_path: str | None = None,
    mem_db_path: str | None = None,
    token_map: dict[str, AuthContext] | None = None,
    use_sandbox: bool = True,
) -> FastAPI:
    sandbox_verifier = SandboxedMathVerifier(timeout_sec=1.5) if use_sandbox else None

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if sandbox_verifier is not None:
                sandbox_verifier.close()

    app = FastAPI(title="VCE Mathematical Intelligence Engine API", version="0.1.0", lifespan=_lifespan)
    base_dir = os.environ.get("MIE_DATA_DIR", os.path.join(os.getcwd(), "tmp-bench"))
    os.makedirs(base_dir, exist_ok=True)
    repo = SQLiteQuestionRepository(db_path or os.path.join(base_dir, "mie_core.db"))
    memory = PersistentMemoryEngine(mem_db_path or os.path.join(base_dir, "mie_memory.db"))
    verifier = MathVerificationEngine()
    retrieval = HybridMathRetrievalEngine(repo)
    retrieval.rebuild_index()
    gateway = AIGateway([DeterministicMockProvider()], memory=memory)
    pipeline = AutonomousGenerationPipeline(
        repo=repo, retrieval=retrieval, memory=memory, verifier=verifier, gateway=gateway
    )

    tokens = token_map or {
        "dev-teacher-a": AuthContext(actor_id="teacher_a", tenant_id="school_a", role="Teacher"),
        "dev-teacher-b": AuthContext(actor_id="teacher_b", tenant_id="school_b", role="Teacher"),
        "dev-admin": AuthContext(actor_id="admin_1", tenant_id="shared_vcaa", role="Admin"),
        "dev-student": AuthContext(actor_id="student_1", tenant_id="school_a", role="Student"),
    }

    def require_teacher(authorization: str | None = Header(default=None)) -> AuthContext:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing Bearer token")
        tok = authorization.removeprefix("Bearer ").strip()
        ctx = tokens.get(tok)
        if not ctx:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
        if ctx.role not in ("Admin", "Teacher"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Teacher or Admin role required")
        return ctx

    app.state.repo = repo
    app.state.memory = memory
    app.state.verifier = verifier
    app.state.sandbox_verifier = sandbox_verifier
    app.state.retrieval = retrieval
    app.state.pipeline = pipeline
    pedagogical_service = PedagogicalMathService(verifier=verifier, retrieval=retrieval)
    app.state.pedagogical_service = pedagogical_service

    @app.get("/v1/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "questions": repo.count_questions(include_sealed=False)}

    @app.post("/v1/verify/equivalence")
    def verify_equivalence(
        payload: VerifyEquivalencePayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        try:
            active_verifier = sandbox_verifier or verifier
            res = active_verifier.verify_equivalence(
                payload.expr_a,
                payload.expr_b,
                var_name=payload.var_name,
                positive_assumptions=payload.positive_assumptions,
            )
            return res.model_dump()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/v1/questions/search")
    def search_questions(
        payload: SearchPayload,
        ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        hits = retrieval.search(
            RetrievalQuery(
                query_text=payload.query_text,
                tenant_id=ctx.tenant_id,
                subject=payload.subject,
                topic=payload.topic,
                question_type=payload.question_type,
                difficulty=payload.difficulty,
                min_marks=payload.min_marks,
                max_marks=payload.max_marks,
                usage_context=RetrievalUsageContext.CURATED_SEARCH,
                top_k=payload.top_k,
            )
        )
        return {
            "count": len(hits),
            "items": [
                {
                    "source_id": h.question.source_id,
                    "subject": h.question.subject.value,
                    "topic": h.question.topic,
                    "marks": h.question.marks,
                    "score": h.score,
                    "stem": h.question.stem,
                }
                for h in hits
            ],
        }

    @app.get("/v1/questions/{source_id}")
    def get_question(source_id: str, ctx: Annotated[AuthContext, Depends(require_teacher)]) -> dict[str, Any]:
        q = repo.get_question(source_id, tenant_id=ctx.tenant_id, allow_sealed=False)
        if q is None:
            raise HTTPException(status_code=404, detail="Question not found")
        return q.model_dump(mode="json")

    @app.post("/v1/generate")
    def generate_question(
        payload: GenerationRequest,
        ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        scoped = payload.model_copy(update={"teacher_id": ctx.actor_id, "tenant_id": ctx.tenant_id})
        res = pipeline.run(scoped)
        return res.model_dump(mode="json")

    @app.post("/v1/questions/{source_id}/review")
    def review_question(
        source_id: str,
        payload: ReviewPayload,
        ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        try:
            updated = pipeline.review_question(
                source_id=source_id,
                decision=payload.decision,
                reviewer_id=ctx.actor_id,
                tenant_id=ctx.tenant_id,
                reasons=payload.reasons,
                note=payload.note,
            )
            return updated.model_dump(mode="json")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/v1/memory/rules/propose")
    def propose_rule(rule: MemoryRule, _ctx: Annotated[AuthContext, Depends(require_teacher)]) -> dict[str, Any]:
        return memory.propose_rule(rule).model_dump(mode="json")

    @app.post("/v1/memory/rules/{rule_id}/approve")
    def approve_rule(
        rule_id: str,
        payload: RuleApprovePayload,
        ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        try:
            return memory.approve_rule(
                rule_id, reviewer_id=ctx.actor_id, force_override_conflicts=payload.force_override_conflicts
            ).model_dump(mode="json")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/v1/compat/bank-import")
    def compat_bank_import(
        payload: dict[str, Any],
        ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        papers, questions = VceBankAdapter.import_payload(payload, default_split=DatasetSplit.DEV, tenant_id=ctx.tenant_id)
        repo.upsert_papers(papers)
        repo.upsert_questions(questions)
        retrieval.rebuild_index(tenant_id=ctx.tenant_id)
        return {"imported_papers": len(papers), "imported_questions": len(questions)}

    @app.get("/v1/compat/bank-export")
    def compat_bank_export(ctx: Annotated[AuthContext, Depends(require_teacher)]) -> dict[str, Any]:
        qs = repo.query_questions(tenant_id=ctx.tenant_id, limit=5000)
        return VceBankAdapter.export_payload([], qs, specs=memory.export_v2_specs())

    @app.post("/v1/pedagogical/formula-parse")
    def pedagogical_formula_parse(
        payload: PedagogicalParsePayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.formula_parse(
            payload.latex_text, source_id=payload.source_id
        ).model_dump(mode="json")

    @app.post("/v1/pedagogical/verify-equivalence")
    def pedagogical_verify_equivalence(
        payload: PedagogicalEquivPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.verify_equivalence(
            payload.expr_a,
            payload.expr_b,
            var_name=payload.var_name,
            domain_constraints=payload.domain_constraints,
        ).model_dump(mode="json")

    @app.post("/v1/pedagogical/solve-question")
    def pedagogical_solve_question(
        payload: SolverInputQuestion,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.solve_question(payload).model_dump(mode="json")

    @app.post("/v1/pedagogical/verify-solution")
    def pedagogical_verify_solution(
        payload: PedagogicalVerifySolutionPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.verify_solution(
            payload.question, payload.candidate_answer, part_label=payload.part_label
        ).model_dump(mode="json")

    @app.post("/v1/pedagogical/verify-constraints")
    def pedagogical_verify_constraints(
        payload: PedagogicalVerifyConstraintsPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.verify_constraints(
            payload.original_expr,
            payload.transformed_expr,
            domain_constraints=payload.domain_constraints,
            var_name=payload.var_name,
        ).model_dump(mode="json")

    @app.post("/v1/pedagogical/retrieve-by-math-intent")
    def pedagogical_retrieve_by_intent(
        payload: PedagogicalRetrievePayload,
        ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        try:
            return pedagogical_service.retrieve_by_math_intent(
                payload.query_text,
                subject=payload.subject,
                top_k=payload.top_k,
                splits=payload.splits,
                enable_mri3_reasoning=payload.enable_mri3_reasoning,
                tenant_id=ctx.tenant_id,
            ).model_dump(mode="json")
        except DatasetLeakageError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/v1/pedagogical/validate-generated-question")
    def pedagogical_validate_generated(
        payload: PedagogicalValidateGeneratedPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.validate_generated_question(
            payload.question,
            payload.proposed_answer,
            expected_subject=payload.expected_subject,
        ).model_dump(mode="json")

    @app.post("/v1/pedagogical/validate-answer-and-reasoning")
    def pedagogical_validate_reasoning(
        payload: PedagogicalValidateReasoningPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.validate_answer_and_reasoning(
            payload.question,
            payload.reasoning_steps,
            payload.final_answer,
        ).model_dump(mode="json")

    @app.post("/v1/pedagogical/blind-solve")
    def pedagogical_blind_solve(
        payload: BlindSolveRequest,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.blind_solve_student_document(payload).model_dump(mode="json")

    @app.post("/v1/sophia/curriculum-alignment")
    def sophia_curriculum_alignment(
        payload: BlindSolveRequest,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.analyze_curriculum_alignment(payload).model_dump(mode="json")

    @app.post("/v1/sophia/estimate-difficulty")
    def sophia_estimate_difficulty(
        payload: SophiaDifficultyPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.estimate_item_difficulty(
            payload.question,
            position_fraction=payload.position_fraction,
            use_pairwise=payload.use_pairwise,
        ).model_dump(mode="json")

    @app.post("/v1/sophia/diagnose-student")
    def sophia_diagnose_student(
        payload: SophiaDiagnosePayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.diagnose_student_work(
            payload.question,
            payload.student_work,
            marking_rubric=payload.marking_rubric,
        ).model_dump(mode="json")

    @app.post("/v1/sophia/vet-item")
    def sophia_vet_item(
        payload: SophiaVetItemPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.review_pedagogical_quality(
            payload.question,
            proposed_solution=payload.proposed_solution,
            exam_mode=payload.exam_mode,
        ).model_dump(mode="json")

    @app.post("/v1/sophia/evaluate-exam")
    def sophia_evaluate_exam(
        payload: SophiaExamBlueprintPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        try:
            return pedagogical_service.evaluate_exam_blueprint(
                payload.exam_id,
                payload.questions,
                exam_mode=payload.exam_mode,
                use_llm_for_per_item_aos=payload.use_llm_for_per_item_aos,
            ).model_dump(mode="json")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/v1/frontier/intrinsic-difficulty")
    def frontier_intrinsic_difficulty(
        payload: BlindSolveRequest,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        return pedagogical_service.estimate_intrinsic_difficulty(payload).model_dump(mode="json")

    @app.post("/v1/frontier/evaluate-pedagogy")
    def frontier_evaluate_pedagogy(
        payload: FrontierPedagogyPayload,
        _ctx: Annotated[AuthContext, Depends(require_teacher)],
    ) -> dict[str, Any]:
        try:
            return pedagogical_service.evaluate_pedagogy_frontier(
                payload.question,
                grade_level=payload.grade_level,
                intended_tier=payload.intended_tier,
                exam_mode=payload.exam_mode,
            ).model_dump(mode="json")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return app

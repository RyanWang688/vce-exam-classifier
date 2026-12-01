"""Minimal, Guarded Gemini Controlled A/B Experiment Harness (0 calls until explicit user authorization)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

from mie.ai_gateway import (
    AIGateway,
    AIGatewayRequest,
    CachePolicy,
    DeterministicMockProvider,
    GeminiAdapter,
    PaidApiAuthorizationError,
    PersistentRequestCache,
    QuotaAwareScheduler,
    QuotaPolicy,
    TaskComplexity,
    TaskPriority,
)
from mie.data.schemas import Difficulty, QuestionType, StrictModel, Subject
from mie.evaluation import QuestionQualityEvaluator
from mie.generation import CompositionalQuestionGenerator, IndependentCandidateSolver
from mie.vcaa import ExamMode


class GeminiABArmSummary(StrictModel):
    arm_name: str
    live_api_calls: int
    cache_hits: int
    total_tasks: int
    independent_solver_pass_count: int
    avg_deterministic_quality_score: float
    subjective_teacher_status: str = "Unverified"


class GeminiABReport(StrictModel):
    generated_at: str
    live_api_authorized: bool
    daily_cap_configured: int
    arms: list[GeminiABArmSummary]


def run_guarded_gemini_ab_experiment(
    *,
    cache_db_path: str,
    model_id: str = "gemini-2.5-flash",
    daily_cap: int = 20,
    allow_mock_fallback: bool = False,
) -> GeminiABReport:
    """Compare (A) Local Compositional SymPy Core vs (B) SymPy Core + Gemini Contextual Framing.

    Hard-blocked unless MIE_ALLOW_GEMINI_FREE_API=1 (or allow_mock_fallback=True for CI unit verification).
    """
    live_allowed = os.environ.get("MIE_ALLOW_GEMINI_FREE_API") == "1" or os.environ.get("MIE_ALLOW_PAID_API") == "1"
    if not live_allowed and not allow_mock_fallback:
        raise PaidApiAuthorizationError(
            "Live Gemini A/B experiment blocked. Set MIE_ALLOW_GEMINI_FREE_API=1 & GEMINI_API_KEY after explicit authorization."
        )

    tasks = [
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", QuestionType.SHORT_ANSWER, 4),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", QuestionType.SHORT_ANSWER, 5),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", QuestionType.SHORT_ANSWER, 4),
    ]
    comp = CompositionalQuestionGenerator()
    solver = IndependentCandidateSolver()
    evaluator = QuestionQualityEvaluator()

    # Arm A: Pure Local Compositional SymPy Core (0 external API calls)
    arm_a_qs = [
        comp.synthesize(
            subject=subj,
            topic=tp,
            question_type=qt,
            marks=m,
            difficulty=Difficulty.MEDIUM,
            seed_key=f"ab-local-{i}",
        )
        for i, (subj, tp, qt, m) in enumerate(tasks)
    ]
    arm_a_ind = sum(1 for q in arm_a_qs if solver.verify_question(q).passed)
    arm_a_scores = [evaluator.evaluate(q, exam_mode=ExamMode.EXAM_1_TECH_FREE).deterministic_score for q in arm_a_qs]

    # Arm B: SymPy Core + Gemini Contextual Prose Framing routed via QuotaAwareScheduler & PersistentRequestCache
    pcache = PersistentRequestCache(cache_db_path)
    scheduler = QuotaAwareScheduler(f"{cache_db_path}.sched.db")
    provider = GeminiAdapter(model_id=model_id) if live_allowed else DeterministicMockProvider(f"mock-{model_id}")
    scheduler.configure_policy(
        QuotaPolicy(
            project_id="default",
            model_id=provider.model_id,
            daily_request_limit=daily_cap,
            daily_token_limit=daily_cap * 4000,
        )
    )
    gw = AIGateway([provider], persistent_cache=pcache, scheduler=scheduler, max_budget_usd=1.0)

    arm_b_calls = 0
    arm_b_cache_hits = 0
    arm_b_ind = 0
    arm_b_scores: list[float] = []
    for i, base_q in enumerate(arm_a_qs):
        req = AIGatewayRequest(
            request_id=f"gem-ab-{i}",
            task_name="contextual_framing_refine",
            complexity=TaskComplexity.MEDIUM,
            priority=int(TaskPriority.P1_BENCHMARK),
            cache_policy=CachePolicy.REUSABLE.value,
            preferred_model=provider.model_id,
            output_schema_name="question_draft",
            user_payload={
                "instruction": "Preserve all math/answers verbatim; polish VCAA Victorian contextual framing.",
                "blueprint": {
                    "stem": base_q.stem,
                    "options": base_q.options,
                    "parts": [p.model_dump() for p in base_q.parts],
                    "answers": [a.model_dump() for a in base_q.answers],
                    "solution": base_q.solution,
                    "marking": base_q.marking,
                    "skill": base_q.skill,
                },
            },
        )
        resp = gw.invoke(req)
        if resp.cache_hit:
            arm_b_cache_hits += 1
        else:
            arm_b_calls += 1
        framed_stem = str(resp.parsed_output.get("stem") or base_q.stem)
        framed_q = base_q.model_copy(update={"source_id": f"{base_q.source_id}-framed", "stem": framed_stem})
        if solver.verify_question(framed_q).passed:
            arm_b_ind += 1
        arm_b_scores.append(evaluator.evaluate(framed_q, exam_mode=ExamMode.EXAM_1_TECH_FREE).deterministic_score)

    return GeminiABReport(
        generated_at=datetime.now(UTC).isoformat(),
        live_api_authorized=live_allowed,
        daily_cap_configured=daily_cap,
        arms=[
            GeminiABArmSummary(
                arm_name="ArmA_Local_Compositional_SymPy",
                live_api_calls=0,
                cache_hits=0,
                total_tasks=len(arm_a_qs),
                independent_solver_pass_count=arm_a_ind,
                avg_deterministic_quality_score=round(sum(arm_a_scores) / len(arm_a_scores), 4),
            ),
            GeminiABArmSummary(
                arm_name=f"ArmB_SymPy_Plus_{provider.model_id}",
                live_api_calls=arm_b_calls,
                cache_hits=arm_b_cache_hits,
                total_tasks=len(arm_a_qs),
                independent_solver_pass_count=arm_b_ind,
                avg_deterministic_quality_score=round(sum(arm_b_scores) / len(arm_b_scores), 4),
            ),
        ],
    )


if __name__ == "__main__":  # pragma: no cover
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        rep = run_guarded_gemini_ab_experiment(cache_db_path=f"{tmp}/gem_ab.db", allow_mock_fallback=True)
        print(json.dumps(rep.model_dump(mode="json"), indent=2))

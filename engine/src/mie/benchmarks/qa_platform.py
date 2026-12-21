"""Module H: Independent QA & Multi-Model Benchmark Platform (vce_bench_v1)."""

from __future__ import annotations

import statistics
import tempfile
import time
from collections import Counter

from mie.ai_gateway import AIGateway, AIGatewayRequest, DeterministicMockProvider
from mie.data.dedupe import QuestionDeduplicator
from mie.data.schemas import (
    CanonicalQuestion,
    Difficulty,
    OriginType,
    Provenance,
    QuestionType,
    StrictModel,
    Subject,
    VerificationEpistemicStatus,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.data.taxonomy import is_valid_topic, syllabus_violations
from mie.generation import AutonomousGenerationPipeline, GenerationRequest
from mie.math_engine import MathVerificationEngine
from mie.memory import PersistentMemoryEngine
from mie.retrieval import HybridMathRetrievalEngine


class ModelBenchmarkMetrics(StrictModel):
    strategy_name: str
    model_profile: str
    tasks_total: int
    succeeded_count: int
    rejected_count: int
    verification_coverage: float
    unverified_ratio: float
    verified_math_correctness: float
    json_schema_compliance: float
    curriculum_alignment_rate: float
    mark_consistency_rate: float
    provenance_completeness: float
    rule_version_traceability: float
    first_pass_yield: float
    final_yield_rate: float = 0.0
    rejection_rate: float = 0.0
    teacher_approval_rate: float | None = None
    verified_questions_per_api_call: float = 0.0
    avg_api_calls_per_qualified: float = 0.0
    local_repair_saves: int = 0
    total_cost_usd: float
    cost_per_qualified_usd: float
    latency_p50_ms: float
    latency_p95_ms: float
    latency_p99_ms: float
    failure_clusters: dict[str, int]


def build_vce_bench_v1_tasks(n_tasks: int = 30) -> list[GenerationRequest]:
    """Fixed reproducible benchmark suite spanning all 5 VCE Mathematics subjects."""
    specs = [
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", QuestionType.MULTIPLE_CHOICE, 1, Difficulty.EASY),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", QuestionType.SHORT_ANSWER, 3, Difficulty.MEDIUM),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", QuestionType.EXTENDED_RESPONSE, 6, Difficulty.HARD),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", QuestionType.MULTIPLE_CHOICE, 1, Difficulty.MEDIUM),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", QuestionType.SHORT_ANSWER, 3, Difficulty.MEDIUM),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables", QuestionType.MULTIPLE_CHOICE, 1, Difficulty.EASY),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables", QuestionType.SHORT_ANSWER, 2, Difficulty.MEDIUM),
        (Subject.SPECIALIST_MATHEMATICS, "Complex numbers", QuestionType.MULTIPLE_CHOICE, 1, Difficulty.EASY),
        (Subject.SPECIALIST_MATHEMATICS, "Complex numbers", QuestionType.SHORT_ANSWER, 3, Difficulty.MEDIUM),
        (Subject.GENERAL_MATHEMATICS, "Compound interest investments and loans", QuestionType.MULTIPLE_CHOICE, 1, Difficulty.EASY),
        (Subject.GENERAL_MATHEMATICS, "Compound interest investments and loans", QuestionType.SHORT_ANSWER, 2, Difficulty.MEDIUM),
        (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics", QuestionType.MULTIPLE_CHOICE, 1, Difficulty.EASY),
        (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics", QuestionType.SHORT_ANSWER, 2, Difficulty.EASY),
    ]
    tasks: list[GenerationRequest] = []
    for i in range(n_tasks):
        subj, topic, qt, marks, diff = specs[i % len(specs)]
        tasks.append(
            GenerationRequest(
                subject=subj,
                topic=topic,
                question_type=qt,
                marks=marks,
                difficulty=diff,
                want_figure=(i % 7 == 1 and subj == Subject.MATHEMATICAL_METHODS and qt != QuestionType.MULTIPLE_CHOICE),
                seed_key=f"vce-bench-v1-{i}",
            )
        )
    return tasks


def run_qa_benchmark(tasks: list[GenerationRequest] | None = None) -> list[ModelBenchmarkMetrics]:
    """Compare SinglePrompt-Unverified vs PromptWithRetry vs Hybrid-17Stage-Pipeline across mock profiles."""
    tasks = tasks or build_vce_bench_v1_tasks(30)
    verifier = MathVerificationEngine()
    results: list[ModelBenchmarkMetrics] = []

    configs = [
        ("SinglePrompt-Unverified", "mock-noisy-25pct", False, 0, 0.25),
        ("PromptWithRetry-NoParam", "mock-noisy-25pct", False, 2, 0.25),
        ("Hybrid-17Stage-Pipeline", "mock-pro-v1", True, 2, 0.0),
        ("Hybrid-17Stage-Pipeline", "mock-noisy-25pct", True, 2, 0.25),
    ]

    for strategy, profile_name, use_param, max_repairs, noisy_rate in configs:
        with tempfile.TemporaryDirectory() as tmp:
            repo = SQLiteQuestionRepository(f"{tmp}/bench.db")
            mem = PersistentMemoryEngine(f"{tmp}/mem.db")
            ret = HybridMathRetrievalEngine(repo)
            prov = DeterministicMockProvider(model_id=profile_name, noisy_math_rate=noisy_rate)
            gw = AIGateway([prov], memory=mem, max_budget_usd=50.0)
            pipe = AutonomousGenerationPipeline(
                repo=repo,
                retrieval=ret,
                memory=mem,
                verifier=verifier,
                gateway=gw,
                deduper=QuestionDeduplicator(),
            )

            lats: list[float] = []
            succeeded = 0
            rejected = 0
            first_pass = 0
            schema_ok = 0
            verified_cnt = 0
            math_correct = 0
            curr_ok = 0
            mark_ok = 0
            prov_ok = 0
            rule_ok = 0
            total_cost = 0.0
            total_api_calls = 0
            local_repair_saves = 0
            fail_clusters: Counter[str] = Counter()

            for t in tasks:
                t0 = time.perf_counter()
                if strategy == "SinglePrompt-Unverified":
                    # Simulates baseline: single raw LLM call without verification or repair
                    resp = gw.invoke(
                        AIGatewayRequest(
                            request_id=f"raw-{t.seed_key}",
                            task_name="raw_draft",
                            output_schema_name="question_draft",
                            user_payload={"question_type": t.question_type.value, "marks": t.marks, "difficulty": t.difficulty.value},
                        )
                    )
                    total_cost += resp.cost_usd
                    total_api_calls += 0 if resp.cache_hit else 1
                    raw = resp.parsed_output
                    # Validate independently using MathVerificationEngine
                    try:
                        q = CanonicalQuestion(
                            source_id=f"raw-{t.seed_key}",
                            subject=t.subject,
                            topic=t.topic,
                            question_type=t.question_type,
                            marks=t.marks,
                            difficulty=t.difficulty,
                            stem=raw.get("stem", ""),
                            options=raw.get("options", []),
                            parts=raw.get("parts", []),
                            answers=raw.get("answers", []),
                            solution=raw.get("solution", ""),
                            marking=raw.get("marking", ""),
                            provenance=Provenance(origin_type=OriginType.AI_GENERATED, model_id=profile_name, created_by="bench"),
                        )
                        schema_ok += 1
                        vr = verifier.verify_question_package(q)
                        verified_cnt += 1
                        if vr.status == VerificationEpistemicStatus.PROVED_CORRECT:
                            math_correct += 1
                        else:
                            fail_clusters["unverified_or_wrong_math"] += 1
                        if is_valid_topic(q.subject, q.unit, q.topic) and not syllabus_violations(q.subject, q.stem):
                            curr_ok += 1
                        if not q.parts or sum(p.marks for p in q.parts) == q.marks:
                            mark_ok += 1
                        prov_ok += 1
                        succeeded += 1
                        first_pass += 1
                    except Exception:
                        rejected += 1
                        fail_clusters["schema_invariant_violation"] += 1
                else:
                    req = t.model_copy(update={"use_parametric_synthesis": use_param, "max_repairs": max_repairs})
                    res = pipe.run(req)
                    total_cost += res.total_cost_usd
                    total_api_calls += res.api_calls_used
                    local_repair_saves += res.local_repairs_used
                    if res.succeeded and res.question is not None:
                        succeeded += 1
                        schema_ok += 1
                        if res.repairs_used == 0:
                            first_pass += 1
                        q = res.question
                        if q.verification_status in (VerificationEpistemicStatus.PROVED_CORRECT, VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED):
                            verified_cnt += 1
                        if q.verification_status == VerificationEpistemicStatus.PROVED_CORRECT:
                            math_correct += 1
                        if is_valid_topic(q.subject, q.unit, q.topic) and not syllabus_violations(q.subject, q.stem):
                            curr_ok += 1
                        if not q.parts or sum(p.marks for p in q.parts) == q.marks:
                            mark_ok += 1
                        if q.provenance.generator_run_id and q.provenance.model_id:
                            prov_ok += 1
                        if q.provenance.spec_rule_versions:
                            rule_ok += 1
                    else:
                        rejected += 1
                        for rsn in res.failure_reasons:
                            fail_clusters[rsn.split(":")[0]] += 1
                lats.append((time.perf_counter() - t0) * 1000.0)

            lats_s = sorted(lats)
            n = len(tasks)
            results.append(
                ModelBenchmarkMetrics(
                    strategy_name=strategy,
                    model_profile=profile_name,
                    tasks_total=n,
                    succeeded_count=succeeded,
                    rejected_count=rejected,
                    verification_coverage=round(verified_cnt / max(1, succeeded), 4),
                    unverified_ratio=round(1.0 - (verified_cnt / max(1, succeeded)), 4),
                    verified_math_correctness=round(math_correct / max(1, succeeded), 4),
                    json_schema_compliance=round(schema_ok / n, 4),
                    curriculum_alignment_rate=round(curr_ok / max(1, succeeded), 4),
                    mark_consistency_rate=round(mark_ok / max(1, succeeded), 4),
                    provenance_completeness=round(prov_ok / max(1, succeeded), 4),
                    rule_version_traceability=round(rule_ok / max(1, succeeded), 4),
                    first_pass_yield=round(first_pass / n, 4),
                    final_yield_rate=round(succeeded / n, 4),
                    rejection_rate=round(rejected / n, 4),
                    teacher_approval_rate=None,  # Explicit Unverified: requires live human teacher review
                    verified_questions_per_api_call=round(succeeded / max(1, total_api_calls), 4),
                    avg_api_calls_per_qualified=round(total_api_calls / max(1, succeeded), 4),
                    local_repair_saves=local_repair_saves,
                    total_cost_usd=round(total_cost, 6),
                    cost_per_qualified_usd=round(total_cost / max(1, succeeded), 6),
                    latency_p50_ms=round(statistics.median(lats_s), 2),
                    latency_p95_ms=round(lats_s[max(0, int(0.95 * n) - 1)], 2),
                    latency_p99_ms=round(lats_s[max(0, int(0.99 * n) - 1)], 2),
                    failure_clusters=dict(fail_clusters),
                )
            )
    return results

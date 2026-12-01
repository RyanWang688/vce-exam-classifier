"""Batch Size Trade-Off Study & Multi-Provider Readiness Benchmark (Zero Live API Spend)."""

from __future__ import annotations

import json
import tempfile

from mie.ai_gateway import (
    AIGateway,
    DeterministicMockProvider,
    PersistentRequestCache,
    QuotaAwareScheduler,
    QuotaPolicy,
    build_provider_benchmark_profiles,
)
from mie.benchmarks.qa_platform import build_vce_bench_v1_tasks
from mie.data.storage import SQLiteQuestionRepository
from mie.generation import AutonomousGenerationPipeline
from mie.math_engine import MathVerificationEngine
from mie.memory import PersistentMemoryEngine
from mie.retrieval import HybridMathRetrievalEngine


def main() -> None:
    tasks = build_vce_bench_v1_tasks(12)
    verifier = MathVerificationEngine()
    batch_report: list[dict] = []

    for bsize in (1, 2, 3, 5):
        with tempfile.TemporaryDirectory() as tmp:
            repo = SQLiteQuestionRepository(f"{tmp}/repo.db")
            mem = PersistentMemoryEngine(f"{tmp}/mem.db")
            ret = HybridMathRetrievalEngine(repo)
            sched = QuotaAwareScheduler(f"{tmp}/sched.db")
            sched.configure_policy(
                QuotaPolicy(
                    project_id="vce-mie",
                    model_id="mock-pro-v1",
                    daily_request_limit=500,
                    daily_token_limit=500_000,
                    max_concurrency=4,
                )
            )
            pcache = PersistentRequestCache(f"{tmp}/cache.db")
            gw = AIGateway(
                [DeterministicMockProvider(model_id="mock-pro-v1")],
                memory=mem,
                scheduler=sched,
                persistent_cache=pcache,
                max_budget_usd=25.0,
            )
            pipe = AutonomousGenerationPipeline(
                repo=repo, retrieval=ret, memory=mem, verifier=verifier, gateway=gw
            )
            res = pipe.run_batch(tasks, batch_size=bsize)
            batch_report.append(
                {
                    "batch_size": bsize,
                    "total_requests": res.total_requests,
                    "qualified_count": res.qualified_count,
                    "rejected_count": res.rejected_count,
                    "first_pass_yield": res.first_pass_yield,
                    "final_yield_rate": res.final_yield_rate,
                    "verified_math_correctness": res.verified_math_correctness,
                    "originality_pass_rate": res.originality_pass_rate,
                    "total_api_calls": res.total_api_calls,
                    "verified_questions_per_api_call": res.verified_questions_per_api_call,
                    "total_cost_usd": res.total_cost_usd,
                }
            )

    provider_readiness = [
        {
            "provider": p["provider"],
            "model_id": p["adapter"].model_id,
            "tier": p["tier"],
            "auth_env": p["auth_env"],
            "api_key_env": p["api_key_env"],
            "ready_for_live_call": p["ready_for_live_call"],
        }
        for p in build_provider_benchmark_profiles()
    ]

    print(
        json.dumps(
            {
                "batch_size_study": batch_report,
                "provider_benchmark_readiness": provider_readiness,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

"""Benchmark HybridMathRetrievalEngine on real Dev+Val (8,610 Qs) + 10k & 100k scale."""

from __future__ import annotations

import json
import math
import os
import random
import statistics
import tempfile
import time

from mie.data.migration import upgrade_v1_or_v2_to_v3
from mie.data.schemas import (
    CanonicalQuestion,
    DatasetSplit,
    Difficulty,
    OriginType,
    Provenance,
    QualityTier,
    QuestionType,
    Subject,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery


def _load_real_dev_val(limit: int = 8610) -> list[CanonicalQuestion]:
    split_path = r"D:\workshop\vce-exam-classifier\tools\corpus\split-2026-12-01-v2.json"
    runs = [rf"D:\workshop\vce-bank\run{i}" for i in (2, 3, 4, 5, 6)]
    if not os.path.exists(split_path):
        return []
    split_data = json.load(open(split_path, encoding="utf-8"))
    out: list[CanonicalQuestion] = []
    for p in split_data["papers"]:
        if p["set"] not in ("dev", "val"):  # Strictly exclude holdout!
            continue
        found = [
            os.path.join(d, p["sha"][:12] + ".bank.json")
            for d in runs
            if os.path.exists(os.path.join(d, p["sha"][:12] + ".bank.json"))
        ]
        if not found:
            continue
        payload = json.load(open(found[-1], encoding="utf-8"))
        _, qs = upgrade_v1_or_v2_to_v3(
            payload,
            default_split=DatasetSplit.DEV if p["set"] == "dev" else DatasetSplit.VAL,
        )
        out.extend(qs)
        if len(out) >= limit:
            break
    return out[:limit]


def _make_synthetic_pool(start_idx: int, count: int, *, rng: random.Random) -> list[CanonicalQuestion]:
    templates = [
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", "Find the derivative of \\(f(x) = {a}x^3 - {b}x + {c}\\)."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", "Evaluate \\(\\int_0^{{{a}}} x e^{{{b}x}}\\,dx\\)."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", "Evaluate \\(\\int_0^{{{a}}} x e^{{-x}}\\,dx\\)."),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables", "Let \\(X \\sim \\mathrm{{Bi}}({n}, 0.{a})\\). Find \\(\\Pr(X \\ge 2 \\mid X \\ge 1)\\)."),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", "Consider the piecewise function \\(\\begin{{cases}} {a}x+1 & x < 2 \\\\ x^2+{b} & x \\ge 2 \\end{{cases}}\\)."),
        (Subject.GENERAL_MATHEMATICS, "Transition matrices", "A Markov transition matrix \\(T = \\begin{{bmatrix}} 0.8 & 0.3 \\\\ 0.2 & 0.7 \\end{{bmatrix}}\\) models steady state."),
        (Subject.GENERAL_MATHEMATICS, "Reducing balance loans", "A loan of \\${v0} accrues interest at {a}% per annum with recurrence \\(V_{{n+1}} = 1.0{a}V_n - {b}00\\)."),
        (Subject.SPECIALIST_MATHEMATICS, "Complex numbers", "Find the modulus and argument of \\(z = {a} + {b}i\\) on the Argand diagram."),
        (Subject.SPECIALIST_MATHEMATICS, "Differential equations", "Solve the differential equation \\(\\frac{{dy}}{{dx}} = {a}xy\\) given \\(y(0) = {b}\\)."),
        (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics", "Calculate the GST-inclusive price of an item costing \\${v0} plus {a}%."),
    ]
    out: list[CanonicalQuestion] = []
    for i in range(count):
        subj, topic, stem_t = templates[i % len(templates)]
        a = rng.randint(2, 9)
        b = rng.randint(1, 7)
        c = rng.randint(1, 5)
        n = rng.randint(5, 15)
        v0 = rng.randint(100, 900)
        stem = stem_t.format(a=a, b=b, c=c, n=n, v0=v0)
        idx = start_idx + i
        out.append(
            CanonicalQuestion(
                source_id=f"syn-bench-{idx}",
                subject=subj,
                topic=topic,
                question_type=QuestionType.SHORT_ANSWER if idx % 3 else QuestionType.MULTIPLE_CHOICE,
                marks=1 if idx % 3 == 0 else (2 + (idx % 4)),
                difficulty=[Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD][idx % 3],
                stem=stem,
                options=["1", "2", "3", "4"] if idx % 3 == 0 else [],
                split_set=DatasetSplit.SYNTHETIC_BENCHMARK,
                quality_tier=QualityTier.AUTO_VERIFIED,
                provenance=Provenance(origin_type=OriginType.SYNTHETIC, created_by="bench_retrieval"),
            )
        )
    return out


def _eval_queries(engine: HybridMathRetrievalEngine) -> tuple[dict[str, dict], dict[str, dict]]:
    # Curated formula-sensitive + pedagogical queries with explicit hard-negative traps
    query_specs = [
        (
            "Evaluate \\(\\int_0^3 x e^{2x}\\,dx\\)",
            lambda q: "e^{2" in q.stem or "exp(2" in q.stem or "2x}" in q.stem,
            lambda q: "e^{-x}" in q.stem or "e^-" in q.stem,
            Subject.MATHEMATICAL_METHODS,
        ),
        (
            "Evaluate \\(\\int_0^3 x e^{-x}\\,dx\\)",
            lambda q: "e^{-x}" in q.stem or "e^-" in q.stem,
            lambda q: "e^{2" in q.stem or "exp(2" in q.stem,
            Subject.MATHEMATICAL_METHODS,
        ),
        (
            "Conditional binomial probability \\(\\Pr(X \\ge 2 \\mid X \\ge 1)\\)",
            lambda q: "\\mid" in q.stem and "Bi" in q.stem,
            lambda q: "Bi" in q.stem and "\\mid" not in q.stem,
            Subject.MATHEMATICAL_METHODS,
        ),
        (
            "Piecewise continuity \\(\\begin{cases} ax+1 & x<2 \\\\ x^2+b & x \\ge 2 \\end{cases}\\)",
            lambda q: "\\begin{cases}" in q.stem,
            lambda q: "transition matrix" in q.stem.lower(),
            Subject.MATHEMATICAL_METHODS,
        ),
        (
            "Markov transition matrix steady state \\(\\begin{bmatrix} 0.8 & 0.3 \\\\ 0.2 & 0.7 \\end{bmatrix}\\)",
            lambda q: "Transition matrices" == q.topic,
            lambda q: "Reducing balance loans" == q.topic,
            Subject.GENERAL_MATHEMATICS,
        ),
        (
            "Reducing balance loan recurrence relation",
            lambda q: "Reducing balance loans" == q.topic,
            lambda q: "Transition matrices" == q.topic,
            Subject.GENERAL_MATHEMATICS,
        ),
        (
            "Argand diagram complex number modulus argument",
            lambda q: "Complex numbers" == q.topic,
            lambda q: "Differential equations" == q.topic,
            Subject.SPECIALIST_MATHEMATICS,
        ),
        (
            "Solve differential equation dy/dx = kxy",
            lambda q: "Differential equations" == q.topic,
            lambda q: "Complex numbers" == q.topic,
            Subject.SPECIALIST_MATHEMATICS,
        ),
        (
            "GST consumer discount price",
            lambda q: "Financial and consumer mathematics" == q.topic,
            lambda q: "Complex numbers" == q.topic,
            Subject.FOUNDATION_MATHEMATICS,
        ),
        (
            "Cubic polynomial derivative stationary point",
            lambda q: "Calculus: differentiation" == q.topic,
            lambda q: "Calculus: anti-differentiation and integration" == q.topic,
            Subject.MATHEMATICAL_METHODS,
        ),
    ]

    all_q = list(engine._questions.values())
    relevance: list[tuple[set[str], set[str]]] = []
    for _, pos_pred, neg_pred, subj in query_specs:
        rel = {q.source_id for q in all_q if q.subject == subj and pos_pred(q)}
        hard_neg = {q.source_id for q in all_q if neg_pred(q) and q.source_id not in rel}
        relevance.append((rel, hard_neg))

    modes = {
        "BM25-Only": (True, False, False),
        "AST-Only": (False, True, False),
        "Dense-SVD-Only": (False, False, True),
        "BM25+AST": (True, True, False),
        "BM25+Dense": (True, False, True),
        "Hybrid-RRF-MMR": (True, True, True),
    }

    metrics_out: dict[str, dict] = {}
    latency_out: dict[str, dict] = {}
    for name, (b, a, d) in modes.items():
        recalls, precs, mrrs, ndcgs, hn_rejects, lats = [], [], [], [], [], []
        for rep in range(3):
            for (qtext, _, _, subj), (rel_ids, hn_ids) in zip(query_specs, relevance, strict=True):
                if not rel_ids:
                    continue
                t0 = time.perf_counter()
                hits = engine.search(
                    RetrievalQuery(
                        query_text=qtext,
                        subject=subj,
                        top_k=10,
                        enable_bm25=b,
                        enable_ast=a,
                        enable_dense=d,
                    )
                )
                dt = (time.perf_counter() - t0) * 1000.0
                lats.append(dt)
                if rep > 0:
                    continue
                hit_ids = [h.question.source_id for h in hits]
                rel_in_top = [1 if hid in rel_ids else 0 for hid in hit_ids]
                hn_in_top = sum(1 for hid in hit_ids if hid in hn_ids)
                hn_rejects.append(1.0 - (hn_in_top / max(1, len(hit_ids))))
                recalls.append(sum(rel_in_top) / min(10, len(rel_ids)))
                precs.append(sum(rel_in_top) / max(1, len(hit_ids)))
                rr = next((1.0 / (idx + 1) for idx, r in enumerate(rel_in_top) if r), 0.0)
                mrrs.append(rr)
                dcg = sum(r / math.log2(idx + 2) for idx, r in enumerate(rel_in_top))
                idcg = sum(1.0 / math.log2(idx + 2) for idx in range(min(10, len(rel_ids))))
                ndcgs.append(dcg / idcg if idcg > 0 else 0.0)

        lats_s = sorted(lats)
        metrics_out[name] = {
            "recall_at_10": round(statistics.mean(recalls), 4),
            "precision_at_10": round(statistics.mean(precs), 4),
            "mrr": round(statistics.mean(mrrs), 4),
            "ndcg_at_10": round(statistics.mean(ndcgs), 4),
            "hard_neg_rejection_rate": round(statistics.mean(hn_rejects), 4),
        }
        latency_out[name] = {
            "p50_ms": round(statistics.median(lats_s), 2),
            "p95_ms": round(lats_s[max(0, int(0.95 * len(lats_s)) - 1)], 2),
            "p99_ms": round(lats_s[max(0, int(0.99 * len(lats_s)) - 1)], 2),
        }
    return metrics_out, latency_out


def _bench_scale(target_size: int, real_qs: list[CanonicalQuestion]) -> dict:
    rng = random.Random(42)
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/ret_{target_size}.db")
        need_syn = max(0, target_size - len(real_qs))
        pool = list(real_qs) + _make_synthetic_pool(0, need_syn, rng=rng)
        # Ensure formula-sensitive synthetic seeds exist even when real_qs fills most of 10k
        if len(real_qs) >= target_size - 200:
            pool = real_qs[: target_size - 300] + _make_synthetic_pool(0, 300, rng=rng)
        for i in range(0, len(pool), 2500):
            repo.upsert_questions(pool[i : i + 2500])

        # Filter latency benchmark
        filter_lats = []
        for _ in range(30):
            t0 = time.perf_counter()
            repo.query_questions(subject=Subject.MATHEMATICAL_METHODS, min_marks=1, max_marks=5, limit=50)
            filter_lats.append((time.perf_counter() - t0) * 1000.0)
        filter_lats.sort()

        engine = HybridMathRetrievalEngine(repo)
        n_indexed = engine.rebuild_index()
        metrics, latency = _eval_queries(engine)
        return {
            "target_size": target_size,
            "real_dev_val_questions": min(len(real_qs), len(pool)),
            "synthetic_benchmark_questions": sum(1 for q in pool if q.split_set == DatasetSplit.SYNTHETIC_BENCHMARK),
            "indexed_count": n_indexed,
            "index_build_ms": engine.last_build_ms,
            "sql_filter_p95_ms": round(filter_lats[max(0, int(0.95 * len(filter_lats)) - 1)], 2),
            "retrieval_quality": metrics,
            "retrieval_latency": latency,
        }


def main() -> None:
    real_qs = _load_real_dev_val()
    print(f"Loaded {len(real_qs)} real Dev+Val questions", flush=True)
    res_10k = _bench_scale(10_000, real_qs)
    print("10k done", flush=True)
    res_100k = _bench_scale(100_000, real_qs)
    print(json.dumps({"scale_10k": res_10k, "scale_100k": res_100k}, indent=2), flush=True)


if __name__ == "__main__":
    main()

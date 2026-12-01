"""Phase IV Next-Generation Mathematical Knowledge Retrieval Ablation & Scale Benchmark:
1. Observed Real Dev+Val Corpus (8,610 Qs, 0% synthetic) Cross-Topic & Strategy Retrieval
2. 25,000-Item 50-Template Hard Confounder Ablation (comparing BM25-Legacy, BM25-Core, Dense-SVD, Phase3-Static-Hybrid, Phase4-Adaptive-MathIR)
3. 100,000-Item Scale Online Latency & Accuracy Verification (Target P95 <= 200ms)
"""

from __future__ import annotations

import json
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench_phase3_independent_audit import _load_real_dev_val, _make_50_template_confounder_pool

from mie.data.schemas import CanonicalQuestion, Subject
from mie.data.storage import SQLiteQuestionRepository
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery


def _ablation_modes() -> dict[str, dict]:
    return {
        "BM25-Legacy": dict(enable_bm25=True, enable_ast=False, enable_dense=False, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False),
        "BM25-CoreCoverage": dict(enable_bm25=True, enable_ast=False, enable_dense=False, enable_core_coverage=True, enable_kg_expansion=False, enable_adaptive_routing=False),
        "MathIR-Structural-Only": dict(enable_bm25=False, enable_ast=True, enable_dense=False, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=True),
        "Dense-SVD-Only": dict(enable_bm25=False, enable_ast=False, enable_dense=True, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False),
        "Phase3-Static-Hybrid": dict(enable_bm25=True, enable_ast=True, enable_dense=True, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False),
        "Phase4-Adaptive-MathIR": dict(enable_bm25=True, enable_ast=True, enable_dense=True, enable_core_coverage=True, enable_kg_expansion=True, enable_adaptive_routing=True),
    }


def run_real_corpus_retrieval_ablation(real_qs: list[CanonicalQuestion]) -> dict:
    """Measure retrieval strictly on 8,610 real Dev+Val questions (0% synthetic) across topics & publishers."""
    if not real_qs:
        return {"skipped": True}
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/real8610.db")
        for i in range(0, len(real_qs), 2500):
            repo.upsert_questions(real_qs[i : i + 2500])
        engine = HybridMathRetrievalEngine(repo)
        n_idx = engine.rebuild_index()

        queries = [
            (Subject.MATHEMATICAL_METHODS, "derivative polynomial tangent stationary point", "Calculus: differentiation"),
            (Subject.MATHEMATICAL_METHODS, "chain rule exponential differentiate gradient", "Calculus: differentiation"),
            (Subject.MATHEMATICAL_METHODS, "definite integral area bounded curve antiderivative", "Calculus: anti-differentiation and integration"),
            (Subject.MATHEMATICAL_METHODS, "binomial discrete random variable probability", "Probability: discrete random variables"),
            (Subject.MATHEMATICAL_METHODS, "continuous probability density function normal mean", "Probability: continuous random variables"),
            (Subject.MATHEMATICAL_METHODS, "maximal domain inverse logarithmic function", "Functions, relations and graphs"),
            (Subject.GENERAL_MATHEMATICS, "transition matrix steady state markov", "Transition matrices"),
            (Subject.GENERAL_MATHEMATICS, "reducing balance loan annuity recurrence interest", "Reducing balance loans"),
            (Subject.SPECIALIST_MATHEMATICS, "complex number argand modulus argument", "Complex numbers"),
            (Subject.SPECIALIST_MATHEMATICS, "differential equation dy/dx solve initial", "Differential equations"),
        ]
        results = {}
        for mode_name, kwargs in _ablation_modes().items():
            precs, lats = [], []
            for subj, qtxt, exp_topic in queries:
                t0 = time.perf_counter()
                hits = engine.search(RetrievalQuery(query_text=qtxt, subject=subj, top_k=10, **kwargs))
                lats.append((time.perf_counter() - t0) * 1000.0)
                if hits:
                    precs.append(sum(1 for h in hits if h.question.topic == exp_topic) / len(hits))
                else:
                    precs.append(0.0)
            lats.sort()
            results[mode_name] = {
                "topic_precision_at_10": round(statistics.mean(precs), 4),
                "p50_ms": round(statistics.median(lats), 2),
                "p95_ms": round(lats[max(0, int(0.95 * len(lats)) - 1)], 2),
            }
        return {
            "corpus_scope": "Observed Real Dev+Val Corpus (0% Synthetic)",
            "indexed_questions": n_idx,
            "build_ms": engine.last_build_ms,
            "modes": results,
        }


def run_confounder_scale_ablation(real_qs: list[CanonicalQuestion], target_size: int) -> dict:
    """Measure Recall@10, Hard-Negative Rejection, MRR & Latency on 50-template confounders + real Dev+Val."""
    rng = random.Random(101)
    need_syn = max(0, target_size - len(real_qs))
    pool = list(real_qs) + _make_50_template_confounder_pool(need_syn, rng=rng)
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/conf_{target_size}.db")
        for i in range(0, len(pool), 4000):
            repo.upsert_questions(pool[i : i + 4000])
        engine = HybridMathRetrievalEngine(repo)
        n_idx = engine.rebuild_index()

        query_specs = [
            ("Evaluate \\(\\int_0^3 x e^{2x}\\,dx\\)", lambda q: "e^{2" in q.stem or "2x}" in q.stem, lambda q: "e^{-x}" in q.stem, Subject.MATHEMATICAL_METHODS),
            ("Evaluate \\(\\int_0^3 x e^{-x}\\,dx\\)", lambda q: "e^{-x}" in q.stem and "\\int" in q.stem, lambda q: "e^{2" in q.stem or ("Differentiate" in q.stem and "e^{-x}" in q.stem), Subject.MATHEMATICAL_METHODS),
            ("Conditional binomial probability \\(\\Pr(X \\ge 2 \\mid X \\ge 1)\\)", lambda q: "\\mid" in q.stem and "Bi" in q.stem, lambda q: "Bi" in q.stem and "\\mid" not in q.stem, Subject.MATHEMATICAL_METHODS),
            ("Piecewise continuity \\(\\begin{cases} ax+1 & x<2 \\\\ x^2+b & x \\ge 2 \\end{cases}\\)", lambda q: "\\begin{cases}" in q.stem, lambda q: "Transition matrices" == q.topic, Subject.MATHEMATICAL_METHODS),
            ("Markov transition matrix steady state \\(\\begin{bmatrix} 0.8 & 0.3 \\\\ 0.2 & 0.7 \\end{bmatrix}\\)", lambda q: "Transition matrices" == q.topic and "0.8" in q.stem, lambda q: "Reducing balance loans" == q.topic, Subject.GENERAL_MATHEMATICS),
            ("Reducing balance loan recurrence relation", lambda q: "Reducing balance loans" == q.topic and "recurrence" in q.stem, lambda q: "Transition matrices" == q.topic, Subject.GENERAL_MATHEMATICS),
            ("Argand diagram complex number modulus argument", lambda q: "Complex numbers" == q.topic and "Argand" in q.stem, lambda q: "Differential equations" == q.topic, Subject.SPECIALIST_MATHEMATICS),
            ("Solve differential equation dy/dx = kxy", lambda q: "Differential equations" == q.topic and "xy" in q.stem, lambda q: "Euler" in q.stem or "Complex numbers" == q.topic, Subject.SPECIALIST_MATHEMATICS),
            ("GST consumer discount price", lambda q: "Financial and consumer mathematics" == q.topic and "GST" in q.stem, lambda q: "cereal" in q.stem or "withholding" in q.stem, Subject.FOUNDATION_MATHEMATICS),
            ("Cubic polynomial derivative stationary point", lambda q: "Calculus: differentiation" == q.topic and "stationary" in q.stem, lambda q: "area bounded" in q.stem.lower(), Subject.MATHEMATICAL_METHODS),
        ]

        all_q = list(engine._questions.values())
        relevance = []
        for _, pos_pred, neg_pred, subj in query_specs:
            rel = {q.source_id for q in all_q if q.subject == subj and pos_pred(q)}
            hn = {q.source_id for q in all_q if neg_pred(q) and q.source_id not in rel}
            relevance.append((rel, hn))

        modes_to_run = _ablation_modes() if target_size <= 30_000 else {"BM25-Legacy": _ablation_modes()["BM25-Legacy"], "Phase4-Adaptive-MathIR": _ablation_modes()["Phase4-Adaptive-MathIR"]}
        out_modes = {}
        for mode_name, kwargs in modes_to_run.items():
            recalls, hn_rejects, mrrs, lats = [], [], [], []
            for rep in range(3 if target_size >= 90_000 else 2):
                for (qtxt, _, _, subj), (rel_ids, hn_ids) in zip(query_specs, relevance, strict=True):
                    t0 = time.perf_counter()
                    hits = engine.search(RetrievalQuery(query_text=qtxt, subject=subj, top_k=10, **kwargs))
                    lats.append((time.perf_counter() - t0) * 1000.0)
                    if rep > 0:
                        continue
                    hids = [h.question.source_id for h in hits]
                    recalls.append(sum(1 for hid in hids if hid in rel_ids) / max(1, min(10, len(rel_ids))))
                    hn_rejects.append(1.0 - (sum(1 for hid in hids if hid in hn_ids) / max(1, len(hids))))
                    mrrs.append(next((1.0 / (idx + 1) for idx, hid in enumerate(hids) if hid in rel_ids), 0.0))
            lats.sort()
            out_modes[mode_name] = {
                "recall_at_10": round(statistics.mean(recalls), 4),
                "hard_neg_rejection_rate": round(statistics.mean(hn_rejects), 4),
                "mrr": round(statistics.mean(mrrs), 4),
                "p50_ms": round(statistics.median(lats), 2),
                "p95_ms": round(lats[max(0, int(0.95 * len(lats)) - 1)], 2),
                "p99_ms": round(lats[max(0, int(0.99 * len(lats)) - 1)], 2),
            }
        return {
            "corpus_size": n_idx,
            "real_questions": min(len(real_qs), len(pool)),
            "synthetic_confounder_templates": 50,
            "build_ms": engine.last_build_ms,
            "modes": out_modes,
        }


def main() -> None:
    real_qs = _load_real_dev_val()
    out = {
        "real_8610_ablation": run_real_corpus_retrieval_ablation(real_qs),
        "confounder_25k_ablation": run_confounder_scale_ablation(real_qs, 25_000),
        "scale_100k_online_latency": run_confounder_scale_ablation(real_qs, 100_000),
    }
    print(json.dumps(out, indent=2), flush=True)


if __name__ == "__main__":
    main()

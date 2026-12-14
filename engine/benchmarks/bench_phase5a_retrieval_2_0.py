"""Phase V-A Mathematical Relevance Intelligence 2.0 (MRI 2.0) End-to-End Ablation & Generalization Suite.

Evaluates 4 strictly separated scopes:
  1. Frozen 64-Query Held-Out Dev Paper Benchmark (171 papers, ~3,037 questions) — full 8-mode ablation
  2. Frozen 6-Query Closed-Pool Judged Benchmark (18 questions) — structural tie-break verification
  3. Brand-New 128-Query Independent Dev Benchmark (disjoint 309 Dev papers, 0 paper overlap with 64-query slice)
     [Explicitly labeled: provisional_internal_developer_judgment — NOT external teacher gold standard]
  4. Aggregate-Only Validation Split (`val`) Isolation & Health Check (zero per-query inspection/tuning)
"""

from __future__ import annotations

import collections
import ctypes
import ctypes.wintypes
import json
import math
import re
import runpy
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

from mie.data.dedupe import canonical_text_for_question, is_substantive_for_identity
from mie.data.schemas import DatasetSplit, Subject
from mie.data.storage import SQLiteQuestionRepository
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery, RetrievalUsageContext
from mie.retrieval.math_features import classify_query_intent

ROOT = Path(__file__).resolve().parents[2]
DB_V4_PATH = ROOT / "tmp-bench" / "p4b_r45_v4.db"
JUDGED_LABELS_PATH = ROOT / "tmp-bench" / "phase4d_checkpoints" / "judged_rank_labels.json"


def _rss_mb() -> float:
    """Read current process WorkingSetSize in MiB via Win32 psapi (zero external dependencies)."""
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.wintypes.DWORD),
                ("PageFaultCount", ctypes.wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        get_proc = ctypes.windll.kernel32.GetCurrentProcess
        get_proc.argtypes = []
        get_proc.restype = ctypes.c_void_p
        handle = get_proc()
        fn = getattr(ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None) or getattr(
            ctypes.windll.psapi, "GetProcessMemoryInfo", None
        )
        if fn:
            fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.wintypes.DWORD]
            fn.restype = ctypes.wintypes.BOOL
            if fn(handle, ctypes.byref(counters), counters.cb):
                return round(counters.WorkingSetSize / (1024.0 * 1024.0), 2)
    except Exception:
        pass
    return 0.0


def _pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((len(s) - 1) * q))))
    return round(s[idx], 2)


def _evaluate_query_suite(
    engine: HybridMathRetrievalEngine,
    eval_queries: list[tuple[str, str, Subject, set[str]]],
    modes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    mode_results: dict[str, Any] = {}
    for mname, kw in modes.items():
        std_r1, std_r3, std_r5, std_r10, std_r60 = [], [], [], [], []
        capped_r10, pool_std_recall, pool_top10_oracle, ceilings = [], [], [], []
        ndcgs, mrrs, paper_divs, hash_divs, lats = [], [], [], [], []
        fam_std_r10: dict[str, list[float]] = collections.defaultdict(list)
        fam_cap_r10: dict[str, list[float]] = collections.defaultdict(list)

        for fname, qtxt, subj, rel_ids in eval_queries:
            if not rel_ids:
                continue
            stage1_pool: list[str] = []
            t0 = time.perf_counter()
            hits10 = engine.search(
                RetrievalQuery(
                    query_text=qtxt,
                    subject=subj,
                    usage_context=RetrievalUsageContext.CURATED_SEARCH,
                    splits=[DatasetSplit.DEV],
                    include_dev_diagnostic=True,
                    top_k=10,
                    **kw,
                ),
                stage1_pool_ids=stage1_pool,
            )
            lats.append((time.perf_counter() - t0) * 1000.0)
            hits60 = engine.search(
                RetrievalQuery(
                    query_text=qtxt,
                    subject=subj,
                    usage_context=RetrievalUsageContext.CURATED_SEARCH,
                    splits=[DatasetSplit.DEV],
                    include_dev_diagnostic=True,
                    top_k=60,
                    **kw,
                )
            )
            hids = [h.question.source_id for h in hits10]
            hids60 = [h.question.source_id for h in hits60]
            n_rel = len(rel_ids)
            denom10 = min(10, n_rel)

            std_r1.append(len(set(hids[:1]) & rel_ids) / n_rel)
            std_r3.append(len(set(hids[:3]) & rel_ids) / n_rel)
            std_r5.append(len(set(hids[:5]) & rel_ids) / n_rel)
            sr10 = len(set(hids[:10]) & rel_ids) / n_rel
            std_r10.append(sr10)
            std_r60.append(len(set(hids60) & rel_ids) / n_rel)

            rel_vec = [1 if hid in rel_ids else 0 for hid in hids]
            cr10 = sum(rel_vec) / denom10
            capped_r10.append(cr10)
            ceilings.append(denom10 / n_rel)

            fam_std_r10[fname].append(sr10)
            fam_cap_r10[fname].append(cr10)

            pool_hits = set(stage1_pool) & rel_ids
            distinct_pool_rel = {engine._questions[sid].content_hash or sid for sid in pool_hits if sid in engine._questions}
            pool_std_recall.append(len(pool_hits) / n_rel)
            pool_top10_oracle.append(min(10, len(distinct_pool_rel)) / n_rel)

            dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rel_vec))
            idcg = sum(1.0 / math.log2(i + 2) for i in range(denom10))
            ndcgs.append(dcg / max(1e-9, idcg))
            mrrs.append(next((1.0 / (i + 1) for i, r in enumerate(rel_vec) if r), 0.0))

            unique_papers = {h.question.provenance.paper_id for h in hits10 if h.question.provenance.paper_id}
            unique_hashes = {h.question.content_hash for h in hits10 if h.question.content_hash}
            paper_divs.append(len(unique_papers) / max(1, len(hits10)))
            hash_divs.append(len(unique_hashes) / max(1, len(hits10)))

        mean_ceil = statistics.mean(ceilings)
        mean_oracle = statistics.mean(pool_top10_oracle)
        mean_sr10 = statistics.mean(std_r10)
        mode_results[mname] = {
            "standard_recall_at_1": round(statistics.mean(std_r1), 4),
            "standard_recall_at_3": round(statistics.mean(std_r3), 4),
            "standard_recall_at_5": round(statistics.mean(std_r5), 4),
            "standard_recall_at_10": round(mean_sr10, 4),
            "standard_recall_at_60": round(statistics.mean(std_r60), 4),
            "capped_recall_at_10": round(statistics.mean(capped_r10), 4),
            "candidate_pool_standard_recall": round(statistics.mean(pool_std_recall), 4),
            "top10_ceiling_within_pool": round(mean_oracle, 4),
            "theoretical_top10_ceiling": round(mean_ceil, 4),
            "fraction_of_theoretical_ceiling": round(mean_sr10 / max(1e-9, mean_ceil), 4),
            "loss_from_pool": round(mean_ceil - mean_oracle, 4),
            "loss_from_ranking": round(mean_oracle - mean_sr10, 4),
            "ndcg_at_10": round(statistics.mean(ndcgs), 4),
            "mrr": round(statistics.mean(mrrs), 4),
            "paper_diversity_at_10": round(statistics.mean(paper_divs), 4),
            "content_diversity_at_10": round(statistics.mean(hash_divs), 4),
            "p50_ms": _pct(lats, 0.50),
            "p95_ms": _pct(lats, 0.95),
            "p99_ms": _pct(lats, 0.99),
            "per_family_standard_recall_at_10": {k: round(statistics.mean(v), 4) for k, v in fam_std_r10.items()},
            "per_family_capped_recall_at_10": {k: round(statistics.mean(v), 4) for k, v in fam_cap_r10.items()},
        }
    return mode_results


def _build_ablation_modes() -> dict[str, dict[str, Any]]:
    return {
        "1_BM25_Only": dict(
            enable_bm25=True, enable_ast=False, enable_dense=False,
            enable_core_coverage=False, enable_kg_expansion=False,
            enable_adaptive_routing=False, enable_math_reranker=False,
            enable_concept_bridge=False, enable_subexpr_skeleton=False, enable_operation_intent=False,
            enable_mmr=False, diversity_lambda=1.0,
        ),
        "2_Dense_SVD_Only": dict(
            enable_bm25=False, enable_ast=False, enable_dense=True,
            enable_core_coverage=False, enable_kg_expansion=False,
            enable_adaptive_routing=False, enable_math_reranker=False,
            enable_concept_bridge=False, enable_subexpr_skeleton=False, enable_operation_intent=False,
            enable_mmr=False, diversity_lambda=1.0,
        ),
        "3_Typed_MathIR_Only": dict(
            enable_bm25=False, enable_ast=True, enable_dense=False,
            enable_core_coverage=True, enable_kg_expansion=False,
            enable_adaptive_routing=True, enable_math_reranker=False,
            enable_concept_bridge=True, enable_subexpr_skeleton=True, enable_operation_intent=True,
            enable_mmr=False, diversity_lambda=1.0,
        ),
        "4_Hybrid_Stage1_NoRerank": dict(
            enable_bm25=True, enable_ast=True, enable_dense=True,
            enable_core_coverage=True, enable_kg_expansion=True,
            enable_adaptive_routing=True, enable_math_reranker=False,
            enable_concept_bridge=False, enable_subexpr_skeleton=False, enable_operation_intent=False,
            enable_mmr=False, diversity_lambda=1.0,
        ),
        "5_MRI2_BaseReranker_Pool120": dict(
            enable_bm25=True, enable_ast=True, enable_dense=True,
            enable_core_coverage=True, enable_kg_expansion=True,
            enable_adaptive_routing=True, enable_math_reranker=True,
            enable_concept_bridge=False, enable_subexpr_skeleton=False, enable_operation_intent=False,
            rerank_pool=120, enable_mmr=False, diversity_lambda=1.0,
        ),
        "6_MRI2_Plus_SubExprSkeleton": dict(
            enable_bm25=True, enable_ast=True, enable_dense=True,
            enable_core_coverage=True, enable_kg_expansion=True,
            enable_adaptive_routing=True, enable_math_reranker=True,
            enable_concept_bridge=False, enable_subexpr_skeleton=True, enable_operation_intent=False,
            rerank_pool=120, enable_mmr=False, diversity_lambda=1.0,
        ),
        "7_MRI2_Plus_ConceptHierarchy": dict(
            enable_bm25=True, enable_ast=True, enable_dense=True,
            enable_core_coverage=True, enable_kg_expansion=True,
            enable_adaptive_routing=True, enable_math_reranker=True,
            enable_concept_bridge=True, enable_subexpr_skeleton=True, enable_operation_intent=False,
            rerank_pool=120, enable_mmr=False, diversity_lambda=1.0,
        ),
        "8_MRI2_Full_NoMMR": dict(
            enable_bm25=True, enable_ast=True, enable_dense=True,
            enable_core_coverage=True, enable_kg_expansion=True,
            enable_adaptive_routing=True, enable_math_reranker=True,
            enable_concept_bridge=True, enable_subexpr_skeleton=True, enable_operation_intent=True,
            rerank_pool=120, enable_mmr=False, diversity_lambda=1.0,
        ),
        "9_MRI2_Full_WithMMR": dict(
            enable_bm25=True, enable_ast=True, enable_dense=True,
            enable_core_coverage=True, enable_kg_expansion=True,
            enable_adaptive_routing=True, enable_math_reranker=True,
            enable_concept_bridge=True, enable_subexpr_skeleton=True, enable_operation_intent=True,
            rerank_pool=120, enable_mmr=True, diversity_lambda=0.80,
        ),
    }


def _build_independent_128_dev_families() -> list[tuple[str, Subject, list[str], Any]]:
    """16 specific mathematical sub-problem families x 8 queries = 128 queries on disjoint Dev papers."""
    def _txt(q) -> str:
        return canonical_text_for_question(q).lower()

    return [
        (
            "ind_tangent_exp_log",
            Subject.MATHEMATICAL_METHODS,
            [
                r"find the equation of the tangent to exponential or logarithmic curve \(e^x\) or \(\log_e\)",
                r"tangent line to the graph of \(y = e^{kx}\) or \(\ln(x)\) at a point",
                r"determine the equation of the tangent to the logarithmic curve \(\log_e\)",
                r"gradient and equation of tangent to exponential function \(e^{-x}\)",
                r"instantaneous rate of change tangent equation to \(f(x) = \log_e(x)\)",
                r"equation of the tangent line to \(y = a e^{bx}\) at its intercept",
                r"line tangent to natural logarithm or exponential graph",
                r"show that the equation of the tangent to the exponential curve is",
            ],
            lambda q: "equation of the tangent" in _txt(q) and bool(re.search(r"\\log|\\ln|e\^", canonical_text_for_question(q))),
        ),
        (
            "ind_normal_line_eq",
            Subject.MATHEMATICAL_METHODS,
            [
                r"find the equation of the normal to the curve at a specified point",
                r"normal line perpendicular to the tangent of \(y = f(x)\)",
                r"determine the equation of the normal to the graph at \(x = a\)",
                r"coordinates where the normal to the curve intersects the axis",
                r"gradient \(-\frac{1}{f'(a)}\) and equation of the normal to the graph",
                r"equation of the normal to cubic or quadratic polynomial curve",
                r"show that the equation of the normal to \(f\) is given by",
                r"find the normal to the graph at the point \((1, f(1))\)",
            ],
            lambda q: "equation of the normal" in _txt(q),
        ),
        (
            "ind_avg_rate_secant",
            Subject.MATHEMATICAL_METHODS,
            [
                r"average rate of change of the function over the interval \([0, 2]\)",
                r"compute the secant slope of \(f(x)\) between two endpoints",
                r"find the average rate of change from \(t = 0\) to \(t = 5\)",
                r"gradient of the chord joining two points on the graph \(\frac{f(b)-f(a)}{b-a}\)",
                r"calculate the average rate of change over a specified domain interval",
                r"secant line gradient across the interval \([1, 4]\)",
                r"average rate of change of \(f\) with respect to \(x\)",
                r"difference quotient average rate of change on \([a, b]\)",
            ],
            lambda q: "average rate of change" in q.stem.lower(),
        ),
        (
            "ind_inverse_log_exp",
            Subject.MATHEMATICAL_METHODS,
            [
                r"find the rule and domain of the inverse function \(f^{-1}\) for logarithmic rule",
                r"inverse function \(f^{-1}: D \to \mathbb{R}\) of \(\log_e\) or exponential",
                r"determine \(f^{-1}(x)\) and state the domain of \(f^{-1}\) for \(\log_e\)",
                r"express the inverse rule \(f^{-1}(x)\) of an exponential function",
                r"domain of inverse function \(f^{-1}\) where \(f(x) = \log_e(x - a)\)",
                r"one-to-one logarithmic function rule and maximal domain of \(f^{-1}\)",
                r"solve \(f(x) = f^{-1}(x)\) for exponential and logarithmic inverse pair",
                r"find inverse mapping \(f^{-1}\) of natural log function",
            ],
            lambda q: "f^{-1}" in q.stem and (r"\log" in q.stem or r"\ln" in q.stem) and "domain" in _txt(q),
        ),
        (
            "ind_trapezoidal_quad",
            Subject.MATHEMATICAL_METHODS,
            [
                r"trapezium rule approximation to a definite integral",
                r"estimate area under the curve using strips with sloping upper edges",
                r"trapezoidal rule with two or four subintervals of equal width",
                r"approximate \(\int_a^b f(x)\,dx\) using trapeziums",
                r"numerical integration using straight-line segments between curve points",
                r"overestimate or underestimate using the trapezoidal rule",
                r"find approximate value of the definite integral by trapezium rule",
                r"trapezoidal estimate of bounded area from function values",
            ],
            lambda q: bool(re.search(r"trapezoid|trapezium", q.stem.lower())),
        ),
        (
            "ind_newton_method",
            Subject.MATHEMATICAL_METHODS,
            [
                r"Newton's method iteration \(x_{n+1} = x_n - \frac{f(x_n)}{f'(x_n)}\)",
                r"compute a specified Newton iterate \(x_1\) or \(x_2\) from \(x_0\)",
                r"analyse pseudocode implementing Newton's root-finding method",
                r"approximate x-intercept root using Newton's method starting value",
                r"when Newton's method fails due to zero tangent gradient",
                r"iterative root approximation \(x_1 = x_0 - f(x_0)/f'(x_0)\)",
                r"while loop algorithm for Newton's method root update",
                r"successive approximations to the solution of \(f(x)=0\) by Newton's method",
            ],
            lambda q: "newton's method" in _txt(q) or "newton’s method" in _txt(q),
        ),
        (
            "ind_ci_proportion",
            Subject.MATHEMATICAL_METHODS,
            [
                r"approximate 95% confidence interval for the population proportion",
                r"construct an interval estimate for a population proportion from sample data",
                r"sample proportion \(\hat{p}\) and margin of error \(1.96\sqrt{\frac{\hat{p}(1-\hat{p})}{n}}\)",
                r"determine sample size \(n\) from a given 95% confidence interval",
                r"interpret repeated sampling meaning of 95% confidence intervals",
                r"find 95% confidence interval from observed successes in random sample",
                r"width or margin of error of an approximate confidence interval",
                r"population proportion interval estimate at 95% confidence level",
            ],
            lambda q: "confidence interval" in q.stem.lower() and "proportion" in _txt(q),
        ),
        (
            "ind_normal_z_quantile",
            Subject.MATHEMATICAL_METHODS,
            [
                r"normally distributed random variable \(X \sim \mathrm{N}(\mu, \sigma^2)\) standard normal \(Z\)",
                r"standard normal distribution z-score mean \(\mu\) and standard deviation \(\sigma\)",
                r"find mean \(\mu\) and standard deviation \(\sigma\) of normally distributed variable",
                r"normal distribution quantile given \(\Pr(X > k)\) and standard deviation",
                r"normal random variable standardised using \(Z = \frac{X-\mu}{\sigma}\)",
                r"normally distributed weights or times find \(\mu\) and \(\sigma\)",
                r"standard normal variable \(\mathrm{N}(0, 1)\) and normally distributed \(X\)",
                r"inverse normal calculation for unknown mean and standard deviation",
            ],
            lambda q: "normally distributed" in q.stem.lower() and "standard deviation" in q.stem.lower() and (r"\mu" in q.stem or r"\sigma" in q.stem or "mean" in q.stem.lower()),
        ),
        (
            "ind_piecewise_pdf",
            Subject.MATHEMATICAL_METHODS,
            [
                r"continuous random variable piecewise probability density function \(\begin{cases}\)",
                r"find constant \(k\) so hybrid \(\begin{cases}\) rule is a probability density function",
                r"expected value and median of a piecewise probability density function",
                r"continuous probability density function defined via \(\begin{cases} ... 0 & \text{elsewhere} \end{cases}\)",
                r"median \(m\) satisfying \(\int f(x)\,dx = 0.5\) for hybrid probability density function",
                r"variance from a piecewise continuous probability density function",
                r"evaluate \(\Pr(X > a)\) for piecewise probability density function",
                r"hybrid PDF normalization \(\int_{-\infty}^{\infty} f(x)\,dx = 1\)",
            ],
            lambda q: "probability density function" in q.stem.lower() and r"\begin{cases}" in q.stem,
        ),
        (
            "ind_binomial_mean_var",
            Subject.MATHEMATICAL_METHODS,
            [
                r"binomial random variable \(X \sim \mathrm{Bi}(n, p)\) mean and variance",
                r"binomial distribution \(\mathrm{Bi}(n, p)\) expected value \(np\) and standard deviation",
                r"find parameters \(n\) and \(p\) of binomial distribution \(\mathrm{Bi}(n, p)\) from mean and variance",
                r"variance \(np(1-p)\) of a binomial random variable \(X \sim \mathrm{Bi}(n, p)\)",
                r"binomial distribution \(\mathrm{Bi}\) probability and standard deviation",
                r"expected value and variance of binomial random variable \(\mathrm{Bi}(n, p)\)",
                r"solve for \(n\) and \(p\) given mean and variance of \(X \sim \mathrm{Bi}(n, p)\)",
                r"binomial random variable \(X \sim \mathrm{Bi}\) mean \(E(X)\) and \(\mathrm{Var}(X)\)",
            ],
            lambda q: (r"\mathrm{bi}" in q.stem.lower() or "bi(" in q.stem.lower()) and ("variance" in _txt(q) or "standard deviation" in _txt(q)),
        ),
        (
            "ind_composite_domain",
            Subject.MATHEMATICAL_METHODS,
            [
                r"composite function \(f(g(x))\) maximal domain and rule",
                r"condition for the composite function \(f(g(x))\) to be defined",
                r"find rule and domain of \(f(g(x))\) when range of \(g\) is subset of domain of \(f\)",
                r"restrict domain so composite function \(f(g(x))\) exists",
                r"maximal domain of functional composition \(f(g(x))\)",
                r"range and domain of composite function \(f(g(x))\)",
                r"determine whether composite \(f(g(x))\) is defined over domain",
                r"rule of composite function \(f(g(x))\) for given functions \(f\) and \(g\)",
            ],
            lambda q: bool(re.search(r"f\s*\(\s*g\s*\(\s*x\s*\)\s*\)", q.stem.lower())) and "domain" in _txt(q),
        ),
        (
            "ind_sm_vector_resolute",
            Subject.SPECIALIST_MATHEMATICS,
            [
                r"vector resolute of \(\underset{\sim}{\mathrm{a}}\) in the direction of \(\underset{\sim}{\mathrm{b}}\)",
                r"scalar resolute and vector resolute using dot product",
                r"find vector resolute parallel and perpendicular to \(\underset{\sim}{\mathrm{u}}\)",
                r"decompose vector into vector resolute parallel to \(\underset{\sim}{\mathrm{i}} + \underset{\sim}{\mathrm{j}}\)",
                r"scalar resolute of one vector in the direction of another vector",
                r"projection vector resolute in three dimensions \(\underset{\sim}{\mathrm{i}}, \underset{\sim}{\mathrm{j}}, \underset{\sim}{\mathrm{k}}\)",
                r"calculate the vector resolute of \(\underset{\sim}{\mathrm{p}}\) parallel to \(\underset{\sim}{\mathrm{q}}\)",
                r"dot product and vector resolute component perpendicular",
            ],
            lambda q: "resolute" in _txt(q),
        ),
        (
            "ind_sm_kinematics_vec",
            Subject.SPECIALIST_MATHEMATICS,
            [
                r"position vector \(\underset{\sim}{\mathrm{r}}(t)\), velocity \(\dot{\underset{\sim}{\mathrm{r}}}(t)\) and speed of particle",
                r"particle moves with position vector \(\underset{\sim}{\mathrm{r}}(t)\) minimum speed",
                r"Cartesian equation of path and velocity vector of moving particle",
                r"kinematics position vector \(\underset{\sim}{\mathrm{i}}\) and \(\underset{\sim}{\mathrm{j}}\) velocity and acceleration",
                r"time when velocity and acceleration vectors of particle are perpendicular",
                r"integrate acceleration vector to find velocity and position vector \(\underset{\sim}{\mathrm{r}}(t)\)",
                r"parametric position vector \(\underset{\sim}{\mathrm{r}}(t)\) speed and distance travelled",
                r"collision or intersection of two particles with position vectors",
            ],
            lambda q: "particle" in q.stem.lower() and "velocity" in _txt(q) and (r"\underset{\sim}" in q.stem or r"\mathbf{i}" in q.stem),
        ),
        (
            "ind_sm_euler_slope",
            Subject.SPECIALIST_MATHEMATICS,
            [
                r"Euler's method with step size \(h\) to approximate solution of differential equation",
                r"direction slope field for first-order differential equation \(\frac{dy}{dx}\)",
                r"apply two steps of Euler's method from initial condition \((x_0, y_0)\)",
                r"match differential equation to its slope field diagram",
                r"numerical approximation \(y_{n+1} = y_n + h f(x_n, y_n)\) Euler step",
                r"isoclines and zero-slope points on a slope field",
                r"compare Euler's method approximation with exact ODE solution",
                r"step size 0.1 Euler approximation for \(y(x)\)",
            ],
            lambda q: "euler" in _txt(q) or "slope field" in _txt(q) or "direction field" in _txt(q),
        ),
        (
            "ind_sm_argand_locus",
            Subject.SPECIALIST_MATHEMATICS,
            [
                r"locus of complex numbers \(|z - z_1| = r\) circle on an Argand diagram",
                r"ray and circle intersection in the complex Argand plane",
                r"sketch subset of \(\mathbb{C}\) on an Argand diagram defined by modulus or \(\operatorname{Arg}\)",
                r"complex roots equally spaced on a circle in the Argand diagram",
                r"Cartesian equation of locus \(|z - a| = |z - b|\) on Argand diagram",
                r"minimum or maximum modulus \(|z|\) for points on circle in Argand plane",
                r"region in Argand diagram satisfying modulus and argument inequalities",
                r"Argand diagram circle radius and centre for complex relation",
            ],
            lambda q: "argand" in q.stem.lower() and ("circle" in _txt(q) or "ray" in _txt(q) or "|" in q.stem),
        ),
        (
            "ind_gm_finance_loan",
            Subject.GENERAL_MATHEMATICS,
            [
                r"reducing balance loan recurrence relation \(V_{n+1} = R V_n - d\)",
                r"amortisation monthly repayment interest charged and principal reduction",
                r"perpetuity or annuity investment recurrence model",
                r"balance of loan after n payments compound interest reducing balance",
                r"final payment adjustment to pay out a reducing balance loan",
                r"effective vs nominal annual interest rate on a compound loan",
                r"financial recurrence relation \(V_0\) and \(V_{n+1}\) reducing balance",
                r"interest-only loan vs reducing balance repayment schedule",
            ],
            lambda q: "reducing balance" in q.stem.lower() or "perpetuity" in q.stem.lower() or "annuity" in q.stem.lower(),
        ),
    ]


def run_phase5a_retrieval_suite() -> dict[str, Any]:
    rss_start = _rss_mb()
    repo_src = SQLiteQuestionRepository(str(DB_V4_PATH))
    qs_dev = repo_src.query_questions(splits=[DatasetSplit.DEV], limit=20000)
    # Aggregate-only VAL count & isolated health check (never inspect individual VAL questions!)
    val_hits = HybridMathRetrievalEngine(repo_src).search(
        RetrievalQuery(
            query_text=r"stationary point derivative \(f'(x)=0\)",
            subject=Subject.MATHEMATICAL_METHODS,
            usage_context=RetrievalUsageContext.VAL_EVALUATION,
            top_k=10,
        )
    )
    val_Leak_check = all(h.question.split_set == DatasetSplit.VAL for h in val_hits)
    repo_src.close()

    clean_vce = [
        q for q in qs_dev
        if q.input_type == "vce" and q.split_set == DatasetSplit.DEV and is_substantive_for_identity(q)
    ]
    papers_by_subj: dict[str, set[str]] = collections.defaultdict(set)
    for q in clean_vce:
        if q.provenance.paper_id:
            papers_by_subj[q.subject.value].add(q.provenance.paper_id)

    frozen_171_papers: set[str] = set()
    disjoint_309_papers: set[str] = set()
    for pid_set in papers_by_subj.values():
        ps = sorted(pid_set)
        split_idx = int(len(ps) * 0.65)
        disjoint_309_papers.update(ps[:split_idx])
        frozen_171_papers.update(ps[split_idx:])

    assert not (frozen_171_papers & disjoint_309_papers), "Paper partitions must be 100% disjoint!"

    modes = _build_ablation_modes()

    # --- 1. Frozen 64-Query Benchmark on 171 Held-Out Dev Papers ---
    p4c_mod = runpy.run_path(str(ROOT / "engine" / "benchmarks" / "bench_phase4c_reasoning_and_retrieval.py"))
    heldout_64_qs = [q for q in clean_vce if q.provenance.paper_id in frozen_171_papers]
    base_families_64 = [
        ("exp_neg_int", Subject.MATHEMATICAL_METHODS, [r"Evaluate \(\int x e^{-x}\,dx\)", r"Antiderivative with negative exponential \(\int e^{-2x}\,dx\)", r"Definite integral exponential decay \(\int_0^1 e^{-x} dx\)", r"Find area using \(\int x e^{-x} dx\)", r"Integration of exponential negative power \(\int e^{-x} dx\)", r"Exact integral of \(e^{-3x}\)", r"Calculate definite integral \(\int_0^2 e^{-x} dx\)", r"Find antiderivative involving \(e^{-x}\)"], lambda q: r"\int" in q.stem and ("e^{-" in q.stem or "e^-" in q.stem)),
        ("stationary_deriv", Subject.MATHEMATICAL_METHODS, [r"cubic stationary point derivative", r"turning point tangent zero gradient \(f'(x)=0\)", r"local minimum maximum stationary point gradient", r"find coordinates stationary point derivative", r"polynomial derivative gradient tangent", r"cubic curve turning point zero derivative", r"stationary point inflection tangent gradient", r"differentiate rule stationary point"], lambda q: any(k in q.stem.lower() for k in ("stationary", "turning point")) and any(k in q.stem.lower() for k in ("gradient", "derivative", "f'(", "tangent"))),
        ("cond_prob", Subject.MATHEMATICAL_METHODS, [r"conditional probability \(\Pr(A \mid B)\)", r"probability event given that another occurs", r"find \(\Pr(X > 2 \mid X \ge 1)\)", r"conditional binomial probability given that", r"evaluate \(\Pr(A' \mid B)\) probability", r"probability conditional sample space given that", r"given that event occurred find \(\Pr(A \mid B)\)", r"conditional distribution probability \(\Pr(X \mid Y)\)"], lambda q: (r"\mid" in q.stem or "given that" in q.stem.lower()) and ("pr(" in q.stem.lower() or "probability" in q.stem.lower())),
        ("piecewise", Subject.MATHEMATICAL_METHODS, [r"piecewise hybrid rule \(\begin{cases} ax+1 & x<0 \\ x^2 & x \ge 0 \end{cases}\)", r"hybrid function continuous differentiable cases", r"piecewise defined rule smooth junction", r"branch function \(\begin{cases} x^2 & x \le 1 \\ 2x & x > 1 \end{cases}\)", r"hybrid pdf piecewise continuous rule", r"piecewise function derivative at junction", r"hybrid rule value parameter continuous", r"find domain piecewise \(\begin{cases} x & x<0 \\ 1 & x \ge 0 \end{cases}\)"], lambda q: r"\begin{cases}" in q.stem),
        ("log_domain", Subject.MATHEMATICAL_METHODS, [r"maximal domain logarithm \(\log_e(x)\)", r"domain inverse natural logarithm function", r"maximal domain logarithmic rule \(\to \mathbb{R}\)", r"logarithm \(\log_e\) asymptote domain", r"find maximal domain \(\log_e(2x-1)\)", r"inverse exponential logarithm \(\log_e\) domain", r"domain where \(\log_e\) function defined", r"natural log function asymptote range domain"], lambda q: (r"\log" in q.stem or r"\ln" in q.stem) and ("domain" in q.stem.lower() or r"\to \mathbb{r}" in q.stem.lower())),
        ("sm_complex", Subject.SPECIALIST_MATHEMATICS, [r"Argand diagram complex number modulus argument", r"polar form complex plane \(\operatorname{cis}\theta\)", r"modulus argument conjugate Argand diagram", r"roots complex polynomial Argand plane", r"complex conjugate \(\overline{z}\) Argand diagram", r"Cartesian polar form complex number argument", r"locus complex numbers Argand plane circle", r"De Moivre complex number modulus argument"], lambda q: any(k in q.stem.lower() for k in ("argand", "modulus", "cis", "conjugate"))),
        ("sm_ode", Subject.SPECIALIST_MATHEMATICS, [r"differential equation \(\frac{dy}{dx}\) solve separable", r"solve differential equation initial condition \(dy/dx\)", r"separable differential equation rate change", r"differential equation tangent slope field solve", r"solve \(\frac{dy}{dx} = ky\) particular solution", r"exact solution differential equation dy/dx", r"differential equation tank rate dy/dt solve", r"first order separable differential equation"], lambda q: ("dy" in q.stem and "dx" in q.stem) or "differential equation" in q.stem.lower()),
        ("gm_transition", Subject.GENERAL_MATHEMATICS, [r"transition matrix steady state Markov", r"Markov matrix state vector long run", r"transition matrix percentage populations", r"steady state matrix transition initial", r"recurrence state matrix transition probability", r"Markov chain transition matrix column sum", r"long term steady state transition matrix", r"matrix transition vector after steps"], lambda q: "matrix" in q.stem.lower() and any(k in q.stem.lower() for k in ("transition", "steady", "markov"))),
    ]
    del p4c_mod

    with tempfile.TemporaryDirectory() as tmp1:
        repo64 = SQLiteQuestionRepository(f"{tmp1}/p2_64.db", persistent_connection=True)
        try:
            for i in range(0, len(heldout_64_qs), 2500):
                repo64.upsert_questions(heldout_64_qs[i : i + 2500])
            eng64 = HybridMathRetrievalEngine(repo64)
            n_idx_64 = eng64.rebuild_index(allowed_splits=[DatasetSplit.DEV])
            all_q64 = list(eng64._questions.values())
            queries_64: list[tuple[str, str, Subject, set[str]]] = []
            fam_sizes_64: dict[str, int] = {}
            for fname, subj, qvars, pred in base_families_64:
                rel_s = {q.source_id for q in all_q64 if q.subject == subj and pred(q)}
                fam_sizes_64[fname] = len(rel_s)
                for qt in qvars:
                    queries_64.append((fname, qt, subj, rel_s))
            results_64 = _evaluate_query_suite(eng64, queries_64, modes)
            build_ms_64 = eng64.last_build_ms
        finally:
            repo64.close()

    # --- 2. Frozen 6 Closed-Pool IV-D Judged Queries (18 questions) ---
    closed_pool_res: dict[str, Any] = {"status": "SKIPPED"}
    if JUDGED_LABELS_PATH.exists():
        judged_mod = runpy.run_path(str(ROOT / "engine" / "benchmarks" / "bench_phase4d_judged_retrieval.py"))
        closed_pool_res = judged_mod["evaluate"](DB_V4_PATH, JUDGED_LABELS_PATH)

    # --- 3. Brand-New Independent 128-Query Dev Benchmark on Disjoint 309 Dev Papers ---
    disjoint_qs = [q for q in clean_vce if q.provenance.paper_id in disjoint_309_papers]
    ind_families = _build_independent_128_dev_families()
    with tempfile.TemporaryDirectory() as tmp2:
        repo128 = SQLiteQuestionRepository(f"{tmp2}/p2_128.db", persistent_connection=True)
        try:
            for i in range(0, len(disjoint_qs), 2500):
                repo128.upsert_questions(disjoint_qs[i : i + 2500])
            eng128 = HybridMathRetrievalEngine(repo128)
            n_idx_128 = eng128.rebuild_index(allowed_splits=[DatasetSplit.DEV])
            all_q128 = list(eng128._questions.values())
            queries_128: list[tuple[str, str, Subject, set[str]]] = []
            fam_sizes_128: dict[str, int] = {}
            intent_dist_128: collections.Counter[str] = collections.Counter()
            for fname, subj, qvars, pred in ind_families:
                subj_match = (
                    {Subject.GENERAL_MATHEMATICS, Subject.FURTHER_MATHEMATICS}
                    if subj == Subject.GENERAL_MATHEMATICS
                    else {subj}
                )
                rel_s = {q.source_id for q in all_q128 if q.subject in subj_match and pred(q)}
                q_subj = None if subj == Subject.GENERAL_MATHEMATICS else subj
                fam_sizes_128[fname] = len(rel_s)
                for qt in qvars:
                    intent_dist_128[classify_query_intent(qt).value] += 1
                    queries_128.append((fname, qt, q_subj, rel_s))  # type: ignore[arg-type]
            results_128 = _evaluate_query_suite(eng128, queries_128, modes)
            build_ms_128 = eng128.last_build_ms
            rss_peak = _rss_mb()
        finally:
            repo128.close()

    return {
        "telemetry": {
            "rss_start_mb": rss_start,
            "rss_peak_mb": rss_peak,
            "index_build_ms_64_corpus": build_ms_64,
            "index_build_ms_128_corpus": build_ms_128,
        },
        "frozen_64_query_benchmark": {
            "evaluation_scope": "internal_dev_171_paper_slice",
            "papers_count": len(frozen_171_papers),
            "indexed_questions": n_idx_64,
            "queries_count": len(queries_64),
            "family_relevant_pool_sizes": fam_sizes_64,
            "modes": results_64,
        },
        "frozen_6_closed_pool_judged": closed_pool_res,
        "independent_128_query_dev_benchmark": {
            "judgment_provenance": "dev_tuning_evaluation_set_128 (re-labeled P0 — internal developer judgment, NOT unseen acceptance)",
            "paper_overlap_with_frozen_64": len(frozen_171_papers & disjoint_309_papers),
            "disjoint_papers_count": len(disjoint_309_papers),
            "indexed_questions": n_idx_128,
            "queries_count": len(queries_128),
            "families_count": len(ind_families),
            "query_intent_distribution": dict(intent_dist_128),
            "family_relevant_pool_sizes": fam_sizes_128,
            "modes": results_128,
        },
        "val_aggregate_isolation_check": {
            "status": "VERIFIED" if (val_hits and val_Leak_check) else "FAILED",
            "aggregate_hits_returned": len(val_hits),
            "strict_val_split_only": val_Leak_check,
        },
    }


if __name__ == "__main__":
    res = run_phase5a_retrieval_suite()
    out_path = ROOT / "tmp-bench" / "phase5a_retrieval_2_0_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    m64 = res["frozen_64_query_benchmark"]["modes"]
    m128 = res["independent_128_query_dev_benchmark"]["modes"]
    print("=== FROZEN 64-QUERY BENCHMARK ===")
    for k, v in m64.items():
        print(
            f"{k:32s} | StdR@10={v['standard_recall_at_10']:.4f} | CapR@10={v['capped_recall_at_10']:.4f} "
            f"| PoolStdR={v['candidate_pool_standard_recall']:.4f} | Oracle={v['top10_ceiling_within_pool']:.4f} "
            f"| nDCG@10={v['ndcg_at_10']:.4f} | MRR={v['mrr']:.4f} | P95={v['p95_ms']}ms"
        )
    print("\n=== FROZEN 6 CLOSED-POOL JUDGED ===")
    if "modes" in res["frozen_6_closed_pool_judged"]:
        for k, v in res["frozen_6_closed_pool_judged"]["modes"].items():
            print(f"{k:15s} | Recall@3={v['recall_at_3']:.4f} | per_query={v['per_query']}")
    print("\n=== INDEPENDENT 128-QUERY DISJOINT-PAPER DEV BENCHMARK ===")
    for k, v in m128.items():
        print(
            f"{k:32s} | StdR@10={v['standard_recall_at_10']:.4f} | CapR@10={v['capped_recall_at_10']:.4f} "
            f"| PoolStdR={v['candidate_pool_standard_recall']:.4f} | Oracle={v['top10_ceiling_within_pool']:.4f} "
            f"| nDCG@10={v['ndcg_at_10']:.4f} | MRR={v['mrr']:.4f} | P95={v['p95_ms']}ms"
        )

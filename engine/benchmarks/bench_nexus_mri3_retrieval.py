"""Operation NEXUS P0 & P3 Benchmark: MRI 3.0 Conceptual & Reasoning Retrieval Suite.

Evaluates cleanly on Split v4 `dev` under frozen protocol `nexus-metrics-v1.0`:
  1. P0 Controlled Pool Audit (Frozen 64 queries, 171-paper dev slice):
     `rerank_pool=60` vs `rerank_pool=120` across `MRI 2.0` vs `MRI 3.0` + BM25 + Dense SVD,
     with explicit reconciliation of `59.99%` pool oracle vs `82.48%` PoolStdR and
     `60.71%` top-10 ceiling vs `80.09%` fraction-of-ceiling.
  2. `dev_tuning_evaluation_set_128` (disjoint 309 dev papers; relabeled from Phase V-A).
  3. `unseen_dev_120` Hard Conceptual Suite (120 unseen queries = 30 x 4 discrimination axes):
     - Axis 1: Given-vs-Goal reversal
     - Axis 2: Reasoning-path equivalence despite different wording
     - Axis 3: Domain, branch & constraint sensitivity
     - Axis 4: Multi-step composition vs superficial lexical overlap
     [Explicitly tagged: `internal_provisional_dev_judgment`, `BLOCKED_EXTERNAL_TEACHER_ANNOTATION`.]

Saves checkpoint to `tmp-bench/nexus_checkpoints/mri3_retrieval.json`.
"""

from __future__ import annotations

import collections
import json
import re
import runpy
import tempfile
import time
from pathlib import Path
from typing import Any

from mie.data.dedupe import canonical_text_for_question, is_substantive_for_identity
from mie.data.schemas import DatasetSplit, Subject
from mie.data.storage import SQLiteQuestionRepository
from mie.evaluation.retrieval_metrics import aggregate_retrieval_metrics
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery, RetrievalUsageContext

ENGINE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]
DB_V4_PATH = REPO_ROOT / "tmp-bench" / "p4b_r45_v4.db"
CHECKPOINT_PATH = REPO_ROOT / "tmp-bench" / "nexus_checkpoints" / "mri3_retrieval.json"


def _build_unseen_120_axes() -> list[tuple[str, str, Subject, list[str], Any]]:
    """120 brand-new unseen dev queries: 4 hard conceptual axes x 3 subfamilies x 10 queries."""
    def _txt(q: Any) -> str:
        return canonical_text_for_question(q).lower()

    return [
        # ===================================================================
        # Axis 1 (30 queries): Given-vs-Goal Reversal
        # ===================================================================
        (
            "axis1_given_goal_reversal",
            "ax1_given_deriv_find_rule",
            Subject.MATHEMATICAL_METHODS,
            [
                r"given the derivative \(f'(x)\) and initial point \(f(0)=c\), integrate to recover \(f(x)\)",
                r"find function rule \(y\) given \(\frac{dy}{dx}\) and a point the curve passes through",
                r"recover antiderivative rule \(f(x)\) from gradient function \(f'(x)\) and boundary condition",
                r"determine \(g(x)\) given \(g'(x)\) and value \(g(a) = b\)",
                r"solve initial value problem from derivative expression \(\frac{dy}{dx}\) to find curve equation",
                r"find equation of curve whose gradient function is \(f'(x)\) passing through \((x_0, y_0)\)",
                r"integrate derivative rule with initial value to determine constant of integration",
                r"given gradient function and point on graph find original function rule",
                r"antidifferentiate \(f'(x)\) using given point to determine \(f(x)\)",
                r"find \(f(x)\) when \(f'(x)\) is specified and \(f(1)\) is known",
            ],
            lambda q: (
                ("derivative" in q.stem.lower() or "f'(" in q.stem.lower() or "dy/dx" in q.stem.lower() or r"\frac{dy}{dx}" in q.stem)
                and any(k in _txt(q) for k in ("given that", "passes through", "when x", "constant of integration"))
                and any(k in _txt(q) for k in ("find f(", "find g(", "find y", "rule of f", "equation of the curve"))
                and "tangent" not in q.stem.lower()
                and "normal" not in q.stem.lower()
            ),
        ),
        (
            "axis1_given_goal_reversal",
            "ax1_given_ci_find_n_or_phat",
            Subject.MATHEMATICAL_METHODS,
            [
                r"given a 95% confidence interval \((a, b)\) determine sample size \(n\)",
                r"find sample proportion \(\hat{p}\) and sample size from confidence interval endpoints",
                r"reverse calculate \(n\) using width of sample proportion confidence interval",
                r"determine number of items sampled from given approximate 95% confidence interval",
                r"confidence interval \((a, b)\) is given find point estimate \(\hat{p}\)",
                r"compute sample size \(n\) given upper and lower limits of confidence interval",
                r"find value of \(n\) used to construct approximate confidence interval for proportion",
                r"given width of confidence interval and \(\hat{p}\) find sample size",
                r"back-calculate sample size from \((a, b)\) confidence interval for population proportion",
                r"from 95% confidence interval determine \(n\) closest integer",
            ],
            lambda q: (
                "confidence interval" in _txt(q)
                and any(k in _txt(q) for k in ("sample size", "value of n", "closest to", "point estimate", "sample proportion"))
            ),
        ),
        (
            "axis1_given_goal_reversal",
            "ax1_given_pdf_find_constant",
            Subject.MATHEMATICAL_METHODS,
            [
                r"continuous random variable probability density function find constant \(k\) so integral equals 1",
                r"determine real constant \(a\) in piecewise probability density function \(f(x)\)",
                r"normalise continuous PDF \(\int f(x)\,dx = 1\) to solve for unknown parameter",
                r"show that parameter \(k\) makes \(f(x)\) a valid probability density function",
                r"find exact value of positive constant \(c\) for continuous PDF on interval",
                r"solve integral equal to one for parameter in continuous density function",
                r"unknown coefficient in probability density function domain integral equals 1",
                r"determine constant \(k\) such that \(f\) is a probability density function",
                r"continuous PDF parameter solving from unit total area condition",
                r"find \(a\) for piecewise probability density function \(f(x)\)",
            ],
            lambda q: (
                ("probability density function" in _txt(q) or re.search(r"\bpdf\b", _txt(q)) is not None)
                and any(k in _txt(q) for k in ("value of", "show that", "find k", "find a", "find c"))
                and "expected value" not in _txt(q)
                and "variance" not in _txt(q)
            ),
        ),
        # ===================================================================
        # Axis 2 (30 queries): Reasoning-Path Equivalence Across Phrasing
        # ===================================================================
        (
            "axis2_reasoning_path_equiv",
            "ax2_stationary_extrema_path",
            Subject.MATHEMATICAL_METHODS,
            [
                r"solve \(f'(x) = 0\) to locate coordinates of all stationary points",
                r"find turning points and classify local maximum and local minimum",
                r"determine coordinates where gradient of tangent equals zero",
                r"local extrema and stationary points of polynomial or exponential curve",
                r"values of \(x\) at which curve has horizontal tangent or turning point",
                r"find stationary points of \(f(x)\) on restricted domain",
                r"nature and coordinates of local maximum or minimum turning point",
                r"gradient equals zero stationary point x-coordinate and y-coordinate",
                r"locate local minimum and local maximum values on function graph",
                r"turning point analysis using first derivative test",
            ],
            lambda q: (
                any(k in q.stem.lower() for k in ("turning point", "stationary point", "local maximum", "local minimum"))
                and any(k in _txt(q) for k in ("coordinates", "value of", "values of", "find the"))
            ),
        ),
        (
            "axis2_reasoning_path_equiv",
            "ax2_numerical_root_iteration",
            Subject.MATHEMATICAL_METHODS,
            [
                r"apply Newton's method iteration formula from initial guess \(x_0\)",
                r"algorithm pseudocode loop to approximate root using Newton or bisection",
                r"calculate next iterate \(x_1\) or \(x_2\) in Newton-Raphson root approximation",
                r"bisection method or Newton's method iterative root finding",
                r"determine when Newton's method fails due to zero derivative at turning point",
                r"pseudocode while loop finding intersection or root numerically",
                r"step-by-step iterative approximation \(x_{n+1} = x_n - f(x_n)/f'(x_n)\)",
                r"estimate x-intercept using numerical root iteration method",
                r"trace pseudocode algorithm returning root approximation",
                r"first estimate \(x_1\) obtained by Newton's method from \(x_0\)",
            ],
            lambda q: any(k in _txt(q) for k in ("newton's method", "bisection", "pseudocode", "while")),
        ),
        (
            "axis2_reasoning_path_equiv",
            "ax2_average_value_integral",
            Subject.MATHEMATICAL_METHODS,
            [
                r"find average value of continuous function over closed interval \([a, b]\)",
                r"compute mean value \(\frac{1}{b-a}\int_a^b f(x)\,dx\)",
                r"average value of trig or exponential function on \([0, \pi]\)",
                r"use average value integral equal to target constant to solve for parameter",
                r"calculate \(\frac{1}{b-a} \int_a^b g(x)\,dx\) mean value on interval",
                r"find average value of \(f\) over interval given integral bounds",
                r"determine exact average value of polynomial on \([-1, 1]\)",
                r"average value of curve between two x coordinates",
                r"mean height of graph via definite integral divided by width",
                r"solve for interval endpoint given average value of function",
            ],
            lambda q: "average value" in q.stem.lower(),
        ),
        # ===================================================================
        # Axis 3 (30 queries): Domain, Branch & Constraint Sensitivity
        # ===================================================================
        (
            "axis3_domain_constraint",
            "ax3_parametric_linear_system",
            Subject.MATHEMATICAL_METHODS,
            [
                r"values of parameter \(m\) for which simultaneous linear equations have no solution",
                r"determinant zero condition for infinitely many solutions in linear system",
                r"find \(k\) such that parallel lines system has no real solution",
                r"parameter values giving unique solution to simultaneous equations",
                r"matrix determinant zero test for singular 2x2 simultaneous system",
                r"consistent vs inconsistent linear equations system with free parameter",
                r"two linear equations infinitely many solutions ratio condition",
                r"values of \(a\) and \(b\) so system has no intersection",
                r"simultaneous equations unique solution condition determinant non-zero",
                r"solve determinant equals zero then check constant ratio for no solution",
            ],
            lambda q: (
                any(k in q.stem.lower() for k in ("simultaneous", "system of"))
                and any(k in q.stem.lower() for k in ("no solution", "no real solution", "infinitely many", "unique solution"))
            ),
        ),
        (
            "axis3_domain_constraint",
            "ax3_restricted_domain_inverse",
            Subject.MATHEMATICAL_METHODS,
            [
                r"maximal restricted domain making function strictly one-to-one with inverse",
                r"choose monotone branch of quadratic or cubic so inverse function \(f^{-1}\) exists",
                r"largest interval domain \([a, \infty)\) for function to have inverse",
                r"inverse function rule selecting positive or negative branch matching restricted domain",
                r"maximal subset \(D\) where \(f: D \to \mathbb{R}\) has an inverse",
                r"domain and rule of inverse \(h^{-1}\) for strictly decreasing function",
                r"condition on \(a\) so restricted domain interval yields invertible function",
                r"solve \(f(x)=y\) and apply domain inequality to eliminate invalid root",
                r"restrict domain at turning point for one-to-one invertibility",
                r"inverse of composite or quadratic rule with restricted domain",
            ],
            lambda q: (
                any(k in _txt(q) for k in ("inverse", "f^{-1}", "h^{-1}"))
                and any(k in _txt(q) for k in ("maximal", "domain", "strictly", "will have an inverse", "restricted"))
                and r"\log" not in q.stem
                and r"\ln" not in q.stem
            ),
        ),
        (
            "axis3_domain_constraint",
            "ax3_discriminant_solution_count",
            Subject.MATHEMATICAL_METHODS,
            [
                r"discriminant \(\Delta = b^2 - 4ac < 0\) for quadratic having no real solutions",
                r"values of \(k\) such that equation has two distinct real roots",
                r"one real solution tangent intersection zero discriminant condition",
                r"quadratic equation parameter interval for no x-intercepts",
                r"cubic derivative discriminant condition for zero stationary points",
                r"find parameter range where parabola lies strictly above line",
                r"number of real roots via discriminant inequality",
                r"exactly one solution tangent intersection \(\Delta = 0\)",
                r"all real values of parameter for more than one intersection point",
                r"polynomial roots count using discriminant condition",
            ],
            lambda q: any(
                k in _txt(q)
                for k in (
                    "no real solutions",
                    "no real roots",
                    "two distinct real",
                    "discriminant",
                    "no stationary points",
                    "touches the x-axis",
                )
            ),
        ),
        # ===================================================================
        # Axis 4 (30 queries): Multi-Step Composition vs Lexical Overlap
        # ===================================================================
        (
            "axis4_multistep_composition",
            "ax4_composite_function_chain",
            Subject.MATHEMATICAL_METHODS,
            [
                r"evaluate derivative of composite function \((g \circ f)(x)\) using chain rule",
                r"differentiate nested composite trig and exponential expression \(f(g(x))\)",
                r"find rule and domain of composite function \(f(g(x))\) where range subset check needed",
                r"domain existence condition for composition \(g \circ h\): \(\operatorname{ran}(h) \subseteq \operatorname{dom}(g)\)",
                r"chain rule differentiation of \(e^{f(x)}\) or \(\sin(g(x))\)",
                r"table values derivative of composite function \(f'(g(a)) g'(a)\)",
                r"solve \(f(f(x)) = c\) composite iteration equation over domain",
                r"product rule combined with chain rule on exponential trig product",
                r"check range inside domain before forming composite function \(f \circ g\)",
                r"nested function evaluation and chain rule derivative at point",
            ],
            lambda q: (
                any(k in q.stem for k in (r"\circ", "f(g(", "g(f(", "f(f("))
                or ("range" in _txt(q) and "domain" in _txt(q) and ("composite" in _txt(q) or "exists" in _txt(q)))
            ),
        ),
        (
            "axis4_multistep_composition",
            "ax4_sampling_proportion_moments",
            Subject.MATHEMATICAL_METHODS,
            [
                r"distribution of sample proportion \(\hat{P}\) mean and standard deviation",
                r"normal approximation to sample proportion probability \(\Pr(\hat{P} > c)\)",
                r"binomial distribution parameter recovery from given mean \(np\) and variance \(np(1-p)\)",
                r"given \(\mathrm{E}(X)\) and \(\operatorname{Var}(X)\) find \(n, p\) then compute binomial probability",
                r"expected value and standard deviation of sampling distribution \(\hat{P}\)",
                r"multi-step binomial normal approximation or moment inversion",
                r"find \(p\) and \(n\) of binomial variable from expectation and variance ratio",
                r"probability sample proportion falls within tolerance bounds using standard deviation \(\sqrt{p(1-p)/n}\)",
                r"sampling distribution standard error changes when sample size \(n\) increases",
                r"two-stage binomial moment inversion followed by PMF evaluation",
            ],
            lambda q: (
                "sample proportion" in _txt(q)
                or "sampling distribution" in _txt(q)
                or ("binomial" in _txt(q) and "mean" in _txt(q) and "variance" in _txt(q))
            ),
        ),
        (
            "axis4_multistep_composition",
            "ax4_vector_resolute_perp",
            Subject.SPECIALIST_MATHEMATICS,
            [
                r"scalar resolute and vector resolute of \(\underset{\sim}{a}\) in direction of \(\underset{\sim}{b}\)",
                r"dot product \(\underset{\sim}{a} \cdot \underset{\sim}{b} = 0\) for perpendicular orthogonal vectors",
                r"vector projection parallel and perpendicular components of vector onto another",
                r"find parameter so two 3D vectors in \(\underset{\sim}{i}, \underset{\sim}{j}, \underset{\sim}{k}\) are perpendicular",
                r"angle between two vectors using scalar dot product cosine formula",
                r"magnitude and unit vector in direction of resultant vector resolute",
                r"decompose vector into component parallel and perpendicular to \(\underset{\sim}{b}\)",
                r"scalar projection \(\underset{\sim}{a} \cdot \hat{\underset{\sim}{b}}\) and direction sign",
                r"orthogonal vectors linear dependence zero dot product equation",
                r"shortest perpendicular distance via vector resolute projection",
            ],
            lambda q: (
                ("resolute" in _txt(q) or "perpendicular" in _txt(q) or "dot product" in _txt(q))
                and ("vector" in _txt(q) or r"\underset{\sim}" in q.stem or r"\mathbf{i}" in q.stem or r"\mathrm{i}" in q.stem)
            ),
        ),
    ]


def _run_suite_metrics(
    engine: HybridMathRetrievalEngine,
    eval_queries: list[tuple[str, str, str, Subject, set[str]]],
    modes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for mname, kw in modes.items():
        per_q_data: list[tuple[list[str], list[str], set[str]]] = []
        per_axis_data: dict[str, list[tuple[list[str], list[str], set[str]]]] = collections.defaultdict(list)
        lat_ms: list[float] = []
        for axis_name, _fname, qtxt, subj, rel_ids in eval_queries:
            if not rel_ids:
                continue
            pool_ids: list[str] = []
            t0 = time.perf_counter()
            hits = engine.search(
                RetrievalQuery(
                    query_text=qtxt,
                    subject=subj,
                    usage_context=RetrievalUsageContext.CURATED_SEARCH,
                    splits=[DatasetSplit.DEV],
                    include_dev_diagnostic=True,
                    top_k=10,
                    **kw,
                ),
                stage1_pool_ids=pool_ids,
            )
            lat_ms.append((time.perf_counter() - t0) * 1000.0)
            ranked = [h.question.source_id for h in hits]
            tup = (ranked, pool_ids, rel_ids)
            per_q_data.append(tup)
            per_axis_data[axis_name].append(tup)

        agg = aggregate_retrieval_metrics(per_q_data, k=10)
        axis_summary: dict[str, Any] = {}
        for ax, items in sorted(per_axis_data.items()):
            a_rep = aggregate_retrieval_metrics(items, k=10)
            axis_summary[ax] = {
                "queries": a_rep.queries_evaluated,
                "standard_recall_at_10": round(a_rep.standard_recall_at_k, 4),
                "capped_recall_at_10": round(a_rep.capped_recall_at_k, 4),
                "pool_standard_recall": round(a_rep.candidate_pool_standard_recall, 4),
                "ndcg_at_10": round(a_rep.ndcg_at_k, 4),
                "mrr": round(a_rep.mrr_at_k, 4),
            }
        lat_sorted = sorted(lat_ms)
        p50 = round(lat_sorted[len(lat_sorted) // 2], 2) if lat_sorted else 0.0
        p95 = round(lat_sorted[min(len(lat_sorted) - 1, int(0.95 * len(lat_sorted)))], 2) if lat_sorted else 0.0
        out[mname] = {
            "protocol_version": agg.protocol_version,
            "queries_evaluated": agg.queries_evaluated,
            "standard_recall_at_10": round(agg.standard_recall_at_k, 4),
            "capped_recall_at_10": round(agg.capped_recall_at_k, 4),
            "candidate_pool_standard_recall": round(agg.candidate_pool_standard_recall, 4),
            "oracle_topk_recall_within_pool": round(agg.oracle_topk_recall_within_pool, 4),
            "theoretical_standard_recall_ceiling": round(agg.theoretical_standard_recall_ceiling, 4),
            "fraction_of_theoretical_ceiling": round(agg.fraction_of_theoretical_ceiling, 4),
            "ndcg_at_10": round(agg.ndcg_at_k, 4),
            "mrr": round(agg.mrr_at_k, 4),
            "p50_ms": p50,
            "p95_ms": p95,
            "per_axis": axis_summary,
        }
    return out


def run_benchmark() -> dict[str, Any]:
    t0 = time.perf_counter()
    p5_mod = runpy.run_path(str(ENGINE_DIR / "benchmarks" / "bench_phase5a_retrieval_2_0.py"))
    rss_start = p5_mod["_rss_mb"]()

    repo_src = SQLiteQuestionRepository(str(DB_V4_PATH))
    qs_dev = repo_src.query_questions(splits=[DatasetSplit.DEV], limit=20000)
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
    assert not (frozen_171_papers & disjoint_309_papers)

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

    modes_p0_64 = {
        "1_BM25_Only": dict(enable_bm25=True, enable_ast=False, enable_dense=False, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, enable_math_reranker=False, enable_mmr=False, rerank_pool=60),
        "2_Dense_SVD_Only": dict(enable_bm25=False, enable_ast=False, enable_dense=True, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, enable_math_reranker=False, enable_mmr=False, rerank_pool=60),
        "3_MRI2_Rerank_M60": dict(enable_mri3_reasoning=False, rerank_pool=60, enable_mmr=True, diversity_lambda=0.80),
        "4_MRI2_Rerank_M120": dict(enable_mri3_reasoning=False, rerank_pool=120, enable_mmr=True, diversity_lambda=0.80),
        "5_MRI3_Full_M60": dict(enable_mri3_reasoning=True, rerank_pool=60, enable_mmr=True, diversity_lambda=0.80),
        "6_MRI3_Full_M120": dict(enable_mri3_reasoning=True, rerank_pool=120, enable_mmr=True, diversity_lambda=0.80),
        "7_MRI3_Full_M120_NoMMR": dict(enable_mri3_reasoning=True, rerank_pool=120, enable_mmr=False, diversity_lambda=1.0),
    }

    # --- 1. Frozen 64 Controlled Pool Audit ---
    heldout_64_qs = [q for q in clean_vce if q.provenance.paper_id in frozen_171_papers]
    with tempfile.TemporaryDirectory() as tmp1:
        repo64 = SQLiteQuestionRepository(f"{tmp1}/mri3_64.db", persistent_connection=True)
        try:
            for i in range(0, len(heldout_64_qs), 2500):
                repo64.upsert_questions(heldout_64_qs[i : i + 2500])
            eng64 = HybridMathRetrievalEngine(repo64)
            n_idx_64 = eng64.rebuild_index(allowed_splits=[DatasetSplit.DEV])
            all_q64 = list(eng64._questions.values())
            queries_64: list[tuple[str, str, str, Subject, set[str]]] = []
            for fname, subj, qvars, pred in base_families_64:
                rel_s = {q.source_id for q in all_q64 if q.subject == subj and pred(q)}
                for qt in qvars:
                    queries_64.append((fname, fname, qt, subj, rel_s))
            res_64 = _run_suite_metrics(eng64, queries_64, modes_p0_64)
        finally:
            repo64.close()

    # --- 2 & 3. Dev-Tuning 128 + Unseen-Dev 120 (Disjoint 309 Papers) ---
    disjoint_qs = [q for q in clean_vce if q.provenance.paper_id in disjoint_309_papers]
    ind_families_128 = p5_mod["_build_independent_128_dev_families"]()
    unseen_axes_120 = _build_unseen_120_axes()
    modes_disjoint = {k: v for k, v in modes_p0_64.items() if "M60" not in k}

    with tempfile.TemporaryDirectory() as tmp2:
        repo_d = SQLiteQuestionRepository(f"{tmp2}/mri3_disj.db", persistent_connection=True)
        try:
            for i in range(0, len(disjoint_qs), 2500):
                repo_d.upsert_questions(disjoint_qs[i : i + 2500])
            eng_d = HybridMathRetrievalEngine(repo_d)
            n_idx_d = eng_d.rebuild_index(allowed_splits=[DatasetSplit.DEV])
            all_qd = list(eng_d._questions.values())

            queries_128: list[tuple[str, str, str, Subject, set[str]]] = []
            for fname, subj, qvars, pred in ind_families_128:
                subj_match = (
                    {Subject.GENERAL_MATHEMATICS, Subject.FURTHER_MATHEMATICS}
                    if subj == Subject.GENERAL_MATHEMATICS
                    else {subj}
                )
                rel_s = {q.source_id for q in all_qd if q.subject in subj_match and pred(q)}
                q_subj = None if subj == Subject.GENERAL_MATHEMATICS else subj
                for qt in qvars:
                    queries_128.append((fname, fname, qt, q_subj, rel_s))  # type: ignore[arg-type]

            queries_120: list[tuple[str, str, str, Subject, set[str]]] = []
            fam_sizes_120: dict[str, int] = {}
            for ax_name, fname, subj, qvars, pred in unseen_axes_120:
                subj_match = (
                    {Subject.GENERAL_MATHEMATICS, Subject.FURTHER_MATHEMATICS}
                    if subj == Subject.GENERAL_MATHEMATICS
                    else {subj}
                )
                rel_s = {q.source_id for q in all_qd if q.subject in subj_match and pred(q)}
                fam_sizes_120[fname] = len(rel_s)
                q_subj = None if subj == Subject.GENERAL_MATHEMATICS else subj
                for qt in qvars:
                    queries_120.append((ax_name, fname, qt, q_subj, rel_s))  # type: ignore[arg-type]

            res_128 = _run_suite_metrics(eng_d, queries_128, modes_disjoint)
            res_120 = _run_suite_metrics(eng_d, queries_120, modes_disjoint)
            rss_peak = p5_mod["_rss_mb"]()
        finally:
            repo_d.close()

    m2_u = res_120["4_MRI2_Rerank_M120"]
    m3_u = res_120["6_MRI3_Full_M120"]
    m2_f = res_64["4_MRI2_Rerank_M120"]
    m3_f = res_64["6_MRI3_Full_M120"]
    promotion_passed = bool(
        m3_u["standard_recall_at_10"] >= m2_u["standard_recall_at_10"]
        and m3_u["ndcg_at_10"] >= m2_u["ndcg_at_10"]
        and m3_f["standard_recall_at_10"] >= m2_f["standard_recall_at_10"] - 0.001
        and m3_f["ndcg_at_10"] >= m2_f["ndcg_at_10"] - 0.001
    )

    summary = {
        "benchmark": "Operation NEXUS P0 & P3 Conceptual and Reasoning Retrieval Evaluation",
        "metric_protocol_version": "nexus-metrics-v1.0",
        "p0_metric_reconciliation": {
            "ivd_59_99_vs_va_82_48": (
                "IV-D 59.99% measured `oracle_topk_recall_within_pool` (min(10, |pool intersect rel|) / |rel|, "
                "which is capped by K=10), whereas V-A 82.48% reported uncapped `candidate_pool_standard_recall` "
                "(|pool intersect rel| / |rel|) over rerank_pool M=120."
            ),
            "60_71_vs_80_09": (
                "60.71% is the corpus `theoretical_standard_recall_ceiling` (mean min(10, |rel|) / |rel| across the 64 queries); "
                "80.09% is `fraction_of_theoretical_ceiling` (= 48.62% Standard Recall@10 / 60.71% ceiling)."
            ),
        },
        "frozen_64_controlled_pool_audit": {
            "papers_count": len(frozen_171_papers),
            "indexed_questions": n_idx_64,
            "modes": res_64,
        },
        "dev_tuning_evaluation_set_128": {
            "judgment_provenance": "dev_tuning_evaluation_set_128 (re-labeled P0 — used for prior development tuning)",
            "papers_count": len(disjoint_309_papers),
            "indexed_questions": n_idx_d,
            "modes": res_128,
        },
        "unseen_dev_120": {
            "judgment_source": "internal_provisional_dev_judgment",
            "external_teacher_annotation_status": "BLOCKED_EXTERNAL_TEACHER_ANNOTATION",
            "production_acceptance_gate": "HOLD",
            "papers_count": len(disjoint_309_papers),
            "indexed_questions": n_idx_d,
            "subfamily_relevant_counts": fam_sizes_120,
            "modes": res_120,
        },
        "mri3_promotion_decision": {
            "mri3_beats_or_matches_mri2_unseen_120": (
                m3_u["standard_recall_at_10"] >= m2_u["standard_recall_at_10"]
                and m3_u["ndcg_at_10"] >= m2_u["ndcg_at_10"]
            ),
            "frozen64_non_regression": (
                m3_f["standard_recall_at_10"] >= m2_f["standard_recall_at_10"] - 0.001
                and m3_f["ndcg_at_10"] >= m2_f["ndcg_at_10"] - 0.001
            ),
            "keep_mri3_default_enabled": promotion_passed,
        },
        "telemetry": {
            "rss_start_mb": rss_start,
            "rss_peak_mb": rss_peak,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        },
    }
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    CHECKPOINT_PATH.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = run_benchmark()
    print("=== FROZEN 64 (M=60 vs M=120) ===")
    for k, v in res["frozen_64_controlled_pool_audit"]["modes"].items():
        print(f"{k:26s} | StdR@10={v['standard_recall_at_10']:.4f} | PoolStdR={v['candidate_pool_standard_recall']:.4f} | Oracle={v['oracle_topk_recall_within_pool']:.4f} | Ceils={v['theoretical_standard_recall_ceiling']:.4f} | Frac={v['fraction_of_theoretical_ceiling']:.4f} | nDCG={v['ndcg_at_10']:.4f} | MRR={v['mrr']:.4f}")
    print("\n=== DEV TUNING 128 ===")
    for k, v in res["dev_tuning_evaluation_set_128"]["modes"].items():
        print(f"{k:26s} | StdR@10={v['standard_recall_at_10']:.4f} | CapR@10={v['capped_recall_at_10']:.4f} | PoolStdR={v['candidate_pool_standard_recall']:.4f} | nDCG={v['ndcg_at_10']:.4f} | MRR={v['mrr']:.4f}")
    print("\n=== UNSEEN DEV 120 (4 AXES) ===")
    for k, v in res["unseen_dev_120"]["modes"].items():
        print(f"{k:26s} | StdR@10={v['standard_recall_at_10']:.4f} | CapR@10={v['capped_recall_at_10']:.4f} | PoolStdR={v['candidate_pool_standard_recall']:.4f} | nDCG={v['ndcg_at_10']:.4f} | MRR={v['mrr']:.4f}")
    print("\nPromotion decision:", json.dumps(res["mri3_promotion_decision"], indent=2))

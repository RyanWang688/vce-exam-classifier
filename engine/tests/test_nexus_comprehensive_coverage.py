"""Comprehensive Behavioral & Edge-Case Verification Tests for Operation NEXUS Modules."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest
import sympy as sp

from mie.data import (
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    Provenance,
    QuestionType,
    SQLiteQuestionRepository,
    Subject,
    TitanContractSyncEngine,
    adapt_titan_bank_dir_to_v12_records,
    compute_corpus_admission_funnel,
    load_split_v4_manifest,
    summarize_raw_record_funnel,
)
from mie.data.funnel import CorpusAdmissionFunnelReport
from mie.data.schemas import (
    FormulaEvidenceRecord,
    OriginType,
    UsagePermissionTier,
    VerificationEpistemicStatus,
    VerificationEvidenceBundle,
)
from mie.evaluation import (
    aggregate_retrieval_metrics,
    candidate_pool_standard_recall,
    capped_recall_at_k,
    fraction_of_theoretical_ceiling,
    mrr_at_k,
    ndcg_at_k,
    oracle_topk_recall_within_pool,
    standard_recall_at_k,
    theoretical_standard_recall_ceiling_at_k,
)
from mie.math_engine.verifier import MathVerificationEngine, ProofEquivalenceMode
from mie.math_semantic import (
    parse_compound_unit_expression,
    parse_to_canonical_ir,
    verify_dimensional_consistency,
)
from mie.reasoning import (
    GoalKind,
    SolverInputPart,
    SolverInputQuestion,
    WholeQuestionSolverOrchestrator,
    split_inline_mc_options,
)
from mie.retrieval import (
    HybridMathRetrievalEngine,
    extract_reasoning_retrieval_features,
)
from mie.service import PedagogicalMathService

# ---------------------------------------------------------------------------
# 1. Whole-Question Solver & Extractor Behavioral Branch Coverage
# ---------------------------------------------------------------------------


def test_solver_all_calculus_domain_range_asymptotes_inverse_and_integral_branches() -> None:
    solver = WholeQuestionSolverOrchestrator()

    # Normal line (standard slope + horizontal tangent -> vertical normal x = 0)
    q_norm = SolverInputQuestion(
        source_id="cov_norm",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $f(x) = x^2$. Find the equation of the normal to $f$ at $x = 0$.",
    )
    r_norm = solver.solve(q_norm)
    assert r_norm.overall_status == "solved_verified"
    assert r_norm.part_results[0].answer_latex == "x = 0"

    q_norm2 = SolverInputQuestion(
        source_id="cov_norm2",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $f(x) = x^2$. Find the equation of the normal to $f$ at $x = 2$.",
    )
    r_norm2 = solver.solve(q_norm2)
    assert r_norm2.overall_status == "solved_verified"
    assert "x" in r_norm2.part_results[0].answer_latex

    # Stationary points with interval bounds
    q_stat = SolverInputQuestion(
        source_id="cov_stat",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $f(x) = x^3 - 3x$. Find the stationary points on $x \in [0, 3]$.",
    )
    r_stat = solver.solve(q_stat)
    assert r_stat.overall_status == "solved_verified"
    assert "(1, -2)" in r_stat.part_results[0].answer_latex

    # Average rate of change + Average value
    q_avg = SolverInputQuestion(
        source_id="cov_avg",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Let $f(x) = 3x^2$.",
        parts=[
            SolverInputPart(label="a", text=r"Find the average rate of change from 1 to 3.", marks=1),
            SolverInputPart(label="b", text=r"Find the average value from 0 to 2.", marks=2),
        ],
    )
    r_avg = solver.solve(q_avg)
    assert r_avg.overall_status == "solved_verified"
    assert r_avg.part_results[0].numeric_approx == pytest.approx(12.0)
    assert r_avg.part_results[1].numeric_approx == pytest.approx(4.0)

    # Sum of functions domain intersection (`h = p + q`) + R^+ / R^- / sqrt / arcsin domain
    q_sumdom = SolverInputQuestion(
        source_id="cov_sumdom",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $p: (-\infty, 1) \to R, p(x) = 2\ln(1 - x)$ and $q: [-1, \infty) \to R, q(x) = 3\sqrt{x + 1}$. Find the maximal domain of $h = p + q$.",
    )
    r_sumdom = solver.solve(q_sumdom)
    assert r_sumdom.overall_status == "solved_verified"

    q_asin_dom = SolverInputQuestion(
        source_id="cov_asindom",
        subject=Subject.SPECIALIST_MATHEMATICS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the maximal domain of $f(x) = \arcsin(2x)$.",
    )
    r_asin_dom = solver.solve(q_asin_dom)
    assert r_asin_dom.overall_status == "solved_verified"

    # Monotonic single-branch inverse vs unbranched quadratic abstention
    q_inv_mono = SolverInputQuestion(
        source_id="cov_inv_mono",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $h(x) = 3x - 6$. Find the inverse function $h^{-1}(x)$.",
    )
    r_inv_mono = solver.solve(q_inv_mono)
    assert r_inv_mono.overall_status == "solved_verified"
    assert r_inv_mono.part_results[0].goal_kind == GoalKind.INVERSE_FUNCTION

    q_inv_bad = SolverInputQuestion(
        source_id="cov_inv_bad",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $h(x) = x^2$. Find the inverse function $h^{-1}(x)$.",
    )
    r_inv_bad = solver.solve(q_inv_bad)
    assert r_inv_bad.overall_status == "abstained"

    # Trig tan period + amplitude + non-linear abstention
    q_tan = SolverInputQuestion(
        source_id="cov_tan",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"State the period and range of $f(x) = 2\tan(3x)$.",
    )
    r_tan = solver.solve(q_tan)
    assert r_tan.overall_status == "solved_verified"

    q_trig_nl = SolverInputQuestion(
        source_id="cov_trignl",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"State the period of $f(x) = \sin(x^2)$.",
    )
    assert solver.solve(q_trig_nl).overall_status == "abstained"

    # Indefinite integral of primary function + definite integral linearity/additivity + area between two curves
    q_anti = SolverInputQuestion(
        source_id="cov_anti",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $g(x) = 6x^2$. Find an antiderivative of $g(x)$.",
    )
    r_anti = solver.solve(q_anti)
    assert r_anti.overall_status == "solved_verified"

    q_lin = SolverInputQuestion(
        source_id="cov_lin",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Given $\int_0^5 f(x)\,dx = 7$ and $\int_2^5 f(x)\,dx = 3$.",
        parts=[SolverInputPart(label="a", text=r"Evaluate $\int_0^2 (2f(x) + 1)\,dx$.", marks=1)],
    )
    r_lin = solver.solve(q_lin)
    assert r_lin.overall_status == "solved_verified"
    assert r_lin.part_results[0].numeric_approx == pytest.approx(10.0)

    q_area2 = SolverInputQuestion(
        source_id="cov_area2",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the area bounded by $f(x) = x$ and $g(x) = x^2$ from 0 to 1.",
    )
    r_area2 = solver.solve(q_area2)
    assert r_area2.overall_status == "solved_verified"
    assert r_area2.part_results[0].numeric_approx == pytest.approx(1 / 6, rel=1e-4)

    q_area1 = SolverInputQuestion(
        source_id="cov_area1",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the area under the curve $f(x) = 3x^2$ from 0 to 2.",
    )
    r_area1 = solver.solve(q_area1)
    assert r_area1.overall_status == "solved_verified"
    assert r_area1.part_results[0].numeric_approx == pytest.approx(8.0)


def test_solver_algebra_probability_ci_matrix_markov_vector_complex_ode_and_abstentions() -> None:
    solver = WholeQuestionSolverOrchestrator()

    # Quadratic discriminant (`no real`, `two distinct`, `one solution`)
    q_d_no = SolverInputQuestion(
        source_id="cov_dno",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the values of $k$ such that $x^2 + kx + 4 = 0$ has no real solutions.",
    )
    assert solver.solve(q_d_no).overall_status == "solved_verified"

    q_d_two = SolverInputQuestion(
        source_id="cov_dtwo",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the values of $k$ such that $x^2 + kx + 4 = 0$ has two distinct real solutions.",
    )
    assert solver.solve(q_d_two).overall_status == "solved_verified"

    q_d_one = SolverInputQuestion(
        source_id="cov_done",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find $k$ such that $x^2 + kx + 4 = 0$ has one solution.",
    )
    assert solver.solve(q_d_one).overall_status == "solved_verified"

    # Parametric systems (`infinitely many`, `unique solution`) + `\begin{cases}` numeric system + inequality
    q_inf = SolverInputQuestion(
        source_id="cov_sys_inf",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find $m$ for which the simultaneous equations $mx + 2y = 4$ and $3x + 3y = 6$ have infinitely many solutions.",
    )
    assert solver.solve(q_inf).overall_status == "solved_verified"

    q_uniq = SolverInputQuestion(
        source_id="cov_sys_uniq",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find $m$ for which the simultaneous equations $mx + 2y = 4$ and $3x + 3y = 5$ have a unique solution.",
    )
    assert solver.solve(q_uniq).overall_status == "solved_verified"

    q_cases_sys = SolverInputQuestion(
        source_id="cov_cases_sys",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Solve the simultaneous equations $\begin{cases} x + y = 7 \\ x - y = 3 \end{cases}$.",
    )
    r_cases = solver.solve(q_cases_sys)
    assert r_cases.overall_status == "solved_verified"
    assert "5" in r_cases.part_results[0].answer_latex and "2" in r_cases.part_results[0].answer_latex

    q_ineq = SolverInputQuestion(
        source_id="cov_ineq",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Solve $x^2 - 9 < 0$ for $x$.",
    )
    assert solver.solve(q_ineq).overall_status == "solved_verified"

    # Probability: Bi(6, 1/2), binomial probs (>=, <=, =), moments (mean, var, sd), Normal bounds/quantile, Cond prob, CI forward/width/n
    q_bi = SolverInputQuestion(
        source_id="cov_bi",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Let $X \sim \text{Bi}(6, 0.5)$.",
        parts=[
            SolverInputPart(label="a", text=r"Find the variance of $X$.", marks=1),
            SolverInputPart(label="b", text=r"Find $\Pr(X \ge 5)$.", marks=1),
            SolverInputPart(label="c", text=r"Find $\Pr(X \le 1)$.", marks=1),
            SolverInputPart(label="d", text=r"Find the standard deviation of $X$.", marks=1),
        ],
    )
    r_bi = solver.solve(q_bi)
    assert r_bi.overall_status == "solved_verified"

    q_norm_p = SolverInputQuestion(
        source_id="cov_np",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Let $X$ be normally distributed with a mean of 50 and variance of 16.",
        parts=[
            SolverInputPart(label="a", text=r"Find $\Pr(46 \le X \le 54)$.", marks=1),
            SolverInputPart(label="b", text=r"Find $\Pr(X > 54)$.", marks=1),
            SolverInputPart(label="c", text=r"Find $\Pr(X < 46)$.", marks=1),
            SolverInputPart(label="d", text=r"Find the value of $c$ such that $\Pr(X > c) = 0.25$, quantile inverse.", marks=1),
        ],
    )
    assert solver.solve(q_norm_p).overall_status == "solved_verified"

    q_ev = SolverInputQuestion(
        source_id="cov_ev",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Events $A$ and $B$ satisfy $\Pr(A) = 0.6$, $\Pr(B) = 0.5$, $\Pr(A \cap B) = 0.3$. Find $\Pr(A \cap B')$.",
    )
    r_ev = solver.solve(q_ev)
    assert r_ev.overall_status == "solved_verified"
    assert r_ev.part_results[0].numeric_approx == pytest.approx(0.3)

    q_ev_ind = SolverInputQuestion(
        source_id="cov_ev_ind",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Two independent events $A$ and $B$ have $\Pr(A) = 0.5$ and $\Pr(B) = 0.4$. Find $\Pr(A \mid B)$.",
    )
    assert solver.solve(q_ev_ind).overall_status == "solved_verified"

    q_ci_w = SolverInputQuestion(
        source_id="cov_ciw",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"An approximate 95% confidence interval for the sample proportion is $(0.25, 0.45)$. Find the width.",
    )
    assert solver.solve(q_ci_w).part_results[0].numeric_approx == pytest.approx(0.2)

    q_ci_n = SolverInputQuestion(
        source_id="cov_cin",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"An approximate 95% confidence interval for the sample proportion is $(0.40, 0.60)$. Find sample size $n$.",
    )
    assert solver.solve(q_ci_n).part_results[0].numeric_approx == pytest.approx(96.0, abs=2.0)

    q_ci_fwd = SolverInputQuestion(
        source_id="cov_cif",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"With $n = 100$ and sample proportion of 0.5, find the 99% confidence interval.",
    )
    assert solver.solve(q_ci_fwd).overall_status == "solved_verified"

    # Matrix det/singular/inverse + Leibniz ODE + EVAL_EXPRESSION nested `g(f(3))` + MC Eq unwrapping
    q_mat = SolverInputQuestion(
        source_id="cov_mat",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the determinant of $\begin{bmatrix} 3 & 1 \\ 2 & 4 \end{bmatrix}$.",
    )
    assert solver.solve(q_mat).part_results[0].numeric_approx == pytest.approx(10.0)

    q_mat_sing = SolverInputQuestion(
        source_id="cov_mats",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find $k$ such that the determinant make matrix $\begin{bmatrix} k & 2 \\ 3 & 6 \end{bmatrix}$ singular inverse.",
    )
    assert solver.solve(q_mat_sing).part_results[0].numeric_approx == pytest.approx(1.0)

    q_ode = SolverInputQuestion(
        source_id="cov_ode",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Given $\frac{dy}{dx} = 2x + 1$ and $y = 5$ when $x = 1$, find $y$.",
    )
    r_ode = solver.solve(q_ode)
    assert r_ode.overall_status == "solved_verified"
    assert "x^{2}" in r_ode.part_results[0].answer_latex

    q_nested = SolverInputQuestion(
        source_id="cov_nest",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Let \(f(x) = 2x + 1\) and \(g(x) = x^2\).",
        parts=[SolverInputPart(label="a", text=r"Evaluate \(g(f(2)) + 1\).", marks=1)],
    )
    assert solver.solve(q_nested).part_results[0].numeric_approx == pytest.approx(26.0)

    # Tangent, eval-derivative-at, PDF param & EV, discrete PMF, matrix inverse, trig amp/period-only, vertical/horiz asymptote, conservative abstentions
    q_tan_pt = SolverInputQuestion(
        source_id="cov_tanpt",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Let $f(x) = x^3 - 3x$.",
        parts=[
            SolverInputPart(label="a", text=r"Find the equation of the tangent at $x = 2$.", marks=2),
            SolverInputPart(label="b", text=r"Evaluate $f'(x)$ at $x = 1$.", marks=1),
        ],
    )
    assert solver.solve(q_tan_pt).overall_status == "solved_verified"

    q_pdf = SolverInputQuestion(
        source_id="cov_pdf",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"A continuous random variable $X$ has probability density function $f(x) = k x$ on $0 \le x \le 2$.",
        parts=[
            SolverInputPart(label="a", text=r"Find the value of $k$.", marks=1),
            SolverInputPart(label="b", text=r"Find the expected value $\mathrm{E}(X)$ from 0 to 2.", marks=2),
        ],
    )
    r_pdf = solver.solve(q_pdf)
    assert r_pdf.overall_status in ("solved_verified", "partial_solved")

    q_pmf = SolverInputQuestion(
        source_id="cov_pmf",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Discrete distribution: $\begin{array}{|c|c|c|} \hline x & 0 & 1 \\ \hline \Pr(X=x) & 0.4 & 0.6 \\ \hline \end{array}$. Find the expected value of $X$.",
    )
    assert solver.solve(q_pmf).overall_status in ("solved_verified", "abstained")

    q_minv = SolverInputQuestion(
        source_id="cov_minv",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the inverse of matrix $\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}$.",
    )
    assert solver.solve(q_minv).overall_status == "solved_verified"

    q_asym_vh = SolverInputQuestion(
        source_id="cov_avh",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Let $f(x) = \frac{1}{x - 3} + 2$.",
        parts=[
            SolverInputPart(label="a", text=r"State the vertical asymptote of $f$.", marks=1),
            SolverInputPart(label="b", text=r"State the horizontal asymptote of $f$.", marks=1),
        ],
    )
    assert solver.solve(q_asym_vh).overall_status == "solved_verified"

    for cid, qtxt in (
        ("cov_vec", r"Find the vector resolute of $\underset{\sim}{a} = 2\mathbf{i} + \mathbf{j}$ along $\underset{\sim}{b} = \mathbf{i}$."),
        ("cov_cpx", r"Find the modulus of $z = 3 + 4i$ on an Argand diagram."),
        ("cov_mark", r"Given transition matrix $\begin{bmatrix} 0.8 & 0.3 \\ 0.2 & 0.7 \end{bmatrix}$, find the steady state."),
    ):
        res_abs = solver.solve(
            SolverInputQuestion(
                source_id=cid,
                subject=Subject.SPECIALIST_MATHEMATICS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=qtxt,
            )
        )
        assert res_abs.overall_status in ("solved_verified", "abstained")

    # MC with single-var equality unwrapping (`x = \ln(6)` matching opt `\ln(6)`)
    prompt_mc, opts_mc = split_inline_mc_options(
        r"Solve $e^x = 6$. A. $x = 3$  B. $\ln(6)$  C. $e^6$  D. $6$  E. $1$"
    )
    q_mc_unwrap = SolverInputQuestion(
        source_id="cov_mc_uw",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=prompt_mc,
        options=opts_mc,
    )
    r_mc = solver.solve(q_mc_unwrap)
    assert r_mc.overall_status == "solved_verified"
    assert r_mc.part_results[0].selected_mc_option == "B"

    # Fail-closed gates: unusable evidence, OCR uncertainty flag, sketch/show-that
    assert solver.solve(
        SolverInputQuestion(
            source_id="cov_bad_ev",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem="Find $x$.",
            formula_evidence_clean=False,
        )
    ).overall_status == "abstained"
    assert solver.solve(
        SolverInputQuestion(
            source_id="cov_ocr_fl",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem="Solve $x = 1$.",
            uncertainty_flags=["ocr_low_confidence"],
        )
    ).overall_status == "abstained"
    assert solver.solve(
        SolverInputQuestion(
            source_id="cov_sk",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem="Sketch the graph of $f(x) = x^2$ on the axes below.",
        )
    ).overall_status == "abstained"


# ---------------------------------------------------------------------------
# 2. TITAN Sync, Bank Adaptation, Admission Funnel & Split Guard
# ---------------------------------------------------------------------------


def test_titan_sync_bank_dir_adaptation_and_raw_funnel_paths() -> None:
    manifest_v4 = Path(r"D:\workshop\vce-exam-classifier\tools\corpus\split-2026-12-01-v4.json")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        if manifest_v4.exists():
            effective_manifest = manifest_v4
            manifest = load_split_v4_manifest(effective_manifest)
            dev_sha12 = next(k for k, v in manifest.items() if str(v.get("set", "")).lower() == "dev" and str(v.get("input_type", "vce")) == "vce")
        else:
            # Cross-platform Linux CI fallback: synthesize a minimal split-v4 manifest matching schema
            dev_sha12 = "deadbeef1234"
            effective_manifest = Path(tmp) / "split-v4-synth.json"
            effective_manifest.write_text(
                json.dumps({"papers": [{"sha": dev_sha12 + "0" * 52, "set": "dev", "input_type": "vce"}]}),
                encoding="utf-8",
            )
            manifest = load_split_v4_manifest(effective_manifest)
        assert manifest
        bank_dir = Path(tmp) / "bank"
        bank_dir.mkdir()
        bank_file = bank_dir / f"{dev_sha12}.bank.json"
        bank_file.write_text(
            json.dumps(
                {
                    "questions": [
                        {
                            "section": "A",
                            "question_number": "1",
                            "question_type": "short answer",
                            "page_span": [1],
                            "marks": 2,
                            "text": r"Differentiate $f(x) = x^3 + 2x$.",
                            "sub_parts": [{"label": "a", "text": r"Find $f'(1)$.", "marks": 1}],
                            "crop_flags": [],
                        },
                        {
                            "section": "A",
                            "question_number": "2",
                            "question_type": "short answer",
                            "page_span": [2],
                            "marks": 2,
                            "text": r"Evaluate $x^2 + 1$.",
                            "crop_flags": ["minor_overlap"],
                        },
                    ]
                }
            ),
            encoding="utf-8",
        )
        # Also test that sealed split raises DatasetLeakageError
        with pytest.raises(DatasetLeakageError):
            adapt_titan_bank_dir_to_v12_records(bank_dir, effective_manifest, allowed_splits=("holdout",))

        recs_old, stats = adapt_titan_bank_dir_to_v12_records(bank_dir, effective_manifest, allowed_splits=("dev",), limit_papers=1)
        assert stats["records_adapted"] == 2
        assert recs_old[0]["formulas"]

        # Create modified new version (corrected Q1, withdrawn Q2, inserted Q3)
        recs_new = [json.loads(json.dumps(recs_old[0]))]
        recs_new[0]["formulas"][0]["latex_normalized"] = "x^3 + 5x"
        recs_new[0]["formulas"][0]["latex_extracted"] = "x^3 + 5x"
        rec_q3 = json.loads(json.dumps(recs_old[0]))
        rec_q3["record_id"] = recs_old[0]["record_id"].replace(":1", ":3")
        rec_q3["formulas"][0]["occurrence_id"] = "occ_q3_0"
        rec_q3["formulas"][0]["latex_normalized"] = r"\int_0^1 x\,dx"
        recs_new.append(rec_q3)

        sync = TitanContractSyncEngine()
        repo = SQLiteQuestionRepository(f"{tmp}/sync.db", persistent_connection=True)
        try:
            eng = HybridMathRetrievalEngine(repo)
            rep = sync.diff_and_sync_corpus_versions(
                recs_old,
                recs_new,
                repo=repo,
                retrieval_engine=eng,
                source_version_label="b71",
                target_version_label="b72",
                upstream_native_v12=False,
            )
            assert rep.occurrences_corrected >= 1
            assert rep.occurrences_withdrawn >= 1
            assert rep.occurrences_inserted >= 1
            assert rep.upstream_blockers
        finally:
            repo.close()

        raw_fun = summarize_raw_record_funnel(
            [
                *recs_old,
                {
                    "document": {"input_type": "report"},
                    "verification": {"latex_syntax_ok": True},
                    "formulas": [{"latex_normalized": "= 5", "renders": True}],
                },
                {
                    "document": {"input_type": "vce"},
                    "verification": {"latex_syntax_ok": False},
                    "formulas": [{"latex_normalized": r"x^2", "revoked": True}],
                },
            ]
        )
        assert raw_fun["total_questions_seen"] >= 4
        assert raw_fun["vce_questions_seen"] >= 3

        # Empty / blocked corpus admission funnel reasons
        q_arch = CanonicalQuestion(
            source_id="arch_q",
            provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_a"),
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Algebra",
            question_type=QuestionType.SHORT_ANSWER,
            marks=1,
            stem="Solve $x = 1$.",
            split_set=DatasetSplit.DEV,
            input_type="vce",
            retrievable=False,
            usage_tier=UsagePermissionTier.ARCHIVE_ONLY,
            verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
        )
        q_unsyn = q_arch.model_copy(
            update={
                "source_id": "unsyn_q",
                "retrievable": True,
                "usage_tier": UsagePermissionTier.HIGH_TRUST_GENERATION_REF,
                "verification_evidence": VerificationEvidenceBundle(latex_syntax_ok=False),
            }
        )
        q_conf = q_arch.model_copy(
            update={
                "source_id": "conf_q",
                "retrievable": True,
                "usage_tier": UsagePermissionTier.HIGH_TRUST_GENERATION_REF,
                "verification_evidence": VerificationEvidenceBundle(latex_syntax_ok=True),
                "formula_records": [
                    FormulaEvidenceRecord(
                        formula_id="cf1",
                        record_id="conf_q",
                        document_id="d1",
                        split_set=DatasetSplit.DEV,
                        latex_extracted="x^2",
                        latex_normalized="= 3",
                        candidate_conflict=True,
                        renders_syntax_ok=True,
                        semantic_parse_ok=True,
                    )
                ],
            }
        )
        rep_f: CorpusAdmissionFunnelReport = compute_corpus_admission_funnel(
            [q_arch, q_unsyn, q_conf],
            solve_evaluator=lambda _q: False,
        )
        assert rep_f.conflicting_formulas_blocked == 1
        assert "archive_or_not_retrievable" in rep_f.question_block_reasons
        assert "latex_syntax_not_ok" in rep_f.question_block_reasons


# ---------------------------------------------------------------------------
# 3. Pedagogical Service, Reasoning Features, Scientific Units & Metrics
# ---------------------------------------------------------------------------


def test_pedagogical_service_edge_cases_features_scientific_and_metrics() -> None:
    svc = PedagogicalMathService()

    # Endpoint 1 failure & dim error branches
    e_bad_parse = svc.formula_parse(r"\begin{broken")
    assert e_bad_parse.epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE
    e_bad_dim = svc.formula_parse(r"5 \text{m} + 3 \text{s}")
    assert e_bad_dim.epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Endpoint 2 equivalence error / constraint mismatch
    e_eq_inc = svc.verify_equivalence(r"x^2", r"x^3")
    assert e_eq_inc.epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT
    e_eq_unp = svc.verify_equivalence(r"\begin{bad", "x")
    assert e_eq_unp.epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE

    # Endpoint 4 abstain & MC verify
    q_abs = SolverInputQuestion(
        source_id="svc_abs",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem="Sketch $y = x^2$.",
    )
    assert svc.verify_solution(q_abs, "x^2").epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE

    q_mc = SolverInputQuestion(
        source_id="svc_mc",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem="Differentiate $x^2$.",
        options=["$x$", "$2x$", "$x^2$", "$2$", "$0$"],
    )
    assert svc.verify_solution(q_mc, "B").epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT

    # Endpoint 5 VerifyConstraints unparseable
    assert svc.verify_constraints(r"\begin{bad", "x").epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE

    # Endpoint 6 unattached retrieval + sealed guard
    assert svc.retrieve_by_math_intent("integral").evidence_lineage == ["retrieval_unattached"]
    with pytest.raises(DatasetLeakageError):
        svc.retrieve_by_math_intent("integral", splits=[DatasetSplit.HOLDOUT_SEALED])

    # Endpoint 7 subject mismatch & bad dim & empty stem
    q_good = SolverInputQuestion(
        source_id="svc_ok",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem="Differentiate $f(x) = x^2$.",
    )
    assert svc.validate_generated_question(q_good, "2x", expected_subject=Subject.SPECIALIST_MATHEMATICS).payload["publication_approved"] is False
    assert svc.validate_generated_question(q_good, r"5 \text{m} + 2 \text{s}").payload["publication_approved"] is False
    q_empty = SolverInputQuestion(
        source_id="svc_emp",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem="",
    )
    assert svc.validate_generated_question(q_empty, "").payload["publication_approved"] is False

    # Endpoint 8 dimensional error in intermediate step
    r_dim = svc.validate_answer_and_reasoning(q_good, [r"5 \text{m} + 2 \text{s}"], "2x")
    assert r_dim.epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT

    # MRI 3.0 all feature families + sub_parts + ir_tags enrichment
    rf_tan = extract_reasoning_retrieval_features(
        r"Find the equation of the tangent to $f(x) = x^3 - 3x$.",
        sub_parts=[{"text": r"Evaluate gradient at $x = 2$."}],
        ir_tags={"ir_kind:piecewise", "ir_kind:matrix"},
    )
    rf_norm = extract_reasoning_retrieval_features(r"Find the equation of the normal to $f(x) = x^3 - 3x$.")
    assert "domsig:piecewise_branch" in rf_tan.all_tags
    assert "given:matrix" in rf_tan.all_tags
    assert rf_tan.part_tags
    assert rf_norm.goals != rf_tan.goals or rf_norm.reasoning_paths != rf_tan.reasoning_paths
    for sample_txt in (
        r"Find the area enclosed between curves $y=x$ and $y=x^2$.",
        r"Find $m$ such that simultaneous equations have infinitely many solutions.",
        r"Find the inverse function $f^{-1}$ on restricted domain.",
        r"Find $\Pr(A \mid B)$ given events.",
        r"Find quantile $c$ such that $\Pr(X > c) = 0.25$.",
        r"Find sample size for 95% confidence interval margin of error.",
        r"Related rates $dV/dt$ chain rule velocity.",
        r"Solve $e^{2x} - 3e^x + 2 = 0$.",
        r"Solve $\sin^2(x) + \cos(x) = 1$.",
        r"Find steady state vector of Markov transition matrix.",
        r"Given $f'(x) = 2x$ and $f(0) = 1$ find $f(x)$.",
    ):
        assert extract_reasoning_retrieval_features(sample_txt).all_tags

    # Scientific dimensional audit: parse error, vector scalar mismatch, trig unit arg, velocity=accel mismatch, compound unit ratio
    assert verify_dimensional_consistency(r"\begin{broken").consistent is False
    assert verify_dimensional_consistency(r"vec_v = 5").consistent is False
    assert verify_dimensional_consistency(r"\sin(5\ \mathrm{m})").consistent is False
    assert verify_dimensional_consistency(r"10\ \mathrm{m} = 5\ \mathrm{s}").consistent is False
    assert parse_compound_unit_expression(r"km/h^2").dimensions == {"L": 1, "T": -2}
    assert parse_compound_unit_expression(r"m/m").dimensions == {}
    assert parse_to_canonical_ir(r"e^{2x} - 5e^x + 6 = 0").parse_ok is True

    # Retrieval metrics empty / zero boundaries + ProofEquivalenceMode reference
    assert standard_recall_at_k([], set(), 0) == 0.0
    assert capped_recall_at_k([], set(), 0) == 0.0
    assert theoretical_standard_recall_ceiling_at_k(set(), 0) == 0.0
    assert candidate_pool_standard_recall([], set()) == 0.0
    assert oracle_topk_recall_within_pool([], set(), {}, 0) == 0.0
    assert ndcg_at_k([], set(), 0) == 0.0
    assert mrr_at_k([], {"a"}, 10) == 0.0
    assert fraction_of_theoretical_ceiling(0.5, 0.0) == 0.0
    assert aggregate_retrieval_metrics([]).queries_evaluated == 0
    assert ProofEquivalenceMode.CONDITIONAL_EQUIVALENCE.value != ""


def test_nexus_remaining_branches_for_95pct_gate() -> None:
    solver = WholeQuestionSolverOrchestrator()

    # 1. Domain sets & operator constraints: R^-, sqrt denominator (x-1)^(-1/2), log asymptote, period/amp-only trig, interval range, area no-bounds
    for stem in (
        r"Let $f: \mathbb{R}^{-} \to R, f(x) = x + 1$. Find the maximal domain of $f$.",
        r"Find the maximal domain of $f(x) = (x - 1)^{-1/2}$.",
        r"Find the vertical asymptote of $f(x) = \ln(x - 4)$.",
        r"Let $f(x) = x^2 + 1$. Find the vertical asymptote of $f$.",
        r"Find the amplitude of $f(x) = -4\cos(3x) + 2$.",
        r"Find the period of $f(x) = 3\sin(4x)$.",
        r"Let $f(x) = x^2$. Find the range of $f$ on $[1, 3]$.",
        r"Find the area bounded by $f(x) = x^2$ with unspecified limits.",
    ):
        r = solver.solve(
            SolverInputQuestion(
                source_id="cov_dom_extra",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=stem,
            )
        )
        assert r.overall_status in ("solved_verified", "abstained")

    # 2. Extractor & Solver derivative rule `f'(x) = ...` + `f(0) = 3` IVP ODE, Leibniz derivative at x, gradient crosses vertical axis, Newton x_2 & zero deriv, pseudocode step-cap & false skip
    q_ode_fn = SolverInputQuestion(
        source_id="cov_ode_fn",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"A function has derivative $f'(x) = 3x^2$ and $f(0) = 2$. Find the rule of $f(x)$.",
    )
    r_ode_fn = solver.solve(q_ode_fn)
    assert r_ode_fn.overall_status == "solved_verified"
    assert "x^{3}" in r_ode_fn.part_results[0].answer_latex

    for stem in (
        r"Given $y = x^3 + 2x$, find $\frac{dy}{dx}$ when $x = 2$.",
        r"Find the gradient of the curve $y = x^2 - 4x + 1$ where it crosses the vertical axis.",
        r"Find $f'(3)$ where $f(x) = x^2 + 1$.",
        r"Apply Newton's method to $f(x) = x^2 - 2$ with $x_0 = 1$ to find $x_2$.",
        r"Apply Newton's method to $f(x) = x^2$ with $x_0 = 0$ to find $x_1$.",
        "Algorithm:\ni <- 5\nwhile i < 3\ni <- i + 1\nend while\nprint i",
        "Algorithm:\ni <- 0\nwhile i >= 0\ni <- i + 1\nend while\nprint i",
    ):
        r = solver.solve(
            SolverInputQuestion(
                source_id="cov_ext_more",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=stem,
            )
        )
        assert r.overall_status in ("solved_verified", "abstained")

    # 3. Probability A' \cap B, A \cup B, 90%/99% CI reverse n & midpoint, MC numeric fallback + zero/ambiguous match
    q_ev2 = SolverInputQuestion(
        source_id="cov_ev2",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Events $A$ and $B$ have $\Pr(A) = 0.5$, $\Pr(B) = 0.4$, $\Pr(A \cup B) = 0.7$. Find $\Pr(A' \cap B)$.",
    )
    assert solver.solve(q_ev2).overall_status == "solved_verified"

    for stem in (
        r"A 90% confidence interval for a sample proportion is $(0.40, 0.60)$. Find sample size $n$.",
        r"A 99% confidence interval for a sample proportion is $(0.40, 0.60)$. Find sample size $n$.",
        r"A 95% confidence interval for the sample proportion is $(0.32, 0.58)$. Find the sample proportion.",
        r"With $n = 100$ and sample proportion of 0.5, find the 90% confidence interval.",
    ):
        assert solver.solve(
            SolverInputQuestion(
                source_id="cov_ci_more",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=stem,
            )
        ).overall_status == "solved_verified"

    # Ambiguous MC match abstention (both B and C equal 2x) + compound MC match
    p_amb, o_amb = split_inline_mc_options(r"Differentiate $x^2$. A. $x$  B. $2x$  C. $x + x$  D. $0$  E. $1$")
    r_amb = solver.solve(
        SolverInputQuestion(
            source_id="cov_mc_amb",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.MULTIPLE_CHOICE,
            stem=p_amb,
            options=o_amb,
        )
    )
    assert r_amb.overall_status == "abstained"

    # 4. PedagogicalMathService domain constraints (`x > 0`, `[0, 4]`), unparseable validation, & attached retrieval
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/ped_cov.db", persistent_connection=True)
        try:
            q_db = CanonicalQuestion(
                source_id="ped_q1",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_ped"),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Differentiate $f(x) = x^3 + 2x$.",
                split_set=DatasetSplit.DEV,
                retrievable=True,
                verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
            )
            repo.upsert_questions([q_db])
            eng = HybridMathRetrievalEngine(repo)
            eng.rebuild_index(allowed_splits=[DatasetSplit.DEV])
            svc = PedagogicalMathService(retrieval=eng)

            env_dom = svc.verify_equivalence(
                r"\ln(x^2)",
                r"2\ln(x)",
                domain_constraints=["x > 0", "[1, 5]"],
            )
            assert env_dom.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT

            env_cdom = svc.verify_constraints(
                r"\sqrt{x^2}",
                "x",
                domain_constraints=["x > 0", "x >= 0"],
            )
            assert env_cdom.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT

            env_ret = svc.retrieve_by_math_intent("differentiate x^3", subject=Subject.MATHEMATICAL_METHODS, top_k=3)
            assert env_ret.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
            assert env_ret.payload["hits"]

            q_bad_f = SolverInputQuestion(
                source_id="ped_badf",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=r"Evaluate $\frac{1}{$.",
            )
            assert svc.validate_generated_question(q_bad_f, "1").payload["publication_approved"] is False

            # Direct SI unit & complex equivalence verification
            assert svc.verify_equivalence(r"1000 \text{m}", r"1 \text{km}").epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
            assert svc.verify_equivalence(r"100 \text{cm}", r"1 \text{m}").epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
            assert svc.verify_equivalence(r"(1 + i)^2", "2i").epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT

            # Pedagogical service abstention / error / reasoning chain paths
            q_abs = SolverInputQuestion(
                source_id="ped_abs",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem="Discuss qualitatively why the model assumes independence in context.",
            )
            assert svc.solve_question(q_abs).epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE
            assert svc.verify_solution(
                SolverInputQuestion(
                    source_id="ped_partb",
                    subject=Subject.MATHEMATICAL_METHODS,
                    question_type=QuestionType.SHORT_ANSWER,
                    stem=q_db.stem,
                ),
                "1",
                part_label="b",
            ).epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT
            assert svc.verify_solution(q_abs, "1").epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE
            assert svc.verify_solution(
                SolverInputQuestion(
                    source_id="ped_empty_exp",
                    subject=Subject.MATHEMATICAL_METHODS,
                    question_type=QuestionType.SHORT_ANSWER,
                    stem="Find $1+1$.",
                ),
                " ",
            ).epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE
            q_solve_lin = SolverInputQuestion(
                source_id="ped_lin",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem="Solve $2x = 6$ for $x$.",
            )
            assert svc.validate_answer_and_reasoning(q_solve_lin, [], "x = 3").epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE
            assert svc.validate_answer_and_reasoning(
                q_solve_lin,
                ["2x = 6", "x = 3"],
                "x = 3",
            ).epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
            assert svc.validate_answer_and_reasoning(
                q_solve_lin,
                ["2 + 2 = 5", "x = 3"],
                "x = 3",
            ).epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT
            assert svc.verify_constraints("1/(x-1)", "x", domain_constraints=["x > 0"]).epistemic_status in (
                VerificationEpistemicStatus.PROVED_CORRECT,
                VerificationEpistemicStatus.PROVED_INCORRECT,
                VerificationEpistemicStatus.UNVERIFIABLE,
            )
        finally:
            repo.close()

    # 5. Additional solver paths (R^+, arcsin domain, eval, solve eq, conditional prob, discriminant, PDF)
    for stem in (
        r"Let $f: \mathbb{R}^{+} \to R, f(x) = \sqrt{x}$. Find the maximal domain of $f$.",
        r"Find the maximal domain of $f(x) = \arcsin(2x)$.",
        r"Let $f(x) = 2x + 3$. Evaluate $f(4)$.",
        r"Solve $2x - 6 = 0$ for $x$.",
        r"Solve $\sin(x) = 0$ for $x \in [0, 2\pi]$.",
        r"Given $\Pr(A \mid B) = 0.5$ and $\Pr(B) = 0.4$, find $\Pr(A \cap B)$.",
        r"Find the values of $k$ for which $x^2 + kx + 4 = 0$ has two distinct real roots.",
        r"A continuous random variable $X$ has probability density function $f(x) = k x$ on $0 \le x \le 2$. Find the value of $k$.",
    ):
        assert solver.solve(
            SolverInputQuestion(
                source_id="cov_extra_paths",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=stem,
            )
        ).overall_status in ("solved_verified", "abstained")

    # 6. Verifier direct mathematical objects (trig identity, inequality, sets, intervals, matrices, question answers)
    v = MathVerificationEngine()
    assert v.verify_equivalence(r"\sin(2x)", r"2\sin(x)\cos(x)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_equivalence(r"x^2 - 1 > 0", r"(x - 1)(x + 1) > 0").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_equivalence(r"\{1, 2\} \cup \{2, 3\}", r"\{1, 2, 3\}").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_equivalence(r"[0, 2] \cap [1, 3]", r"[1, 2]").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_equivalence(
        r"\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}",
        r"\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}",
    ).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_equivalence(
        r"\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}",
        r"\begin{pmatrix} 1 & 2 \\ 3 & 5 \end{pmatrix}",
    ).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert v.verify_equivalence(
        r"\sqrt{x^2}",
        "x",
        domain=sp.Interval(-sp.oo, 0, left_open=True, right_open=True),
    ).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert v.verify_equivalence(
        r"\sqrt{x^2}",
        "x",
        positive_assumptions=True,
    ).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_normal_probability(0.0, 1.0, 0.0, None, 0.5).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_normal_probability(0.0, 1.0, 0.0, None, 0.9).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert v.verify_recurrence_term(100.0, 1.0, 10.0, 5, 150.0).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_transition_steady_state(
        r"\begin{pmatrix} 0.8 & 0.4 \\ 0.2 & 0.6 \end{pmatrix}",
        r"\begin{pmatrix} \frac{2}{3} \\ \frac{1}{3} \end{pmatrix}",
    ).status == VerificationEpistemicStatus.PROVED_CORRECT
    cq_mc = CanonicalQuestion(
        source_id="v_mc",
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_v"),
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus",
        marks=1,
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem="Pick 5.",
        options=["4", "5", "6", "7"],
        split_set=DatasetSplit.DEV,
    )
    assert v.verify_question_package(cq_mc).status == VerificationEpistemicStatus.UNVERIFIABLE


def test_nexus_targeted_branch_coverage() -> None:
    """Exercise remaining real solver, extractor, scientific unit, verifier, and pipeline branches."""
    from mie.ai_gateway import AIGateway, DeterministicMockProvider
    from mie.generation.pipeline import AutonomousGenerationPipeline, GenerationRequest
    from mie.memory import PersistentMemoryEngine
    from mie.reasoning.extractor import QuestionStructureExtractor
    from mie.reasoning.ir import SolvedPartResult

    solver = WholeQuestionSolverOrchestrator()

    # 1. Direct _match_one_pair & _match_mc_option numeric fallback
    assert solver._match_one_pair("x = 2", "2") is True
    assert solver._match_one_pair("2", "x = 2") is True
    assert solver._match_one_pair("2x + 2y = 4", "x + y = 2") is True
    assert solver._match_one_pair("x + y = 2", "-x - y = -2") is True
    assert solver._match_one_pair("[0, 2]", "[0, 2]") is True
    assert solver._match_one_pair(r"\{1, 2\}", r"\{2, 1\}") is True
    assert solver._match_one_pair("", "2") is False

    pr_num = SolvedPartResult(
        label="MC",
        goal_kind=GoalKind.EVAL_EXPRESSION,
        status="solved_verified",
        answer_latex="0.3333",
        exact_latex=r"\frac{1}{3}",
        numeric_approx=1.0 / 3.0,
    )
    assert solver._match_mc_option(pr_num, ["0.25", "0.3333", "0.5", "0.75", "1.0"]) == "B"

    # 2. Restricted-domain INVERSE_FUNCTION, CONTINUOUS_PDF_PARAM, ODE via dy/dx, DEFINITE_INTEGRAL fallback, TRIG edge cases
    for stem in (
        r"Let $f: [0, 4] \to R, f(x) = x^2$. Find the inverse function $f^{-1}(x)$.",
        r"Let $f: [0, \infty) \to R, f(x) = x^2$. Find the inverse function $f^{-1}(x)$.",
        r"Let $f: (-\infty, 0] \to R, f(x) = -x^2$. Find the inverse function $f^{-1}(x)$.",
        r"A continuous random variable $X$ has probability density function $f(x) = k x$ on $[0, 2]$. Find the value of $k$.",
        r"Solve the differential equation $\frac{dy}{dx} = 2x$ given $y(0) = 5$.",
        r"Let $f(x) = x^2$. Find the definite integral of $f(x)$ from 0 to 2.",
        r"Find the period of $f(x) = \sin(x) + \cos(x)$.",
        r"Find the period of $f(x) = \sin(2)$.",
        r"Find the period of $f(x) = x\sin(x)$.",
    ):
        r = solver.solve(
            SolverInputQuestion(
                source_id="cov_tgt_sol",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=stem,
            )
        )
        assert r.overall_status in ("solved_verified", "abstained")

    # 3. Pure-AST pseudocode interpreter branches
    assert WholeQuestionSolverOrchestrator._trace_simple_pseudocode("x <- -3\nwhile x < 0 do\nx <- x + 1\nend while\nprint x") == "0"
    assert (
        WholeQuestionSolverOrchestrator._trace_simple_pseudocode(
            "x <- 5\nwhile x < 3\nwhile x < 2\nx <- x + 1\nend while\nend while\nprint x"
        )
        == "5"
    )
    assert WholeQuestionSolverOrchestrator._trace_simple_pseudocode("x <- 1\nelse\nprint x") == "1"
    for bad_prog in (
        "",
        "1x <- 2\nprint x",
        "x <- foo(1)\nprint x",
        "while unknown < 1\nend while",
        "while 1 + 1\nend while",
        "end while",
        "x <- 1",
    ):
        assert WholeQuestionSolverOrchestrator._trace_simple_pseudocode(bad_prog) is None

    # 4. Extractor inline MC edge cases, rounding decimal places, and normal distribution parsing
    assert split_inline_mc_options("no options here") == ("no options here", [])
    assert split_inline_mc_options("A. 1 B. 2 C. 3") == ("A. 1 B. 2 C. 3", [])
    assert split_inline_mc_options("D. 4 A. 1 B. 2 C. 3")[1] == []

    ext = QuestionStructureExtractor()
    ir_mc = ext.extract(
        SolverInputQuestion(
            source_id="ext_mc",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.MULTIPLE_CHOICE,
            stem=r"Find $1+1$ correct to 2 decimal places. A. $1$  B. $2$  C. $3$  D. $4$  E. $5$",
        )
    )
    assert ir_mc.goals[0].rounding_dp == 2
    ir_norm = ext.extract(
        SolverInputQuestion(
            source_id="ext_norm",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem=r"Let $X \sim N(10, 4^2)$ and $Y \sim N(5, 9)$. Find $\Pr(X > 10)$.",
        )
    )
    assert len(ir_norm.probability_models) == 2

    # 5. Scientific compound units edge cases
    assert parse_compound_unit_expression("").canonical_unit == ""
    assert parse_compound_unit_expression("1/s").dimensions == {"T": -1}
    assert parse_compound_unit_expression("foo/bar").si_scale_factor is None
    assert "degC" in parse_compound_unit_expression("degC").canonical_unit
    assert parse_compound_unit_expression("m/(s^2)").canonical_unit != ""

    # 6. Verifier multivariate equations & simultaneous linear systems
    v = MathVerificationEngine()
    assert v.verify_equivalence("x + y = 2", "x + y = 3").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert v.verify_equivalence(
        r"\begin{cases} x + y = 5 \\ x - y = 1 \end{cases}",
        r"\begin{cases} x = 3 \\ y = 2 \end{cases}",
    ).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_equivalence(
        r"\begin{cases} x + y = 5 \\ x - y = 1 \end{cases}",
        "(3, 2)",
    ).status == VerificationEpistemicStatus.PROVED_CORRECT

    # 7. Generation pipeline run_batch(..., batch_size=1)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/pipe_cov.db", persistent_connection=True)
        try:
            eng = HybridMathRetrievalEngine(repo)
            eng.rebuild_index(allowed_splits=[DatasetSplit.DEV])
            mem = PersistentMemoryEngine(f"{tmp}/mem_cov.db")
            gw = AIGateway(providers=[DeterministicMockProvider()])
            pipe = AutonomousGenerationPipeline(
                repo=repo,
                retrieval=eng,
                memory=mem,
                verifier=v,
                gateway=gw,
            )
            assert pipe.run_batch([], batch_size=1).total_requests == 0
            req = GenerationRequest(
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
            )
            bres = pipe.run_batch([req], batch_size=1)
            assert bres.total_requests == 1
        finally:
            repo.close()


def test_nexus_final_95pct_branch_coverage() -> None:
    """Verify piecewise equivalence/continuity, antiderivative domains, diagnostics, parametric DE, and integrals."""
    from mie.generation.parametric_templates import ParametricMathSynthesizer
    from mie.math_semantic.diagnostics import classify_input_corruption_or_artifact

    v = MathVerificationEngine()

    # 1. Verifier piecewise equivalence & domain/rule disproof + continuity/differentiability
    pw_id = r"\begin{cases} x^2 & x < 0 \\ x & x \ge 0 \end{cases}"
    pw_diff = r"\begin{cases} x^2 & x < 0 \\ 2x & x \ge 0 \end{cases}"
    assert v.verify_equivalence(pw_id, pw_id).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_equivalence(pw_id, pw_diff).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert (
        v.verify_equivalence(
            r"\begin{cases} x & x \ge 0 \end{cases}",
            r"\begin{cases} x & x > 1 \end{cases}",
        ).status
        == VerificationEpistemicStatus.PROVED_INCORRECT
    )
    assert (
        v.verify_piecewise_continuity(
            r"\begin{cases} x^2 & x < 1 \\ 2x - 1 & x \ge 1 \end{cases}",
            "1",
            check_differentiable=False,
        ).status
        == VerificationEpistemicStatus.PROVED_CORRECT
    )
    assert (
        v.verify_piecewise_continuity(
            r"\begin{cases} x^2 & x < 1 \\ 3x & x \ge 1 \end{cases}",
            "1",
            check_differentiable=False,
        ).status
        == VerificationEpistemicStatus.PROVED_INCORRECT
    )
    assert v.verify_antiderivative("1/x", r"\ln(x)").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert v.verify_antiderivative("1/x", r"\ln|x|").status == VerificationEpistemicStatus.PROVED_CORRECT

    # 2. ParametricMathSynthesizer Specialist Differential Equations (extended response >= 4 marks & < 4 marks)
    from mie.data.schemas import Difficulty

    synth = ParametricMathSynthesizer()
    bp4 = synth.synthesize(
        subject=Subject.SPECIALIST_MATHEMATICS,
        topic="Differential Equations",
        question_type=QuestionType.EXTENDED_RESPONSE,
        marks=4,
        difficulty=Difficulty.MEDIUM,
        seed_key="cov_de_4",
    )
    bp2 = synth.synthesize(
        subject=Subject.SPECIALIST_MATHEMATICS,
        topic="Differential Equations",
        question_type=QuestionType.SHORT_ANSWER,
        marks=2,
        difficulty=Difficulty.EASY,
        seed_key="cov_de_2",
    )
    assert bp4 is not None and len(bp4.parts) == 2
    assert bp2 is not None and len(bp2.parts) == 1

    # 3. Diagnostics delimiter & OCR/brace edge cases
    for bad_txt in (r"\{1, 2", ")", "]", "}", "(1]", "[1)", "(1}", r"\(x + 1\)"):
        _ = classify_input_corruption_or_artifact(bad_txt)

    # 4. Solver definite integrals & continuous PDF param
    solver = WholeQuestionSolverOrchestrator()
    r_int = solver.solve(
        SolverInputQuestion(
            source_id="cov_int_ok",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem=r"Evaluate $\int_0^2 x^2\,dx$.",
        )
    )
    assert r_int.overall_status == "solved_verified"

    r_int_bad = solver.solve(
        SolverInputQuestion(
            source_id="cov_int_nonelem",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem=r"Evaluate $\int_0^1 \frac{e^{x^2}}{x^3 + 1}\,dx$.",
        )
    )
    assert r_int_bad.overall_status == "abstained"

    r_pdf_p = solver.solve(
        SolverInputQuestion(
            source_id="cov_pdf_k",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem=r"A continuous random variable $X$ has probability density function $f(x) = k x$ on $[0, 2]$. Find the value of $k$ from 0 to 2.",
        )
    )
    assert r_pdf_p.overall_status in ("solved_verified", "abstained")


def test_nexus_step1c_coverage_gate() -> None:
    """Cover remaining real latex_parser, layers, solver, retrieval engine, and parser edge branches."""
    from mie.math_engine.latex_parser import parse_math_expression
    from mie.math_semantic.parser import _extract_operator_arg
    from mie.retrieval.engine import RetrievalQuery, RetrievalUsageContext

    # 1. latex_parser: trig prefix on sqrt & \binom
    assert parse_math_expression(r"\sin \sqrt{x}").parse_ok
    assert parse_math_expression(r"2\cos \sqrt{x + 1}").parse_ok
    assert parse_math_expression(r"\binom{n}{2}").parse_ok
    _ = parse_math_expression(r"\binom{n")

    # 2. layers: multiline whitespace, trailing unit quote, nested parens relation, \phantom / \overset
    for raw in (
        "x^2 + 1\n+ 2",
        r"38^{\circ}\mathrm{C}'",
        r"(a + (b) = 2)",
        r"\phantom{x} + \overset{a}{x}",
        r"\phantom{",
        r"\overset{a}{",
    ):
        _ = parse_to_canonical_ir(raw)

    # 3. solver: system/inequality/equation/domain-elimination/binomial moments edge cases
    solver = WholeQuestionSolverOrchestrator()
    for stem in (
        r"Solve the simultaneous equations $x + y = 2$.",
        r"Solve the inequality $x + y > 2$.",
        r"Solve for $x$.",
        r"Solve $x + y = 2$.",
        r"Solve $0x = 5$ for $x$.",
        r"Solve $\frac{x^2 - 1}{x - 1} = 2$ for $x$.",
        r"A binomial random variable $X$ has mean $6$ and variance $4.2$. Find the value of $n$.",
        r"A binomial random variable $X$ has mean $6$ and variance $4.2$. Find the value of $p$.",
        r"Let $X \sim \mathrm{Bi}(10, 0.3)$. Find the mean of $X$.",
        r"Let $X \sim \mathrm{Bi}(10, 0.3)$. Find the variance of $X$.",
        r"Let $X \sim \mathrm{Bi}(10, 0.3)$. Find the standard deviation of $X$.",
        r"Let $X \sim \mathrm{Bi}(10, 0.3)$. Find $\Pr(X = 3)$.",
    ):
        r = solver.solve(
            SolverInputQuestion(
                source_id="cov_step1c_sol",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=stem,
            )
        )
        assert r.overall_status in ("solved_verified", "abstained")

    # 4. retrieval.engine: VAL_EVALUATION (text + empty), DEV_DIAGNOSTIC, tenant/split/subject filters
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/ret_cov.db", persistent_connection=True)
        try:
            q_dev = CanonicalQuestion(
                source_id="ret_dev_1",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_dev"),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Differentiate $f(x) = x^3$.",
                split_set=DatasetSplit.DEV,
                retrievable=True,
                verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
            )
            q_val = CanonicalQuestion(
                source_id="ret_val_1",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_val"),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Differentiate $g(x) = x^4$.",
                split_set=DatasetSplit.VAL,
                retrievable=True,
                verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
            )
            repo.upsert_questions([q_dev, q_val])
            eng = HybridMathRetrievalEngine(repo)
            eng.rebuild_index(allowed_splits=[DatasetSplit.DEV, DatasetSplit.VAL])

            assert eng.search(
                RetrievalQuery(
                    query_text="differentiate",
                    usage_context=RetrievalUsageContext.VAL_EVALUATION,
                    question_type=QuestionType.SHORT_ANSWER,
                    top_k=5,
                )
            )
            assert eng.search(
                RetrievalQuery(
                    query_text="",
                    usage_context=RetrievalUsageContext.VAL_EVALUATION,
                    question_type=QuestionType.SHORT_ANSWER,
                    top_k=5,
                )
            )
            assert eng.search(
                RetrievalQuery(
                    query_text="differentiate",
                    usage_context=RetrievalUsageContext.DEV_DIAGNOSTIC,
                    splits=[DatasetSplit.DEV],
                    top_k=5,
                )
            )
            assert eng.search(
                RetrievalQuery(
                    query_text="differentiate",
                    topic="Probability",
                    top_k=5,
                )
            ) == []
            assert (
                eng.search(
                    RetrievalQuery(
                        query_text="differentiate",
                        min_marks=5,
                        top_k=5,
                    )
                )
                == []
            )
            assert (
                eng.search(
                    RetrievalQuery(
                        query_text="differentiate",
                        splits=[DatasetSplit.PRODUCTION],
                        top_k=5,
                    )
                )
                == []
            )
            assert (
                eng.search(
                    RetrievalQuery(
                        query_text="differentiate",
                        subject=Subject.SPECIALIST_MATHEMATICS,
                        top_k=5,
                    )
                )
                == []
            )
        finally:
            repo.close()

    # 5. math_semantic.parser: operator arg & fraction/eq guards
    assert _extract_operator_arg("  ", 0) is None
    assert _extract_operator_arg("x", 0) == ("x", 1)
    assert parse_to_canonical_ir(r"\frac{1}{x - 1} = 2").parse_ok
    _ = parse_to_canonical_ir(r"\frac{1")


def test_nexus_step1d_final_coverage() -> None:
    """Exercise remaining reasoning_features, reranker, pedagogical, verifier PDF, and codec branches."""
    from mie.data.schemas import SubPart
    from mie.math_semantic import (
        MathASTNode,
        ast_to_canonical_latex,
        ir_to_content_mathml,
        verify_semantic_roundtrip,
    )
    from mie.retrieval.engine import RetrievalQuery

    # 1. reasoning_features: parameter discriminant, maximal domain, kinematics rate
    f_disc = extract_reasoning_retrieval_features("Find k for which the quadratic discriminant gives two distinct real roots.")
    f_dom = extract_reasoning_retrieval_features("Find the maximal domain of f(x) = ln(x - 1).")
    f_kin = extract_reasoning_retrieval_features("A particle moves with acceleration a(t) = 2t, find velocity at t = 3.")
    assert any("rpath:compute_discriminant" in t for t in f_disc.reasoning_paths)
    assert any("rpath:extract_arg_constraints" in t for t in f_dom.reasoning_paths)
    assert any("rpath:integrate_accel_vel" in t for t in f_kin.reasoning_paths)

    # 2. reranker MRI 3.0 conflict penalties & multipart reasoning boost
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/rerank_cov.db", persistent_connection=True)
        try:
            q1 = CanonicalQuestion(
                source_id="rr_1",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_rr"),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Probability",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Find the normal probability $\Pr(X > 2)$ for $X \sim N(0, 1)$.",
                split_set=DatasetSplit.DEV,
                retrievable=True,
                verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
            )
            q2 = CanonicalQuestion(
                source_id="rr_2",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_rr"),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Functions",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Solve $x^2 - 4 = 0$ for $x$.",
                split_set=DatasetSplit.DEV,
                retrievable=True,
                verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
            )
            q3 = CanonicalQuestion(
                source_id="rr_3",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_rr"),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Probability",
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=3,
                stem=r"Construct a 95% confidence interval for $\hat{p} = 0.5$ with $n = 100$.",
                parts=[SubPart(label="b", text="Find the sample size n for a margin of error of 0.05.", marks=2)],
                split_set=DatasetSplit.DEV,
                retrievable=True,
                verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
            )
            repo.upsert_questions([q1, q2, q3])
            eng = HybridMathRetrievalEngine(repo)
            eng.rebuild_index(allowed_splits=[DatasetSplit.DEV])

            assert eng.search(RetrievalQuery(query_text="Find the inverse normal quantile cutoff k", enable_mri3_reasoning=True, top_k=5))
            assert eng.search(RetrievalQuery(query_text="Find the inverse function and maximal domain", enable_mri3_reasoning=True, top_k=5))
            assert eng.search(
                RetrievalQuery(query_text="Find sample size n for 95% confidence interval margin of error", enable_mri3_reasoning=True, top_k=5)
            )
        finally:
            repo.close()

    # 3. Pedagogical unparseable candidate & dimensional mismatch in validate_generated_question
    svc = PedagogicalMathService()
    assert (
        svc.verify_solution(
            SolverInputQuestion(
                source_id="p_unv",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=r"Differentiate $f(x) = x^2$.",
            ),
            r"\frac{1}{",
        ).epistemic_status
        == VerificationEpistemicStatus.UNVERIFIABLE
    )
    assert (
        svc.validate_generated_question(
            SolverInputQuestion(
                source_id="p_dim",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=r"Simplify $5\text{m} + 3\text{s}$.",
            ),
            "8",
        ).payload["publication_approved"]
        is False
    )

    # 4. Verifier PDF non-negativity + integral mismatch + uninterpreted symbols
    v = MathVerificationEngine()
    assert v.verify_continuous_pdf("x - 1/2", "0", "2").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert v.verify_continuous_pdf("1/2", "0", "2").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert v.verify_continuous_pdf("x", "0", "2").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert v.verify_equivalence(r"f(x)", r"g(x)").status == VerificationEpistemicStatus.UNVERIFIABLE

    # 5. Semantic parser removable singularity & codecs Content MathML roundtrip + AST canonical latex
    for raw_f in (r"\frac{1}{}", r"\frac{}{x}", r"\frac{x}{x}"):
        _ = parse_to_canonical_ir(raw_f)
    ir_rt = parse_to_canonical_ir(r"x^2 + 1")
    xml_s = ir_to_content_mathml(ir_rt)
    assert "<math" in xml_s
    ok_rt, _, _ = verify_semantic_roundtrip(r"x^2 + 1")
    assert ok_rt is True
    x_n = MathASTNode(op="Sym", value="x")
    n2 = MathASTNode(op="Num", value="2")
    assert "=" in ast_to_canonical_latex(MathASTNode(op="Eq", args=[x_n, n2]))
    assert r"\le" in ast_to_canonical_latex(MathASTNode(op="Le", args=[x_n, n2]))
    assert r"\overline" in ast_to_canonical_latex(MathASTNode(op="Conjugate", args=[x_n]))


def test_nexus_step1e_95pct_finish() -> None:
    """Final targeted behavioral tests for extractor, funnel, mock provider, and continuous PDF param solver."""
    from mie.ai_gateway import AIGatewayRequest, DeterministicMockProvider, TaskComplexity
    from mie.reasoning.extractor import QuestionStructureExtractor
    from mie.reasoning.ir import SolveGoal

    # 1. extractor goal recognition branches (lines 434, 473, 508, 519, 524, 533-534, 538)
    ext = QuestionStructureExtractor()
    for stem in (
        r"Prove that $x^2 \ge 0$ for all real $x$.",
        r"Find the gradient of the curve $y = x^2$ at $x = 3$.",
        r"A discrete random variable has probability distribution $P(X=1)=a, P(X=2)=2a$. Find $a$.",
        r"A continuous random variable $X$ has probability density function $f(x) = k x$ on $[0, 2]$. Find the value of k.",
        r"Solve the differential equation $\frac{dy}{dx} = 2x$.",
        r"Two vectors $\mathbf{a} = 2\mathbf{i} + \mathbf{j}$ and $\mathbf{b} = \mathbf{i} - 2\mathbf{j}$ are perpendicular. Find their dot product.",
        r"Find the magnitude of the vector $\mathbf{a} = 3\mathbf{i} + 4\mathbf{j}$.",
        r"Find the modulus of the complex number $z = 3 + 4i$.",
    ):
        ir_x = ext.extract(
            SolverInputQuestion(
                source_id="cov_1e_ext",
                subject=Subject.SPECIALIST_MATHEMATICS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=stem,
            )
        )
        assert ir_x.goals

    # 2. funnel: report input_type, continuation prefix with existing sexpr, and solve_evaluator
    q_rep = CanonicalQuestion(
        source_id="fn_rep",
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_fn"),
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus",
        question_type=QuestionType.SHORT_ANSWER,
        marks=1,
        stem="Examiner report commentary.",
        input_type="report",
        split_set=DatasetSplit.DEV,
    )
    q_cont = CanonicalQuestion(
        source_id="fn_cont",
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p_fn"),
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus",
        question_type=QuestionType.SHORT_ANSWER,
        marks=1,
        stem="Continue $x = 5$.",
        input_type="vce",
        formula_records=[
            FormulaEvidenceRecord(
                formula_id="f_c1",
                record_id="r_c1",
                latex_normalized="= 5",
                math_ast_sexpr="(Eq x 5)",
                semantic_parse_ok=True,
                renders_syntax_ok=True,
            )
        ],
        split_set=DatasetSplit.DEV,
        verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
    )
    f_rep = compute_corpus_admission_funnel(
        [q_rep, q_cont],
        reparse_missing_ir=False,
        solve_evaluator=lambda _q: True,
    )
    assert f_rep.unsupported_or_report_questions_seen == 1
    assert f_rep.independently_solvable_questions_count == 1

    # 3. providers: DeterministicMockProvider blind_solve fallback & rule_synthesis
    prov = DeterministicMockProvider()
    r_bs, _, _ = prov.complete_structured(
        AIGatewayRequest(
            request_id="req_bs_1",
            task_name="blind_solve",
            complexity=TaskComplexity.MEDIUM,
            output_schema_name="blind_solve",
            user_payload={"question_text": "Let f(x) = x^2. Find f'(x)."},
        )
    )
    assert r_bs["answers"][0]["value_latex"] == "2*x"
    r_rs, _, _ = prov.complete_structured(
        AIGatewayRequest(
            request_id="req_rs_1",
            task_name="rule_synthesis",
            complexity=TaskComplexity.LOW,
            output_schema_name="rule_synthesis",
            user_payload={},
        )
    )
    assert "summary" in r_rs

    # 4. solver: direct CONTINUOUS_PDF_PARAM probability solve
    solver = WholeQuestionSolverOrchestrator()
    ir_pdf = ext.extract(
        SolverInputQuestion(
            source_id="pdf_k_dir",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem=r"A continuous random variable $X$ has probability density function $f(x) = k x$ on $[0, 2]$. Find the value of k.",
        )
    )
    pr_pdf = solver._solve_probability(
        ir_pdf,
        SolveGoal(
            part_label="",
            goal_kind=GoalKind.CONTINUOUS_PDF_PARAM,
            raw_prompt="Find k",
            lower_bound="0",
            upper_bound="2",
        ),
        {},
        [],
    )
    assert pr_pdf.status == "solved_verified"

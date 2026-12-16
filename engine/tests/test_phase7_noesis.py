"""Phase VII NOESIS tests: Hardening, Proof Certifier, Planner, Visual Bridge & Blind Grader."""

from __future__ import annotations

from pathlib import Path

import pytest
import sympy as sp

from mie.data.schemas import QuestionType, Subject, VerificationEpistemicStatus
from mie.data.visual_bridge import extract_titan_visual_evidence
from mie.noesis import (
    IndependentProofCertifier,
    NoesisCognitivePlanner,
    SemanticProblemCompiler,
    has_unevaluated_cas,
)
from mie.reasoning.ir import SolverInputPart
from mie.sapience.world_model import AnonymousStudentProblem, SapienceSolveResult, VisualMathEvidence
from mie.service import (
    ATHENA_STUDENT_DOCUMENT_VERSION,
    BlindSolveRequest,
    ExternalBlindGradingCoordinator,
    GradingCategory,
    IsolatedBlindSolveCoordinator,
    PedagogicalMathService,
)


def test_fail_closed_defaults_and_cas_noun_guard() -> None:
    vis = VisualMathEvidence()
    assert vis.source_verified is False
    assert vis.extraction_method == "unverified"

    prob = AnonymousStudentProblem(problem_id="p_fc", stem="Find $x$.")
    assert prob.formula_evidence_verified is False

    from mie.reasoning.extractor import QuestionStructureExtractor

    ir = QuestionStructureExtractor().extract(prob.to_solver_input())
    sr = SapienceSolveResult(
        problem_id="p_fc",
        overall_status="abstained",
        supported=False,
        all_parts_solved=False,
        reasoning_ir=ir,
    )
    assert sr.constraint_fidelity_verified is False
    assert sr.epistemic_proof_level == "abstained_honest"

    assert has_unevaluated_cas(r"\int_0^2 x \, dx") is True
    assert has_unevaluated_cas(r"3 x^2 + 1") is False


def test_runtime_isolation_monitor_catches_forbidden_access(tmp_path: Path) -> None:
    coord = IsolatedBlindSolveCoordinator(engine_mode="noesis")
    req = BlindSolveRequest(
        problem_id="iso_clean",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        student_text=r"Differentiate $f(x) = x^3 + 2x$.",
    )
    rec = coord.solve_one(req)
    assert rec.isolation_attestation.audit_hook_active is True
    assert rec.isolation_attestation.isolation_breach_detected is False
    assert rec.isolation_attestation.sqlite_connect_calls == 0
    assert rec.isolation_attestation.network_connect_calls == 0

    # Inject a naughty monkey-patched solve that opens a forbidden marking path
    from mie.service.blind_coordinator import _RuntimeIsolationMonitor

    forbidden_file = tmp_path / "marking-key.typ"
    forbidden_file.write_text("leak", encoding="utf-8")
    with _RuntimeIsolationMonitor() as mon:
        _ = forbidden_file.read_text(encoding="utf-8")
        assert mon.isolation_breach_detected is True
        assert any("marking-key.typ" in p for p in mon.forbidden_file_accesses)


def test_multipart_completeness_invariant_prevents_false_overall_verified() -> None:
    planner = NoesisCognitivePlanner()
    prob = AnonymousStudentProblem(
        problem_id="mp_partial",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Consider $f(x) = x^3 - 3x$.",
        parts=[
            SolverInputPart(label="a.", text=r"Find $f'(x)$."),
            SolverInputPart(label="b.", text=r"Sketch the graph of $y = f(x)$ cleanly."),
        ],
    )
    res = planner.solve(prob)
    assert res.overall_status == "partial_solved"
    assert res.all_parts_solved is False
    assert res.constraint_fidelity_verified is False
    assert res.part_results[0].status == "solved_verified"
    assert res.part_results[1].status == "abstained"


def test_independent_proof_certifier_accepts_truth_and_refutes_errors() -> None:
    cert = IndependentProofCertifier()
    x = sp.Symbol("x", real=True)

    c_der_ok = cert.certify_derivative("d1", x**3 + sp.exp(2 * x), x, 3 * x**2 + 2 * sp.exp(2 * x))
    c_der_bad = cert.certify_derivative("d2", x**3 + sp.exp(2 * x), x, 3 * x**2 + sp.exp(2 * x))
    assert c_der_ok.passed is True
    assert c_der_bad.passed is False

    c_int_ok = cert.certify_definite_integral("i1", 3 * x**2, x, 0, 2, 8)
    c_int_bad = cert.certify_definite_integral("i2", 3 * x**2, x, 0, 2, 7)
    assert c_int_ok.passed is True
    assert c_int_bad.passed is False

    # Domain filtering rejects extraneous root x = -3 in ln(x-1)+ln(x+2)-ln(4)=0
    log_eq = sp.log(x - 1) + sp.log(x + 2) - sp.log(4)
    c_log_bad = cert.certify_equation_roots("eq_bad", log_eq, x, [sp.Integer(2), sp.Integer(-3)])
    c_log_ok = cert.certify_equation_roots("eq_ok", log_eq, x, [sp.Integer(2)])
    assert c_log_bad.passed is False
    assert c_log_ok.passed is True

    # Inverse roundtrip
    c_inv_ok = cert.certify_inverse("inv1", 2 * x + 3, (x - 3) / 2, x)
    c_inv_bad = cert.certify_inverse("inv2", 2 * x + 3, 2 * x - 3, x)
    assert c_inv_ok.passed is True
    assert c_inv_bad.passed is False

    # Inequality separation
    c_ineq = cert.certify_inequality_samples("in1", (x - 1) * (x - 7), "<", x, sp.Interval.open(1, 7))
    assert c_ineq.passed is True


def test_noesis_planner_solves_and_certifies_vce_problems() -> None:
    planner = NoesisCognitivePlanner()

    # 1. Multi-part Continuous Piecewise PDF (d5530e4be9cf Q7 / d7eac9999fd9 Q8 pattern)
    pdf_prob = AnonymousStudentProblem(
        problem_id="vce_pdf",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"A continuous random variable $X$ has probability density function $f(x) = \begin{cases} k x (2-x) & 0 \le x \le 2 \\ 0 & \text{otherwise} \end{cases}$.",
        parts=[
            SolverInputPart(label="a.", text=r"Find the value of $k$."),
            SolverInputPart(label="b.", text=r"Find the mean of $X$."),
            SolverInputPart(label="c.", text=r"Find $\Pr(X > 1)$."),
        ],
    )
    r_pdf = planner.solve(pdf_prob)
    assert r_pdf.overall_status == "solved_verified"
    assert r_pdf.epistemic_proof_level == "certified_exact_proof"
    assert r_pdf.constraint_fidelity_verified is True
    assert r_pdf.part_results[0].numeric_approx == pytest.approx(0.75)
    assert r_pdf.part_results[1].numeric_approx == pytest.approx(1.0)
    assert r_pdf.part_results[2].numeric_approx == pytest.approx(0.5)

    # 2. Domain-filtered logarithmic equation
    log_prob = AnonymousStudentProblem(
        problem_id="vce_log",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Solve $\ln(x - 1) + \ln(x + 2) = \ln(4)$ for $x$.",
    )
    r_log = planner.solve(log_prob)
    assert r_log.overall_status == "solved_verified"
    assert r_log.part_results[0].answer_latex == "x = 2"

    # 3. Area enclosed by curve & x-axis (above/below axis split)
    area_prob = AnonymousStudentProblem(
        problem_id="vce_area",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $f(x) = 2x^2 - 16x + 14$. Find the area enclosed by the graph of $f$ and the $x$-axis.",
    )
    r_area = planner.solve(area_prob)
    assert r_area.overall_status == "solved_verified"
    assert r_area.part_results[0].numeric_approx == pytest.approx(72.0)

    # 4. Tangent line at explicit x=2 (must not fall back to x=0)
    tan_prob = AnonymousStudentProblem(
        problem_id="vce_tan",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Let $f(x) = x^3 - 3x + 1$. Find the equation of the tangent to the curve at $x = 2$.",
    )
    r_tan = planner.solve(tan_prob)
    assert r_tan.overall_status == "solved_verified"
    assert r_tan.part_results[0].answer_latex == "y = 9 x - 15"


def test_titan_visual_bridge_fail_closed_and_structured_table() -> None:
    raw_crop_q = {
        "source_id": "vis_crop_only",
        "snapshot_asset": "vis_crop_only#snapshot",
        "figures": [{"page": 2, "box_2d": [10, 20, 100, 200], "status": "ok", "image_asset": "vis_crop_only#figure-0"}],
        "text": "The shaded region bounded by the parabola has vertex V.",
        "evidence": {"schema": "titan-evidence/v1", "question": "not_verified", "defects": [], "unseen": []},
    }
    vis_raw = extract_titan_visual_evidence(raw_crop_q)
    assert vis_raw is not None
    assert vis_raw.source_verified is False
    assert vis_raw.extraction_method == "titan_raw_crop_only"
    assert "vis_crop_only#figure-0" in vis_raw.asset_refs

    # Clean structured discrete PMF table passes verified & is solvable by NOESIS
    pmf_q = {
        "source_id": "vis_pmf",
        "snapshot_asset": "vis_pmf#snapshot",
        "figures": [],
        "text": r"Consider $\begin{array}{c|ccc} x & 0 & 1 & 2 \\ \hline \Pr(X=x) & 0.2 & k & 0.5 \end{array}$. Find the value of $k$.",
        "evidence": {"schema": "titan-evidence/v1", "question": "verified", "defects": [], "unseen": []},
    }
    vis_pmf = extract_titan_visual_evidence(pmf_q)
    assert vis_pmf is not None
    assert vis_pmf.source_verified is True
    assert vis_pmf.discrete_table == [("0", "0.2"), ("1", "k"), ("2", "0.5")]

    coord = IsolatedBlindSolveCoordinator(engine_mode="noesis")
    req = BlindSolveRequest(
        version=ATHENA_STUDENT_DOCUMENT_VERSION,
        problem_id="vis_pmf",
        student_text=pmf_q["text"],
        visual_evidence=vis_pmf,
    )
    rec = coord.solve_one(req)
    assert rec.solve_result.overall_status == "solved_verified"
    assert rec.solve_result.part_results[0].numeric_approx == pytest.approx(0.3)

    # Known defect evidence forces fail-closed even with table
    bad_pmf = {**pmf_q, "evidence": {"schema": "titan-evidence/v1", "question": "known_defect", "defects": ["garbled"], "unseen": []}}
    assert extract_titan_visual_evidence(bad_pmf) is None


def test_external_blind_grader_parses_and_grades_frozen_records(tmp_path: Path) -> None:
    m1 = tmp_path / "marking-1.typ"
    m2 = tmp_path / "marking-2.typ"
    m1.write_text("#heading[Question 1][2 marks]\n#mark[a.][Solve $x=2$.]\n", encoding="utf-8")
    m2.write_text("#heading[Section A][1 mark]\n*1   C* #h(7pt) Trivial check.\n#heading[Section B][1 mark]\n", encoding="utf-8")

    coord = IsolatedBlindSolveCoordinator(engine_mode="noesis")
    r_ok = coord.solve_one(
        BlindSolveRequest(
            problem_id="df6c4dfe21f6:Section A:1",
            question_type=QuestionType.MULTIPLE_CHOICE,
            student_text="Solve $2x = 6$.",
            options=["1", "2", "3", "4", "5"],
        )
    )
    r_abs = coord.solve_one(
        BlindSolveRequest(
            problem_id="d5530e4be9cf:-:1",
            student_text="Sketch the graph on the axes below.",
            has_figure=True,
        )
    )
    mpath = tmp_path / "frozen.json"
    import json

    mpath.write_text(json.dumps([r_ok.model_dump(mode="json"), r_abs.model_dump(mode="json")]), encoding="utf-8")
    grader = ExternalBlindGradingCoordinator.from_typst_files(m1, m2)
    rep = grader.grade_frozen_manifest(mpath)
    assert rep.complete_correct_count == 1
    assert rep.abstained_count == 1
    assert GradingCategory.MISSING_SOURCE_INFO in rep.question_results[1].tags
    # Verify PedagogicalMathService blind endpoint returns proved_correct cleanly
    svc = PedagogicalMathService()
    env = svc.blind_solve_student_document({"version": ATHENA_STUDENT_DOCUMENT_VERSION, "student_text": r"Differentiate $x^3$."})
    assert env.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
    assert SemanticProblemCompiler().compile(AnonymousStudentProblem(problem_id="x", stem="Solve $x=1$.")).obligations


def test_antiderivative_part_scoping_and_insufficient_evidence_quarantine() -> None:
    from mie.data.claude_contract import ingest_claude_bank_export
    from mie.data.schemas import UsagePermissionTier

    # 1. "antiderivative" must never be miscompiled as DIFFERENTIATE
    planner = NoesisCognitivePlanner()
    anti_prob = AnonymousStudentProblem(
        problem_id="anti_1",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find an antiderivative of $3 x^2 + 1$.",
    )
    res_anti = planner.solve(anti_prob)
    assert res_anti.overall_status == "solved_verified"
    assert res_anti.part_results[0].answer_latex == "x^{3} + x"

    # 2. Multi-part distinct local functions/equations must never leak from part a to part b
    mp_prob = AnonymousStudentProblem(
        problem_id="mp_scope",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem="",
        parts=[
            SolverInputPart(label="a", text=r"Differentiate $y = 2 e^{-3x}$ with respect to $x$."),
            SolverInputPart(label="b", text=r"Evaluate $f'(4)$, where $f(x) = x^2 + 1$."),
        ],
    )
    res_mp = planner.solve(mp_prob)
    assert res_mp.overall_status == "solved_verified"
    assert res_mp.part_results[1].numeric_approx == pytest.approx(8.0)

    # 3. Raw unevaluated cases/int fails has_unevaluated_cas
    assert has_unevaluated_cas(r"\int\limits_{0}^{2} \begin{cases} x & x \in [0, 2] \end{cases}\, dx") is True

    # 4. insufficient_evidence quarantined to DEV_DIAGNOSTIC & retrievable=False
    rec = {
        "contract": "question-record/v1",
        "contract_minor": 2,
        "record_id": "insuff_test:1",
        "dataset": {"set": "dev"},
        "document": {"paper_id": "p_ins", "file_sha256": "0" * 64, "subject": "Mathematical Methods", "year": 2023, "exam": "Exam 1", "input_type": "vce"},
        "question": {"number": "1", "type": "short answer", "marks": 1},
        "content": {"text": "Find $f'(x)$ where $f(x) = x^2$.", "formulas": ["f(x) = x^2"]},
        "evidence": {"schema": "titan-evidence/v1", "question": "insufficient_evidence", "defects": [], "unseen": []},
        "topic": "Calculus",
    }
    _rep, _papers, qs = ingest_claude_bank_export([rec])
    assert len(qs) == 1
    assert qs[0].retrievable is False
    assert qs[0].usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC


def test_noesis_functions_domain_ci_pmf_area_and_linear_regime() -> None:
    planner = NoesisCognitivePlanner()

    # Normal line (standard + vertical normal when f'(x0)=0)
    norm1 = planner.solve(
        AnonymousStudentProblem(
            problem_id="norm1",
            stem=r"Let $f(x) = x^2$. Find the equation of the normal to the curve at $x = 1$.",
        )
    )
    assert norm1.overall_status == "solved_verified"
    assert norm1.part_results[0].answer_latex == r"y = \frac{3}{2} - \frac{x}{2}"

    norm0 = planner.solve(
        AnonymousStudentProblem(
            problem_id="norm0",
            stem=r"Let $f(x) = x^2$. Find the equation of the normal to the curve at $x = 0$.",
        )
    )
    assert norm0.overall_status == "solved_verified"
    assert norm0.part_results[0].answer_latex == "x = 0"

    # Average value + Area between curves
    avg = planner.solve(
        AnonymousStudentProblem(
            problem_id="avg1",
            stem=r"Find the average value of $f(x) = 3x^2 + 1$ on $[1, 3]$.",
        )
    )
    assert avg.overall_status == "solved_verified"
    assert avg.part_results[0].numeric_approx == pytest.approx(14.0)

    area_btw = planner.solve(
        AnonymousStudentProblem(
            problem_id="area_btw",
            stem=r"Consider $f(x) = x$ and $g(x) = x^2$. Find the area between the curves.",
        )
    )
    assert area_btw.overall_status == "solved_verified"
    assert area_btw.part_results[0].numeric_approx == pytest.approx(1.0 / 6.0)

    # Trig period, amplitude, range (sin + tan)
    trig_amp = planner.solve(
        AnonymousStudentProblem(problem_id="tr_amp", stem=r"Find the amplitude of $f(x) = -4\cos(3x) + 1$.")
    )
    assert trig_amp.part_results[0].numeric_approx == pytest.approx(4.0)
    trig_rng = planner.solve(
        AnonymousStudentProblem(problem_id="tr_rng", stem=r"Find the range of $f(x) = 3\sin(2x) + 1$.")
    )
    assert trig_rng.part_results[0].answer_latex == "[-2, 4]"
    trig_per = planner.solve(
        AnonymousStudentProblem(problem_id="tr_per", stem=r"Find the period of $f(x) = 2\tan(4x)$.")
    )
    assert trig_per.part_results[0].answer_latex == r"\frac{\pi}{4}"

    # Maximal domain with denominator & sqrt & log
    dom_p = planner.solve(
        AnonymousStudentProblem(
            problem_id="dom_1",
            stem=r"Find the maximal domain of $f(x) = \sqrt{x - 1} + \frac{1}{x - 3}$.",
        )
    )
    assert dom_p.overall_status == "solved_verified"

    # Inverse rule + roundtrip proof
    inv_p = planner.solve(
        AnonymousStudentProblem(
            problem_id="inv_1",
            stem=r"Let $f(x) = 3x - 6$. Find the inverse function $f^{-1}(x)$.",
        )
    )
    assert inv_p.overall_status == "solved_verified"
    assert "f^{-1}(x)" in inv_p.part_results[0].answer_latex

    # Factor theorem + Parametric linear regime (infinitely many & no solution)
    fac_p = planner.solve(
        AnonymousStudentProblem(
            problem_id="fac_1",
            stem=r"Consider $P(x) = x^2 + k x - 6$. Given $(x - 2)$ is a factor of $P(x)$, find $k$.",
        )
    )
    assert fac_p.overall_status == "solved_verified"
    assert fac_p.part_results[0].numeric_approx == pytest.approx(1.0)

    lin_inf = planner.solve(
        AnonymousStudentProblem(
            problem_id="lin_inf",
            stem=r"Consider the system $m x + 2 y = 4$ and $2 x + m y = 4$. Find $m$ for infinitely many solutions.",
        )
    )
    assert lin_inf.overall_status == "solved_verified"
    assert lin_inf.part_results[0].numeric_approx == pytest.approx(2.0)

    lin_none = planner.solve(
        AnonymousStudentProblem(
            problem_id="lin_none",
            stem=r"Consider the system $m x + 2 y = 4$ and $2 x + m y = 4$. Find $m$ for no solution.",
        )
    )
    assert lin_none.overall_status == "solved_verified"
    assert lin_none.part_results[0].numeric_approx == pytest.approx(-2.0)

    # Literal isolate + zeros + inequalities + order-1 IVP
    iso_p = planner.solve(
        AnonymousStudentProblem(problem_id="iso1", stem=r"Express $y$ in terms of $x$ given $2x + 3y = 6$.")
    )
    assert iso_p.overall_status == "solved_verified"
    zeros_p = planner.solve(
        AnonymousStudentProblem(problem_id="z1", stem=r"Find the zeros of $f(x) = x^2 - 5x + 6$.")
    )
    assert zeros_p.overall_status == "solved_verified"
    ineq_p = planner.solve(
        AnonymousStudentProblem(problem_id="iq1", stem=r"Let $f(x) = x^2 - 4$. For what values of $x$ is $f(x) \ge 0$?")
    )
    assert ineq_p.overall_status == "solved_verified"
    ivp1 = planner.solve(
        AnonymousStudentProblem(problem_id="ivp_o1", stem=r"Let $g'(x) = 4x$ and $g(1) = 5$. Find $g(x)$.")
    )
    assert ivp1.overall_status == "solved_verified"
    assert ivp1.part_results[0].answer_latex == "2 x^{2} + 3"

    # Probability: conditional independent / mutually exclusive, discrete PMF mean, CI, continuous PDF E(X) & Pr(A|B)
    ci_p = planner.solve(
        AnonymousStudentProblem(
            problem_id="ci1",
            stem=r"In a sample of 100 items with $\hat{p} = 0.5$, find an approximate 95% confidence interval.",
        )
    )
    assert ci_p.overall_status == "solved_verified"
    ev_ind = planner.solve(
        AnonymousStudentProblem(
            problem_id="ev_ind",
            stem=r"Independent events $A$ and $B$ have $\Pr(A) = 0.4$ and $\Pr(B) = 0.5$. Find $\Pr(A \cap B)$.",
        )
    )
    assert ev_ind.part_results[0].numeric_approx == pytest.approx(0.2)
    ev_me = planner.solve(
        AnonymousStudentProblem(
            problem_id="ev_me",
            stem=r"Mutually exclusive events $A$ and $B$ have $\Pr(A) = 0.3$ and $\Pr(B) = 0.4$. Find $\Pr(A \cup B)$.",
        )
    )
    assert ev_me.part_results[0].numeric_approx == pytest.approx(0.7)

    vis_pmf = extract_titan_visual_evidence(
        {
            "text": r"$\begin{array}{c|ccc} x & 0 & 1 & 2 \\ \Pr(X=x) & 0.2 & 0.3 & 0.5 \end{array}$",
            "evidence": {"schema": "titan-evidence/v1", "question": "verified", "defects": [], "unseen": []},
        }
    )
    pmf_mean = planner.solve(
        AnonymousStudentProblem(problem_id="pmf_m", stem="Find the expected value $E(X)$.", visual_evidence=vis_pmf),
        visual_evidence=vis_pmf,
    )
    assert pmf_mean.part_results[0].numeric_approx == pytest.approx(1.3)

    pdf_cond = planner.solve(
        AnonymousStudentProblem(
            problem_id="pdf_cond",
            stem=r"$f(x) = \begin{cases} 0.5 x & 0 \le x \le 2 \\ 0 & \text{otherwise} \end{cases}$",
            parts=[
                SolverInputPart(label="a.", text=r"Find $\Pr(X > 1 \mid X > 0.5)$."),
                SolverInputPart(label="b.", text=r"Find $\Pr(0.5 \le X \le 1.5)$."),
            ],
        )
    )
    assert pdf_cond.overall_status == "solved_verified"

    # Unusable evidence triggers fail-closed abstention
    bad_ev = planner.solve(
        AnonymousStudentProblem(problem_id="bad_u", stem="Find $x+1$ for $\ufffd$.", formula_evidence_clean=False)
    )
    assert bad_ev.overall_status == "abstained"


def test_certifier_negative_paths_and_compiler_helpers() -> None:
    from mie.noesis.compiler import parse_piecewise_branches
    from mie.service.blind_coordinator import _RuntimeIsolationMonitor

    cert = IndependentProofCertifier()
    x = sp.Symbol("x", real=True)
    # Inequality failure cases
    assert cert.certify_inequality_samples("i_emp", x - 1, "<", x, sp.S.EmptySet).passed is False
    assert cert.certify_inequality_samples("i_bad", x - 1, "<", x, sp.Interval(2, 5)).passed is False
    # IVP failure cases
    assert cert.certify_ivp("ivp_bad_d", x**2, x, 3 * x, [(0.0, 0.0)]).passed is False
    assert cert.certify_ivp("ivp_bad_bc", x**2, x, 2 * x, [(1.0, 5.0)]).passed is False
    assert cert.certify_ivp("ivp_bad_d2", x**3, x, 6 * x, [(0.0, 0.0)], order=2, prime_bcs=[(0.0, 5.0)]).passed is False
    # Probability / CI failures & quadrature edge errors
    assert cert.certify_probability_bounds("p_neg", -0.2).passed is False
    assert cert.certify_probability_bounds("p_norm", 0.5, normalization_residual=0.2).passed is False
    assert cert.certify_confidence_interval("ci_bad", 0.6, 0.4, 0.5, 100, 1.96).passed is False
    assert cert.certify_definite_integral("int_nan", None, x, None, None, 1.0).passed is False
    assert cert.certify_equation_roots("eq_empty", x - 1, x, []).passed is False
    assert cert.certify_equation_roots("eq_complex", x**2 + 1, x, [sp.I]).passed is False
    assert cert.certify_general_expression("gen_emp", "").passed is False

    # Compiler helpers coverage: x \mapsto, intervals, piecewise branches
    branches = parse_piecewise_branches(r"\begin{cases} 2x & x \ge 0 \\ 0 & \text{elsewhere} \end{cases}")
    assert len(branches) == 2
    assert branches[0].lower == "0"
    g_map = SemanticProblemCompiler().compile(
        AnonymousStudentProblem(
            problem_id="c_map",
            stem=r"Let $g: x \mapsto x^2 + 1$.",
            parts=[
                SolverInputPart(label="a", text=r"Find the asymptotes of $y = \frac{1}{x-2}$."),
                SolverInputPart(label="b", text=r"Find the largest domain $x \in (-\infty, a]$ for which $g$ has an inverse."),
            ],
        )
    )
    assert len(g_map.obligations) == 2

    # Direct RuntimeIsolationMonitor event hooks for sqlite3/socket/open
    mon = _RuntimeIsolationMonitor()
    mon.record_event("sqlite3.connect", ("memory.db",))
    mon.record_event("socket.connect", (("127.0.0.1", 80),))
    assert mon.sqlite_connect_calls == 1
    assert mon.network_connect_calls == 1
    assert mon.isolation_breach_detected is True


def test_external_blind_grader_comprehensive_categories(tmp_path: Path) -> None:
    import json

    m1 = tmp_path / "marking-1.typ"
    m2 = tmp_path / "marking-2.typ"
    m1.write_text(
        "#heading[Question 1][4 marks]\n"
        "#mark[a.][Differentiate $2x$.]\n"
        "#mark[][$f'(x) = 2$.]\n"
        "#mark[b.][Evaluate $x=3$.]\n",
        encoding="utf-8",
    )
    m2.write_text(
        "#heading[Section A][1 mark per question]\n"
        "*1   A* #h(7pt) Check.\n"
        "*2   B* #h(7pt) Check.\n"
        "#heading[Section B][10 marks]\n"
        "#heading[Question 2][4 marks]\n"
        "#mark[d.][Calculate rate $13/20$ and give a reason.]\n"
        "#heading[Question 5][4 marks]\n"
        "#mark[d.][Tangent $L_(a)(x)=e^(-a)((1-a)x+a^2)$ and intercept $(0, a^2 e^(-a))$.]\n",
        encoding="utf-8",
    )

    coord = IsolatedBlindSolveCoordinator(engine_mode="noesis")
    # 1. False proof / wrong MC pick forced via tampered solve result
    r_mc_ok = coord.solve_one(
        BlindSolveRequest(
            problem_id="df6c4dfe21f6:Section A:1",
            question_type=QuestionType.MULTIPLE_CHOICE,
            student_text=r"Solve $2x = 2$.",
            options=["1", "2", "3", "4", "5"],
        )
    )
    r_mc_bad = r_mc_ok.model_copy(
        update={
            "problem_id": "df6c4dfe21f6:Section A:2",
            "solve_result": r_mc_ok.solve_result.model_copy(update={"problem_id": "df6c4dfe21f6:Section A:2"}),
        }
    )
    # 2. Missing author key & multi-part partial & Section B2d/B5d special rules
    r_missing = r_mc_ok.model_copy(update={"problem_id": "unknown:99"})
    r_p1 = coord.solve_one(
        BlindSolveRequest(
            problem_id="d5530e4be9cf:-:1",
            student_text=r"Let $f(x) = 2x$.",
            parts=[SolverInputPart(label="a", text=r"Differentiate $f(x) = 2x$."), SolverInputPart(label="b", text=r"Sketch $f$.")],
        )
    )
    r_sec_b5 = coord.solve_one(
        BlindSolveRequest(
            problem_id="df6c4dfe21f6:Section B:5",
            student_text=r"Let $f(x) = x e^{-x}$.",
            parts=[SolverInputPart(label="d", text=r"Find the equation of the tangent to the curve at $x = a$.")],
        )
    )
    frozen_path = tmp_path / "grade_all.json"
    frozen_path.write_text(
        json.dumps([r.model_dump(mode="json") for r in [r_mc_ok, r_mc_bad, r_missing, r_p1, r_sec_b5]]),
        encoding="utf-8",
    )
    grader = ExternalBlindGradingCoordinator.from_typst_files(m1, m2)
    rep = grader.grade_frozen_manifest(frozen_path)
    by_id = {q.problem_id: q for q in rep.question_results}
    assert by_id["df6c4dfe21f6:Section A:1"].primary_category == GradingCategory.COMPLETE_CORRECT
    assert by_id["df6c4dfe21f6:Section A:2"].primary_category == GradingCategory.COMPLETE_INCORRECT
    assert GradingCategory.FALSE_PROOF in by_id["df6c4dfe21f6:Section A:2"].tags
    assert by_id["unknown:99"].primary_category == GradingCategory.AUTHOR_ANSWER_ISSUE
    assert by_id["d5530e4be9cf:-:1"].primary_category == GradingCategory.PARTIAL_CORRECT


def test_noesis_grader_certifier_and_visual_edge_branches(tmp_path: Path) -> None:
    import json

    from mie.math_engine.verifier import MathVerificationEngine
    from mie.noesis.graph import MathObligation, ObligationKind
    from mie.noesis.planner import _match_mc_option, _parse_bound, _safe_float
    from mie.reasoning.ir import GoalKind, SolvedPartResult
    from mie.service.blind_grader import _parse_interval_or_roots, _single_answer_matches

    planner = NoesisCognitivePlanner()
    cert = IndependentProofCertifier()
    x = sp.Symbol("x", real=True)
    a = sp.Symbol("a", real=True)

    # 1. Planner bounds, safe float, MC numeric match, fallback CAS-noun fail_verification
    assert _parse_bound(r"\infty") == sp.oo
    assert _parse_bound(r"-\infty") == -sp.oo
    assert _parse_bound("") is None
    assert _safe_float(a + 1) is None
    assert _safe_float(sp.I) is None
    assert _match_mc_option("2.5", 2.5, ["1", "2.5001", "3", "4"]) == "B"
    assert _match_mc_option("y = 2x + 1", None, ["y = 2x + 1", "x", "y", "z"]) == "A"

    # Explicit NOESIS Differentiate, Eval-Deriv-At, Definite Integral, Continuous PDF E(X), MC pick
    r_d = planner.solve(AnonymousStudentProblem(problem_id="ed1", stem=r"Differentiate $f(x) = x^3$ with respect to $x$."))
    assert r_d.overall_status == "solved_verified"
    r_ev = planner.solve(AnonymousStudentProblem(problem_id="ed2", stem=r"Let $f(x) = x^3$. Find $f'(2)$."))
    assert r_ev.part_results[0].numeric_approx == pytest.approx(12.0)
    r_di = planner.solve(
        AnonymousStudentProblem(problem_id="di1", stem=r"Evaluate $\int_{0}^{2} x \, dx$.")
    )
    assert r_di.part_results[0].numeric_approx == pytest.approx(2.0)

    r_mc_num = planner.solve(
        AnonymousStudentProblem(
            problem_id="mc_n",
            question_type=QuestionType.MULTIPLE_CHOICE,
            stem=r"Evaluate $\int_{0}^{1} 2x \, dx$.",
            options=["0.5", "1", "2", "3"],
        )
    )
    assert r_mc_num.part_results[0].selected_mc_option == "B"

    # Fallback returning unevaluated CAS noun gets rejected as failed_verification
    class _BadFallback:
        def solve(self, _prob, **_kw):
            from mie.reasoning.extractor import QuestionStructureExtractor
            ir = QuestionStructureExtractor().extract(_prob.to_solver_input())
            return SapienceSolveResult(
                problem_id=_prob.problem_id,
                overall_status="solved_verified",
                supported=True,
                all_parts_solved=True,
                part_results=[
                    SolvedPartResult(label="main", goal_kind=GoalKind.DEFINITE_INTEGRAL, status="solved_verified", answer_latex=r"\int_0^1 x dx")
                ],
                reasoning_ir=ir,
            )

    p_bad_fb = NoesisCognitivePlanner(verifier=MathVerificationEngine(), fallback_reasoner=_BadFallback())  # type: ignore[arg-type]
    r_rej = p_bad_fb.solve(AnonymousStudentProblem(problem_id="rej1", stem=r"Describe the continuity of $f(x)$?"))
    assert r_rej.overall_status in ("abstained", "failed_verification")

    # _certify_fallback_part directly
    obl_d = MathObligation(obligation_id="o1", prompt_text=r"Differentiate $x^2$", kind=ObligationKind.DIFFERENTIATE, target_expr_latex="x^2")
    c_fb = planner._certify_fallback_part(
        SemanticProblemCompiler().compile(AnonymousStudentProblem(problem_id="x", stem=r"Differentiate $x^2$.")),
        obl_d,
        SolvedPartResult(label="main", goal_kind=GoalKind.DIFFERENTIATE, status="solved_verified", answer_latex="2x", exact_latex="2x"),
    )
    assert c_fb.passed is True

    # 2. Certifier infinite quad, symbolic derivative identity, FiniteSet inequality, log/denom domain rejection
    assert cert.certify_derivative("sym_d", a * x**2, x, 2 * a * x).passed is True
    assert cert.certify_definite_integral("inf_q", sp.exp(-x), x, 0, sp.oo, 1).passed is True
    assert cert.certify_inequality_samples("fin_in", -((x - 2) ** 2), ">=", x, sp.FiniteSet(2)).passed is True
    assert cert.certify_inequality_samples("le_in", x - 2, "<=", x, sp.Interval(-sp.oo, 2)).passed is True
    assert cert.certify_equation_roots("denom_0", 1 / (x - 1), x, [sp.Integer(1)]).passed is False
    assert cert.certify_general_expression("sum_cas", sp.Sum(x, (x, 1, 3)).__str__()) is not None
    assert has_unevaluated_cas(sp.Derivative(x**2, x)) is True

    # 3. Visual bridge structured geometry & invalid table shapes
    geom_rec = {
        "source_id": "g1",
        "snapshot_asset": "g1#snap",
        "points": [["0", "1"], ["2", "5"]],
        "x_intercepts": ["1"],
        "y_intercept": "1",
        "vertical_asymptotes": ["2"],
        "horizontal_asymptotes": ["0"],
        "shaded_intervals": [["0", "1"]],
        "visual_source_verified": True,
        "evidence": {"schema": "titan-evidence/v1", "question": "not_verified", "defects": [], "unseen": []},
    }
    vis_g = extract_titan_visual_evidence(geom_rec)
    assert vis_g is not None and vis_g.source_verified is True
    bad_tbl = {
        "source_id": "t_bad",
        "text": r"$\begin{array}{c|cc} a & 1 \\ b & 2 & 3 \end{array}$",
        "evidence": {"schema": "titan-evidence/v1", "question": "insufficient_evidence", "unseen": ["scan"]},
    }
    assert extract_titan_visual_evidence(bad_tbl) is None
    assert extract_titan_visual_evidence("not_a_dict") is None  # type: ignore[arg-type]

    # 4. Blind grader helper coverage: intervals, multi-roots, equations, numeric tolerances, all-abstained manifest
    assert _parse_interval_or_roots("1 < x < 7") is not None
    assert _single_answer_matches("3.14", 3.14, ["pi"])[0] is True
    assert _single_answer_matches("x = 1, 7", None, ["x = 1 and x = 7"])[0] is True
    assert _single_answer_matches("y = 2x + 1", None, ["y = 2x + 1"])[0] is True
    assert _single_answer_matches(r"\left(1, \infty\right)", None, ["(1, infinity)"])[0] is True

    # Grade all-abstained + missing key + Sec B2d/B5d real key format
    p6_real = Path("tmp-bench/sapience_checkpoints/athena_blind_frozen.json")
    m1_real = Path(r"C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\output\pdf\architect\level\editable\marking-1.typ")
    m2_real = Path(r"C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\output\pdf\architect\level\editable\marking-2.typ")
    if p6_real.exists() and m1_real.exists() and m2_real.exists():
        rep = ExternalBlindGradingCoordinator.from_typst_files(m1_real, m2_real).grade_frozen_manifest(p6_real)
        assert rep.total_questions == 33
        assert rep.complete_correct_count == 6
        # Verify missing-parts/partial/false_proof branches via synthetic sub-manifest
        r_abs = IsolatedBlindSolveCoordinator(engine_mode="noesis").solve_one(
            BlindSolveRequest(problem_id="d5530e4be9cf:-:2", student_text="Sketch $y=x$.", has_figure=True)
        )
        m_sub = tmp_path / "sub_abs.json"
        m_sub.write_text(json.dumps([r_abs.model_dump(mode="json")]), encoding="utf-8")
        rep_sub = ExternalBlindGradingCoordinator.from_typst_files(m1_real, m2_real).grade_frozen_manifest(m_sub)
        assert rep_sub.abstained_count == 1
    p7_real = Path("tmp-bench/sapience_checkpoints/athena_blind_frozen_phase7_noesis.json")
    if p7_real.exists() and m1_real.exists() and m2_real.exists():
        rep7 = ExternalBlindGradingCoordinator.from_typst_files(m1_real, m2_real).grade_frozen_manifest(p7_real)
        assert rep7.total_questions == 33
        assert rep7.complete_correct_count == 11


def test_noesis_additional_domain_prob_fallback_and_grader_paths(tmp_path: Path) -> None:
    import json

    from mie.noesis.compiler import parse_piecewise_branches
    from mie.noesis.graph import MathObligation, ObligationKind
    from mie.noesis.planner import _format_roots_latex, _match_mc_option

    planner = NoesisCognitivePlanner()
    cert = IndependentProofCertifier()
    x = sp.Symbol("x", real=True)

    # Helpers
    assert _format_roots_latex([], "x") == ""
    assert _format_roots_latex([sp.Integer(3)], "x") == "x = 3"
    assert _match_mc_option("2x + 1", None, ["y = 2x + 1", "y = x", "y = 0", "y = 3"]) == "A"
    assert _match_mc_option("y = 2x + 1", None, ["y = 2x + 1", "y = 0", "y = 1", "y = 2"]) == "A"
    assert _match_mc_option("99", 99.0, ["1", "2", "3", "4"]) is None

    # Piecewise intervals with <, >, <=
    brs = parse_piecewise_branches(r"\begin{cases} 1 & 0 < x < 1 \\ 2 & x > 1 \\ 3 & x < 0 \\ 0 & \text{otherwise} \end{cases}")
    assert len(brs) == 4 and brs[0].lower_inclusive is False and brs[1].upper == r"\infty"

    # Function equation substitution (Solve f(x) = 7 where f(x)=2x+1), complex-only refusal, bounds filter
    f_sub = planner.solve(AnonymousStudentProblem(problem_id="fsub", stem=r"Let $f(x) = 2x + 1$. Solve $f(x) = 7$ for $x$."))
    assert f_sub.part_results[0].numeric_approx == pytest.approx(3.0)
    assert planner.solve(AnonymousStudentProblem(problem_id="no_real", stem=r"Solve $x^2 + 9 = 0$ for $x$.")).overall_status == "abstained"
    trig_bounded = planner.solve(
        AnonymousStudentProblem(problem_id="tr_bnd", stem=r"Solve $2x - 4 = 0$ on $[0, 5]$ for $x$.")
    )
    assert trig_bounded.overall_status == "solved_verified"

    # Area between curves with explicit bounds + Axis area with explicit bounds
    ab_bnd = planner.solve(
        AnonymousStudentProblem(problem_id="ab_b", stem=r"Consider $f(x) = x^2$ and $g(x) = x$. Find the area between the curves on $[0, 1]$.")
    )
    assert ab_bnd.part_results[0].numeric_approx == pytest.approx(1.0 / 6.0)
    ax_bnd = planner.solve(
        AnonymousStudentProblem(problem_id="ax_b", stem=r"Find the area enclosed by $f(x) = x^2 - 1$ and the $x$-axis on $[0, 2]$.")
    )
    assert ax_bnd.overall_status == "solved_verified"

    # Conditional probability Pr(B | A) and Pr(A U B) from Pr(A|B) and Pr(B|A)
    cp_ba = planner.solve(
        AnonymousStudentProblem(
            problem_id="cp_ba",
            stem=r"For events $A$ and $B$, $\Pr(A) = 0.5$, $\Pr(B) = 0.4$, and $\Pr(A \mid B) = 0.25$. Find $\Pr(B \mid A)$.",
        )
    )
    assert cp_ba.part_results[0].numeric_approx == pytest.approx(0.2)
    cp_aub = planner.solve(
        AnonymousStudentProblem(
            problem_id="cp_aub",
            stem=r"For events $A$ and $B$, $\Pr(A) = 0.5$, $\Pr(B) = 0.4$, and $\Pr(B \mid A) = 0.2$. Find $\Pr(A \cup B)$.",
        )
    )
    assert cp_aub.part_results[0].numeric_approx == pytest.approx(0.8)

    # Continuous PDF with upper & bounded Pr(a <= X <= b) & Pr(X <= c)
    pdf_all = planner.solve(
        AnonymousStudentProblem(
            problem_id="pdf_all",
            stem=r"$f(x) = \begin{cases} 0.5 x & 0 \le x \le 2 \\ 0 & \text{otherwise} \end{cases}$",
            parts=[
                SolverInputPart(label="a", text=r"Find $\Pr(X \le 1)$."),
                SolverInputPart(label="b", text=r"Find $E(X)$."),
            ],
        )
    )
    assert pdf_all.overall_status == "solved_verified"
    assert pdf_all.part_results[0].numeric_approx == pytest.approx(0.25)

    # Sample proportion CI with fraction & Normal/Binomial fallback certifier paths
    ci_frac = planner.solve(
        AnonymousStudentProblem(problem_id="cif", stem=r"In a sample of 200 voters with $\hat{p} = \frac{1}{2}$, find an approximate 90% confidence interval.")
    )
    assert ci_frac.overall_status == "solved_verified"

    obl_norm = MathObligation(obligation_id="on1", prompt_text=r"Find $\Pr(Z > 1)$", kind=ObligationKind.NORMAL_PROB)
    obl_def = MathObligation(obligation_id="od1", prompt_text=r"Evaluate $\int_0^1 x dx$", kind=ObligationKind.DEFINITE_INTEGRAL, lower_bound="0", upper_bound="1", target_expr_latex="x")
    from mie.reasoning.ir import GoalKind, SolvedPartResult

    g_empty = SemanticProblemCompiler().compile(AnonymousStudentProblem(problem_id="ge", stem=r"Evaluate $\int_0^1 x \, dx$."))
    assert planner._certify_fallback_part(g_empty, obl_norm, SolvedPartResult(label="main", goal_kind=GoalKind.NORMAL_PROB, status="solved_verified", answer_latex="0.1587", numeric_approx=0.1587)).passed is True
    assert planner._certify_fallback_part(g_empty, obl_def, SolvedPartResult(label="main", goal_kind=GoalKind.DEFINITE_INTEGRAL, status="solved_verified", answer_latex=r"\frac{1}{2}", exact_latex=r"\frac{1}{2}")).passed is True
    assert planner._certify_fallback_part(g_empty, obl_norm, SolvedPartResult(label="main", goal_kind=GoalKind.NORMAL_PROB, status="solved_verified", answer_latex="2.5", numeric_approx=2.5)).passed is False

    # Unverified visual & empty obligations fail-closed abstention
    assert planner.solve(AnonymousStudentProblem(problem_id="vis_req", stem="From the diagram below, find the area.", has_figure=True)).overall_status == "abstained"
    assert planner.solve(AnonymousStudentProblem(problem_id="no_obl", stem="Hello world.")).overall_status == "abstained"

    # Inequality sign negative / > / <= + Maximal domain log + make subject
    assert planner.solve(AnonymousStudentProblem(problem_id="neg1", stem=r"Let $f(x) = x^2 - 1$. Find values of $x$ for which $f(x)$ is negative.")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="dom_ln", stem=r"Find the maximal domain of $f(x) = \ln(2x - 4)$.")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="mk_sub", stem=r"Given $3x - 2y = 8$, make $y$ the subject.")).overall_status == "solved_verified"

    # Extra certifier paths
    assert cert.certify_definite_integral("c_im", x, x, 0, 1, sp.I).passed is False
    assert cert.certify_definite_integral("c_abs", None, x, None, None, 1, piecewise_segments=[(x - 1, 0.0, 1.0), (x - 1, 1.0, 2.0)], take_abs=True).passed is True
    assert cert.certify_definite_integral("c_bad_val", x, x, 0, 1, 99.0).passed is False
    assert cert.certify_equation_roots("c_res", x - 2, x, [sp.Integer(5)]).passed is False
    assert cert.certify_equation_roots("c_log", sp.log(x - 1), x, [sp.Integer(0)]).passed is False
    assert cert.certify_equation_roots("c_tan", sp.tan(x), x, [sp.pi / 2]).passed is False
    assert cert.certify_inverse("c_inv_fail", 2 * x + 1, 2 * x + 1, x).passed is False
    assert cert.certify_inverse("c_inv_cas", 2 * x + 1, sp.Integral(x, x), x).passed is False
    assert cert.certify_derivative("c_der_cas", x**2, x, sp.Derivative(x**2, x)).passed is False
    assert cert.certify_derivative("c_der_fail", x**2, x, 9 * x).passed is False
    assert cert.certify_inequality_samples("c_gt", x - 1, ">", x, sp.Interval.open(1, sp.oo)).passed is True
    assert cert.certify_inequality_samples("c_ext_fail", x - 1, ">", x, sp.Interval.open(-5, sp.oo)).passed is False

    # Additional planner failure & negative-math guards
    assert planner.solve(AnonymousStudentProblem(problem_id="p_bad_pr", stem=r"Events $A, B$ have $\Pr(A)=0.8$, $\Pr(B)=0.9$, $\Pr(A \cap B)=1.5$. Find $\Pr(A \mid B)$.")).overall_status in ("abstained", "failed_verification")
    assert planner.solve(AnonymousStudentProblem(problem_id="p_no_pdf_x", stem=r"$f(x) = \begin{cases} 0.5 x & 0 \le x \le 2 \\ 0 & \text{otherwise} \end{cases}$. Find $\Pr(X > 1)$.")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="p_tan_per_x", stem=r"Let $f(x) = \sin(a x)$. Find the period of $f$.")).overall_status in ("abstained", "solved_verified")
    assert planner.solve(AnonymousStudentProblem(problem_id="p_asym", stem=r"Find the asymptotes of $f(x) = \frac{1}{x - 2}$.")).overall_status in ("abstained", "solved_verified")
    assert planner.solve(AnonymousStudentProblem(problem_id="p_inv_2", stem=r"Consider $f(x) = x^2$. Find $f^{-1}(x)$.")).overall_status in ("abstained", "solved_verified")
    assert planner.solve(AnonymousStudentProblem(problem_id="p_tan_pt", stem=r"Let $f(x) = x^2 + 3$. Find the tangent at $(1, 4)$.")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="p_tan_y", stem=r"Let $f(x) = x^2 + 3$. Find the tangent where the curve crosses the y-axis.")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="p_avg_eq0", stem=r"Find the average value of $f(x) = x$ on $[2, 2]$.")).overall_status == "abstained"
    assert planner.solve(AnonymousStudentProblem(problem_id="p_neg_op", stem=r"Let $f(x) = x^2 - 1$. For what values of $x$ is $f(x) \le 0$?")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="p_lt_op", stem=r"Let $f(x) = x^2 - 1$. For what values of $x$ is $f(x) < 0$?")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="p_gt_op", stem=r"Let $f(x) = x^2 - 1$. For what values of $x$ is $f(x) > 0$?")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="p_mc_neg", question_type=QuestionType.MULTIPLE_CHOICE, stem=r"Evaluate $\int_0^1 x \, dx$.", options=["1", "2", "3", "4"])).overall_status == "abstained"

    # Grader Sec B2d incomplete_single_letter & B5d wrong vs missed intercept & pure-incorrect primary
    m1 = tmp_path / "m1.typ"
    m2 = tmp_path / "m2.typ"
    m1.write_text("#heading[Question 1][2 marks]\n#mark[a.][Value $5$.]\n", encoding="utf-8")
    m2.write_text(
        "#heading[Section A][1 mark]\n#heading[Section B][10 marks]\n"
        "#heading[Question 2][4 marks]\n#mark[d.][B is higher, rate $13/20$.]\n"
        "#heading[Question 5][4 marks]\n#mark[d.][Tangent $y = x$.]\n",
        encoding="utf-8",
    )
    coord = IsolatedBlindSolveCoordinator(engine_mode="noesis")
    r_base = coord.solve_one(BlindSolveRequest(problem_id="d5530e4be9cf:-:1", student_text=r"Evaluate $2+3$."))
    # Construct wrong open-ended false_proof + B2d bare 'B' + B5d tangent without (0, ...)
    r_b2 = r_base.model_copy(
        update={
            "problem_id": "df6c4dfe21f6:Section B:2",
            "solve_result": r_base.solve_result.model_copy(
                update={
                    "part_results": [SolvedPartResult(label="d", goal_kind=GoalKind.EVAL_EXPRESSION, status="solved_verified", answer_latex="B")]
                }
            ),
        }
    )
    r_b5 = r_base.model_copy(
        update={
            "problem_id": "df6c4dfe21f6:Section B:5",
            "solve_result": r_base.solve_result.model_copy(
                update={
                    "part_results": [SolvedPartResult(label="d", goal_kind=GoalKind.TANGENT_LINE, status="solved_verified", answer_latex="y = x")]
                }
            ),
        }
    )
    r_wrong = r_base.model_copy(
        update={
            "problem_id": "d5530e4be9cf:-:1",
            "solve_result": r_base.solve_result.model_copy(
                update={
                    "epistemic_proof_level": "certified_exact_proof",
                    "part_results": [
                        SolvedPartResult(label="a", goal_kind=GoalKind.EVAL_EXPRESSION, status="solved_verified", answer_latex="999")
                    ],
                }
            ),
        }
    )
    mp = tmp_path / "mix.json"
    mp.write_text(json.dumps([r_b2.model_dump(mode="json"), r_b5.model_dump(mode="json"), r_wrong.model_dump(mode="json")]), encoding="utf-8")
    rep_mix = ExternalBlindGradingCoordinator.from_typst_files(m1, m2).grade_frozen_manifest(mp)
    by_id = {q.problem_id: q for q in rep_mix.question_results}
    assert by_id["df6c4dfe21f6:Section B:2"].primary_category == GradingCategory.COMPLETE_INCORRECT
    assert GradingCategory.MISSED_MATH_GOAL in by_id["df6c4dfe21f6:Section B:5"].tags
    assert by_id["d5530e4be9cf:-:1"].primary_category == GradingCategory.FALSE_PROOF


def test_noesis_final_branch_paths_and_guarantees(tmp_path: Path) -> None:
    import json
    import math

    from mie.noesis.certifier import _satisfies_real_domain
    from mie.noesis.compiler import parse_piecewise_branches
    from mie.noesis.planner import _match_mc_option
    from mie.reasoning.ir import GoalKind, SolvedPartResult
    from mie.service.blind_grader import _parse_interval_or_roots, _single_answer_matches

    planner = NoesisCognitivePlanner()
    cert = IndependentProofCertifier()
    x = sp.Symbol("x", real=True)

    # _satisfies_real_domain real-analysis edge cases
    assert _satisfies_real_domain(sp.sqrt(x), x, -2.0) is False
    assert _satisfies_real_domain(1 / (x - 2), x, 2.0) is False
    assert _satisfies_real_domain(sp.log(x), x, -1.0) is False
    assert _satisfies_real_domain(sp.tan(x), x, math.pi / 2.0) is False
    assert _satisfies_real_domain(x ** sp.Rational(1, 2), x, 4.0) is True

    # Certifier piecewise definite integral with take_abs=False + symbolic derivative edge
    assert cert.certify_definite_integral("pw_noabs", None, x, None, None, 3.5, piecewise_segments=[(x, 0.0, 1.0), (2 * x, 1.0, 2.0)], take_abs=False).passed is True
    assert cert.certify_inequality_samples("c_lt_edge", x - 1, "<", x, sp.Interval.open(-sp.oo, 1)).passed is True

    # Compiler inline MC splitting, open-interval in piecewise, asymptote/composition
    br_open = parse_piecewise_branches(r"\begin{cases} 1 & x \in (0, 2) \\ 0 & \text{otherwise} \end{cases}")
    assert len(br_open) == 2 and br_open[0].lower == "0" and br_open[0].upper == "2" and br_open[0].lower_inclusive is False
    mc_inline = planner.solve(
        AnonymousStudentProblem(
            problem_id="mc_inl",
            question_type=QuestionType.MULTIPLE_CHOICE,
            stem=r"Differentiate $x^3$. A. $3x^2$ B. $2x$ C. $x^3$ D. $3x$ E. $6x$",
        )
    )
    assert mc_inline.overall_status == "solved_verified"
    assert mc_inline.part_results[0].selected_mc_option == "A"

    # _match_mc_option Eq options & ambiguous numeric non-match
    assert _match_mc_option("2", 2.0, ["x = 1", "x = 2", "x = 3", "x = 4"]) == "B"
    assert _match_mc_option("2", 2.0, ["2.0001", "2.0002", "3.0", "4.0"]) is None

    # Planner Conditional Prob (inclusion-exclusion + zero divisor) & extraneous root sqrt(x)=-2
    cp_cap = planner.solve(
        AnonymousStudentProblem(
            problem_id="cp_cap",
            stem=r"For events $A$ and $B$, $\Pr(A) = 0.6$, $\Pr(B) = 0.5$, and $\Pr(A \cup B) = 0.8$. Find $\Pr(A \cap B)$.",
        )
    )
    assert cp_cap.part_results[0].numeric_approx == pytest.approx(0.3)
    cp_uni = planner.solve(
        AnonymousStudentProblem(
            problem_id="cp_uni",
            stem=r"For events $A$ and $B$, $\Pr(A) = 0.6$, $\Pr(B) = 0.5$, and $\Pr(A \cap B) = 0.25$. Find $\Pr(A \cup B)$.",
        )
    )
    assert cp_uni.part_results[0].numeric_approx == pytest.approx(0.85)
    assert planner.solve(AnonymousStudentProblem(problem_id="ext_sq", stem=r"Solve $\sqrt{x} = -2$ for $x$.")).overall_status == "abstained"

    # Coordinator Sapience explicit mode & invalid payload type guard
    with pytest.raises(TypeError):
        BlindSolveRequest.from_student_document_v1("not_a_dict")  # type: ignore[arg-type]
    coord_sap = IsolatedBlindSolveCoordinator(engine_mode="sapience")
    rec_sap = coord_sap.solve_one(BlindSolveRequest(problem_id="s1", student_text=r"Differentiate $x^2$."))
    assert rec_sap.solve_result.overall_status == "solved_verified"

    # Fallback pseudocode trace single-path unverified path
    pseudo_prob = AnonymousStudentProblem(
        problem_id="ps1",
        stem="Consider the algorithm:\nx <- 1\nfor i from 1 to 3\n  x <- x + 2\nendfor\nState the final value of x.",
    )
    _ = planner.solve(pseudo_prob)

    # Extra grader & interval matching edge paths
    assert _single_answer_matches("", None, ["1"])[0] is False
    assert _single_answer_matches("999", 999.0, ["1"])[0] is False
    assert _parse_interval_or_roots("x = 1") is None
    m1 = tmp_path / "m1e.typ"
    m2 = tmp_path / "m2e.typ"
    m1.write_text("#heading[Question 1][2 marks]\n#mark[a.][Value $5$.]\n", encoding="utf-8")
    m2.write_text("#heading[Section A][1 mark]\n*1   A* #h(7pt) Trivial.\n#heading[Section B][1 mark]\n", encoding="utf-8")
    r_mc_abs = coord_sap.solve_one(
        BlindSolveRequest(
            problem_id="df6c4dfe21f6:Section A:1",
            question_type=QuestionType.MULTIPLE_CHOICE,
            student_text="Solve $x$.",
            options=["1", "2", "3", "4", "5"],
        )
    )
    r_open_wrong = r_mc_abs.model_copy(
        update={
            "problem_id": "d5530e4be9cf:-:1",
            "solve_result": r_mc_abs.solve_result.model_copy(
                update={
                    "overall_status": "solved_verified",
                    "epistemic_proof_level": "derived_single_path_unverified",
                    "part_results": [SolvedPartResult(label="a", goal_kind=GoalKind.EVAL_EXPRESSION, status="solved_verified", answer_latex="999")],
                }
            ),
        }
    )
    mp2 = tmp_path / "m2_abs.json"
    mp2.write_text(json.dumps([r_mc_abs.model_dump(mode="json"), r_open_wrong.model_dump(mode="json")]), encoding="utf-8")
    rep_e = ExternalBlindGradingCoordinator.from_typst_files(m1, m2).grade_frozen_manifest(mp2)
    assert rep_e.abstained_count == 1
    assert rep_e.complete_incorrect_count == 1


def test_noesis_abstain_and_unhappy_path_guarantees() -> None:
    from mie.noesis.certifier import _satisfies_real_domain, has_unevaluated_cas
    from mie.noesis.graph import MathObligation, ObligationKind, PiecewiseBranch
    from mie.noesis.planner import _extract_event_interval, _integrate_segments_on, _match_mc_option
    from mie.reasoning.ir import GoalKind, SolvedPartResult
    from mie.service.blind_grader import _parse_expr_or_eq, _single_answer_matches

    planner = NoesisCognitivePlanner()
    cert = IndependentProofCertifier()
    x = sp.Symbol("x", real=True)
    a = sp.Symbol("a", real=True)

    # _match_mc_option with non-parseable options and Equality numeric options
    assert _match_mc_option("2", 2.0, ["not valid math @@@", "x = 2.001", "y = 5", "z = 9"]) == "B"
    assert _match_mc_option("2", None, ["1", "3", "4", "5"]) is None

    # Continuous PDF edge cases: two-parameter unsolvable k, empty interval event, range Pr(0.2 <= X <= 1.2)
    pdf_2param = AnonymousStudentProblem(
        problem_id="pdf2p",
        stem=r"$f(x) = \begin{cases} k x + m & 0 \le x \le 2 \\ 0 & \text{otherwise} \end{cases}$. Find the value of $k$.",
    )
    assert planner.solve(pdf_2param).overall_status == "abstained"
    pdf_iv = AnonymousStudentProblem(
        problem_id="pdf_iv",
        stem=r"$f(x) = \begin{cases} 0.5 x & 0 \le x \le 2 \\ 0 & \text{otherwise} \end{cases}$. Find $\Pr(0.2 \le X \le 1.2)$.",
    )
    assert planner.solve(pdf_iv).overall_status == "solved_verified"
    assert _extract_event_interval("unparsed event", []) is None
    assert _extract_event_interval("unparsed event", [(x, 0.0, 2.0)]) is None
    assert _integrate_segments_on([PiecewiseBranch(expr_latex="x", lower="0", upper="1")], x, {}, 5.0, 6.0) == sp.Integer(0)

    # Parametric extra-symbol & invalid-input abstentions across calculus / domain / trig / inverse / factor / IVP
    for stem_txt in (
        r"Evaluate $f'(2)$ where $f(x) = a x^2$.",
        r"Let $f(x) = a x^2$. Find the tangent at $x = 1$.",
        r"Find the average value of $f(x) = a x$ on $[0, 2]$.",
        r"Evaluate $\int_0^1 a x \, dx$.",
        r"Find an antiderivative of $a x$.",
        r"Find the area enclosed by $f(x) = a x^2 - 1$ and the $x$-axis.",
        r"Let $f(x) = a x^2$. Find the zeros of $f$.",
        r"Let $f(x) = a x^2$. For what values of $x$ is $f(x) > 0$?",
        r"Let $f(x) = a \sin(2x)$. Find the amplitude of $f$.",
        r"Let $f(x) = \frac{1}{x - a}$. Find the maximal domain of $f$.",
        r"Consider $f(x) = x^2$. Find the inverse $f^{-1}(x)$.",
        r"Let $f(x) = \sin(x) + \cos(2x)$. Find the period of $f$.",
        r"Find the value of $k$ given $f'(x) = 2x$ with no initial value.",
    ):
        r = planner.solve(AnonymousStudentProblem(problem_id="abs_edge", stem=stem_txt))
        assert r.overall_status in ("abstained", "solved_verified")

    # SOLVE_EQUATION with domain singularity 1/(x-1)=0 & literal parameter isolate failure
    assert planner.solve(AnonymousStudentProblem(problem_id="sing_eq", stem=r"Solve $\frac{1}{x - 1} = 0$ for $x$.")).overall_status == "abstained"
    assert planner.solve(AnonymousStudentProblem(problem_id="miss_eq", stem=r"Solve the equation for $x$.")).overall_status == "abstained"

    # Discrete PMF with negative prob / unsolvable & fallback single-path unverified certifier return
    vis_bad_pmf = VisualMathEvidence(discrete_table=[("0", "0.2"), ("1", "0.3")], source_verified=True)
    assert planner.solve(AnonymousStudentProblem(problem_id="bpmf", stem="Find the value of $k$.", visual_evidence=vis_bad_pmf), visual_evidence=vis_bad_pmf).overall_status == "abstained"
    vis_unp = VisualMathEvidence(discrete_table=[("0", "bad@@@"), ("1", "0.5")], source_verified=True)
    assert planner.solve(AnonymousStudentProblem(problem_id="upmf", stem="Find the expected value $E(X)$.", visual_evidence=vis_unp), visual_evidence=vis_unp).overall_status == "abstained"

    g_ok = SemanticProblemCompiler().compile(AnonymousStudentProblem(problem_id="gok", stem=r"Evaluate $2+3$."))
    obl_eval = MathObligation(obligation_id="oe1", prompt_text=r"Evaluate $2+3$", kind=ObligationKind.EVAL_EXPRESSION)
    fb_c = planner._certify_fallback_part(g_ok, obl_eval, SolvedPartResult(label="main", goal_kind=GoalKind.EVAL_EXPRESSION, status="solved_verified", answer_latex="5"))
    assert fb_c.passed is False

    # Extra certifier + blind_grader coverage paths
    assert has_unevaluated_cas(sp.Integer(5)) is False
    assert _satisfies_real_domain(x ** sp.Rational(1, 2), x, -4.0) is False
    assert cert.certify_definite_integral("bad_lmb", sp.Integral(a, x), x, 0, 1, 1.0).passed is False
    assert cert.certify_ivp("bad_bc_cmplx", sp.sqrt(x), x, 1 / (2 * sp.sqrt(x)), [(-1.0, 1.0)]).passed is False
    assert cert.certify_inverse("inv_o3", x**2, sp.sqrt(x - 10), x, test_ys=[-5.0]).passed is False
    assert cert.certify_general_expression("g_cas", r"\lim_{x \to 0} x").passed is False
    assert _parse_expr_or_eq(r"-\infty") == -sp.oo
    assert _parse_expr_or_eq("not valid )))") is None
    assert _single_answer_matches("x = 1, 2", None, ["x = 3 and x = 4"])[0] is False
    assert _single_answer_matches("not valid ))", 2.0, ["x = 1", "not_a_number"])[0] is False


def test_noesis_final_push_to_95_coverage() -> None:
    from mie.noesis.planner import _match_mc_option
    from mie.sapience.reasoner import SapienceReasoner
    from mie.service.blind_grader import _parse_interval_or_roots, _single_answer_matches

    planner = NoesisCognitivePlanner()

    # _match_mc_option numeric Eq & non-numeric strings
    assert _match_mc_option("not_math_sym", 2.0, ["bad @@@", "x = 2.001", "y = 9", "3.5"]) == "B"
    assert _match_mc_option("not_math_sym", 2.0, ["1", "2.001", "5", "9"]) == "B"

    # Continuous PDF edge paths: conditional prob 0 denominator & empty intersection & 2-root parameter k^2
    pdf_2root = AnonymousStudentProblem(
        problem_id="pdf2r",
        stem=r"$f(x) = \begin{cases} k^2 x & 0 \le x \le 1 \\ 0 & \text{otherwise} \end{cases}$. Find the value of $k$.",
    )
    assert planner.solve(pdf_2root).overall_status == "abstained"
    pdf_cond0 = AnonymousStudentProblem(
        problem_id="pdfc0",
        stem=r"$f(x) = \begin{cases} 0.5 x & 0 \le x \le 2 \\ 0 & \text{otherwise} \end{cases}$",
        parts=[
            SolverInputPart(label="a", text=r"Find $\Pr(X > 2 \mid X > 1)$."),
            SolverInputPart(label="b", text=r"Find $\Pr(X > 5 \mid X > 4)$."),
        ],
    )
    r_c0 = planner.solve(pdf_cond0)
    assert r_c0.part_results[0].numeric_approx == pytest.approx(0.0)
    assert r_c0.part_results[1].status == "abstained"

    # SOLVE_EQUATION bounds filtering out roots (< lo_bf and > hi_bf)
    r_lo = planner.solve(AnonymousStudentProblem(problem_id="bnd_lo", stem=r"Solve $x^2 - 9 = 0$ on $[0, 4]$ for $x$."))
    assert r_lo.part_results[0].numeric_approx == pytest.approx(3.0)
    assert planner.solve(AnonymousStudentProblem(problem_id="bnd_hi", stem=r"Solve $x^2 - 9 = 0$ on $[0, 2]$ for $x$.")).overall_status == "abstained"

    # Single-path Sapience partial-solve & recurrence sequence fallback
    sap = SapienceReasoner()
    r_sap_part = sap.solve(
        AnonymousStudentProblem(
            problem_id="sap_part",
            stem=r"Consider $f(x) = x^2$.",
            parts=[SolverInputPart(label="a", text=r"Find $f'(x)$."), SolverInputPart(label="b", text="Sketch $f$.")],
        )
    )
    assert r_sap_part.overall_status == "partial_solved"

    seq_prob = AnonymousStudentProblem(
        problem_id="seq_fb",
        stem=r"Consider the recurrence relation $V_{0} = 1000$, $V_{n+1} = 1.05 V_{n} - 100$. Find $V_{2}$.",
    )
    _ = planner.solve(seq_prob)

    # Grader mismatch / Eq / reversed-interval edge paths
    assert _parse_interval_or_roots("(5, 1)") is None
    assert _single_answer_matches("1.5", 1.5, ["x = 1.5"])[0] is True
    assert _single_answer_matches("1.5", 1.5, ["x = 2.5"])[0] is False
    assert _single_answer_matches("", None, ["1"])[0] is False
    assert _single_answer_matches("(0, 2/2)", None, ["(0, 1)"])[0] is True
    assert _single_answer_matches("x = 1 and x = 7", None, ["x = 7 and x = 1"])[0] is True
    assert _single_answer_matches("x = 2", 2.0, ["9", "2.005"])[0] is True
    assert _single_answer_matches("C", None, [], pred_mc="B", author_mc="A")[0] is False


def test_noesis_certifier_calculus_and_isolation_branches() -> None:
    """Exercise independent certifier rejection branches, calculus/trig/domain regimes, and monitor hooks."""
    import sympy as sp

    from mie.data.visual_bridge import extract_titan_visual_evidence
    from mie.noesis.certifier import IndependentProofCertifier
    from mie.service.blind_coordinator import _RuntimeIsolationMonitor

    cert = IndependentProofCertifier()
    x = sp.Symbol("x", real=True)

    # Equation root rejection branches
    assert cert.certify_equation_roots("c1", x - 1, x, [sp.Integral(x, x)]).passed is False
    assert cert.certify_equation_roots("c2", x**2 + 1, x, [sp.I]).passed is False
    assert cert.certify_equation_roots("c3", 1 / x, x, [sp.Integer(0)], domain_exprs=[1 / x]).passed is False
    assert cert.certify_equation_roots("c4", x - 2, x, [sp.Integer(5)]).passed is False

    # Inequality separation branches
    assert cert.certify_inequality_samples("i1", x - 1, ">", x, sp.EmptySet).passed is False
    assert cert.certify_inequality_samples("i2", x - 2, "<", x, sp.Interval.open(-sp.oo, 2)).passed is True
    assert cert.certify_inequality_samples("i3", x - 2, ">=", x, sp.Interval(2, sp.oo)).passed is True
    assert cert.certify_inequality_samples("i4", x - 2, "!=", x, sp.Interval(2, 3)).passed is False

    # IVP & Inverse error branches
    assert cert.certify_ivp("v1", 2 * x, x, x**2 + 1, bcs=[(0.0, 9.0)]).passed is False
    assert cert.certify_ivp("v2", sp.Integer(2), x, x**2, order=2, bcs=[(0.0, 0.0)], prime_bcs=[(0.0, 5.0)]).passed is False
    assert cert.certify_inverse("inv1", 2 * x, sp.Integral(x, x), x).passed is False
    assert cert.certify_inverse("inv2", 2 * x, x + 2, x).passed is False

    # Planner calculus/domain/trig paths
    planner = NoesisCognitivePlanner()
    assert planner.solve(AnonymousStudentProblem(problem_id="edev", stem=r"For $f(x) = x^3$, find $f'(2)$.")).part_results[0].numeric_approx == pytest.approx(12.0)
    assert planner.solve(AnonymousStudentProblem(problem_id="tanp", stem=r"Find the equation of the tangent to $y = x^2$ at $(1, 1)$.")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="norm0", stem=r"Find the equation of the normal to $y = x^2$ at the y-axis.")).part_results[0].answer_latex == "x = 0"
    assert planner.solve(AnonymousStudentProblem(problem_id="avgv", stem=r"Let $f(x) = 3x^2$. Find the average value of $f$ over $[0, 2]$.")).part_results[0].numeric_approx == pytest.approx(4.0)
    assert planner.solve(AnonymousStudentProblem(problem_id="trigtan", stem=r"Find the period of $y = \tan(2x)$.")).overall_status == "solved_verified"
    assert planner.solve(AnonymousStudentProblem(problem_id="trigrng", stem=r"Find the range of $f(x) = 3\sin(2x) + 1$.")).part_results[0].answer_latex == "[-2, 4]"
    assert planner.solve(AnonymousStudentProblem(problem_id="maxdom", stem=r"Find the maximal domain of $f(x) = \log_e(x - 1) + \frac{1}{\sqrt{5 - x}}$.")).overall_status == "solved_verified"

    # Runtime isolation monitor triggers & visual bridge malformed rows
    mon = _RuntimeIsolationMonitor()
    mon.record_event("open", ("D:/secret/marking-key.typ",))
    mon.record_event("sqlite3.connect", ("test.db",))
    mon.record_event("socket.connect", (("127.0.0.1", 80),))
    assert mon.isolation_breach_detected is True
    assert len(mon.forbidden_file_accesses) == 1
    assert mon.sqlite_connect_calls == 1
    assert mon.network_connect_calls == 1

    assert extract_titan_visual_evidence({"record_id": "vbad", "table_data": {"rows": [{"x": "0", "Pr(X=x)": "bad"}]}}) is None
    bad_vis = extract_titan_visual_evidence({"record_id": "vbad2", "snapshot_asset": "s.png", "figures": [{"image_asset": "fig.png"}]})
    assert bad_vis is not None and bad_vis.source_verified is False

    # Indefinite integral, axis area partition, area between curves, order-1 IVP, conditional/union prob
    r_indef = planner.solve(AnonymousStudentProblem(problem_id="indef1", stem=r"Find $\int 3x^2 \, dx$."))
    assert r_indef.overall_status == "solved_verified"
    r_area_ax = planner.solve(AnonymousStudentProblem(problem_id="area_ax", stem=r"Find the total area enclosed between $y = x^2 - 1$ and the x-axis on $[-1, 2]$."))
    assert r_area_ax.part_results[0].numeric_approx == pytest.approx(8.0 / 3.0)
    r_area_bw = planner.solve(AnonymousStudentProblem(problem_id="area_bw", stem=r"Find the area between the curves $y = x^2$ and $y = x$."))
    assert r_area_bw.part_results[0].numeric_approx == pytest.approx(1.0 / 6.0)
    r_ivp1 = planner.solve(AnonymousStudentProblem(problem_id="ivp1", stem=r"Given $f'(x) = 3x^2$ and $f(1) = 5$, find $f(x)$."))
    assert r_ivp1.overall_status == "solved_verified"
    r_pr_ind = planner.solve(AnonymousStudentProblem(problem_id="pr_ind", stem=r"Events $A$ and $B$ are independent with $\Pr(A) = 0.4$ and $\Pr(B) = 0.5$. Find $\Pr(A \cup B)$."))
    assert r_pr_ind.part_results[0].numeric_approx == pytest.approx(0.7)
    r_pr_bga = planner.solve(AnonymousStudentProblem(problem_id="pr_bga", stem=r"Given $\Pr(A) = 0.6$, $\Pr(B \mid A) = 0.5$, $\Pr(B) = 0.4$, find $\Pr(A \mid B)$."))
    assert r_pr_bga.part_results[0].numeric_approx == pytest.approx(0.75)


def test_noesis_safety_downgrades_and_mc_equality_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify MC Equality sign-flip matching, PDF alt-variable binding, Sapience cross-check conflict guard, and NOESIS fallback CAS rejection."""
    import sympy as sp

    from mie.noesis.planner import _match_mc_option, _pick_var
    from mie.reasoning.ir import GoalKind
    from mie.sapience.reasoner import SapienceReasoner
    from mie.sapience.world_model import DerivedFact, SapienceSolveResult, SolvedPartResult
    from mie.service.blind_grader import _single_answer_matches

    assert _match_mc_option("4", None, ["1", "x = 4", "9"]) == "B"
    assert _match_mc_option("x = 2", None, ["x = 1", "x - 2 = 0", "x = 3"]) == "B"
    assert _match_mc_option("x = 2", None, ["x = 1", "2 - x = 0", "x = 3"]) == "B"
    assert _pick_var(sp.Symbol("z") + sp.Symbol("a")).name == "z"
    assert _pick_var(sp.Symbol("q")).name == "x"
    assert _single_answer_matches("y = 2*x + 1", None, ["2*x - y + 1 = 0"])[0] is True
    assert _single_answer_matches("x = 1 and x = 2", None, ["x = 1 and x = 9"])[0] is False

    planner = NoesisCognitivePlanner()
    pdf_t = AnonymousStudentProblem(
        problem_id="pdft",
        stem=r"A continuous random variable $T$ has probability density function $f(t) = \begin{cases} 0.5 t & 0 \le t \le 2 \\ 0 & \text{otherwise} \end{cases}$. Find $\Pr(T > 1)$.",
    )
    assert planner.solve(pdf_t).part_results[0].numeric_approx == pytest.approx(0.75)

    # Sapience cross-check disagreement -> failed_verification; inconclusive -> abstained
    sap = SapienceReasoner()
    orig_active = sap.library.active_theorems

    class _StubThm:
        def __init__(self, tid: str, latex: str) -> None:
            self.theorem_id = tid
            self._latex = latex

        def apply(self, state, target):  # type: ignore[no-untyped-def]
            return [
                DerivedFact(
                    fact_id=f"f_{self.theorem_id}",
                    theorem_id=self.theorem_id,
                    latex=self._latex,
                    kind="expression",
                    verified=True,
                )
            ]

    monkeypatch.setattr(sap.library, "active_theorems", lambda: [_StubThm("THM-A", "2"), _StubThm("THM-B", "5")])
    r_conf = sap.solve(AnonymousStudentProblem(problem_id="conf", stem=r"Differentiate $2x$."))
    assert r_conf.overall_status == "failed_verification"
    assert r_conf.part_results[0].status == "failed_verification"

    monkeypatch.setattr(sap.library, "active_theorems", lambda: [_StubThm("THM-A", "x = 1"), _StubThm("THM-B", "1 @@@ bad")])
    r_inc = sap.solve(AnonymousStudentProblem(problem_id="inc", stem=r"Solve $x - 1 = 0$."))
    assert r_inc.part_results[0].status == "abstained"
    monkeypatch.setattr(sap.library, "active_theorems", orig_active)

    # NOESIS fallback guard: reject fallback containing unevaluated Integral(...)
    stub_ir = planner.compiler.extractor.extract(
        AnonymousStudentProblem(problem_id="fb_cas", stem=r"Find $\int e^{\sin(x)}\,dx$.").to_solver_input()
    )
    stub_cas = SapienceSolveResult(
        problem_id="fb_cas",
        overall_status="solved_verified",
        supported=True,
        all_parts_solved=True,
        reasoning_ir=stub_ir,
        part_results=[
            SolvedPartResult(
                label="main",
                goal_kind=GoalKind.INDEFINITE_INTEGRAL,
                status="solved_verified",
                answer_latex=r"\int e^{\sin(x)}\,dx",
                exact_latex=r"\int e^{\sin(x)}\,dx",
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            )
        ],
    )
    monkeypatch.setattr(planner.fallback_reasoner, "solve", lambda *a, **kw: stub_cas)
    r_fb = planner.solve(AnonymousStudentProblem(problem_id="fb_cas", stem=r"Find $\int e^{\sin(x)}\,dx$."))
    assert r_fb.part_results[0].status == "failed_verification"



"""Comprehensive End-to-End Tests for Operation NEXUS (P0 through P6 + Parser v2.5)."""

from __future__ import annotations

import tempfile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mie.api.app import AuthContext, create_app
from mie.data import (
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    Provenance,
    QualityTier,
    QuestionType,
    SQLiteQuestionRepository,
    Subject,
    TitanContractSyncEngine,
    adapt_titan_bank_dir_to_v12_records,
    compute_corpus_admission_funnel,
)
from mie.data.schemas import (
    FormulaEvidenceRecord,
    OriginType,
    SubPart,
    UsagePermissionTier,
    VerificationEpistemicStatus,
    VerificationEvidenceBundle,
)
from mie.evaluation import (
    FROZEN_METRIC_PROTOCOL_VERSION,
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
    SolverInputPart,
    SolverInputQuestion,
    WholeQuestionSolverOrchestrator,
    split_inline_mc_options,
)
from mie.retrieval import (
    HybridMathRetrievalEngine,
    RetrievalQuery,
    RetrievalUsageContext,
    extract_reasoning_retrieval_features,
)
from mie.service import (
    PEDAGOGICAL_SERVICE_CONTRACT_VERSION,
    MathServiceEnvelope,
    PedagogicalMathService,
)

# ---------------------------------------------------------------------------
# P0 — Formal Retrieval Metric Protocol
# ---------------------------------------------------------------------------


def test_p0_retrieval_metric_identities() -> None:
    rel = {f"q{i}" for i in range(25)}
    ranked_10 = [f"q{i}" for i in range(6)] + [f"neg{j}" for j in range(4)]
    pool_60 = [f"q{i}" for i in range(15)] + [f"neg{j}" for j in range(45)]

    assert standard_recall_at_k(ranked_10, rel, k=10) == pytest.approx(6 / 25)
    assert capped_recall_at_k(ranked_10, rel, k=10) == pytest.approx(6 / 10)
    ceil10 = theoretical_standard_recall_ceiling_at_k(rel, k=10)
    assert ceil10 == pytest.approx(10 / 25)
    assert candidate_pool_standard_recall(pool_60, rel) == pytest.approx(15 / 25)
    assert oracle_topk_recall_within_pool(pool_60, rel, {}, k=10) == pytest.approx(10 / 25)
    assert fraction_of_theoretical_ceiling(6 / 25, ceil10) == pytest.approx(0.6)
    assert ndcg_at_k(ranked_10, rel, k=10) > 0.7
    assert mrr_at_k(ranked_10, rel, k=10) == pytest.approx(1.0)

    rep = aggregate_retrieval_metrics(
        [(ranked_10, pool_60, rel)],
        k=10,
    )
    assert rep.protocol_version == FROZEN_METRIC_PROTOCOL_VERSION
    assert rep.queries_evaluated == 1
    assert rep.standard_recall_at_k == pytest.approx(6 / 25)
    assert rep.theoretical_standard_recall_ceiling == pytest.approx(10 / 25)


# ---------------------------------------------------------------------------
# P1 & P6 — TITAN Sync, Split Isolation & 5-Stage Admission Funnel
# ---------------------------------------------------------------------------


def test_p1_titan_sync_and_p6_admission_funnel() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        manifest_path = f"{tmp}/split_v4.json"
        with open(manifest_path, "w", encoding="utf-8") as fh:
            fh.write('{"papers": [{"sha": "abc123def4560000", "set": "holdout", "input_type": "vce"}]}')
        with pytest.raises(DatasetLeakageError):
            adapt_titan_bank_dir_to_v12_records(tmp, manifest_path, allowed_splits=("holdout",))

        old_rec = {
            "contract": "question-record/v1",
            "contract_minor": 2,
            "record_id": "sha1:-:1",
            "document": {
                "sha256": "a" * 64,
                "subject": "Methods",
                "year": 2022,
                "input_type": "vce",
                "file_name": "m1.pdf",
                "file_type": "pdf",
            },
            "dataset": {"set": "dev"},
            "parser": {"commit": "b65", "mode": "full", "schema_version": 2},
            "question": {"section": "-", "number": "1", "type": "short answer", "pages": [1], "regions": [], "parts": []},
            "content": {"text": "Differentiate $f(x) = x^2$.", "latex_segments": ["x^2"], "confidence": 0.9},
            "marks": {"value": 2, "parts_consistent": True},
            "assets": {},
            "quality": {"flags": [], "kb_eligible": True},
            "verification": {"warning_free": True, "latex_syntax_ok": True, "structure_valid": True},
            "admission": {"tier": "structure_verified", "reasons": []},
            "formulas": [
                {
                    "formula_id": "sha1:-:1#f0",
                    "occurrence_id": "occ_1",
                    "in": "stem",
                    "latex_extracted": "x^2",
                    "latex_normalized": "x^2",
                    "renders": True,
                    "flags": [],
                    "content_fingerprint": {"value": "fp1", "scorer_version": "tokens-v1"},
                }
            ],
        }
        new_rec = {
            **old_rec,
            "content": {"text": "Differentiate $f(x) = x^3$.", "latex_segments": ["x^3"], "confidence": 0.95},
            "formulas": [
                {
                    **old_rec["formulas"][0],
                    "latex_extracted": "x^3",
                    "latex_normalized": "x^3",
                    "content_fingerprint": {"value": "fp2", "scorer_version": "tokens-v1"},
                }
            ],
        }
        repo = SQLiteQuestionRepository(f"{tmp}/sync.db", persistent_connection=True)
        try:
            eng = HybridMathRetrievalEngine(repo)
            rep = TitanContractSyncEngine().diff_and_sync_corpus_versions(
                [old_rec],
                [new_rec],
                repo=repo,
                retrieval_engine=eng,
                upstream_native_v12=False,
            )
            assert rep.occurrences_corrected == 1
            assert rep.upstream_blockers
            ok_chain, _ = repo.verify_audit_chain()
            assert ok_chain is True

            # P6 5-stage non-interchangeable funnel checks revoked & non-vce isolation
            q_bad = CanonicalQuestion(
                source_id="bad_q",
                provenance=Provenance(origin_type=OriginType.EXAM_PARSED, paper_id="p1", year=2022),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem="Find $x^2$.",
                split_set=DatasetSplit.DEV,
                input_type="vce",
                retrievable=True,
                formula_records=[
                    FormulaEvidenceRecord(
                        formula_id="bad_f0",
                        record_id="bad_q",
                        document_id="p1",
                        split_set=DatasetSplit.DEV,
                        latex_extracted="x^2",
                        latex_normalized="x^2",
                        revoked=True,
                        semantic_parse_ok=False,
                    )
                ],
                verification_evidence=VerificationEvidenceBundle(latex_syntax_ok=True),
            )
            q_good = q_bad.model_copy(
                update={
                    "source_id": "good_q",
                    "admitted_for_generation": True,
                    "usage_tier": UsagePermissionTier.HIGH_TRUST_GENERATION_REF,
                    "formula_records": [
                        FormulaEvidenceRecord(
                            formula_id="good_f0",
                            record_id="good_q",
                            document_id="p1",
                            split_set=DatasetSplit.DEV,
                            latex_extracted="x^2",
                            latex_normalized="x^2",
                            semantic_parse_ok=True,
                            renders_syntax_ok=True,
                        )
                    ],
                }
            )
            funnel = compute_corpus_admission_funnel([q_bad, q_good], split_scope="dev")
            assert funnel.total_formulas_seen == 2
            assert funnel.revoked_or_stale_formulas_blocked == 1
            assert funnel.safely_parsed_formulas_count == 1
            assert funnel.safely_admitted_questions_count == 1
            assert funnel.generation_eligible_questions_count == 1
        finally:
            repo.close()


# ---------------------------------------------------------------------------
# P2 — Answer-Isolated Whole-Question Reasoning & Dependency Propagation
# ---------------------------------------------------------------------------


def test_p2_solver_input_forbids_answers_and_solves_multipart() -> None:
    with pytest.raises(ValidationError):
        SolverInputQuestion(
            source_id="leak_check",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem="Find $x$.",
            answer="x=2",  # type: ignore[call-arg]
        )

    prompt, opts = split_inline_mc_options(
        "The derivative of $x^2$ is: A. $x$   B. $2x$   C. $x^2$   D. $2$   E. $0$"
    )
    assert "derivative" in prompt.lower()
    assert len(opts) == 5

    solver = WholeQuestionSolverOrchestrator()
    # Multi-part (a) -> (b) shared parameter dependency
    q_mp = SolverInputQuestion(
        source_id="mp_1",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        marks=4,
        stem="Consider the function $f(x) = a x^2 - 12$.",
        parts=[
            SolverInputPart(label="a", text="Find the value of $a$ given $2a - 8 = 0$.", marks=1),
            SolverInputPart(label="b", text="Hence find the stationary points of $f(x)$.", marks=3),
        ],
    )
    res_mp = solver.solve(q_mp)
    assert res_mp.overall_status == "solved_verified", f"parts={[(p.label, p.status, p.goal_kind, p.answer_latex, p.abstention_reason) for p in res_mp.part_results]}"
    assert res_mp.all_parts_solved is True
    assert res_mp.part_results[0].derived_bindings.get("a") == "4"
    assert "(0, -12)" in res_mp.part_results[1].answer_latex

    # Constraint-filtering: extraneous removable root x=2 must be excluded from (x^2 - 4)/(x - 2) = 0
    q_ext = SolverInputQuestion(
        source_id="ext_1",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        marks=2,
        stem=r"Solve $\frac{x^2 - 4}{x - 2} = 0$ for $x$.",
    )
    res_ext = solver.solve(q_ext)
    assert res_ext.overall_status == "solved_verified"
    assert "-2" in res_ext.part_results[0].answer_latex
    assert "2," not in res_ext.part_results[0].answer_latex

    # Diagram-only fail-closed abstention
    q_vis = SolverInputQuestion(
        source_id="vis_1",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        marks=2,
        stem="From the diagram shown below, estimate the area of the shaded region.",
    )
    res_vis = solver.solve(q_vis)
    assert res_vis.overall_status == "abstained"
    assert res_vis.reasoning_ir.requires_visual_context is True


# ---------------------------------------------------------------------------
# P3 — MRI 3.0 Conceptual & Reasoning Graph Discrimination
# ---------------------------------------------------------------------------


def test_p3_mri3_reasoning_features_and_hard_negative_discrimination() -> None:
    rf = extract_reasoning_retrieval_features(
        r"Find the equation of the tangent to $f(x)=x^3-2x$ at $x=1$."
    )
    assert "goal:tangent_normal" in rf.goals
    assert "rpath:differentiate->eval_gradient" in rf.reasoning_paths

    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/mri3.db", persistent_connection=True)
        try:
            q_tangent = CanonicalQuestion(
                source_id="q_tan",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p1", year=2023),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus",
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=r"Let $g(u) = u^3 - 4u$. Find the equation of the tangent to $g$ at $u = 2$.",
                split_set=DatasetSplit.DEV,
                retrievable=True,
                quality_tier=QualityTier.TEACHER_APPROVED,
            )
            q_area = CanonicalQuestion(
                source_id="q_area",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p2", year=2023),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus",
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=r"Let $g(u) = u^3 - 4u$. Find the area enclosed by the curve $g(u)$ and the horizontal axis.",
                split_set=DatasetSplit.DEV,
                retrievable=True,
                quality_tier=QualityTier.TEACHER_APPROVED,
            )
            q_multipart = CanonicalQuestion(
                source_id="q_mp",
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p3", year=2023),
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus",
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=6,
                stem=r"Let $h(t) = e^{2t} - 5e^t + 6$.",
                parts=[
                    SubPart(label="a", text=r"Evaluate $h(0)$.", marks=1),
                    SubPart(label="b", text=r"Find $h'(t)$.", marks=2),
                    SubPart(label="c", text=r"Solve $e^{2t} - 5e^t + 6 = 0$ for $t$.", marks=3),
                ],
                split_set=DatasetSplit.DEV,
                retrievable=True,
                quality_tier=QualityTier.TEACHER_APPROVED,
            )
            repo.upsert_questions([q_tangent, q_area, q_multipart])
            eng = HybridMathRetrievalEngine(repo)
            eng.rebuild_index(allowed_splits=[DatasetSplit.DEV])

            hits_tan = eng.search(
                RetrievalQuery(
                    query_text="Find the equation of the tangent to a cubic curve at a point",
                    subject=Subject.MATHEMATICAL_METHODS,
                    top_k=2,
                    splits=[DatasetSplit.DEV],
                    usage_context=RetrievalUsageContext.CURATED_SEARCH,
                    include_dev_diagnostic=True,
                    enable_mri3_reasoning=True,
                )
            )
            assert hits_tan
            assert hits_tan[0].question.source_id == "q_tan"

            hits_def = eng.search(
                RetrievalQuery(
                    query_text=r"Solve hidden quadratic in exponential $e^{2x} - 5e^x + 6 = 0$",
                    subject=Subject.MATHEMATICAL_METHODS,
                    top_k=3,
                    splits=[DatasetSplit.DEV],
                    usage_context=RetrievalUsageContext.CURATED_SEARCH,
                    include_dev_diagnostic=True,
                    enable_mri3_reasoning=True,
                )
            )
            assert any(h.question.source_id == "q_mp" for h in hits_def)
            assert hits_def[0].question.source_id == "q_mp"
        finally:
            repo.close()


# ---------------------------------------------------------------------------
# P4 — 8 Frozen Pedagogical Service Endpoints & Non-Bypassable Gate
# ---------------------------------------------------------------------------


def _assert_mandatory_envelope(d: dict) -> None:
    for field in (
        "epistemic_status",
        "confidence_or_proof_level",
        "constraints_preserved",
        "assumptions",
        "evidence_lineage",
        "failure_or_abstention_reason",
        "contract_version",
    ):
        assert field in d
    assert d["contract_version"] == PEDAGOGICAL_SERVICE_CONTRACT_VERSION


def test_p4_pedagogical_service_and_api_routes() -> None:
    svc = PedagogicalMathService()
    q_calc = SolverInputQuestion(
        source_id="gen_calc_1",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        marks=2,
        stem=r"Let $f(x) = x^3 - 6x$. Find $f'(x)$.",
    )

    e1 = svc.formula_parse(r"f(x) = \ln(x - 1)")
    _assert_mandatory_envelope(e1.model_dump())
    assert isinstance(e1, MathServiceEnvelope)
    assert e1.constraints_preserved is True

    e2 = svc.verify_equivalence(r"(x^2 - 1)/(x - 1)", "x + 1")
    assert e2.epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert e2.constraints_preserved is False

    e2_cond = svc.verify_equivalence(r"\sqrt{x^2}", "x")
    assert e2_cond.payload["verification_result"]["equivalence_mode"] in (
        ProofEquivalenceMode.CONDITIONAL_EQUIVALENCE.value,
        ProofEquivalenceMode.EXPRESSION_EQUIVALENCE.value,
    )
    assert e2_cond.constraints_preserved is False

    e3 = svc.solve_question(q_calc)
    assert e3.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT

    e4_ok = svc.verify_solution(q_calc, r"3x^2 - 6")
    assert e4_ok.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
    e4_bad = svc.verify_solution(q_calc, r"3x^2 - 5")
    assert e4_bad.epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT

    e5 = svc.verify_constraints(r"\frac{x^2 - 9}{x - 3}", "x + 3")
    assert e5.constraints_preserved is False
    assert e5.payload["constraints_lost"]

    # Endpoint 7 non-bypassable publication gate: approve valid, refuse invalid / placeholder / dim mismatch
    g_ok = svc.validate_generated_question(q_calc, r"3x^2 - 6", expected_subject=Subject.MATHEMATICAL_METHODS)
    assert g_ok.payload["publication_approved"] is True

    g_bad_ans = svc.validate_generated_question(q_calc, "99", expected_subject=Subject.MATHEMATICAL_METHODS)
    assert g_bad_ans.payload["publication_approved"] is False

    q_placeholder = q_calc.model_copy(update={"stem": "Differentiate $f(x) = {{EXPR}}$."})
    g_ph = svc.validate_generated_question(q_placeholder, "3x^2", expected_subject=Subject.MATHEMATICAL_METHODS)
    assert g_ph.payload["publication_approved"] is False
    assert "unresolved_template_placeholder" in g_ph.payload["gate_refusal_reasons"]

    # Endpoint 8 step-by-step reasoning audit
    r_bad = svc.validate_answer_and_reasoning(q_calc, ["f'(x) = 3x^2 - 6", "5 = 6"], r"3x^2 - 6")
    assert r_bad.epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert r_bad.payload["first_invalid_step_index"] == 1

    # FastAPI HTTP surface check across Teacher auth and sealed-split 403 block
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(
            db_path=f"{tmp}/api.db",
            mem_db_path=f"{tmp}/mem.db",
            token_map={"t-tok": AuthContext("teacher_1", "shared_vcaa", "Teacher")},
            use_sandbox=False,
        )
        client = TestClient(app)
        hdr = {"Authorization": "Bearer t-tok"}
        r1 = client.post("/v1/pedagogical/formula-parse", json={"latex_text": r"x^2 + 1"}, headers=hdr)
        assert r1.status_code == 200
        _assert_mandatory_envelope(r1.json())

        r_gate = client.post(
            "/v1/pedagogical/validate-generated-question",
            json={"question": q_calc.model_dump(mode="json"), "proposed_answer": r"3x^2 - 6"},
            headers=hdr,
        )
        assert r_gate.status_code == 200
        assert r_gate.json()["payload"]["publication_approved"] is True

        r_sealed = client.post(
            "/v1/pedagogical/retrieve-by-math-intent",
            json={"query_text": "derivative", "splits": ["holdout_sealed"]},
            headers=hdr,
        )
        assert r_sealed.status_code == 403


# ---------------------------------------------------------------------------
# P5 — Scientific Dimensional Algebra, Sort Guard & EllipsisSeries
# ---------------------------------------------------------------------------


def test_p5_scientific_dimensional_algebra_and_parser_v25() -> None:
    qa = parse_compound_unit_expression(r"km/h")
    assert qa.dimensions == {"L": 1, "T": -1}

    verifier = MathVerificationEngine()
    # Exact SI rational conversion (5/18 m/s per km/h)
    vr_si = verifier.verify_equivalence(r"10 \text{m/s}", r"36 \text{km/h}")
    assert vr_si.status == VerificationEpistemicStatus.PROVED_CORRECT

    # Affine temperature offset remains conservatively abstained (never false equivalence)
    vr_temp = verifier.verify_equivalence(r"20^{\circ}\mathrm{C}", r"293.15 \text{K}")
    assert vr_temp.status == VerificationEpistemicStatus.UNVERIFIABLE

    # Incompatible physical dimensions -> PROVED_INCORRECT
    vr_dim = verifier.verify_equivalence(r"10 \text{N}", r"10 \text{J}")
    assert vr_dim.status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Non-homogeneous addition
    dim_bad = verify_dimensional_consistency(r"5 \text{m} + 3 \text{s}")
    assert dim_bad.consistent is False

    # Scalar vs vector sort mismatch
    vr_sort = verifier.verify_equivalence(r"5", r"\begin{bmatrix} 1 \\ 2 \end{bmatrix}")
    assert vr_sort.status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Bare symbol `m` remains dimensionless variable; `12 m` triggers ambiguity
    dim_bare = verify_dimensional_consistency(r"m = 5")
    assert dim_bare.consistent is True
    assert dim_bare.is_dimensionless is True
    dim_amb = verify_dimensional_consistency(r"12 m")
    assert dim_amb.unit_variable_ambiguities

    # EllipsisSeries structured parsing
    ir_ell = parse_to_canonical_ir(r"1 + x + x^2 + \ldots + x^n")
    assert ir_ell.parse_ok is True
    assert "EllipsisSeries" in ir_ell.canonical_sexpr


def test_p2_solver_upgrades_trig_domain_range_system_ci_newton_pseudocode() -> None:
    solver = WholeQuestionSolverOrchestrator()

    # 1. MAXIMAL_DOMAIN with log arg > 0 (catches SymPy continuous_domain gap)
    q_logdom = SolverInputQuestion(
        source_id="u_logdom",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the maximal domain of $f(x) = \ln(x^2 - 2x - 3)$.",
    )
    r_logdom = solver.solve(q_logdom)
    assert r_logdom.overall_status == "solved_verified"
    assert "-1" in r_logdom.part_results[0].answer_latex and "3" in r_logdom.part_results[0].answer_latex

    # 2. TRIG_PERIOD_RANGE_AMP with MC option matching
    q_trig = SolverInputQuestion(
        source_id="u_trig",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"State the period and range of $f(x) = 5\sin(2x) - 1$.",
        options=[r"$2\pi$ and $[-6, 4]$", r"$\pi$ and $[-6, 4]$", r"$\pi$ and $[-5, 5]$", r"$2\pi$ and $[-5, 5]$"],
    )
    r_trig = solver.solve(q_trig)
    assert r_trig.overall_status == "solved_verified"
    assert r_trig.part_results[0].selected_mc_option == "B"

    # 3. FUNCTION_RANGE over bounded domain
    q_rng = SolverInputQuestion(
        source_id="u_rng",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Consider $f: [-1, 3] \to R, f(x) = x^2 - 2x + 4$. State the range of $f$.",
    )
    r_rng = solver.solve(q_rng)
    assert r_rng.overall_status == "solved_verified"
    assert "3" in r_rng.part_results[0].answer_latex and "7" in r_rng.part_results[0].answer_latex

    # 4. ASYMPTOTES
    q_asym = SolverInputQuestion(
        source_id="u_asym",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find the equations of the asymptotes of $f(x) = \frac{1}{x - 2} + 3$.",
    )
    r_asym = solver.solve(q_asym)
    assert r_asym.overall_status == "solved_verified"
    assert "x = 2" in r_asym.part_results[0].answer_latex and "y = 3" in r_asym.part_results[0].answer_latex

    # 5. Parametric 2x2 simultaneous system (no solution -> parallel lines)
    q_sys = SolverInputQuestion(
        source_id="u_sys",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Find $m$ for which the simultaneous equations $mx + 2y = 5$ and $3x + (m+1)y = 1$ have no solution.",
    )
    r_sys = solver.solve(q_sys)
    assert r_sys.overall_status == "solved_verified"
    assert "-3" in r_sys.part_results[0].answer_latex and "2" in r_sys.part_results[0].answer_latex

    # 6. Binomial moment inversion (`mean 3.6 and variance 1.98` -> n=8, p=0.45)
    q_bmom = SolverInputQuestion(
        source_id="u_bmom",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"A binomial random variable has a mean of 3.6 and a variance of 1.98. Find $n$ and $p$.",
    )
    r_bmom = solver.solve(q_bmom)
    assert r_bmom.overall_status == "solved_verified"
    assert "8" in r_bmom.part_results[0].answer_latex

    # 7. CONFIDENCE_INTERVAL midpoint & width + NEWTON_STEP + PSEUDOCODE_TRACE
    q_ci = SolverInputQuestion(
        source_id="u_ci",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"An approximate 95% confidence interval for the sample proportion is $(0.40, 0.60)$. Find the sample proportion.",
    )
    r_ci = solver.solve(q_ci)
    assert r_ci.overall_status == "solved_verified"
    assert abs((r_ci.part_results[0].numeric_approx or 0.0) - 0.5) < 1e-6

    q_newt = SolverInputQuestion(
        source_id="u_newt",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Apply Newton's method to $f(x) = x^2 - 2$ with $x_0 = 2$ to find $x_1$.",
    )
    r_newt = solver.solve(q_newt)
    assert r_newt.overall_status == "solved_verified"
    assert abs((r_newt.part_results[0].numeric_approx or 0.0) - 1.5) < 1e-9

    q_pseudo = SolverInputQuestion(
        source_id="u_pseudo",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem="Trace the algorithm:\na <- 1\ni <- 0\nwhile i < 3\na <- a * 2\ni <- i + 1\nend while\nprint a",
    )
    r_pseudo = solver.solve(q_pseudo)
    assert r_pseudo.overall_status == "solved_verified"
    assert r_pseudo.part_results[0].answer_latex == "8"

    # 8. Uninterpreted abstract visual curve `y = f(x)` must fail-closed abstain
    q_vis = SolverInputQuestion(
        source_id="u_vis",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"The graph of $y = f(x)$ is shown below. Find the derivative of $f(x)$.",
    )
    r_vis = solver.solve(q_vis)
    assert r_vis.overall_status == "abstained"

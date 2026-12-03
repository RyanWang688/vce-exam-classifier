"""Phase IV P0 Data Integrity, Six-Relationship Identity, Evidence-Driven Admission & A-G Attribution Tests."""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from mie.ai_gateway import AIGateway, AIGatewayRequest, DeterministicMockProvider
from mie.api import create_app
from mie.data import (
    CorpusRelationshipAnalyzer,
    DatasetLeakageError,
    DatasetSplit,
    OriginType,
    Provenance,
    QualityTier,
    QuestionDeduplicator,
    QuestionRelationshipType,
    QuestionType,
    SourceFidelityEvidence,
    SQLiteQuestionRepository,
    Subject,
    UsagePermissionTier,
    VerificationEpistemicStatus,
    assess_generation_originality,
    ingest_claude_bank_export,
    reevaluate_question_admission,
)
from mie.data.dedupe import skeleton_shingles
from mie.data.schemas import CanonicalQuestion
from mie.math_semantic import (
    ErrorAttributionCategory,
    ParseDiagnosticCategory,
    attribute_formula_outcome,
    build_formula_evidence_record,
)
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery, RetrievalUsageContext


def _mk_vce_q(sid: str, stem: str, *, paper_id: str = "p1", input_type: str = "vce") -> CanonicalQuestion:
    return CanonicalQuestion(
        source_id=sid,
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        stem=stem,
        input_type=input_type,
        provenance=Provenance(origin_type=OriginType.EXAM_PARSED, paper_id=paper_id),
    )


def _contract_v1_1_rec(
    record_id: str,
    *,
    text: str,
    split_set: str = "dev",
    input_type: str = "vce",
    sf_status: str = "not_verified",
    sf_method: str | None = None,
    sf_scope: str | None = None,
    semantics: str = "not_assessed",
    answers_status: str = "not_assessed",
    teacher_review: str = "not_assessed",
    confidence: float = 0.99,
    kb_eligible: bool = True,
    flags: list[str] | None = None,
    answers: list[dict] | None = None,
    formulas: list[dict] | None = None,
    contract_name: str = "question-record/v1",
    contract_minor: int = 1,
) -> dict:
    return {
        "contract": contract_name,
        "contract_minor": contract_minor,
        "record_id": record_id,
        "document": {
            "sha256": f"sha_{record_id.split(':')[0]:0<56}"[:64],
            "file_name": "2024-mm-exam1.pdf",
            "file_type": "pdf",
            "publisher": "VCAA",
            "year": 2024,
            "subject": "Mathematical Methods",
            "paper_type": "Exam 1",
            "input_type": input_type,
        },
        "dataset": {"split": "split-2026-12-01-v4.json", "set": split_set},
        "parser": {"commit": "586b33c", "mode": "rules"},
        "question": {
            "section": "Section A",
            "number": "1",
            "type": "short answer",
            "pages": [1],
            "regions": [{"page": 1, "top": 0.1, "bottom": 0.3, "shared_stem": False}],
            "parts": [{"label": "a", "parent": None, "marks": 3, "text": "Evaluate."}],
        },
        "content": {"text": text, "latex_segments": [], "source": "text-layer", "confidence": confidence},
        "marks": {"value": 3, "evidence": "sum-of-parts", "parts_consistent": True},
        "assets": {"snapshot": "snap1", "figures": []},
        "quality": {"flags": list(flags or []), "kb_eligible": kb_eligible},
        "formulas": formulas
        if formulas is not None
        else [
            {
                "formula_id": f"{record_id}#f0",
                "in": "stem",
                "index_in_text": 0,
                "latex_extracted": r"x^{2} + 3x",
                "latex_normalized": r"x^2 + 3x",
                "source": "text-layer",
                "raw_source": "none",
                "renders": True,
                "flags": [],
            }
        ],
        "verification": {
            "warning_free": not bool(flags),
            "latex_syntax_ok": True,
            "structure_valid": True,
            "source_fidelity": {"status": sf_status, "method": sf_method, "scope": sf_scope, "evidence_ref": None},
            "semantics": semantics,
            "answers": answers_status,
            "teacher_review": teacher_review,
            "uncertainty": [],
        },
        "admission": {"tier": "extracted", "parser_max_tier": "structure_verified", "reasons": []},
        **({"answers": answers} if answers is not None else {}),
    }


def test_p0_a_regression_black_hole_boilerplate_unreadable_and_order_invariance(tmp_path):
    # 1. Exact reproduction of `# # # #` black-hole bug: OCR garbled item is below informative shingle floor & non-substantive
    ocr_garble = _mk_vce_q("754ab:A:20", r"\(1_{0}(:,^{!}\),:,: A. \(\frac{2}{9}\) B. \(\frac{8}{9}\)")
    assert len(skeleton_shingles(ocr_garble.stem)) < 8
    from mie.data.dedupe import is_substantive_for_identity

    assert is_substantive_for_identity(ocr_garble) is False

    # SACE layout boilerplate & distinct math tasks never collide
    sace_graph = _mk_vce_q(
        "2d28:10",
        "A graph of \\(y=f(x)\\) is shown below: You may write on this page if you need more space to finish your answers.",
        paper_id="sace1",
    )
    sace_int = _mk_vce_q(
        "2d28:6",
        "Find all values of \\(a\\) for which \\(\\int_{-2}^{a}(3x^2+10x-1)\\,dx = -9\\). You may write on this page if you need more space to finish your answers.",
        paper_id="sace1",
    )
    unreadable_a = _mk_vce_q("unr:1", "The period of the function [EQUATION OR OBJECT: unreadable] is A. [EQUATION OR OBJECT: unreadable]", paper_id="p1")
    unreadable_b = _mk_vce_q("unr:2", "The period of the function [EQUATION OR OBJECT: unreadable] is A. [EQUATION OR OBJECT: unreadable]", paper_id="p2")
    param_var = _mk_vce_q("pvar:1", r"Find an antiderivative of \(\cos(-2x+3)\) on \([0, \pi]\).", paper_id="p1")
    param_var2 = _mk_vce_q("pvar:2", r"Find an antiderivative of \(\cos(5x-7)\) on \([0, \pi]\).", paper_id="p2")
    exact_1 = _mk_vce_q("ex:1", r"Solve \(e^{2x} - 3e^x + 2 = 0\) for real \(x\), showing all working steps.", paper_id="p3")
    exact_2 = _mk_vce_q("ex:2", r"Solve \(e^{2x} - 3e^x + 2 = 0\) for real \(x\), showing all working steps.", paper_id="p4")
    diff_task = _mk_vce_q("task:d", r"Find the gradient and derivative of \(f(x) = x^3 - 3x\) at \(x = 2\).", paper_id="p5")
    int_task = _mk_vce_q("task:i", r"Find the antiderivative integral of \(f(x) = x^3 - 3x\) for \(x \ge 0\).", paper_id="p5")

    ded = QuestionDeduplicator()
    ded.index([ocr_garble, sace_graph, unreadable_a, param_var, exact_1, diff_task])
    assert ded.check(sace_int) is None
    assert ded.check(unreadable_b) is None
    assert ded.check(int_task) is None
    assert ded.check(exact_2) is not None and ded.check(exact_2).reason == "exact_content_hash"

    # Order-independent 6-relationship analysis preserves every record & distinguishes Exact vs TemplateFamily
    pool = [ocr_garble, sace_graph, sace_int, unreadable_a, unreadable_b, param_var, param_var2, exact_1, exact_2, diff_task, int_task]
    g_fwd = CorpusRelationshipAnalyzer().analyze(pool)
    g_rev = CorpusRelationshipAnalyzer().analyze(list(reversed(pool)))
    assert [(e.edge_id, e.relationship_type) for e in g_fwd.edges] == [(e.edge_id, e.relationship_type) for e in g_rev.edges]
    assert g_fwd.canonical_representatives == g_rev.canonical_representatives
    assert any(e.relationship_type == QuestionRelationshipType.EXACT_DUPLICATE for e in g_fwd.edges)
    # Parameter variants remain distinct educational records, never deleted
    assert g_fwd.canonical_representatives["pvar:1"] == "pvar:1"
    assert g_fwd.canonical_representatives["pvar:2"] == "pvar:2"

    # Relationship F: Originality Assessment flags near-verbatim reference copy without deleting references
    orig_rep = assess_generation_originality(exact_2, [exact_1])
    assert orig_rep.originality_passed is False and orig_rep.risk_level == "high_copy_risk"


def test_p0_a_persistent_ledger_restart_concurrency_and_conservation(tmp_path):
    db_path = str(tmp_path / "ledger.db")
    recs = [
        _contract_v1_1_rec("runA:A:1", text=r"Differentiate \(f(x) = x^3 + 2x\) cleanly."),
        _contract_v1_1_rec("runA:A:2", text=r"Differentiate \(f(x) = x^3 + 2x\) cleanly."),
        _contract_v1_1_rec("runA:A:3", text="", input_type="unsupported:sace"),
        _contract_v1_1_rec("runA:A:4", text="Examiner report summary prose.", input_type="non_exam:report"),
    ]
    repo = SQLiteQuestionRepository(db_path)
    rep1, _, qs1 = ingest_claude_bank_export(recs, repo=repo, run_id="r-init")
    assert rep1.questions_accepted == 4 and rep1.stored_in_db_count == 4 and rep1.duplicates_skipped == 0
    assert rep1.exact_duplicates_linked == 1 and rep1.archive_only_count == 2
    assert rep1.reconciliation is not None and rep1.reconciliation.conservation_verified is True
    # Only VCE non-archive items are FTS-indexed (2 items, NEVER SACE/report)
    assert rep1.reconciliation.db_questions_count == 4
    assert rep1.reconciliation.db_fts_indexed_count == 2

    # Idempotent repeat import + concurrent batch writes retain exact DB conservation
    rep_repeat, _, _ = ingest_claude_bank_export(recs, repo=repo, run_id="r-repeat")
    assert rep_repeat.reconciliation is not None and rep_repeat.reconciliation.db_questions_count == 4

    errs: list[Exception] = []

    def _worker(idx: int) -> None:
        try:
            r = _contract_v1_1_rec(f"conc{idx}:A:1", text=rf"Evaluate \(\int_0^{idx + 1} x^2\,dx\) carefully.")
            ingest_claude_bank_export([r], repo=repo, run_id=f"conc-{idx}")
        except Exception as exc:  # pragma: no cover
            errs.append(exc)

    threads = [threading.Thread(target=_worker, args=(k,)) for k in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errs
    assert repo.count_questions() == 7

    # Simulate DB restart by reopening fresh repository instance on same SQLite file
    repo.close()
    reopened = SQLiteQuestionRepository(db_path)
    assert reopened.count_questions() == 7
    assert len(reopened.get_relationships("runA:A:1")) >= 1
    reopened.close()


def test_p0_b_evidence_admission_and_12_consumer_security_vectors(tmp_path):
    db_path = str(tmp_path / "sec.db")
    repo = SQLiteQuestionRepository(db_path)

    # 1. Forged high confidence (0.99) + kb_eligible=True + attached answers WITHOUT source_fidelity -> quarantined
    rec_forged = _contract_v1_1_rec(
        "sec:forged",
        text=r"Differentiate \(f(x) = x^2 + 5x\).",
        sf_status="not_verified",
        confidence=0.99,
        kb_eligible=True,
        answers=[{"label": "a", "value": "2*x + 5"}],
        answers_status="verified",
        semantics="verified",
    )
    # 2. Unknown / unsupported contract version -> fail closed (retrievable=False, admitted=False)
    rec_unknown_ver = _contract_v1_1_rec("sec:unkver", text=r"Differentiate \(x^3\).", contract_minor=9)
    # 3. Genuine verified DEV record -> AUTO_VERIFIED & admitted_for_generation=True
    rec_dev_verified = _contract_v1_1_rec(
        "sec:devok",
        text=r"Find the derivative of \(g(x) = x^4 + 2x\).",
        sf_status="verified",
        sf_method="manual_full_page_review",
        sf_scope="whole_question",
        semantics="verified",
        answers_status="verified",
        answers=[{"label": "a", "value": "4*x^3 + 2"}],
    )
    # 4. Verified VALIDATION record -> VERIFIED_ANSWERS, allowed in VAL_EVALUATION, NEVER admitted to GENERATION_RAG
    rec_val_verified = _contract_v1_1_rec(
        "sec:valok",
        split_set="val",
        text=r"Differentiate \(h(x) = x^5 + 3x\).",
        sf_status="verified",
        sf_method="manual_full_page_review",
        sf_scope="whole_question",
        semantics="verified",
        answers_status="verified",
        answers=[{"label": "a", "value": "5*x^4 + 3"}],
    )
    # 5. Archive SACE record -> blocked from FTS & search & generation
    rec_sace = _contract_v1_1_rec("sec:sace", text=r"SACE differentiation item.", input_type="unsupported:sace")

    ingest_claude_bank_export(
        [rec_forged, rec_unknown_ver, rec_dev_verified],
        repo=repo,
        default_split=DatasetSplit.DEV,
        run_id="sec-dev",
    )
    ingest_claude_bank_export(
        [rec_val_verified],
        repo=repo,
        default_split=DatasetSplit.VAL,
        run_id="sec-val",
    )
    ingest_claude_bank_export(
        [rec_sace],
        repo=repo,
        default_split=DatasetSplit.DEV,
        run_id="sec-arch",
    )

    q_forged = repo.get_question("sec:forged")
    q_unk = repo.get_question("sec:unkver")
    q_devok = repo.get_question("sec:devok")
    q_valok = repo.get_question("sec:valok")
    q_sace = repo.get_question("sec:sace")
    assert q_forged and q_forged.quality_tier == QualityTier.RAW_PARSED and q_forged.admitted_for_generation is False
    assert q_unk and q_unk.retrievable is False and q_unk.admitted_for_generation is False
    assert q_devok and q_devok.quality_tier == QualityTier.AUTO_VERIFIED and q_devok.admitted_for_generation is True
    assert q_valok and q_valok.usage_tier == UsagePermissionTier.VERIFIED_ANSWERS and q_valok.admitted_for_generation is False
    assert q_sace and q_sace.usage_tier == UsagePermissionTier.ARCHIVE_ONLY and q_sace.retrievable is False

    # Sealed split blocked fail-closed
    rec_holdout = _contract_v1_1_rec("sec:hold", split_set="holdout", text=r"Holdout secret \(x^2\).")
    with pytest.raises(DatasetLeakageError):
        ingest_claude_bank_export([rec_holdout], repo=repo)

    # Consumer verification on HybridMathRetrievalEngine across usage contexts
    ret = HybridMathRetrievalEngine(repo)
    ret.rebuild_index()

    rag_hits = ret.search(
        RetrievalQuery(query_text="differentiate derivative x", usage_context=RetrievalUsageContext.GENERATION_RAG, top_k=10)
    )
    assert [h.question.source_id for h in rag_hits] == ["sec:devok"]

    val_hits = ret.search(
        RetrievalQuery(query_text="differentiate x", usage_context=RetrievalUsageContext.VAL_EVALUATION, top_k=10)
    )
    assert [h.question.source_id for h in val_hits] == ["sec:valok"]

    search_hits = ret.search(
        RetrievalQuery(query_text="SACE differentiation unkver", usage_context=RetrievalUsageContext.CURATED_SEARCH, top_k=10)
    )
    assert all(h.question.source_id not in ("sec:sace", "sec:unkver") for h in search_hits)

    # Sealed retrieval forbidden
    with pytest.raises(DatasetLeakageError):
        ret.search(RetrievalQuery(query_text="secret", splits=[DatasetSplit.HOLDOUT_SEALED]))

    # Evidence revocation immediately purges RAG eligibility, FTS5 & live retrieval index
    revoked_ev = q_devok.verification_evidence.model_copy(
        update={"source_fidelity": SourceFidelityEvidence(status="failed", method="re_audit", scope="whole_question")}
    )
    revoked_q, dec = reevaluate_question_admission(q_devok.model_copy(update={"verification_evidence": revoked_ev}))
    assert dec.admitted_for_generation is False and dec.retrievable is False and dec.usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC
    repo.upsert_questions([revoked_q])
    ret.sync_question(revoked_q)
    assert ret.search(RetrievalQuery(query_text="derivative g(x)", usage_context=RetrievalUsageContext.GENERATION_RAG)) == []
    assert all(sid != "sec:devok" for sid, _ in repo.fts_search_ids("derivative"))

    # Legacy v1.0 contract compatibility (missing verification -> RAW_PARSED, admitted_for_generation=False)
    v1_legacy = {
        "contract": "question-record/v1",
        "record_id": "v10:1",
        "document": {"sha256": "a" * 64, "file_name": "2020.pdf", "file_type": "pdf", "subject": "Mathematical Methods", "input_type": "vce"},
        "dataset": {"split": "split-v4.json", "set": "dev"},
        "parser": {"commit": "abc", "mode": "rules"},
        "question": {"section": "A", "number": "1", "type": "short answer", "pages": [1], "regions": [], "parts": []},
        "content": {"text": r"Differentiate \(e^{2x}\).", "latex_segments": [r"e^{2x}"], "source": "text-layer", "confidence": 0.99},
        "marks": {"value": 2, "evidence": "heading", "parts_consistent": True},
        "assets": {},
        "quality": {"flags": [], "kb_eligible": True},
    }
    rep_v10, _, qs_v10 = ingest_claude_bank_export([v1_legacy], repo=repo)
    assert rep_v10.rag_eligible_count == 0 and qs_v10[0].admitted_for_generation is False

    # HTTP API search consumer enforces CURATED_SEARCH & excludes ARCHIVE_ONLY / unverified unknown contracts
    app = create_app(db_path=db_path, mem_db_path=str(tmp_path / "mem.db"))
    client = TestClient(app)
    resp = client.post("/v1/questions/search", json={"query_text": "derivative", "top_k": 10}, headers={"Authorization": "Bearer dev-teacher-a"})
    assert resp.status_code == 200
    returned_ids = [it["source_id"] for it in resp.json()["items"]]
    assert "sec:sace" not in returned_ids and "sec:unkver" not in returned_ids

    # AI Gateway fingerprint includes POLICY_VERSION to block old-policy cache bypass
    gw = AIGateway([DeterministicMockProvider("mock-fp")])
    fp = gw._build_fingerprint(AIGatewayRequest(request_id="fp1", task_name="t1"), "mock-fp")
    assert fp.prompt_spec_hash
    repo.close()


def test_p1_a_formula_evidence_chain_and_unified_a_g_attribution():
    # Build formula evidence record preserving raw_source="none" & MathIR without fabrication
    f_ok, ir_ok = build_formula_evidence_record(
        formula_id="rec1#f0",
        record_id="rec1",
        document_id="doc1",
        split_set=DatasetSplit.DEV,
        raw_source="none",
        latex_extracted=r"\int_0^1 x^2\,dx",
        latex_normalized=r"\int_0^1 x^2\,dx",
        renders_syntax_ok=True,
        source_fidelity_status="not_verified",
    )
    assert f_ok.raw_source == "none" and "raw_glyph_runs_unavailable" in f_ok.conversion_loss_flags
    assert f_ok.semantic_parse_ok is True and f_ok.structural_hash

    # Verify Categories A-G error attribution assign first-fault engine accurately
    attr_a = attribute_formula_outcome(formula_rec=f_ok, question_flags=["ocr-text"], dev_review_cause="ocr_formula_corruption", dev_review_severity=4)
    assert attr_a and attr_a.primary_category == ErrorAttributionCategory.A_DOCUMENT_EXTRACTION

    f_bad_syn, _ = build_formula_evidence_record(
        formula_id="rec1#f1",
        record_id="rec1",
        document_id="doc1",
        split_set=DatasetSplit.DEV,
        latex_extracted=r"\frac{x}{",
        renders_syntax_ok=False,
    )
    attr_b = attribute_formula_outcome(formula_rec=f_bad_syn, question_flags=["formula-unparsed"])
    assert attr_b and attr_b.primary_category == ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION

    attr_c = attribute_formula_outcome(formula_rec=f_ok, contract_error="unsupported_contract_minor:9")
    assert attr_c and attr_c.primary_category == ErrorAttributionCategory.C_CONTRACT_SERIALIZATION

    f_clean_unparsed = f_ok.model_copy(update={"semantic_parse_ok": False, "renders_syntax_ok": True})
    attr_d = attribute_formula_outcome(formula_rec=f_clean_unparsed, diagnostic=ParseDiagnosticCategory.SEMANTIC_LOWERING_ERROR)
    assert attr_d and attr_d.primary_category == ErrorAttributionCategory.D_MATH_SEMANTIC_ERROR

    attr_e = attribute_formula_outcome(formula_rec=f_ok, epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE)
    assert attr_e and attr_e.primary_category == ErrorAttributionCategory.E_VERIFICATION_LIMITATION

    attr_f = attribute_formula_outcome(formula_rec=f_ok, dev_review_cause="source_defect_typo", dev_review_severity=3)
    assert attr_f and attr_f.primary_category == ErrorAttributionCategory.F_SOURCE_DOCUMENT_DEFECT

    attr_g = attribute_formula_outcome(formula_rec=f_clean_unparsed, diagnostic=ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT)
    assert attr_g and attr_g.primary_category == ErrorAttributionCategory.G_EVALUATION_ERROR


def test_p0_coverage_all_8_tiers_formula_ir_and_relationship_edges(tmp_path):
    from mie.data import EvidenceDrivenAdmissionPolicy

    pol = EvidenceDrivenAdmissionPolicy()
    repo = SQLiteQuestionRepository(str(tmp_path / "all_tiers.db"))

    # Cover all 8 UsagePermissionTier branches cleanly
    base_rec = _contract_v1_1_rec(
        "t8:1",
        text=r"Evaluate \(\int_0^1 (3x^2 + 2x)\,dx\) and simplify.",
        sf_status="verified",
        sf_method="manual_full_page_review",
        sf_scope="whole_question",
        semantics="not_assessed",
        answers_status="verified",
        answers=[{"label": "a", "value": "2"}],
    )
    # A successful parse cannot supply a missing semantic review.
    rep_ir, _, qs_ir = ingest_claude_bank_export(
        [base_rec], repo=repo, parse_formula_ir=True, run_id="ir-v11"
    )
    assert rep_ir.formulas_extracted_count == 1
    assert qs_ir[0].usage_tier == UsagePermissionTier.PENDING_SEMANTIC_VERIFICATION
    assert not qs_ir[0].admitted_for_generation

    # 2) parse_formula_ir=True on bank-v2 stem formula + error attribution persistence
    bank_v2 = {
        "schema_version": 2,
        "papers": [],
        "questions": [
            {
                "source_id": "b2:ir",
                "subject": "Mathematical Methods",
                "topic": "Calculus: differentiation",
                "question_type": "short answer",
                "marks": 2,
                "text": r"Differentiate \(f(x) = x^3\) with respect to \(x\).",
                "sub_parts": [{"label": "a", "text": "Compute", "marks": 2}],
                "answers": [{"label": "a", "value": "3*x^2"}],
            }
        ],
    }
    rep_b2, _, _ = ingest_claude_bank_export(bank_v2, repo=repo, parse_formula_ir=True, run_id="ir-b2")
    assert rep_b2.formulas_extracted_count >= 1

    # 3) Explicit admission policy branches: sealed(allow_sealed=True), teacher_rejected, verified+damaged, pending_semantic, verified_math_content, teacher_approved
    q_seed = _mk_vce_q("pol:s", r"Solve \(x^2 - 1 = 0\).")
    q_sealed = q_seed.model_copy(update={"source_id": "pol:seal", "split_set": DatasetSplit.HOLDOUT_SEALED})
    assert pol.evaluate(q_sealed, allow_sealed=True).usage_tier == UsagePermissionTier.ARCHIVE_ONLY

    ev_rej = pol.build_evidence_bundle(
        source_fidelity=SourceFidelityEvidence(status="verified", method="m", scope="s"),
        teacher_review_status="rejected",
        latex_syntax_ok=True,
    )
    assert pol.evaluate(q_seed, evidence=ev_rej).quality_tier == QualityTier.REJECTED

    ev_dmg = pol.build_evidence_bundle(
        source_fidelity=SourceFidelityEvidence(status="verified", method="m", scope="s"),
        latex_syntax_ok=False,
    )
    assert pol.evaluate(q_seed, evidence=ev_dmg).usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC

    ev_psem = pol.build_evidence_bundle(
        source_fidelity=SourceFidelityEvidence(status="verified", method="m", scope="s"),
        latex_syntax_ok=True,
        semantics_status="not_assessed",
    )
    assert pol.evaluate(q_seed, evidence=ev_psem).usage_tier == UsagePermissionTier.PENDING_SEMANTIC_VERIFICATION

    ev_mcont = pol.build_evidence_bundle(
        source_fidelity=SourceFidelityEvidence(status="verified", method="m", scope="s"),
        latex_syntax_ok=True,
        semantics_status="verified",
        answers_status="not_assessed",
    )
    assert pol.evaluate(q_seed, evidence=ev_mcont).usage_tier == UsagePermissionTier.VERIFIED_MATH_CONTENT

    q_with_ans = _contract_v1_1_rec(
        "pol:ta",
        text=r"Solve \(x^2 - 4 = 0\).",
        sf_status="verified",
        sf_method="m",
        sf_scope="s",
        semantics="verified",
        answers_status="verified",
        teacher_review="approved",
        answers=[{"label": "a", "value": "2"}],
    )
    _, _, qs_ta = ingest_claude_bank_export([q_with_ans], repo=repo, run_id="ta-run")
    assert qs_ta[0].usage_tier == UsagePermissionTier.TEACHER_APPROVED_CURATED

    # Query with new repo filters + get_relationships
    admitted = repo.query_questions(only_retrievable=True, only_admitted_generation=True, vce_only=True)
    assert any(q.source_id == "pol:ta" for q in admitted)
    _ = repo.get_relationships()

    # Retrieval DEV_DIAGNOSTIC context + un-indexed fallback path
    ret = HybridMathRetrievalEngine(repo)
    diag_hits = ret.search(RetrievalQuery(query_text="Solve", usage_context=RetrievalUsageContext.DEV_DIAGNOSTIC, top_k=5))
    assert isinstance(diag_hits, list)

    # OMML formula evidence record + dev_review minor/2d/attribution branches
    omml_xml = '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:f><m:num><m:r><m:t>x</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>'
    f_om, _ = build_formula_evidence_record(
        formula_id="om:0",
        record_id="om:r",
        document_id="d1",
        split_set=DatasetSplit.DEV,
        raw_source="omml",
        omml_raw=omml_xml,
        latex_extracted=r"\frac{x}{3}",
        latex_normalized=r"\frac{x}{3}",
    )
    assert "omml_latex_structural_mismatch" in f_om.conversion_loss_flags
    attr_om = attribute_formula_outcome(formula_rec=f_om)
    assert attr_om and attr_om.primary_category == ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION
    assert attribute_formula_outcome(formula_rec=f_om, dev_review_cause="minor_formatting", dev_review_severity=0) is None
    assert attribute_formula_outcome(formula_rec=f_om, dev_review_cause="decoration_line_split", dev_review_severity=4).primary_category == ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION
    repo.upsert_error_attributions([attr_om])

    # Cover StructuralSimilarity (conflicting task) & TemplateFamily edges in CorpusRelationshipAnalyzer
    t1 = _mk_vce_q("rel:1", r"Consider \(f(x) = \int_0^2 (3x^2 + 1)\,dx\). Differentiate \(3x^2 + 1\) at \(x = 4\).")
    t2 = _mk_vce_q("rel:2", r"Consider \(f(x) = \int_0^5 (7x^2 + 9)\,dx\). Evaluate the definite integral on \([0, 5]\).")
    tf1 = _mk_vce_q("tf:1", r"For the cubic function \(f(x) = 2x^3 - 5x + 7\), determine the equation of the tangent at \(x = 1\).")
    tf2 = _mk_vce_q("tf:2", r"For the cubic function \(g(x) = 4x^3 - 9x + 3\), determine the equation of the tangent at \(x = 2\).")
    g_rel = CorpusRelationshipAnalyzer().analyze([t1, t2, tf1, tf2])
    assert any(e.relationship_type == QuestionRelationshipType.TEMPLATE_FAMILY for e in g_rel.edges)
    repo.close()

    # Exercise persistent_connection=True + Contract v1.1 damaged formula IR attribution path
    warm_repo = SQLiteQuestionRepository(str(tmp_path / "warm_conn.db"), persistent_connection=True)
    bad_rec = _contract_v1_1_rec(
        "warm:bad:1",
        text=r"Evaluate \(\frac{}{2}\).",
        flags=["formula-unparsed"],
        formulas=[
            {
                "formula_id": "warm:bad:1#f0",
                "in": "stem",
                "index_in_text": 0,
                "latex_extracted": r"\frac{}{2}",
                "latex_normalized": r"\frac{}{2}",
                "source": "ocr",
                "raw_source": "none",
                "renders": False,
                "flags": ["structure-damaged"],
            }
        ],
    )
    rep_w, _, _ = ingest_claude_bank_export([bad_rec], repo=warm_repo, parse_formula_ir=True, run_id="warm-1")
    assert rep_w.attributions_count >= 1
    assert warm_repo.count_questions() == 1
    assert warm_repo.get_question("warm:bad:1") is not None
    warm_repo.close()



@pytest.mark.parametrize(("metadata", "reason"), [
    ({"revocation": {"revoked": True, "reason": "producer correction"}}, "formula_evidence_revoked"),
    ({"superseded_by_occurrence_id": "replacement"}, "formula_evidence_revoked"),
    ({"bound_content_fingerprint": "previous"}, "formula_evidence_stale"),
    ({"uncertainty": "conflict"}, "formula_candidate_conflict"),
])
def test_formula_evidence_can_veto_verified_question(metadata, reason):
    from mie.math_semantic import build_formula_evaluation_ledger_row, parse_to_canonical_ir

    record = _contract_v1_1_rec("audit:1", text="Evaluate the expression.",
                                contract_minor=2, sf_status="verified", sf_method="expert",
                                sf_scope="whole_question", semantics="verified",
                                answers_status="verified", answers=[{"label": "a", "value": "5"}])
    record["formulas"][0].update(metadata)
    report, _, questions = ingest_claude_bank_export([record], parse_formula_ir=True)
    assert report.admitted_for_generation_count == 0
    question = questions[0]
    assert not question.retrievable
    formula = question.formula_records[0]
    assert reason in formula.unusable_evidence_reasons
    row = build_formula_evaluation_ledger_row(formula, parse_to_canonical_ir(formula.latex_normalized))
    assert row.abstention_required

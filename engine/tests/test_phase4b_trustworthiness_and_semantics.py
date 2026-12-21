"""Phase IV-B Trustworthiness Closure Tests: Physical Split Isolation, Identity v2.1, MathIR v2, Epistemic Attribution & OCR Candidates."""

from __future__ import annotations

import subprocess
import sys

import numpy as np

from mie.data import (
    CorpusRelationshipAnalyzer,
    DatasetSplit,
    OriginType,
    Provenance,
    QualityTier,
    QuestionRelationshipType,
    QuestionType,
    SQLiteQuestionRepository,
    Subject,
    UsagePermissionTier,
    ingest_claude_bank_export,
)
from mie.data.dedupe import compute_content_hash
from mie.data.schemas import CanonicalQuestion, SubPart
from mie.exam_assembler import ExamAssemblyEngine, build_vcaa_exam_blueprint
from mie.math_engine.latex_parser import UnsafeMathInputError, parse_math_expression
from mie.math_semantic import (
    AttributionCertainty,
    ErrorAttributionCategory,
    MathObjectKind,
    ParseDiagnosticCategory,
    ast_to_canonical_latex,
    attribute_formula_outcome,
    build_formula_evaluation_ledger_row,
    build_formula_evidence_record,
    content_mathml_to_ir,
    detect_ocr_degeneracy_flags,
    ingest_formula_candidates,
    ir_to_content_mathml,
    omml_to_ir,
    parse_to_canonical_ir,
    verify_semantic_roundtrip,
)
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery, RetrievalUsageContext
from mie.vcaa import ExamMode


def _q(
    sid: str,
    stem: str,
    *,
    split: DatasetSplit = DatasetSplit.DEV,
    parts: list[SubPart] | None = None,
    usage_tier: UsagePermissionTier = UsagePermissionTier.PENDING_HUMAN_REVIEW,
    admitted: bool = False,
) -> CanonicalQuestion:
    q = CanonicalQuestion(
        source_id=sid,
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=max(1, sum(p.marks for p in parts)) if parts else 3,
        stem=stem,
        parts=parts or [],
        split_set=split,
        usage_tier=usage_tier,
        quality_tier=QualityTier.AUTO_VERIFIED if admitted else QualityTier.RAW_PARSED,
        retrievable=True,
        admitted_for_generation=admitted,
        provenance=Provenance(origin_type=OriginType.EXAM_PARSED, paper_id=f"paper:{sid.split(':')[0]}"),
    )
    q.content_hash = compute_content_hash(q)
    return q


def test_clean_import_order_without_circular_error():
    proc = subprocess.run(
        [sys.executable, "-c", "import mie.math_semantic as ms; import mie.data as md; print(len(ms.__all__), hasattr(md, 'SQLiteQuestionRepository'))"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "True" in proc.stdout


def test_p0a_identity_v21_constraints_subparts_cross_split_and_reversible_edges(tmp_path):
    # 1. Directional constraint separation: x > 0 vs x < 0 must NOT merge as exact/near duplicate
    q_gt = _q("dom:1", r"Let \(f: (0, \infty) \to \mathbb{R}, f(x) = \log_e(x)\) for \(x > 0\).")
    q_lt = _q("dom:2", r"Let \(f: (-\infty, 0) \to \mathbb{R}, f(x) = \log_e(x)\) for \(x < 0\).")
    assert q_gt.content_hash != q_lt.content_hash

    # 2. Sub-part separation on long identical stem
    long_stem = r"Consider the continuous differentiable curve defined over all real values by \(f(x) = e^{2x} - 4x + 1\)."
    qa = _q("sub:1", long_stem, parts=[SubPart(label="a", text="Find f'(x) when x = 0.", marks=2)])
    qb = _q("sub:2", long_stem, parts=[SubPart(label="b", text="Hence evaluate the definite integral from 0 to 3.", marks=2)])

    # 3. Visual stem with changed numeric constants -> TEMPLATE_FAMILY, not NEAR_DUPLICATE
    v1 = _q("vis:1", r"The graph of the quadratic polynomial \(y = 2x^2 + 3x + 1\) is shown below on the Cartesian axes. Determine the coordinates of the turning point and axial intercepts.")
    v2 = _q("vis:2", r"The graph of the quadratic polynomial \(y = 5x^2 + 6x + 1\) is shown below on the Cartesian axes. Determine the coordinates of the turning point and axial intercepts.")

    # 4. Cross-split isolation: identical DEV and VAL stems keep separate representatives
    s_dev = _q("xs:dev", r"Differentiate \(h(x) = x^3 + 7x - 2\) with respect to \(x\).", split=DatasetSplit.DEV)
    s_val = _q("xs:val", r"Differentiate \(h(x) = x^3 + 7x - 2\) with respect to \(x\).", split=DatasetSplit.VAL)

    graph = CorpusRelationshipAnalyzer().analyze([q_gt, q_lt, qa, qb, v1, v2, s_dev, s_val])
    by_pair = {tuple(sorted((e.source_id, e.target_id))): e for e in graph.edges}

    assert by_pair[("dom:1", "dom:2")].relationship_type == QuestionRelationshipType.STRUCTURAL_SIMILARITY
    assert by_pair[("sub:1", "sub:2")].relationship_type == QuestionRelationshipType.STRUCTURAL_SIMILARITY
    assert by_pair[("vis:1", "vis:2")].relationship_type == QuestionRelationshipType.TEMPLATE_FAMILY
    assert graph.canonical_representatives["xs:dev"] == "xs:dev"
    assert graph.canonical_representatives["xs:val"] == "xs:val"

    # 5. Reversible edge revocation retains both questions
    repo = SQLiteQuestionRepository(str(tmp_path / "rev.db"))
    repo.upsert_questions([q_gt, q_lt])
    repo.upsert_relationships(graph.edges)
    target_edge = graph.edges[0].edge_id
    before_edges = len(repo.get_relationships(active_only=True))
    assert repo.revoke_relationship_edge(target_edge, "audit_test") is True
    assert len(repo.get_relationships(active_only=True)) == before_edges - 1
    assert repo.count_questions() == 2
    assert repo.restore_relationship_edge(target_edge) is True
    assert len(repo.get_relationships(active_only=True)) == before_edges
    repo.close()


def test_p0b_physical_split_fts5_zero_val_differential_and_diag_gate(tmp_path):
    dev_ok = _q("iso:dev1", r"Find the stationary point of cubic \(f(x) = x^3 - 3x^2\).")
    dev_diag = _q("iso:diag", r"Broken diagnostic stationary stem.", usage_tier=UsagePermissionTier.DEV_DIAGNOSTIC)
    val_adv = _q("iso:val1", r"Validation stationary stationary stationary derivative \(e^{2x}\).", split=DatasetSplit.VAL, usage_tier=UsagePermissionTier.VERIFIED_ANSWERS)

    # DB A: DEV only
    repo_a = SQLiteQuestionRepository(str(tmp_path / "a.db"))
    repo_a.upsert_questions([dev_ok, dev_diag])
    eng_a = HybridMathRetrievalEngine(repo_a)
    eng_a.rebuild_index(allowed_splits=[DatasetSplit.DEV])

    # DB B: identical DEV + adversarial VAL
    repo_b = SQLiteQuestionRepository(str(tmp_path / "b.db"))
    repo_b.upsert_questions([dev_ok, dev_diag, val_adv])
    with repo_b._connect() as conn:
        assert int(conn.execute("SELECT COUNT(*) FROM questions_fts f JOIN questions q ON q.rowid=f.rowid WHERE q.split_set='val'").fetchone()[0]) == 0
        assert int(conn.execute("SELECT COUNT(*) FROM questions_fts_val").fetchone()[0]) == 1
    eng_b = HybridMathRetrievalEngine(repo_b)
    eng_b.rebuild_index(allowed_splits=[DatasetSplit.DEV])

    assert eng_a.embedder.vocab == eng_b.embedder.vocab
    assert np.allclose(eng_a.embedder.idf, eng_b.embedder.idf)
    assert repo_a.fts_search_ids('"stationary"', allowed_splits=[DatasetSplit.DEV]) == repo_b.fts_search_ids('"stationary"', allowed_splits=[DatasetSplit.DEV])

    # CURATED_SEARCH excludes DEV_DIAGNOSTIC by default; DEV_DIAGNOSTIC context includes it
    cur_hits = eng_b.search(RetrievalQuery(query_text="stationary", usage_context=RetrievalUsageContext.CURATED_SEARCH))
    assert [h.question.source_id for h in cur_hits] == ["iso:dev1"]
    diag_hits = eng_b.search(RetrievalQuery(query_text="stationary", usage_context=RetrievalUsageContext.DEV_DIAGNOSTIC))
    assert {h.question.source_id for h in diag_hits} == {"iso:dev1", "iso:diag"}
    val_hits = eng_b.search(RetrievalQuery(query_text="stationary", usage_context=RetrievalUsageContext.VAL_EVALUATION))
    assert [h.question.source_id for h in val_hits] == ["iso:val1"]
    repo_a.close()
    repo_b.close()


def test_p1_mathir_v2_sandbox_domains_conjugates_attribution_and_candidates():
    # \lambda allowed mathematically, while Python lambda code injection still blocked!
    assert parse_math_expression(r"y = e^{\lambda} - 3").parse_ok is True
    try:
        parse_math_expression("lambda x: x")
        raise AssertionError("Expected UnsafeMathInputError for Python lambda")
    except UnsafeMathInputError:
        pass

    # New VCE structures: half-open interval, spaced log_e, degrees, VCE vectors, bracket derivative, piecewise, domain side-condition, conjugate
    for raw, exp_kind in [
        (r"t \in [0, 5)", MathObjectKind.ALGEBRAIC_EXPR),
        (r"5\log _{e}(4)", MathObjectKind.EXP_LOG_EXPR),
        (r"\theta^{\circ}", MathObjectKind.PARAMETRIC_GEOMETRIC_OBJ),
        (r"\underset{\sim}{\mathrm{a}} = 2\underset{\sim}{\mathrm{i}} - \underset{\sim}{\mathrm{j}}", MathObjectKind.EQUATION_OR_SYSTEM),
        (r"\frac{d}{dx}[\sec(x)] = \sec(x)\tan(x)", MathObjectKind.DIFFERENTIAL_EQUATION),
        (r"f(x)=\begin{cases} 2x, & 0\le x\le 1 \\ 0, & x<0\ \text{or}\ x>1 \end{cases}", MathObjectKind.FUNCTION_SIGNATURE_AND_RULE),
        (r"p(z)=z^{3}+bz^{2}+cz+d, z\in \mathbb{C}", MathObjectKind.COMPLEX_EXPR),
        (r"\overline{z} + z", MathObjectKind.COMPLEX_EXPR),
    ]:
        ir = parse_to_canonical_ir(raw, provenance="p4b_test")
        assert ir.parse_ok is True, f"Failed: {raw} -> {ir.diagnostic}: {ir.diagnostic_detail}"
        assert ir.kind == exp_kind, f"Kind mismatch for {raw}: got {ir.kind}"
        ok_rt, _, mml = verify_semantic_roundtrip(raw)
        assert ok_rt is True
        ir2 = content_mathml_to_ir(mml)
        assert ir2.structural_hash == ir.structural_hash

    # Distinct conjugate vs plain z structural hashes + domain constraint preservation
    ir_conj = parse_to_canonical_ir(r"\overline{z}")
    ir_plain = parse_to_canonical_ir("z")
    assert ir_conj.structural_hash != ir_plain.structural_hash

    ir_dom = parse_to_canonical_ir(r"p(z)=z^{3}+d, z\in \mathbb{C}")
    mml_dom = ir_to_content_mathml(ir_dom)
    ir_dom_rt = content_mathml_to_ir(mml_dom)
    assert "complex" in ir_dom_rt.assumptions
    assert len(ir_dom_rt.domain_constraints) == 1

    # Sibling question flag isolation + 12-stage ledger + epistemic certainty
    rec_clean, ir_clean = build_formula_evidence_record(
        formula_id="f_ok",
        record_id="rec_sib",
        document_id="doc_sib",
        split_set=DatasetSplit.DEV,
        raw_source="none",
        latex_extracted=r"x^2 + 1",
        renders_syntax_ok=True,
        parse_ir=True,
    )
    # Parent has sibling formula-unparsed flag, but THIS formula parsed cleanly -> NO blame!
    assert attribute_formula_outcome(formula_rec=rec_clean, question_flags=["formula-unparsed"], formula_flags=[]) is None
    row12 = build_formula_evaluation_ledger_row(rec_clean, ir_clean)
    assert row12.raw_input_present and row12.math_ir_built and row12.abstention_required

    # Without raw_source, ocr-text yields SUSPECTED_EXTRACTION_ERROR (not CONFIRMED)
    rec_bad, ir_bad = build_formula_evidence_record(
        formula_id="f_bad",
        record_id="rec_ocr",
        document_id="doc_ocr",
        split_set=DatasetSplit.DEV,
        raw_source="none",
        latex_extracted=r"\frac{1}{",
        renders_syntax_ok=True,
        parse_ir=True,
    )
    attr_susp = attribute_formula_outcome(formula_rec=rec_bad, question_flags=["ocr-text"], formula_flags=[], diagnostic=ir_bad.diagnostic if ir_bad else ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX)
    assert attr_susp is not None
    assert attr_susp.primary_category == ErrorAttributionCategory.A_DOCUMENT_EXTRACTION
    assert attr_susp.attribution_certainty == AttributionCertainty.SUSPECTED_EXTRACTION_ERROR

    # P1-D multi-candidate degeneracy & non-substitution invariant
    assert detect_ocr_degeneracy_flags(r"\sqrt{\overline{s s s s s}}") == ["token_repetition_loop", "detached_overline_radical"]
    merged = ingest_formula_candidates(
        rec_clean,
        [
            {"source_kind": "glyph_runs", "latex": r"x^2 + 1", "confidence": 0.95},
            {"source_kind": "pix2text_mfr", "latex": r"\sqrt{\overline{x}}", "confidence": 0.4},
        ],
    )
    assert merged.latex_extracted == r"x^2 + 1"
    assert merged.candidate_conflict is True and merged.candidate_agreement_status == "conflicting"


def test_p2b_exam_provenance_manifest_boundaries(tmp_path):
    repo = SQLiteQuestionRepository(str(tmp_path / "ex.db"))
    # Even with non-admitted contract record in repo, ExamAssemblyEngine must NEVER use it
    ingest_claude_bank_export(
        [{
            "contract": "question-record/v1",
            "contract_minor": 1,
            "record_id": "bank:unverified",
            "document": {"sha256": "a" * 64, "file_name": "x.pdf", "file_type": "pdf", "subject": "Mathematical Methods", "input_type": "vce"},
            "dataset": {"split": "split-v4.json", "set": "dev"},
            "parser": {"commit": "abc", "mode": "rules"},
            "question": {"section": "B", "number": "1", "type": "short answer", "pages": [1], "regions": [], "parts": []},
            "content": {"text": r"Differentiate \(x^3\).", "latex_segments": [], "source": "text-layer", "confidence": 0.99},
            "marks": {"value": 3, "evidence": "heading", "parts_consistent": True},
            "assets": {},
            "quality": {"flags": [], "kb_eligible": True},
            "verification": {"warning_free": True, "latex_syntax_ok": True, "structure_valid": True, "source_fidelity": {"status": "not_verified"}, "semantics": "not_assessed", "answers": "not_assessed", "teacher_review": "not_assessed"},
        }],
        repo=repo,
    )
    asm = ExamAssemblyEngine(repo=repo)
    paper = asm.assemble(build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE), seed_prefix="manifest")
    m = paper.provenance_manifest
    assert m.unadmitted_rag_records_used == 0
    assert m.verified_bank_questions_used == 0
    assert m.uses_templates_or_rules is True
    assert m.real_teacher_approved is False
    assert m.live_api_used is False
    assert m.independent_solver_verified_count == len(paper.questions)
    repo.close()


def test_phase4b_edge_branches_storage_retrieval_and_attribution(tmp_path):
    """Cover physical FTS benchmark/VAL empty-query paths, edge restore, MathIR hyp/continuation & attribution levels."""
    repo = SQLiteQuestionRepository(str(tmp_path / "extra.db"))
    q_bench = CanonicalQuestion(
        source_id="bench-1",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=2,
        stem=r"Differentiate \(x^4 + 2x\).",
        split_set=DatasetSplit.SYNTHETIC_BENCHMARK,
        quality_tier=QualityTier.AUTO_VERIFIED,
        usage_tier=UsagePermissionTier.VERIFIED_MATH_CONTENT,
        retrievable=True,
        provenance=Provenance(origin_type=OriginType.SYNTHETIC, paper_id="bench-p"),
    )
    q_val = CanonicalQuestion(
        source_id="val-empty-q",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.MULTIPLE_CHOICE,
        marks=1,
        difficulty="easy",
        stem=r"Find derivative of \(x^3\).",
        options=[r"\(x\)", r"\(3x^2\)", r"\(3x\)", r"\(x^2\)"],
        split_set=DatasetSplit.VAL,
        quality_tier=QualityTier.AUTO_VERIFIED,
        usage_tier=UsagePermissionTier.VERIFIED_ANSWERS,
        retrievable=True,
        provenance=Provenance(origin_type=OriginType.SYNTHETIC, paper_id="val-p"),
    )
    q_dev = CanonicalQuestion(
        source_id="dev-1",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        stem=r"Compute integral \(\int x^2 dx\).",
        split_set=DatasetSplit.DEV,
        quality_tier=QualityTier.AUTO_VERIFIED,
        usage_tier=UsagePermissionTier.DEV_DIAGNOSTIC,
        retrievable=True,
        provenance=Provenance(origin_type=OriginType.SYNTHETIC, paper_id="dev-p"),
    )
    repo.upsert_questions([q_bench, q_val, q_dev])
    assert len(repo.fts_search("differentiate", allowed_splits=[DatasetSplit.SYNTHETIC_BENCHMARK], limit=5)) == 1
    assert len(repo.fts_search("differentiate", subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", allowed_splits=[DatasetSplit.DEV, DatasetSplit.SYNTHETIC_BENCHMARK], limit=5)) >= 1
    assert len(repo.fts_search_ids("differentiate", subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", allowed_splits=[DatasetSplit.DEV, DatasetSplit.SYNTHETIC_BENCHMARK], limit=5)) >= 1
    assert [sid for sid, _ in repo.fts_search_ids("derivative", allowed_splits=[DatasetSplit.VAL], limit=5)] == ["val-empty-q"]
    assert repo.fts_search_ids("derivative", allowed_splits=[DatasetSplit.DEV], limit=5) == []

    eng = HybridMathRetrievalEngine(repo)
    assert eng.rebuild_index(allowed_splits=[DatasetSplit.DEV]) == 1
    eng.sync_question(q_val)  # Ignored by DEV-only live index
    assert eng.search(RetrievalQuery(query_text="", usage_context=RetrievalUsageContext.VAL_EVALUATION, top_k=5))[0].question.source_id == "val-empty-q"
    assert len(eng.search(RetrievalQuery(query_text="derivative", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.MULTIPLE_CHOICE, difficulty="easy", usage_context=RetrievalUsageContext.VAL_EVALUATION, top_k=5))) == 1
    assert len(eng.search(RetrievalQuery(query_text="derivative", question_type=QuestionType.SHORT_ANSWER, usage_context=RetrievalUsageContext.VAL_EVALUATION, top_k=5))) == 0
    assert eng.search(RetrievalQuery(query_text="integral", usage_context=RetrievalUsageContext.DEV_DIAGNOSTIC, top_k=5))[0].question.source_id == "dev-1"
    assert isinstance(eng.search(RetrievalQuery(query_text=r"\int x^2 dx", enable_adaptive_routing=False, top_k=5)), list)
    assert eng.search(RetrievalQuery(query_text="integral", min_marks=10, top_k=5)) == []

    # Relationship revoke -> restore -> active_only filtering
    graph = CorpusRelationshipAnalyzer().analyze([q_dev, q_dev.model_copy(update={"source_id": "dev-2"})])
    edges = graph.edges
    assert edges
    repo.upsert_relationships(edges)
    eid = edges[0].edge_id
    assert repo.revoke_relationship_edge(eid, reason="manual_test") is True
    assert all(e.edge_id != eid for e in repo.get_relationships("dev-1", active_only=True))
    assert any(e.edge_id == eid for e in repo.get_relationships("dev-1", active_only=False))
    assert repo.restore_relationship_edge(eid) is True
    assert any(e.edge_id == eid for e in repo.get_relationships("dev-1", active_only=True))
    repo.close()

    # MathIR structured hypothesis, prob table, continuation, prob + constraint, sandbox block
    ir_hyp = parse_to_canonical_ir(r"H_0: \mu = 10, H_1: \mu \neq 10")
    assert ir_hyp.parse_ok is True
    ir_tbl = parse_to_canonical_ir(r"\begin{array}{cc} x & 0 \\ \Pr(X=x) & 0.5 \end{array}")
    assert ir_tbl.parse_ok is True and ir_tbl.operator_signature == ["ProbTable"]
    ir_cont = parse_to_canonical_ir(r"= x^2 + 3x")
    assert ir_cont.parse_ok is True and "x" in ir_cont.variables
    ir_prob = parse_to_canonical_ir(r"X \sim \mathrm{Bi}(10, p), p > 0")
    assert ir_prob.parse_ok is True and len(ir_prob.domain_constraints) >= 1
    ir_safe = parse_to_canonical_ir("__import__('os').system('ls')")
    assert ir_safe.parse_ok is False and ir_safe.diagnostic == ParseDiagnosticCategory.SANDBOX_SAFETY_BLOCK

    # Attribution & multi-candidate edge cases
    assert detect_ocr_degeneracy_flags("") == ["empty_candidate"]
    assert detect_ocr_degeneracy_flags(r"x^2 + 1") == []
    assert detect_ocr_degeneracy_flags(r"^{\pi}") == ["isolated_pi_superscript"]

    rec_empty, ir_empty = build_formula_evidence_record(
        formula_id="fe-empty",
        record_id="r-e",
        document_id="d-e",
        split_set=DatasetSplit.DEV,
        raw_source="none",
        latex_extracted="",
        parse_ir=True,
    )
    assert build_formula_evaluation_ledger_row(rec_empty, ir_empty).raw_input_present is False
    assert ingest_formula_candidates(rec_empty, []).candidate_agreement_status == "single_source"

    rec_agree = ingest_formula_candidates(
        rec_empty,
        [
            {"source_kind": "custom_src", "latex": r"x + 1", "confidence": 0.9},
            {"source_kind": "pix2text_mfr", "latex": r"1 + x", "confidence": 0.8},
        ],
    )
    assert rec_agree.candidate_agreement_status == "agreed"
    rec_unver = ingest_formula_candidates(rec_empty, [{"source_kind": "ocr", "latex": r"\frac{1}{"}])
    assert rec_unver.candidate_agreement_status == "unverified"

    attr_b = attribute_formula_outcome(
        formula_rec=rec_empty,
        question_flags=[],
        formula_flags=[],
        diagnostic=ParseDiagnosticCategory.SEMANTIC_LOWERING_ERROR,
    )
    assert attr_b is not None
    attr_conf = attribute_formula_outcome(
        formula_rec=rec_empty.model_copy(update={"raw_source": "glyph_runs", "latex_extracted": "\ufffd"}),
        question_flags=["ocr-text"],
        formula_flags=[],
        diagnostic=ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION,
    )
    assert attr_conf is not None and attr_conf.attribution_certainty == AttributionCertainty.CONFIRMED_EXTRACTION_ERROR

    # Codec canonical latex rendering & OMML conversion checks
    for expr in (r"\frac{1}{2}\sin(2x) + |-3x| + e^{\lambda}", r"x^2 = 9", r"x \ge 2"):
        ir_c = parse_to_canonical_ir(expr)
        assert ir_c.parse_ok and ast_to_canonical_latex(ir_c.ast_root)
    assert verify_semantic_roundtrip(r"\frac{1}{")[0] is False
    assert ast_to_canonical_latex(None) == ""
    ir_omml = omml_to_ir("<m:oMath xmlns:m='http://schemas.openxmlformats.org/officeDocument/2006/math'><m:r><m:t>x+1</m:t></m:r></m:oMath>")
    assert ir_omml.parse_ok is True

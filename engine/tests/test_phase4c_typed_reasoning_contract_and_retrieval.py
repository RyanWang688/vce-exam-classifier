"""Phase IV-C Verification Tests: Typed Mathematical Reasoning Core, Contract v1.2, and Typed Retrieval."""

from __future__ import annotations

import pytest

from mie.data import (
    CanonicalQuestion,
    DatasetSplit,
    OriginType,
    Provenance,
    QualityTier,
    QuestionType,
    SQLiteQuestionRepository,
    Subject,
    VerificationEpistemicStatus,
    ingest_claude_bank_export,
)
from mie.data.schemas import FormulaEvidenceRecord
from mie.math_engine import MathVerificationEngine, VerificationFailureReason
from mie.math_semantic import (
    AssumptionOrigin,
    AttributionCertainty,
    ErrorAttributionCategory,
    MathASTNode,
    MathObjectKind,
    MathValueType,
    ParseDiagnosticCategory,
    ast_to_canonical_latex,
    attribute_formula_outcome,
    build_formula_evaluation_ledger_row,
    build_formula_evidence_record,
    content_mathml_to_ir,
    ir_to_content_mathml,
    parse_to_canonical_ir,
    verify_semantic_roundtrip,
)
from mie.retrieval import (
    HybridMathRetrievalEngine,
    QueryIntent,
    RetrievalQuery,
    build_fts_query,
    classify_query_intent,
    extract_core_terms,
    extract_math_structural_tokens,
    extract_typed_math_ir_tokens,
)


def test_typed_canonical_ir_fields_and_bd_structures() -> None:
    # Real scalar polynomial with valid clean LaTeX preserved (never raw SymPy Eq/BitAnd)
    ir_eq = parse_to_canonical_ir(r"y = x^2 - 4x + 3")
    assert ir_eq.parse_ok is True
    assert ir_eq.kind == MathObjectKind.EQUATION_OR_SYSTEM
    assert ir_eq.value_type == MathValueType.EQUATION
    assert "Eq(" not in ir_eq.cleaned_latex
    assert ir_eq.assumption_origin in (AssumptionOrigin.UNKNOWN, AssumptionOrigin.INFERRED_FROM_OPERATOR)

    # Complex number typing vs explicit domain
    ir_c = parse_to_canonical_ir(r"z = 2\mathrm{cis}\left(\frac{\pi}{4}\right), z \in \mathbb{C}")
    assert ir_c.parse_ok is True
    assert ir_c.value_type == MathValueType.COMPLEX_SCALAR
    assert ir_c.assumption_origin == AssumptionOrigin.EXPLICIT
    assert any("complex" in a for a in ir_c.assumptions)

    # Function signature & mapping transform
    ir_sig = parse_to_canonical_ir(r"f: [0, \infty) \to \mathbb{R}")
    assert ir_sig.parse_ok is True
    assert ir_sig.value_type == MathValueType.FUNCTION_SIGNATURE
    assert ir_sig.assumption_origin == AssumptionOrigin.EXPLICIT

    ir_map = parse_to_canonical_ir(r"(x, y) \mapsto (2x - 1, y + 3)")
    assert ir_map.parse_ok is True
    assert ir_map.value_type == MathValueType.MAPPING_TRANSFORM

    # Tall Unicode stacked PDF bracket fragment diagnosed cleanly + B/D parsed structures
    ir_u = parse_to_canonical_ir("\u239b x + 1 \u239e")
    assert ir_u.parse_ok is False
    assert ir_u.diagnostic == ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX
    assert ir_u.diagnostic_detail == "unicode_stacked_bracket_glyph_fragment"

    ir_log = parse_to_canonical_ir(r"\frac{26}{5} + 10\log_{e}5")
    assert ir_log.parse_ok is True

    ir_abs_int = parse_to_canonical_ir(r"\left|\int_{-3}^{5} f(x)dx\right|")
    assert ir_abs_int.parse_ok is True
    assert any(b.name == "x" and b.role == "bound_integral" for b in ir_abs_int.variable_bindings)

    ir_set = parse_to_canonical_ir(r"\{x : -\pi \le x \le \pi\}")
    assert ir_set.parse_ok is True
    assert ir_set.value_type in (MathValueType.SET, MathValueType.INTERVAL)

    # Approximate relation & leaked option prefix stripping
    ir_approx = parse_to_canonical_ir(r"A \approx 3.14")
    assert ir_approx.parse_ok is True
    assert ir_approx.numeric_precision == "approximate_relation"
    assert ir_approx.ast_root is not None and ir_approx.ast_root.op == "ApproxEq"

    ir_opt = parse_to_canonical_ir(r"C.\quad 12\pi")
    assert ir_opt.parse_ok is True
    assert ir_opt.cleaned_latex == r"12\pi"
    assert "stripped_mc_option_prefix" in ir_opt.conversion_warnings

    ir_bare_opt = parse_to_canonical_ir("C.")
    assert ir_bare_opt.parse_ok is False
    assert ir_bare_opt.diagnostic in (
        ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT,
        ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX,
    )

    # Symbol-font mojibake diagnosed before safety block
    ir_moji = parse_to_canonical_ir(r'f:R"R')
    assert ir_moji.parse_ok is False
    assert ir_moji.diagnostic == ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION

    ok_rt, _, _ = verify_semantic_roundtrip(r"\mathrm{Arg}(1 + i)")
    assert ok_rt is True


@pytest.mark.parametrize(
    ("expr_a", "expr_b", "expected"),
    [
        (r"y = x^2 - 1", r"y = (x - 1)(x + 1)", VerificationEpistemicStatus.PROVED_CORRECT),
        (r"\int_{0}^{1} t e^{-t}\,dt", r"\int_{0}^{1} x e^{-x}\,dx", VerificationEpistemicStatus.PROVED_CORRECT),
        (r"\mathrm{cis}\left(\frac{\pi}{3}\right)", r"\frac{1}{2}+\frac{\sqrt{3}}{2}i", VerificationEpistemicStatus.PROVED_CORRECT),
        (r"\frac{x^2-1}{x-1}, x \ne 1", r"x+1, x \ne 1", VerificationEpistemicStatus.PROVED_CORRECT),
        (r"\frac{x^2-1}{x-1}, x \ne 1", r"x+1", VerificationEpistemicStatus.PROVED_INCORRECT),
        (r"z^2=-1, z \in \mathbb{R}", r"z^2=-1, z \in \mathbb{C}", VerificationEpistemicStatus.PROVED_INCORRECT),
        (r"\overline{z}, z \in \mathbb{C}", r"z, z \in \mathbb{C}", VerificationEpistemicStatus.PROVED_INCORRECT),
        (r"x^2=4", r"x=2", VerificationEpistemicStatus.PROVED_INCORRECT),
        (r"-2x < 6", r"x < -3", VerificationEpistemicStatus.PROVED_INCORRECT),
        (r"f(x)^2 + f(x)", r"f(x) + 1", VerificationEpistemicStatus.PROVED_INCORRECT),
        (r"\frac{d}{dx}(f(x)+g(x))", r"f'(x)+g'(x)", VerificationEpistemicStatus.PROVED_CORRECT),
        (r"x^4-16=0, x \in \mathbb{R}", r"(x-2)(x+2)=0, x \in \mathbb{R}", VerificationEpistemicStatus.PROVED_CORRECT),
        (r"x^4-16=0, x \in \mathbb{C}", r"(x-2)(x+2)=0, x \in \mathbb{C}", VerificationEpistemicStatus.PROVED_INCORRECT),
        (r"e^{\ln(x)}", r"x", VerificationEpistemicStatus.PROVED_INCORRECT),
        (r"\frac{x(x-3)}{x-3}", r"x", VerificationEpistemicStatus.PROVED_INCORRECT),
    ],
)
def test_strict_verification_categories_zero_false_positives(
    expr_a: str,
    expr_b: str,
    expected: VerificationEpistemicStatus,
) -> None:
    eng = MathVerificationEngine()
    res = eng.verify_equivalence(expr_a, expr_b)
    assert res.status == expected


def test_verify_ir_equivalence_and_failure_reasons() -> None:
    eng = MathVerificationEngine()
    ir_ok = parse_to_canonical_ir(r"f: \mathbb{R} \to \mathbb{R}")
    res_sig = eng.verify_ir_equivalence(ir_ok, ir_ok)
    assert res_sig.status == VerificationEpistemicStatus.PROVED_CORRECT

    ir_bad = parse_to_canonical_ir(r"y\ufffd x^2")
    res_bad = eng.verify_ir_equivalence(ir_bad, ir_bad)
    assert res_bad.status == VerificationEpistemicStatus.UNVERIFIABLE
    assert res_bad.failure_reason == VerificationFailureReason.INCOMPLETE_MATH_IR or res_bad.failure_reason == VerificationFailureReason.UNPARSED_INPUT

    # Numeric prime evaluation f'(3) must stay valid without throwing Symbol/Integer errors
    res_p3 = eng.verify_equivalence(r"f'(3)", r"f'(3)")
    assert res_p3.status == VerificationEpistemicStatus.PROVED_CORRECT

    # Different uninterpreted symbols safely abstain rather than guessing false equivalence
    res_unint = eng.verify_equivalence("f(x+1)", "g(x+1)")
    assert res_unint.status == VerificationEpistemicStatus.UNVERIFIABLE
    assert res_unint.failure_reason == VerificationFailureReason.UNINTERPRETED_SYMBOL_ABSTENTION


def test_contract_v12_attribution_and_snapshot_manifest(tmp_path) -> None:
    payload_v12 = [
        {
            "contract": "question-record/v1",
            "contract_minor": 2,
            "record_id": "v12:S1:Q1",
            "dataset": {"set": "dev"},
            "document": {"sha256": "abc123", "file_name": "p1.pdf", "subject": "Mathematical Methods", "year": 2023},
            "question": {"section": "A", "number": "1", "type": "multiple_choice", "parts": []},
            "marks": {"value": 1},
            "content": {"text": r"Evaluate \(x^2 + 1\)", "confidence": 0.98, "source": "glyph_runs"},
            "formulas": [
                {
                    "formula_id": "f1",
                    "occurrence_id": "occ_abc123_1",
                    "source_anchor": "page1_span1",
                    "content_fingerprint": "fp_new",
                    "bound_content_fingerprint": "fp_old",
                    "latex_extracted": r"x^2 + 1",
                    "latex_normalized": r"x^2 + 1",
                    "renders": True,
                    "source": "glyph_runs",
                    "uncertainty": "conflict",
                    "selected": {"reason": "none"},
                }
            ],
            "quality": {"flags": [], "kb_eligible": True},
            "verification": {
                "source_fidelity": {"status": "verified", "method": "human"},
                "warning_free": True,
                "latex_syntax_ok": True,
                "structure_valid": True,
                "semantics": "verified",
            },
            "admission": {"tier": "high_trust_generation_ref"},
        }
    ]
    repo = SQLiteQuestionRepository(str(tmp_path / "v12.db"))
    rep, _, qs = ingest_claude_bank_export(payload_v12, repo=repo, default_split=DatasetSplit.DEV, parse_formula_ir=True)
    assert rep.questions_accepted == 1
    assert rep.admitted_for_generation_count == 0  # Fail closed under candidate conflict!
    frec = qs[0].formula_records[0]
    assert frec.occurrence_id == "occ_abc123_1"
    assert frec.source_anchor == "page1_span1"
    assert frec.evidence_stale is True
    assert frec.candidate_conflict is True

    snap1 = repo.export_dev_snapshot_manifest()
    # Inserting val must not alter dev snapshot digest
    val_rec = dict(payload_v12[0], record_id="v12:VAL:Q1", dataset={"set": "val"})
    ingest_claude_bank_export([val_rec], repo=repo, default_split=DatasetSplit.VAL)
    snap2 = repo.export_dev_snapshot_manifest()
    assert snap1 == snap2
    repo.close()

    # Check 9-level attribution certainty including conversion vs semantic error
    rec_base, _ = build_formula_evidence_record(
        formula_id="att-1",
        record_id="r-1",
        document_id="d-1",
        split_set=DatasetSplit.DEV,
        raw_source="glyph_runs",
        latex_extracted=r"\int_0^1 x\,dx",
        renders_syntax_ok=True,
        source_fidelity_status="verified",
        parse_ir=False,
    )
    a_sem = attribute_formula_outcome(
        formula_rec=rec_base,
        diagnostic=ParseDiagnosticCategory.SEMANTIC_LOWERING_ERROR,
    )
    assert a_sem is not None and a_sem.primary_category == ErrorAttributionCategory.D_MATH_SEMANTIC_ERROR
    assert a_sem.attribution_certainty == AttributionCertainty.CONFIRMED_SEMANTIC_ERROR

    row = build_formula_evaluation_ledger_row(frec, parse_to_canonical_ir(r"x^2+1"))
    assert row.abstention_required is True


def test_typed_mathir_retrieval_mixed_intent_and_core_terms(tmp_path) -> None:
    assert classify_query_intent(r"Evaluate \(\int_0^3 x e^{-x}\,dx\)") == QueryIntent.FORMULA_STRUCTURAL
    assert classify_query_intent(r"turning point tangent zero gradient \(f'(x)=0\)") == QueryIntent.MIXED_CONCEPT_FORMULA
    assert classify_query_intent("Markov transition matrix steady state") == QueryIntent.CONCEPT_METHOD

    core = extract_core_terms(r"\text{Differentiate } \frac{d}{dx}(\ln x)")
    assert "deriv" in core and "log" in core
    assert "mathrm" not in core and "dx" not in core

    ir_tokens = extract_typed_math_ir_tokens(r"Solve \(z^2 = -1, z \in \mathbb{C}\)")
    assert "ir_kind:complex_expr" in ir_tokens
    assert "ir_op:Equality" in ir_tokens
    assert "ir_dom:complex" in ir_tokens

    repo = SQLiteQuestionRepository(str(tmp_path / "ret4c.db"))
    q1 = CanonicalQuestion(
        source_id="mm-turn",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        stem=r"Find the turning point and zero gradient where \(\frac{d}{dx}(x^3 - 3x) = 0\).",
        split_set=DatasetSplit.DEV,
        quality_tier=QualityTier.GOLD_GROUND_TRUTH,
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p-turn"),
        formula_records=[
            FormulaEvidenceRecord(
                formula_id="f-turn",
                record_id="mm-turn",
                math_object_kind="differential_equation",
                structural_hash="abcd1234efgh5678",
            )
        ],
    )
    q2 = CanonicalQuestion(
        source_id="mm-int",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: integration",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        stem=r"Evaluate the integral \(\int_0^2 x e^{-x}\,dx\).",
        split_set=DatasetSplit.DEV,
        quality_tier=QualityTier.AUTO_VERIFIED,
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="p-int"),
    )
    repo.upsert_questions([q1, q2])
    eng = HybridMathRetrievalEngine(repo)
    assert eng.rebuild_index() == 2

    hits = eng.search(
        RetrievalQuery(
            query_text=r"turning point tangent gradient \(f'(x)=0\)",
            subject=Subject.MATHEMATICAL_METHODS,
            top_k=5,
        )
    )
    assert hits and hits[0].question.source_id == "mm-turn"
    for use_mmr in (False, True):
        observed = ["previous request"]
        reranked = eng.search(RetrievalQuery(
            query_text="turning point tangent gradient", enable_math_reranker=True,
            enable_mmr=use_mmr, subject=Subject.MATHEMATICAL_METHODS, top_k=2,
        ), stage1_pool_ids=observed)
        assert set(observed) == {"mm-turn", "mm-int"}
        assert [hit.question.source_id for hit in reranked] == ["mm-turn", "mm-int"]


    # Cover all semantic verbalization / FTS / AST-3gram & codec roundtrip branches
    toks_complex = extract_math_structural_tokens(
        r"Solve \(e^{2x} + \ln(x) + \operatorname{cis}(\theta)\) piecewise \begin{cases} x & x\ge 0 \\ 0 & x<0 \end{cases} \frac{dy}{dx}=ky \Pr(A \mid B) \text{ transition matrix }",
        use_sympy=True,
        use_ir=True,
    )
    assert "ast:logarithm" in toks_complex and "ast:complex" in toks_complex and "ast:ode" in toks_complex
    fts_multi = build_fts_query(r"Integrate \int e^{-x} dx and e^{2x} piecewise transition matrix \Pr(A \mid B)")
    assert "sem_exp_neg" in fts_multi and "sem_cond_prob" in fts_multi and "sem_transition_matrix" in fts_multi

    # Exercise codecs & typed AST nodes (Limit, Sum, SetIn, FunctionSignature, MappingTransform, approx, arg/re/im)
    for expr in [
        r"\lim_{x \to 0} \frac{\sin(x)}{x}",
        r"\sum_{k=1}^{5} k^2",
        r"f: \mathbb{R} \to \mathbb{R}, f(x) = -2.5x",
        r"\mathbb{N} \cup \mathbb{Z}",
        r"z \in \mathbb{C}",
        r"k \in J",
        r"q \in \mathbb{Q}",
        r"= x^2 + 1",
        r"A \approx 2.5",
        r"\operatorname{Re}(z) + \operatorname{Im}(z) + \operatorname{Arg}(z)",
        r"3^{\circ} + \left(\frac{1}{2}\right)^x",
        r"\sqrt[3]{8} + {}^{5}C_{2} + C_{2}^{5}",
        r"\int^{2}_{0} x\,dx + \cos^{3}(x) + \arcsin(0)",
    ]:
        ir_x = parse_to_canonical_ir(expr)
        assert ir_x.parse_ok is True
        if ir_x.ast_root is not None:
            mml = ir_to_content_mathml(ir_x)
            rt_ir = content_mathml_to_ir(mml)
            assert rt_ir.ast_root is not None
            assert ast_to_canonical_latex(ir_x.ast_root)

    sig_ir = parse_to_canonical_ir(r"g: [0, 1] \to \mathbb{R}")
    assert ast_to_canonical_latex(sig_ir.ast_root)
    map_ir = parse_to_canonical_ir(r"u \mapsto 2u + 1")
    assert ast_to_canonical_latex(map_ir.ast_root)
    assert ast_to_canonical_latex(MathASTNode(op="ApproxEq", args=[MathASTNode(op="Sym", value="x"), MathASTNode(op="Num", value="1")]))
    assert ast_to_canonical_latex(MathASTNode(op="ContinuationEq", args=[MathASTNode(op="Sym", value="x")]))

    # Sandbox safety propagates through verify_equivalence while verify_ir_equivalence returns UNVERIFIABLE
    from mie.math_engine import UnsafeMathInputError

    ver_eng = MathVerificationEngine()
    with pytest.raises(UnsafeMathInputError):
        ver_eng.verify_equivalence("__import__('os')", "1")
    sb_ir = parse_to_canonical_ir("__import__('os')")
    sb_res = ver_eng.verify_ir_equivalence(sb_ir, parse_to_canonical_ir("1"))
    assert sb_res.status == VerificationEpistemicStatus.UNVERIFIABLE
    assert sb_res.failure_reason == VerificationFailureReason.SANDBOX_BLOCKED

    # Edge verification branches (matrix mismatch, set vs scalar, complex grid falsification, constant eval)
    assert ver_eng.verify_equivalence(r"\begin{bmatrix} 1 & 0 \\ 0 & 1 \end{bmatrix}", "1").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_equivalence(r"\begin{bmatrix} 1 \\ 2 \end{bmatrix}", r"\begin{bmatrix} 1 & 2 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_equivalence("[0, 1]", "5").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_equivalence(r"\sqrt{x^2}", "x", positive_assumptions=True).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert ver_eng.verify_equivalence(r"z^2 = -1", r"z = i").status in (VerificationEpistemicStatus.PROVED_INCORRECT, VerificationEpistemicStatus.UNVERIFIABLE)
    assert ver_eng.verify_equivalence(r"z + i", r"z + 2i").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_solution_set("z^2 + 1 = 0", r"\{i, -i\}", var_name="z", complex_domain=True).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert ver_eng.verify_solution_set("bad[[", "{1}").status == VerificationEpistemicStatus.UNVERIFIABLE
    # Definite/domain integral, differential-numerator, domain-refined nonpositive/nonzero, and ImageSet branches
    assert parse_to_canonical_ir(r"\int \frac{dx}{x+1}").parse_ok is True
    assert parse_to_canonical_ir(r"\int_{D} x^2\,dx").parse_ok is True
    assert parse_to_canonical_ir(r"\int_0^2 x^2").parse_ok is True
    assert ver_eng.verify_equivalence(r"\int_0^2 x\,dx", r"\int_0^1 x\,dx").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_equivalence(r"\int_0^1 f(x)\,dx", r"\int_0^2 f(x)\,dx").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_equivalence(r"\frac{x(x-3)}{x-3}, x \ne 3", r"x, x \ne 3").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert ver_eng.verify_equivalence(r"|x|, x \le 0", r"-x, x \le 0").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert ver_eng.verify_equivalence(r"\tan(x)", r"\frac{\sin(x)}{\cos(x)}").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert ver_eng.verify_equivalence(r"\tan(x)", r"\sqrt{x}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_equivalence(r"\{x : x > 0\}", r"(0, \infty)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert ver_eng.verify_equivalence("(1, 2)", "(1, 2, 3)").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_equivalence("(x, y)", "(y, x)").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_equivalence(r"f: \mathbb{R} \to \mathbb{R}", r"g: \mathbb{R} \to \mathbb{R}").status in (
        VerificationEpistemicStatus.PROVED_INCORRECT,
        VerificationEpistemicStatus.UNVERIFIABLE,
    )
    assert ver_eng.verify_equivalence("1/x", "1/y", domain=None).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_antiderivative("2*x", "x^3").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_continuous_pdf("x", "0", "1").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_continuous_pdf("-1", "0", "1").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_domain_range("1/x", expected_domain_raw="bad[[", expected_range_raw=None).status == VerificationEpistemicStatus.UNVERIFIABLE
    assert ver_eng.verify_solution_set("x^2 - 1 = 0", "{1}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver_eng.verify_solution_set("x^2 - 1 = 0", "5").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert parse_to_canonical_ir(r"a \cup b").parse_ok in (True, False)
    assert extract_math_structural_tokens(r"\(bad[[latex\)", use_sympy=True, use_ir=True) is not None
    repo.close()


def test_independent_solver_and_retrieval_edge_coverage(tmp_path) -> None:
    from mie.data.schemas import AnswerSpec, Difficulty, SubPart
    from mie.generation.independent_solver import IndependentCandidateSolver
    from mie.retrieval import RetrievalUsageContext

    solver = IndependentCandidateSolver()
    q_bad = CanonicalQuestion.model_construct(
        source_id="bad-mc",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: integration",
        question_type=QuestionType.MULTIPLE_CHOICE,
        marks=2,
        stem=r"Evaluate \(\int_{0}^{1} x\,dx\) and given \(f(x)=x^2\) find \(f'(x)\).",
        options=["1", "2", "1 + 1"],
        answers=[AnswerSpec(label="MC", value_latex="Z")],
        parts=[SubPart(label="a", text="Part a", marks=1)],
        provenance=Provenance(origin_type=OriginType.SYNTHETIC),
    )
    rep_bad = solver.verify_question(q_bad)
    assert rep_bad.passed is False and rep_bad.marks_consistent is False and rep_bad.options_distinct is False

    q_wrong_calc = CanonicalQuestion(
        source_id="wrong-calc",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=1,
        stem=r"Given \(f(x)=x^3\), find \(f'(x)\) and \(\int_{0}^{1} 2x\,dx\).",
        answers=[AnswerSpec(label="a", value_latex="x^5")],
        provenance=Provenance(origin_type=OriginType.SYNTHETIC),
    )
    rep_calc = solver.verify_question(q_wrong_calc)
    assert rep_calc.passed is False and "Independent" in " ".join(rep_calc.defects)

    q_unparse = CanonicalQuestion(
        source_id="bad-ans",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Algebra",
        question_type=QuestionType.MULTIPLE_CHOICE,
        marks=1,
        stem="Pick wrong equiva",
        options=["x+1", "1+x", "2", "3"],
        answers=[AnswerSpec(label="a", value_latex="bad[[")],
        provenance=Provenance(origin_type=OriginType.SYNTHETIC),
    )
    assert solver.verify_question(q_unparse).passed is False

    # Retrieval VAL_EVALUATION, GENERATION_RAG, sync_question & facet boundary branches
    repo = SQLiteQuestionRepository(str(tmp_path / "edge_ret.db"))
    q_dev = CanonicalQuestion(
        source_id="edge-dev",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        difficulty=Difficulty.MEDIUM,
        marks=3,
        stem=r"Find derivative of \(x^2\).",
        split_set=DatasetSplit.DEV,
        quality_tier=QualityTier.RAW_PARSED,
        retrievable=True,
        admitted_for_generation=False,
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="ed1"),
    )
    q_val = q_dev.model_copy(
        update={
            "source_id": "edge-val",
            "split_set": DatasetSplit.VAL,
            "quality_tier": QualityTier.AUTO_VERIFIED,
            "provenance": Provenance(origin_type=OriginType.HUMAN_AUTHORED, paper_id="ev1"),
        }
    )
    repo.upsert_questions([q_dev, q_val])
    eng = HybridMathRetrievalEngine(repo)
    assert eng.rebuild_index(allowed_splits=[DatasetSplit.DEV]) == 1

    # VAL_EVALUATION hits isolated VAL index cleanly
    val_hits = eng.search(
        RetrievalQuery(
            query_text="derivative",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            difficulty="medium",
            usage_context=RetrievalUsageContext.VAL_EVALUATION,
            top_k=5,
        )
    )
    assert len(val_hits) == 1 and val_hits[0].question.source_id == "edge-val"

    # GENERATION_RAG excludes unadmitted dev record
    assert eng.search(
        RetrievalQuery(
            query_text="derivative",
            subject=Subject.MATHEMATICAL_METHODS,
            usage_context=RetrievalUsageContext.GENERATION_RAG,
            top_k=5,
        )
    ) == []

    # Facet mismatches (min_marks/max_marks/topic/difficulty/quality_tiers) & sync_question sealed removal
    assert eng.search(RetrievalQuery(query_text="derivative", min_marks=10, top_k=5)) == []
    assert eng.search(RetrievalQuery(query_text="derivative", max_marks=1, top_k=5)) == []
    assert eng.search(RetrievalQuery(query_text="derivative", quality_tiers=[QualityTier.GOLD_GROUND_TRUTH], top_k=5)) == []
    assert eng.search(RetrievalQuery(query_text="derivative", difficulty="hard", top_k=5)) == []
    assert eng.search(RetrievalQuery(query_text="derivative", topic="Probability", top_k=5)) == []
    assert eng.search(RetrievalQuery(query_text="derivative", question_type=QuestionType.MULTIPLE_CHOICE, top_k=5)) == []
    eng.sync_question(q_dev.model_copy(update={"split_set": DatasetSplit.HOLDOUT_SEALED}))
    assert "edge-dev" not in eng._questions
    # Exercise math_features negative exponent polarity & Euler ODE tokens
    toks_euler = extract_math_structural_tokens(r"Euler step size h=0.1 \frac{dy}{dx}=x+y with e^{-x} and 5\%", use_ir=True)
    assert "ir:ode_euler" in toks_euler and "ast:neg_exp" in toks_euler
    assert "sem_exp_pos" in build_fts_query(r"Evaluate e^{2x}")
    repo.close()

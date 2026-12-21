"""Phase IV Comprehensive Acceptance Tests: CanonicalMathIR, Knowledge Graph, Adaptive Retrieval, Compositional Synthesis, 4-Subject Exams & Printable Export."""

from __future__ import annotations

import pytest

from mie.ai_gateway import PaidApiAuthorizationError
from mie.benchmarks.gemini_ab_harness import run_guarded_gemini_ab_experiment
from mie.data.schemas import (
    CanonicalQuestion,
    OriginType,
    Provenance,
    QualityTier,
    QuestionType,
    Subject,
    VerificationEpistemicStatus,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.exam_assembler import (
    ApprovalOrigin,
    AssemblyPurpose,
    ExamAssemblyEngine,
    build_purpose_blueprint,
    build_vcaa_exam_blueprint,
    get_official_vcaa_spec,
    render_exam_latex_booklet,
    render_exam_printable_html,
    render_solutions_latex_booklet,
)
from mie.generation import (
    CompositionalQuestionGenerator,
    IndependentCandidateSolver,
    audit_question_set_originality,
)
from mie.knowledge_graph import build_default_vcaa_knowledge_graph
from mie.math_engine import MathVerificationEngine, UnsafeMathInputError, parse_math_expression
from mie.math_semantic import (
    MathObjectKind,
    ParseDiagnosticCategory,
    ast_to_canonical_latex,
    content_mathml_to_ir,
    extract_multipart_dependencies,
    ir_to_content_mathml,
    omml_to_ir,
    parse_to_canonical_ir,
    verify_semantic_roundtrip,
)
from mie.retrieval import HybridMathRetrievalEngine, QueryIntent, RetrievalQuery, classify_query_intent
from mie.vcaa import ExamMode


def test_canonical_math_ir_17_kinds_codecs_and_8_diagnostics():
    # Cover diverse VCE mathematical representations & Content MathML / Canonical LaTeX / OMML round-trips
    samples = [
        ("3*x^2 + 2*x - 1", MathObjectKind.ALGEBRAIC_EXPR),
        (r"x^2 + 3*x*y + y^2 = 5", MathObjectKind.EQUATION_OR_SYSTEM),
        (r"x > 0", MathObjectKind.INEQUALITY),
        (r"-5 \le x \le 5", MathObjectKind.CHAINED_COMPARISON),
        (r"f: [0, \infty) \to \mathbb{R}, f(x) = \ln(x+1)", MathObjectKind.FUNCTION_SIGNATURE_AND_RULE),
        (r"\begin{cases} x^2 & x < 1 \\ 2x - 1 & x \ge 1 \end{cases}", MathObjectKind.PIECEWISE_FUNCTION),
        (r"2*e^{-3*x} + \ln(x)", MathObjectKind.EXP_LOG_EXPR),
        (r"\sin^2(x) + \cos^2(x)", MathObjectKind.TRIG_EXPR),
        (r"\int_0^2 x e^{2x}\,dx", MathObjectKind.CALCULUS_OBJ),
        (r"X \sim \mathrm{Bi}(10, 0.3)", MathObjectKind.PROBABILITY_STAT_OBJ),
        (r"\Pr(X \ge 2 \mid X \ge 1)", MathObjectKind.PROBABILITY_STAT_OBJ),
        (r"\begin{bmatrix} 0.7 & 0.4 \\ 0.3 & 0.6 \end{bmatrix}", MathObjectKind.MATRIX_VECTOR_OBJ),
        (r"\frac{dy}{dx} = 2*x", MathObjectKind.DIFFERENTIAL_EQUATION),
        (r"3 + 4*i", MathObjectKind.COMPLEX_EXPR),
        (r"V_{n+1} = 1.05*V_n - 200", MathObjectKind.SEQUENCE_RECURRENCE),
        (r"A(-2, 7), B(1, 3)", MathObjectKind.PARAMETRIC_GEOMETRIC_OBJ),
    ]
    for raw, exp_kind in samples:
        ok, ir, mml = verify_semantic_roundtrip(raw)
        assert ok is True, f"Roundtrip failed on {raw}"
        assert ir.parse_ok is True
        assert ir.kind == exp_kind, f"Expected {exp_kind}, got {ir.kind} for {raw}"
        assert ir.structural_hash
        assert ir_to_content_mathml(ir) == mml
        assert content_mathml_to_ir(mml).structural_hash == ir.structural_hash
        assert ast_to_canonical_latex(ir.ast_root)

    # Prime derivatives pass cleanly while code string literals ('os') stay strictly blocked!
    ir_prime = parse_to_canonical_ir(r"f'(x) = \frac{1 - \ln x}{x^2}")
    assert ir_prime.parse_ok is True and ir_prime.diagnostic == ParseDiagnosticCategory.VALID_PARSED
    ir_num_prime = parse_to_canonical_ir(r"V'(40) + f''(x)")
    assert ir_num_prime.parse_ok is True
    assert parse_to_canonical_ir(r"\mu_{x} = n*p").parse_ok is True
    assert parse_to_canonical_ir(r"37^{\circ}\mathrm{C}").units == "degC"
    assert parse_to_canonical_ir(r"x \in \mathbb{R}").parse_ok is True

    # OMML -> CanonicalMathIR round-trip
    omml_xml = '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>'
    om_ir = omml_to_ir(omml_xml)
    assert om_ir.parse_ok is True and om_ir.source_format == "omml"

    # Root-cause diagnostics prevent false unverifiable collapse & preserve security boundary
    assert parse_to_canonical_ir("(a),(b)").diagnostic == ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT
    assert parse_to_canonical_ir(r"\begin{array}{|c|c|} 1 & 2 \end{array}").diagnostic == ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT
    assert parse_to_canonical_ir("y\ufffd x^2").diagnostic == ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION
    assert parse_to_canonical_ir(r"Q(e^2, 2").diagnostic == ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX
    assert parse_to_canonical_ir("n(n-1)...(n-k+1)").diagnostic == ParseDiagnosticCategory.UNSUPPORTED_MATH_SYNTAX
    assert parse_to_canonical_ir("__import__('os')").diagnostic == ParseDiagnosticCategory.SANDBOX_SAFETY_BLOCK
    with pytest.raises(UnsafeMathInputError):
        parse_math_expression("__import__('os')")

    # Verifier respects chained comparisons and domain singularities honestly
    eng = MathVerificationEngine()
    assert eng.verify_equivalence(r"-5 \le x \le 5", "-5 <= x <= 5").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert eng.verify_equivalence(r"-5 \le x \le 5", "-5 < x < 5").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert eng.verify_equivalence(r"f(x) = \frac{1}{x}, x > 0", r"f(x) = \frac{1}{x}, x > 0").status == VerificationEpistemicStatus.PROVED_CORRECT


def test_knowledge_graph_and_query_adaptive_retrieval(tmp_path):
    kg = build_default_vcaa_knowledge_graph()
    assert kg.stats()["concepts"] >= 15
    prereqs = kg.get_prerequisites("mm.prob_cont")
    assert any(p.node_id == "mm.int_recog" for p in prereqs)
    assert kg.find_composable_pairs(Subject.MATHEMATICAL_METHODS)
    assert kg.get_misconceptions_for_concept("mm.int_recog")
    assert kg.get_formulas_for_concept("mm.int_recog")
    assert kg.map_study_design_version(Subject.FURTHER_MATHEMATICS, "spherical geometry", 2019)

    assert classify_query_intent("") == QueryIntent.FACET_ONLY
    assert classify_query_intent(r"Evaluate \(\int_0^3 x e^{-x}\,dx\)") == QueryIntent.FORMULA_STRUCTURAL
    assert classify_query_intent("Cubic polynomial derivative stationary point") == QueryIntent.CONCEPT_METHOD

    # Verify adaptive polarity veto rejects e^{2x} when searching for e^{-x}, and rejects unconditional binomial on Pr(X>=2|X>=1)
    repo = SQLiteQuestionRepository(str(tmp_path / "ret.db"))
    qs = [
        CanonicalQuestion(
            source_id="pos-neg-exp",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: anti-differentiation and integration",
            question_type=QuestionType.SHORT_ANSWER,
            marks=3,
            stem=r"Evaluate \(\int_0^3 x e^{-x}\,dx\).",
            quality_tier=QualityTier.GOLD_GROUND_TRUTH,
            provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
        ),
        CanonicalQuestion(
            source_id="trap-pos-exp",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: anti-differentiation and integration",
            question_type=QuestionType.SHORT_ANSWER,
            marks=3,
            stem=r"Evaluate \(\int_0^3 x e^{2x}\,dx\).",
            quality_tier=QualityTier.AUTO_VERIFIED,
            provenance=Provenance(origin_type=OriginType.SYNTHETIC),
        ),
        CanonicalQuestion(
            source_id="pos-cond-bi",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Probability: discrete random variables",
            question_type=QuestionType.SHORT_ANSWER,
            marks=2,
            stem=r"Let \(X \sim \mathrm{Bi}(10, 0.4)\). Find \(\Pr(X \ge 2 \mid X \ge 1)\).",
            quality_tier=QualityTier.GOLD_GROUND_TRUTH,
            provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
        ),
        CanonicalQuestion(
            source_id="trap-uncond-bi",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Probability: discrete random variables",
            question_type=QuestionType.SHORT_ANSWER,
            marks=2,
            stem=r"Let \(X \sim \mathrm{Bi}(10, 0.4)\). Find \(\Pr(X \ge 2)\).",
            quality_tier=QualityTier.AUTO_VERIFIED,
            provenance=Provenance(origin_type=OriginType.SYNTHETIC),
        ),
    ]
    repo.upsert_questions(qs)
    ret = HybridMathRetrievalEngine(repo)
    ret.rebuild_index()

    hits_neg = ret.search(RetrievalQuery(query_text=r"Evaluate \(\int_0^3 x e^{-x}\,dx\)", subject=Subject.MATHEMATICAL_METHODS, top_k=2))
    assert hits_neg[0].question.source_id == "pos-neg-exp"

    hits_cond = ret.search(RetrievalQuery(query_text=r"Conditional binomial probability \(\Pr(X \ge 2 \mid X \ge 1)\)", subject=Subject.MATHEMATICAL_METHODS, top_k=2))
    assert hits_cond[0].question.source_id == "pos-cond-bi"


def test_compositional_generator_independent_solver_exams_printable_and_gemini_harness(tmp_path):
    comp = CompositionalQuestionGenerator()
    solver = IndependentCandidateSolver()

    # Synthesize diverse distinct families across all 4 subjects and verify zero parameter-variant inflation
    generated = [
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s1", family_hint="inverse_cubic", want_figure=True),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s2", family_hint="tangent_disc"),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s3", family_hint="product_exp"),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: anti-differentiation and integration", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, seed_key="s4", family_hint="by_recognition"),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: anti-differentiation and integration", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, seed_key="s5", family_hint="signed_area"),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Functions, relations and graphs", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s6", family_hint="piecewise_c1"),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Functions, relations and graphs", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s7", family_hint="log_inverse"),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Algebra, number and structure", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s8"),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Probability: continuous random variables", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s9"),
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Probability: discrete random variables", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, seed_key="s10"),
        comp.synthesize(subject=Subject.SPECIALIST_MATHEMATICS, topic="Differential equations", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s11"),
        comp.synthesize(subject=Subject.SPECIALIST_MATHEMATICS, topic="Complex numbers", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s12"),
        comp.synthesize(subject=Subject.SPECIALIST_MATHEMATICS, topic="Vectors", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s13"),
        comp.synthesize(subject=Subject.GENERAL_MATHEMATICS, topic="Transition matrices", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s14"),
        comp.synthesize(subject=Subject.GENERAL_MATHEMATICS, topic="Reducing balance loans", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s15"),
        comp.synthesize(subject=Subject.FOUNDATION_MATHEMATICS, topic="Financial and consumer mathematics", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key="s16"),
    ]
    for gq in generated:
        rep = solver.verify_question(gq)
        assert rep.passed is True, f"Independent solver failed on {gq.source_id}: {rep.defects}"

    # Verify multipart dependency IR extracts 'hence' dependency cleanly
    mp_ir = extract_multipart_dependencies(generated[3])
    assert mp_ir.kind == MathObjectKind.MULTIPART_DEPENDENCY
    assert mp_ir.metadata["part_dependencies"][1]["references_prior"] is True

    # Honest originality report separates distinct IR structures vs pure parameter tweaks
    orig = audit_question_set_originality(generated)
    assert orig.distinct_math_ir_structures >= 12
    param_clones = [
        comp.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER, marks=4, seed_key=f"clone-{i}", family_hint="tangent_disc")
        for i in range(4)
    ]
    orig_clones = audit_question_set_originality(param_clones)
    assert orig_clones.same_structure_parameter_variants >= 3

    # Verify official 4-subject VCAA Study Design specs + purposeful assembly + printable booklets + approval provenance
    assert get_official_vcaa_spec(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_2_CAS_ACTIVE).total_marks == 80
    assert get_official_vcaa_spec(Subject.GENERAL_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE).writing_minutes == 90
    assert get_official_vcaa_spec(Subject.FOUNDATION_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE).total_marks == 80

    repo = SQLiteQuestionRepository(str(tmp_path / "exam4.db"))
    asm = ExamAssemblyEngine(repo=repo)
    for purpose, subj in [
        (AssemblyPurpose.FULL_EXAM_1, Subject.MATHEMATICAL_METHODS),
        (AssemblyPurpose.TOPIC_SPECIALIST, Subject.MATHEMATICAL_METHODS),
        (AssemblyPurpose.COMPREHENSIVE_DIAGNOSTIC, Subject.SPECIALIST_MATHEMATICS),
        (AssemblyPurpose.STAGE_DIFFICULTY_PRACTICE, Subject.GENERAL_MATHEMATICS),
    ]:
        bp = build_purpose_blueprint(subj, purpose=purpose)
        paper = asm.assemble(bp, seed_prefix=f"p4-{purpose.value}")
        assert paper.summary.cross_question_leaks_count == 0
        assert paper.summary.independent_solver_pass_rate == 1.0
        assert paper.summary.api_calls_used == 0

    bp_mm2 = build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_2_CAS_ACTIVE)
    p_mm2 = asm.assemble(bp_mm2, seed_prefix="mm2-full")
    assert p_mm2.summary.total_marks == 80 and p_mm2.duration_minutes == 120
    sim_app = asm.approve_exam(p_mm2, reviewer_id="sim_reviewer", approval_origin=ApprovalOrigin.SIMULATED_TEST)
    assert sim_app.counts_toward_real_teacher_acceptance is False

    tex_doc = render_exam_latex_booklet(sim_app)
    sol_tex = render_solutions_latex_booklet(sim_app)
    html_doc = render_exam_printable_html(sim_app)
    assert r"\documentclass" in tex_doc and "Question 1" in tex_doc
    assert "Worked Solutions" in sol_tex
    assert "@page" in html_doc and "80" in html_doc

    # Gemini A/B harness strictly blocked without MIE_ALLOW_GEMINI_FREE_API=1, executes cleanly in mock/replay mode
    with pytest.raises(PaidApiAuthorizationError):
        run_guarded_gemini_ab_experiment(cache_db_path=str(tmp_path / "ab_block.db"))
    ab_rep = run_guarded_gemini_ab_experiment(cache_db_path=str(tmp_path / "ab_mock.db"), allow_mock_fallback=True)
    assert ab_rep.live_api_authorized is False and len(ab_rep.arms) == 2


def test_compositional_all_variants_and_solver_defect_detection(tmp_path):
    comp = CompositionalQuestionGenerator()
    solver = IndependentCandidateSolver()

    topic_matrix = [
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation"),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration"),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs"),
        (Subject.MATHEMATICAL_METHODS, "Algebra, number and structure"),
        (Subject.MATHEMATICAL_METHODS, "Probability: continuous random variables"),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables"),
        (Subject.SPECIALIST_MATHEMATICS, "Differential equations"),
        (Subject.SPECIALIST_MATHEMATICS, "Differential calculus and integral calculus"),
        (Subject.SPECIALIST_MATHEMATICS, "Kinematics: rectilinear motion"),
        (Subject.SPECIALIST_MATHEMATICS, "Vectors"),
        (Subject.SPECIALIST_MATHEMATICS, "Complex numbers"),
        (Subject.GENERAL_MATHEMATICS, "Transition matrices"),
        (Subject.GENERAL_MATHEMATICS, "Investigating association between two variables"),
        (Subject.GENERAL_MATHEMATICS, "Graphs and networks"),
        (Subject.GENERAL_MATHEMATICS, "Reducing balance loans"),
        (Subject.FOUNDATION_MATHEMATICS, "Space and measurement"),
        (Subject.FOUNDATION_MATHEMATICS, "Data analysis, probability and statistics"),
        (Subject.FOUNDATION_MATHEMATICS, "Algebra, number and structure"),
        (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics"),
    ]
    for subj, topic in topic_matrix:
        for i in range(8):
            q_mc = comp.synthesize(
                subject=subj,
                topic=topic,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                seed_key=f"cov-mc-{subj.name}-{topic}-{i}",
            )
            assert solver.verify_question(q_mc).passed is True, f"MC failed: {subj} / {topic}"

            q_1m = comp.synthesize(
                subject=subj,
                topic=topic,
                question_type=QuestionType.SHORT_ANSWER,
                marks=1,
                seed_key=f"cov-1m-{subj.name}-{topic}-{i}",
            )
            assert solver.verify_question(q_1m).passed is True, f"SA 1m failed: {subj} / {topic}"

            q_4m = comp.synthesize(
                subject=subj,
                topic=topic,
                question_type=QuestionType.SHORT_ANSWER,
                marks=4,
                seed_key=f"cov-4m-{subj.name}-{topic}-{i}",
            )
            assert solver.verify_question(q_4m).passed is True, f"SA 4m failed: {subj} / {topic}"

    # Verify IndependentCandidateSolver catches broken MC labels, duplicate options, and mark sum defects
    sample_mc = comp.synthesize(
        subject=Subject.GENERAL_MATHEMATICS,
        topic="Graphs and networks",
        question_type=QuestionType.MULTIPLE_CHOICE,
        marks=1,
        seed_key="defect-mc",
    )
    bad_mc_no_ans = sample_mc.model_copy(update={"answers": []})
    assert solver.verify_question(bad_mc_no_ans).passed is False
    bad_mc_dup = sample_mc.model_copy(update={"options": ["1", "1", "2", "3"]})
    assert solver.verify_question(bad_mc_dup).passed is False

    sample_cr = comp.synthesize(
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Functions, relations and graphs",
        question_type=QuestionType.SHORT_ANSWER,
        marks=4,
        seed_key="defect-cr",
    )
    bad_cr_marks = sample_cr.model_copy(update={"marks": 10})
    rep_bad = solver.verify_question(bad_cr_marks)
    assert rep_bad.passed is False and rep_bad.defects

    # Exercise General, Specialist & Foundation VCAA exam blueprints and REAL_HUMAN_TEACHER approval flag
    assert get_official_vcaa_spec(Subject.FOUNDATION_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE).total_marks == 80
    repo = SQLiteQuestionRepository(str(tmp_path / "gm_fm.db"))
    asm = ExamAssemblyEngine(repo=repo)
    bp_gm = build_vcaa_exam_blueprint(Subject.GENERAL_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE, total_marks=8)
    p_gm = asm.assemble(bp_gm, seed_prefix="gm8")
    assert p_gm.summary.total_marks == 8
    bp_gm2 = build_vcaa_exam_blueprint(Subject.GENERAL_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE, total_marks=60)
    p_gm2 = asm.assemble(bp_gm2, seed_prefix="gm60")
    assert p_gm2.summary.total_marks == 60
    bp_sm2 = build_vcaa_exam_blueprint(Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE, total_marks=80)
    p_sm2 = asm.assemble(bp_sm2, seed_prefix="sm80")
    assert p_sm2.summary.total_marks == 80
    bp_fm = build_vcaa_exam_blueprint(Subject.FOUNDATION_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE, total_marks=20)
    p_fm = asm.assemble(bp_fm, seed_prefix="fm20")
    assert p_fm.summary.total_marks == 20
    human_app = asm.approve_exam(p_fm, reviewer_id="vcaa_lead_teacher", approval_origin=ApprovalOrigin.REAL_HUMAN_TEACHER)
    assert human_app.counts_toward_real_teacher_acceptance is True

    # Extra CanonicalMathIR, ast_to_canonical_latex, verifier equivalence & diagnostics branches
    for raw in [
        r"\frac{1}{3}",
        r"-x",
        r"|x - 2|",
        r"\pi + e",
        r"2*x^2",
        r"x \le 5",
        r"\sin(x) + \ln(x)",
        r"f(x) = 3*x",
        r"25^{\circ}",
        r"Show that f'(x) = 0",
    ]:
        ir = parse_to_canonical_ir(raw)
        assert ir.ast_root is not None
        assert ast_to_canonical_latex(ir.ast_root)
    assert ast_to_canonical_latex(None) == ""
    assert audit_question_set_originality([]).total_questions == 0

    for noise in [
        "",
        r"\frac{}{2}",
        r"1 + ",
        r"* x",
        r"1 \quad -2 \quad 0",
        r"(e.g. foo)",
        r"\mathrm{kg})",
        r"1(a)",
        r"A.B.",
        "{bad_brace",
    ]:
        assert not parse_to_canonical_ir(noise).parse_ok

    eng = MathVerificationEngine()
    assert eng.verify_equivalence(r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}", r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert eng.verify_equivalence(r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}", r"\begin{bmatrix} 1 & 2 \\ 3 & 5 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_INCORRECT


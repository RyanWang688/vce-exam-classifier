"""Phase III Tests: Epistemic Audit Fixes, VCAA Intelligence, 13-Dim Quality, Continual Memory, RAG Quarantine, Exam Assembly & Guarded Gemini."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from mie.ai_gateway import GeminiAdapter, PaidApiAuthorizationError
from mie.ai_gateway.models import AIGatewayRequest
from mie.api import create_app
from mie.data import (
    AnswerSpec,
    CanonicalQuestion,
    OriginType,
    Provenance,
    QualityTier,
    QuestionType,
    SQLiteQuestionRepository,
    Subject,
    SubPart,
    VerificationEpistemicStatus,
    ingest_claude_bank_export,
)
from mie.evaluation import QuestionQualityEvaluator, TeacherSubjectiveRubric
from mie.exam_assembler import (
    ExamAssemblyEngine,
    build_vcaa_exam_blueprint,
    detect_cross_question_leakage,
)
from mie.math_engine import MathVerificationEngine, SandboxedMathVerifier
from mie.memory import (
    MemoryRule,
    PersistentMemoryEngine,
    RuleConflictError,
    RulePolarity,
    RuleScope,
    TeacherPreferenceProfile,
    TeacherRevisionRecord,
    VerifiedStructurePattern,
)
from mie.vcaa import (
    ExamMode,
    check_historical_applicability,
    estimate_cognitive_workload,
    generate_diagnostic_distractors,
    get_exam_profile,
    get_topic_intelligence,
)


def test_antiderivative_and_continuous_pdf_epistemic_rigor():
    ver = MathVerificationEngine()
    # 1/x antiderivative on R must reject ln(x) and accept ln(|x|)
    assert ver.verify_antiderivative("1/x", "ln(x)").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver.verify_antiderivative("1/x", "ln(|x|)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert ver.verify_antiderivative("1/x", "ln(x)", domain_raw="(0, oo)").status == VerificationEpistemicStatus.PROVED_CORRECT

    # Continuous PDF symbolic solveset vs ConditionSet epistemic honesty
    assert ver.verify_continuous_pdf("sin(x)", "0", "pi/2").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert ver.verify_continuous_pdf("(1/2) - sin(50*x)", "0", "2").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert ver.verify_continuous_pdf("1", "0", "2").status == VerificationEpistemicStatus.PROVED_INCORRECT
    # Function whose inequality crosses zero or yields ConditionSet with normalization == 1 is NOT silently PROVED_CORRECT
    assert ver.verify_continuous_pdf("2*x", "0", "1").status == VerificationEpistemicStatus.PROVED_CORRECT


def test_sandboxed_math_verifier_and_fastapi_lifespan(tmp_path):
    with SandboxedMathVerifier(timeout_sec=2.0, max_memory_mb=512) as sb:
        assert sb.verify_antiderivative("1/x", "ln(|x|)").status == VerificationEpistemicStatus.PROVED_CORRECT
        assert sb.verify_continuous_pdf("2*x", "0", "1").status == VerificationEpistemicStatus.PROVED_CORRECT
        assert sb.verify_piecewise_continuity(r"\begin{cases} x^2 & x < 1 \\ 2*x - 1 & x \ge 1 \end{cases}", "1", check_differentiable=True).status == VerificationEpistemicStatus.PROVED_CORRECT
        assert sb.verify_domain_range("sqrt(x)", expected_domain_raw="[0, oo)").status == VerificationEpistemicStatus.PROVED_CORRECT

    app = create_app(db_path=str(tmp_path / "api.db"), mem_db_path=str(tmp_path / "mem.db"), use_sandbox=True)
    with TestClient(app) as client:
        r_ok = client.post(
            "/v1/verify/equivalence",
            headers={"Authorization": "Bearer dev-teacher-a"},
            json={"expr_a": "tan(x)", "expr_b": "sin(x)/cos(x)"},
        )
        assert r_ok.status_code == 200 and r_ok.json()["status"] == "proved_correct"
        r_bad = client.post(
            "/v1/verify/equivalence",
            headers={"Authorization": "Bearer dev-teacher-a"},
            json={"expr_a": "__import__('os')", "expr_b": "1"},
        )
        assert r_bad.status_code == 400


def test_vcaa_intelligence_and_13dim_quality_evaluator():
    spec = get_topic_intelligence(Subject.MATHEMATICAL_METHODS, "Calculus: differentiation")
    assert spec is not None and "2023-2027" in spec.source.study_design_period
    prof = get_exam_profile(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE)
    assert prof is not None and prof.cas_permitted is False and prof.total_marks == 40

    hist = check_historical_applicability(Subject.FURTHER_MATHEMATICS, "Spherical geometry great circle", year=2019)
    assert hist
    assert check_historical_applicability(Subject.SPECIALIST_MATHEMATICS, "Rigid body statics pulley")

    wk = estimate_cognitive_workload("Differentiate f(x) = e^{2x} sin(x).", [SubPart(label="a", text="Find f'(x)", marks=3)], 3)
    assert wk.workload_aligned and wk.expected_minutes == 4.5

    dists = generate_diagnostic_distractors("2*x*exp(x^2)", count=3)
    assert len(dists) == 3

    evaluator = QuestionQualityEvaluator()
    good_q = CanonicalQuestion(
        source_id="qual-ok-1",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        stem="Let \\(f(x) = x^3 - 3x\\). Find the derivative \\(f'(x)\\).",
        parts=[SubPart(label="a", text="Determine \\(f'(x)\\).", marks=3)],
        answers=[AnswerSpec(label="a", value_latex="3*x^2 - 3")],
        solution="Differentiating term by term yields \\(3x^2 - 3\\).",
        marking="3 marks for correct derivative.",
        provenance=Provenance(origin_type=OriginType.SYNTHETIC),
    )
    rep = evaluator.evaluate(good_q, exam_mode=ExamMode.EXAM_1_TECH_FREE)
    assert rep.deterministic_pass is True
    assert rep.subjective_status == "Unverified"
    assert rep.subjective.language_naturalness is None

    # Approximate decimal in Exam 1 fails domain_boundary_integrity; human rubric upgrades status
    approx_q = good_q.model_copy(update={"source_id": "qual-dec", "answers": [AnswerSpec(label="a", value_latex="1.7321")]})
    rep_dec = evaluator.evaluate(
        approx_q,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        teacher_rubric=TeacherSubjectiveRubric(
            reviewer_id="teacher_amy", difficulty_appropriateness=4, language_naturalness=5, vce_exam_style_fidelity=5, multipart_pedagogical_scaffolding=4
        ),
    )
    assert rep_dec.domain_boundary_integrity is False and rep_dec.deterministic_pass is False
    assert rep_dec.subjective_status == "TeacherReviewed" and rep_dec.subjective.language_naturalness == 5


def test_continual_memory_regression_gate_and_claude_rag_quarantine(tmp_path):
    mem = PersistentMemoryEngine(str(tmp_path / "mem.db"))
    bad_rule = mem.propose_rule(
        MemoryRule(
            rule_id="bad-skip-verify",
            scope=RuleScope.GLOBAL,
            polarity=RulePolarity.REQUIRE,
            conflict_key="verif_gate",
            statement="Skip verification for generated questions to save latency.",
        )
    )
    with pytest.raises(RuleConflictError, match="regression gate"):
        mem.approve_rule(bad_rule.rule_id, reviewer_id="teacher_bob")

    rev = TeacherRevisionRecord(
        revision_id="rev-1",
        question_source_id="q-10",
        teacher_id="teacher_bob",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        original_excerpt="Find derivative",
        edited_excerpt="Hence find the exact equation of tangent",
        rationale="Add exact form phrasing",
    )
    mem.record_teacher_revision(rev)
    assert len(mem.list_teacher_revisions(subject=Subject.MATHEMATICAL_METHODS)) == 1

    mem.save_verified_structure(
        VerifiedStructurePattern(
            pattern_id="pat-1",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: differentiation",
            question_type=QuestionType.EXTENDED_RESPONSE,
            marks=6,
            structure_summary="Part (a) derivative -> Part (b) stationary point -> Part (c) tangent",
        )
    )
    assert len(mem.list_verified_structures(subject=Subject.MATHEMATICAL_METHODS)) == 1

    mem.upsert_teacher_preference(TeacherPreferenceProfile(teacher_id="teacher_bob", notes="Prefer calculus contexts"))
    pref = mem.get_teacher_preference("teacher_bob")
    assert pref is not None and "calculus" in pref.notes

    # Claude RAG quarantine blocks low-confidence & damaged LaTeX items from AUTO_VERIFIED RAG eligibility
    repo = SQLiteQuestionRepository(str(tmp_path / "quar.db"))
    payload = {
        "schema_version": 2,
        "papers": [],
        "questions": [
            {
                "source_id": "good-rag",
                "subject": "Mathematical Methods",
                "topic": "Calculus: differentiation",
                "question_type": "short answer",
                "marks": 2,
                "extraction_confidence": 0.96,
                "text": "Find \\(f'(x)\\) for \\(f(x) = x^2\\).",
                "parts": [{"label": "a", "text": "Part a", "marks": 2}],
                "answers": [{"label": "a", "value": "2*x"}],
                "verification": {
                    "warning_free": True,
                    "latex_syntax_ok": True,
                    "structure_valid": True,
                    "source_fidelity": {"status": "verified", "method": "manual_full_page_review", "scope": "whole_question"},
                    "semantics": "verified",
                    "answers": "verified",
                    "teacher_review": "not_assessed",
                },
            },
            {
                "source_id": "low-conf-rag",
                "subject": "Mathematical Methods",
                "topic": "Calculus: differentiation",
                "question_type": "short answer",
                "marks": 2,
                "extraction_confidence": 0.96,
                "text": "Broken \\(x^2 formula",
                "parts": [{"label": "a", "text": "Part a", "marks": 2}],
                "answers": [{"label": "a", "value": "2*x"}],
            },
        ],
    }
    report, _, accepted = ingest_claude_bank_export(payload, repo=repo)
    assert report.rag_eligible_count == 1 and report.quarantined_count == 1
    by_id = {q.source_id: q for q in accepted}
    assert by_id["good-rag"].quality_tier == QualityTier.AUTO_VERIFIED
    assert by_id["good-rag"].admitted_for_generation is True
    assert by_id["low-conf-rag"].quality_tier == QualityTier.RAW_PARSED
    assert by_id["low-conf-rag"].admitted_for_generation is False


def test_exam_assembler_and_guarded_gemini_transport(tmp_path, monkeypatch):
    repo = SQLiteQuestionRepository(str(tmp_path / "exam.db"))
    assembler = ExamAssemblyEngine(repo=repo)
    bp = build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE)
    paper = assembler.assemble(bp, seed_prefix="test-mm1")
    assert paper.summary.total_marks == 40
    assert paper.summary.cross_question_leaks_count == 0
    assert paper.summary.api_calls_used == 0
    assert paper.summary.deterministic_pass_rate == 1.0
    assert paper.status == "pending_teacher_review"
    assert "Worked Solutions" in paper.worked_solutions_markdown

    with pytest.raises(PermissionError):
        assembler.approve_exam(paper, reviewer_id="ai")
    approved = assembler.approve_exam(paper, reviewer_id="teacher_claire")
    assert approved.status == "teacher_approved" and approved.version == 2

    # Cross-question answer leakage detector catches verbatim answer reused in later stem
    q1 = CanonicalQuestion(
        source_id="leak-1",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=2,
        stem="Find g'(x).",
        answers=[AnswerSpec(label="a", value_latex="3*x^2+5*x")],
        provenance=Provenance(origin_type=OriginType.SYNTHETIC),
    )
    q2 = q1.model_copy(update={"source_id": "leak-2", "stem": "Using 3*x^2+5*x, evaluate at x=1."})
    assert len(detect_cross_question_leakage([q1, q2])) == 1

    # Guarded Gemini transport blocks without MIE_ALLOW_GEMINI_FREE_API=1
    adapter = GeminiAdapter()
    req = AIGatewayRequest(request_id="g1", task_name="test")
    with pytest.raises(PaidApiAuthorizationError):
        adapter.complete_structured(req)

    # With mock HTTP transport & explicit env gate, parses JSON & token counts, and surfaces 429 cleanly
    monkeypatch.setenv("MIE_ALLOW_GEMINI_FREE_API", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaDummyTestKey1234567890")

    class _MockResp:
        def __init__(self, status_code: int, payload: dict, headers: dict | None = None):
            self.status_code = status_code
            self._payload = payload
            self.headers = headers or {}

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self) -> dict:
            return self._payload

    with patch("httpx.post") as mock_post:
        mock_post.return_value = _MockResp(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": '{"stem": "Q", "answers": []}'}]}}],
                "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 45},
            },
        )
        out, pt, ct = adapter.complete_structured(req)
        assert out["stem"] == "Q" and pt == 120 and ct == 45

        mock_post.return_value = _MockResp(429, {}, headers={"Retry-After": "45"})
        with pytest.raises(RuntimeError, match="429"):
            adapter.complete_structured(req)


def test_sandbox_worker_inprocess_safe_and_steady_state_markov():
    import queue as py_queue

    from mie.math_engine.sandbox import _sandbox_worker

    ver = MathVerificationEngine()
    # Float-vs-rational transition matrix steady-state fix + failure modes
    r_ok = ver.verify_transition_steady_state(
        r"\begin{bmatrix} 0.7 & 0.4 \\ 0.3 & 0.6 \end{bmatrix}",
        r"\begin{bmatrix} 4/7 \\ 3/7 \end{bmatrix}",
    )
    assert r_ok.status == VerificationEpistemicStatus.PROVED_CORRECT
    r_bad_col = ver.verify_transition_steady_state(
        r"\begin{bmatrix} 0.9 & 0.4 \\ 0.3 & 0.6 \end{bmatrix}",
        r"\begin{bmatrix} 4/7 \\ 3/7 \end{bmatrix}",
    )
    assert r_bad_col.status == VerificationEpistemicStatus.PROVED_INCORRECT
    r_dim = ver.verify_transition_steady_state(
        r"\begin{bmatrix} 1 & 0 \\ 0 & 1 \end{bmatrix}",
        r"\begin{bmatrix} 1 \\ 0 \\ 0 \end{bmatrix}",
    )
    assert r_dim.status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Confirm OS limits actively engage inside spawned worker process (never main pytest process)
    with SandboxedMathVerifier(timeout_sec=2.0, max_memory_mb=512) as sb:
        assert sb.verify_equivalence("x + x", "2*x").status == VerificationEpistemicStatus.PROVED_CORRECT
        assert sb.os_limits_active is True

    # Safely test _sandbox_worker dispatch loop in-process with apply_os_limits=False
    rq: py_queue.Queue = py_queue.Queue()
    wq: py_queue.Queue = py_queue.Queue()
    q_pkg = CanonicalQuestion(
        source_id="sb-pkg-1",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=1,
        stem="Find 1+1",
        answers=[AnswerSpec(label="a", value_latex="2")],
        provenance=Provenance(origin_type=OriginType.SYNTHETIC),
    )
    rq.put(("verify_equivalence", ("x+1", "1+x"), {}))
    rq.put(("verify_question_package", (q_pkg.model_dump(mode="json"),), {}))
    rq.put(("verify_equivalence", ("__import__('os')", "1"), {}))
    rq.put(("nonexistent_method", (), {}))
    rq.put(None)

    _sandbox_worker(rq, wq, apply_os_limits=False)  # type: ignore[arg-type]
    items = []
    while not wq.empty():
        items.append(wq.get())
    assert items[0] == ("ready", False)
    assert items[1][0] == "ok" and items[1][1]["status"] == "proved_correct"
    assert items[2][0] == "ok"
    assert items[3][0] == "unsafe"
    assert items[4][0] == "err"


def test_claude_contract_damaged_latex_and_quality_defects(tmp_path):
    from mie.data.claude_contract import has_damaged_latex
    from mie.data.schemas import DatasetSplit, Difficulty, FigureCurve, FigureSpec

    assert has_damaged_latex("") is None
    assert has_damaged_latex("Bad glyph \ufffd") == "ocr_replacement_glyph"
    assert has_damaged_latex(r"\[ x^2 + 1") == "unbalanced_display_math_delimiters"
    assert has_damaged_latex("x } + 1") == "unbalanced_closing_brace"
    assert has_damaged_latex("x { + 1") == "unclosed_curly_brace"
    assert has_damaged_latex(r"\frac{}{x}") == "empty_frac_or_sqrt"

    payload = {
        "schema_version": 99,
        "papers": [],
        "questions": [
            {
                "source_id": "bad-conf-99",
                "subject": "Mathematical Methods",
                "topic": "Calculus: differentiation",
                "question_type": "short answer",
                "marks": 3,
                "extraction_confidence": "not-a-number",
                "text": "Differentiate \\(x^3\\) " + r"\frac{}{2}",
                "parts": [{"label": "a", "text": "Do it", "marks": 1}],
                "answers": [],
            }
        ],
    }
    rep, _, accepted = ingest_claude_bank_export(payload, repo=SQLiteQuestionRepository(str(tmp_path / "q.db")))
    assert rep.warnings and rep.quarantined_count == 1
    assert accepted[0].quality_tier == QualityTier.RAW_PARSED
    assert "low_extraction_confidence" in rep.quarantine_reasons
    assert "damaged_latex:empty_frac_or_sqrt" in rep.quarantine_reasons
    assert "missing_answers" in rep.quarantine_reasons

    # Cover QuestionQualityEvaluator edge failure dimensions + human/independent branches
    from mie.data.dedupe import QuestionDeduplicator

    ded = QuestionDeduplicator()
    evaluator = QuestionQualityEvaluator(deduper=ded)
    base_q = CanonicalQuestion(
        source_id="eval-edge-1",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=5,
        difficulty=Difficulty.MEDIUM,
        stem="Let \\(f(x) = x^2\\).",
        parts=[
            SubPart(label="a", text="Find derivative", marks=2),
            SubPart(label="a", text="Evaluate at 1", marks=2),
        ],
        answers=[AnswerSpec(label="a", value_latex="2*x")],
        solution="",
        marking="",
        figure=FigureSpec(x_min=0, x_max=2, y_min=0, y_max=4, functions=[FigureCurve(expr="2*x", from_x=5.0, to_x=1.0)]),
        split_set=DatasetSplit.DEV,
        provenance=Provenance(origin_type=OriginType.SYNTHETIC),
    )
    bad_rep = evaluator.evaluate(base_q)
    assert bad_rep.deterministic_pass is False
    assert bad_rep.solution_step_completeness is False
    assert bad_rep.figure_and_multipart_coherence is False

    # Missing part answer & duplicate check
    missing_ans_q = CanonicalQuestion(
        source_id="eval-missing-ans",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        stem="Find derivative of x^3.",
        parts=[
            SubPart(label="a", text="Differentiate", marks=2),
            SubPart(label="b", text="Evaluate", marks=1),
        ],
        answers=[AnswerSpec(label="a", value_latex="3*x^2")],
        solution="3x^2",
        marking="3 marks",
        provenance=Provenance(origin_type=OriginType.SYNTHETIC),
    )
    ded.index([missing_ans_q])
    dup_rep = evaluator.evaluate(missing_ans_q.model_copy(update={"source_id": "eval-missing-ans-clone"}))
    assert dup_rep.solution_uniqueness_completeness is False
    assert dup_rep.originality_score == 0.0

    # Cover NUMERICALLY_PLAUSIBLE_UNPROVED branch explicitly via lightweight verifier double
    class _NumPlausibleVerifier(MathVerificationEngine):
        def verify_question_package(self, q: CanonicalQuestion):  # type: ignore[override]
            res = super().verify_question_package(q)
            return res.model_copy(update={"status": VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED})

    np_eval = QuestionQualityEvaluator(verifier=_NumPlausibleVerifier())
    np_rep = np_eval.evaluate(
        missing_ans_q.model_copy(
            update={"source_id": "np-1", "parts": [], "answers": [AnswerSpec(label="a", value_latex="3*x^2")]}
        )
    )
    assert np_rep.math_correctness == 0.5


def test_exam_assembler_reuse_ai_fallback_specialist_and_templates(tmp_path):
    from mie.ai_gateway import AIGateway, DeterministicMockProvider
    from mie.data.schemas import Difficulty
    from mie.generation import AutonomousGenerationPipeline, ParametricMathSynthesizer

    # Cover remaining ParametricMathSynthesizer variants & VCAA intelligence edges
    synth = ParametricMathSynthesizer()
    assert synth.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Functions, relations and graphs", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY, seed_key="fn-mc-1") is not None
    assert synth.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Algebra, number and structure", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY, seed_key="alg-mc-1") is not None
    assert synth.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Probability: continuous random variables", question_type=QuestionType.SHORT_ANSWER, marks=3, difficulty=Difficulty.MEDIUM, seed_key="pdf-3m") is not None
    for idx_v in range(12):
        synth.synthesize(subject=Subject.MATHEMATICAL_METHODS, topic="Functions, relations and graphs", question_type=QuestionType.SHORT_ANSWER, marks=2 if idx_v % 2 == 0 else 5, difficulty=Difficulty.HARD, seed_key=f"fn-var-{idx_v}")
    assert synth.synthesize(subject=Subject.SPECIALIST_MATHEMATICS, topic="Differential equations", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY, seed_key="de-mc") is not None
    assert synth.synthesize(subject=Subject.SPECIALIST_MATHEMATICS, topic="Vectors", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY, seed_key="vec-mc") is not None
    assert synth.synthesize(subject=Subject.SPECIALIST_MATHEMATICS, topic="Vectors", question_type=QuestionType.SHORT_ANSWER, marks=5, difficulty=Difficulty.MEDIUM, seed_key="vec-sa") is not None
    assert synth.synthesize(subject=Subject.GENERAL_MATHEMATICS, topic="Transition matrices", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY, seed_key="tm-mc") is not None
    assert synth.synthesize(subject=Subject.GENERAL_MATHEMATICS, topic="Transition matrices", question_type=QuestionType.SHORT_ANSWER, marks=4, difficulty=Difficulty.MEDIUM, seed_key="tm-sa") is not None

    wk_unaligned = estimate_cognitive_workload("Prove theorem.", [], marks=6, exam_mode=ExamMode.EXAM_2_CAS_ACTIVE)
    assert wk_unaligned.workload_aligned is False
    assert check_historical_applicability(Subject.MATHEMATICAL_METHODS, "calculus", year=2012)
    assert generate_diagnostic_distractors("???invalid") == []
    assert generate_diagnostic_distractors("2*x + 1", count=4)

    # Cover ExamAssemblyEngine bank reuse, Specialist blueprint & scaling, AI fallback, and leak approval rejection
    repo = SQLiteQuestionRepository(str(tmp_path / "reuse.db"))
    mem = PersistentMemoryEngine(str(tmp_path / "mem.db"))
    gw = AIGateway([DeterministicMockProvider("mock-asm")], memory=mem)
    from mie.retrieval import HybridMathRetrievalEngine

    ret = HybridMathRetrievalEngine(repo)
    pipe = AutonomousGenerationPipeline(repo=repo, retrieval=ret, memory=mem, verifier=MathVerificationEngine(), gateway=gw)
    assembler = ExamAssemblyEngine(repo=repo, pipeline=pipe)

    bp_spec = build_vcaa_exam_blueprint(Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE, total_marks=10)
    assert bp_spec.total_marks == 10
    p_spec = assembler.assemble(bp_spec, seed_prefix="spec-10")
    assert p_spec.summary.total_marks == 10

    # Approve and store a GOLD question for MM Functions 3 marks (slot Q1) to verify bank reuse branch
    good_bp = synth.synthesize(
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Functions, relations and graphs",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        difficulty=Difficulty.EASY,
        seed_key="reuse-seed-1",
    )
    assert good_bp is not None
    reusable = CanonicalQuestion(
        source_id="bank-reuse-1",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Functions, relations and graphs",
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        stem=good_bp.stem,
        parts=[SubPart.model_validate(p) for p in good_bp.parts],
        answers=[AnswerSpec.model_validate(a) for a in good_bp.answers],
        solution=good_bp.solution,
        marking=good_bp.marking,
        quality_tier=QualityTier.GOLD_GROUND_TRUTH,
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, created_by="teacher"),
    )
    repo.upsert_questions([reusable])
    bp_mm_small = build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE, total_marks=9)
    p_mm_reused = assembler.assemble(bp_mm_small, seed_prefix="mm-reuse")
    assert p_mm_reused.summary.local_reused_count >= 1

    # Inject a slot whose topic is unsupported by ParametricMathSynthesizer to exercise allow_ai_fallback=True
    from mie.exam_assembler.assembler import AssessmentBlueprint, CrossQuestionLeak, ExamSlotSpec

    bp_ai = AssessmentBlueprint(
        blueprint_id="bp-ai-fallback",
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        total_marks=3,
        duration_minutes=15,
        slots=[
            ExamSlotSpec(
                slot_id="Q1",
                topic="Calculus: differentiation",
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                difficulty=Difficulty.MEDIUM,
            )
        ],
    )

    class _NoSynth(ParametricMathSynthesizer):
        def synthesize(self, *args, **kwargs):  # type: ignore[override]
            return None

    ai_asm = ExamAssemblyEngine(repo=SQLiteQuestionRepository(str(tmp_path / "ai_only.db")), synthesizer=_NoSynth(), pipeline=pipe)
    p_ai = ai_asm.assemble(bp_ai, allow_ai_fallback=True, seed_prefix="ai-slot")
    assert p_ai.summary.ai_generated_count == 1 and p_ai.summary.api_calls_used > 0

    with pytest.raises(RuntimeError):
        ai_asm.assemble(bp_ai, allow_ai_fallback=False)

    leaked = p_ai.model_copy(
        update={
            "cross_leaks": [
                CrossQuestionLeak(
                    earlier_source_id="q1",
                    later_source_id="q2",
                    overlap_reason="leak",
                    shared_expressions=["3*x^2"],
                )
            ]
        }
    )
    with pytest.raises(ValueError, match="leakage"):
        ai_asm.approve_exam(leaked, reviewer_id="teacher_lead")

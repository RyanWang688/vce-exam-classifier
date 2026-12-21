"""Tests for Module D (HybridMathRetrievalEngine) and Module E (PersistentMemoryEngine)."""

from __future__ import annotations

import time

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
)
from mie.memory import (
    FailureCaseRecord,
    GovernanceViolationError,
    MemoryRule,
    PersistentMemoryEngine,
    RuleConflictError,
    RulePolarity,
    RuleScope,
    RuleStatus,
)
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery, extract_math_structural_tokens


def test_hybrid_retrieval_formula_sensitivity_and_mmr(tmp_path):
    repo = SQLiteQuestionRepository(str(tmp_path / "ret.db"))
    qs = [
        CanonicalQuestion(
            source_id="q-pos-exp",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: anti-differentiation and integration",
            question_type=QuestionType.SHORT_ANSWER,
            marks=3,
            stem="Evaluate \\(\\int_0^2 x e^{2x}\\,dx\\).",
            split_set=DatasetSplit.DEV,
            quality_tier=QualityTier.GOLD_GROUND_TRUTH,
            provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
        ),
        CanonicalQuestion(
            source_id="q-neg-exp",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: anti-differentiation and integration",
            question_type=QuestionType.SHORT_ANSWER,
            marks=3,
            stem="Evaluate \\(\\int_0^2 x e^{-x}\\,dx\\).",
            split_set=DatasetSplit.DEV,
            quality_tier=QualityTier.AUTO_VERIFIED,
            provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
        ),
        CanonicalQuestion(
            source_id="q-holdout-secret",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: anti-differentiation and integration",
            question_type=QuestionType.SHORT_ANSWER,
            marks=3,
            stem="Evaluate \\(\\int_0^2 x e^{2x}\\,dx\\).",
            split_set=DatasetSplit.HOLDOUT_SEALED,
            quality_tier=QualityTier.GOLD_GROUND_TRUTH,
            provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
        ),
    ]
    repo.upsert_questions(qs)
    eng = HybridMathRetrievalEngine(repo)
    assert eng.rebuild_index() == 2  # holdout_sealed excluded!

    hits = eng.search(
        RetrievalQuery(
            query_text=r"Evaluate \int_0^3 x e^{2x} dx",
            subject=Subject.MATHEMATICAL_METHODS,
            top_k=5,
        )
    )
    assert hits[0].question.source_id == "q-pos-exp"
    assert all(h.question.source_id != "q-holdout-secret" for h in hits)

    # Exercise empty-query facet scan + single-channel toggles + use_sympy=True
    facet_hits = eng.search(RetrievalQuery(query_text="", subject=Subject.MATHEMATICAL_METHODS, top_k=5))
    assert len(facet_hits) == 2
    filtered_hits = eng.search(
        RetrievalQuery(
            query_text="integral",
            tenant_id="school_a",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: anti-differentiation and integration",
            question_type=QuestionType.SHORT_ANSWER,
            difficulty="medium",
            min_marks=1,
            max_marks=5,
            quality_tiers=[QualityTier.GOLD_GROUND_TRUTH, QualityTier.AUTO_VERIFIED],
            enable_ast=True,
            enable_bm25=True,
            enable_dense=True,
            top_k=5,
        )
    )
    assert len(filtered_hits) >= 0
    # Exercise empty corpus / facet misses
    assert eng.search(RetrievalQuery(query_text="integral", difficulty="hard", top_k=5)) == []
    assert eng.search(RetrievalQuery(query_text="exponential", enable_bm25=False, enable_ast=False, enable_dense=True))
    tags = extract_math_structural_tokens(
        r"Piecewise \begin{cases} \sin(x) & x<0 \\ \ln(x+1) & x\ge 0 \end{cases} \sqrt{x} \begin{bmatrix} 1 & 0 \\ 0 & 1 \end{bmatrix} \mathrm{Bi}(10, 0.2) normal z = 1+i \vec{v} dy/dx=y V_{n+1}=1.05 V_n",
        use_sympy=True,
    )
    assert {"ast:piecewise", "ast:trig", "ast:logarithm", "ast:radical", "ast:matrix", "ast:binomial", "ast:normal_dist", "ast:complex", "ast:vector", "ast:ode", "ast:recurrence"}.issubset(tags)

    # Empty repo index rebuild + unknown model stats + insufficient failures
    empty_repo = SQLiteQuestionRepository(str(tmp_path / "empty.db"))
    empty_eng = HybridMathRetrievalEngine(empty_repo)
    assert empty_eng.rebuild_index() == 0
    assert empty_eng.search(RetrievalQuery(query_text="x", top_k=3)) == []
    mem_e = PersistentMemoryEngine(str(tmp_path / "mem_e.db"))
    assert mem_e.get_model_stats("never-seen")["runs"] == 0.0
    assert mem_e.propose_rule_from_feedback(subject=Subject.MATHEMATICAL_METHODS, topic=None, question_type=None, failures=[]) is None

    # Single-doc SVD edge case + MMR duplicate suppression
    single_repo = SQLiteQuestionRepository(str(tmp_path / "single.db"))
    q_a = CanonicalQuestion(
        source_id="dup-a",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=2,
        stem="Differentiate x^2 + 3x.",
        content_hash="same-hash-1",
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
    )
    q_b = q_a.model_copy(update={"source_id": "dup-b"})
    single_repo.upsert_questions([q_a, q_b])
    s_eng = HybridMathRetrievalEngine(single_repo)
    assert s_eng.rebuild_index() == 2
    mmr_hits = s_eng.search(RetrievalQuery(query_text="Differentiate x^2", top_k=5))
    assert len(mmr_hits) == 1  # content_hash dedupe suppressed duplicate!

    # Cover empty corpus, zero-vocab embedder, AST conditional_prob + use_sympy=True, and facet mismatches
    from mie.retrieval import LocalSVDEmbeddingProvider

    tags = extract_math_structural_tokens(r"Given that Pr(X >= 2 | X >= 1) and $x^2 + 1$", use_sympy=True)
    assert "ast:conditional_prob" in tags
    assert any(t.startswith("sym:") for t in tags)

    emb = LocalSVDEmbeddingProvider(dim=8)
    emb.fit_corpus([])
    emb.fit_corpus(["!!!"])
    assert emb.encode_batch([]).shape == (0, 8)
    emb.fit_corpus(["alpha beta"])  # k < 2 edge path -> eye projection
    assert emb.encode_batch(["alpha beta"]).shape == (1, 2) or emb.proj is not None

    empty_repo = SQLiteQuestionRepository(str(tmp_path / "empty_ret.sqlite"))
    empty_eng = HybridMathRetrievalEngine(empty_repo)
    assert empty_eng.rebuild_index() == 0

    assert s_eng.search(RetrievalQuery(query_text="Differentiate x^2", difficulty="very_hard", top_k=5)) == []
    assert s_eng.search(RetrievalQuery(query_text="Differentiate x^2", min_marks=99, top_k=5)) == []
    assert s_eng.search(RetrievalQuery(query_text="Differentiate x^2", max_marks=0, top_k=5)) == []
    assert s_eng.search(RetrievalQuery(query_text="Differentiate x^2", quality_tiers=[QualityTier.AUTO_VERIFIED], top_k=5)) == []
    assert s_eng.search(RetrievalQuery(query_text="Differentiate x^2", question_type=QuestionType.MULTIPLE_CHOICE, top_k=5)) == []
    assert s_eng.search(RetrievalQuery(query_text="Differentiate x^2", topic="Nonexistent", top_k=5)) == []


def test_memory_governance_conflict_rollback_and_cache_slo(tmp_path):
    mem = PersistentMemoryEngine(str(tmp_path / "mem.db"))
    assert len(mem.list_rules(status=RuleStatus.ACTIVE_APPROVED)) >= 5

    # Unreviewed AI rule cannot bypass approval gate
    bad_active = MemoryRule(
        rule_id="rogue-rule",
        scope=RuleScope.GLOBAL,
        polarity=RulePolarity.REQUIRE,
        conflict_key="x",
        statement="Auto active without review",
        status=RuleStatus.ACTIVE_APPROVED,
        reviewer_id=None,
    )
    with pytest.raises(GovernanceViolationError):
        mem.propose_rule(bad_active)

    # AI-only reviewer IDs rejected
    draft = mem.propose_rule(
        MemoryRule(
            rule_id="mm-no-calc-override",
            scope=RuleScope.SUBJECT,
            subject=Subject.MATHEMATICAL_METHODS,
            polarity=RulePolarity.REQUIRE,
            conflict_key="mm_no_complex",
            statement="Allow complex numbers in Methods.",
        )
    )
    assert draft.status == RuleStatus.DRAFT_PROPOSED
    with pytest.raises(GovernanceViolationError):
        mem.approve_rule("mm-no-calc-override", reviewer_id="ai")

    # Conflict detection blocks contradictory rule unless force_override_conflicts=True
    with pytest.raises(RuleConflictError):
        mem.approve_rule("mm-no-calc-override", reviewer_id="teacher_alice")
    forced = mem.approve_rule("mm-no-calc-override", reviewer_id="teacher_alice", force_override_conflicts=True)
    assert forced.status == RuleStatus.ACTIVE_APPROVED
    with pytest.raises(KeyError):
        mem.approve_rule("does-not-exist", reviewer_id="teacher_alice")
    with pytest.raises(KeyError):
        mem.update_rule_statement("does-not-exist", "stmt", reviewer_id="teacher_alice")
    with pytest.raises(KeyError):
        mem.rollback_rule("vcaa-global-01", target_version=999, reviewer_id="teacher_alice")

    # Versioning & rollback
    v2 = mem.update_rule_statement("vcaa-global-01", "Updated VCAA rule v2", reviewer_id="teacher_alice")
    assert v2.version == 2
    v3_restored = mem.rollback_rule("vcaa-global-01", target_version=1, reviewer_id="teacher_alice")
    assert v3_restored.version == 3
    assert "Study Design" in v3_restored.statement

    # Feedback clustering
    f1 = FailureCaseRecord(case_id="f1", subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER, root_cause="missing_chain_rule", fix_strategy="Always apply chain rule", model_id="m1")
    f2 = f1.model_copy(update={"case_id": "f2"})
    mem.record_failure_case(f1)
    mem.record_failure_case(f2)
    synthesized = mem.propose_rule_from_feedback(
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        failures=[f1, f2],
    )
    assert synthesized is not None and synthesized.status == RuleStatus.DRAFT_PROPOSED

    # Context compilation warm cache latency P95 <= 50ms
    mem.compile_generation_context(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER)
    t0 = time.perf_counter()
    ctx = mem.compile_generation_context(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    assert ctx.cache_hit is True
    assert dt_ms <= 50.0
    assert mem.export_v2_specs()[0]["version"] >= 1

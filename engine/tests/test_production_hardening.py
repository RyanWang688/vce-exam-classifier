"""Production Hardening Tests: Adversarial Math, Sandbox, Concurrency, Scheduler, Cache, Retry, External Audit & Claude Handoff."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from mie.ai_gateway import (
    AIGateway,
    AIGatewayRequest,
    CachePolicy,
    DeterministicMockProvider,
    FailureCategory,
    LocalFirstViolationError,
    PersistentRequestCache,
    ProviderKind,
    QuotaAwareScheduler,
    QuotaExhaustedError,
    QuotaPausedError,
    QuotaPolicy,
    RequestFingerprint,
    TaskPriority,
    attempt_local_repair,
    build_provider_benchmark_profiles,
    build_targeted_repair_prompt,
    classify_failure,
)
from mie.data import (
    AnswerSpec,
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    MigrationRunner,
    OriginType,
    Provenance,
    QuestionType,
    SQLiteQuestionRepository,
    Subject,
    SubPart,
    VerificationEpistemicStatus,
    ingest_claude_bank_export,
)
from mie.data.storage import CORE_MIGRATIONS
from mie.generation import AutonomousGenerationPipeline, GenerationRequest
from mie.math_engine import (
    MathVerificationEngine,
    SandboxedMathVerifier,
    UnsafeMathInputError,
    parse_math_expression,
)
from mie.memory import PersistentMemoryEngine
from mie.retrieval import HybridMathRetrievalEngine


def test_adversarial_math_inputs_and_complexity_bounds():
    bad_inputs = [
        "__import__('os').system('echo x')",
        "x.__class__.__mro__",
        "eval('2+2')",
        "exec('x=1')",
        "open('secret.txt')",
        "(lambda z: z)(x)",
        "x; import os",
        "x # comment",
        "9**9**9",
        "x**500",
        "2**500",
        "factorial(500)",
        "sin(sin(sin(sin(sin(sin(sin(sin(sin(x)))))))))",
        " + ".join(["x"] * 260),  # > MAX_AST_NODES
        r"\def\evil{1}",
    ]
    for raw in bad_inputs:
        with pytest.raises(UnsafeMathInputError):
            parse_math_expression(raw)

    # Direct AST complexity validator coverage (keywords, subscripts, unknown calls, negative powers)
    from mie.math_engine.latex_parser import _validate_ast_and_complexity

    assert parse_math_expression("x^(-2)").parse_ok
    with pytest.raises(UnsafeMathInputError):
        _validate_ast_and_complexity("sin(x, evaluate=False)")
    with pytest.raises(UnsafeMathInputError):
        _validate_ast_and_complexity("foo(x)")
    with pytest.raises(UnsafeMathInputError):
        _validate_ast_and_complexity("x[0]")
    with pytest.raises(ValueError):
        _validate_ast_and_complexity("x +* 1")


def test_sandbox_verifier_isolation_and_timeout_recovery():
    with SandboxedMathVerifier(timeout_sec=2.0) as sb:
        r_ok = sb.verify_equivalence("tan(x)", "sin(x)/cos(x)")
        assert r_ok.status == VerificationEpistemicStatus.PROVED_CORRECT
        assert r_ok.latency_ms < 1000.0

        r_bad = sb.verify_equivalence(r"\ln(x^2)", r"2\ln(x)")
        assert r_bad.status == VerificationEpistemicStatus.PROVED_INCORRECT

        # Force deterministic timeout -> worker recycled cleanly, next call still succeeds
        r_to = sb.verify_equivalence("x^2 + 2*x + 1", "(x+1)^2", timeout_sec=0.00001)
        assert r_to.status == VerificationEpistemicStatus.UNVERIFIABLE
        assert sb.timeout_count >= 1
        assert sb.recycle_count >= 1

        r_after = sb.verify_derivative("x^3", "3*x^2")
        assert r_after.status == VerificationEpistemicStatus.PROVED_CORRECT
        assert sb.verify_definite_integral("2*x", "0", "3", "9").status == VerificationEpistemicStatus.PROVED_CORRECT
        assert sb.verify_solution_set("x^2 - 1 = 0", r"\{-1, 1\}").status == VerificationEpistemicStatus.PROVED_CORRECT
        q_pkg = CanonicalQuestion(
            source_id="sb-pkg-1",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: differentiation",
            question_type=QuestionType.SHORT_ANSWER,
            marks=2,
            stem="Differentiate x^2.",
            parts=[SubPart(label="a", text="Find f'(x)", marks=2)],
            answers=[AnswerSpec(label="a", value_latex="2*x")],
            provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
        )
        assert sb.verify_question_package(q_pkg).status == VerificationEpistemicStatus.PROVED_CORRECT

    # In-process sanity check of _sandbox_worker loop & error formatting
    import queue as py_queue

    from mie.math_engine.sandbox import _sandbox_worker

    rq: py_queue.Queue = py_queue.Queue()
    wq: py_queue.Queue = py_queue.Queue()
    rq.put(("verify_derivative", ("x^2", "2*x"), {}))
    rq.put(("verify_question_package", (q_pkg.model_dump(mode="json"),), {}))
    rq.put(("nonexistent_method", (), {}))
    rq.put(None)
    _sandbox_worker(rq, wq)
    assert wq.get()[0] == "ready"
    assert wq.get()[0] == "ok"
    assert wq.get()[0] == "ok"
    assert wq.get()[0] == "err"


def test_external_audit_checkpoint_detects_full_table_rewrite(tmp_path):
    db_path = str(tmp_path / "audit.sqlite")
    anchor_path = str(tmp_path / "external_anchor.jsonl")
    hmac_key = "test-hmac-anchor-secret"
    repo = SQLiteQuestionRepository(db_path)

    # Missing / empty checkpoint error branches
    assert repo.verify_audit_against_checkpoint(anchor_path, hmac_key=hmac_key)[0] is False
    open(anchor_path, "w", encoding="utf-8").close()
    assert repo.verify_audit_against_checkpoint(anchor_path, hmac_key=hmac_key)[0] is False

    repo.append_audit_log(actor_id="teacher_a", tenant_id="school_a", action="create", resource_id="q1")
    repo.append_audit_log(actor_id="teacher_a", tenant_id="school_a", action="approve", resource_id="q1")
    ckpt = repo.export_audit_checkpoint(anchor_path, hmac_key=hmac_key)
    assert ckpt["count"] == 2
    ok, msg = repo.verify_audit_against_checkpoint(anchor_path, hmac_key=hmac_key)
    assert ok and "verified_1_checkpoints" in msg

    # Attacker wipes & re-creates a syntactically valid hash chain inside SQLite!
    with repo._connect() as conn:
        conn.execute("DELETE FROM audit_log")
        conn.commit()
    repo.append_audit_log(actor_id="attacker", tenant_id="school_a", action="forged_create", resource_id="q1")
    repo.append_audit_log(actor_id="attacker", tenant_id="school_a", action="forged_approve", resource_id="q1")
    chain_ok, _ = repo.verify_audit_chain()
    assert chain_ok is True  # Internal SQLite chain alone looks valid!

    # External HMAC + Merkle checkpoint catches truncation (autoincrement moved seq to 3,4)
    ext_ok, ext_msg = repo.verify_audit_against_checkpoint(anchor_path, hmac_key=hmac_key)
    assert ext_ok is False
    assert "audit_truncation_or_gap" in ext_msg

    # Even if attacker also resets sqlite_sequence back to seq=1,2, tip_hash / merkle mismatch catches it!
    with repo._connect() as conn:
        conn.execute("DELETE FROM audit_log")
        conn.execute("UPDATE sqlite_sequence SET seq=0 WHERE name='audit_log'")
        conn.commit()
    repo.append_audit_log(actor_id="attacker", tenant_id="school_a", action="forged_create", resource_id="q1")
    repo.append_audit_log(actor_id="attacker", tenant_id="school_a", action="forged_approve", resource_id="q1")
    rw_ok, rw_msg = repo.verify_audit_against_checkpoint(anchor_path, hmac_key=hmac_key)
    assert rw_ok is False
    assert "mismatch" in rw_msg

    # Wrong HMAC key on checkpoint file also rejected
    tamper_ok, _ = repo.verify_audit_against_checkpoint(anchor_path, hmac_key="wrong-key")
    assert tamper_ok is False

    # Empty Merkle root edge + internal SQLite hash corruption caught before checkpoint check
    from mie.data import compute_audit_merkle_root

    assert len(compute_audit_merkle_root([])) == 64
    with repo._connect() as conn:
        conn.execute("UPDATE audit_log SET action='mutated' WHERE seq=1")
        conn.commit()
    corrupt_ok, corrupt_msg = repo.verify_audit_against_checkpoint(anchor_path, hmac_key=hmac_key)
    assert corrupt_ok is False and "internal_chain_corrupted" in corrupt_msg


def test_claude_parser_handoff_and_migration_roundtrip(tmp_path):
    db_path = str(tmp_path / "handoff.sqlite")
    repo = SQLiteQuestionRepository(db_path)

    payload = {
        "format": "vce-question-bank",
        "schema_version": 2,
        "papers": [
            {
                "paper_id": "vcaa-2025-mm1",
                "subject": "Mathematical Methods",
                "unit": "Unit 3/4",
                "year": 2025,
                "publisher": "VCAA",
                "paper_title": "2025 VCAA MM Exam 1",
                "paper_type": "Exam 1",
                "question_ids": ["mm25-q1", "mm25-q1-dup", "mm25-q2"],
            }
        ],
        "questions": [
            {
                "source_id": "mm25-q1",
                "paper_id": "vcaa-2025-mm1",
                "subject": "Mathematical Methods",
                "unit": "Unit 3/4",
                "topic": "Calculus: differentiation",
                "question_type": "short answer",
                "marks": 2,
                "text": "Differentiate f(x) = e^(2x).",
                "parts": [{"label": "a", "text": "Find f'(x).", "marks": 2}],
                "answers": [{"label": "a", "value": "2*e^(2*x)"}],
            },
            {
                "source_id": "mm25-q1-dup",
                "paper_id": "vcaa-2025-mm1",
                "subject": "Mathematical Methods",
                "unit": "Unit 3/4",
                "topic": "Calculus: differentiation",
                "question_type": "short answer",
                "marks": 2,
                "text": "Differentiate f(x) = e^(2x).",
                "parts": [{"label": "a", "text": "Find f'(x).", "marks": 2}],
                "answers": [{"label": "a", "value": "2*e^(2*x)"}],
            },
            {
                "source_id": "mm25-q2",
                "paper_id": "vcaa-2025-mm1",
                "subject": "Mathematical Methods",
                "unit": "Unit 3/4",
                "topic": "Calculus: anti-differentiation and integration",
                "question_type": "short answer",
                "marks": 3,
                "text": "Find an antiderivative of sin(3x).",
            },
        ],
    }

    with pytest.raises(DatasetLeakageError):
        ingest_claude_bank_export(payload, default_split=DatasetSplit.BLIND_EXTERNAL_SEALED)

    report, papers, qs = ingest_claude_bank_export(payload, repo=repo, tenant_id="school_a")
    assert report.papers_imported == 1
    assert report.questions_parsed == 3
    assert report.questions_accepted == 2
    assert report.duplicates_skipped == 1
    assert report.missing_answers_count == 1
    assert repo.count_questions(tenant_id="school_a") == 2

    # Migration v2 <-> v1 roundtrip
    runner = MigrationRunner(db_path, CORE_MIGRATIONS)
    assert runner.current_version() == 2
    assert runner.rollback_to(1) == [2]
    assert runner.current_version() == 1
    assert runner.apply_all() == [2]
    assert runner.current_version() == 2


def test_quota_scheduler_concurrency_and_local_first(tmp_path):
    sched = QuotaAwareScheduler(str(tmp_path / "sched.db"))
    sched.configure_policy(
        QuotaPolicy(
            project_id="proj-a",
            model_id="gemini-2.5-flash",
            daily_request_limit=5,
            daily_token_limit=20_000,
            max_concurrency=3,
            reserve_ratio_p0=0.20,  # Reserves 1 slot exclusively for P0_CRITICAL (non-P0 cap = 4)
        )
    )

    # P3_LOCAL_ONLY forbidden on external providers
    with pytest.raises(LocalFirstViolationError):
        sched.enforce_local_first(TaskPriority.P3_LOCAL_ONLY, ProviderKind.GEMINI)
    sched.enforce_local_first(TaskPriority.P3_LOCAL_ONLY, ProviderKind.MOCK)

    # Concurrent reservation test: 10 threads try to reserve against non-P0 cap 4 and concurrency cap 3
    def _try_reserve(i: int) -> bool:
        try:
            r = sched.reserve_quota(
                project_id="proj-a",
                model_id="gemini-2.5-flash",
                priority=TaskPriority.P1_BENCHMARK,
                estimated_tokens=500,
            )
            sched.commit_usage(r.reservation_id, actual_tokens=400, cost_usd=0.0)
            return True
        except QuotaExhaustedError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(_try_reserve, range(10)))
    assert sum(1 for o in outcomes if o) == 4  # Exact P1 cap (5 * 0.8 = 4)!

    # P0_CRITICAL can still use the reserved P0 headroom slot!
    p0_res = sched.reserve_quota(
        project_id="proj-a",
        model_id="gemini-2.5-flash",
        priority=TaskPriority.P0_CRITICAL,
        estimated_tokens=500,
    )
    sched.commit_usage(p0_res.reservation_id, actual_tokens=450)
    with pytest.raises(QuotaExhaustedError):
        sched.reserve_quota(
            project_id="proj-a",
            model_id="gemini-2.5-flash",
            priority=TaskPriority.P0_CRITICAL,
            estimated_tokens=500,
        )

    # 429 Pause window blocks calls cleanly, then lifts after Retry-After
    now = datetime.now(UTC)
    sched.record_rate_limit_pause("gemini-2.5-flash", retry_after_sec=60, now=now)
    with pytest.raises(QuotaPausedError):
        sched.reserve_quota(
            project_id="proj-a",
            model_id="gemini-2.5-flash",
            priority=TaskPriority.P0_CRITICAL,
            now=now + timedelta(seconds=10),
        )

    # Persistent queue orders by priority DESC value cleanly
    assert sched.enqueue_task(
        task_id="t-low",
        project_id="proj-a",
        model_id="gemini-2.5-flash",
        priority=TaskPriority.P2_REMEDIATION,
        payload={"x": 1},
        estimated_value=1.0,
    )
    assert sched.enqueue_task(
        task_id="t-hi",
        project_id="proj-a",
        model_id="gemini-2.5-flash",
        priority=TaskPriority.P0_CRITICAL,
        payload={"x": 2},
        estimated_value=10.0,
        dedupe_key="dk-1",
    )
    assert sched.enqueue_task(
        task_id="t-hi-dup",
        project_id="proj-a",
        model_id="gemini-2.5-flash",
        priority=TaskPriority.P0_CRITICAL,
        payload={"x": 2},
        dedupe_key="dk-1",
    ) is False
    dq = sched.dequeue_ready_tasks(project_id="proj-a", limit=2)
    assert [d["task_id"] for d in dq] == ["t-hi", "t-low"]
    sched.complete_queued_task("t-hi")


def test_persistent_cache_smart_retry_and_gateway_integration(tmp_path):
    cache = PersistentRequestCache(str(tmp_path / "cache.db"))
    fp = RequestFingerprint(
        model_id="mock-pro-v1",
        prompt_spec_hash="abc123",
        rule_versions=["r1@v1"],
        reference_ids=["q1"],
    )
    assert cache.get(fp) is None
    cache.put(fp, {"stem": "S", "secret_echo": "AIzaSySecretMustNotPersist1234567890"})
    hit = cache.get(fp)
    assert hit is not None and "[REDACTED_SECRET]" in hit["secret_echo"]
    # Original generation bypasses cache hits while archiving replay output
    assert cache.get(fp, policy=CachePolicy.FRESH_ORIGINAL_BYPASS) is None
    replay = cache.export_offline_replay()
    assert len(replay) == 1 and cache.stats()["hits"] == 1

    # Error classification & zero-cost local repair across all failure categories
    assert classify_failure("HTTP 429 Quota exceeded") == FailureCategory.QUOTA_EXHAUSTED_429
    assert classify_failure("Connection timeout 503") == FailureCategory.NETWORK_ERROR
    assert classify_failure("Sub-part marks mismatch") == FailureCategory.JSON_FORMAT_ERROR
    assert classify_failure("near_duplicate_detected") == FailureCategory.LOW_ORIGINALITY
    assert classify_failure("syllabus violation") == FailureCategory.SYLLABUS_SCOPE_ERROR
    assert classify_failure("difficulty too hard") == FailureCategory.DIFFICULTY_MISMATCH
    assert classify_failure("missing_required_figure") == FailureCategory.MISSING_CONDITION
    assert classify_failure("wrong sign") == FailureCategory.MATH_CALC_ERROR

    assert attempt_local_repair("not-json{", FailureCategory.JSON_FORMAT_ERROR, marks=2, question_type="short answer")[1] is False
    assert attempt_local_repair(123, FailureCategory.JSON_FORMAT_ERROR, marks=2, question_type="short answer")[1] is False  # type: ignore[arg-type]
    repaired, ok, _ = attempt_local_repair(
        json.dumps({"stem": "Find f'(x)", "parts": [{"label": "a", "text": "p", "marks": 1}], "answers": [{"label": "a", "value_latex": "x"}]}),
        FailureCategory.JSON_FORMAT_ERROR,
        marks=3,
        question_type="short answer",
    )
    assert ok and repaired is not None and repaired["parts"][0]["marks"] == 3
    rep_2p, ok_2p, _ = attempt_local_repair(
        {"stem": "S", "parts": [{"label": "a", "marks": 1}, {"label": "b", "marks": 1}]},
        FailureCategory.JSON_FORMAT_ERROR,
        marks=4,
        question_type="short answer",
    )
    assert ok_2p and rep_2p is not None and rep_2p["parts"][1]["marks"] == 3
    rep_bp_parts, ok_bp_parts, _ = attempt_local_repair(
        {"stem": "S", "parts": [{"label": "a", "marks": 3}, {"label": "b", "marks": 1}]},
        FailureCategory.JSON_FORMAT_ERROR,
        marks=1,
        question_type="short answer",
        blueprint={"parts": [{"label": "a", "text": "p", "marks": 1}]},
    )
    assert ok_bp_parts and rep_bp_parts is not None and rep_bp_parts["parts"][0]["marks"] == 1
    rep_zero_parts, ok_zp, _ = attempt_local_repair(
        {"stem": "S", "parts": [{"label": "a", "marks": 0}, {"label": "b", "marks": 0}]},
        FailureCategory.JSON_FORMAT_ERROR,
        marks=2,
        question_type="short answer",
        blueprint={"parts": [{"label": "a", "text": "p", "marks": 2}]},
    )
    assert ok_zp and rep_zero_parts is not None and rep_zero_parts["parts"][0]["marks"] == 2
    rep_mc, ok_mc, _ = attempt_local_repair(
        {"stem": "MC", "options": ["1", "2", "3", "4"], "answers": []},
        FailureCategory.JSON_FORMAT_ERROR,
        marks=1,
        question_type="multiple choice",
        blueprint={"answers": [{"label": "MC", "value_latex": "A"}]},
    )
    assert ok_mc and rep_mc is not None and rep_mc["answers"][0]["value_latex"] == "A"
    rep_math, ok_math, _ = attempt_local_repair(
        {"stem": "S", "answers": [{"label": "a", "value_latex": "wrong"}]},
        FailureCategory.MATH_CALC_ERROR,
        marks=1,
        question_type="multiple choice",
        blueprint={"answers": [{"label": "MC", "value_latex": "A"}], "options": ["1", "2", "3", "4"], "solution": "Sol"},
    )
    assert ok_math and rep_math is not None and rep_math["options"] == ["1", "2", "3", "4"]
    rep_fig, ok_fig, _ = attempt_local_repair(
        {"stem": "S"},
        FailureCategory.MISSING_CONDITION,
        marks=2,
        question_type="short answer",
        blueprint={"figure": {"x_min": -1, "x_max": 1, "y_min": -1, "y_max": 1}},
    )
    assert ok_fig and rep_fig is not None and "figure" in rep_fig
    rep_ans, ok_ans, _ = attempt_local_repair(
        {"stem": "S"},
        FailureCategory.MISSING_CONDITION,
        marks=2,
        question_type="short answer",
        blueprint={"answers": [{"label": "a", "value_latex": "2*x"}]},
    )
    assert ok_ans and rep_ans is not None and rep_ans["answers"][0]["value_latex"] == "2*x"
    assert attempt_local_repair({"stem": "S"}, FailureCategory.SYLLABUS_SCOPE_ERROR, marks=2, question_type="short answer")[1] is False
    prompt_patch = build_targeted_repair_prompt(FailureCategory.MATH_CALC_ERROR, ["wrong_sign"], stem_snippet="Find df/dx")
    assert prompt_patch["failure_category"] == "math_calc_error"

    # Gateway 429 triggers pause instead of loop retry, and cache saves quota on repeat
    sched = QuotaAwareScheduler(str(tmp_path / "gw_sched.db"))
    sched.configure_policy(
        QuotaPolicy(project_id="vce-mie", model_id="mock-pro-v1", daily_request_limit=10, daily_token_limit=50_000, max_concurrency=2)
    )
    gw = AIGateway(
        [DeterministicMockProvider("mock-pro-v1")],
        scheduler=sched,
        persistent_cache=cache,
    )
    r1 = gw.invoke(AIGatewayRequest(request_id="req1", task_name="t", user_payload={"k": "v"}, fingerprint={"model_id": "mock-pro-v1", "prompt_spec_hash": "custom-fp-1"}))
    # New AIGateway shares persistent_cache across restarts -> hits persistent cache even when RAM cache empty
    gw_cold = AIGateway([DeterministicMockProvider("mock-pro-v1")], scheduler=sched, persistent_cache=cache)
    r2 = gw_cold.invoke(AIGatewayRequest(request_id="req2", task_name="t", user_payload={"k": "v"}, fingerprint={"model_id": "mock-pro-v1", "prompt_spec_hash": "custom-fp-1"}))
    assert r1.cache_hit is False and r2.cache_hit is True
    assert sched.get_quota_status("vce-mie", "mock-pro-v1")["requests_used"] == 1

    # Default auto-derived RequestFingerprint hits persistent cache on cold gateway
    r3 = gw.invoke(AIGatewayRequest(request_id="req3", task_name="t_auto_fp", user_payload={"z": 99}))
    r4 = gw_cold.invoke(AIGatewayRequest(request_id="req4", task_name="t_auto_fp", user_payload={"z": 99}))
    assert r3.cache_hit is False and r4.cache_hit is True

    # Pipeline verification_spec branches: integral, binomial, recurrence
    mem_b = PersistentMemoryEngine(str(tmp_path / "mem_b.sqlite"))
    repo_b = SQLiteQuestionRepository(str(tmp_path / "repo_b.sqlite"))
    ret_b = HybridMathRetrievalEngine(repo_b)
    pipe_b = AutonomousGenerationPipeline(
        repo=repo_b,
        retrieval=ret_b,
        memory=mem_b,
        verifier=MathVerificationEngine(),
        gateway=AIGateway([DeterministicMockProvider("mock-pro-v1")], memory=mem_b),
    )
    for subj, top, qt, mks in [
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", QuestionType.SHORT_ANSWER, 3),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables", QuestionType.SHORT_ANSWER, 2),
        (Subject.GENERAL_MATHEMATICS, "Compound interest investments and loans", QuestionType.SHORT_ANSWER, 2),
    ]:
        out = pipe_b.run(
            GenerationRequest(subject=subj, topic=top, question_type=qt, marks=mks, seed_key=f"spec-{top}")
        )
        assert out.succeeded is True

    # Unconfigured model skips reservation gracefully (KeyError branch)
    gw_unconf = AIGateway([DeterministicMockProvider("unconfigured-m")], scheduler=sched)
    assert gw_unconf.invoke(AIGatewayRequest(request_id="req-u", task_name="t")).model_id == "unconfigured-m"

    # 429 Quota exception records pause in scheduler & second invoke hits QuotaPausedError cleanly
    class _Err429Prov(DeterministicMockProvider):
        def complete_structured(self, req):
            raise RuntimeError("HTTP 429 quota rate limit exceeded")

    mem_tel = PersistentMemoryEngine(str(tmp_path / "mem_tel.sqlite"))
    gw429 = AIGateway([_Err429Prov("err429")], memory=mem_tel, scheduler=sched, max_retries_per_provider=2)
    sched.configure_policy(
        QuotaPolicy(project_id="vce-mie", model_id="err429", daily_request_limit=5, daily_token_limit=5000, max_concurrency=2)
    )
    with pytest.raises(RuntimeError):
        gw429.invoke(AIGatewayRequest(request_id="req429", task_name="t", user_payload={"x": 1}))
    assert sched.get_quota_status("vce-mie", "err429")["paused"] is True
    with pytest.raises(RuntimeError):
        gw429.invoke(AIGatewayRequest(request_id="req429-2", task_name="t", user_payload={"x": 2}))

    # Normal transient failure records telemetry failure in memory
    gw_fail = AIGateway([DeterministicMockProvider("always-fail", always_fail=True)], memory=mem_tel, max_retries_per_provider=0)
    with pytest.raises(RuntimeError):
        gw_fail.invoke(AIGatewayRequest(request_id="req-fail", task_name="t"))

    # Scheduler release_reservation & token limit check
    tok_sched = QuotaAwareScheduler(str(tmp_path / "tok_sched.db"))
    tok_sched.configure_policy(QuotaPolicy(project_id="p", model_id="m", daily_request_limit=10, daily_token_limit=100, max_concurrency=2))
    r_rel = tok_sched.reserve_quota(project_id="p", model_id="m", priority=TaskPriority.P0_CRITICAL, estimated_tokens=80)
    tok_sched.release_reservation(r_rel.reservation_id)
    with pytest.raises(QuotaExhaustedError):
        tok_sched.reserve_quota(project_id="p", model_id="m", priority=TaskPriority.P0_CRITICAL, estimated_tokens=200)

    # Provider profiles exist cleanly and block un-authorized live calls
    profiles = build_provider_benchmark_profiles()
    assert {p["provider"] for p in profiles} == {"gemini", "openai", "anthropic"}
    assert all(p["ready_for_live_call"] is False for p in profiles)


def test_concurrent_sqlite_wal_and_pipeline_batch(tmp_path):
    repo = SQLiteQuestionRepository(str(tmp_path / "wal.sqlite"))
    mem = PersistentMemoryEngine(str(tmp_path / "mem.sqlite"))
    ret = HybridMathRetrievalEngine(repo)
    gw = AIGateway([DeterministicMockProvider("mock-pro-v1")], memory=mem)
    pipe = AutonomousGenerationPipeline(
        repo=repo, retrieval=ret, memory=mem, verifier=MathVerificationEngine(), gateway=gw
    )

    reqs = [
        GenerationRequest(
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: differentiation",
            question_type=QuestionType.SHORT_ANSWER,
            marks=3,
            seed_key=f"batch-test-{i}",
        )
        for i in range(4)
    ]
    bres = pipe.run_batch(reqs, batch_size=2)
    assert bres.total_requests == 4 and bres.total_api_calls == 2 and bres.verified_math_correctness == 1.0
    assert pipe.run_batch([], batch_size=2).total_requests == 0

    # Batch size >= 3 with noisy provider exercises batch dedupe/error paths
    noisy_gw = AIGateway([DeterministicMockProvider("mock-noisy", noisy_math_rate=1.0)], memory=mem)
    noisy_pipe = AutonomousGenerationPipeline(
        repo=repo, retrieval=ret, memory=mem, verifier=MathVerificationEngine(), gateway=noisy_gw
    )
    noisy_bres = noisy_pipe.run_batch(reqs[:3], batch_size=3)
    assert noisy_bres.rejected_count >= 1

    # Concurrent SQLite WAL readers & writers
    errors: list[Exception] = []

    def _writer(tid: int) -> None:
        try:
            q = CanonicalQuestion(
                source_id=f"conc-{tid}",
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus: differentiation",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=f"Find derivative of {tid}x^2.",
                parts=[SubPart(label="a", text="Find f'(x).", marks=2)],
                answers=[AnswerSpec(label="a", value_latex=f"{2 * tid}*x")],
                provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, tenant_id="school_a"),
            )
            repo.upsert_questions([q])
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_writer, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert repo.count_questions(tenant_id="school_a") >= 8

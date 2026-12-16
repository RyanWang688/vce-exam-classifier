"""Offline unit & integration tests for Phase VIII PROMETHEUS neuro-symbolic & educational intelligence."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from mie.data.schemas import QuestionType, Subject, VerificationEpistemicStatus
from mie.prometheus import (
    BUILTIN_MODEL_SPECS,
    LocalFoundationClient,
    LocalLlamaServerManager,
    LocalModelSpec,
    LoopbackSecurityError,
    PrometheusNeuroSymbolicSolver,
    VceEducationalIntelligence,
    encode_image_data_url,
    split_thinking_and_content,
    validate_loopback_url,
)
from mie.prometheus.solver import _extract_fallback_boxed, _extract_json_payload
from mie.reasoning.ir import SolverInputPart
from mie.sapience.world_model import AnonymousStudentProblem, VisualMathEvidence
from mie.service.blind_coordinator import (
    BlindSolveRequest,
    IsolatedBlindSolveCoordinator,
    _RuntimeIsolationMonitor,
)
from mie.service.pedagogical import PedagogicalMathService


class _StubOpenAIServer:
    """In-process loopback HTTP stub mimicking `llama-server` /v1/chat/completions & /health."""

    def __init__(self, handler_fn: Any) -> None:
        self._handler_fn = handler_fn
        self.requests_seen: list[dict[str, Any]] = []
        outer = self

        class _H(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"status":"ok"}')
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                outer.requests_seen.append(body)
                resp_payload = outer._handler_fn(body, len(outer.requests_seen))
                raw = json.dumps(resp_payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        self._srv = HTTPServer(("127.0.0.1", 0), _H)
        self.port = int(self._srv.server_address[1])
        self._thread = threading.Thread(target=self._srv.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> _StubOpenAIServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._srv.shutdown()
        self._srv.server_close()
        self._thread.join(timeout=2.0)


def _dummy_spec(supports_vision: bool = True, supports_thinking: bool = True) -> LocalModelSpec:
    return LocalModelSpec(
        model_key="stub-edu-4b",
        hf_repo="local/stub",
        gguf_filename="stub.gguf",
        mmproj_filename="mmproj-stub.gguf" if supports_vision else None,
        license_spdx="Apache-2.0",
        supports_vision=supports_vision,
        supports_thinking=supports_thinking,
    )


def test_runtime_loopback_security_thinking_and_image_encoding(tmp_path: Path) -> None:
    assert validate_loopback_url("http://127.0.0.1:8080/") == "http://127.0.0.1:8080"
    assert validate_loopback_url("http://localhost:11434") == "http://localhost:11434"
    with pytest.raises(LoopbackSecurityError):
        validate_loopback_url("https://api.openai.com/v1")
    with pytest.raises(LoopbackSecurityError):
        validate_loopback_url("http://10.0.0.5:8080")

    c, r = split_thinking_and_content("<think>step 1</think>\nFinal answer: 42")
    assert c == "Final answer: 42"
    assert r == "step 1"

    png = tmp_path / "tiny.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    uri = encode_image_data_url(png)
    assert uri.startswith("data:image/png;base64,")

    bad_txt = tmp_path / "bad.txt"
    bad_txt.write_text("hi", encoding="utf-8")
    with pytest.raises(ValueError):
        encode_image_data_url(bad_txt)

    # Server command builder validation with dummy files
    srv_bin = tmp_path / "llama-server.exe"
    srv_bin.write_bytes(b"MZ")
    gguf_dir = tmp_path / "gguf"
    gguf_dir.mkdir()
    (gguf_dir / "stub.gguf").write_bytes(b"GGUF")
    (gguf_dir / "mmproj-stub.gguf").write_bytes(b"MMPROJ")

    mgr = LocalLlamaServerManager(_dummy_spec(), server_binary=srv_bin, gguf_dir=gguf_dir, port=18999)
    cmd = mgr.build_command()
    assert "--host" in cmd and cmd[cmd.index("--host") + 1] == "127.0.0.1"
    assert "--mmproj" in cmd and "--flash-attn" in cmd
    assert set(BUILTIN_MODEL_SPECS.keys()) >= {"omni-edu-pro-4b", "qwen3-4b-thinking-2507", "openmath-nemotron-1.5b"}


def test_foundation_client_multimodal_over_loopback(tmp_path: Path) -> None:
    png = tmp_path / "graph.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")

    def _handler(body: dict[str, Any], _n: int) -> dict[str, Any]:
        return {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": '{"parts":{"main":{"answer_latex":"3"}}}',
                        "reasoning_content": "Checked gradient from graph.",
                    },
                }
            ],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20},
            "timings": {"predicted_per_second": 48.5},
        }

    with _StubOpenAIServer(_handler) as srv:
        client = LocalFoundationClient(_dummy_spec(supports_vision=True), srv.base_url)
        assert client.health_check() is True
        res = client.chat("Find gradient", image_paths=[png], enable_thinking=True)
        assert res.used_vision is True
        assert res.reasoning_content == "Checked gradient from graph."
        assert res.predicted_per_second == pytest.approx(48.5)
        user_content = srv.requests_seen[0]["messages"][0]["content"]
        assert isinstance(user_content, list) and user_content[0]["type"] == "image_url"


def test_prometheus_solver_sympy_promotion_reflection_and_fail_closed(tmp_path: Path) -> None:
    # Unescaped LaTeX JSON & boxed fallback helpers
    parsed = _extract_json_payload(r'```json' + '\n' + r'{"parts": {"main": {"answer_latex": "\frac{1}{2}", "text": "\tan(x)"}}}' + '\n```')
    assert parsed is not None and parsed["parts"]["main"]["answer_latex"] == r"\frac{1}{2}" and parsed["parts"]["main"]["text"] == r"\tan(x)"
    boxed = _extract_fallback_boxed("So option is (C) and value is \\boxed{5}.", is_mc=True)
    assert boxed is not None and boxed["parts"]["main"]["selected_mc_option"] == "C"

    # Case 1: Fail-closed when has_figure=True and NO verified evidence and NO pixels
    def _ok_handler(_body: dict[str, Any], _n: int) -> dict[str, Any]:
        return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"42"}}}'}}]}

    with _StubOpenAIServer(_ok_handler) as srv:
        client = LocalFoundationClient(_dummy_spec(supports_vision=True), srv.base_url)
        solver = PrometheusNeuroSymbolicSolver(client=client)
        fig_missing = AnonymousStudentProblem(
            problem_id="fig_miss",
            stem="Find the shaded area from the diagram below.",
            has_figure=True,
        )
        r_miss = solver.solve(fig_missing)
        assert r_miss.overall_status == "abstained"
        assert len(srv.requests_seen) == 0  # Fail-closed BEFORE calling LLM!

    # Case 2: Self-correction when Turn 1 returns wrong equation root, Turn 2 fixes it -> promoted PROVED_CORRECT!
    def _corr_handler(_body: dict[str, Any], call_no: int) -> dict[str, Any]:
        if call_no == 1:
            txt = '```json\n{"parts": {"main": {"answer_latex": "x = 5", "numeric_approx": 5.0, "method": "oops"}}}\n```'
        else:
            txt = '```json\n{"parts": {"main": {"answer_latex": "x = 3", "numeric_approx": 3.0, "method": "verified root"}}}\n```'
        return {"choices": [{"finish_reason": "stop", "message": {"content": txt}}]}

    with _StubOpenAIServer(_corr_handler) as srv:
        client = LocalFoundationClient(_dummy_spec(supports_vision=False), srv.base_url)
        solver = PrometheusNeuroSymbolicSolver(client=client, enable_noesis_fusion=False)
        r_fix = solver.solve(AnonymousStudentProblem(problem_id="eq_fix", stem=r"Solve $2x - 6 = 0$ for $x$."))
        assert r_fix.overall_status == "solved_verified"
        assert r_fix.part_results[0].answer_latex == "x = 3"
        assert r_fix.part_results[0].self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT
        assert r_fix.epistemic_proof_level == "certified_exact_proof"
        assert solver.last_telemetry is not None and solver.last_telemetry.self_corrected is True

    # Case 3: Thinking-budget recovery + uncertified contextual word problem -> NUMERICALLY_PLAUSIBLE_UNPROVED (never fake PROVED_CORRECT!)
    def _budget_handler(_body: dict[str, Any], call_no: int) -> dict[str, Any]:
        if call_no == 1:
            return {
                "choices": [
                    {"finish_reason": "length", "message": {"content": "", "reasoning_content": "Expected cost is 14.50 dollars."}}
                ]
            }
        return {"choices": [{"finish_reason": "stop", "message": {"content": '```json\n{"parts": {"main": {"answer_latex": "14.50", "numeric_approx": 14.5}}}\n```'}}]}

    with _StubOpenAIServer(_budget_handler) as srv:
        client = LocalFoundationClient(_dummy_spec(supports_vision=False), srv.base_url)
        solver = PrometheusNeuroSymbolicSolver(client=client, enable_noesis_fusion=False)
        r_word = solver.solve(AnonymousStudentProblem(problem_id="word1", stem="A shop sells widgets under an empirical distribution. Estimate expected cost."))
        assert r_word.overall_status == "solved_verified"
        assert r_word.part_results[0].self_verification_status == VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED
        assert r_word.epistemic_proof_level == "derived_single_path_unverified"


def test_isolation_monitor_loopback_and_educational_intelligence(tmp_path: Path) -> None:
    # Monitor allows ONLY whitelisted loopback port, still blocks external IP & forbidden files
    mon = _RuntimeIsolationMonitor(allowed_loopback_ports={18081})
    mon.record_event("socket.connect", (None, ("127.0.0.1", 18081)))
    assert mon.isolation_breach_detected is False
    assert mon.loopback_connect_calls == 1

    mon.record_event("socket.connect", (None, ("8.8.8.8", 443)))
    assert mon.isolation_breach_detected is True
    assert mon.network_connect_calls == 1

    # Full IsolatedBlindSolveCoordinator(engine_mode="prometheus") over loopback stub
    png = tmp_path / "diag.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")

    def _edu_and_solve_handler(body: dict[str, Any], _n: int) -> dict[str, Any]:
        txt_all = json.dumps(body)
        if "area_of_study" in txt_all:
            ans = json.dumps({
                "unit": "Unit 3 & 4",
                "area_of_study": "AOS 3: Calculus",
                "topic_name": "Product & Exponential Differentiation",
                "exam_paper_suitability": "Exam 1 (Tech-Free)",
                "prerequisites": ["Chain rule", "Product rule"],
                "difficulty_tier": 2,
                "cognitive_level": "Fluency",
                "vcaa_rationale": "Exact derivative of elementary product.",
            })
        elif "misconception_category" in txt_all:
            ans = json.dumps({
                "is_answer_correct": False,
                "method_soundness": "flawed",
                "explanation_sufficiency": "insufficient",
                "misconception_category": "chain_rule_omission",
                "misconception_detail": "Omitted inner derivative factor 3.",
                "estimated_method_marks": 0,
                "estimated_answer_marks": 0,
                "socratic_hint": "What is the derivative of the inner function 3x?",
                "recommended_remediation": "Chain rule practice",
            })
        elif "ambiguity_or_solvability_risk" in txt_all:
            ans = json.dumps({
                "vcaa_aligned": True,
                "ambiguity_or_solvability_risk": "none",
                "estimated_difficulty_tier": 2,
                "estimated_marks_appropriate": True,
                "distractor_analysis": "Strong distractors",
                "educational_value_score": 5,
                "review_notes": ["Well-posed VCE item."],
            })
        else:
            ans = '```json\n{"parts": {"a": {"answer_latex": "2x", "method": "PowerRule"}}}\n```'
        return {"choices": [{"finish_reason": "stop", "message": {"content": ans}}]}

    with _StubOpenAIServer(_edu_and_solve_handler) as srv:
        client = LocalFoundationClient(_dummy_spec(supports_vision=True), srv.base_url)
        coord = IsolatedBlindSolveCoordinator(engine_mode="prometheus", prometheus_client=client)
        req = BlindSolveRequest(
            problem_id="p_iso",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            marks=2,
            student_text=r"Let $f(x) = x^2$.",
            parts=[SolverInputPart(label="a", text=r"Find $f'(x)$.", marks=2)],
            visual_evidence=VisualMathEvidence(source_verified=True),
            image_paths=[str(png)],
            has_figure=True,
        )
        rec = coord.solve_one(req)
        assert rec.isolation_attestation.isolation_breach_detected is False
        assert rec.isolation_attestation.network_connect_calls == 0
        assert rec.solve_result.overall_status == "solved_verified"

        svc = PedagogicalMathService(prometheus_client=client)
        env_cur = svc.analyze_curriculum_alignment(req)
        assert env_cur.payload["curriculum_alignment"]["exam_paper_suitability"] == "Exam 1 (Tech-Free)"
        env_diag = svc.diagnose_student_work(req, r"f'(x) = e^{3x}")
        assert env_diag.payload["student_diagnosis"]["misconception_category"] == "chain_rule_omission"
        env_qual = svc.review_pedagogical_quality(req)
        assert env_qual.payload["pedagogical_quality"]["educational_value_score"] == 5

    # Offline fallback for VceEducationalIntelligence without LLM
    off_edu = VceEducationalIntelligence(client=None)
    rep_off = off_edu.analyze_curriculum_alignment(
        AnonymousStudentProblem(problem_id="off1", stem=r"Find stationary points of $y = x^3 - 3x$.")
    )
    assert rep_off.model_used == "deterministic-kg-only"
    assert len(rep_off.knowledge_graph_matches) >= 1


def test_prometheus_inline_mc_and_flat_multipart_coercion() -> None:
    """Verify inline MC options (`graph.mc_options`) & flat scalar multi-part JSON (`Part (a)`, `(b)`) work."""
    def _handler(body: dict[str, Any], _n: int) -> dict[str, Any]:
        txt = json.dumps(body)
        if "9x^{2}" in txt:
            out = '```json\n{"parts": {"main": {"answer_latex": "9x^{2} - 12x + 4"}}}\n```'
        else:
            out = '{"Part (a)": "Thus the probability simplifies to 4/7.", "(b)": "1/3"}'
        return {"choices": [{"finish_reason": "stop", "message": {"content": out}}]}

    with _StubOpenAIServer(_handler) as srv:
        client = LocalFoundationClient(_dummy_spec(supports_vision=False), srv.base_url)
        solver = PrometheusNeuroSymbolicSolver(client=client, enable_noesis_fusion=False)

        # Inline MC options inside stem with problem.options == []
        mc_p = AnonymousStudentProblem(
            problem_id="mc_inl",
            question_type=QuestionType.MULTIPLE_CHOICE,
            stem="If $f(x)=3x-2$ and $g(x)=x^{2}$, then $g(f(x))$ is\nA. $9x^{2}-6x+4$\nB. $9x^{2}-4$\nC. $9x^{2}-12x+4$\nD. $9x^{2}+4$\nE. $3x^{2}-2$",
        )
        r_mc = solver.solve(mc_p)
        assert r_mc.overall_status == "solved_verified"
        assert r_mc.part_results[0].selected_mc_option == "C"

        # Flat scalar/prose multi-part JSON with Part (a) / (b)
        mp = AnonymousStudentProblem(
            problem_id="mp_flat",
            stem="A bag has 4 red and 3 blue counters.",
            parts=[SolverInputPart(label="a", text="Diff colours?", marks=2), SolverInputPart(label="b", text="Both red given 1 red?", marks=2)],
        )
        r_mp = solver.solve(mp)
        assert r_mp.overall_status == "solved_verified"
        assert r_mp.part_results[0].answer_latex == "4/7"
        assert r_mp.part_results[1].answer_latex == "1/3"


def test_runtime_server_manager_lifecycle_and_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test LocalLlamaServerManager command errors, start/stop lifecycle, nvidia-smi & manifest loading."""
    from mie.prometheus import runtime as rt

    srv_bin = tmp_path / "llama-server.exe"
    gguf_dir = tmp_path / "gguf"
    gguf_dir.mkdir()
    spec = _dummy_spec(supports_vision=True)

    mgr = LocalLlamaServerManager(spec, server_binary=srv_bin, gguf_dir=gguf_dir, port=19001, startup_timeout_s=0.4)
    with pytest.raises(FileNotFoundError):
        mgr.build_command()
    srv_bin.write_bytes(b"MZ")
    with pytest.raises(FileNotFoundError):
        mgr.build_command()
    (gguf_dir / "stub.gguf").write_bytes(b"GGUF")
    with pytest.raises(FileNotFoundError):
        mgr.build_command()
    (gguf_dir / "mmproj-stub.gguf").write_bytes(b"MMPROJ")

    # Mock nvidia-smi query (both valid and error paths)
    class _FakeRes:
        def __init__(self, rc: int, out: str) -> None:
            self.returncode = rc
            self.stdout = out

    monkeypatch.setattr(rt.subprocess, "run", lambda *a, **kw: _FakeRes(0, "6144, 2048\n"))
    assert rt.query_gpu_memory_mib() == (6144, 2048)
    monkeypatch.setattr(rt.subprocess, "run", lambda *a, **kw: _FakeRes(1, ""))
    assert rt.query_gpu_memory_mib() == (None, None)

    # Start + context-manager stop against _StubOpenAIServer
    with _StubOpenAIServer(lambda _b, _n: {"choices": []}) as stub:
        class _AliveProc:
            returncode = None
            def poll(self) -> None:
                return None
            def terminate(self) -> None:
                return None
            def wait(self, timeout: float = 1.0) -> int:
                return 0
            def kill(self) -> None:
                return None

        monkeypatch.setattr(rt.subprocess, "Popen", lambda *a, **kw: _AliveProc())
        mgr_ok = LocalLlamaServerManager(spec, server_binary=srv_bin, gguf_dir=gguf_dir, port=stub.port, startup_timeout_s=2.0)
        with mgr_ok as cli:
            assert cli.port == stub.port
            assert mgr_ok.vram_used_mib is None  # because nvidia-smi mock above returns None

    # Early-exit process failure branch + timeout kill branch
    class _DeadProc:
        returncode = 137
        def poll(self) -> int:
            return 137
        def terminate(self) -> None:
            return None
        def wait(self, timeout: float = 1.0) -> int:
            return 137
        def kill(self) -> None:
            return None

    monkeypatch.setattr(rt.subprocess, "Popen", lambda *a, **kw: _DeadProc())
    mgr_dead = LocalLlamaServerManager(spec, server_binary=srv_bin, gguf_dir=gguf_dir, port=rt._find_free_loopback_port(), startup_timeout_s=0.3)
    with pytest.raises(RuntimeError, match="exited early"):
        mgr_dead.start()

    # Manifest loader (custom + missing)
    mfile = tmp_path / "manifest.json"
    mfile.write_text('[{"key": "k1", "sha256": "abc"}]', encoding="utf-8")
    assert rt.load_local_manifest(mfile)[0]["key"] == "k1"
    assert rt.load_local_manifest(tmp_path / "missing.json") == []


def test_prometheus_helpers_verifier_and_educator_edges(tmp_path: Path) -> None:
    """Cover structured coercion helpers, verifier calculus branches, NOESIS rescue & educator edges."""
    from mie.prometheus.solver import (
        _answers_equivalent,
        _coerce_part_dict,
        _extract_fallback_boxed,
        _extract_parts_map,
        _norm_part_label,
        _parse_root_candidates,
    )

    assert _norm_part_label("Part (b)(ii)") == "b.ii"
    assert _coerce_part_dict(3.5) == {"answer_latex": "3.5", "exact_latex": "3.5", "numeric_approx": 3.5}
    assert _coerce_part_dict("   ") is None
    assert _coerce_part_dict(r"So the answer is $\boxed{\frac{3}{4}}$")["answer_latex"] == r"\frac{3}{4}"
    assert _extract_parts_map({"parts": [{"label": "a", "answer_latex": "5"}]}, ["a", "b"])["a"]["answer_latex"] == "5"
    assert _extract_parts_map({"answer_latex": "7"}, ["main"])["main"]["answer_latex"] == "7"
    assert _extract_fallback_boxed(r"Step \boxed{2} and \boxed{4}", is_mc=False, expected_labels=["a", "b"])["parts"]["b"]["answer_latex"] == "4"
    assert _answers_equivalent("2x + 4", "2*(x + 2)") is True
    assert _answers_equivalent("x = 2", "2 = x") is True
    assert len(_parse_root_candidates("x = 1, 7", __import__("sympy").Symbol("x"))) == 2

    # Educator offline fallbacks + malformed enum clamping + backslash recovery
    off_edu = VceEducationalIntelligence(client=None)
    sample_q = AnonymousStudentProblem(problem_id="ed1", stem="Find $f'(x)$.", parts=[SolverInputPart(label="a", text="Diff", marks=2)], options=["1", "2"])
    assert off_edu.diagnose_student_work(sample_q, "y=2").misconception_category == "unknown"
    assert off_edu.review_pedagogical_quality(sample_q).model_used == "none"

    def _weird_edu_handler(body: dict[str, Any], _n: int) -> dict[str, Any]:
        txt = json.dumps(body)
        if "area_of_study" in txt:
            c = r'{"unit": "Unit 3 & 4", "area_of_study": "AOS 3: Calculus", "exam_paper_suitability": "UNKNOWN", "cognitive_level": "OTHER", "difficulty_tier": 99, "vcaa_rationale": "Uses \frac rule."}'
        elif "misconception_category" in txt:
            c = '{"method_soundness": "bad_enum", "explanation_sufficiency": "bad_enum", "misconception_category": "other"}'
        else:
            c = '{"ambiguity_or_solvability_risk": "weird", "educational_value_score": 5}'
        return {"choices": [{"finish_reason": "stop", "message": {"content": c}}]}

    with _StubOpenAIServer(_weird_edu_handler) as srv:
        edu = VceEducationalIntelligence(LocalFoundationClient(_dummy_spec(supports_vision=False), srv.base_url))
        ca = edu.analyze_curriculum_alignment(sample_q)
        assert ca.difficulty_tier == 5 and ca.exam_paper_suitability == "Exam 2 (CAS)"
        dr = edu.diagnose_student_work(sample_q, "x")
        assert dr.method_soundness == "partially_sound"
        qr = edu.review_pedagogical_quality(sample_q, proposed_solution="Ans=1")
        assert qr.ambiguity_or_solvability_risk == "minor"

    # Solver edge paths: no client -> NOESIS, unclean evidence, Pass-3 thinking fallback, definite/indefinite integral + CAS noun rejection
    sol_no_cli = PrometheusNeuroSymbolicSolver(client=None)
    assert sol_no_cli.solve(AnonymousStudentProblem(problem_id="d1", stem=r"Differentiate $x^3$ with respect to $x$.")).overall_status == "solved_verified"

    unclean_q = AnonymousStudentProblem(problem_id="dirty1", stem=r"Solve $x=1$", formula_evidence_clean=False)
    assert PrometheusNeuroSymbolicSolver(client=LocalFoundationClient(_dummy_spec(), "http://127.0.0.1:1")).solve(unclean_q).overall_status == "abstained"

    def _solver_edge_handler(body: dict[str, Any], _n: int) -> dict[str, Any]:
        req_str = json.dumps(body)
        # Pass-3 recovery: fail thinking wrap-up (no JSON), succeed on enable_thinking=False
        if body.get("chat_template_kwargs", {}).get("enable_thinking") is True:
            return {"choices": [{"finish_reason": "length", "message": {"content": "", "reasoning_content": "still thinking..."}}]}
        if "Wrap-up" in req_str or "token cap" in req_str:
            return {"choices": [{"finish_reason": "stop", "message": {"content": "no json here"}}]}
        if "integrate" in req_str.lower() and "from" in req_str.lower():
            return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"4"}}}'}}]}
        if "antiderivative" in req_str.lower():
            return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"x^3"}}}'}}]}
        if "casnoun" in req_str.lower():
            return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"Integral(x, x)"}}}'}}]}
        return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"3*x^2"}}}'}}]}

    with _StubOpenAIServer(_solver_edge_handler) as srv:
        cli = LocalFoundationClient(_dummy_spec(supports_vision=False, supports_thinking=True), srv.base_url)
        solver = PrometheusNeuroSymbolicSolver(client=cli, enable_self_correction=False, enable_noesis_fusion=True)

        # Definite integral check -> exact 4 verified via NOESIS/certifier
        r_def = solver.solve(AnonymousStudentProblem(problem_id="def1", stem=r"Evaluate $\int_{0}^{2} 2x \, dx$ and integrate from 0 to 2."))
        assert r_def.overall_status == "solved_verified"

        # Indefinite integral derivative check -> x^3 verified for 3x^2
        r_ind = solver.solve(AnonymousStudentProblem(problem_id="ind1", stem=r"Find an antiderivative of $3x^2$."))
        assert r_ind.overall_status == "solved_verified"

        # Unevaluated CAS noun fallback/rejection
        r_cas = solver.solve(AnonymousStudentProblem(problem_id="casnoun1", stem="Compute casnoun value of unknown random experiment."))
        assert r_cas.overall_status == "failed_verification"


def test_blind_grader_intervals_tuples_multiroots_and_typst() -> None:
    """Verify BlindGrader interval, coordinate tuple, multi-root, Typst, and tolerance matching."""
    from mie.service.blind_grader import _parse_interval_or_roots, _parse_point_tuple, _single_answer_matches

    assert _parse_interval_or_roots(r"1 < x < 7") is not None
    assert _parse_interval_or_roots(r"\left[0, \infty\right)") is not None
    assert _parse_point_tuple(r"\left(1, \frac{1}{e}\right)") is not None

    assert _single_answer_matches(r"\(0 < k < \frac{1}{e}\)", None, ["0<k<1/e"])[0] is True
    assert _single_answer_matches(r"(1, e^{-1})", None, ["(1, 1/e)"])[0] is True
    assert _single_answer_matches("x = 1, x = 7", None, ["x=1 and x=7"])[0] is True
    assert _single_answer_matches("x^{2} = 4", None, ["4 - x^2 = 0"])[0] is True
    assert _single_answer_matches("approx", 9.4248, ["3*pi"])[0] is True
    assert _single_answer_matches("wrong", None, ["5"])[0] is False
    assert _single_answer_matches("5x^{2}", None, ["5*x^2"])[0] is True
    assert _single_answer_matches("", None, ["5"])[0] is False


def test_prometheus_remaining_error_and_visual_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover educator non-fenced JSON, visual evidence prompt formatting, MC conflict, and NOESIS rescue."""
    from mie.prometheus.educator import _safe_parse_edu_json
    from mie.prometheus.runtime import LocalFoundationClient, query_gpu_memory_mib
    from mie.prometheus.solver import (
        _extract_fallback_boxed,
        _extract_json_payload,
        _extract_parts_map,
    )

    assert _safe_parse_edu_json(r'prefix {"a": "\frac{1}{2}"} suffix') == {"a": r"\frac{1}{2}"}
    assert _safe_parse_edu_json("no braces here") == {}
    assert _extract_json_payload('raw {"k": "v"} end') == {"k": "v"}
    assert _extract_parts_map("not a dict", ["a"]) == {}
    fb_mc = _extract_fallback_boxed("Therefore the best answer is (D).", is_mc=True)
    assert fb_mc is not None and fb_mc["parts"]["main"]["selected_mc_option"] == "D"

    # query_gpu_memory_mib exception path & health_check failure path
    monkeypatch.setattr("mie.prometheus.runtime.subprocess.run", lambda *a, **kw: (_ for _ in ()).throw(OSError("no nvidia-smi")))
    assert query_gpu_memory_mib() == (None, None)
    assert LocalFoundationClient(_dummy_spec(), "http://127.0.0.1:59999").health_check() is False

    # Build rich verified VisualMathEvidence to verify prompt injection lines
    vis = VisualMathEvidence(
        discrete_table=[("0", "0.4"), ("1", "0.6")],
        points=[("0", "1"), ("2", "5")],
        x_intercepts=["1"],
        y_intercept="2",
        vertical_asymptotes=["x = 3"],
        horizontal_asymptotes=["y = 0"],
        source_verified=True,
    )

    def _branch_handler(body: dict[str, Any], call_no: int) -> dict[str, Any]:
        req = json.dumps(body)
        if "area_of_study" in req:
            return {"choices": [{"finish_reason": "stop", "message": {"content": r'pre {"difficulty_tier": "invalid_str"} post'}}]}
        if "Find $x^2$" in req and call_no % 2 == 1:
            return {"choices": []}
        if "mc_conflict" in req:
            return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"4","selected_mc_option":"A"}}}'}}]}
        if "part_partial" in req:
            return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"a":{"abstain":true},"b":{"abstain":true}}}'}}]}
        if "all_abstain" in req:
            return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"abstain":true}}}'}}]}
        if "bad_calc" in req:
            return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"999"}}}'}}]}
        return {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"4","selected_mc_option":"B"}}}'}}]}

    with _StubOpenAIServer(_branch_handler) as srv:
        cli = LocalFoundationClient(_dummy_spec(supports_vision=False, supports_thinking=False), srv.base_url)
        empty_res = cli.chat("Find $x^2$")
        assert empty_res.content == ""

        edu = VceEducationalIntelligence(cli)
        rep = edu.analyze_curriculum_alignment(AnonymousStudentProblem(problem_id="e_inv", stem="Find x"))
        assert rep.difficulty_tier == 3

        solver = PrometheusNeuroSymbolicSolver(client=cli, enable_self_correction=False, enable_noesis_fusion=True)
        # Verified VisualMathEvidence prompt serialization + clean MC conflict mismatch fallback
        prompt_str = solver._build_problem_prompt(
            AnonymousStudentProblem(problem_id="vis_p", stem="Find area", has_figure=True),
            vis,
            eff_options=["2", "4", "6", "8", "10"],
        )
        assert "Verified Vertical Asymptotes" in prompt_str and "Verified Horizontal Asymptotes" in prompt_str

        # MC cand_mc ("A") vs matched option ("B" for "4") hint + check
        r_mc_conf = solver.solve(
            AnonymousStudentProblem(
                problem_id="mc_conflict",
                question_type=QuestionType.MULTIPLE_CHOICE,
                stem="mc_conflict compute 2+2",
                options=["2", "4", "6", "8", "10"],
            )
        )
        assert r_mc_conf.part_results[0].answer_latex == "4"

        # NOESIS oracle rescue on part (a) + honest abstain on part (b) -> partial_solved
        r_part = solver.solve(
            AnonymousStudentProblem(
                problem_id="part_partial",
                stem="part_partial unknown story",
                parts=[
                    SolverInputPart(label="a", text=r"Differentiate $x^3$ with respect to $x$.", marks=1),
                    SolverInputPart(label="b", text="Explain why an unspecified social model holds.", marks=2),
                ],
            )
        )
        assert r_part.overall_status == "partial_solved"

        # Total abstention
        r_abst = solver.solve(AnonymousStudentProblem(problem_id="all_abstain", stem="all_abstain explain policy"))
        assert r_abst.overall_status == "abstained"

        # Calculus wrong answer flags derivative mismatch + triggers NOESIS conflict rescue when prompt aligns
        r_diff_bad = solver.solve(
            AnonymousStudentProblem(
                problem_id="bad_calc_diff",
                stem=r"bad_calc Differentiate $x^3$ with respect to $x$.",
            )
        )
        assert r_diff_bad.overall_status == "solved_verified"
        assert "3" in r_diff_bad.part_results[0].answer_latex


def test_prometheus_additional_edge_paths_and_grader_abstentions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover server startup timeout & stop-kill path, calculus discrepancy hints, and grader MC/multi-part abstentions."""
    from mie.prometheus import runtime as rt
    from mie.prometheus.solver import _answers_equivalent, _extract_json_payload
    from mie.sapience.world_model import SapienceSolveResult, SolvedPartResult
    from mie.service.blind_coordinator import FrozenBlindSolveRecord, IsolationAttestation
    from mie.service.blind_grader import (
        AuthorMarkingKey,
        ExternalBlindGradingCoordinator,
        PartAuthorKey,
        _single_answer_matches,
    )

    # 1. Server startup timeout -> stop() with wait TimeoutExpired -> kill(), plus string spec & unknown spec
    assert LocalLlamaServerManager("omni-edu-pro-4b").spec.model_key == "omni-edu-pro-4b"
    with pytest.raises(KeyError):
        LocalLlamaServerManager("nonexistent-model-key")
    spec = _dummy_spec(supports_vision=False)
    LocalLlamaServerManager(spec, server_binary=tmp_path / "llama-server.exe", gguf_dir=tmp_path / "gguf").stop()
    srv_bin = tmp_path / "llama-server.exe"
    srv_bin.write_bytes(b"MZ")
    gguf_dir = tmp_path / "gguf"
    gguf_dir.mkdir()
    (gguf_dir / "stub.gguf").write_bytes(b"GGUF")

    class _HangingProc:
        returncode = None
        killed = False
        def poll(self) -> None:
            return None
        def terminate(self) -> None:
            return None
        def wait(self, timeout: float = 1.0) -> int:
            if not self.killed and timeout > 5.0:
                raise rt.subprocess.TimeoutExpired(cmd="llama", timeout=timeout)
            return 0
        def kill(self) -> None:
            self.killed = True

    hang = _HangingProc()
    monkeypatch.setattr(rt.subprocess, "Popen", lambda *a, **kw: hang)
    mgr_to = LocalLlamaServerManager(spec, server_binary=srv_bin, gguf_dir=gguf_dir, port=rt._find_free_loopback_port(), startup_timeout_s=0.1)
    with pytest.raises(TimeoutError, match="did not become healthy"):
        mgr_to.start()
    assert hang.killed is True

    # 2. _extract_json_payload / _coerce_part_dict / _answers_equivalent / _safe_has_cas_noun / MC mismatch fallback cases
    from mie.prometheus.solver import (
        _coerce_part_dict,
        _parse_expr,
        _parse_root_candidates,
        _safe_has_cas_noun,
    )
    assert _parse_expr("not valid math @@@ ###") is None
    assert _safe_has_cas_noun("Derivative(x, x)") is True
    assert _safe_has_cas_noun("ok prose without cas") is False
    assert _coerce_part_dict(123) is not None and _coerce_part_dict([1, 2]) is None
    assert _coerce_part_dict(r"So after simplifying we get $4x$ in the box.")["answer_latex"] == "4x"
    assert _extract_json_payload('```json\n{bad json\n```') is None
    assert _extract_json_payload('```json\n{"ok": 1}\n```\n```json\n{bad json\n```') == {"ok": 1}
    assert _answers_equivalent("", "1") is False
    assert _answers_equivalent("2*x = 6", "6 = 2*x") is True
    assert _answers_equivalent("x = 2", "-x = -2") is True
    assert _answers_equivalent("x", "y = x") is True
    assert _answers_equivalent("y = 3.14159", "3.1416") is True
    assert _answers_equivalent("pi + 1", "not_parseable_@@@") is False
    assert len(_parse_root_candidates("x = 1, , 7", __import__("sympy").Symbol("x"))) == 2

    # 3. Direct deterministic verifier mismatch hints on derivative / indefinite integral / definite integral + boxed fallback in solve
    solver = PrometheusNeuroSymbolicSolver(client=None, enable_self_correction=False, enable_noesis_fusion=False)
    for stem_i, bad, ok in (
        (r"Differentiate $x^3$ with respect to $x$.", "2*x", "3*x^2"),
        (r"Find an antiderivative of $3x^2$.", "x^2", "x^3"),
        (r"Given $f(x) = 3x^2$, evaluate $\int_{0}^{2} f(x) \, dx$.", "10", "8"),
    ):
        g_i = solver.noesis.compiler.compile(AnonymousStudentProblem(problem_id="ch", stem=stem_i))
        o = g_i.obligations[0]
        ok_bad, _, hint_bad = solver._verify_part_deterministically(g_i, o, {"answer_latex": bad}, [])
        ok_good, _, hint_good = solver._verify_part_deterministically(g_i, o, {"answer_latex": ok}, [])
        assert ok_bad is False and hint_bad is not None
        assert ok_good is True and hint_good is None

    # Boxed fallback inside solve() when model emits prose + \boxed{} instead of ```json
    with _StubOpenAIServer(lambda _b, _n: {"choices": [{"finish_reason": "stop", "message": {"content": r"Wait... result is \boxed{4}."}}]}) as srv:
        cli = LocalFoundationClient(_dummy_spec(supports_vision=False, supports_thinking=False), srv.base_url)
        s_box = PrometheusNeuroSymbolicSolver(client=cli, enable_self_correction=False, enable_noesis_fusion=False)
        r_box = s_box.solve(AnonymousStudentProblem(problem_id="box1", stem="What is 2+2?"))
        assert r_box.overall_status == "solved_verified" and r_box.part_results[0].answer_latex == "4"

    # Single-part fallback when model returns keyed `"a"` on single-part `"main"` obligation + _match_mc_option exception guard
    with _StubOpenAIServer(lambda _b, _n: {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"a":{"answer_latex":"5"}}}'}}]}) as srv:
        cli = LocalFoundationClient(_dummy_spec(supports_vision=False, supports_thinking=False), srv.base_url)
        s_one = PrometheusNeuroSymbolicSolver(client=cli, enable_self_correction=False, enable_noesis_fusion=False)
        r_one = s_one.solve(AnonymousStudentProblem(problem_id="one1", stem="Compute 2+3"))
        assert r_one.overall_status == "solved_verified" and r_one.part_results[0].answer_latex == "5"

    with _StubOpenAIServer(lambda _b, _n: {"choices": [{"finish_reason": "stop", "message": {"content": '{"parts":{"main":{"answer_latex":"weird"}}}'}}]}) as srv:
        cli = LocalFoundationClient(_dummy_spec(supports_vision=False, supports_thinking=False), srv.base_url)
        monkeypatch.setattr("mie.prometheus.solver._match_mc_option", lambda *a, **kw: (_ for _ in ()).throw(ValueError("mc err")))
        s_mc_err = PrometheusNeuroSymbolicSolver(client=cli, enable_self_correction=False, enable_noesis_fusion=False)
        r_mc_err = s_mc_err.solve(
            AnonymousStudentProblem(
                problem_id="mcerr1",
                question_type=QuestionType.MULTIPLE_CHOICE,
                stem="Pick best option",
                options=["1", "2", "3", "4", "5"],
            )
        )
        assert r_mc_err.overall_status == "solved_verified"

    # 4. BlindGrader simplified & symbolic intervals, Euler `e`, invalid exprs, MC abstained & multi-part all-abstained paths
    assert _single_answer_matches("(1 + 0, 2 + 3)", None, ["(1, 5)"])[0] is True
    assert _single_answer_matches("0 < k < a + 1", None, ["0 < k < 1 + a"])[0] is True
    assert _single_answer_matches("0 < k < (a + 1)^2", None, ["0 < k < a^2 + 2*a + 1"])[0] is True
    assert _single_answer_matches("e + 1", None, ["e + 1"])[0] is True
    assert _single_answer_matches("bad @@", None, ["also @@@"])[0] is False
    assert _single_answer_matches("pi_bad", 3.14, ["x + 1"])[0] is False
    grader = ExternalBlindGradingCoordinator(
        author_keys={
            "g_mc_abst": AuthorMarkingKey(problem_id="g_mc_abst", exam_name="e", is_mc=True, mc_letter="B", total_marks=1),
            "g_mp_abst": AuthorMarkingKey(
                problem_id="g_mp_abst",
                exam_name="e",
                is_mc=False,
                total_marks=2,
                part_keys={"a": PartAuthorKey(part_label="a", expected_marks=2, expected_answer_expressions=["5"])},
            ),
        }
    )
    att = IsolationAttestation()
    dummy_ir = solver.noesis.compiler.extractor.extract(AnonymousStudentProblem(problem_id="g_ir", stem="x").to_solver_input())
    rec_mc_abst = FrozenBlindSolveRecord(
        request_version="nexus-blind-solve/v1",
        problem_id="g_mc_abst",
        input_sha256="a" * 64,
        prediction_sha256="b" * 64,
        engine_commit="test",
        frozen_at_utc="2026-12-16T00:00:00Z",
        isolation_attestation=att,
        epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
        solve_result=SapienceSolveResult(
            problem_id="g_mc_abst",
            overall_status="solved_verified",
            supported=False,
            all_parts_solved=False,
            reasoning_ir=dummy_ir,
            epistemic_proof_level="abstained_honest",
            epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
            part_results=[SolvedPartResult(label="main", goal_kind="unsupported", status="abstained", abstention_reason="no guess")],
        ),
    )
    rec_mp_abst = FrozenBlindSolveRecord(
        request_version="nexus-blind-solve/v1",
        problem_id="g_mp_abst",
        input_sha256="c" * 64,
        prediction_sha256="d" * 64,
        engine_commit="test",
        frozen_at_utc="2026-12-16T00:00:00Z",
        isolation_attestation=att,
        epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
        solve_result=SapienceSolveResult(
            problem_id="g_mp_abst",
            overall_status="solved_verified",
            supported=True,
            all_parts_solved=False,
            reasoning_ir=dummy_ir,
            epistemic_proof_level="abstained_honest",
            epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
            part_results=[SolvedPartResult(label="a", goal_kind="unsupported", status="abstained", abstention_reason="missing")],
        ),
    )
    manifest_p = tmp_path / "frozen_test.json"
    manifest_p.write_text(
        json.dumps([rec_mc_abst.model_dump(mode="json"), rec_mp_abst.model_dump(mode="json")]),
        encoding="utf-8",
    )
    rep = grader.grade_frozen_manifest(manifest_p)
    assert rep.total_marks_earned == 0.0 and rep.total_questions == 2

    # Trigger _safe_has_cas_noun exception fallback & blind_grader len>2 expression fallback (line 547)
    monkeypatch.setattr("mie.prometheus.solver.has_unevaluated_cas", lambda _x: (_ for _ in ()).throw(RuntimeError("boom")))
    assert _safe_has_cas_noun("plain x^2") is False
    g_fall = ExternalBlindGradingCoordinator(
        author_keys={
            "g_f": AuthorMarkingKey(
                problem_id="g_f",
                exam_name="e",
                is_mc=False,
                total_marks=2,
                part_keys={"a": PartAuthorKey(part_label="a", expected_marks=2, expected_answer_expressions=["7", "unused1", "unused2"])},
            )
        }
    )
    rec_f = rec_mp_abst.model_copy(
        update={
            "problem_id": "g_f",
            "solve_result": SapienceSolveResult(
                problem_id="g_f",
                overall_status="solved_verified",
                supported=True,
                all_parts_solved=True,
                reasoning_ir=dummy_ir,
                epistemic_proof_level="derived_single_path_unverified",
                epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
                part_results=[SolvedPartResult(label="a", goal_kind="unsupported", status="solved_verified", answer_latex="7")],
            ),
        }
    )
    mf = tmp_path / "f2.json"
    mf.write_text(json.dumps([rec_f.model_dump(mode="json")]), encoding="utf-8")
    assert g_fall.grade_frozen_manifest(mf).total_marks_earned == 2.0





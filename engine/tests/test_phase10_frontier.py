"""Offline unit & integration tests for Phase X PEDAGOGY FRONTIER modules & HTTP routes."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import numpy as np
from fastapi.testclient import TestClient

from mie.api.app import create_app
from mie.data.schemas import QuestionType, Subject
from mie.frontier import (
    ClosedLoopExamWorkshop,
    EmbeddingIRTRegressor,
    InstructionalContextTier,
    IntrinsicDifficultyEngine,
    TeacherGradePedagogyEvaluator,
    extract_intrinsic_content_features,
    run_position_randomization_audit,
)
from mie.frontier.closed_loop import ClosedLoopDraftItem
from mie.prometheus import BUILTIN_MODEL_SPECS, LocalFoundationClient, LocalLlamaServerManager, LocalModelSpec
from mie.reasoning.ir import SolverInputPart
from mie.sapience.world_model import AnonymousStudentProblem


class _FrontierStubServer:
    """Loopback-only OpenAI-compatible HTTP stub supporting both `/v1/chat/completions` and `/v1/embeddings`."""

    def __init__(self, chat_fn: Any = None, emb_dim: int = 8) -> None:
        self.chat_fn = chat_fn
        self.emb_dim = emb_dim
        self.calls = 0
        outer = self

        class _H(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                self.send_response(200 if self.path == "/health" else 404)
                self.end_headers()
                if self.path == "/health":
                    self.wfile.write(b'{"status":"ok"}')

            def do_POST(self) -> None:  # noqa: N802
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                outer.calls += 1
                if self.path == "/v1/embeddings":
                    inputs = body.get("input") or []
                    if isinstance(inputs, str):
                        inputs = [inputs]
                    data = []
                    for idx, txt in enumerate(inputs):
                        vec = [float(((len(txt) + k * 7) % 13) - 6) for k in range(outer.emb_dim)]
                        norm = float(np.linalg.norm(vec)) or 1.0
                        data.append({"index": idx, "embedding": [v / norm for v in vec]})
                    raw = json.dumps({"data": data}).encode("utf-8")
                else:
                    res = outer.chat_fn(body, outer.calls) if outer.chat_fn else {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}
                    raw = json.dumps(res).encode("utf-8")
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

    def __enter__(self) -> _FrontierStubServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._srv.shutdown()
        self._srv.server_close()
        self._thread.join(timeout=2.0)


def _stub_spec(*, is_embedding: bool = False) -> LocalModelSpec:
    return LocalModelSpec(
        model_key="stub-emb" if is_embedding else "stub-edu",
        hf_repo="local/stub",
        gguf_filename="stub.gguf",
        license_spdx="Apache-2.0",
        is_embedding=is_embedding,
        supports_thinking=not is_embedding,
    )


def test_runtime_embedding_specs_and_client(tmp_path: Path) -> None:
    assert "qwen3-embedding-0.6b" in BUILTIN_MODEL_SPECS
    assert "phi-4-mini-instruct" in BUILTIN_MODEL_SPECS
    assert "qwen3-8b" in BUILTIN_MODEL_SPECS
    assert BUILTIN_MODEL_SPECS["qwen3-embedding-0.6b"].is_embedding is True

    fake_bin = tmp_path / "llama-server.exe"
    fake_gguf_dir = tmp_path / "gguf"
    fake_gguf_dir.mkdir()
    fake_bin.write_bytes(b"exe")
    (fake_gguf_dir / BUILTIN_MODEL_SPECS["qwen3-embedding-0.6b"].gguf_filename).write_bytes(b"gguf")
    mgr = LocalLlamaServerManager("qwen3-embedding-0.6b", server_binary=fake_bin, gguf_dir=fake_gguf_dir)
    cmd = mgr.build_command()
    assert "--embedding" in cmd and "--pooling" in cmd and "last" in cmd and "--embd-normalize" in cmd

    with _FrontierStubServer(emb_dim=8) as srv:
        cli = LocalFoundationClient(_stub_spec(is_embedding=True), srv.base_url)
        assert cli.embed([]) == []
        vecs = cli.embed(["Find f'(x)", "Solve ln(x)=2"])
        assert len(vecs) == 2 and len(vecs[0]) == 8


def test_intrinsic_difficulty_position_invariance_and_regression() -> None:
    easy = AnonymousStudentProblem(problem_id="e1", marks=1, stem=r"Evaluate $2x + 1$ at $x=3$.")
    hard = AnonymousStudentProblem(
        problem_id="h1",
        subject=Subject.SPECIALIST_MATHEMATICS,
        question_type=QuestionType.EXTENDED_RESPONSE,
        marks=5,
        stem=r"Prove that for parameter $k > 0$, $\int_0^k \ln(x + 1) dx > 0$ using an Argand diagram.",
        parts=[SolverInputPart(label="a", text=r"Show $a > 0$.", marks=2), SolverInputPart(label="b", text=r"Solve $|z - 2i| = 2$.", marks=3)],
    )
    xe, fe = extract_intrinsic_content_features(easy)
    xh, fh = extract_intrinsic_content_features(hard)
    assert "pos_fraction" not in fe and fh["n_complex_ops"] >= 1.0 and fh["subj_is_sm"] == 1.0

    rng = np.random.default_rng(11)
    X = np.vstack([xe, xh] * 10) + rng.normal(0.0, 0.02, size=(20, len(xe)))
    E = np.vstack([np.ones(8) / np.sqrt(8), -np.ones(8) / np.sqrt(8)] * 10) + rng.normal(0.0, 0.03, size=(20, 8))
    y = np.array([0.85, 0.28] * 10, dtype=np.float64)
    grps = [f"g{i % 4}" for i in range(20)]

    reg = EmbeddingIRTRegressor(max_emb_components=4).fit(X, y, E_emb=E, groups=grps)
    reg_rt = EmbeddingIRTRegressor.from_dict(reg.to_dict())
    be, _ = reg_rt.predict_logit(xe, E[0])
    bh, _ = reg_rt.predict_logit(xh, E[1])
    assert bh > be

    # Also test small-sample (<4) and content-only (no embedding) branches
    reg_small = EmbeddingIRTRegressor().fit(X[:2], y[:2])
    assert reg_small.is_fitted
    eng_off = IntrinsicDifficultyEngine(regressor=reg_rt)
    rep_e = eng_off.assess(easy, precomputed_embedding=E[0])
    rep_h = eng_off.assess(hard, precomputed_embedding=E[1])
    assert rep_e.predicted_facility > rep_h.predicted_facility
    assert rep_e.position_invariant is True

    # Position randomization test: shuffling position_fraction causes zero prediction change!
    audit_items = [
        {"problem": easy, "true_facility": 0.85, "position_fraction": 0.1},
        {"problem": hard, "true_facility": 0.28, "position_fraction": 0.9},
        {"problem": easy, "true_facility": 0.82, "position_fraction": 0.2},
        {"problem": hard, "true_facility": 0.31, "position_fraction": 0.8},
    ]
    rand_res = run_position_randomization_audit(
        audit_items,
        lambda rows: [eng_off.assess(r["problem"]).predicted_facility for r in rows],
        n_seeds=5,
    )
    assert rand_res["strictly_position_invariant"] is True and rand_res["delta_r_mean"] == 0.0

    # Live stub LLM + embedding integration
    def _chat_fn(_b: dict[str, Any], _n: int) -> dict[str, Any]:
        return {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps({
                            "cognitive_reasoning_depth": 4.5,
                            "computational_burden": 3.0,
                            "conceptual_thinking_burden": 4.5,
                            "multi_step_synthesis_load": 4.0,
                            "cross_topic_integration": 3.5,
                            "prerequisite_dependencies": ["Complex Argand plane", "Integration by substitution"],
                            "expected_minutes": 8.0,
                            "common_failure_points": ["Missing domain check"],
                            "estimated_cohort_facility_pct": 32.0,
                        })
                    },
                }
            ]
        }

    with _FrontierStubServer(chat_fn=_chat_fn, emb_dim=8) as srv:
        eng_live = IntrinsicDifficultyEngine(
            chat_client=LocalFoundationClient(_stub_spec(is_embedding=False), srv.base_url),
            emb_client=LocalFoundationClient(_stub_spec(is_embedding=True), srv.base_url),
            regressor=reg_rt,
        )
        rep_live = eng_live.assess(hard)
        assert rep_live.calibration_method == "frontier_embedding_llm_intrinsic_fusion"
        assert rep_live.llm_intrinsic_facility == 0.32 and rep_live.computational_vs_thinking_ratio == 1.5


def test_ten_dim_pedagogy_evaluator_distinguishes_math_valid_vs_flawed() -> None:
    ev = TeacherGradePedagogyEvaluator(client=None)

    # 1. Clean Specialist Mathematics exam item must NOT fail VCE Methods syllabus guard!
    sm_clean = AnonymousStudentProblem(
        problem_id="sm_ok",
        subject=Subject.SPECIALIST_MATHEMATICS,
        question_type=QuestionType.SHORT_ANSWER,
        marks=3,
        stem=r"Use de Moivre's theorem on an Argand diagram to solve $z^3 = 8i$.",
    )
    r_sm = ev.evaluate(sm_clean, grade_level="VCE Year 12 Specialist Mathematics", intended_tier=InstructionalContextTier.VCE_FORMAL_EXAM)
    assert r_sm.verdict == "publishable" and r_sm.pedagogically_acceptable is True

    # 2. Mathematically VALID yet PEDAGOGICALLY FLAWED traps:
    traps = [
        ("Year 7", AnonymousStudentProblem(problem_id="t_y7", marks=2, stem=r"Differentiate $\ln(x^2+1)$ and find its integral.")),
        ("Year 12 VCE", AnonymousStudentProblem(problem_id="t_bloat", marks=6, stem=r"Evaluate $2^3 + 4$.")),
        (
            "Year 12 VCE",
            AnonymousStudentProblem(
                problem_id="t_dup_mc",
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"Find area of square side $2$:",
                options=[
                    "A. 4",
                    "B. 4",
                    "C. -9",
                    "D. 9900",
                ],
            ),
        ),
        ("Year 12 VCE", AnonymousStudentProblem(problem_id="t_scaff", question_type=QuestionType.EXTENDED_RESPONSE, marks=10, stem=r"Find all tangent intersections, areas and parameter bounds of $x e^{-k x^2}$.")),
    ]
    for g, prob in traps:
        rep = ev.evaluate(prob, grade_level=g)
        assert rep.mathematically_valid is True and rep.pedagogically_acceptable is False
        assert rep.verdict == "rejected_pedagogical_defect"

    # 3. Stub LLM overridden when deterministic pedagogical trap is present
    with _FrontierStubServer(
        chat_fn=lambda _b, _n: {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps({
                            "curriculum_alignment": 4.9,
                            "mathematical_validity": 4.9,
                            "cognitive_demand": 4.5,
                            "educational_value": 4.8,
                            "distractor_quality": 4.8,
                            "question_discrimination": 4.5,
                            "mark_allocation": 4.9,
                            "scaffolding_quality": 4.8,
                            "exam_authenticity": 4.9,
                            "age_appropriateness": 4.9,
                            "instructional_tier": "foundational_practice",
                            "pedagogically_acceptable": True,
                            "defects": [],
                            "revisions": [],
                            "rationale": "Over-optimistic LLM",
                        })
                    },
                }
            ]
        }
    ) as srv:
        ev_live = TeacherGradePedagogyEvaluator(client=LocalFoundationClient(_stub_spec(), srv.base_url))
        rep_ov = ev_live.evaluate(traps[0][1], grade_level="Year 7")
        assert rep_ov.verdict == "rejected_pedagogical_defect" and rep_ov.scores.age_appropriateness <= 1.5


def test_closed_loop_workshop_exports_and_http_routes(tmp_path: Path) -> None:
    workshop = ClosedLoopExamWorkshop()
    bad_pdf = AnonymousStudentProblem(
        problem_id="pdf_bad",
        marks=3,
        stem=r"Continuous random variable $X$ has probability density function $f(x) = k x^2$ for $x \ge 0$. Find $k$.",
    )
    good_pdf = AnonymousStudentProblem(
        problem_id="pdf_good",
        marks=3,
        stem=r"Continuous random variable $X$ has probability density function $f(x) = k x^2$ for $0 \le x \le 2$.",
        parts=[SolverInputPart(label="a", text=r"Show $k = 3/8$.", marks=2), SolverInputPart(label="b", text=r"Find $\mathrm{E}(X)$.", marks=1)],
    )
    pack = workshop.run_pack(
        track_id="t_pack",
        title="Sample Workshop",
        subtitle="Audit Check",
        items=[
            ClosedLoopDraftItem(
                draft_id="D1",
                grade_level="VCE Year 12 Mathematical Methods",
                initial_draft=bad_pdf,
                revised_candidate=good_pdf,
                teacher_marking_guide=["M1+A1: k=3/8", "A1: E(X)=3/2"],
                worked_solution="k=3/8, E(X)=3/2.",
            )
        ],
    )
    assert pack.publishable_before == 0 and pack.publishable_after == 1 and pack.mean_score_delta > 0.0
    md_p, html_p = ClosedLoopExamWorkshop.export_pack(pack, tmp_path / "out", "sample_exam")
    assert md_p.exists() and html_p.exists() and "D1" in md_p.read_text(encoding="utf-8")

    # Test new FastAPI `/v1/frontier/*` routes
    app = create_app(db_path=str(tmp_path / "c.db"), mem_db_path=str(tmp_path / "m.db"), use_sandbox=False)
    headers = {"Authorization": "Bearer dev-teacher-a"}
    q_payload = {
        "problem_id": "http_f1",
        "subject": "Mathematical Methods",
        "question_type": "short answer",
        "marks": 3,
        "student_text": r"Find the gradient of $y = x e^{2x}$ at $x = 0$.",
    }
    with TestClient(app) as tc:
        r_diff = tc.post("/v1/frontier/intrinsic-difficulty", json=q_payload, headers=headers)
        assert r_diff.status_code == 200
        assert r_diff.json()["payload"]["intrinsic_difficulty"]["position_invariant"] is True

        r_ped = tc.post(
            "/v1/frontier/evaluate-pedagogy",
            json={"question": q_payload, "grade_level": "Year 7", "intended_tier": "foundational_practice"},
            headers=headers,
        )
        assert r_ped.status_code == 200
        assert r_ped.json()["payload"]["pedagogy_evaluation"]["verdict"] == "rejected_pedagogical_defect"

        r_bad = tc.post(
            "/v1/frontier/evaluate-pedagogy",
            json={"question": q_payload, "intended_tier": "nonexistent_tier"},
            headers=headers,
        )
        assert r_bad.status_code == 400


def test_frontier_branch_edges_and_bounded_pdf_regression(monkeypatch: Any, tmp_path: Path) -> None:
    """Cover bounded PDF Pr(X>1) non-false-positive, year/mark traps, and VRAM guard branches."""
    from mie.sophia.exam_evaluator import CasSolvabilityPrecheck

    pre = CasSolvabilityPrecheck()
    bounded_pdf = AnonymousStudentProblem(
        problem_id="bounded_pdf",
        question_type=QuestionType.EXTENDED_RESPONSE,
        marks=4,
        stem=r"A continuous random variable $X$ has probability density function $f(x) = k x^2$ for $0 \le x \le 2$, and $0$ elsewhere.",
        parts=[SolverInputPart(label="a", text=r"Show $k = 3/8$.", marks=2), SolverInputPart(label="b", text=r"Find $\Pr(X > 1)$.", marks=2)],
    )
    assert pre.check(bounded_pdf).improper_pdf_divergent is False

    ev = TeacherGradePedagogyEvaluator(client=None)
    # Year 9 & Year 10 age-mismatch guards
    y9_calc = AnonymousStudentProblem(problem_id="y9c", marks=2, stem=r"Differentiate $f(x) = e^{2x}$ using the chain rule.")
    y10_de = AnonymousStudentProblem(problem_id="y10d", marks=3, stem=r"Solve a differential equation with Euler's method on an Argand diagram.")
    assert ev.evaluate(y9_calc, grade_level="Year 9").verdict == "rejected_pedagogical_defect"
    assert ev.evaluate(y10_de, grade_level="Year 10").verdict == "rejected_pedagogical_defect"

    # Under-marked 4-part, circular show-that, Year 8 6dp decimal, trivial power-rule 5-mark drill
    under_4 = AnonymousStudentProblem(
        problem_id="u4",
        question_type=QuestionType.EXTENDED_RESPONSE,
        marks=2,
        stem="Consider $f(x)=x^2$.",
        parts=[SolverInputPart(label=c, text="Do step.", marks=0) for c in ("a", "b", "c", "d")],
    )
    circ = AnonymousStudentProblem(problem_id="circ", marks=2, stem="Show that x=3 and hence find the same x.")
    y8_dec = AnonymousStudentProblem(problem_id="y8d", marks=2, stem=r"Calculate $e^{1.5}$ correct to 6 decimal places.")
    drill = AnonymousStudentProblem(problem_id="drl", marks=5, stem="Differentiate x^7.")
    for p, gl in ((under_4, "Year 12 VCE"), (circ, "Year 12 VCE"), (y8_dec, "Year 8"), (drill, "Year 12 VCE")):
        assert ev.evaluate(p, grade_level=gl).verdict == "rejected_pedagogical_defect"

    # Auto VRAM guard branches in runtime.py
    fake_bin = tmp_path / "llama-server.exe"
    fake_bin.write_bytes(b"exe")
    fake_gguf_dir = tmp_path / "gguf"
    fake_gguf_dir.mkdir()
    big_gguf = fake_gguf_dir / BUILTIN_MODEL_SPECS["qwen3-8b"].gguf_filename
    big_gguf.write_bytes(b"\x00" * (4 * 1024 * 1024))  # 4 MiB test file

    # Force model_mb > free_mib using monkeypatch on Path.stat or query_gpu_memory_mib
    import mie.prometheus.runtime as rt

    monkeypatch.setattr(rt, "query_gpu_memory_mib", lambda: (7000, 1000))
    orig_stat = Path.stat

    class _FakeStat:
        def __init__(self, st_size: int) -> None:
            self.st_size = st_size

    def _fake_stat(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self == big_gguf:
            return _FakeStat(4_500 * 1024 * 1024)
        return orig_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", _fake_stat)
    mgr_cpu = LocalLlamaServerManager("qwen3-8b", server_binary=fake_bin, gguf_dir=fake_gguf_dir)
    mgr_cpu.build_command()
    assert mgr_cpu.effective_gpu_layers == 0

    monkeypatch.setattr(rt, "query_gpu_memory_mib", lambda: (5000, 3000))
    mgr_part = LocalLlamaServerManager("qwen3-8b", server_binary=fake_bin, gguf_dir=fake_gguf_dir)
    mgr_part.build_command()
    assert 0 < mgr_part.effective_gpu_layers < 99


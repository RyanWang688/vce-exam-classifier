"""Offline unit & integration tests for Phase XI Autonomous Exam Studio (`mie.studio`)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import numpy as np

from mie.data.schemas import Subject
from mie.frontier.intrinsic_difficulty import extract_intrinsic_content_features
from mie.frontier.pedagogy_evaluator import InstructionalContextTier
from mie.prometheus import LocalFoundationClient, LocalModelSpec
from mie.reasoning.ir import SolverInputPart
from mie.sapience.world_model import AnonymousStudentProblem
from mie.sophia.exam_evaluator import CasSolvabilityCheckResult
from mie.studio import (
    EXAM_STUDIO_SPECS,
    AutonomousExamStudio,
    MathVisualSpec,
    MultiModelSpecialistScheduler,
    SubjectSpecificIRTCalibrator,
    compute_vcaa_standards_from_dev_bank,
    publish_separated_exam_pdfs,
    render_math_visual_svg,
)
from mie.studio.autonomous_loop import (
    _build_generation_prompt,
    _build_revision_prompt,
    _classify_failure_root_cause,
    _extra_blueprint_defects,
    _parse_author_json,
)
from mie.studio.scheduler import (
    AuthorDraftPayload,
    IndependentVerificationResult,
    _answers_mathematically_equivalent,
    _mc_answer_matches,
    _parse_lenient_json_dict,
    check_anti_inflation_tier,
    extract_symbolic_cognitive_features,
    facility_logit_prior_note,
    query_gpu_free_vram_mib,
    wait_for_gpu_vram,
)
from mie.vcaa.intelligence import ExamMode


class _StudioStubServer:
    """Loopback HTTP server stub driving deterministic drafting, blind verification, revision & audit."""

    def __init__(self, emb_dim: int = 8) -> None:
        self.emb_dim = emb_dim
        self.calls = 0
        self.revisions_triggered = 0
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
                        vec = [float(((len(txt) + k * 5) % 11) - 5) for k in range(outer.emb_dim)]
                        norm = float(np.linalg.norm(vec)) or 1.0
                        data.append({"index": idx, "embedding": [v / norm for v in vec]})
                    raw = json.dumps({"data": data}).encode("utf-8")
                else:
                    msg_txt = json.dumps(body.get("messages") or [])
                    if "You are revising a mathematics exam item" in msg_txt:
                        outer.revisions_triggered += 1
                        # Autonomous revision fixes the initially flawed mark/answer/visual into clean valid draft!
                        content = json.dumps({
                            "stem": "Consider the function $f(x) = x^2 - 4x + 3$.",
                            "parts": [
                                {"label": "a", "text": "Differentiate $f(x)$.", "marks": 1},
                                {"label": "b", "text": "Find the $x$-coordinate of the turning point.", "marks": 3},
                            ],
                            "options": [],
                            "expected_final_answers": {"a": "2x - 4", "b": "2"},
                            "worked_solution": "(a) f'(x)=2x-4. (b) Setting 2x-4=0 gives x=2.",
                            "alternative_solution": "Complete the square: (x-2)^2 - 1 gives vertex at x=2.",
                            "marking_guide": ["M1: f'(x)=2x-4", "A1+A2: x=2"],
                            "common_student_errors": ["Sign error on turning point"],
                            "visual_spec": {
                                "kind": "function_plot",
                                "title": "y = x^2 - 4x + 3",
                                "expr": "x**2 - 4*x + 3",
                                "x_min": -1.0,
                                "x_max": 5.0,
                                "y_min": -2.0,
                                "y_max": 6.0,
                            },
                        })
                    elif "You are authoring ONE original" in msg_txt:
                        # Intentionally emit a flawed initial draft (wrong answer for `a`) on slot 1 so revision triggers!
                        content = json.dumps({
                            "stem": "Consider $f(x) = x^2 - 4x + 3$.",
                            "parts": [
                                {"label": "a", "text": "Differentiate $f(x)$.", "marks": 1},
                                {"label": "b", "text": "Find the turning point x-coordinate.", "marks": 3},
                            ],
                            "options": [],
                            "expected_final_answers": {"a": "2x + 99", "b": "2"},
                            "worked_solution": "Draft with intentional sign/arithmetic slip on (a).",
                            "marking_guide": ["M1: f'(x)", "A1: x=2"],
                            "common_student_errors": ["Sign error"],
                            "visual_spec": None,
                        })
                    elif "Classify strictly into one tier" in msg_txt:
                        content = json.dumps({"tier": "vce_formal_exam", "grade_appropriate": True, "note": "Matches VCE level"})
                    elif "Independently solve this Australian mathematics problem" in msg_txt:
                        # Blind solver sees ONLY stem/parts and computes the true derivative 2x - 4 (catching author's 2x + 99!)
                        content = json.dumps({"abstained": False, "answers": {"a": "2x - 4", "b": "2"}, "working": "f'(x)=2x-4=0 => x=2"})
                    else:
                        content = json.dumps({
                            "curriculum_alignment": 4.6,
                            "mathematical_validity": 4.8,
                            "cognitive_demand": 4.0,
                            "educational_value": 4.5,
                            "distractor_quality": 4.5,
                            "question_discrimination": 4.2,
                            "mark_allocation": 4.5,
                            "scaffolding_quality": 4.6,
                            "exam_authenticity": 4.6,
                            "age_appropriateness": 4.8,
                            "instructional_tier": "vce_formal_exam",
                            "pedagogically_acceptable": True,
                            "defects": [],
                            "revisions": [],
                            "rationale": "Well-structured problem.",
                        })
                    raw = json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": content}}]}).encode("utf-8")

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

    def __enter__(self) -> _StudioStubServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._srv.shutdown()
        self._srv.server_close()
        self._thread.join(timeout=2.0)


def test_subject_irt_calibrator_and_anti_inflation_guard() -> None:
    p_mm = AnonymousStudentProblem(problem_id="mm1", subject=Subject.MATHEMATICAL_METHODS, marks=3, stem=r"Differentiate $x^2 e^x$.")
    p_sm = AnonymousStudentProblem(problem_id="sm1", subject=Subject.SPECIALIST_MATHEMATICS, marks=5, stem=r"Prove $|z-2i|=2$ on Argand diagram for $z \in C$.")
    p_gm = AnonymousStudentProblem(problem_id="gm1", subject=Subject.GENERAL_MATHEMATICS, marks=1, stem="Find the transition matrix state $S_2$.")

    rng = np.random.default_rng(19)
    probs = [p_mm, p_sm, p_gm] * 6
    items = [
        {"problem_id": f"id_{i}", "paper_id": f"p_{i % 4}", "subject": pr.subject.value, "true_facility": [0.60, 0.42, 0.78][i % 3], "problem": pr}
        for i, pr in enumerate(probs)
    ]
    X = np.vstack([extract_intrinsic_content_features(it["problem"])[0] for it in items]) + rng.normal(0.0, 0.01, size=(len(items), 36))
    E = rng.normal(0.0, 1.0, size=(len(items), 8))
    E = E / np.linalg.norm(E, axis=1, keepdims=True)

    cal = SubjectSpecificIRTCalibrator().fit(items, X, E)
    cal_rt = SubjectSpecificIRTCalibrator.from_dict(cal.to_dict())
    r_mm = cal_rt.predict(p_mm, E[0], grade_level="Year 12 VCE")
    r_y7 = cal_rt.predict(p_mm, E[0], grade_level="Year 7")
    assert 0.05 <= r_mm["predicted_facility"] <= 0.98 and r_y7["predicted_facility"] >= r_mm["predicted_facility"]

    # Anti-inflation: 1-mark drill cannot remain `high_discrimination_challenge`
    drill = AnonymousStudentProblem(problem_id="drill", marks=1, stem="Evaluate $2 + 3$.")
    tier_out, msg = check_anti_inflation_tier(drill, InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE)
    assert tier_out == InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION and msg is not None

    real_chal = AnonymousStudentProblem(
        problem_id="chal",
        marks=6,
        stem="Prove that for parameter $k > 0$, a unique solution exists.",
        parts=[SolverInputPart(label="a", text="Prove bound.", marks=2), SolverInputPart(label="b", text="Find $k$.", marks=4)],
    )
    tier_ok, msg_ok = check_anti_inflation_tier(real_chal, InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE)
    assert tier_ok == InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE and msg_ok is None


def test_svg_visual_renderers_cover_all_six_diagram_types() -> None:
    specs = [
        MathVisualSpec(kind="function_plot", title="Cubic", expr="x**3 - 3*x", x_min=-2.5, x_max=2.5, y_min=-4.0, y_max=4.0),
        MathVisualSpec(kind="shaded_area", title="Definite Integral", expr="4 - x**2", x_min=-2.5, x_max=2.5, y_min=-1.0, y_max=5.0, shade_a=0.0, shade_b=2.0),
        MathVisualSpec(kind="argand_circle", title="Argand Locus", center_re=1.0, center_im=2.0, radius=2.0),
        MathVisualSpec(kind="right_triangle", title="Cliff Elevation", tri_base_label="35 m", tri_height_label="h", tri_hyp_label="d", tri_angle_label="28°"),
        MathVisualSpec(kind="normal_curve", title="Normal Distribution", norm_mu=100.0, norm_sigma=15.0, shade_a=85.0, shade_b=130.0),
        MathVisualSpec(kind="data_table", title="Two-Way Table", table_headers=["Group", "Pass", "Fail"], table_rows=[["A", "12", "3"], ["B", "9", "6"]]),
    ]
    for sp_v in specs:
        rendered = render_math_visual_svg(sp_v)
        assert "<figure class='math-visual'>" in rendered
        if sp_v.kind == "data_table":
            assert "<table class='data-tbl'>" in rendered
        else:
            assert "<svg " in rendered and "</svg>" in rendered
    assert render_math_visual_svg(None) == ""


def test_autonomous_loop_blind_rejection_revision_and_separated_pdfs(tmp_path: Path) -> None:
    spec = EXAM_STUDIO_SPECS["vce_mm_exam1"]
    slot_subset = [spec.slots[0]]  # 4m extended response slot
    stub_emb = LocalModelSpec(model_key="qwen3-embedding-0.6b", hf_repo="local", gguf_filename="e.gguf", license_spdx="Apache-2.0", is_embedding=True)
    stub_phi = LocalModelSpec(model_key="phi-4-mini-instruct", hf_repo="local", gguf_filename="p.gguf", license_spdx="MIT")
    stub_omni = LocalModelSpec(model_key="omni-edu-pro-4b", hf_repo="local", gguf_filename="o.gguf", license_spdx="Apache-2.0", supports_thinking=True)
    stub_qwen = LocalModelSpec(model_key="qwen3-8b", hf_repo="local", gguf_filename="q.gguf", license_spdx="Apache-2.0", supports_thinking=True)

    bank_e = np.eye(8, dtype=np.float64)[:4]
    with _StudioStubServer(emb_dim=8) as srv:
        clients = {
            "qwen3-embedding-0.6b": LocalFoundationClient(stub_emb, srv.base_url),
            "phi-4-mini-instruct": LocalFoundationClient(stub_phi, srv.base_url),
            "omni-edu-pro-4b": LocalFoundationClient(stub_omni, srv.base_url),
            "qwen3-8b": LocalFoundationClient(stub_qwen, srv.base_url),
        }
        sched = MultiModelSpecialistScheduler(bank_embeddings=bank_e, bank_ids=["b0", "b1", "b2", "b3"], clients_override=clients)
        studio = AutonomousExamStudio(scheduler=sched, max_revisions=2)
        res = studio.build_exam(spec, seed=42, slots_subset=slot_subset)

        assert srv.revisions_triggered == 1
        tr = res.items[0]
        # Round 1 caught author's wrong derivative ("2x + 99" != "2x - 4"); autonomous revision fixed it to verified & publishable!
        assert tr.before_math_status == "math_mismatch_rejected"
        assert tr.after_math_status == "independently_verified"
        assert tr.after_ped_verdict == "publishable"
        assert tr.revision_count == 1
        assert tr.final_author.worked_solution != "" and tr.final_author.alternative_solution != ""

        pub = publish_separated_exam_pdfs(spec, res, tmp_path / "pdfs", "unit_mm1")
        stu_html = Path(pub["student_html"]).read_text(encoding="utf-8")
        tch_html = Path(pub["teacher_html"]).read_text(encoding="utf-8")
        assert "Worked Solution:" not in stu_html and "Marking Rubric:" not in stu_html
        assert "Worked Solution:" in tch_html and "Alternative Method:" in tch_html and "independently_verified" in tch_html
        if pub["pdfs_rendered"] == "True":
            assert Path(pub["student_pdf"]).read_bytes().startswith(b"%PDF-")
            assert Path(pub["teacher_pdf"]).read_bytes().startswith(b"%PDF-")


def test_lenient_latex_json_str_list_and_multiroot_equivalence() -> None:
    # Unescaped LaTeX + literal newline + string marking_guide + truncated trailing closing brace
    raw_bad = (
        '{\n'
        '  "stem": "Evaluate $\\int_0^2 (2x - x^2) dx$ and solve $f(x)=3$.",\n'
        '  "parts": [{"label": "a", "text": "Compute area.", "marks": 2}],\n'
        '  "expected_final_answers": {"a": "\\frac{4}{3}"},\n'
        '  "worked_solution": "Line 1\nLine 2 \\theta + \\times",\n'
        '  "marking_guide": "M1: setup; A1: \\frac{4}{3}",\n'
        '  "common_student_errors": "Missing limits"'
    )
    parsed = _parse_lenient_json_dict(raw_bad)
    assert parsed["expected_final_answers"]["a"] == r"\frac{4}{3}"

    spec = EXAM_STUDIO_SPECS["vce_mm_exam1"]
    draft = _parse_author_json(raw_bad, spec, spec.slots[0], origin="test")
    assert draft.marking_guide == ["M1: setup", r"A1: \frac{4}{3}"]
    assert draft.common_student_errors == ["Missing limits"]

    # Multi-root equivalence preserves wrong-root and incomplete-root rejection, and preserves coordinates
    assert _answers_mathematically_equivalent(r"x = 2 \text{ and } x = 4", "2, 4")[0] is True
    assert _answers_mathematically_equivalent("2, 5", "2, 4")[0] is False
    assert _answers_mathematically_equivalent("2", "2, 4")[0] is False
    assert _answers_mathematically_equivalent("(0, 2)", "(0, 2)")[0] is True
    assert _answers_mathematically_equivalent("(0, 2)", "(2, 0)")[0] is False
    assert _answers_mathematically_equivalent(r"\frac{\pi}{6}, \frac{5\pi}{6}", r"\frac{\pi}{6}, \frac{5\pi}{6}")[0] is True
    assert _answers_mathematically_equivalent(r"\frac{\pi}{6}", r"\pi/6")[0] is True
    assert _answers_mathematically_equivalent(r"\mathbb{R}", r"\mathbb{R}")[0] is True
    assert _answers_mathematically_equivalent(
        r"\frac{\binom{10}{4} \cdot 5^6}{\sum_{k=2}^{10} \binom{10}{k} \cdot 5^{10-k}}",
        r"\frac{\binom{10}{4} \cdot 5^6}{\sum_{k=2}^{10} \binom{10}{k} \cdot 5^{10-k}}",
    )[0] is True
    assert _answers_mathematically_equivalent(
        r"f^{-1}(x) = \sqrt{x - 6} + 2, \quad \text{domain: } [6, 31]",
        r"Domain of $f^{-1}$ is $[6, 31]$, $f^{-1}(x) = 2 + \sqrt{x-6}$",
    )[0] is True
    assert _answers_mathematically_equivalent(r"\frac{\pi}{6}", r"\frac{\pi}{3}")[0] is False

    # 0-mark sub-part caught cleanly by blueprint validator
    zero_part = draft.model_copy(
        update={
            "problem": draft.problem.model_copy(
                update={"parts": [SolverInputPart(label="a", text="Q", marks=4), SolverInputPart(label="b", text="Zero", marks=0)]}
            )
        }
    )
    errs = _extra_blueprint_defects(spec.slots[0], zero_part)
    assert any("0 marks" in e for e in errs)

    # MC option-value resolution + ambiguous duplicate distractor rejection
    mc_opts = ["A. $2x$", "B. $3x$", "C. $4x$", "D. $5x$", "E. $6(2x - 1)^2$"]
    assert _mc_answer_matches("6(2x - 1)^2", "E", mc_opts)[0] is True
    assert _mc_answer_matches("E", "E", mc_opts)[0] is True
    assert _mc_answer_matches("cos(x)", "C", ["A. 1", "B. 2", "C. sin(x)", "D. 0", "E. -1"])[0] is False
    assert _mc_answer_matches("3.5", "C", ["A. 3.5", "B. 4.2", r"C. \frac{7}{2}", "D. 1", "E. 2"])[0] is False

    # MC multi-key expected_final_answers flagged by blueprint validator
    mc_slot = EXAM_STUDIO_SPECS["vce_mm_exam2"].slots[0]
    bad_mc = draft.model_copy(
        update={
            "slot_id": mc_slot.slot_id,
            "question_type": mc_slot.question_type,
            "marks": mc_slot.marks,
            "problem": draft.problem.model_copy(update={"question_type": mc_slot.question_type, "marks": 1, "parts": [], "options": mc_opts}),
            "expected_final_answers": {"a": "A", "b": "B"},
        }
    )
    mc_errs = _extra_blueprint_defects(mc_slot, bad_mc)
    assert any("single answer key" in e for e in mc_errs)


def test_studio_standards_visual_prompts_and_timeout_guards(tmp_path: Path) -> None:
    # 1. Empirical VCAA Dev standards aggregator filters non-dev items cleanly
    bank_dir = tmp_path / "bank"
    bank_dir.mkdir()
    (bank_dir / "mm_dev.bank.json").write_text(
        json.dumps(
            {
                "paper": {"subject": "Mathematical Methods"},
                "questions": [
                    {"split": "dev", "facility": 0.72, "has_figure": True},
                    {"split": "dev", "facility": 0.50, "has_figure": False},
                    {"split": "dev", "facility": 0.30, "images": ["f.png"]},
                    {"split": "val", "facility": 0.99, "has_figure": False},
                ],
            }
        ),
        encoding="utf-8",
    )
    std_out = tmp_path / "vcaa_std.json"
    std = compute_vcaa_standards_from_dev_bank(bank_dir, save_path=std_out)
    mm_std = std["subjects"]["Mathematical Methods"]
    assert mm_std["dev_count"] == 3 and mm_std["high_discrimination_lt_0_35_count"] == 1
    assert std_out.exists()

    # 2. SubjectSpecificIRTCalibrator subject head activation (>=45 items, >=3 papers) + K-12 tiers
    p_gm = AnonymousStudentProblem(problem_id="gm", subject=Subject.GENERAL_MATHEMATICS, marks=2, stem="Find $S_2$.")
    X_gm = np.tile(extract_intrinsic_content_features(p_gm)[0], (48, 1))
    rng = np.random.default_rng(7)
    X_gm = X_gm + rng.normal(0.0, 0.02, size=X_gm.shape)
    E_gm = rng.normal(0.0, 1.0, size=(48, 8))
    E_gm = E_gm / np.linalg.norm(E_gm, axis=1, keepdims=True)
    gm_items = [
        {"problem_id": f"g_{i}", "paper_id": f"p_{i % 4}", "subject": Subject.GENERAL_MATHEMATICS.value, "true_facility": 0.4 + 0.3 * (i % 2), "problem": p_gm}
        for i in range(48)
    ]
    cal = SubjectSpecificIRTCalibrator().fit(gm_items, X_gm, E_gm)
    assert Subject.GENERAL_MATHEMATICS.value in cal.by_subject
    assert cal.predict(p_gm, E_gm[0], grade_level="Year 9")["predicted_facility"] > 0.0
    assert cal.predict(p_gm, E_gm[0], grade_level="Year 10")["predicted_facility"] > 0.0

    # 3. Generation & revision prompt variants for visual kinds + SM CAS exemption + graceful timeout fallback
    for spec_k, slot_i in [("vce_mm_exam2", 0), ("vce_sm_comprehensive", 4), ("vce_sm_comprehensive", 2), ("k12_year9", 1), ("vce_mm_exam2", 20)]:
        sp = EXAM_STUDIO_SPECS[spec_k]
        sl = sp.slots[min(slot_i, len(sp.slots) - 1)]
        gp = _build_generation_prompt(sp, sl, seed=101)
        assert sl.slot_id in gp
        prior = _parse_author_json('{"stem": "Q?", "parts": [], "expected_final_answers": {"main": "1"}}', sp, sl, origin="u")
        rp = _build_revision_prompt(sp, sl, prior, ["Missing visual"], ["Add plot"], [])
        assert sl.slot_id in rp

    # Graceful exception/timeout resilience on blind solver & author chat
    class _BrokenClient:
        spec = LocalModelSpec(model_key="broken", hf_repo="local", gguf_filename="x.gguf", license_spdx="MIT", supports_thinking=False)
        timeout_s = 10.0

        def chat(self, *args: object, **kwargs: object) -> object:
            raise TimeoutError("simulated timeout")

    assert AutonomousExamStudio._safe_author_chat(_BrokenClient(), "hi", system_prompt="sys", temperature=0.0) == ""  # type: ignore[arg-type]
    sched = MultiModelSpecialistScheduler(clients_override={"qwen3-8b": _BrokenClient()})  # type: ignore[dict-item]
    sm_draft = AuthorDraftPayload(
        slot_id="SM-T1",
        origin="t",
        grade_level="VCE Specialist",
        subject=Subject.SPECIALIST_MATHEMATICS,
        question_type=EXAM_STUDIO_SPECS["vce_sm_comprehensive"].slots[0].question_type,
        marks=3,
        intended_tier=InstructionalContextTier.VCE_FORMAL_EXAM,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        problem=AnonymousStudentProblem(
            problem_id="SM-T1",
            subject=Subject.SPECIALIST_MATHEMATICS,
            marks=3,
            stem=r"Evaluate $\int z \, dz$ with complex $z \in \mathbb{C}$.",
        ),
        expected_final_answers={"main": "1"},
    )
    vr_l, rep_l = sched.batch_independent_verify_and_audit([sm_draft])
    assert vr_l[0].status == "unverifiable_abstained" and rep_l[0].verdict == "revision_required"

    # CAS divergent-PDF precheck blocks impossible continuous PDF before blind solver call
    bad_pdf = sm_draft.model_copy(
        update={
            "subject": Subject.MATHEMATICAL_METHODS,
            "problem": AnonymousStudentProblem(
                problem_id="CAS-BAD",
                subject=Subject.MATHEMATICAL_METHODS,
                marks=3,
                stem=r"A continuous random variable has probability density function $f(x) = k x$ for $x \ge 0$ and $0$ otherwise.",
            ),
        }
    )
    vr_cas, _ = sched.batch_independent_verify_and_audit([bad_pdf])
    assert vr_cas[0].status == "cas_defect_rejected"

    # JSON-repair retry in _draft_batch / _revise_batch + originality & grade-level mismatch guard in _audit_stage
    class _SeqClient:
        spec = LocalModelSpec(model_key="seq", hf_repo="local", gguf_filename="s.gguf", license_spdx="MIT", supports_thinking=False)

        def __init__(self, responses: list[str]) -> None:
            self._q = list(responses)

        def embed(self, texts: list[str]) -> list[list[float]]:
            return [[1.0] + [0.0] * 7 for _ in texts]

        def chat(self, *args: object, **kwargs: object) -> Any:
            txt = self._q.pop(0) if self._q else "{}"
            return type("_R", (), {"content": txt})()

    sp1 = EXAM_STUDIO_SPECS["vce_mm_exam1"]
    sl1 = sp1.slots[0]
    good_json = json.dumps({
        "stem": "Let $f(x) = x^2$.",
        "parts": [{"label": "a", "text": "Differentiate $f(x)$.", "marks": 2}, {"label": "b", "text": "Find $f'(1)$.", "marks": 2}],
        "expected_final_answers": {"a": "2x", "b": "2"},
        "worked_solution": "f'(x)=2x",
    })
    author_cli = _SeqClient(["not json at all", good_json, "bad rev", good_json])
    sched_fail = MultiModelSpecialistScheduler(
        bank_embeddings=np.eye(8, dtype=np.float64)[:2],
        bank_ids=["dup0", "dup1"],
        clients_override={
            "qwen3-embedding-0.6b": _SeqClient([]),  # type: ignore[dict-item]
            "phi-4-mini-instruct": _SeqClient([json.dumps({"tier": "high_discrimination_challenge", "grade_appropriate": False, "note": "mismatch"})]),  # type: ignore[dict-item]
            "qwen3-8b": _SeqClient([json.dumps({"abstained": False, "answers": {"a": "2x", "b": "2"}}), json.dumps({"pedagogically_acceptable": True, "defects": []})]),  # type: ignore[dict-item]
        },
    )
    studio2 = AutonomousExamStudio(scheduler=sched_fail)
    drafted = studio2._draft_batch(author_cli, sp1, [sl1], seed=7, athena_seeds={})  # type: ignore[arg-type]
    assert drafted[0].expected_final_answers == {"a": "2x", "b": "2"}
    failed_prior = _parse_author_json("broken", sp1, sl1, origin="bad")
    revised = studio2._revise_batch(author_cli, sp1, [(sl1, failed_prior, [], [], [])])  # type: ignore[arg-type]
    assert revised[0].expected_final_answers == {"a": "2x", "b": "2"}
    _e, _t, _v, ped_out = studio2._audit_stage(sp1, drafted)
    assert ped_out[0].verdict == "revision_required" and any("High bank similarity" in d for d in ped_out[0].pedagogical_defects)


def test_mm_symbolic_calibration_antiderivative_prose_and_gpu_guard(monkeypatch: Any) -> None:
    # 1. Symbolic cognitive head activation for low-N subject (25 <= n < 45, e.g. Mathematical Methods)
    p_mm = AnonymousStudentProblem(
        problem_id="mm_sym",
        subject=Subject.MATHEMATICAL_METHODS,
        marks=3,
        stem=r"Consider $f(x) = a\log_e(bx)$ where $a > 0$, $a, b \in R \setminus \{0\}$.",
    )
    z = extract_symbolic_cognitive_features(p_mm)
    assert z.shape == (4,) and z[1] >= 2.0 and z[2] == 1.0 and z[3] >= 1.0

    X_mm = np.tile(extract_intrinsic_content_features(p_mm)[0], (30, 1))
    rng = np.random.default_rng(11)
    X_mm = X_mm + rng.normal(0.0, 0.01, size=X_mm.shape)
    E_mm = rng.normal(0.0, 1.0, size=(30, 8))
    E_mm = E_mm / np.linalg.norm(E_mm, axis=1, keepdims=True)
    mm_items = [
        {"problem_id": f"m_{i}", "paper_id": f"p_{i % 2}", "subject": Subject.MATHEMATICAL_METHODS.value, "true_facility": 0.35 + 0.01 * i, "problem": p_mm}
        for i in range(30)
    ]
    cal = SubjectSpecificIRTCalibrator().fit(mm_items, X_mm, E_mm)
    assert Subject.MATHEMATICAL_METHODS.value in cal.symbolic_heads
    cal_rt = SubjectSpecificIRTCalibrator.from_dict(cal.to_dict())
    pred_mm = cal_rt.predict(p_mm, E_mm[0], grade_level="VCE Year 12 Mathematical Methods")
    assert pred_mm["calibration_method"] == f"symbolic_cognitive_irt({Subject.MATHEMATICAL_METHODS.value})"

    # 2. Explicit antiderivative + C equivalence (strictly gated on allow_constant_shift)
    assert _answers_mathematically_equivalent(r"4x - \frac{x^3}{3}", r"4x - \frac{x^3}{3} + C", allow_constant_shift=True)[0] is True
    assert _answers_mathematically_equivalent(r"\frac{x^3}{3} - 4x", r"4x - \frac{x^3}{3} + C", allow_constant_shift=True)[0] is False
    assert _answers_mathematically_equivalent(r"4x - \frac{x^3}{3}", r"4x - \frac{x^3}{3} + C", allow_constant_shift=False)[0] is False

    # 3. Prose detection inside expected_final_answers
    sp1 = EXAM_STUDIO_SPECS["vce_mm_exam1"]
    prose_draft = _parse_author_json(
        json.dumps({
            "stem": "Find vertex.",
            "parts": [{"label": "a", "text": "a", "marks": 2}, {"label": "b", "text": "b", "marks": 2}],
            "expected_final_answers": {"a": "Critical point is not in the domain at all", "b": "2"},
        }),
        sp1,
        sp1.slots[0],
        origin="test",
    )
    assert any("Prose detected" in e for e in _extra_blueprint_defects(sp1.slots[0], prose_draft))

    # 4. Auto GPU VRAM & utilization polling guard yields cleanly until external job releases GPU
    live_free = query_gpu_free_vram_mib()
    assert live_free is None or isinstance(live_free, int)
    readings = iter([(400, 10), (6200, 95), (6500, 12)])
    monkeypatch.setattr("mie.studio.scheduler.query_gpu_status", lambda: next(readings))
    assert wait_for_gpu_vram(min_free_mib=5800, max_util_pct=40, poll_interval_s=0.05, max_wait_s=5.0) == 6500


def test_blueprint_defects_and_four_way_failure_classification() -> None:
    sp_sm = EXAM_STUDIO_SPECS["vce_sm_comprehensive"]
    sp_y9 = EXAM_STUDIO_SPECS["k12_year9"]
    sp_mm2 = EXAM_STUDIO_SPECS["vce_mm_exam2"]
    sp_mm1 = EXAM_STUDIO_SPECS["vce_mm_exam1"]

    # Revision visual reminders across data_table, argand_circle, right_triangle, normal_curve, function_plot
    for sp_x, idx_x in [(sp_y9, 5), (sp_sm, 4), (sp_y9, 1), (sp_mm2, 22), (sp_mm1, 4)]:
        sl_x = sp_x.slots[min(idx_x, len(sp_x.slots) - 1)]
        d_x = _parse_author_json('{"stem": "Q?", "expected_final_answers": "42", "visual_spec": {"kind": "bad_kind"}}', sp_x, sl_x, origin="u")
        assert d_x.expected_final_answers == {"main": "42"} and d_x.visual_spec is None
        rp = _build_revision_prompt(sp_x, sl_x, d_x, [], [], [])
        assert "visual_spec" in rp or sl_x.slot_id in rp

    # Structural blueprint defects: sum mismatch, missing extended parts, missing MC options, invalid MC letter, missing answers
    bad_sum = _parse_author_json(json.dumps({"stem": "Q", "parts": [{"label": "a", "text": "x", "marks": 1}], "expected_final_answers": {"a": "1"}}), sp_mm1, sp_mm1.slots[0], origin="t")
    assert any("does not equal blueprint requirement" in e for e in _extra_blueprint_defects(sp_mm1.slots[0], bad_sum))
    no_parts_ext = _parse_author_json(json.dumps({"stem": "Q", "parts": [], "expected_final_answers": {}}), sp_mm1, sp_mm1.slots[0], origin="t")
    errs_ext = _extra_blueprint_defects(sp_mm1.slots[0], no_parts_ext)
    assert any("missing structured sub-parts" in e for e in errs_ext) and any("Missing structured" in e for e in errs_ext)
    bad_mc_let = _parse_author_json(json.dumps({"stem": "Q", "options": ["A. 1", "B. 2"], "expected_final_answers": {"main": "Z"}}), sp_mm2, sp_mm2.slots[0], origin="t")
    errs_mc = _extra_blueprint_defects(sp_mm2.slots[0], bad_mc_let)
    assert any("missing options" in e for e in errs_mc) and any("option letter A-E" in e for e in errs_mc)

    # 4-way failure root-cause classification
    cas_ok = CasSolvabilityCheckResult(solvable_status="solvable")
    v_abst = IndependentVerificationResult(problem_id="p", status="unverifiable_abstained", cas_check=cas_ok)
    v_fmt = IndependentVerificationResult(problem_id="p", status="math_mismatch_rejected", cas_check=cas_ok, discrepancy_notes=["Missing blind answer for part 'a'."])
    v_math = IndependentVerificationResult(problem_id="p", status="math_mismatch_rejected", cas_check=cas_ok, discrepancy_notes=["Part 'a' mismatch: 3 vs 5."])
    v_ok = IndependentVerificationResult(problem_id="p", status="independently_verified", cas_check=cas_ok)
    assert _classify_failure_root_cause(bad_sum, v_abst, "revision_required", []) == "blind_solver_abstention"
    assert _classify_failure_root_cause(bad_sum, v_fmt, "rejected_math_defect", []) == "verifier_format_mismatch"
    assert _classify_failure_root_cause(bad_sum, v_math, "rejected_math_defect", []) == "author_math_or_structure_error"
    assert _classify_failure_root_cause(bad_sum, v_ok, "rejected_pedagogical_defect", []) == "pedagogical_or_blueprint_defect"

    # Truncated JSON string/array recovery + defensive equivalence edge cases
    trunc_json = '{"stem": "Q?", "parts": [{"label": "a", "text": "x", "marks": 1}'
    assert _parse_lenient_json_dict(trunc_json)["stem"] == "Q?"
    # Revision visual reminders across all 5 non-none visual kinds
    for vk in ("data_table", "argand_circle", "right_triangle", "normal_curve", "function_plot"):
        sl_v = sp_mm1.slots[0].model_copy(update={"visual_kind": vk})
        d_v = _parse_author_json('{"stem": "Q?", "expected_final_answers": "42"}', sp_mm1, sl_v, origin="u")
        assert vk in _build_revision_prompt(sp_mm1, sl_v, d_v, [], [], [])
    # Verify _parse_lenient_json_dict trailing/incomplete edge cases and _close_truncated_json
    assert _parse_lenient_json_dict('{"stem": "Q?",\n "parts": [1, 2')["stem"] == "Q?"
    assert _parse_lenient_json_dict(r'{"a": "\frac{1}{2}"} trailing \bad_tail')["a"] == r"\frac{1}{2}"
    assert _answers_mathematically_equivalent("x = 2, y = 4", "x = 2, y = 9")[0] is False
    assert _parse_lenient_json_dict('{"a": 1} trailing text') == {"a": 1}
    assert _parse_lenient_json_dict("no braces at all") == {}
    empty_sched = MultiModelSpecialistScheduler()
    assert empty_sched.batch_embed_and_calibrate([]) == []
    assert empty_sched.batch_classify_tier([]) == []
    assert empty_sched.batch_independent_verify_and_audit([]) == ([], [])
    assert "IRT b=" in facility_logit_prior_note(0.5)
    # Blind verifier gracefully abstains when author omits expected_final_answers
    class _NoExpCli:
        spec = LocalModelSpec(model_key="s", hf_repo="local", gguf_filename="s.gguf", license_spdx="MIT", supports_thinking=False)

        def chat(self, *args: object, **kwargs: object) -> Any:
            return type("_R", (), {"content": json.dumps({"abstained": False, "answers": {"main": "1"}})})()

    no_exp_draft = bad_sum.model_copy(update={"expected_final_answers": {}})
    vr_ne, _ = MultiModelSpecialistScheduler(clients_override={"qwen3-8b": _NoExpCli()}).batch_independent_verify_and_audit([no_exp_draft])  # type: ignore[dict-item]
    assert vr_ne[0].status == "unverifiable_abstained"

    # Missing blind answer for second part triggers part-level mismatch rejection cleanly
    class _PartialCli:
        spec = LocalModelSpec(model_key="s", hf_repo="local", gguf_filename="s.gguf", license_spdx="MIT", supports_thinking=False)

        def chat(self, *args: object, **kwargs: object) -> Any:
            return type("_R", (), {"content": json.dumps({"abstained": False, "answers": {"a": "1"}})})()

    two_part = bad_sum.model_copy(update={"expected_final_answers": {"a": "1", "b": "2"}})
    vr_part, _ = MultiModelSpecialistScheduler(clients_override={"qwen3-8b": _PartialCli()}).batch_independent_verify_and_audit([two_part])  # type: ignore[dict-item]
    assert vr_part[0].status == "math_mismatch_rejected" and any("Missing blind answer" in n for n in vr_part[0].discrepancy_notes)
    assert _answers_mathematically_equivalent("", "1")[0] is False
    assert _answers_mathematically_equivalent("x = 2", "2")[0] is True
    assert _mc_answer_matches("A", "Z", ["A. 1"])[0] is False
    assert _mc_answer_matches("1", "E", ["A. 1"])[0] is False
    assert _mc_answer_matches("99", "A", ["A. 1", "B. 2"])[0] is False
    assert _classify_failure_root_cause(bad_sum, v_ok, "publishable", []) == "none"

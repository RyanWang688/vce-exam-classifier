"""Offline unit & integration tests for Phase IX SOPHIA psychometric, vetting, rubric & FastAPI intelligence."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import numpy as np
from fastapi.testclient import TestClient

from mie.api.app import create_app
from mie.data.schemas import QuestionType, VerificationEpistemicStatus
from mie.prometheus import LocalFoundationClient, LocalModelSpec, PrometheusNeuroSymbolicSolver
from mie.prometheus.solver import _run_safe_sympy_check
from mie.reasoning.ir import ReasoningStep, SolverInputPart
from mie.sapience.world_model import AnonymousStudentProblem, SapienceSolveResult, SolvedPartResult
from mie.service.blind_coordinator import FrozenBlindSolveRecord, IsolationAttestation
from mie.service.blind_grader import AuthorMarkingKey, PartAuthorKey
from mie.sophia import (
    CasSolvabilityPrecheck,
    CognitiveIRTCalibrator,
    GenericTypstRubricParser,
    IRTAnchorItem,
    ItemPedagogicalVetter,
    PairwiseBradleyTerryCalibrator,
    RubricEvidenceGrader,
    SophiaDifficultyEngine,
    WholeExamEducationalEvaluator,
    audit_legacy_vs_rubric_grader,
    extract_structural_features,
    facility_to_logit,
    facility_to_vcaa_tier,
    logit_to_facility,
    vcaa_tier_to_3class,
)
from mie.vcaa.intelligence import ExamMode


class _StubLocalServer:
    """In-process loopback HTTP stub simulating local `llama-server` responses."""

    def __init__(self, handler_fn: Any) -> None:
        self._handler_fn = handler_fn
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
                raw = json.dumps(outer._handler_fn(body, outer.calls)).encode("utf-8")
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

    def __enter__(self) -> _StubLocalServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._srv.shutdown()
        self._srv.server_close()
        self._thread.join(timeout=2.0)


def _stub_spec() -> LocalModelSpec:
    return LocalModelSpec(
        model_key="stub-edu-4b",
        hf_repo="local/stub",
        gguf_filename="stub.gguf",
        license_spdx="Apache-2.0",
        supports_vision=False,
        supports_thinking=True,
    )


def test_psychometric_transforms_calibrator_and_pairwise_hybrid() -> None:
    assert abs(logit_to_facility(facility_to_logit(0.65)) - 0.65) < 1e-4
    assert facility_to_vcaa_tier(0.85) == 1 and facility_to_vcaa_tier(0.25) == 5
    assert vcaa_tier_to_3class(0.70) == "easy" and vcaa_tier_to_3class(0.55) == "medium" and vcaa_tier_to_3class(0.30) == "hard"

    easy_p = AnonymousStudentProblem(problem_id="e1", marks=1, stem=r"Differentiate $x^2$.")
    hard_p = AnonymousStudentProblem(
        problem_id="h1",
        question_type=QuestionType.EXTENDED_RESPONSE,
        marks=5,
        has_figure=True,
        stem=r"Consider $f(x) = a \ln(x - k)$ where $k > 0$ and show that the tangent exists.",
        parts=[SolverInputPart(label="a", text=r"Show that $a > 0$.", marks=2), SolverInputPart(label="b", text="Find $k$.", marks=3)],
    )
    xe, fe = extract_structural_features(easy_p, position_fraction=0.1, include_exam_position=True)
    xh, fh = extract_structural_features(hard_p, position_fraction=0.9, include_exam_position=True)
    assert fh["has_prove_justify"] == 1.0 and fh["pos_fraction"] > fe["pos_fraction"]

    # Fit LOPO-CV calibrator on synthetic Dev matrix (>= 3 groups)
    rng = np.random.default_rng(7)
    X = np.vstack([xe, xh] * 9) + rng.normal(0.0, 0.05, size=(18, len(xe)))
    y_fac = np.array([0.82, 0.31] * 9, dtype=np.float64)
    groups = [f"p{i % 3}" for i in range(18)]
    cal = CognitiveIRTCalibrator().fit(X, y_fac, groups=groups)
    assert cal.is_fitted
    cal_rt = CognitiveIRTCalibrator.from_dict(cal.to_dict())
    b_e, _ = cal_rt.predict_logit(xe)
    b_h, _ = cal_rt.predict_logit(xh)
    assert logit_to_facility(b_e) > logit_to_facility(b_h)

    # Small-sample calibrator branch
    cal_small = CognitiveIRTCalibrator().fit(X[:2], y_fac[:2])
    assert cal_small.is_fitted

    anchors = [
        IRTAnchorItem(problem_id="a_easy", stem="Compute 2+2.", marks=1, empirical_facility=0.85, irt_b=facility_to_logit(0.85)),
        IRTAnchorItem(problem_id="a_hard", stem="Prove existence for parameter m > 0.", marks=4, empirical_facility=0.25, irt_b=facility_to_logit(0.25)),
    ]

    def _pair_handler(body: dict[str, Any], _n: int) -> dict[str, Any]:
        txt = json.dumps(body)
        if "WHY students succeed or fail" in txt:
            out = json.dumps({
                "procedural_vs_conceptual": 4.2,
                "multi_step_chain_depth": 4.0,
                "misconception_trap_density": 4.0,
                "representation_translation_load": 3.5,
                "algebraic_cas_friction": 3.5,
                "prerequisite_breadth": 4.0,
                "visual_reasoning_demand": 4.0,
                "estimated_cohort_pass_pct": 38.0,
                "subjective_teacher_tier": 4,
                "exam_mode_suitability": "Exam 2 (CAS)",
                "explanation": "Requires linking logarithmic domain constraint with parameter k > 0.",
            })
        else:
            # Make target `hard_p` harder than a_easy and tied with a_hard regardless of position
            pos_a = txt.find("QUESTION A")
            pos_b = txt.find("QUESTION B")
            pos_tgt = txt.find("ln(x - k)")
            pos_easy = txt.find("2+2")
            if pos_easy != -1:
                verdict = "A" if pos_tgt < pos_easy else "B"
            else:
                verdict = "TIE"
            _ = pos_a, pos_b
            out = json.dumps({"harder": verdict, "confidence": 0.9, "reason": "Parameter domain complexity"})
        return {"choices": [{"finish_reason": "stop", "message": {"content": out}}]}

    with _StubLocalServer(_pair_handler) as srv:
        client = LocalFoundationClient(_stub_spec(), srv.base_url)
        bt = PairwiseBradleyTerryCalibrator(client, anchors)
        b_bt, se_bt, judg = bt.estimate_difficulty(hard_p)
        assert len(judg) == 2 and all(j.consistent for j in judg) and se_bt > 0.0 and b_bt > -0.5

        eng = SophiaDifficultyEngine(client=client, calibrator=cal, anchors=anchors)
        rep = eng.assess_difficulty(hard_p, use_pairwise=True)
        assert 0.05 <= rep.predicted_facility <= 0.65
        assert rep.subjective_teacher_tier == 4
        assert "pairwise" in rep.calibration_method or "sophia_hybrid" in rep.calibration_method

        rep_cog = eng.assess_difficulty(hard_p, use_pairwise=False)
        assert rep_cog.calibration_method == "sophia_cognitive_irt_fusion"

    # Deterministic fallback without client
    off_eng = SophiaDifficultyEngine(client=None, calibrator=cal)
    rep_off = off_eng.assess_difficulty(easy_p)
    assert rep_off.model_used == "deterministic-structural-irt" and rep_off.predicted_facility > 0.60


def test_cas_solvability_precheck_vetting_and_whole_exam_blueprint() -> None:
    pre = CasSolvabilityPrecheck()
    # Divergent improper PDF f(x) = k*x^2 on x >= 0 must be blocked!
    flawed_pdf = AnonymousStudentProblem(
        problem_id="vet_flawed",
        marks=3,
        stem=r"A continuous random variable X has probability density function f(x) = k*x^2 for x >= 0, zero elsewhere. Find k.",
    )
    c_pdf = pre.check(flawed_pdf)
    assert c_pdf.solvable_status == "blocking_defect" and c_pdf.improper_pdf_divergent is True

    # Empty domain log defect
    empty_dom = AnonymousStudentProblem(problem_id="vet_dom", marks=2, stem=r"For domain x <= 2, evaluate \ln(x - 5).")
    assert pre.check(empty_dom).empty_domain_detected is True

    # Tech-free decimal conflict
    dec_tf = AnonymousStudentProblem(problem_id="vet_dec", marks=2, stem="Solve e^x = 5 correct to 3 decimal places.")
    assert pre.check(dec_tf, exam_mode=ExamMode.EXAM_1_TECH_FREE).tech_free_decimal_conflict is True

    # Out of MM syllabus (Argand/de Moivre)
    spec_q = AnonymousStudentProblem(problem_id="vet_spec", marks=3, stem="Use de Moivre's theorem on an Argand diagram.")
    assert pre.check(spec_q).out_of_syllabus_detected is True

    # Vetter overrides permissive stub LLM response with blocking CAS proof
    with _StubLocalServer(
        lambda _b, _n: {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": '{"vcaa_aligned": true, "ambiguity_or_solvability_risk": "none", "estimated_difficulty_tier": 3, "estimated_marks_appropriate": true, "educational_value_score": 4, "review_notes": ["Looks ok to LLM"]}'
                    },
                }
            ]
        }
    ) as srv:
        vetter = ItemPedagogicalVetter(LocalFoundationClient(_stub_spec(), srv.base_url))
        rep_v = vetter.vet_item(flawed_pdf)
        assert rep_v.final_ambiguity_or_solvability_risk == "blocking"
        assert rep_v.pedagogical_quality.educational_value_score == 1

    # Whole-exam blueprint evaluation: approved/revision vs blocked
    ev = WholeExamEducationalEvaluator(client=None)
    balanced = [
        AnonymousStudentProblem(problem_id="q1", marks=10, stem=r"Sketch $f(x) = x^2 - 4$ and find domain."),
        AnonymousStudentProblem(problem_id="q2", marks=10, stem=r"Factorise the polynomial $2x^2 - 3x + 1$ and solve for $x$."),
        AnonymousStudentProblem(problem_id="q3", marks=10, stem=r"Differentiate $e^{2x}$ and find stationary points."),
        AnonymousStudentProblem(problem_id="q4", marks=10, stem=r"A binomial distribution has $\Pr(X=2)$ with $n=5$."),
    ]
    bp_good = ev.evaluate_exam("ex_good", balanced, exam_mode=ExamMode.EXAM_1_TECH_FREE)
    assert bp_good.overall_quality_verdict != "blocked" and bp_good.total_marks == 40 and len(bp_good.aos_mark_distribution) == 4

    bp_bad = ev.evaluate_exam("ex_bad", [flawed_pdf, dec_tf], exam_mode=ExamMode.EXAM_1_TECH_FREE)
    assert bp_bad.overall_quality_verdict == "blocked" and "vet_flawed" in bp_bad.blocking_solvability_items


def test_generic_rubric_parser_grader_audit_and_solver_working_steps(tmp_path: Path) -> None:
    keys = {
        "q:explain": AuthorMarkingKey(
            problem_id="q:explain",
            exam_name="e2",
            total_marks=2,
            is_mc=False,
            part_keys={
                "d": PartAuthorKey(
                    part_label="d",
                    expected_marks=2,
                    expected_answer_expressions=[r"13/20", r"P(B) > P(A)"],
                    raw_lines=[
                        r"Substitute conditional values to obtain $\frac{13}{20}$",
                        r"Hence explain why machine B has a higher on-time probability than A.",
                    ],
                )
            },
        ),
        "q:method": AuthorMarkingKey(
            problem_id="q:method",
            exam_name="e1",
            total_marks=2,
            is_mc=False,
            part_keys={
                "a": PartAuthorKey(
                    part_label="a",
                    expected_marks=2,
                    expected_answer_expressions=[r"2x + 1", r"3"],
                    raw_lines=[
                        r"Differentiate to find $2x + 1$",
                        r"Substitute $x=1$ to get $3$",
                    ],
                )
            },
        ),
    }
    criteria = GenericTypstRubricParser().parse_question_criteria(keys["q:explain"])
    assert [c.kind for c in criteria] == ["method", "justification"]

    # Solver output w/ bare letter vs genuine working steps & explanation
    dummy_ir = PrometheusNeuroSymbolicSolver().noesis.compiler.extractor.extract(
        AnonymousStudentProblem(problem_id="d", stem="x").to_solver_input()
    )
    att = IsolationAttestation()
    rec_bare = FrozenBlindSolveRecord(
        request_version="nexus-blind-solve/v1",
        problem_id="q:explain",
        input_sha256="a" * 64,
        prediction_sha256="b" * 64,
        engine_commit="t",
        frozen_at_utc="2026-12-16T00:00:00Z",
        isolation_attestation=att,
        epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
        solve_result=SapienceSolveResult(
            problem_id="q:explain",
            overall_status="solved_verified",
            supported=True,
            all_parts_solved=True,
            reasoning_ir=dummy_ir,
            part_results=[
                SolvedPartResult(label="d", goal_kind="eval_expression", status="solved_verified", answer_latex="B")
            ],
        ),
    )
    rec_partial_method = FrozenBlindSolveRecord(
        request_version="nexus-blind-solve/v1",
        problem_id="q:method",
        input_sha256="c" * 64,
        prediction_sha256="d" * 64,
        engine_commit="t",
        frozen_at_utc="2026-12-16T00:00:00Z",
        isolation_attestation=att,
        epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
        solve_result=SapienceSolveResult(
            problem_id="q:method",
            overall_status="solved_verified",
            supported=True,
            all_parts_solved=True,
            reasoning_ir=dummy_ir,
            part_results=[
                SolvedPartResult(
                    label="a",
                    goal_kind="eval_expression",
                    status="solved_verified",
                    answer_latex="5",  # Wrong final answer at x=1, but method step $2x+1$ is valid!
                    steps=[ReasoningStep(step_num=1, operation="StudentWorkingStep", formula_latex=r"f'(x) = $2x + 1$")],
                )
            ],
        ),
    )
    mf = tmp_path / "m.json"
    mf.write_text(json.dumps([rec_bare.model_dump(mode="json"), rec_partial_method.model_dump(mode="json")]), encoding="utf-8")
    grader = RubricEvidenceGrader(keys)
    r_rep = grader.grade_frozen_manifest(mf)
    assert r_rep.hardcoded_question_rules_used == 0
    assert r_rep.question_grades[0].marks_earned == 0.0  # Bare "B" gets 0 even without hardcoded problem_id!
    assert r_rep.question_grades[1].marks_earned == 1.0  # Partial method mark recovered cleanly!

    audit = audit_legacy_vs_rubric_grader(mf, keys)
    assert len(audit.legacy_hardcoded_problem_ids) >= 2 and audit.legacy_undercredited_method_marks == 1.0

    # Sandboxed SymPy check & solver working_steps propagation
    assert _run_safe_sympy_check("6/10", r"\frac{3}{5}") == (True, None)
    assert _run_safe_sympy_check("__import__('os')", "5") == (False, None)
    ok_chk, hint_chk = _run_safe_sympy_check("1 + 1", "3")
    assert ok_chk is False and hint_chk is not None

    with _StubLocalServer(
        lambda _b, _n: {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": '```json\n{"parts": {"main": {"answer_latex": "6", "working_steps": ["3! = 3*2*1", "= 6"], "sympy_check": "3*2", "method": "Factorial"}}}\n```'
                    },
                }
            ]
        }
    ) as srv:
        sol = PrometheusNeuroSymbolicSolver(LocalFoundationClient(_stub_spec(), srv.base_url), enable_noesis_fusion=False)
        sr = sol.solve(AnonymousStudentProblem(problem_id="ws1", stem="Compute $3!$"))
        assert len(sr.part_results[0].steps) == 2
        assert sr.part_results[0].steps[0].operation == "StudentWorkingStep"
        assert sr.part_results[0].self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT


def test_sophia_fastapi_http_endpoints(tmp_path: Path) -> None:
    app = create_app(
        db_path=str(tmp_path / "core.db"),
        mem_db_path=str(tmp_path / "mem.db"),
        use_sandbox=False,
    )
    headers = {"Authorization": "Bearer dev-teacher-a"}
    q_good = {
        "problem_id": "http_q1",
        "subject": "Mathematical Methods",
        "question_type": "short answer",
        "marks": 3,
        "student_text": r"Differentiate $f(x) = x^2 e^x$ with respect to $x$.",
    }
    q_bad_pdf = {
        "problem_id": "http_pdf_trap",
        "subject": "Mathematical Methods",
        "question_type": "short answer",
        "marks": 3,
        "student_text": r"A continuous random variable has probability density function $f(x) = k x^2$ for $x \ge 0$. Find $k$.",
    }

    with TestClient(app) as tc:
        r_cur = tc.post("/v1/sophia/curriculum-alignment", json=q_good, headers=headers)
        assert r_cur.status_code == 200 and "curriculum_alignment" in r_cur.json()["payload"]

        r_dif = tc.post("/v1/sophia/estimate-difficulty", json={"question": q_good, "use_pairwise": False}, headers=headers)
        assert r_dif.status_code == 200
        da = r_dif.json()["payload"]["difficulty_assessment"]
        assert 0.05 <= da["predicted_facility"] <= 0.98 and "irt_difficulty_logit" in da

        r_diag = tc.post(
            "/v1/sophia/diagnose-student",
            json={"question": q_good, "student_work": "f'(x) = 2x e^x"},
            headers=headers,
        )
        assert r_diag.status_code == 200 and "student_diagnosis" in r_diag.json()["payload"]

        r_vet = tc.post("/v1/sophia/vet-item", json={"question": q_bad_pdf}, headers=headers)
        assert r_vet.status_code == 200
        vet_body = r_vet.json()
        assert vet_body["epistemic_status"] == "proved_incorrect"
        assert vet_body["payload"]["item_vetting"]["final_ambiguity_or_solvability_risk"] == "blocking"

        r_exam = tc.post(
            "/v1/sophia/evaluate-exam",
            json={"exam_id": "athena_ex1", "exam_mode": "Exam 1 (Technology-Free)", "questions": [q_good, q_bad_pdf]},
            headers=headers,
        )
        assert r_exam.status_code == 200
        assert r_exam.json()["payload"]["exam_blueprint_evaluation"]["overall_quality_verdict"] == "blocked"

        r_bad_mode = tc.post(
            "/v1/sophia/evaluate-exam",
            json={"exam_id": "bad", "exam_mode": "InvalidMode", "questions": [q_good]},
            headers=headers,
        )
        assert r_bad_mode.status_code == 400


def test_sophia_additional_edge_cases(tmp_path: Path) -> None:
    """Cover rubric edge cases, Bradley-Terry fallbacks, and exam blueprint warnings."""
    dummy_ir = PrometheusNeuroSymbolicSolver().noesis.compiler.extractor.extract(
        AnonymousStudentProblem(problem_id="edge", stem="x").to_solver_input()
    )
    att = IsolationAttestation()

    keys = {
        "q:diag": AuthorMarkingKey(
            problem_id="q:diag",
            exam_name="e1",
            total_marks=4,
            is_mc=False,
            part_keys={
                "a": PartAuthorKey(
                    part_label="a",
                    expected_marks=2,
                    expected_answer_expressions=["x=1", "y=2"],
                    raw_lines=[
                        "Sketch graph with asymptote and intercept at $x=1$ and $y=2$",
                        "Describe the graph intercept",
                    ],
                ),
                "b": PartAuthorKey(
                    part_label="b",
                    expected_marks=1,
                    expected_answer_expressions=["5"],
                    raw_lines=[],
                ),
                "c": PartAuthorKey(
                    part_label="c",
                    expected_marks=1,
                    expected_answer_expressions=["9"],
                    raw_lines=["Obtain $9$"],
                ),
            },
        ),
        "q:overcredit": AuthorMarkingKey(
            problem_id="q:overcredit",
            exam_name="e1",
            total_marks=1,
            is_mc=False,
            part_keys={
                "a": PartAuthorKey(
                    part_label="a",
                    expected_marks=1,
                    expected_answer_expressions=["2"],
                    raw_lines=["Explain because $x > 0$"],
                )
            },
        ),
        "q:mc": AuthorMarkingKey(
            problem_id="q:mc",
            exam_name="e1",
            total_marks=1,
            is_mc=True,
            mc_letter="C",
        ),
    }

    recs = [
        FrozenBlindSolveRecord(
            request_version="nexus-blind-solve/v1",
            problem_id="q:diag",
            input_sha256="a" * 64,
            prediction_sha256="b" * 64,
            engine_commit="t",
            frozen_at_utc="2026-12-16T00:00:00Z",
            isolation_attestation=att,
            epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
            solve_result=SapienceSolveResult(
                problem_id="q:diag",
                overall_status="partial_solved",
                supported=True,
                all_parts_solved=False,
                reasoning_ir=dummy_ir,
                part_results=[
                    SolvedPartResult(
                        label="a",
                        goal_kind="eval_expression",
                        status="solved_verified",
                        answer_latex="intercept = $x=1$ = $x=1$",
                        steps=[ReasoningStep(step_num=1, operation="StudentWorkingStep", formula_latex="y_int=99; intercept at x=1")],
                    ),
                    SolvedPartResult(
                        label="b",
                        goal_kind="eval_expression",
                        status="abstained",
                        answer_latex="",
                    ),
                    SolvedPartResult(
                        label="c",
                        goal_kind="eval_expression",
                        status="solved_verified",
                        answer_latex="9",
                    ),
                ],
            ),
        ),
        FrozenBlindSolveRecord(
            request_version="nexus-blind-solve/v1",
            problem_id="q:overcredit",
            input_sha256="e" * 64,
            prediction_sha256="f" * 64,
            engine_commit="t",
            frozen_at_utc="2026-12-16T00:00:00Z",
            isolation_attestation=att,
            epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
            solve_result=SapienceSolveResult(
                problem_id="q:overcredit",
                overall_status="solved_verified",
                supported=True,
                all_parts_solved=True,
                reasoning_ir=dummy_ir,
                part_results=[SolvedPartResult(label="a", goal_kind="eval_expression", status="solved_verified", answer_latex="x=2")],
            ),
        ),
        FrozenBlindSolveRecord(
            request_version="nexus-blind-solve/v1",
            problem_id="q:mc",
            input_sha256="g" * 64,
            prediction_sha256="h" * 64,
            engine_commit="t",
            frozen_at_utc="2026-12-16T00:00:00Z",
            isolation_attestation=att,
            epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
            solve_result=SapienceSolveResult(
                problem_id="q:mc",
                overall_status="solved_verified",
                supported=True,
                all_parts_solved=True,
                reasoning_ir=dummy_ir,
                part_results=[SolvedPartResult(label="main", goal_kind="eval_expression", status="solved_verified", selected_mc_option="C", answer_latex="C")],
            ),
        ),
    ]
    mf = tmp_path / "edge_manifest.json"
    mf.write_text(json.dumps([r.model_dump(mode="json") for r in recs]), encoding="utf-8")

    # Exercise long-prose skipping & multi-equals extraction directly too
    cands = RubricEvidenceGrader._extract_math_candidates(["", "this long english prose has many ordinary words without symbols", "a = b = 5; x = 1"])
    assert "5" in cands and "a = 5" in cands and not any("ordinary words" in c for c in cands)

    audit = audit_legacy_vs_rubric_grader(mf, keys)
    assert audit.legacy_overcredited_marks >= 0.0 and audit.rubric_marks_earned > 0.0 and isinstance(audit.per_question_deltas, list)
    assert RubricEvidenceGrader(keys).grade_frozen_manifest(mf).question_grades[2].marks_earned == 1.0

    # Untrained prior, missing calibration path, and Bradley-Terry fallback branches
    untrained_eng = SophiaDifficultyEngine(client=None, calibration_path=tmp_path / "missing_cal.json")
    rep_u = untrained_eng.assess_difficulty(AnonymousStudentProblem(problem_id="u1", marks=2, stem="Solve $x=1$"))
    assert rep_u.calibration_method == "uncalibrated_structural_prior"

    def _bt_edge_handler(_b: dict[str, Any], n: int) -> dict[str, Any]:
        if n == 1:
            return {}  # Missing 'choices' raises inside LocalFoundationClient.chat -> except Exception fallback
        if n == 2:
            return {"choices": [{"finish_reason": "stop", "message": {"content": "Question A is harder overall."}}]}
        if n == 3:
            return {"choices": [{"finish_reason": "stop", "message": {"content": "Question B is harder overall."}}]}
        return {"choices": [{"finish_reason": "stop", "message": {"content": "unclear response"}}]}

    anchors = [
        IRTAnchorItem(problem_id="a1", stem="A1", marks=1, empirical_facility=0.8),
        IRTAnchorItem(problem_id="a2", stem="A2", marks=2, empirical_facility=0.4),
    ]
    with _StubLocalServer(_bt_edge_handler) as srv:
        cli = LocalFoundationClient(_stub_spec(), srv.base_url)
        bt = PairwiseBradleyTerryCalibrator(cli, anchors)
        b_bt, _, judg = bt.estimate_difficulty(AnonymousStudentProblem(problem_id="t1", marks=2, stem="Q"))
        assert len(judg) == 2 and abs(b_bt) < 5.0

    # Whole-exam skewed AOS & inverted difficulty warnings + LLM AOS path
    ev_skew = WholeExamEducationalEvaluator(client=None)
    skew_qs = [
        AnonymousStudentProblem(problem_id=f"s{i}", marks=15, stem="Find $f(x) = x^2$ when $x > 0$." if i > 0 else "Prove for parameter $a, b, c > 0$ the composite logarithm $f(g(x)) = \\ln(x^2-a)$ for all domain values.")
        for i in range(4)
    ]
    bp_skew = ev_skew.evaluate_exam("skew_ex", skew_qs, exam_mode=ExamMode.EXAM_1_TECH_FREE)
    assert bp_skew.overall_quality_verdict == "revision_recommended"
    assert any("single Area of Study" in w or "skew" in w.lower() for w in bp_skew.warnings)


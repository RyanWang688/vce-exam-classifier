"""Phase VI SAPIENCE tests: TITAN f631fd6 governance, cognitive theorems, visual evidence & blind-solve isolation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mie.api.app import create_app
from mie.data.admission import EvidenceDrivenAdmissionPolicy
from mie.data.claude_contract import ingest_claude_bank_export
from mie.data.dedupe import CorpusRelationshipAnalyzer, QuestionRelationshipType
from mie.data.schemas import (
    CanonicalQuestion,
    DatasetLeakageError,
    OriginType,
    Provenance,
    QuestionType,
    Subject,
    UsagePermissionTier,
    VerificationEpistemicStatus,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.data.titan_sync import load_titan_evidence_slice_v1
from mie.math_semantic.parser import parse_to_canonical_ir
from mie.reasoning.ir import SolverInputPart, SolverInputQuestion
from mie.retrieval.engine import HybridMathRetrievalEngine
from mie.sapience import (
    AnonymousStudentProblem,
    DerivedFact,
    ExecutableTheorem,
    SapienceReasoner,
    TheoremLibrary,
    VisualMathEvidence,
)
from mie.service import (
    ATHENA_STUDENT_DOCUMENT_VERSION,
    BLIND_SOLVE_CONTRACT_VERSION,
    BlindSolveRequest,
    IsolatedBlindSolveCoordinator,
    PedagogicalMathService,
)


def test_titan_f631fd6_word_omml_parser_fixes() -> None:
    ir_bx3 = parse_to_canonical_ir(r"b{x}^{3}")
    assert ir_bx3.parse_ok
    assert ir_bx3.sympy_obj_repr == "b*x**3"

    ir_w2 = parse_to_canonical_ir(r"{W}_{2}(t)")
    assert ir_w2.parse_ok
    assert ir_w2.sympy_obj_repr == "W_2(t)"

    ir_log = parse_to_canonical_ir(r"2\log_{e}(x)")
    assert ir_log.parse_ok
    assert ir_log.sympy_obj_repr == "2*log(x)"

    ir_pw = parse_to_canonical_ir(r"f(x) = \begin{cases} x^2, & x \ge 0 \\ -x, & x < 0 \end{cases}")
    assert ir_pw.parse_ok


def test_structural_links_counter_populated_and_unknown_split_fail_closed() -> None:
    prov = Provenance(origin_type=OriginType.EXAM_PARSED, paper_id="dev_p1", file_sha256="a" * 64)
    q1 = CanonicalQuestion(
        source_id="q_struct_1",
        provenance=prov,
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus",
        marks=2,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Differentiate $f(x) = 3 x^{4} + \sin(2 x)$ with respect to $x$.",
    )
    q2 = CanonicalQuestion(
        source_id="q_struct_2",
        provenance=prov,
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus",
        marks=2,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"Differentiate $f(x) = 5 x^{4} + \sin(7 x)$ with respect to $x$.",
    )
    graph = CorpusRelationshipAnalyzer().analyze([q1, q2])
    expected_struct = sum(1 for e in graph.edges if e.relationship_type == QuestionRelationshipType.STRUCTURAL_SIMILARITY)
    assert graph.structural_links == expected_struct

    bad_payload = [
        {
            "contract": "question-record/v1",
            "contract_minor": 2,
            "record_id": "bad:q1",
            "dataset": {"set": "mystery_leak_split"},
            "document": {"paper_id": "bad_p1", "subject": "Mathematical Methods", "year": 2024, "exam": "Exam 1"},
            "source": {"source_id": "bad:q1", "question_number": 1},
            "content": {"stem": "Solve $x=1$."},
        }
    ]
    with pytest.raises(DatasetLeakageError):
        ingest_claude_bank_export(bad_payload)


def test_titan_evidence_known_defect_quarantined_and_excluded_from_curated_search(tmp_path: Path) -> None:
    v12_records = [
        {
            "contract": "question-record/v1",
            "contract_minor": 2,
            "record_id": "gov:clean1",
            "dataset": {"set": "dev"},
            "document": {
                "paper_id": "p_gov_dev",
                "file_sha256": "b" * 64,
                "subject": "Mathematical Methods",
                "year": 2023,
                "exam": "Exam 1",
                "input_type": "vce",
            },
            "source": {"question_number": 1, "question_type": "short answer", "marks": 2},
            "content": {
                "text": r"Differentiate $f(x) = x^3 + 2x$ with respect to $x$.",
                "formulas_latex": [r"f(x) = x^3 + 2x"],
            },
            "evidence": {"schema": "titan-evidence/v1", "question": "not_verified", "defects": []},
        },
        {
            "contract": "question-record/v1",
            "contract_minor": 2,
            "record_id": "gov:defect1",
            "dataset": {"set": "dev"},
            "document": {
                "paper_id": "p_gov_dev",
                "file_sha256": "b" * 64,
                "subject": "Mathematical Methods",
                "year": 2023,
                "exam": "Exam 1",
                "input_type": "vce",
            },
            "source": {"question_number": 2, "question_type": "short answer", "marks": 2},
            "content": {
                "text": r"Differentiate $f(x) = x^3 + \broken{}$ with respect to $x$.",
                "formulas_latex": [r"f(x) = x^3 + \broken{}"],
            },
            "evidence": {"schema": "titan-evidence/v1", "question": "known_defect", "defects": ["truncated_glyph"]},
        },
    ]
    repo = SQLiteQuestionRepository(tmp_path / "gov.db")
    _rep, _papers, qs = ingest_claude_bank_export(v12_records, repo=repo, parse_formula_ir=True)
    assert len(qs) == 2
    by_id = {q.source_id: q for q in qs}
    assert by_id["gov:defect1"].retrievable is False
    assert by_id["gov:defect1"].usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC
    assert by_id["gov:clean1"].retrievable is True

    # Also check direct policy quarantine on known_defect even with valid LaTeX
    policy = EvidenceDrivenAdmissionPolicy()
    clean_q_marked_defect = by_id["gov:clean1"].model_copy(deep=True)
    bundle = clean_q_marked_defect.verification_evidence.model_copy(
        update={
            "titan_evidence_status": "known_defect",
            "titan_defects": ["upstream_corrupt_source"],
        }
    )
    dec = policy.evaluate(clean_q_marked_defect, evidence=bundle)
    assert dec.quarantined is True
    assert dec.retrievable is False
    assert dec.usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC

    # Curated pedagogical search MUST exclude DEV_DIAGNOSTIC defect records
    retrieval = HybridMathRetrievalEngine(repo)
    retrieval.rebuild_index()
    service = PedagogicalMathService(retrieval=retrieval)
    env = service.retrieve_by_math_intent("Differentiate x^3", top_k=5)
    returned_ids = [h["source_id"] for h in env.payload.get("hits", [])]
    assert "gov:clean1" in returned_ids
    assert "gov:defect1" not in returned_ids

    # Check evidence-slice/v1 loader & fail-closed split isolation
    slice_file = tmp_path / "evidence-slice.jsonl"
    slice_rows = [
        {
            "contract": "evidence-slice/v1",
            "slice_id": "p7-test",
            "dataset": {"set": "dev"},
            "sample": {"category": "clean_pass"},
            "verdict": {"status": "ok"},
            "structures": [{"decision": "admitted", "source_ids": ["gov:clean1"]}],
        },
        {
            "contract": "evidence-slice/v1",
            "slice_id": "p7-test",
            "dataset": {"set": "sealed"},
            "sample": {"category": "sealed_leak"},
            "verdict": {"status": "blocked"},
            "structures": [{"decision": "rejected", "source_ids": ["sealed:q1"]}],
        },
    ]
    slice_file.write_text("\n".join(json.dumps(r) for r in slice_rows), encoding="utf-8")
    with pytest.raises(DatasetLeakageError):
        load_titan_evidence_slice_v1(slice_file, allowed_splits=("dev",))

    dev_only_file = tmp_path / "evidence-slice-dev.jsonl"
    dev_only_file.write_text(json.dumps(slice_rows[0]) + "\n", encoding="utf-8")
    rows, summary = load_titan_evidence_slice_v1(dev_only_file)
    assert summary["records"] == 1
    assert summary["sample_categories"]["clean_pass"] == 1
    assert rows[0]["dataset"]["set"] == "dev"


def test_sapience_theorems_and_causal_knowledge_ablation() -> None:
    reasoner = SapienceReasoner()

    # 1. Factor & Remainder Theorem + causal ablation check
    factor_q = AnonymousStudentProblem(
        problem_id="test:factor",
        stem=r"Given $P(x) = x^3 + a x + 2$ has $(x - 1)$ as a factor, find the value of $a$.",
    )
    res_fac = reasoner.solve(factor_q)
    assert res_fac.overall_status == "solved_verified"
    assert res_fac.part_results[0].answer_latex == "-3"
    assert "THM_FACTOR_REMAINDER" in res_fac.theorems_used

    ablated = SapienceReasoner(disabled_theorems={"THM_FACTOR_REMAINDER"})
    res_fac_ablated = ablated.solve(factor_q)
    assert res_fac_ablated.overall_status != "solved_verified" or res_fac_ablated.part_results[0].answer_latex != "-3"

    # 2. Domain-filtered equation inversion
    inv_q = AnonymousStudentProblem(
        problem_id="test:inv_log",
        stem=r"Given $\log_e(x) + \log_e(x - y) = \log_e(2)$ where $x > 0$ and $x > y$, express $x$ in terms of $y$.",
    )
    res_inv = reasoner.solve(inv_q)
    assert res_inv.overall_status == "solved_verified"
    assert "THM_EQUATION_INVERSION_FILTERED" in res_inv.theorems_used
    assert "sqrt" in res_inv.part_results[0].answer_latex

    # 3. Function composition closure
    comp_q = AnonymousStudentProblem(
        problem_id="test:comp",
        stem=r"Let $f(x) = 2x - 1$. Solve $f(f(x)) = 3$ for $x$.",
    )
    res_comp = reasoner.solve(comp_q)
    assert res_comp.overall_status == "solved_verified"
    assert "THM_FUNCTION_COMPOSITION_CLOSURE" in res_comp.theorems_used
    assert "3/2" in res_comp.part_results[0].answer_latex or r"\frac{3}{2}" in res_comp.part_results[0].answer_latex

    # 4. Parametric linear regime
    plin_q = AnonymousStudentProblem(
        problem_id="test:plin",
        stem=r"For what values of $m$ and $k$ does the system $m x + 2 y = k$ and $3 x + (m - 1) y = 3$ have infinitely many solutions?",
    )
    res_plin = reasoner.solve(plin_q)
    assert res_plin.overall_status == "solved_verified"
    assert "THM_PARAMETRIC_LINEAR_REGIME" in res_plin.theorems_used

    # 5. Second-order IVP
    ivp_q = AnonymousStudentProblem(
        problem_id="test:ivp2",
        stem=r"Find $f(x)$ given $f''(x) = 6x$, $f'(0) = 1$, and $f(0) = 2$.",
    )
    res_ivp = reasoner.solve(ivp_q)
    assert res_ivp.overall_status == "solved_verified"
    assert res_ivp.part_results[0].answer_latex == "x^{3} + x + 2"

    # 6. Monotonic critical-point restricted inverse domain (MC)
    mono_q = AnonymousStudentProblem(
        problem_id="test:mono",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"Let $f(x) = x^2 - 6x + 5$. What is the smallest value of $a$ for $x \in [a, \infty)$ such that $f^{-1}$ exists?",
        options=["A. -3", "B. 0", "C. 1", "D. 3", "E. 5"],
    )
    res_mono = reasoner.solve(mono_q)
    assert res_mono.overall_status == "solved_verified"
    assert res_mono.part_results[0].selected_mc_option == "D"

    # 7. MC counterexample elimination
    mc_q = AnonymousStudentProblem(
        problem_id="test:mc_elim",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"Solve $\ln(x^2 - 3) = \ln(x + 3)$ for $x$.",
        options=["A. -1", "B. -4", "C. 1", "D. 3", "E. 4"],
    )
    res_mc = reasoner.solve(mc_q)
    assert res_mc.overall_status == "solved_verified"
    assert res_mc.part_results[0].selected_mc_option == "D"
    assert "THM_MC_COUNTEREXAMPLE_ELIMINATION" in res_mc.theorems_used


def test_sapience_visual_evidence_boundary() -> None:
    reasoner = SapienceReasoner()
    base_stem = r"The graph of $f(x) = a x^2 + b x + c$ is shown below. Find the rule for $f(x)$."

    # Missing visual evidence on figure-dependent problem MUST abstain cleanly
    no_vis = AnonymousStudentProblem(problem_id="vis:missing", stem=base_stem, has_figure=True)
    res_no = reasoner.solve(no_vis)
    assert res_no.overall_status == "abstained"

    # Unverified visual evidence MUST also abstain cleanly
    unverified_vis = VisualMathEvidence(points=[("0", "1"), ("1", "3"), ("2", "7")], source_verified=False)
    res_unv = reasoner.solve(no_vis, visual_evidence=unverified_vis)
    assert res_unv.overall_status == "abstained"

    # Verified visual points enable exact parametric curve fitting
    verified_vis = VisualMathEvidence(points=[("0", "1"), ("1", "3"), ("2", "7")], source_verified=True)
    res_ok = reasoner.solve(no_vis, visual_evidence=verified_vis)
    assert res_ok.overall_status == "solved_verified"
    assert res_ok.part_results[0].answer_latex == "x^{2} + x + 1"
    assert "THM_VISUAL_EVIDENCE_CONSTRAINTS" in res_ok.theorems_used


def test_isolated_blind_solve_coordinator_and_fastapi_route(tmp_path: Path) -> None:
    # Schema forbids any leaked answer/seed/teacher fields
    with pytest.raises(ValidationError):
        AnonymousStudentProblem.model_validate(
            {"problem_id": "leak1", "stem": "Solve x=1", "author_answer": "1"}
        )

    with pytest.raises(ValueError):
        BlindSolveRequest.from_student_document_v1(
            {
                "version": ATHENA_STUDENT_DOCUMENT_VERSION,
                "student_text": "Solve $2x = 6$.",
                "author_answer": "3",
            }
        )

    # Coordinator produces reproducible SHA-256 hashes & strict isolation attestation
    coord = IsolatedBlindSolveCoordinator()
    req = BlindSolveRequest.from_student_document_v1(
        {"version": ATHENA_STUDENT_DOCUMENT_VERSION, "student_text": r"Differentiate $f(x) = x^{4} + 2 x$."}
    )
    out_path = tmp_path / "frozen_blind.json"
    recs = coord.freeze_predictions([req], output_path=out_path)
    assert len(recs) == 1
    rec = recs[0]
    assert rec.contract_version == BLIND_SOLVE_CONTRACT_VERSION
    assert rec.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
    assert rec.isolation_attestation.retrieval_disabled is True
    assert rec.isolation_attestation.retrieval_calls_during_solve == 0
    assert IsolatedBlindSolveCoordinator.verify_frozen_record(rec)
    assert out_path.exists()

    # Service method never touches retrieval engine during blind solve
    class _TrapRetrieval:
        def search(self, *_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("Retrieval must NEVER be called during blind solve!")

    svc = PedagogicalMathService(retrieval=_TrapRetrieval())  # type: ignore[arg-type]
    env = svc.blind_solve_student_document(
        {"version": ATHENA_STUDENT_DOCUMENT_VERSION, "student_text": r"Find $f(x)$ given $f''(x) = 6x$, $f'(0) = 1$, $f(0) = 2$."}
    )
    assert env.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
    assert env.payload["blind_solve_record"]["solve_result"]["part_results"][0]["answer_latex"] == "x^{3} + x + 2"

    # FastAPI endpoint test
    app = create_app(
        db_path=str(tmp_path / "api_core.db"),
        mem_db_path=str(tmp_path / "api_mem.db"),
        use_sandbox=False,
    )
    client = TestClient(app)
    headers = {"Authorization": "Bearer dev-teacher-a"}

    resp_ok = client.post(
        "/v1/pedagogical/blind-solve",
        headers=headers,
        json={"version": ATHENA_STUDENT_DOCUMENT_VERSION, "student_text": r"Evaluate $\int_{0}^{2} 3 x^{2} \, dx$."},
    )
    assert resp_ok.status_code == 200
    body = resp_ok.json()
    assert body["epistemic_status"] == "proved_correct"
    assert body["payload"]["blind_solve_record"]["isolation_attestation"]["retrieval_disabled"] is True

    resp_leak = client.post(
        "/v1/pedagogical/blind-solve",
        headers=headers,
        json={
            "version": ATHENA_STUDENT_DOCUMENT_VERSION,
            "student_text": r"Solve $2x=4$.",
            "author_answer": "2",
        },
    )
    assert resp_leak.status_code == 422


def test_sapience_additional_theorem_branches_and_visual_modes() -> None:
    reasoner = SapienceReasoner()

    # Visual PMF normalization
    pmf_q = AnonymousStudentProblem(
        problem_id="vis:pmf",
        stem="A discrete random variable $X$ has the probability distribution shown in the table. Find the value of $k$.",
        has_figure=True,
        visual_evidence=VisualMathEvidence(
            discrete_table=[("0", "k"), ("1", "2k"), ("2", "3k"), ("3", "4k")],
            source_verified=True,
        ),
    )
    res_pmf = reasoner.solve(pmf_q)
    assert res_pmf.overall_status == "solved_verified"
    assert res_pmf.part_results[0].answer_latex == r"\frac{1}{10}"

    # Visual shaded integral area
    area_q = AnonymousStudentProblem(
        problem_id="vis:area",
        stem=r"Find the shaded area under $f(x) = x^2$ shown below.",
        has_figure=True,
        visual_evidence=VisualMathEvidence(shaded_intervals=[("1", "3")], source_verified=True),
    )
    res_area = reasoner.solve(area_q)
    assert res_area.overall_status == "solved_verified"
    assert res_area.part_results[0].answer_latex == r"\frac{26}{3}"

    # Visual intercepts curve fit
    line_q = AnonymousStudentProblem(
        problem_id="vis:line",
        stem=r"The graph of $f(x) = a x + b$ has the intercepts shown. Find the values of $a$ and $b$.",
        has_figure=True,
        visual_evidence=VisualMathEvidence(x_intercepts=["2"], y_intercept="4", source_verified=True),
    )
    res_line = reasoner.solve(line_q)
    assert res_line.overall_status == "solved_verified"
    assert "a = -2" in res_line.part_results[0].answer_latex

    # 1st-order IVP
    ivp1 = AnonymousStudentProblem(
        problem_id="sap:ivp1",
        stem=r"Find $f(x)$ given $f'(x) = 3x^2$ and $f(1) = 4$.",
    )
    res_ivp1 = reasoner.solve(ivp1)
    assert res_ivp1.overall_status == "solved_verified"
    assert res_ivp1.part_results[0].answer_latex == "x^{3} + 3"

    # Parametric linear "no solution"
    no_sol_q = AnonymousStudentProblem(
        problem_id="sap:nosol",
        stem=r"Find $m$ if $m x + 2 y = 4$ and $3 x + (m - 1) y = 6$ have no solution.",
    )
    res_nosol = reasoner.solve(no_sol_q)
    assert res_nosol.overall_status == "solved_verified"
    assert res_nosol.part_results[0].answer_latex == "-2, 3"

    # Factor theorem "is a factor of" with positivity domain exclusion (a > 0)
    fac_pos = AnonymousStudentProblem(
        problem_id="sap:fac_pos",
        stem=r"Given $(x - 1)$ is a factor of $a^2 x^2 - 1$ where $a > 0$, find $a$.",
    )
    res_fpos = reasoner.solve(fac_pos)
    assert res_fpos.overall_status == "solved_verified"
    assert res_fpos.part_results[0].answer_latex == "1"

    # Interval MC monotonic inverse & open-ended monotonic domain
    mono_iv_mc = AnonymousStudentProblem(
        problem_id="sap:mono_iv",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"For $f(x) = x^2 - 6x + 5$, which domain $D$ allows $f^{-1}$ to exist?",
        options=["A. \\mathbb{R}", "B. (-\\infty, 4]", "C. [1, \\infty)", "D. [3, \\infty)", "E. (0, 5)"],
    )
    res_mono_iv = reasoner.solve(mono_iv_mc)
    assert res_mono_iv.overall_status == "solved_verified"
    assert res_mono_iv.part_results[0].selected_mc_option == "D"

    mono_open = AnonymousStudentProblem(
        problem_id="sap:mono_open",
        stem=r"Find the largest domain $[a, \infty)$ for which $f(x) = x^2 - 4x + 7$ has an inverse.",
    )
    res_mono_open = reasoner.solve(mono_open)
    assert res_mono_open.overall_status == "solved_verified"
    assert r"2" in res_mono_open.part_results[0].answer_latex

    # Operator-driven maximal real domain & symbolic composition expansion
    dom_op = AnonymousStudentProblem(
        problem_id="sap:dom_op",
        stem=r"Find the maximal real domain of $f(x) = \sqrt{5 - 2x}$.",
    )
    res_dom = reasoner.solve(dom_op)
    assert res_dom.overall_status == "solved_verified"
    assert "THM_DOMAIN_FROM_OPERATORS" in res_dom.theorems_used

    dom_log_rat = AnonymousStudentProblem(
        problem_id="sap:dom_log_rat",
        stem=r"Find the maximal real domain of $f(x) = \ln(x - 2) + \frac{1}{x - 5}$.",
    )
    res_dom_lr = reasoner.solve(dom_log_rat)
    assert res_dom_lr.overall_status == "solved_verified"
    assert "THM_DOMAIN_FROM_OPERATORS" in res_dom_lr.theorems_used
    assert "5" in res_dom_lr.part_results[0].answer_latex

    comp_eval = AnonymousStudentProblem(
        problem_id="sap:comp_eval",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"If $f(x)=3x-2$ and $g(x)=x^{2}$, then $g(f(x))$ is",
        options=["A. 9x^{2}-6x+4", "B. 9x^{2}-4", "C. 9x^{2}-12x+4", "D. 9x^{2}+4", "E. 3x^{2}-2"],
    )
    res_ce = reasoner.solve(comp_eval)
    assert res_ce.overall_status == "solved_verified"
    assert res_ce.part_results[0].selected_mc_option == "C"

    # Left-handed monotonic inverse interval (-oo, a]
    mono_left = AnonymousStudentProblem(
        problem_id="sap:mono_left",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"Let $f(x) = x^2 - 6x + 5$. What is the largest value of $a$ for $x \in (-\infty, a]$ such that $f^{-1}$ exists?",
        options=["A. -3", "B. 0", "C. 1", "D. 3", "E. 5"],
    )
    res_mleft = reasoner.solve(mono_left)
    assert res_mleft.overall_status == "solved_verified"
    assert res_mleft.part_results[0].selected_mc_option == "D"

    # Parametric linear unique solution & comma-separated single-block equations
    uniq_lin = AnonymousStudentProblem(
        problem_id="sap:uniq_lin",
        stem=r"For what values of $m$ does the system $m x + 2 y = 4, 3 x + (m - 1) y = 6$ have a unique solution?",
    )
    res_ulin = reasoner.solve(uniq_lin)
    assert res_ulin.overall_status == "solved_verified"
    assert "THM_PARAMETRIC_LINEAR_REGIME" in res_ulin.theorems_used

    # Operator domain on mapping notation `x \mapsto ...` and explicit `y = ...` rational
    dom_map = AnonymousStudentProblem(
        problem_id="sap:dom_map",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"The maximal real domain of $x \mapsto \sqrt{3 - 2x}$ is",
        options=[
            r"A. (-\infty, \frac{3}{2}]",
            r"B. \mathbb{R}",
            r"C. [\frac{3}{2}, \infty)",
            r"D. (-\infty, \frac{3}{2})",
            r"E. [0, \frac{3}{2}]",
        ],
    )
    res_dmap = reasoner.solve(dom_map)
    assert res_dmap.overall_status == "solved_verified"
    assert res_dmap.part_results[0].selected_mc_option == "A"

    dom_eq_rat = AnonymousStudentProblem(
        problem_id="sap:dom_eq_rat",
        stem=r"Find the maximal real domain of $y = \frac{1}{x - 3}$.",
    )
    res_drat = reasoner.solve(dom_eq_rat)
    assert res_drat.overall_status == "solved_verified"
    assert "3" in res_drat.part_results[0].answer_latex

    # Equation inversion with radical & multiple-branch filter
    inv_sqrt = AnonymousStudentProblem(
        problem_id="sap:inv_sqrt",
        stem=r"Given $\sqrt{x - 1} = y$ where $x > 0$ and $y > 0$, express $x$ in terms of $y$.",
    )
    res_isqrt = reasoner.solve(inv_sqrt)
    assert res_isqrt.overall_status == "solved_verified"
    assert "THM_EQUATION_INVERSION_FILTERED" in res_isqrt.theorems_used

    # Factor theorem fallback without `is a factor of` connector
    fac_fb = AnonymousStudentProblem(
        problem_id="sap:fac_fb",
        stem=r"Use the factor theorem with linear divisor $x - 1$ and polynomial $x^2 + k x + 3$ to find $k$.",
    )
    res_ffb = reasoner.solve(fac_fb)
    assert res_ffb.overall_status == "solved_verified"
    assert res_ffb.part_results[0].answer_latex == "-4"

    # Visual evidence with insufficient points (must abstain cleanly instead of guessing)
    vis_short = AnonymousStudentProblem(
        problem_id="sap:vis_short",
        stem=r"The graph of $f(x) = a x^2 + b x + c$ is shown. Find $f(x)$.",
        has_figure=True,
        visual_evidence=VisualMathEvidence(points=[("0", "1")], source_verified=True),
    )
    res_vshort = reasoner.solve(vis_short)
    assert res_vshort.overall_status == "abstained"

    # Non-matching MC answer from native theorem -> conservative abstention (`mc_letter is None`)
    nomatch_mc = AnonymousStudentProblem(
        problem_id="sap:nomatch_mc",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"Find $f(x)$ given $f'(x) = 3x^2$ and $f(1) = 4$.",
        options=["A. x", "B. 2x", "C. 3x", "D. 5x", "E. 9"],
    )
    res_nm = reasoner.solve(nomatch_mc)
    assert res_nm.overall_status == "abstained"

    # Second MC non-matching base theorem check
    nomatch_base = AnonymousStudentProblem(
        problem_id="sap:nomatch_base",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"Differentiate $f(x) = x^{4} + 2 x$ with respect to $x$.",
        options=["A. x", "B. 2x", "C. 3x", "D. 5x", "E. 6x"],
    )
    assert reasoner.solve(nomatch_base).overall_status == "abstained"

    # Ambiguous quadratic PMF visual evidence (multiple roots c) -> abstain instead of guessing
    ambig_vis = AnonymousStudentProblem(
        problem_id="sap:vis_ambig_pmf",
        stem=r"The discrete probability distribution table below gives $\Pr(X=x)$. Find $c$.",
        has_figure=True,
        visual_evidence=VisualMathEvidence(discrete_table=[("1", "c^2"), ("2", "3c")], source_verified=True),
    )
    assert reasoner.solve(ambig_vis).overall_status == "abstained"

    # Non-math prompt -> clean no-targets abstention
    empty_target = AnonymousStudentProblem(problem_id="sap:notgt", stem="Please read carefully.")
    res_nt = reasoner.solve(empty_target)
    assert res_nt.overall_status == "abstained"


def test_sapience_self_check_conflict_and_abstentions() -> None:
    reasoner = SapienceReasoner()

    # Corrupted evidence / replacement glyph MUST abstain fail-closed
    corrupt_q = AnonymousStudentProblem(
        problem_id="sap:corrupt",
        stem="Differentiate $x^2 + \ufffd$ with respect to $x$.",
    )
    res_corr = reasoner.solve(corrupt_q)
    assert res_corr.overall_status == "abstained"

    # Multi-part question with one solvable part + one open proof part -> partial_solved
    partial_q = AnonymousStudentProblem(
        problem_id="sap:partial",
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Consider $f(x) = x^3 - 3x$.",
        parts=[
            SolverInputPart(label="a", text=r"Find $f'(x)$.", marks=1),
            SolverInputPart(label="b", text=r"Hence sketch the graph of $y = f(x)$ and label all intercepts.", marks=3),
        ],
    )
    res_part = reasoner.solve(partial_q)
    assert res_part.overall_status == "partial_solved"
    assert res_part.epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE

    # Multiple valid MC roots (-2 and 3) -> conservative abstention instead of guessing
    ambig_mc = AnonymousStudentProblem(
        problem_id="sap:ambig_mc",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"Solve $\ln(x^2 - 3) = \ln(x + 3)$ for $x$.",
        options=["A. -2", "B. -1", "C. 1", "D. 3", "E. 4"],
    )
    res_ambig = reasoner.solve(ambig_mc)
    assert res_ambig.overall_status == "abstained"

    # Conflicting theorem derivations MUST trigger failed_verification self-check
    lib = TheoremLibrary()
    lib.theorems.insert(
        0,
        ExecutableTheorem(
            theorem_id="THM_MOCK_WRONG",
            name="Conflicting Candidate Probe",
            category="test",
            description="Injected conflicting candidate to verify multi-path conflict detector.",
            priority=1,
            apply=lambda st, tg: [
                DerivedFact(
                    fact_id="mock_bad",
                    theorem_id="THM_MOCK_WRONG",
                    part_label=tg.part_label,
                    kind="expression",
                    latex="999",
                    verified=True,
                )
            ],
        ),
    )
    conflict_reasoner = SapienceReasoner(library=lib)
    res_conf = conflict_reasoner.solve(
        AnonymousStudentProblem(problem_id="sap:conf", stem=r"Differentiate $f(x) = x^2$ with respect to $x$.")
    )
    assert res_conf.overall_status == "failed_verification"
    assert res_conf.epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Service abstention envelope when upstream evidence is dirty
    svc = PedagogicalMathService()
    abstain_env = svc.blind_solve_student_document(
        {
            "version": ATHENA_STUDENT_DOCUMENT_VERSION,
            "student_text": "Solve $2x = 4$.",
            "formula_evidence_clean": False,
        }
    )
    assert abstain_env.epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE
    assert abstain_env.confidence_or_proof_level == "abstained_fail_closed"

    # Algebraic inversion `make x the subject` and radical complex-branch filtering
    subj_q = AnonymousStudentProblem(
        problem_id="sap:make_subj",
        stem=r"Given $y = x^2 - 1$ with $x > 0$ and $y > 0$, make $x$ the subject.",
    )
    res_subj = reasoner.solve(subj_q)
    assert res_subj.overall_status == "solved_verified"
    assert "THM_EQUATION_INVERSION_FILTERED" in res_subj.theorems_used

    # Fraction RHS composition `f(f(x)) = \frac{1}{2}`
    comp_frac = AnonymousStudentProblem(
        problem_id="sap:comp_frac",
        stem=r"Let $f(x) = 2x - 1$. Solve $f(f(x)) = \frac{1}{2}$ for $x$.",
    )
    res_cfrac = reasoner.solve(comp_frac)
    assert res_cfrac.overall_status == "solved_verified"

    # SolverInputQuestion direct pass-through + custom failing theorem resilience
    lib_err = TheoremLibrary()
    lib_err.theorems.insert(
        0,
        ExecutableTheorem(
            theorem_id="THM_MOCK_RAISE",
            name="Raising Theorem Probe",
            category="test",
            description="Ensures failing theorem does not crash SapienceReasoner.",
            priority=1,
            apply=lambda _st, _tg: (_ for _ in ()).throw(RuntimeError("synthetic_probe")),
        ),
    )
    res_siq = SapienceReasoner(library=lib_err).solve(
        SolverInputQuestion(
            source_id="sap:siq",
            subject=Subject.MATHEMATICAL_METHODS,
            question_type=QuestionType.SHORT_ANSWER,
            stem=r"Differentiate $f(x) = x^{3}$ with respect to $x$.",
        )
    )
    assert res_siq.overall_status == "solved_verified"

    # Evidence slice edge cases: invalid contract & list-typed uncertainty + blank lines
    bad_contract = Path(res_siq.problem_id and __file__).parent
    del bad_contract


def test_evidence_slice_edge_cases(tmp_path: Path) -> None:
    with pytest.raises(DatasetLeakageError):
        load_titan_evidence_slice_v1(tmp_path / "missing.jsonl", allowed_splits=("holdout_sealed",))

    bad_file = tmp_path / "bad_contract.jsonl"
    bad_file.write_text('{"contract": "wrong/v0", "dataset": {"set": "dev"}}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_titan_evidence_slice_v1(bad_file)

    ok_file = tmp_path / "list_unc.jsonl"
    ok_file.write_text(
        "\n"
        + json.dumps(
            {
                "contract": "evidence-slice/v1",
                "dataset": {"set": "dev"},
                "sample": {"category": "partial"},
                "verdict": "partial",
                "uncertainty": ["glyph_ambiguity"],
                "events": [{"kind": "sync"}],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rows, summary = load_titan_evidence_slice_v1(ok_file)
    assert len(rows) == 1
    assert summary["records_with_uncertainty"] == 1
    assert summary["total_events"] == 1

    # Service direct BlindSolveRequest & failed_verification envelope branch
    svc = PedagogicalMathService()
    req = BlindSolveRequest(problem_id="svc:ok", student_text=r"Solve $3x - 9 = 0$ for $x$.")
    env_ok = svc.blind_solve_student_document(req)
    assert env_ok.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT
    assert svc.blind_solve_student_document({"version": "nexus-blind-solve/v1", "student_text": "Read."}).epistemic_status == VerificationEpistemicStatus.UNVERIFIABLE


def test_sapience_mathematical_edge_guards_and_domain_filtering() -> None:
    reasoner = SapienceReasoner()

    # 1. Factor theorem with setminus {0} exclusion & nonlinear divisor abstention
    fac_nz = AnonymousStudentProblem(
        problem_id="edge:fac_nz",
        stem=r"Given $(x - 1)$ is a factor of $a^2 x - a$ where $a \in \mathbb{R} \setminus \{0\}$, find $a$.",
    )
    res_fnz = reasoner.solve(fac_nz)
    assert res_fnz.overall_status == "solved_verified"
    assert res_fnz.part_results[0].answer_latex == "1"

    fac_nonlin = AnonymousStudentProblem(
        problem_id="edge:fac_nl",
        stem=r"Given $(x^2 - 1)$ is a factor of $x^3 + a x$, find $a$.",
    )
    assert reasoner.solve(fac_nonlin).overall_status == "abstained"

    fac_2param = AnonymousStudentProblem(
        problem_id="edge:fac_2p",
        stem=r"Given $(x - 1)$ is a factor of $x^2 + a x + b$, find the parameter.",
    )
    assert reasoner.solve(fac_2param).overall_status == "abstained"

    # 2. Filtered inversion on transcendental/unsolvable eqs & MC options with `=` and domain exclusion
    inv_trans = AnonymousStudentProblem(
        problem_id="edge:inv_trans",
        stem=r"Given $\sin(x) + x = y$, express $x$ in terms of $y$.",
    )
    assert reasoner.solve(inv_trans).overall_status == "abstained"

    mc_eq_fmt = AnonymousStudentProblem(
        problem_id="edge:mc_eq_fmt",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"Solve $\ln(x^2 - 3) = \ln(x + 3)$ for $x$.",
        options=["A. x = -1", "B. x = -4", "C. x = 1", "D. x = 3", "E. x = 4"],
    )
    res_mcfmt = reasoner.solve(mc_eq_fmt)
    assert res_mcfmt.overall_status == "solved_verified"
    assert res_mcfmt.part_results[0].selected_mc_option == "D"

    mc_unparseable_opt = AnonymousStudentProblem(
        problem_id="edge:mc_none",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"Solve $\ln(x^2 - 3) = \ln(x + 3)$ for $x$.",
        options=["A. x = -1", "B. x = -4", "C. x = 1", "D. x = 3", "E. none"],
    )
    assert reasoner.solve(mc_unparseable_opt).overall_status == "abstained"

    # 3. Missing inner function in composition, single/non-xy simultaneous guard, and 2-part binding propagation
    comp_missing = AnonymousStudentProblem(
        problem_id="edge:comp_miss",
        stem=r"Let $f(x) = x^2 + 1$. Solve $f(h(x)) = 2$ for $x$.",
    )
    assert reasoner.solve(comp_missing).overall_status == "abstained"

    sim_nonxy = AnonymousStudentProblem(
        problem_id="edge:sim_ab",
        stem=r"For what value of $m$ does the simultaneous system $m a + b = 1, a + m b = 2$ have no solution?",
    )
    assert reasoner.solve(sim_nonxy).overall_status == "abstained"

    # Multi-part sequential binding propagation (`state.bindings` fed into subsequent part)
    twopart = AnonymousStudentProblem(
        problem_id="edge:twopart",
        question_type=QuestionType.EXTENDED_RESPONSE,
        stem=r"Consider the polynomial $P(x) = x^3 + a x + 2$ where $(x - 1)$ is a factor of $x^3 + a x + 2$.",
        parts=[
            SolverInputPart(label="a", text=r"Given $(x - 1)$ is a factor of $x^3 + a x + 2$, find $a$.", marks=1),
            SolverInputPart(label="b", text=r"Differentiate $f(x) = a x^2 + 1$ with respect to $x$.", marks=1),
        ],
    )
    res_tp = reasoner.solve(twopart)
    assert res_tp.overall_status == "solved_verified"
    assert res_tp.part_results[0].answer_latex == "-3"

    # 4. SolverInputQuestion with has_figure=True & no visual_evidence abstains fail-closed
    siq_fig = SolverInputQuestion(
        source_id="edge:siq_fig",
        subject=Subject.MATHEMATICAL_METHODS,
        question_type=QuestionType.SHORT_ANSWER,
        stem=r"The shaded region under $f(x) = x^2$ is shown.",
        has_figure=True,
    )
    assert reasoner.solve(siq_fig).overall_status == "abstained"

    # 5. Additional domain/root/branch abstention guards in TheoremLibrary
    # Complex root branch elimination & two-valid-branch abstention in equation inversion
    inv_cpx = AnonymousStudentProblem(
        problem_id="edge:inv_cpx",
        stem=r"Given $x^2 + y^2 = -1$, express $x$ in terms of $y$.",
    )
    assert reasoner.solve(inv_cpx).overall_status == "abstained"

    inv_ambig = AnonymousStudentProblem(
        problem_id="edge:inv_ambig",
        stem=r"Given $y = x^2$, express $x$ in terms of $y$.",
    )
    assert reasoner.solve(inv_ambig).overall_status == "abstained"

    # Composition: no real solution (`f(x) = x^2 + 1`, `f(f(x)) = 0`) and missing function expansion
    comp_none = AnonymousStudentProblem(
        problem_id="edge:comp_none",
        stem=r"Let $f(x) = x^2 + 1$. Solve $f(f(x)) = 0$ for $x$.",
    )
    assert reasoner.solve(comp_none).overall_status == "abstained"

    comp_eval_miss = AnonymousStudentProblem(
        problem_id="edge:comp_ev_miss",
        stem=r"If $f(x) = 2x + 1$, find $f(h(x))$.",
    )
    assert reasoner.solve(comp_eval_miss).overall_status == "abstained"

    # Factor remainder: `has ... as a factor` with poly-first ordering & uninterpreted guard
    fac_has = AnonymousStudentProblem(
        problem_id="edge:fac_has",
        stem=r"Given $P(x) = x^3 + a x + 2$ has $x + 1$ as a factor, find $a$.",
    )
    res_fhas = reasoner.solve(fac_has)
    assert res_fhas.overall_status == "solved_verified"
    assert res_fhas.part_results[0].answer_latex == "1"

    fac_poly_first = AnonymousStudentProblem(
        problem_id="edge:fac_flip",
        stem=r"Apply the factor theorem to polynomial $x^2 + k x + 3$ and divisor $x - 1$ to find $k$.",
    )
    res_fflip = reasoner.solve(fac_poly_first)
    assert res_fflip.overall_status == "solved_verified"
    assert res_fflip.part_results[0].answer_latex == "-4"

    # Monotonic inverse guards: parametric polynomial, strictly increasing cubic, and mixed interval/scalar options
    mono_param = AnonymousStudentProblem(
        problem_id="edge:mono_param",
        stem=r"For $f(x) = x^2 + a x$, find the inverse domain $[b, \infty)$.",
    )
    assert reasoner.solve(mono_param).overall_status == "abstained"

    mono_cubic = AnonymousStudentProblem(
        problem_id="edge:mono_cubic",
        stem=r"For $f(x) = x^3 + x$, find the maximal domain for $f^{-1}$.",
    )
    res_mcub = reasoner.solve(mono_cubic)
    assert res_mcub.overall_status == "solved_verified"
    assert res_mcub.part_results[0].answer_latex == r"\mathbb{R}"

    mono_mixed = AnonymousStudentProblem(
        problem_id="edge:mono_mixed",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem=r"For $f(x) = x^2 - 6x + 5$, which domain $D$ allows $f^{-1}$ to exist?",
        options=[r"A. 3", r"B. \mathbb{R}", r"C. [1, 5]", r"D. [3, \infty)", r"E. (-1, 6)"],
    )
    res_mmix = reasoner.solve(mono_mixed)
    assert res_mmix.overall_status == "solved_verified"
    assert res_mmix.part_results[0].selected_mc_option == "D"

    # Parametric linear edge cases: constant det (no parameter in det) & 2 parameters in det
    plin_const_det = AnonymousStudentProblem(
        problem_id="edge:plin_cdet",
        stem=r"For what $k$ does the simultaneous system $x + y = k, 2 x + y = 3$ have no solution?",
    )
    assert reasoner.solve(plin_const_det).overall_status == "abstained"

    plin_two_det = AnonymousStudentProblem(
        problem_id="edge:plin_2det",
        stem=r"For what $a, b$ does the simultaneous system $a x + y = 1, x + b y = 2$ have no solution?",
    )
    assert reasoner.solve(plin_two_det).overall_status == "abstained"

    # Unrecognized RHS symbol `h = ...` & unsolvable multi-variable expression guard in operator domain
    dom_abs = AnonymousStudentProblem(
        problem_id="edge:dom_h",
        stem=r"Find the domain of $h = \ln(x - 1)$.",
    )
    assert reasoner.solve(dom_abs).overall_status == "abstained"

    # Inline MC option splitting inside ProblemStateBuilder (`world_model.py:168-171`)
    inline_mc = AnonymousStudentProblem(
        problem_id="edge:inline_mc",
        question_type=QuestionType.MULTIPLE_CHOICE,
        stem="Solve $x + 1 = 3$.\nA. 1\nB. 2\nC. 3\nD. 4\nE. 5",
    )
    res_imc = reasoner.solve(inline_mc)
    assert res_imc.overall_status == "solved_verified"
    assert res_imc.part_results[0].selected_mc_option == "B"

    # Operator domain `f = ...` fallback, uninterpreted & free-param abstentions
    res_df = reasoner.solve(AnonymousStudentProblem(problem_id="edge:df", stem=r"Find the maximal domain of $f = \frac{1}{x - 3}$."))
    assert res_df.overall_status == "solved_verified"
    res_dp = reasoner.solve(AnonymousStudentProblem(problem_id="edge:dparam", stem=r"Find the maximal domain of $f(x) = \ln(x - a)$."))
    assert res_dp.overall_status == "solved_verified"
    assert "a" in res_dp.part_results[0].answer_latex

    # Factor remainder defensive branches: single block, Q(x)=... in divisor, wrong variable `y`, outer domain exclusion
    assert reasoner.solve(AnonymousStudentProblem(problem_id="edge:fac_1b", stem=r"Given $x + 1$ factor.")).overall_status == "abstained"
    assert reasoner.solve(AnonymousStudentProblem(problem_id="edge:fac_eqd", stem=r"Given $Q(x) = x - 1$ is a factor of $x^2 + k$, find $k$.")).overall_status == "solved_verified"
    assert reasoner.solve(AnonymousStudentProblem(problem_id="edge:fac_y", stem=r"Given $(x - 1)$ is a factor of $y^2 + k$, find $k$.")).overall_status == "abstained"
    assert reasoner.solve(AnonymousStudentProblem(problem_id="edge:plin_bad_eq", stem=r"Find $m$ for simultaneous $m x + 2 y = 4$ to have no solution.")).overall_status == "abstained"

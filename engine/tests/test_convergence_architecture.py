"""Architectural & adversarial tests covering ALL 10 findings from the 453bdc5 independent review."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest
import sympy as sp
from fastapi.testclient import TestClient

from mie.convergence import (
    ALL_TRACK_IDS,
    ConstraintSpec,
    PartIR,
    PRTNode,
    QuestionIR,
    build_track_exam_ir,
    exam_ir_to_synthesized,
    math_verify_equiv,
    studio_server,
    verify_question_ir,
    z3_verify_constraint,
)
from mie.synthesis import (
    DEFAULT_ATHENA_PIE_SRC,
    SynthesizedPlot,
    fit_honest_difficulty_model,
    load_titan_mm_priors,
    publish_via_athena_pdf,
    synthesize_composable_suite,
    synthesize_mm_exam1,
    synthesize_mm_exam2,
    synthesize_sm_and_k12_samples,
    verify_student_question,
)
from mie.synthesis.titan_priors import TitanExamPriors


def test_finding1_no_proof_propagation_across_parts() -> None:
    """A Z3 proof on Part (a) MUST NOT mark unproved Part (b) as verified."""
    q = QuestionIR(
        question_id="T-F1",
        subject="Year 7 Mathematics",
        curriculum_code="AC-Y7",
        aos="Algebra",
        family_signature="mixed",
        cognitive_demand="exam_basic",
        difficulty_intent="easy",
        expected_minutes=4.0,
        seed=1,
        context="Solve 2x + 4 = 10.",
        constraints=(
            ConstraintSpec(
                "lin",
                "linear_solution",
                {"m_num": 2, "m_den": 1, "b_num": 4, "b_den": 1, "rhs_num": 10, "rhs_den": 1, "r_num": 3, "r_den": 1},
            ),
        ),
        parts=(
            PartIR(
                part_id="T-F1_a", text="Find the value of x.", marks=1, target="solve_deg1",
                claimed_answer=3, claimed_answer_text="3",
                prt_nodes=(PRTNode("n1", "Z3Proof", 1, "a", "ok", "fail"),),
            ),
            PartIR(
                part_id="T-F1_b", text="Explain qualitatively why linear equations have one root.", marks=2, target="qualitative_prose",
                claimed_answer=None, claimed_answer_text="A straight line with nonzero slope crosses once.",
                prt_nodes=(PRTNode("n2", "AlgEquiv", 2, "b", "ok", "fail"),),
            ),
        ),
    )
    res = verify_question_ir(q)
    assert res.parts[0].prt_nodes[0].status == "verified"
    assert res.parts[1].prt_nodes[0].status == "unverified"
    assert res.verification_status == "unverified"
    assert res.verification_evidence["parts_verified"] == 1
    assert res.verification_evidence["parts_total"] == 2


def test_finding2_feasibility_does_not_prove_answer() -> None:
    """`int_sample_count` sat proves feasibility ONLY, never answer correctness."""
    q_ok_feas = QuestionIR(
        question_id="T-F2-SAT",
        subject="Mathematical Methods",
        curriculum_code="VCE-MM",
        aos="Statistics",
        family_signature="se",
        cognitive_demand="exam_basic",
        difficulty_intent="easy",
        expected_minutes=2.0,
        seed=1,
        context="A random sample of size n = 120 gives sample proportion p̂ = 2/3.",
        constraints=(ConstraintSpec("cnt", "int_sample_count", {"n": 120, "p_num": 2, "p_den": 3}),),
        parts=(PartIR("p1", "Interpret the sample proportion in context.", 1, "prose_interp", claimed_answer_text="80 out of 120"),),
    )
    r_sat = verify_question_ir(q_ok_feas)
    assert r_sat.verification_evidence["feasibility_status"] == "verified"
    assert r_sat.verification_status == "unverified"  # NOT verified!

    q_bad_feas = QuestionIR(
        question_id="T-F2-UNSAT",
        subject="Mathematical Methods",
        curriculum_code="VCE-MM",
        aos="Statistics",
        family_signature="se",
        cognitive_demand="exam_basic",
        difficulty_intent="easy",
        expected_minutes=2.0,
        seed=1,
        context="A random sample of size n = 100 gives sample proportion p̂ = 2/3.",
        constraints=(ConstraintSpec("cnt", "int_sample_count", {"n": 100, "p_num": 2, "p_den": 3}),),
        parts=(PartIR("p1", "State the standard error.", 1, "se_prose", claimed_answer_text="0.047"),),
    )
    r_unsat = verify_question_ir(q_bad_feas)
    assert r_unsat.verification_evidence["feasibility_status"] == "failed"
    assert r_unsat.verification_status == "failed"


def test_finding3_explicit_domain_enforced_in_student_verifier() -> None:
    """Out-of-domain roots must be REJECTED when student stem gives an explicit domain."""
    bad = verify_student_question(
        question_id="DOM-BAD",
        context="Solve x² = 4 for x > 0.",
        conditions=(),
        part_texts=("Find the value of x.",),
        answer_texts=("-2, 2",),
    )
    assert bad.overall_status == "failed"
    assert any("domain" in c.detail.lower() for c in bad.failed_checks)

    good = verify_student_question(
        question_id="DOM-OK",
        context="Solve x² = 4 for x > 0.",
        conditions=(),
        part_texts=("Find the value of x.",),
        answer_texts=("2",),
    )
    assert good.overall_status == "verified"

    bnd_bad = verify_student_question(
        question_id="DOM-BND-BAD",
        context="Solve x² = 9 for 0 ≤ x ≤ 2.",
        conditions=(),
        part_texts=("Find x.",),
        answer_texts=("3",),
    )
    assert bnd_bad.overall_status == "failed"

    hi_ok = verify_student_question(
        question_id="DOM-HI-OK",
        context="Solve x² = 4 for x < 0.",
        conditions=(),
        part_texts=("Find x.",),
        answer_texts=("-2",),
    )
    assert hi_ok.overall_status == "verified"


def test_finding4_and_8_answer_binding_and_math_verify() -> None:
    """Correct `claimed_answer_text` paired with wrong `claimed_answer` MUST FAIL via Math-Verify."""
    tampered = QuestionIR(
        question_id="T-F4",
        subject="Year 7 Mathematics",
        curriculum_code="AC-Y7",
        aos="Algebra",
        family_signature="lin",
        cognitive_demand="foundational_practice",
        difficulty_intent="easy",
        expected_minutes=2.0,
        seed=1,
        context="Solve 2x + 1 = 9.",
        parts=(
            PartIR(
                part_id="T-F4_a", text="Find the value of x.", marks=1, target="solve_deg1",
                claimed_answer=999,  # Tampered Teacher PDF object!
                claimed_answer_text="4",  # Right text!
                claimed_answer_latex="4",
            ),
        ),
    )
    res = verify_question_ir(tampered)
    assert res.verification_status == "failed"
    assert "math_verify" in res.verification_evidence["backends_used"]
    assert any("MISMATCH" in c["detail"] for c in res.verification_evidence["checks"])

    # Direct Math-Verify sanity
    assert math_verify_equiv(r"$\frac{3}{2}$", r"$1.5$").status == "verified"
    assert math_verify_equiv(r"$\frac{3}{2}$", r"$1.4$").status == "failed"
    assert math_verify_equiv("", "").status == "unverified"


def test_z3_all_constraint_kinds_and_counterexamples() -> None:
    assert z3_verify_constraint(ConstraintSpec("f_ok", "fencing_inequality", {"L_num": 12, "A_num": 27, "A_den": 2, "lo_num": 3, "lo_den": 2, "hi_num": 9, "hi_den": 2})).status == "verified"
    assert z3_verify_constraint(ConstraintSpec("f_bad", "fencing_inequality", {"L_num": 12, "A_num": 13, "lo_num": 3, "lo_den": 2, "hi_num": 9, "hi_den": 2})).status == "failed"
    assert z3_verify_constraint(ConstraintSpec("q_ok", "quadratic_roots", {"a": 1, "b": -5, "c": 6, "r1_num": 2, "r2_num": 3})).status == "verified"
    assert z3_verify_constraint(ConstraintSpec("q_bad", "quadratic_roots", {"a": 1, "b": -5, "c": 6, "r1_num": 2, "r2_num": 2})).status == "failed"
    assert z3_verify_constraint(ConstraintSpec("l_ok", "linear_solution", {"m_num": 2, "b_num": 1, "rhs_num": 9, "r_num": 4})).status == "verified"
    assert z3_verify_constraint(ConstraintSpec("l_bad", "linear_solution", {"m_num": 2, "b_num": 1, "rhs_num": 9, "r_num": 5})).status == "failed"
    assert z3_verify_constraint(ConstraintSpec("s_ok", "linear_system_coincident", {"a1": 2, "b1": 1, "c1": 5, "a2": 6, "b2": 3, "c2": 15})).status == "verified"
    assert z3_verify_constraint(ConstraintSpec("s_bad", "linear_system_coincident", {"a1": 2, "b1": 1, "c1": 5, "a2": 6, "b2": 2, "c2": 15})).status == "failed"
    assert z3_verify_constraint(ConstraintSpec("p_ok", "pythagorean_triple", {"a": 3, "b": 4, "c": 5})).status == "verified"
    assert z3_verify_constraint(ConstraintSpec("p_bad", "pythagorean_triple", {"a": 3, "b": 4, "c": 6})).status == "failed"
    assert z3_verify_constraint(ConstraintSpec("v_ok", "vector_dot", {"u1": 2, "u2": 3, "v1": 4, "v2": -1, "claimed": 5})).status == "verified"
    assert z3_verify_constraint(ConstraintSpec("v_bad", "vector_dot", {"u1": 2, "u2": 3, "v1": 4, "v2": -1, "claimed": 9})).status == "failed"
    assert z3_verify_constraint(ConstraintSpec("d_ok", "domain_nonneg", {"a_num": -3, "a_den": 4, "b_num": 3, "b_den": 2, "c_num": 0, "lo_num": 0, "hi_num": 2})).status == "verified"
    assert z3_verify_constraint(ConstraintSpec("d_bad", "domain_nonneg", {"a_num": 1, "b_num": 0, "c_num": -1, "lo_num": 0, "hi_num": 2})).status == "failed"
    assert z3_verify_constraint(ConstraintSpec("unk", "unsupported_kind", {})).status == "unverified"  # type: ignore[arg-type]


def test_finding5_and_6_studio_review_gate_and_completeness() -> None:
    """HTTP test: cannot publish before /api/review, and partial exams report `incomplete_blocked`."""
    client = TestClient(studio_server.app)

    home = client.get("/")
    assert home.status_code == 200
    assert "Teacher-Assisted" in home.text

    with patch("mie.convergence.studio_server.load_titan_mm_priors") as m_priors:
        m_priors.return_value = TitanExamPriors(10, 100, 10, 0.5, 0.1, (0.4, 0.5, 0.6), {}, {}, 0.3, 2.0, ())
        tr = client.get("/api/tracks")
        assert tr.status_code == 200
        assert len(tr.json()["tracks"]) == 6

    bad_tr = client.post("/api/generate", json={"track_id": "nonexistent"})
    assert bad_tr.status_code == 400

    gen = client.post("/api/generate", json={"track_id": "k12_year7", "seed": 20261501})
    assert gen.status_code == 200
    data = gen.json()
    sid = data["session_id"]

    # Finding 5: publishing BEFORE /api/review MUST return 409 Conflict!
    premature = client.post("/api/publish", json={"session_id": sid})
    assert premature.status_code == 409

    # Reviewing with empty list -> publishing MUST return 400 Bad Request
    rev_empty = client.post("/api/review", json={"session_id": sid, "approved_ids": []})
    assert rev_empty.status_code == 200
    assert rev_empty.json()["approved_count"] == 0
    assert client.post("/api/publish", json={"session_id": sid}).status_code == 400

    # Unknown session errors
    assert client.post("/api/review", json={"session_id": "missing", "approved_ids": []}).status_code == 404
    assert client.post("/api/publish", json={"session_id": "missing"}).status_code == 404
    assert client.get("/api/download/missing/student").status_code == 404

    if DEFAULT_ATHENA_PIE_SRC.exists():
        # Approve only 1 question -> Finding 6: complete_exam MUST be False!
        one_id = [data["questions"][0]["question_id"]]
        rev_one = client.post("/api/review", json={"session_id": sid, "approved_ids": one_id, "require_all_verified": True})
        assert rev_one.status_code == 200
        pub_one = client.post("/api/publish", json={"session_id": sid})
        assert pub_one.status_code == 200
        pj = pub_one.json()
        assert pj["complete_exam"] is False
        assert pj["exam_status"] == "incomplete_blocked"
        assert "athena_pdf_audit" in pj
        assert client.get(f"/api/download/{sid}/student").status_code == 200
        assert client.get(f"/api/download/{sid}/bad_edition").status_code == 400


def test_finding7_titan_priors_fallback_and_tracks() -> None:
    """Ensure all 6 tracks build cleanly even when local TITAN corpus is absent (Linux CI)."""
    with patch("mie.convergence.track_synthesizers.load_titan_mm_priors", side_effect=FileNotFoundError("no corpus")):
        for tid in ALL_TRACK_IDS:
            eir = build_track_exam_ir(tid, seed=4242)
            assert len(eir.all_questions) > 0
            assert eir.total_marks > 0
            syn = exam_ir_to_synthesized(eir)
            assert len(syn.all_questions) <= len(eir.all_questions)

    with pytest.raises(ValueError, match="Unknown track_id"):
        build_track_exam_ir("invalid_track")


def test_titan_priors_model_and_synthesis_modules(tmp_path: Path) -> None:
    """Exercise TITAN priors loader (or synthetic fixture in CI), composable suite, MM1/MM2, and SM/K12."""
    synth_items = tuple(
        {
            "paper": f"p{i}",
            "facility": 0.3 + 0.05 * (i % 10),
            "marks": 1.0 + (i % 4),
            "has_figure": (i % 3 == 0),
            "is_mc": (i % 2 == 0),
            "text": f"Solve x^{1 + (i % 2)} + {i} = 0 domain integral tangent " * (1 + i % 3),
            "sub_part_count": 1 + (i % 3),
        }
        for i in range(15)
    )
    if Path(os.environ.get("TITAN_DEV_BANK", r"D:\workshop\vce-bank\apex3-dev")).exists():
        priors = load_titan_mm_priors()
        assert priors.mm_papers > 0
        assert priors.mm_empirical_facility_items > 0
    else:
        priors = TitanExamPriors(1, 15, 15, 0.5, 0.15, (0.4, 0.5, 0.6), {}, {}, 0.33, 2.5, synth_items)

    model = fit_honest_difficulty_model(priors)
    pred, cls = model.predict("Find the derivative and domain of f(x) = x^2.", marks=3, has_plot=True, is_mc=False, sub_part_count=2)
    assert 0.05 <= pred <= 0.95
    assert cls in ("easy", "medium", "hard")

    # Composable suite & student verifier coverage
    suite = synthesize_composable_suite(seed=777)
    assert len(suite) == 26
    for q in suite:
        audit = verify_student_question(
            question_id=q.question_id,
            context=q.context,
            conditions=q.conditions,
            part_texts=tuple(p.text for p in q.parts),
            answer_texts=tuple(m.answer_text for m in q.teacher),
            options=q.options,
            key=q.key,
            plot=q.plot,
        )
        assert audit.overall_status == "verified", f"{q.question_id}: {audit.failed_checks}"

    # Adversarial checks in student_verifier
    bad_plot = verify_student_question(
        question_id="P-BAD",
        context="Consider f(x) = x².",
        conditions=(),
        part_texts=("Evaluate f(2).",),
        answer_texts=("4",),
        plot=SynthesizedPlot("x", "f(x)", (0, 2), (0, 10), (((0.0, 5.0), (1.0, 6.0), (2.0, 9.0)),)),
    )
    assert bad_plot.overall_status == "failed"

    bad_mcq = verify_student_question(
        question_id="MC-BAD",
        context="Test.",
        conditions=(),
        part_texts=("Pick.",),
        answer_texts=("1",),
        options=("1", "2/2", "3", "4", "5"),
        key="A",
    )
    assert bad_mcq.overall_status == "failed"

    bad_fence = verify_student_question(
        question_id="F-BAD",
        context="A farmer builds a rectangular enclosure against a straight stone wall using 12 m of fencing for the remaining three sides (Figure 1).",
        conditions=(),
        part_texts=(
            "Express the length parallel to the wall in terms of x, and show A(x) = 12x − 2x².",
            "State the practical domain of A(x).",
            "Use calculus to find the value of x that maximises the area.",
            "Calculate the maximum possible enclosed area.",
            "Find the values of x for which the area is at least 13 m².",
        ),
        answer_texts=("12x - 2x²", "0 < x < 6", "3 m", "18 m²", "3/2 ≤ x ≤ 9/2"),
    )
    assert bad_fence.overall_status == "failed"

    # MM1, MM2, SM/K12 generators
    mm1 = synthesize_mm_exam1(seed=1001)
    mm2 = synthesize_mm_exam2(seed=1001)
    assert mm1.total_marks == 40
    assert mm2.total_marks == 80
    assert all(q.all_verified for q in mm1.all_questions)
    assert all(q.all_verified for q in mm2.all_questions)
    sm_k12 = synthesize_sm_and_k12_samples(seed=1001)
    assert len(sm_k12) == 4
    assert all(q.all_verified for q in sm_k12.values())

    # ATHENA bridge real PDF publication + ATHENA final Student PDF audit
    if DEFAULT_ATHENA_PIE_SRC.exists():
        pub = publish_via_athena_pdf(mm1, tmp_path / "pytest_pdf_smoke", "smoke_mm1")
        assert pub["student_leaks"] == []
        assert pub["student_pdf"]["header_ok"] is True
        assert pub["athena_pdf_audit"]["status"] in ("verified", "unresolved")

    # Additional student_verifier edge cases (complex, vector, PDF, bad stat count, bad plot)
    assert verify_student_question(
        question_id="PDF-BAD", context="A continuous PDF is f(x) = k*x^2 for 0 ≤ x ≤ 3 and 0 otherwise.",
        conditions=(), part_texts=("Find the value of k.",), answer_texts=("1/3",),
    ).overall_status == "failed"
    assert verify_student_question(
        question_id="COMP-BAD", context="Let z = 3 + 4i.",
        conditions=(), part_texts=("Find the modulus |z|.",), answer_texts=("7",),
    ).overall_status == "failed"
    assert verify_student_question(
        question_id="VEC-OK", context="Given vectors u = (2, 3) and v = (4, -1).",
        conditions=(), part_texts=("Calculate the dot product u·v.",), answer_texts=("5",),
    ).overall_status == "verified"
    assert verify_student_question(
        question_id="STAT-N-BAD", context="A random sample of size n = -5 gives sample proportion p̂ = 1/2.",
        conditions=(), part_texts=("Find SE.",), answer_texts=("0.1",),
    ).overall_status == "failed"
    assert verify_student_question(
        question_id="STAT-P-BAD", context="A random sample of size n = 10 gives sample proportion p̂ = 3/2.",
        conditions=(), part_texts=("Find SE.",), answer_texts=("0.1",),
    ).overall_status == "failed"
    assert verify_student_question(
        question_id="PLOT-EMPTY", context="Consider f(x) = x².",
        conditions=(), part_texts=("Evaluate f(1).",), answer_texts=("1",),
        plot=SynthesizedPlot("x", "f(x)", (0, 1), (0, 1), ((),)),
    ).overall_status == "failed"
    assert verify_student_question(
        question_id="MC-FMT", context="Test.", conditions=(), part_texts=("Pick.",),
        answer_texts=("1",), options=("1", "2"), key="Z",
    ).overall_status == "failed"
    assert verify_student_question(
        question_id="F-MODEL-BAD",
        context="A farmer builds a rectangular enclosure using 12 m of fencing.",
        conditions=(),
        part_texts=(
            "Show A(x) = 12x − 3x².",
            "State the practical domain of A(x).",
            "Use calculus to find the value of x that maximises the area.",
            "Calculate the maximum possible enclosed area.",
            "Find the values of x for which the area is at least 13.5 m².",
        ),
        answer_texts=("12x - 3x²", "0 < x < 9", "5 m", "99 m²", "3/2 ≤ x ≤ 9/2"),
    ).overall_status == "failed"
    assert verify_student_question(
        question_id="SE-BAD-KEY",
        context="A random sample of size n = 100 gives sample proportion p̂ = 1/2.",
        conditions=(),
        part_texts=("The standard error √(p̂(1 − p̂)/n) is:",),
        answer_texts=("1/20",),
        options=("1/20", "1/10", "1/4", "1/2", "1"),
        key="B",
    ).overall_status == "failed"
    assert verify_student_question(
        question_id="COMP-SQ-RE", context="Let z = 3 + 4i.",
        conditions=(), part_texts=("Find the real part of the square z².",), answer_texts=("-7",),
    ).overall_status == "verified"
    assert verify_student_question(
        question_id="COMP-SQ-IM", context="Let z = 3 + 4i.",
        conditions=(), part_texts=("Find the imaginary part of the square z².",), answer_texts=("24",),
    ).overall_status == "verified"
    assert verify_student_question(
        question_id="COMP-PROD", context="Let z = 3 + 4i.",
        conditions=(), part_texts=("Find z·z̄ = |z|².",), answer_texts=("25",),
    ).overall_status == "verified"
    assert verify_student_question(
        question_id="VEC-MAG", context="Given vectors u = (3, 4) and v = (1, 2).",
        conditions=(), part_texts=("Calculate |u|.",), answer_texts=("5",),
    ).overall_status == "verified"
    assert verify_student_question(
        question_id="PDF-MEAN", context="A continuous PDF is f(x) = k*x^2 for 0 ≤ x ≤ 3 and 0 otherwise.",
        conditions=(), part_texts=("Find the mean E(X).",), answer_texts=("9/4",),
    ).overall_status == "verified"
    assert verify_student_question(
        question_id="TRIG-DOMAIN-OK",
        context="Consider g(x) = 2cos(3x) for x ∈ [0, π].",
        conditions=(),
        part_texts=("Solve 2cos(3x) = √(2) for x ∈ [0, π].",),
        answer_texts=("(π/12, 7·π/12, 3·π/4)",),
    ).overall_status == "verified"
    # Fail-closed athena_bridge cross-platform tests (runs identically on Linux CI!)
    import json as _json
    import sys as _sys

    from mie.synthesis.athena_bridge import _audit_student_pdf_via_athena, _pdf_summary

    bad_pdf = tmp_path / "not_a_pdf.pdf"
    bad_pdf.write_bytes(b"HELLO")
    with pytest.raises(ValueError, match="Invalid PDF header"):
        _pdf_summary(bad_pdf)

    # Synthetic apex3-dev corpus tests load_titan_mm_priors() on both Linux CI and Windows
    synth_bank = tmp_path / "synth_apex3_dev"
    synth_bank.mkdir()
    (synth_bank / "mm_sample.bank.json").write_text(
        _json.dumps({
            "paper": {"subject": "Mathematical Methods"},
            "questions": [
                {"section": "Section A", "area": "Functions", "marks": 1, "facility": 0.72, "text": "Solve 2x = 4", "figures": [], "sub_parts": []},
                {"section": "Section B", "area": "Calculus", "marks": 4, "facility": 0.45, "text": "Find derivative", "figures": [{"id": "f1"}], "sub_parts": [{"text": "part a"}]},
            ],
        }),
        encoding="utf-8",
    )
    (synth_bank / "bad.bank.json").write_text("{invalid json", encoding="utf-8")
    (synth_bank / "other.bank.json").write_text(_json.dumps({"paper": {"subject": "Physics"}, "questions": []}), encoding="utf-8")
    loaded_p = load_titan_mm_priors(synth_bank)
    assert loaded_p.mm_papers == 1
    assert loaded_p.mm_questions == 2
    assert loaded_p.mm_empirical_facility_items == 2
    with pytest.raises(FileNotFoundError):
        load_titan_mm_priors(tmp_path / "does_not_exist")

    # Synthetic vce_pie.oracle package tests full athena_bridge flow on Linux CI
    fake_pie_src = tmp_path / "fake_pie_src"
    oracle_dir = fake_pie_src / "vce_pie" / "oracle"
    oracle_dir.mkdir(parents=True)
    (fake_pie_src / "vce_pie" / "__init__.py").write_text("", encoding="utf-8")
    (oracle_dir / "__init__.py").write_text("", encoding="utf-8")
    (oracle_dir / "modelling.py").write_text("class Unresolved(Exception): pass\n", encoding="utf-8")
    (oracle_dir / "examiner_visual.py").write_text(
        "from dataclasses import dataclass\n"
        "@dataclass(frozen=True)\n"
        "class Plot:\n"
        "    x_label: str; y_label: str; x_ticks: tuple; y_ticks: tuple; traces: tuple; kind: str = 'curve'\n",
        encoding="utf-8",
    )
    (oracle_dir / "examiner_author.py").write_text(
        "from dataclasses import dataclass\n"
        "@dataclass(frozen=True)\nclass Intent: category: str; content: tuple; cognitive_demand: str; evidence: tuple\n"
        "@dataclass(frozen=True)\nclass Condition: statement: str; evidence: str\n"
        "@dataclass(frozen=True)\nclass MathematicalModel: conditions: tuple; figure: object = None\n"
        "@dataclass(frozen=True)\nclass Prompt: text: str; marks: int; target: str; uses: tuple = ()\n"
        "@dataclass(frozen=True)\nclass Mark: answer: object; working: str; scheme: tuple; alternative: str; misconception: str\n"
        "@dataclass(frozen=True)\nclass Assessment: parts: tuple; teacher: tuple; options: tuple = (); key: str | None = None\n"
        "@dataclass(frozen=True)\nclass Question: intent: Intent; context: str; model: MathematicalModel; assessment: Assessment\n"
        "@dataclass(frozen=True)\nclass Edition:\n"
        "    name: str; reading_minutes: int; writing_minutes: int; instructions: tuple; sections: tuple\n"
        "    def items(self): return tuple(q for _, qs in self.sections for q in qs)\n"
        "def validate_design(q): pass\n",
        encoding="utf-8",
    )
    (oracle_dir / "examiner_pdf.py").write_text(
        "import pymupdf\n"
        "def publish(edition, out, teacher=False):\n"
        "    doc = pymupdf.open()\n"
        "    p = doc.new_page()\n"
        "    p.insert_text((72, 72), 'Teacher edition' if teacher else 'Clean student exam')\n"
        "    doc.save(str(out))\n"
        "    doc.close()\n",
        encoding="utf-8",
    )
    (oracle_dir / "examiner_verify.py").write_text(
        "def equivalent(a, b): return str(a) == str(b)\n"
        "def solve_pdf(path): return ((1, ((4, 1),), None),)\n",
        encoding="utf-8",
    )
    # Remove any cached real vce_pie modules temporarily to test the fake bridge deterministically
    saved_mods = {k: v for k, v in _sys.modules.items() if k.startswith("vce_pie")}
    for k in list(saved_mods):
        del _sys.modules[k]
    saved_path = list(_sys.path)
    try:
        from mie.synthesis.mm_generators import (
            SynthesizedExam,
            SynthesizedMark,
            SynthesizedPart,
            SynthesizedQuestion,
        )
        mini_ok = SynthesizedExam(
            "Mini", "MM", "tf", 5, 10, ("Read carefully.",),
            (("S1", (SynthesizedQuestion(
                "Q1", "MM", "Algebra", "sa", "exam_basic", "easy", 0.7, 2.0,
                "Solve 2x = 8.", (), (SynthesizedPart("Find x.", 1, "solve_deg1"),),
                (SynthesizedMark(4, "4", "x=4", ("Get 4.",), "Check.", "None", "4", "4", True),),
                plot=SynthesizedPlot("x", "y", (0, 1), (0, 1), (((0.0, 0.0), (1.0, 1.0)),)),
            ),)),),
            1,
        )
        fake_pub = publish_via_athena_pdf(mini_ok, tmp_path / "fake_out", "mini_ok", athena_pie_src=fake_pie_src, strict_athena_pdf=True)
        assert fake_pub["athena_pdf_audit"]["status"] == "verified"
        assert fake_pub["athena_pdf_audit"]["answers_matched"] == 1

        # Mismatched teacher answer (999 vs PDF-rebuilt 4) MUST fail ATHENA final PDF audit!
        mini_bad = SynthesizedExam(
            "MiniBad", "MM", "tf", 5, 10, ("Read carefully.",),
            (("S1", (SynthesizedQuestion(
                "Q1", "MM", "Algebra", "sa", "exam_basic", "easy", 0.7, 2.0,
                "Solve 2x = 8.", (), (SynthesizedPart("Find x.", 1, "solve_deg1"),),
                (SynthesizedMark(999, "4", "x=4", ("Get 4.",), "Check.", "None", "4", "4", True),),
            ),)),),
            1,
        )
        with pytest.raises(RuntimeError, match="answer mismatch"):
            publish_via_athena_pdf(mini_bad, tmp_path / "fake_out_bad", "mini_bad", athena_pie_src=fake_pie_src)

        for k in list(_sys.modules):
            if k.startswith("vce_pie"):
                del _sys.modules[k]
        _sys.path[:] = saved_path
        with patch.dict(_sys.modules, {"vce_pie": None}):
            assert _audit_student_pdf_via_athena(bad_pdf, athena_pie_src=tmp_path / "missing")["status"] == "unresolved"
    finally:
        for k in list(_sys.modules):
            if k.startswith("vce_pie"):
                del _sys.modules[k]
        _sys.modules.update(saved_mods)
        _sys.path[:] = saved_path

    # Unique obligation_id Z3 binding blocks proof theft even when two parts share the SAME target!
    from mie.convergence.ir import compute_obligation_id
    from mie.convergence.maxima_backend import maxima_check_equiv, run_maxima_batch

    p_a = PartIR("p_a", "Find the value of x.", 1, "solve_deg1", claimed_answer=3, claimed_answer_text="3")
    p_b = PartIR("p_b", "Find the value of y.", 2, "solve_deg1", claimed_answer=999, claimed_answer_text="999")
    obl_a = compute_obligation_id("OBL-ISO", "p_a", p_a.text, p_a.claimed_answer_text, p_a.marks)
    q_iso = verify_question_ir(QuestionIR(
        question_id="OBL-ISO", subject="Year 7 Mathematics", curriculum_code="AC-Y7",
        aos="Algebra", family_signature="lin_iso", cognitive_demand="foundational_practice",
        difficulty_intent="easy", expected_minutes=2.0, seed=1, context="Solve 2x + 4 = 10.",
        constraints=(ConstraintSpec(
            "lin_a", "linear_solution",
            {"m_num": 2, "m_den": 1, "b_num": 4, "b_den": 1, "rhs_num": 10, "rhs_den": 1, "r_num": 3, "r_den": 1},
            target_obligation_id=obl_a,
        ),),
        parts=(p_a, p_b),
    ))
    assert q_iso.parts[0].obligation_id == obl_a
    assert q_iso.parts[0].prt_nodes[0].status == "verified"
    assert q_iso.parts[1].prt_nodes[0].status == "unverified"
    assert q_iso.verification_status == "unverified"

    # Maxima external CLI adapter tests (unavailable fallback + mocked subprocess true/false/inconclusive)
    with patch("mie.convergence.maxima_backend.find_maxima_binary", return_value=None):
        assert maxima_check_equiv("x+1", "1+x").status == "unavailable"
    with patch("mie.convergence.maxima_backend.find_maxima_binary", return_value="/usr/bin/maxima"):
        with patch("mie.convergence.maxima_backend.subprocess.run") as m_run:
            m_run.return_value.returncode = 0
            m_run.return_value.stdout = "true\n"
            m_run.return_value.stderr = ""
            assert maxima_check_equiv("x+1", "1+x").status == "verified"
            m_run.return_value.stdout = "false\n"
            assert maxima_check_equiv("x+1", "x+2").status == "failed"
            m_run.return_value.stdout = "unknown\n"
            assert maxima_check_equiv("x", "y").status == "unverified"
            m_run.return_value.returncode = 1
            assert run_maxima_batch("bad").status == "unverified"

    # Sanity check helper export
    assert sp.simplify(sp.Integer(1) - sp.Integer(1)) == 0

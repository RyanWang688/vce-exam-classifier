"""Tests for SQLite-persistent studio lifecycle, role enforcement, edit invalidation,
Math-Verify submission grading, Numbas export, and controlled TITAN-prior ablation."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from mie.convergence import (
    PersistentStudioStore,
    build_track_exam_ir,
    export_exam_ir_to_numbas,
    studio_server,
    validate_numbas_export_with_node,
)
from mie.synthesis.titan_priors import TitanExamPriors


def test_persistent_studio_full_lifecycle_roles_and_edit_invalidation(tmp_path: Path) -> None:
    test_store = PersistentStudioStore(db_path=tmp_path / "studio_test.sqlite")
    with (
        patch.object(studio_server, "_STORE", test_store),
        patch.object(studio_server, "STUDIO_OUT_DIR", tmp_path / "exports"),
        patch.dict(studio_server._EXAMS, {}, clear=True),
    ):
        client = TestClient(studio_server.app)

        gen = client.post("/api/generate", json={"track_id": "vce_sm_practice", "seed": 20261701})
        assert gen.status_code == 200
        g = gen.json()
        sid = g["session_id"]
        q0 = g["questions"][0]
        p0 = q0["parts"][0]
        assert g["lifecycle_state"] == "mathematically_verified"

        # Role enforcement: student CANNOT edit, review, or publish!
        assert client.post("/api/edit", json={"session_id": sid, "question_id": q0["question_id"], "new_context": "x"}, headers={"x-role": "student"}).status_code == 403
        assert client.post("/api/review", json={"session_id": sid, "approved_ids": [q0["question_id"]]}, headers={"x-role": "student"}).status_code == 403
        assert client.post("/api/publish", json={"session_id": sid}, headers={"x-role": "student"}).status_code == 403

        # Mandatory review before publish -> 409 Conflict
        assert client.post("/api/publish", json={"session_id": sid}).status_code == 409

        # Review passes
        rev = client.post("/api/review", json={"session_id": sid, "approved_ids": [q0["question_id"]]})
        assert rev.status_code == 200
        assert rev.json()["lifecycle_state"] == "teacher_reviewed"

        # Edit invalidates prior proof AND resets teacher review!
        ed = client.post("/api/edit", json={"session_id": sid, "question_id": q0["question_id"], "new_context": "Let z = 5 + 12i."})
        assert ed.status_code == 200
        assert ed.json()["content_version"] == 2
        assert ed.json()["verification_status"] == "unverified"
        assert ed.json()["reviewed"] is False
        assert client.post("/api/publish", json={"session_id": sid}).status_code == 409

        # Missing session/question/part handling
        assert client.post("/api/edit", json={"session_id": "nope", "question_id": "q", "new_context": "x"}).status_code == 404
        assert client.post("/api/edit", json={"session_id": sid, "question_id": "missing_q", "new_context": "x"}).status_code == 404
        assert client.get("/api/audit/nope").status_code == 404
        assert client.get("/api/export_numbas/nope").status_code == 404
        assert client.get(f"/api/download/{sid}/student").status_code == 404
        assert client.post("/api/evaluate_submission", json={"session_id": "nope", "question_id": "q", "part_id": "p", "student_answer": "1"}).status_code == 404
        assert client.post("/api/evaluate_submission", json={"session_id": sid, "question_id": "missing", "part_id": "p", "student_answer": "1"}).status_code == 404
        assert client.post("/api/evaluate_submission", json={"session_id": sid, "question_id": q0["question_id"], "part_id": "missing", "student_answer": "1"}).status_code == 404

        # Student submission evaluation via Math-Verify
        sub = client.post("/api/evaluate_submission", json={
            "session_id": sid, "question_id": q0["question_id"], "part_id": p0["part_id"], "student_answer": "99999",
        })
        assert sub.status_code == 200
        assert sub.json()["grade_status"] in ("failed", "unverified")

        # Numbas export endpoint
        nb = client.get(f"/api/export_numbas/{sid}")
        assert nb.status_code == 200
        assert nb.json()["type"] == "numbas_exam_export"

        # Persistent SQLite audit trail survived all transitions
        audit = client.get(f"/api/audit/{sid}")
        assert audit.status_code == 200
        actions = [e["action"] for e in audit.json()["events"]]
        assert "generated" in actions
        assert "reviewed" in actions
        assert "edited_invalidated" in actions

        # Re-record publication directly in store to verify persistence hash tracking
        fake_s = tmp_path / "s.pdf"
        fake_t = tmp_path / "t.pdf"
        fake_s.write_bytes(b"%PDF-student")
        fake_t.write_bytes(b"%PDF-teacher")
        hashes = test_store.record_publication(
            session_id=sid, student_pdf_path=fake_s, teacher_pdf_path=fake_t,
            exam_status="incomplete_blocked", complete_exam=False,
            athena_audit={"status": "unresolved"},
        )
        assert len(hashes["student_sha256"]) == 64
        assert test_store.get_session(sid)["lifecycle_state"] == "published"


def test_numbas_exporter_and_controlled_titan_prior_ablation(tmp_path: Path) -> None:
    def _mp(rate: float) -> TitanExamPriors:
        return TitanExamPriors(10, 100, 10, 0.5, 0.1, (0.4, 0.5, 0.6), {}, {}, rate, 3.0, ())

    plot_counts = []
    for rate in (0.05, 0.20, 0.35):
        with patch("mie.convergence.track_synthesizers.load_titan_mm_priors", return_value=_mp(rate)):
            eir = build_track_exam_ir("vce_sm_practice", seed=20261701)
            plot_counts.append(sum(1 for q in eir.all_questions if q.plot is not None))
    assert plot_counts == [1, 2, 3], f"Expected TITAN figure_rate to change plots [1,2,3], got {plot_counts}"

    # Numbas export + Node.js validation (handles missing node gracefully in CI)
    eir_mc = build_track_exam_ir("vce_mm_exam2", seed=20261701)
    out_file = tmp_path / "mm2.numbas.exam.json"
    payload = export_exam_ir_to_numbas(eir_mc, out_path=out_file)
    assert out_file.exists()
    res = validate_numbas_export_with_node(payload)
    assert res["status"] in ("verified", "unavailable")
    with patch("mie.convergence.numbas_exporter.shutil.which", return_value=None):
        assert validate_numbas_export_with_node(payload)["status"] == "unavailable"

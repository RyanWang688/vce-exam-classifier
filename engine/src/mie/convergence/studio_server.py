"""Unified Three-Engine Teacher-Assisted Studio API (SQLite-Persistent, Role-Gated).

Lifecycle (4 distinct states enforced in SQLite):
  generated -> mathematically_verified -> teacher_reviewed -> published

Endpoints:
- GET  /api/tracks                       (TITAN priors + track catalog)
- POST /api/generate                     (TITAN -> NEXUS QuestionIR + Z3/Math-Verify/PRT)
- POST /api/edit                         (teacher role; invalidates prior proof & review!)
- POST /api/review                       (teacher role; mandatory before publish)
- POST /api/publish                      (teacher role; ATHENA PDF + answer-comparison gate)
- POST /api/evaluate_submission          (student answer grading via Math-Verify + SymPy)
- GET  /api/audit/{session_id}           (persistent SQLite audit trail)
- GET  /api/export_numbas/{session_id}   (Numbas .exam JSON export)
- GET  /api/download/{session_id}/{ed}   (Student / Teacher PDF download)
"""

from __future__ import annotations

import sys
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

sys.dont_write_bytecode = True

from mie.convergence.ir import ExamIR  # noqa: E402
from mie.convergence.numbas_exporter import export_exam_ir_to_numbas  # noqa: E402
from mie.convergence.persistent_studio import PersistentStudioStore  # noqa: E402
from mie.convergence.track_synthesizers import (  # noqa: E402
    ALL_TRACK_IDS,
    build_track_exam_ir,
    exam_ir_to_synthesized,
)
from mie.convergence.verifier_backends import math_verify_equiv  # noqa: E402
from mie.synthesis.athena_bridge import publish_via_athena_pdf  # noqa: E402
from mie.synthesis.titan_priors import load_titan_mm_priors  # noqa: E402

ROOT = Path(__file__).resolve().parents[4]
STUDIO_OUT_DIR = ROOT / "docs" / "deliverables" / "studio_exports"

app = FastAPI(title="NEXUS Unified Three-Engine Studio", version="2.0.0")
_STORE = PersistentStudioStore()
# Runtime ExamIR cache indexed by session_id (metadata & audit persisted in SQLite)
_EXAMS: dict[str, ExamIR] = {}


def _require_teacher(x_role: str | None) -> str:
    role = (x_role or "teacher").strip().lower()
    if role != "teacher":
        raise HTTPException(status_code=403, detail=f"Role '{role}' is not permitted; 'teacher' role required.")
    return role


class GenerateRequest(BaseModel):
    track_id: str = "vce_sm_practice"
    seed: int = 20261401


class EditQuestionRequest(BaseModel):
    session_id: str
    question_id: str
    new_context: str


class ReviewRequest(BaseModel):
    session_id: str
    approved_ids: list[str]
    require_all_verified: bool = False


class PublishRequest(BaseModel):
    session_id: str


class SubmissionRequest(BaseModel):
    session_id: str
    question_id: str
    part_id: str
    student_answer: str


@app.get("/", response_class=HTMLResponse)
def studio_home() -> str:
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<title>NEXUS Teacher-Assisted Exam Studio</title></head>"
        "<body><h1>NEXUS · Unified Three-Engine Studio v2</h1>"
        "<p>SQLite-persistent lifecycle: <b>generated</b> → <b>mathematically_verified</b> → "
        "<b>teacher_reviewed</b> → <b>published</b>. <b>Production Status: HOLD.</b></p>"
        "<p>API docs: <a href='/docs'>/docs</a></p></body></html>"
    )


@app.get("/api/tracks")
def list_tracks() -> dict[str, Any]:
    priors = load_titan_mm_priors()
    return {
        "tracks": list(ALL_TRACK_IDS),
        "titan_dev_priors": {
            "mm_papers": priors.mm_papers,
            "mm_questions": priors.mm_questions,
            "empirical_facility_items": priors.mm_empirical_facility_items,
            "figure_rate": priors.figure_rate,
        },
        "production_status": "HOLD",
    }


@app.post("/api/generate")
def generate_exam(req: GenerateRequest) -> dict[str, Any]:
    if req.track_id not in ALL_TRACK_IDS:
        raise HTTPException(status_code=400, detail=f"Unknown track_id: {req.track_id}")
    exam_ir = build_track_exam_ir(req.track_id, seed=req.seed)
    sid = uuid.uuid4().hex[:12]
    all_qs = exam_ir.all_questions
    q_payloads = [
        {
            "question_id": q.question_id,
            "aos": q.aos,
            "total_marks": q.total_marks,
            "context": q.context,
            "verification_status": q.verification_status,
            "z3_proofs": q.verification_evidence.get("z3_proofs", 0),
            "backends": q.verification_evidence.get("backends_used", []),
            "evidence": q.verification_evidence,
            "parts": [
                {
                    "part_id": p.part_id,
                    "text": p.text,
                    "marks": p.marks,
                    "obligation_id": p.obligation_id,
                    "prt_count": len(p.prt_nodes),
                }
                for p in q.parts
            ],
        }
        for q in all_qs
    ]
    _EXAMS[sid] = exam_ir
    _STORE.create_session(
        session_id=sid,
        track_id=exam_ir.exam_id,
        exam_name=exam_ir.name,
        seed=req.seed,
        total_marks=exam_ir.total_marks,
        questions=q_payloads,
    )
    sess = _STORE.get_session(sid) or {}
    return {
        "session_id": sid,
        "track_id": exam_ir.exam_id,
        "name": exam_ir.name,
        "lifecycle_state": sess.get("lifecycle_state", "generated"),
        "total_marks": exam_ir.total_marks,
        "verified_count": sum(1 for q in all_qs if q.verification_status == "verified"),
        "unverified_count": sum(1 for q in all_qs if q.verification_status == "unverified"),
        "failed_count": sum(1 for q in all_qs if q.verification_status == "failed"),
        "questions": q_payloads,
    }


@app.post("/api/edit")
def edit_question(req: EditQuestionRequest, x_role: str | None = Header(default="teacher")) -> dict[str, Any]:
    role = _require_teacher(x_role)
    if not _STORE.get_session(req.session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    res = _STORE.invalidate_question_after_edit(
        session_id=req.session_id,
        question_id=req.question_id,
        new_context=req.new_context,
        actor_role=role,
    )
    if not res:
        raise HTTPException(status_code=404, detail="Question not found in session")
    # Also invalidate in-memory ExamIR copy so stale proof cannot be published!
    exam_ir = _EXAMS.get(req.session_id)
    if exam_ir is not None:
        new_secs = tuple(
            (
                sname,
                tuple(
                    replace(q, context=req.new_context, verification_status="unverified", verification_evidence={})
                    if q.question_id == req.question_id
                    else q
                    for q in qs
                ),
            )
            for sname, qs in exam_ir.sections
        )
        _EXAMS[req.session_id] = replace(exam_ir, sections=new_secs)
    return res


@app.post("/api/review")
def review_exam(req: ReviewRequest, x_role: str | None = Header(default="teacher")) -> dict[str, Any]:
    role = _require_teacher(x_role)
    sess = _STORE.get_session(req.session_id)
    exam_ir = _EXAMS.get(req.session_id)
    if not sess or exam_ir is None:
        raise HTTPException(status_code=404, detail="Session not found")
    failed_ids = {q.question_id for q in exam_ir.all_questions if q.verification_status == "failed"}
    unverified_ids = {q.question_id for q in exam_ir.all_questions if q.verification_status == "unverified"}
    blocked_ids = failed_ids | (unverified_ids if req.require_all_verified else set())
    safe_approved = sorted(set(req.approved_ids) - blocked_ids)
    blocked_failed = sorted(failed_ids & set(req.approved_ids))
    blocked_unver = sorted(unverified_ids & set(req.approved_ids)) if req.require_all_verified else []
    _STORE.record_review(
        session_id=req.session_id,
        actor_role=role,
        approved_ids=safe_approved,
        require_all_verified=req.require_all_verified,
        blocked_failed_ids=blocked_failed,
        blocked_unverified_ids=blocked_unver,
    )
    return {
        "session_id": req.session_id,
        "lifecycle_state": "teacher_reviewed",
        "reviewed": True,
        "approved_count": len(safe_approved),
        "blocked_failed_ids": blocked_failed,
        "blocked_unverified_ids": blocked_unver,
    }


@app.post("/api/publish")
def publish_exam(req: PublishRequest, x_role: str | None = Header(default="teacher")) -> dict[str, Any]:
    role = _require_teacher(x_role)
    sess = _STORE.get_session(req.session_id)
    exam_ir = _EXAMS.get(req.session_id)
    if not sess or exam_ir is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if not sess["reviewed"]:
        raise HTTPException(status_code=409, detail="Teacher review is required before publication (call POST /api/review first).")
    approved_set = set(sess["approved_ids"])
    syn_exam = exam_ir_to_synthesized(
        exam_ir,
        approved_ids=approved_set,
        require_all_verified=sess["require_all_verified"],
    )
    if not syn_exam.all_questions:
        raise HTTPException(status_code=400, detail="No approved verifiable questions available for publication.")
    out_dir = STUDIO_OUT_DIR / req.session_id
    pub = publish_via_athena_pdf(syn_exam, out_dir, exam_ir.exam_id)

    expected_q = len(exam_ir.all_questions)
    published_q = pub["questions"]
    complete_exam = published_q == expected_q
    any_unverified = any(
        q.verification_status != "verified"
        for q in exam_ir.all_questions
        if q.question_id in approved_set
    )
    exam_status = (
        "incomplete_blocked"
        if not complete_exam
        else ("complete_with_unverified" if any_unverified else "complete_verified")
    )
    hashes = _STORE.record_publication(
        session_id=req.session_id,
        student_pdf_path=Path(pub["student_pdf"]["path"]),
        teacher_pdf_path=Path(pub["teacher_pdf"]["path"]),
        exam_status=exam_status,
        complete_exam=complete_exam,
        athena_audit=pub["athena_pdf_audit"],
        actor_role=role,
    )
    return {
        "session_id": req.session_id,
        "lifecycle_state": "published",
        "expected_questions": expected_q,
        "questions_published": published_q,
        "complete_exam": complete_exam,
        "exam_status": exam_status,
        "total_marks": pub["total_marks"],
        "student_pages": pub["student_pdf"]["pages"],
        "teacher_pages": pub["teacher_pdf"]["pages"],
        "student_leaks": pub["student_leaks"],
        "student_sha256": hashes["student_sha256"],
        "athena_pdf_audit": pub["athena_pdf_audit"],
    }


@app.post("/api/evaluate_submission")
def evaluate_submission(req: SubmissionRequest) -> dict[str, Any]:
    exam_ir = _EXAMS.get(req.session_id)
    if exam_ir is None:
        raise HTTPException(status_code=404, detail="Session not found")
    target_q = next((q for q in exam_ir.all_questions if q.question_id == req.question_id), None)
    if target_q is None:
        raise HTTPException(status_code=404, detail="Question not found")
    target_p = next((p for p in target_q.parts if p.part_id == req.part_id), None)
    if target_p is None:
        raise HTTPException(status_code=404, detail="Part not found")
    gold = target_p.claimed_answer_latex or target_p.claimed_answer_text
    mv = math_verify_equiv(f"${gold}$", f"${req.student_answer}$")
    _STORE.record_submission(
        session_id=req.session_id,
        question_id=req.question_id,
        part_id=req.part_id,
        student_answer=req.student_answer,
        grade_status=mv.status,
        feedback=mv.detail,
    )
    return {
        "session_id": req.session_id,
        "question_id": req.question_id,
        "part_id": req.part_id,
        "grade_status": mv.status,
        "marks_awarded": target_p.marks if mv.status == "verified" else 0,
        "marks_possible": target_p.marks,
        "backend": mv.backend,
        "feedback": mv.detail,
    }


@app.get("/api/audit/{session_id}")
def get_audit(session_id: str) -> dict[str, Any]:
    sess = _STORE.get_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"session": sess, "events": _STORE.get_audit_trail(session_id)}


@app.get("/api/export_numbas/{session_id}")
def export_numbas(session_id: str) -> dict[str, Any]:
    exam_ir = _EXAMS.get(session_id)
    if exam_ir is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return export_exam_ir_to_numbas(exam_ir)


@app.get("/api/download/{session_id}/{edition}")
def download_pdf(session_id: str, edition: str) -> FileResponse:
    if edition not in ("student", "teacher"):
        raise HTTPException(status_code=400, detail="edition must be 'student' or 'teacher'")
    path = STUDIO_OUT_DIR / session_id
    if not path.exists():
        raise HTTPException(status_code=404, detail="Published PDF not found")
    suffix = "_STUDENT.pdf" if edition == "student" else "_TEACHER.pdf"
    matches = list(path.glob(f"*{suffix}"))
    if not matches:
        raise HTTPException(status_code=404, detail="Published PDF not found")
    return FileResponse(matches[0], media_type="application/pdf", filename=matches[0].name)

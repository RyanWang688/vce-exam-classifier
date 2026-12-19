"""Teacher-Assisted Three-Engine Authoring Studio (FastAPI, local-only, CPU-first).

Closed loop:
  Teacher selects curriculum & seed
    -> TITAN authorized Dev corpus priors (read-only)
    -> NEXUS Unified QuestionIR + Z3 SMT / Math-Verify / PRT independent verification
    -> Teacher reviews & approves/rejects each question (fail-closed)
    -> ATHENA native PyMuPDF Student + Teacher PDF export
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

sys.dont_write_bytecode = True

from mie.convergence.ir import ExamIR  # noqa: E402
from mie.convergence.track_synthesizers import (  # noqa: E402
    ALL_TRACK_IDS,
    build_track_exam_ir,
    exam_ir_to_synthesized,
)
from mie.synthesis.athena_bridge import publish_via_athena_pdf  # noqa: E402
from mie.synthesis.titan_priors import load_titan_mm_priors  # noqa: E402

ROOT = Path(__file__).resolve().parents[4]
STUDIO_OUT_DIR = ROOT / "docs" / "deliverables" / "studio_exports"

app = FastAPI(title="NEXUS Teacher-Assisted Exam Studio", version="1.0.0")

# In-memory session store (single local teacher workstation)
_SESSIONS: dict[str, dict[str, Any]] = {}


class GenerateRequest(BaseModel):
    track_id: str = "vce_sm_practice"
    seed: int = 20261401


class ReviewRequest(BaseModel):
    session_id: str
    approved_ids: list[str]
    require_all_verified: bool = False


class PublishRequest(BaseModel):
    session_id: str


@app.get("/", response_class=HTMLResponse)
def studio_home() -> str:
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><title>NEXUS Teacher-Assisted Exam Studio</title>
<style>
  body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:1080px;margin:24px auto;padding:0 16px;background:#f8fafc;color:#0f172a}
  .bar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;background:#fff;padding:16px;border-radius:10px;box-shadow:0 1px 4px rgba(0,0,0,.08);margin-bottom:18px}
  button{background:#0f172a;color:#fff;border:0;padding:8px 16px;border-radius:6px;cursor:pointer;font-weight:600}
  button:disabled{opacity:.45;cursor:not-allowed}
  select,input{padding:7px 10px;border:1px solid #cbd5e1;border-radius:6px}
  .card{background:#fff;padding:14px 16px;border-radius:10px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,.06);border-left:5px solid #94a3b8}
  .card.verified{border-left-color:#16a34a}
  .card.unverified{border-left-color:#d97706}
  .card.failed{border-left-color:#dc2626}
  .badge{display:inline-block;padding:2px 8px;border-radius:99px;font-size:12px;font-weight:700;margin-left:8px}
  .b-verified{background:#dcfce7;color:#166534}.b-unverified{background:#fef3c7;color:#92400e}.b-failed{background:#fee2e2;color:#991b1b}
  .meta{font-size:12px;color:#475569;margin-top:4px}
  .status{font-size:13px;color:#334155;margin:8px 0}
  a.dl{display:inline-block;margin-right:12px;color:#1d4ed8;font-weight:600}
</style>
</head>
<body>
<h1>NEXUS · Teacher-Assisted Exam Studio</h1>
<p class="status">Three-engine closed loop: <b>TITAN</b> Dev priors → <b>NEXUS</b> QuestionIR + Z3 SMT / PRT verifier → <b>Teacher review</b> → <b>ATHENA</b> native PyMuPDF PDFs. <b>Production Status: HOLD.</b></p>
<div class="bar">
  <label>Track: <select id="track">
    <option value="vce_mm_exam1">VCE Math Methods — Exam 1 (40m)</option>
    <option value="vce_mm_exam2">VCE Math Methods — Exam 2 (80m)</option>
    <option value="vce_sm_practice" selected>VCE Specialist Math — Practice (40m)</option>
    <option value="k12_year7">Year 7 — Practice Worksheet</option>
    <option value="k12_year9">Year 9 — Practice Worksheet</option>
    <option value="k12_year10">Year 10 — Practice Worksheet</option>
  </select></label>
  <label>Seed: <input id="seed" type="number" value="20261401"></label>
  <button onclick="gen()">1. Generate &amp; Verify</button>
  <button id="pubBtn" onclick="pub()" disabled>2. Publish Approved PDFs</button>
</div>
<div id="summary" class="status"></div>
<div id="links"></div>
<div id="list"></div>
<script>
let sid = null, questions = [];
async function gen(){
  document.getElementById('summary').textContent = 'Generating & verifying with Z3 SMT + independent resolver...';
  document.getElementById('links').innerHTML = '';
  const r = await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({track_id:track.value,seed:Number(seed.value)})});
  const d = await r.json();
  sid = d.session_id; questions = d.questions;
  document.getElementById('pubBtn').disabled = false;
  document.getElementById('summary').textContent = `${d.name} | Total marks: ${d.total_marks} | Z3/Indep verified: ${d.verified_count}/${d.questions.length} | Failed (blocked): ${d.failed_count}`;
  document.getElementById('list').innerHTML = questions.map(q => `
    <div class="card ${q.verification_status}">
      <label><input type="checkbox" class="apv" value="${q.question_id}" ${q.verification_status!=='failed'?'checked':''} ${q.verification_status==='failed'?'disabled':''}>
      <b>${q.question_id}</b> — ${q.aos} (${q.total_marks}m)</label>
      <span class="badge b-${q.verification_status}">${q.verification_status.toUpperCase()}</span>
      <div>${q.context}</div>
      ${q.parts.map((p,i)=>`<div class="meta">(${String.fromCharCode(97+i)}) ${p.text} [${p.marks}m] · PRT nodes: ${p.prt_count}</div>`).join('')}
      <div class="meta">Z3 proofs: ${q.z3_proofs} · Backends: ${q.backends.join(', ')||'none'}</div>
    </div>`).join('');
}
async function pub(){
  const approved = [...document.querySelectorAll('.apv:checked')].map(el=>el.value);
  await fetch('/api/review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({session_id:sid,approved_ids:approved})});
  const r = await fetch('/api/publish',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({session_id:sid})});
  const d = await r.json();
  if(!r.ok){document.getElementById('links').textContent='Error: '+d.detail;return;}
  document.getElementById('links').innerHTML =
    `<a class="dl" href="/api/download/${d.session_id}/student">Download Student PDF (${d.student_pages}p, ${d.student_leaks.length} leaks)</a>` +
    `<a class="dl" href="/api/download/${d.session_id}/teacher">Download Teacher PDF (${d.teacher_pages}p)</a>`;
}
</script>
</body></html>"""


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
    exam_ir: ExamIR = build_track_exam_ir(req.track_id, seed=req.seed)
    sid = uuid.uuid4().hex[:12]
    all_qs = exam_ir.all_questions
    _SESSIONS[sid] = {
        "exam_ir": exam_ir,
        "reviewed": False,  # Mandatory teacher review gate: CANNOT publish before /api/review!
        "approved_ids": set(),  # Empty by default — zero auto-approval of unverified items!
        "require_all_verified": False,
        "published": None,
    }
    return {
        "session_id": sid,
        "track_id": exam_ir.exam_id,
        "name": exam_ir.name,
        "total_marks": exam_ir.total_marks,
        "verified_count": sum(1 for q in all_qs if q.verification_status == "verified"),
        "unverified_count": sum(1 for q in all_qs if q.verification_status == "unverified"),
        "failed_count": sum(1 for q in all_qs if q.verification_status == "failed"),
        "questions": [
            {
                "question_id": q.question_id,
                "aos": q.aos,
                "total_marks": q.total_marks,
                "context": q.context,
                "verification_status": q.verification_status,
                "z3_proofs": q.verification_evidence.get("z3_proofs", 0),
                "backends": q.verification_evidence.get("backends_used", []),
                "parts": [
                    {"text": p.text, "marks": p.marks, "prt_count": len(p.prt_nodes)}
                    for p in q.parts
                ],
            }
            for q in all_qs
        ],
    }


@app.post("/api/review")
def review_exam(req: ReviewRequest) -> dict[str, Any]:
    sess = _SESSIONS.get(req.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    exam_ir: ExamIR = sess["exam_ir"]
    failed_ids = {q.question_id for q in exam_ir.all_questions if q.verification_status == "failed"}
    unverified_ids = {q.question_id for q in exam_ir.all_questions if q.verification_status == "unverified"}
    blocked_ids = failed_ids | (unverified_ids if req.require_all_verified else set())
    safe_approved = set(req.approved_ids) - blocked_ids
    sess["reviewed"] = True
    sess["approved_ids"] = safe_approved
    sess["require_all_verified"] = req.require_all_verified
    return {
        "session_id": req.session_id,
        "reviewed": True,
        "approved_count": len(safe_approved),
        "blocked_failed_ids": sorted(failed_ids & set(req.approved_ids)),
        "blocked_unverified_ids": sorted(unverified_ids & set(req.approved_ids)) if req.require_all_verified else [],
    }


@app.post("/api/publish")
def publish_exam(req: PublishRequest) -> dict[str, Any]:
    sess = _SESSIONS.get(req.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    if not sess.get("reviewed"):
        raise HTTPException(status_code=409, detail="Teacher review is required before publication (call POST /api/review first).")
    exam_ir: ExamIR = sess["exam_ir"]
    syn_exam = exam_ir_to_synthesized(
        exam_ir,
        approved_ids=sess["approved_ids"],
        require_all_verified=sess["require_all_verified"],
    )
    if not syn_exam.all_questions:
        raise HTTPException(status_code=400, detail="No approved verifiable questions available for publication.")
    out_dir = STUDIO_OUT_DIR / req.session_id
    pub = publish_via_athena_pdf(syn_exam, out_dir, exam_ir.exam_id)
    sess["published"] = pub

    expected_q = len(exam_ir.all_questions)
    published_q = pub["questions"]
    complete_exam = published_q == expected_q
    any_unverified = any(
        q.verification_status != "verified"
        for q in exam_ir.all_questions
        if q.question_id in sess["approved_ids"]
    )
    if not complete_exam:
        exam_status = "incomplete_blocked"
    elif any_unverified:
        exam_status = "complete_with_unverified"
    else:
        exam_status = "complete_verified"

    return {
        "session_id": req.session_id,
        "expected_questions": expected_q,
        "questions_published": published_q,
        "complete_exam": complete_exam,
        "exam_status": exam_status,
        "total_marks": pub["total_marks"],
        "student_pages": pub["student_pdf"]["pages"],
        "teacher_pages": pub["teacher_pdf"]["pages"],
        "student_leaks": pub["student_leaks"],
        "athena_pdf_audit": pub["athena_pdf_audit"],
    }


@app.get("/api/download/{session_id}/{edition}")
def download_pdf(session_id: str, edition: str) -> FileResponse:
    sess = _SESSIONS.get(session_id)
    if not sess or not sess.get("published"):
        raise HTTPException(status_code=404, detail="Published PDF not found")
    if edition not in ("student", "teacher"):
        raise HTTPException(status_code=400, detail="edition must be 'student' or 'teacher'")
    path = Path(sess["published"][f"{edition}_pdf"]["path"])
    return FileResponse(path, media_type="application/pdf", filename=path.name)

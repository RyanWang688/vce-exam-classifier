# ruff: noqa: B008  (FastAPI dependency injection uses Depends() in defaults by design)
"""OLYMPUS API v1 (FastAPI). Every route resolves a bearer token to an Actor; the store enforces access.

Run locally only (127.0.0.1); see run_api.py. Production: HOLD.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from olympus_platform.adaptive import service as adaptive
from olympus_platform.gateway.gateway import Gateway, PolicyRefused
from olympus_platform.gateway.gateway import Request as GReq
from olympus_platform.grading import service as grading
from olympus_platform.itemgen import service as itemgen
from olympus_platform.learner import importers
from olympus_platform.learner import models as M
from olympus_platform.learner.states import submission_states
from olympus_platform.learner.store import AccessDenied, Actor, Rejected, Store
from olympus_platform.mastery import service as mastery
from olympus_platform.reports import service as reports

API_VERSION = "olympus-api/1.0.0"
ROOT = Path(__file__).resolve().parents[2]


class GenerateIn(BaseModel):
    seed: int
    domain: str = "rates"
    variant: int = 0
    focus: str = "mixed"
    difficulty: Literal["foundation", "standard", "stretch"] = "standard"


class AdaptiveIn(BaseModel):
    student_ids: list[str]
    common_marks: int = Field(6, ge=0, le=40)
    personal_marks: int = Field(10, ge=0, le=60)
    quiz_id: str | None = None


class DiagnosticIn(BaseModel):
    max_marks: int = Field(16, ge=4, le=60)
    quiz_id: str | None = None


class ItemsIn(BaseModel):
    nodes: list[str] = []
    misconceptions: list[str] = []
    count: int = Field(4, ge=1, le=20)
    seed: int | None = None


class ReviewIn(BaseModel):
    notes: str


class PublishIn(BaseModel):
    acknowledged_unverified: list[str] = []
    reason: str = ""


class AssignIn(BaseModel):
    student_ids: list[str]
    due: str | None = None


class ScheduleIn(BaseModel):
    student_ids: list[str]
    kind: Literal["adaptive", "diagnostic"] = "adaptive"
    start: date
    every_days: int = Field(7, ge=1, le=60)
    count: int = Field(4, ge=1, le=52)
    common_marks: int = 6
    personal_marks: int = 10


class SubmissionIn(BaseModel):
    assessment_id: str
    responses: list[M.PartResponse] = Field(max_length=400)
    supersedes: str | None = None
    student_id: str | None = None  # only for the system actor submitting for a virtual student


class Decision(BaseModel):
    kind: Literal["marking_evidence", "error_diagnosis"]
    id: str
    status: str
    note: str = ""
    awarded: float | None = None


class FeedbackIn(BaseModel):
    decisions: list[Decision] = []


class ReportIn(BaseModel):
    period: Literal["weekly", "monthly", "annual", "assessment"] = "weekly"
    end: datetime | None = None


class DecideIn(BaseModel):
    status: str
    note: str = ""


def _default_generator(store: Store, job_id: str, req: dict, school_id: str, teacher_id: str):
    """Runs the OLYMPUS pipeline in a subprocess under the unified profile, then imports the sealed bundle."""
    out = Path(os.environ.get("LOCALAPPDATA", ROOT)) / "ATHENA-Olympus" / "studio-unified" / f"api-{job_id}"
    env = {**os.environ, "OLYMPUS_PROFILE": "unified", "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1", "OPENBLAS_NUM_THREADS": "1",
           "PYTHONPATH": os.pathsep.join([str(ROOT / "pie" / "src"), str(ROOT)])}
    if shutil.which("git") is None:  # same requirement as pie/olympus/start-unified.cmd
        found = sorted(Path(os.environ.get("LOCALAPPDATA", "")).glob("GitHubDesktop/app-*/resources/app/git/cmd/git.exe"))
        if found:
            env["PATH"] = str(found[-1].parent) + os.pathsep + env.get("PATH", "")
    store.update_job(job_id, "RUNNING")
    p = subprocess.run([sys.executable, "-B", str(ROOT / "olympus_platform" / "api" / "generate_worker.py"), str(out), json.dumps(req)],
                       capture_output=True, text=True, encoding="utf-8", env=env, cwd=str(ROOT), timeout=1800, check=False)
    if p.returncode != 0:
        store.update_job(job_id, "FAILED", {"error": (p.stderr or "")[-2000:]})
        return
    res = json.loads(p.stdout.strip().splitlines()[-1])
    import_bundle(store, job_id, res["paper"], school_id, teacher_id)


def import_bundle(store: Store, job_id: str, paper_dir: str, school_id: str, teacher_id: str):
    teacher = store.actor(teacher_id)
    ids = []
    for a, qs in importers.assessments_from_bundle(paper_dir, school_id, teacher_id):
        store.add_assessment(teacher, a, qs)
        ids.append(a.id)
    store.update_job(job_id, "REQUIRES_HUMAN_REVIEW", {"paper": str(paper_dir), "assessments": ids})
    return ids


MAX_BODY = 2_000_000  # bytes


def create_app(store: Store, gateway: Gateway | None = None, generator=None) -> FastAPI:
    app = FastAPI(title="OLYMPUS API", version=API_VERSION)
    gen = generator or _default_generator

    @app.middleware("http")
    async def _body_limit(request: Request, call_next):
        # refuse oversized bodies before they are read; field limits then bound what a single answer can cost
        try:
            size = int(request.headers.get("content-length") or 0)
        except ValueError:
            size = MAX_BODY + 1
        if size > (25_000_000 if request.url.path == "/v1/uploads" else MAX_BODY):
            return JSONResponse({"error": "too_large", "detail": f"request body over {MAX_BODY} bytes"}, status_code=413)
        return await call_next(request)

    @app.exception_handler(AccessDenied)
    async def _denied(_: Request, e: AccessDenied):
        return JSONResponse({"error": "forbidden", "detail": str(e)}, status_code=403)

    @app.exception_handler(PermissionError)
    async def _perm(_: Request, e: PermissionError):
        return JSONResponse({"error": "forbidden", "detail": str(e)}, status_code=403)

    @app.exception_handler(Rejected)
    async def _rejected(_: Request, e: Rejected):
        return JSONResponse({"error": "rejected", "detail": str(e)}, status_code=409)

    @app.exception_handler(sqlite3.OperationalError)
    async def _busy(_: Request, e: sqlite3.OperationalError):
        if "locked" in str(e) or "busy" in str(e):
            # nothing was written (the transaction never began or was rolled back): the client may simply retry
            return JSONResponse({"error": "busy", "detail": "the service is busy; retry shortly"}, status_code=503,
                                headers={"Retry-After": "2"})
        raise e

    @app.exception_handler(KeyError)
    async def _missing(_: Request, e: KeyError):
        return JSONResponse({"error": "not_found", "detail": str(e)}, status_code=404)

    def actor(authorization: str = Header(default="")) -> Actor:
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "bearer token required")
        try:
            return store.actor_for_token(authorization[7:])
        except AccessDenied as e:
            raise HTTPException(401, "invalid token") from e

    def system_for(a: Actor) -> Actor:
        return Actor("system", "system", a.school_id)

    def teacher(a: Actor = Depends(actor)) -> Actor:
        if a.role != "teacher":
            raise HTTPException(403, "teacher only")
        return a

    @app.get("/v1/health")
    def health():
        return {"api": API_VERSION, "production": "HOLD", "schema": store.schema_version()}

    # ---- assessments ---------------------------------------------------------------------
    @app.post("/v1/assessments/generate", status_code=202)
    def generate(body: GenerateIn, a: Actor = Depends(teacher)):
        jid = uuid.uuid4().hex
        req = body.model_dump()
        store.add_job(a, jid, "generate", req)
        import threading

        threading.Thread(target=gen, args=(store, jid, req, a.school_id, a.user_id), daemon=True).start()
        return {"job": jid, "status": "QUEUED"}

    @app.get("/v1/jobs/{job_id}")
    def job(job_id: str, a: Actor = Depends(actor)):
        return store.job(a, job_id)

    @app.post("/v1/assessments/adaptive")
    def make_adaptive(body: AdaptiveIn, a: Actor = Depends(teacher)):
        qid = body.quiz_id or f"AQ-{uuid.uuid4().hex[:8]}"
        return {"quizzes": adaptive.adaptive_quizzes(store, a, qid, body.student_ids, common_marks=body.common_marks,
                                                     personal_marks=body.personal_marks)}

    @app.post("/v1/assessments/diagnostic")
    def make_diagnostic(body: DiagnosticIn, a: Actor = Depends(teacher)):
        return adaptive.diagnostic_quiz(store, a, body.quiz_id or f"DQ-{uuid.uuid4().hex[:8]}", max_marks=body.max_marks)

    @app.post("/v1/items/generate", status_code=201)
    def generate_items(body: ItemsIn, a: Actor = Depends(teacher)):
        """Original, independently verified practice items as a DRAFT set (teacher review before any use)."""
        aid, rep = itemgen.generate_practice(store, a, nodes=body.nodes, misconceptions=body.misconceptions, count=body.count,
                                             seed=body.seed)
        return {"assessment": aid, "status": "DRAFT" if aid else None, "report": rep}

    @app.get("/v1/assessments/{aid}")
    def get_assessment(aid: str, a: Actor = Depends(actor)):
        asm, qs = store.assessment(a, aid)
        out = asm.model_dump(mode="json")
        if a.role == "student":
            out.pop("source", None)
        return {"assessment": out, "questions": qs}

    @app.post("/v1/assessments/{aid}/review")
    def review(aid: str, body: ReviewIn, a: Actor = Depends(teacher)):
        store.review_assessment(a, aid, body.notes)
        return {"assessment": aid, "status": "REVIEWED"}

    @app.post("/v1/assessments/{aid}/publish")
    def publish(aid: str, body: PublishIn, a: Actor = Depends(teacher)):
        store.publish_assessment(a, aid, body.acknowledged_unverified, body.reason)
        return {"assessment": aid, "status": "PUBLISHED", "production": "HOLD"}

    @app.post("/v1/assessments/{aid}/assign")
    def assign(aid: str, body: AssignIn, a: Actor = Depends(teacher)):
        store.assign(a, aid, body.student_ids, body.due)
        return {"assessment": aid, "assigned": body.student_ids}

    @app.post("/v1/assessments/schedule")
    def schedule(body: ScheduleIn, a: Actor = Depends(teacher)):
        entries = reports.plan_schedule(a, body.student_ids, kind=body.kind, start=body.start, every_days=body.every_days,
                                        count=body.count, common_marks=body.common_marks, personal_marks=body.personal_marks)
        store.add_schedule(a, entries)
        return {"schedule": [e.model_dump(mode="json") for e in entries]}

    @app.post("/v1/schedule/run")
    def run_schedule(on: date | None = None, a: Actor = Depends(teacher)):
        return {"drafted": [d for d in reports.run_due(store, system_for(a), on or datetime.now(UTC).date())]}

    # ---- submissions ---------------------------------------------------------------------
    @app.post("/v1/submissions", status_code=201)
    def submit(body: SubmissionIn, a: Actor = Depends(actor)):
        sid = a.student_id if a.role == "student" else body.student_id
        if not sid:
            raise HTTPException(422, "student_id required")
        sub = M.StudentSubmission(id=f"sub-{uuid.uuid4().hex[:12]}", school_id=a.school_id, student_id=sid,
                                  assessment_id=body.assessment_id, responses=tuple(body.responses), supersedes=body.supersedes,
                                  channel="virtual" if a.role == "system" else "typed")
        store.submit(a, sub)
        return {"submission": sub.id, "status": "RECEIVED"}

    @app.post("/v1/submissions/{sid}/grade")
    def grade(sid: str, a: Actor = Depends(teacher)):
        sub = store.submission_internal(sid)
        store.student(a, sub.student_id)  # teacher must see the student
        out = grading.grade(store, system_for(a), sid)
        mastery.recompute(store, system_for(a), sub.student_id)
        return out

    @app.post("/v1/submissions/{sid}/feedback")
    def feedback(sid: str, body: FeedbackIn, a: Actor = Depends(teacher)):
        sub = store.submission_internal(sid)
        store.student(a, sub.student_id)
        done = []
        for d in body.decisions:
            upd = {"awarded": d.awarded} if d.awarded is not None else None
            rec = store.teacher_decide(a, d.kind, d.id, d.status, d.note, upd)
            done.append({"id": d.id, "status": rec.status})
        mastery.recompute(store, system_for(a), sub.student_id)
        return {"submission": sid, "decisions": done, "feedback": _feedback(store, a, sub)}

    @app.get("/v1/submissions/{sid}/feedback")
    def get_feedback(sid: str, a: Actor = Depends(actor)):
        sub = store.submission_internal(sid)
        return {"submission": sid, "feedback": _feedback(store, a, sub)}

    @app.get("/v1/submissions/{sid}/status")
    def submission_status(sid: str, a: Actor = Depends(teacher)):
        """Every mark in exactly one state: correct/partial/incorrect/not_attempted/not_yet_graded/cannot_auto_grade."""
        sub = store.submission_internal(sid)
        store.student(a, sub.student_id)
        ev = [e for e in store.records(a, "marking_evidence", sub.student_id) if e.submission_id == sid]
        return {"submission": sid, **submission_states(store.questions_internal(sub.assessment_id), ev)}

    def _feedback(st: Store, a: Actor, sub: M.StudentSubmission):
        ev = [e for e in st.records(a, "marking_evidence", sub.student_id) if e.submission_id == sub.id]
        dg = [d for d in st.records(a, "error_diagnosis", sub.student_id) if d.submission_id == sub.id]
        g = gateway
        out = []
        for e in ev:
            ds = [d for d in dg if d.part_id == e.part_id]
            text = ""
            if g is not None and ds:
                r = g.complete("local-rules", GReq(school_id=a.school_id, purpose="feedback_draft", prompt="",
                                                   meta={"template": "{why} Next step: {next}",
                                                         "fields": {"why": ds[0].explanation,
                                                                    "next": reports.ACTIONS.get(ds[0].category, "review this skill with your teacher.")}}))
                text = r.text
            out.append({"part": e.part_id, "awarded": e.awarded, "available": e.available, "status": e.status, "method": e.method,
                        "diagnoses": [{"category": d.category, "explanation": d.explanation, "status": d.status} for d in ds],
                        "comment": text})
        return out

    # ---- students ------------------------------------------------------------------------
    @app.get("/v1/students/{sid}/mastery")
    def get_mastery(sid: str, a: Actor = Depends(actor)):
        cur = mastery.current(store, a, sid)
        return {"student": sid, "model": "olympus-mastery-beta/1",
                "nodes": sorted((m.model_dump(mode="json") for m in cur.values()), key=lambda m: m["estimate"])}

    @app.get("/v1/students/{sid}/learning-history")
    def history(sid: str, a: Actor = Depends(actor)):
        subs = store.records(a, "submission", sid)
        ev = store.records(a, "marking_evidence", sid)
        rows = []
        for s in subs:
            mine = [e for e in ev if e.submission_id == s.id]
            rows.append({"submission": s.id, "assessment": s.assessment_id, "submitted_at": s.submitted_at,
                         "supersedes": s.supersedes, "awarded": sum(e.awarded for e in mine), "available": sum(e.available for e in mine),
                         "graded_parts": len(mine)})
        return {"student": sid, "history": rows, "assignments": store.assignments(a, sid)}

    @app.get("/v1/students/{sid}/reports")
    def get_reports(sid: str, a: Actor = Depends(actor)):
        return {"student": sid, "reports": [r.model_dump(mode="json") for r in store.records(a, "report", sid)]}

    @app.post("/v1/students/{sid}/reports", status_code=201)
    def make_report(sid: str, body: ReportIn, a: Actor = Depends(teacher)):
        rep = reports.build_report(store, a, sid, body.period, body.end or datetime.now(UTC))
        return rep.model_dump(mode="json")

    @app.post("/v1/reports/{rid}/decision")
    def decide_report(rid: str, body: DecideIn, a: Actor = Depends(teacher)):
        return store.teacher_decide(a, "report", rid, body.status, body.note).model_dump(mode="json")

    @app.get("/v1/students/{sid}/intervention-signals")
    def signals(sid: str, a: Actor = Depends(teacher)):
        return {"student": sid, **reports.intervention_signals(store, a, sid)}

    @app.post("/v1/students/{sid}/interventions", status_code=201)
    def interventions(sid: str, a: Actor = Depends(teacher)):
        plan = reports.propose_interventions(store, a, sid)
        return {"student": sid, "plan": plan.model_dump(mode="json") if plan else None}

    @app.post("/v1/interventions/{iid}/decision")
    def decide_intervention(iid: str, body: DecideIn, a: Actor = Depends(teacher)):
        return store.teacher_decide(a, "intervention", iid, body.status, body.note).model_dump(mode="json")

    from olympus_platform.api import teaching

    teaching.register(app, store, gateway, actor, teacher, system_for)

    @app.exception_handler(PolicyRefused)
    async def _policy(_: Request, e: PolicyRefused):
        return JSONResponse({"error": "policy", "detail": str(e)}, status_code=403)

    return app

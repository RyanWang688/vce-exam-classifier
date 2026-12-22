# ruff: noqa: B008  (FastAPI dependency injection uses Depends() in defaults by design)
"""API v1 routes for the autonomous teaching loop: handwritten uploads, knowledge states, the adaptive builder,
assessment reports and original-exam blueprints. Registered by create_app(). Production: HOLD.

Model-backed steps (transcription, step assist, diagnosis) run only when the app was given a gateway with a live
provider; otherwise they answer 503 and nothing is marked. Real (non-simulated) uploads leave the platform only
with the student's processing consent, pseudonymised and with the name band blanked.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from olympus_platform.adaptive import builder as B
from olympus_platform.adaptive import service as adaptive
from olympus_platform.handwriting import service as HW
from olympus_platform.learner.store import Actor, Store
from olympus_platform.mastery import service as mastery
from olympus_platform.mastery import states as KS
from olympus_platform.reports import assessment_report

UPLOAD_MAX = 25_000_000
UPLOAD_TYPES = ("application/pdf", "image/png", "image/jpeg", "image/webp")


class CorrectionIn(BaseModel):
    corrections: dict[str, dict] = Field(..., description="{part_id: {final_answer, lines?}}")
    note: str = Field(..., min_length=3, max_length=500)


class BuildIn(BaseModel):
    period: Literal["daily", "class_quiz", "weekly", "monthly", "term", "annual", "mock_exam"]
    student_ids: list[str] = Field(..., min_length=1, max_length=60)
    chapter_nodes: list[str] = Field(default_factory=list, max_length=60)
    n_common: int = Field(6, ge=0, le=40)
    n_personal: int = Field(2, ge=0, le=20)
    teacher_targets: dict[str, list[str]] = Field(default_factory=dict)
    title: str = ""
    quiz_id: str | None = None


class AuthorIn(BaseModel):
    kind: Literal["multiple_choice", "short_answer", "extended_response"]
    marks: int = Field(..., ge=1, le=20)
    technology: Literal["free", "cas"]
    nodes: list[str] = Field(..., min_length=1, max_length=6)
    difficulty: Literal["foundation", "standard", "discriminating"] = "standard"
    emphasis: str = Field("", max_length=300)
    context_hint: str = Field("", max_length=300)
    max_revisions: int = Field(2, ge=0, le=3)


class ExamIn(BaseModel):
    exam: Literal[1, 2]
    max_usd: float = Field(..., gt=0, le=5)


def _run_job(store: Store, jid: str, fn):
    import threading

    def go():
        store.update_job(jid, "RUNNING")
        try:
            store.update_job(jid, "REQUIRES_HUMAN_REVIEW", fn())
        except Exception as e:  # noqa: BLE001 - the job records any failure for the teacher
            store.update_job(jid, "FAILED", {"error": f"{type(e).__name__}: {e}"[:2000]})

    threading.Thread(target=go, daemon=True).start()


def register(app: FastAPI, store: Store, gateway, actor, teacher, system_for):
    def need_gateway():
        if gateway is None:
            raise HTTPException(503, "no model gateway configured: transcription and model-assisted marking are unavailable")
        return gateway

    # ---- handwritten uploads --------------------------------------------------------------
    @app.post("/v1/uploads", status_code=201)
    async def upload(request: Request, student_id: str, assessment_id: str, a: Actor = Depends(actor)):
        """Raw file body (PDF or image); Content-Type names it. A student uploads their own work, a teacher a class's."""
        mt = (request.headers.get("content-type") or "").split(";")[0].strip()
        if mt not in UPLOAD_TYPES:
            raise HTTPException(415, f"unsupported type {mt}; send one of {UPLOAD_TYPES}")
        data = await request.body()
        if not data or len(data) > UPLOAD_MAX:
            raise HTTPException(413, "empty or larger than 25 MB")
        st = store.student(a, student_id)
        up = HW.receive(store, a, student_id=student_id, assessment_id=assessment_id, files=[(mt, data)],
                        synthetic=st.labels.get("kind") == "virtual")
        return {"upload": up.id, "pages": len(up.pages), "status": up.status}

    @app.get("/v1/uploads/{uid}")
    def get_upload(uid: str, a: Actor = Depends(actor)):
        up = store.upload(a, uid)
        body = up.model_dump(mode="json")
        if a.role == "student":
            body.pop("reader", None)
            body.pop("history", None)
        return body

    @app.get("/v1/uploads/{uid}/pages/{n}")
    def page(uid: str, n: int, a: Actor = Depends(actor)):
        data, mt = store.blob(a, uid, n)
        return Response(content=data, media_type=mt)

    @app.post("/v1/uploads/{uid}/transcribe")
    def transcribe(uid: str, a: Actor = Depends(teacher)):
        gw = need_gateway()
        store.upload(a, uid)  # access check as the teacher
        up = HW.transcribe(store, system_for(a), gw, uid)
        return {"upload": up.id, "status": up.status, "parts": len(up.transcription), "unmatched": list(up.unmatched),
                "unclear": [t.part_id for t in up.transcription if t.illegible or t.final_confidence < HW.READ_MIN]}

    @app.post("/v1/uploads/{uid}/corrections")
    def correct(uid: str, body: CorrectionIn, a: Actor = Depends(teacher)):
        up = HW.teacher_correct(store, a, uid, body.corrections, body.note)
        return {"upload": up.id, "status": up.status, "history": len(up.history)}

    @app.post("/v1/uploads/{uid}/grade")
    def grade(uid: str, assist: bool = True, a: Actor = Depends(teacher)):
        gw = need_gateway() if assist else None
        store.upload(a, uid)
        return HW.grade_upload(store, system_for(a), uid, a, gw=gw)

    # ---- knowledge states, builder, reports -------------------------------------------------
    @app.get("/v1/students/{sid}/knowledge-states")
    def knowledge(sid: str, a: Actor = Depends(actor)):
        if a.role == "student" and a.student_id != sid:
            raise HTTPException(403, "not your record")
        store.student(a, sid)  # same school / class access
        items = mastery.items_for(store, system_for(a), sid)
        structure = {}
        for sub in store.records(a, "submission", sid):
            for q in store.questions_internal(sub.assessment_id):
                for p in q.parts:
                    structure[p.id] = B.structure_key(q)
        st = KS.node_states(items, structure, datetime.now(UTC))
        return {"student": sid, "model": KS.STATES_MODEL, "nodes": sorted(st.values(), key=lambda s: (s["state"], s["node"]))}

    @app.post("/v1/assessments/build", status_code=201)
    def build(body: BuildIn, a: Actor = Depends(teacher)):
        """Common block for the class + personal block per student; DRAFT assessments for teacher review."""
        bank = adaptive.bank(store, a.school_id)
        if not bank:
            raise HTTPException(409, "no reviewed questions in the bank")
        now = datetime.now(UTC)
        states, seen = {}, {}
        for sid in body.student_ids:
            store.student(a, sid)
            structure = {p.id: B.structure_key(q) for sub in store.records(a, "submission", sid)
                         for q in store.questions_internal(sub.assessment_id) for p in q.parts}
            states[sid] = KS.node_states(mastery.items_for(store, system_for(a), sid), structure, now)
            seen[sid] = adaptive.seen(store, a, sid)
        cls = {}
        for m in states.values():
            for n, x in m.items():
                if x["estimate"] is not None:
                    cls.setdefault(n, []).append(x["estimate"])
        cls = {n: {"estimate": sum(v) / len(v)} for n, v in cls.items()}
        plan = B.Plan(period=body.period, chapter_nodes=body.chapter_nodes, n_common=body.n_common, n_personal=body.n_personal,
                      seed=body.quiz_id or now.isoformat(), teacher_targets=body.teacher_targets, title=body.title)
        common = B.choose_common(bank, plan, cls, set().union(*seen.values()))
        byid = {q.id: q for q in bank}
        picks, info = {}, {}
        for sid in body.student_ids:
            seen_struct = {B.structure_key(byid[x]) for x in seen[sid] if x in byid}
            chosen, gaps = B.choose_personal(bank, B.targets_for(states[sid], [], plan, sid), seen_struct,
                                             seen[sid] | {q.id for q in common}, body.n_personal)
            picks[sid] = chosen
            info[sid] = {"personal": [{"bank": q.id, "target": t} for q, t in chosen], "unfilled_targets": gaps[:10]}
        qid = body.quiz_id or f"{body.period[:2].upper()}-{now.strftime('%Y%m%d%H%M%S')}"
        out = []
        for sid, asm, qs in B.assemble(quiz_id=qid, school_id=a.school_id, created_by=a.user_id, plan=plan, common=common,
                                       personal_by_student=picks):
            qs = [q.model_copy(update={"number": str(i + 1)}) for i, q in enumerate(qs)]
            if qs:
                store.add_assessment(a, asm, qs)
            out.append({"student": sid, "assessment": asm.id if qs else None, "status": "DRAFT", "total_marks": asm.total_marks,
                        "common": [q.id for q in common], **info[sid]})
        return {"builder": B.BUILDER, "period": body.period, "assessments": out}

    @app.get("/v1/submissions/{sid}/assessment-report")
    def assessment_rep(sid: str, a: Actor = Depends(teacher)):
        sub = store.submission_internal(sid)
        store.student(a, sub.student_id)
        qs = store.questions_internal(sub.assessment_id)
        ev = [e for e in store.records(a, "marking_evidence", sub.student_id) if e.submission_id == sid]
        dg = [d for d in store.records(a, "error_diagnosis", sub.student_id) if d.submission_id == sid]
        names = {n.id: n.name for n in store.curriculum("MM")}
        return assessment_report.build(qs, sub, ev, dg, names)

    # ---- original authoring --------------------------------------------------------------
    @app.post("/v1/authoring/items", status_code=202)
    def author(body: AuthorIn, a: Actor = Depends(teacher)):
        """One original item through author -> CAS verification -> independent solve -> review -> revise.
        The result is a record for teacher review, never a published question."""
        gw = need_gateway()
        import uuid
        from pathlib import Path

        from olympus_platform.authoring.pipeline import Slot, produce

        jid = uuid.uuid4().hex
        store.add_job(a, jid, "authoring", body.model_dump())
        names = {n.id: n.name for n in store.curriculum("MM")}
        out = Path(store.blob_dir()).parent / "authoring" / jid
        slot = Slot(f"API-{jid[:8]}", body.kind, body.marks, body.technology, body.nodes, body.difficulty, body.emphasis,
                    body.context_hint)
        _run_job(store, jid, lambda: {k: v for k, v in produce(gw, slot, names, out, school_id=a.school_id,
                                                                   max_revisions=body.max_revisions).items()
                                      if k in ("id", "status", "item", "verification", "solver", "review", "cost", "teacher_review_parts")})
        return {"job": jid, "status": "QUEUED"}

    @app.post("/v1/exams/generate", status_code=202)
    def exam(body: ExamIn, a: Actor = Depends(teacher)):
        """A complete original Methods Examination 1 or 2 from the TITAN blueprint (resumable, budget-capped)."""
        need_gateway()
        import uuid
        from pathlib import Path

        from olympus_platform.authoring import exam as E

        jid = uuid.uuid4().hex
        store.add_job(a, jid, "exam", body.model_dump())
        out = Path(store.blob_dir()).parent / "exams" / jid
        _run_job(store, jid, lambda: {k: v for k, v in E.build(out, body.exam, body.max_usd).items()
                                      if k in ("complete", "marks_filled", "spent_usd", "stopped")} | {"dir": str(out)})
        return {"job": jid, "status": "QUEUED"}

    @app.get("/v1/exams/blueprints/{n}")
    def blueprint(n: int, a: Actor = Depends(teacher)):
        from olympus_platform.authoring.exam import blueprint as bp

        if n not in (1, 2):
            raise HTTPException(404, "Mathematical Methods has Examination 1 and Examination 2")

        b = bp(n)
        return {**{k: v for k, v in b.items() if k != "slots"},
                "slots": [{"id": s.id, "kind": s.kind, "marks": s.marks, "technology": s.technology, "nodes": s.nodes,
                           "difficulty": s.difficulty, "emphasis": s.emphasis} for s in b["slots"]]}

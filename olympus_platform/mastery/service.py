"""Recompute and store mastery estimates for a student from their marking evidence."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from olympus_platform.learner import models as M
from olympus_platform.learner.store import Actor, Store

from . import model


def items_for(store: Store, actor: Actor, student_id: str):
    ev = store.records(actor, "marking_evidence", student_id)
    diags = store.records(actor, "error_diagnosis", student_id)
    by_part = {}
    for d in diags:
        if d.status != "REJECTED":
            by_part.setdefault((d.submission_id, d.part_id), []).append(d.category)
    parts = {}
    subs = {s.id: s for s in store.records(actor, "submission", student_id)}
    for aid in {s.assessment_id for s in subs.values()}:
        for q in store.questions_internal(aid):
            for p in q.parts:
                parts[p.id] = p
    superseded = {s.supersedes for s in subs.values() if s.supersedes}
    out = []
    for e in ev:
        if e.submission_id in superseded or e.part_id not in parts:
            continue
        out.append(model.Item(evidence_id=e.id, part_id=e.part_id, nodes=parts[e.part_id].curriculum_nodes,
                              awarded=e.awarded, available=e.available, status=e.status, method=e.method,
                              at=subs[e.submission_id].submitted_at if e.submission_id in subs else e.created_at,
                              diagnoses=tuple(by_part.get((e.submission_id, e.part_id), ())),
                              pending=float(e.detail.get("pending_teacher_marks", 0))))
    return out


def recompute(store: Store, actor: Actor, student_id: str, now: datetime | None = None):
    """Returns node summaries and writes one MasteryEstimate per node (ids are versioned by time)."""
    if actor.role not in ("system", "teacher"):
        raise PermissionError("mastery is computed by the system or a teacher")
    st = store.student(actor, student_id)
    now = now or datetime.now(UTC)
    summaries = [model.summarise(s) for s in model.accumulate(items_for(store, actor, student_id), now).values()]
    stamp = now.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]  # unique even for recomputes within one second
    recs = [M.MasteryEstimate(id=f"{student_id}:{s['node']}:{stamp}", school_id=st.school_id, student_id=student_id,
                              node_id=s["node"], model=s["model"], estimate=s["estimate"], lower=s["lower"], upper=s["upper"],
                              evidence_count=len(s["evidence"]), weighted_marks=s["weighted_marks"], level=s["level"],
                              misconceptions=s["misconceptions"], explanation=s["explanation"], evidence=tuple(x["evidence"] for x in s["evidence"]),
                              as_of=now.isoformat(timespec="seconds"))
            for s in summaries]
    if recs:
        store.add_records(actor, "mastery", recs)
    return sorted(summaries, key=lambda s: s["estimate"])


def current(store: Store, actor: Actor, student_id: str):
    """Latest estimate per node."""
    latest = {}
    for m in store.records(actor, "mastery", student_id):
        if m.node_id not in latest or m.as_of >= latest[m.node_id].as_of:
            latest[m.node_id] = m
    return latest

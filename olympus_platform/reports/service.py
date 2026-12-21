"""Scheduler, learning reports (weekly / monthly / annual / per assessment) and intervention plans.

Reports and interventions are drafted by the system and stay invisible to students until a teacher
approves or releases them (ADR-0002). Every number in a report links back to evidence IDs, and a
report states how much of its evidence is still machine-provisional.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta

from olympus_platform.adaptive import service as adaptive
from olympus_platform.learner import models as M
from olympus_platform.learner import states
from olympus_platform.learner.store import Actor, Store
from olympus_platform.reports import triggers

REPORTER = "olympus-reports/1"
PERIOD_DAYS = {"weekly": 7, "monthly": 30, "annual": 365}

# ---- scheduler ------------------------------------------------------------------------------


def plan_schedule(teacher: Actor, student_ids, *, kind="adaptive", start: date, every_days=7, count=4,
                  common_marks=6, personal_marks=10, prefix="SCH"):
    out = []
    for i in range(count):
        due = start + timedelta(days=every_days * i)
        sid = hashlib.sha256(f"{prefix}:{teacher.user_id}:{','.join(sorted(student_ids))}:{due}:{kind}".encode()).hexdigest()[:10]
        out.append(M.ScheduleEntry(id=f"{prefix}-{due.isoformat()}-{sid}", school_id=teacher.school_id, teacher_id=teacher.user_id,
                                   student_ids=tuple(student_ids), kind=kind, due=due.isoformat(),
                                   common_marks=common_marks, personal_marks=personal_marks))
    return out


def run_due(store: Store, system: Actor, today: date):
    """Draft every PLANNED entry due on or before `today`. Drafts still need teacher review and publication."""
    if system.role != "system":
        raise PermissionError("the scheduler runs as the system actor")
    done = []
    for e in store.schedules(system, status="PLANNED"):
        if date.fromisoformat(e.due) > today:
            continue
        qid = f"{e.id}-Q"
        if e.kind == "adaptive":
            res = adaptive.adaptive_quizzes(store, system, qid, list(e.student_ids), common_marks=e.common_marks,
                                            personal_marks=e.personal_marks, on_behalf_of=e.teacher_id)
            ids = tuple(r["assessment"] for r in res if r["assessment"])
            gen = {r["student"]: r["plan"]["generation_requests"] for r in res if r["plan"]["generation_requests"]}
        else:
            res = adaptive.diagnostic_quiz(store, system, qid, on_behalf_of=e.teacher_id)
            ids = (res["assessment"],) if res["assessment"] else ()
            gen = {}
        store.update_schedule(system, e.model_copy(update={"status": "DRAFTED", "assessment_ids": ids}))
        done.append({"schedule": e.id, "assessments": list(ids), "generation_requests": gen})
    return done


# ---- reports --------------------------------------------------------------------------------


def _ts(ts: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(ts)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _in(ts: str, start: datetime, end: datetime) -> bool:
    t = _ts(ts)
    return t is not None and start <= t < end


def build_report(store: Store, actor: Actor, student_id: str, period: str, end: datetime, start: datetime | None = None):
    if actor.role not in ("system", "teacher"):
        raise PermissionError("reports are drafted by the system or a teacher")
    st = store.student(actor, student_id)
    start = start or end - timedelta(days=PERIOD_DAYS.get(period, 7))
    subs = {s.id: s for s in store.records(actor, "submission", student_id) if _in(s.submitted_at, start, end)}
    superseded = {s.supersedes for s in subs.values() if s.supersedes}
    ev = [e for e in store.records(actor, "marking_evidence", student_id) if e.submission_id in subs and e.submission_id not in superseded]
    diags = [d for d in store.records(actor, "error_diagnosis", student_id)
             if d.submission_id in subs and d.status != "REJECTED" and d.submission_id not in superseded]

    assessments = {a.id: a for a in store.assessments_internal(st.school_id, statuses=("PUBLISHED", "RETIRED", "REVIEWED", "DRAFT"))}
    per_assessment = defaultdict(lambda: {"awarded": 0.0, "available": 0, "auto_marked": 0, "teacher_checked": 0,
                                          "abstained_marks": 0, "common": [0.0, 0], "personal": [0.0, 0]})
    for e in ev:
        sub = subs[e.submission_id]
        a = assessments.get(sub.assessment_id)
        row = per_assessment[sub.assessment_id]
        row["awarded"] += e.awarded
        row["available"] += e.available
        row["teacher_checked" if e.status != "PROVISIONAL" else "auto_marked"] += 1
        if e.method == "abstained":
            row["abstained_marks"] += e.available
        block = None
        if a is not None:
            qid = e.part_id.rsplit(":", 1)[0]
            block = (a.source.get("blocks") or {}).get(qid)
        if block in ("common", "personal"):
            row[block][0] += e.awarded
            row[block][1] += e.available

    hist = defaultdict(list)
    for m in store.records(actor, "mastery", student_id):
        hist[m.node_id].append(m)
    changes = []
    for node, ms in hist.items():
        ms.sort(key=lambda m: m.as_of)
        before = [m for m in ms if (t := _ts(m.as_of)) is not None and t < start]
        within = [m for m in ms if _in(m.as_of, start, end)]
        if within:
            b = before[-1] if before else None
            last = within[-1]
            changes.append({"node": node, "from": b.estimate if b else None, "to": last.estimate, "level": last.level,
                            "interval": [last.lower, last.upper], "evidence": list(last.evidence)})
    changes.sort(key=lambda c: c["to"])
    mis = Counter(d.category for d in diags)
    provisional = sum(1 for e in ev if e.status == "PROVISIONAL")
    focus = [c["node"] for c in changes if c["level"] in ("not_yet", "emerging")][:3]
    body = {
        "reporter": REPORTER, "student": store.pseudonym(student_id), "period": period,
        "window": [start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")],
        "activity": {"submissions": len(subs), "graded_parts": len(ev), "assessments": len(per_assessment)},
        "results": {aid: {"title": assessments[aid].title if aid in assessments else aid,
                          "kind": assessments[aid].kind if aid in assessments else None,
                          "awarded": r["awarded"], "available": r["available"],
                          "common_block": {"awarded": r["common"][0], "available": r["common"][1]} if r["common"][1] else None,
                          "personal_block": {"awarded": r["personal"][0], "available": r["personal"][1]} if r["personal"][1] else None,
                          "abstained_marks": r["abstained_marks"]}
                    for aid, r in per_assessment.items()},
        "mastery_changes": changes,
        "misconceptions": dict(mis.most_common(5)),
        "focus_next": focus,
        "evidence_quality": {"machine_provisional_parts": provisional, "teacher_checked_parts": len(ev) - provisional,
                             "note": "Provisional marks are machine-graded and await teacher confirmation." if provisional else ""},
        "caveats": ["Curriculum mapping is rule-derived; teacher corrections override it.",
                    "Estimates are evidence summaries, not predictions of exam scores."],
    }
    base = f"{student_id}:{period}:{end.date().isoformat()}"
    n = sum(1 for r in store.records(actor, "report", student_id) if r.id == base or r.id.startswith(base + ":v"))
    rid = base if n == 0 else f"{base}:v{n + 1}"  # regenerating after new evidence makes a new version, never overwrites
    rep = M.LearningReport(id=rid, school_id=st.school_id, student_id=student_id, period=period if period in PERIOD_DAYS or period == "assessment" else "weekly",
                           period_start=start.date().isoformat(), period_end=end.date().isoformat(), body=body)
    store.add_records(actor, "report", [rep])
    return rep


# ---- interventions --------------------------------------------------------------------------

ACTIONS = {
    "sign_error": "Short drill: expand and simplify with signs tracked; check each line by substitution.",
    "domain_restriction_ignored": "Re-solve with the domain written first; reject solutions outside it explicitly.",
    "exact_answer_required": "Practice leaving answers in surd/π/log form; only round when asked.",
    "several_options": "In multiple choice, mark exactly one option: more than one earns no mark.",
    "constant_factor_error": "Re-derive coefficients step by step (chain rule factor, product rule terms).",
    "chain_rule_or_factor_omitted": "Worked examples on composite functions; identify inner function and its derivative.",
    "invalid_step": "Line-by-line checking habit: verify each equality numerically at one x value.",
}


def intervention_signals(store: Store, actor: Actor, student_id: str) -> dict:
    """All trigger signals for a student (teacher/system view), with reasons."""
    allm = sorted(store.records(actor, "mastery", student_id), key=lambda m: m.as_of)
    current, history = {}, {}
    for m in allm:
        if m.node_id in current:
            history[m.node_id] = current[m.node_id]
        current[m.node_id] = m
    subs = store.records(actor, "submission", student_id)
    superseded = {x.supersedes for x in subs if x.supersedes}
    part_nodes = {}
    for aid in {x.assessment_id for x in subs}:
        for q in store.questions_internal(aid):
            for prt in q.parts:
                part_nodes[prt.id] = prt.curriculum_nodes
    diags = [d for d in store.records(actor, "error_diagnosis", student_id) if d.submission_id not in superseded]
    times = {x.id: x.submitted_at for x in subs}
    cats = defaultdict(set)
    for d in diags:
        if d.status != "REJECTED":
            cats[(d.submission_id, d.part_id)].add(d.category)
    attempts = []
    for e in store.records(actor, "marking_evidence", student_id):
        if e.submission_id in superseded or states.part_state(e)["state"] not in states.EVIDENCE_STATES:
            continue
        attempts.append({"at": times.get(e.submission_id, e.created_at), "nodes": part_nodes.get(e.part_id, ()),
                         "categories": cats.get((e.submission_id, e.part_id), set())})
    return triggers.evaluate(current, history, diags, part_nodes, times, attempts=attempts)


def propose_interventions(store: Store, actor: Actor, student_id: str, max_targets=4):
    """PROPOSED plan from the multi-signal triggers (olympus-triggers/1); a teacher approves before anything reaches the student."""
    if actor.role not in ("system", "teacher"):
        raise PermissionError("interventions are proposed by the system or a teacher")
    st = store.student(actor, student_id)
    sig = intervention_signals(store, actor, student_id)
    chosen = [t for t in sig["targets"] if t["propose"]][:max_targets]
    if not chosen:
        return None
    actions, nodes = [], []
    for t in chosen:
        if t["kind"] == "error":
            for n in t["nodes"]:
                actions.append({"node": n, "type": "targeted_practice", "misconception": t["target"],
                                "detail": ACTIONS.get(t["target"], "Practise this error pattern with worked contrasts.")})
        elif t["kind"] == "diagnose":
            actions.append({"node": t["target"], "type": "diagnostic_item", "detail": "Too little graded evidence: ask one diagnostic question first."})
        else:
            for cat in t["misconceptions"]:
                if cat in ACTIONS:
                    actions.append({"node": t["target"], "type": "targeted_practice", "misconception": cat, "detail": ACTIONS[cat]})
            actions.append({"node": t["target"], "type": "adaptive_quiz", "detail": "Include this node in the next personal block."})
        nodes += t["nodes"]
    nodes = tuple(dict.fromkeys(nodes))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    rationale = "; ".join(f"{t['kind']}:{t['target']} p={t['priority']} ({', '.join(r['signal'] for r in t['reasons'])})" for t in chosen)
    plan = M.InterventionPlan(id=f"{student_id}:iv:{stamp}", school_id=st.school_id, student_id=student_id,
                              nodes=nodes, actions=tuple(actions), rationale=f"{triggers.MODEL}: {rationale}",
                              created_by=actor.user_id)
    store.add_records(actor, "intervention", [plan])
    return plan

"""Store-backed adaptive and diagnostic quiz creation (results are DRAFT assessments for teacher review)."""

from __future__ import annotations

from olympus_platform.learner.store import Actor, Store
from olympus_platform.mastery import service as mastery

from . import assemble


def bank(store: Store, school_id: str):
    """Teacher-reviewed exam/practice questions only; quizzes are never re-used as bank sources."""
    qs = []
    for a in store.assessments_internal(school_id, kinds=("exam", "practice")):
        qs.extend(store.questions_internal(a.id))
    return qs


def seen(store: Store, actor: Actor, student_id: str) -> set[str]:
    out = set()
    for row in store.assignments(actor, student_id):
        a = next((x for x in store.assessments_internal(actor.school_id, statuses=("PUBLISHED", "RETIRED"))
                  if x.id == row["assessment_id"]), None)
        if a is None:
            continue
        origin = a.source.get("bank_origin") or {}
        for q in store.questions_internal(a.id):
            out.add(origin.get(q.id, q.id))
    return out


def node_area(store: Store, subject: str = "MM") -> dict[str, str]:
    m = {n.id: n.area_of_study for n in store.curriculum(subject) if n.area_of_study}
    return m


def _area(node: str, known: dict[str, str]) -> str:
    return known.get(node) or node.rsplit(".", 1)[0]


def adaptive_quizzes(store: Store, teacher: Actor, quiz_id: str, student_ids, *, common_marks=6, personal_marks=10, seed=None,
                     on_behalf_of: str | None = None):
    """A teacher builds quizzes; the scheduler (system actor) drafts them on a teacher's behalf."""
    if teacher.role not in ("teacher", "system") or (teacher.role == "system" and not on_behalf_of):
        raise PermissionError("a teacher builds quizzes (system only on a teacher's behalf)")
    per = {}
    for sid in student_ids:
        store.student(teacher, sid)
        per[sid] = {n: {"estimate": m.estimate, "level": m.level} for n, m in mastery.current(store, teacher, sid).items()}
    seen_by = {sid: seen(store, teacher, sid) for sid in student_ids}
    built = assemble.build_quizzes(quiz_id=quiz_id, school_id=teacher.school_id, created_by=on_behalf_of or teacher.user_id,
                                   bank=bank(store, teacher.school_id), per_student_mastery=per, seen=seen_by,
                                   common_marks=common_marks, personal_marks=personal_marks, seed=seed or quiz_id)
    out = []
    for sid, a, qs, plan in built:
        if qs:
            store.add_assessment(teacher, a, qs)
        out.append({"student": sid, "assessment": a.id if qs else None, "total_marks": a.total_marks,
                    "common_block": a.source["common_block"], "plan": plan})
    return out


def diagnostic_quiz(store: Store, teacher: Actor, quiz_id: str, *, max_marks=16, seed=None, on_behalf_of: str | None = None):
    if teacher.role not in ("teacher", "system") or (teacher.role == "system" and not on_behalf_of):
        raise PermissionError("a teacher builds quizzes (system only on a teacher's behalf)")
    known = node_area(store)
    b = bank(store, teacher.school_id)
    areas = {n: _area(n, known) for q in b for n in assemble.q_nodes(q)}
    a, qs = assemble.build_diagnostic(quiz_id=quiz_id, school_id=teacher.school_id, created_by=on_behalf_of or teacher.user_id, bank=b,
                                      node_area=areas, max_marks=max_marks, seed=seed or quiz_id)
    if qs:
        store.add_assessment(teacher, a, qs)
    return {"assessment": a.id if qs else None, "total_marks": a.total_marks, "areas": a.source["areas"],
            "questions": [q.id for q in qs]}

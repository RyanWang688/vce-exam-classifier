"""Accepted authored items -> platform Assessment and Questions (the learner store, grader and reports use these)."""

from __future__ import annotations

from olympus_platform.authoring.pipeline import ENGINE
from olympus_platform.learner import models as M


def _area(nodes) -> str | None:
    return next((".".join(n.split(".")[:4]) for n in nodes if n.count(".") >= 3), None)


def question_from(rec: dict, assessment_id: str, number: str) -> M.Question:
    item = rec["item"]
    qid = f"{assessment_id}:Q{number}"
    ver = (rec.get("verification") or {}).get("parts", {})
    sol = ((rec.get("solver") or {}).get("comparison") or {}).get("parts", {})
    parts = []
    for p in item["parts"]:
        lab = p["label"]
        teacher = ver.get(lab) == "teacher_review"
        confirmed = sol.get(lab) == "agree" and ver.get(lab) in ("cas_verified", "unchecked")
        keys = () if teacher or not p["answer_display"] else (M.AnswerKey(
            operation=p["task_type"], answer=p["answer_display"], expr=p["answer_sympy"], role="final", source="engine",
            verified=confirmed, engine=ENGINE),)
        parts.append(M.QuestionPart(
            id=f"{qid}:{lab}", question_id=qid, marks=p["marks"], text=p["text"], curriculum_nodes=tuple(item["nodes"]),
            skills=(p["task_type"],), depends_on=tuple(f"{qid}:{d}" for d in p["depends_on"]),
            rubric=tuple(M.Rubric(description=r["criterion"], marks=r["marks"]) for r in p["rubric"]),
            solution=tuple(p["worked_solution"]),
            verification="manual" if teacher else ("verified" if confirmed else "unverified"),
            answer_keys=keys, show_that=p["task_type"] == "show_that"))
    mc = item["kind"] == "multiple_choice"
    return M.Question(
        id=qid, assessment_id=assessment_id, number=number, kind=item["kind"], context_text=item["stem"],
        options=tuple(item["options"]) if mc else (), mc_key=item["correct_option"] if mc else None,
        mc_key_status=("confirmed" if sol.get("a") == "agree" else "disputed") if mc else None,
        distractors={d["option"][:1]: d["misconception"] for d in item.get("distractors", [])} if mc else {},
        curriculum_area=_area(item["nodes"]), difficulty_target=rec["slot"]["difficulty"], origin="olympus_generated",
        parts=tuple(parts))


def assessment_from(recs: list[tuple[str, dict]], *, assessment_id: str, school_id: str, title: str, created_by: str,
                    minutes: int, technology: str, kind: str = "exam", source: dict | None = None):
    qs = [question_from(rec, assessment_id, num) for num, rec in recs]
    a = M.Assessment(id=assessment_id, school_id=school_id, title=title, subject="MM", kind=kind,
                     total_marks=sum(p.marks for q in qs for p in q.parts), minutes=minutes, technology=technology,
                     source={"engine": ENGINE, **(source or {})}, created_by=created_by)
    return a, qs

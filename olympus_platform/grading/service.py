"""Grade a stored submission and persist provisional evidence and diagnoses."""

from __future__ import annotations

from olympus_platform.learner.store import Actor, Store

from .grader import GRADER, grade_submission


def grade(store: Store, actor: Actor, submission_id: str) -> dict:
    if actor.role != "system":
        raise PermissionError("grading runs as the system actor; teachers confirm or override afterwards")
    sub = store.submission_internal(submission_id)
    store.student(actor, sub.student_id)
    if actor.school_id != sub.school_id:
        raise PermissionError("cross-school")
    evidence, diagnoses = grade_submission(store.questions_internal(sub.assessment_id), sub)
    store.add_records(actor, "marking_evidence", evidence)
    if diagnoses:
        store.add_records(actor, "error_diagnosis", diagnoses)
    return {
        "submission": submission_id, "grader": GRADER,
        "awarded": sum(e.awarded for e in evidence), "available": sum(e.available for e in evidence),
        "abstained_marks": sum(e.available for e in evidence if e.method == "abstained"),
        "diagnoses": [d.category for d in diagnoses], "status": "PROVISIONAL",
    }

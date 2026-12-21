"""The six response states every graded or ungraded part is in (shown to teachers, counted in reports).

correct / incorrect (with `partial` when some but not all marks were earned), not_attempted, not_yet_graded,
cannot_auto_grade, and the orthogonal `teacher_reviewed` flag. Only correct/partial/incorrect states that are
machine-graded or teacher-reviewed are learning evidence; the rest never move mastery.
"""

from __future__ import annotations

from olympus_platform.learner import models as M

STATES = ("correct", "partial", "incorrect", "not_attempted", "not_yet_graded", "cannot_auto_grade")
# part-level only: assessed marks correct, the rest left to the teacher (split into correct + not_yet_graded marks)
PART_ONLY_STATES = ("correct_pending_teacher",)
EVIDENCE_STATES = ("correct", "partial", "incorrect", "correct_pending_teacher")


def part_state(e: M.MarkingEvidence | None) -> dict:
    if e is None:
        return {"state": "not_yet_graded", "teacher_reviewed": False}
    reviewed = e.status in ("TEACHER_CONFIRMED", "TEACHER_OVERRIDDEN")
    marked_by_teacher = e.status == "TEACHER_OVERRIDDEN"
    if e.method == "not_attempted" and not marked_by_teacher:
        state = "not_attempted"
    elif e.method == "abstained" and not marked_by_teacher:
        state = "cannot_auto_grade"  # stays here until a teacher enters a mark (confirming the abstention is not a mark)
    elif e.awarded >= e.available:
        state = "correct"
    elif e.awarded > 0:
        state = "partial"
    else:
        state = "incorrect"
    pending = e.detail.get("pending_teacher_marks", 0) if e.status == "PROVISIONAL" else 0
    if pending and state == "partial" and e.awarded + pending >= e.available:
        state = "correct_pending_teacher"  # everything the machine could assess is right; the rest awaits the teacher
    notes = {k: e.detail[k] for k in REVIEW_NOTES if e.detail.get(k) not in (None, "", [], False)}
    return {"state": state, "pending_teacher_marks": pending, "teacher_reviewed": reviewed, "awarded": e.awarded, "available": e.available,
            "method": e.method, "status": e.status, "reason": e.detail.get("reason", "") or e.detail.get("review", ""),
            "review_notes": notes}


# what a teacher needs to decide a pending mark (teacher-only: the status view is not served to students)
REVIEW_NOTES = ("read_from_sentence", "alternative_reading", "listed_values_matched", "unit_removed", "first_inconsistent_step", "method_evidence",
                "matches_stated_value", "choice")


def submission_states(questions: list[M.Question], evidence: list[M.MarkingEvidence]) -> dict:
    by_part = {e.part_id: e for e in evidence}
    rows, marks = [], {s: 0 for s in STATES}
    reviewed = 0
    for q in questions:
        for p in q.parts:
            st = part_state(by_part.get(p.id))
            rows.append({"part": p.id, "marks": p.marks, **st})
            if st["state"] in ("correct_pending_teacher", "partial", "incorrect") and st.get("pending_teacher_marks"):
                # split the part: the assessed marks keep their state, the marks left to the teacher are not yet graded
                assessed = "correct" if st["state"] == "correct_pending_teacher" else st["state"]
                marks[assessed] += p.marks - st["pending_teacher_marks"]
                marks["not_yet_graded"] += st["pending_teacher_marks"]
            else:
                marks[st["state"]] += p.marks
            reviewed += p.marks if st["teacher_reviewed"] else 0
    total = sum(r["marks"] for r in rows)
    assert sum(marks.values()) == total  # every mark is in exactly one state
    return {"parts": rows, "marks_by_state": marks, "teacher_reviewed_marks": reviewed, "total_marks": total}

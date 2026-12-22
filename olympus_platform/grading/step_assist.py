"""Model-assisted method marking against the item's own rubric (olympus-step-assist/1).

The deterministic grader decides whether the final answer is right (CAS equivalence, exact or numeric). Where it
awards less than full marks and the student shows working, a model applies the item's rubric criterion by criterion.
Every criterion it awards must quote the student's own line; a quote that is not in the work voids the criterion.
The model can never award the answer mark the CAS check refused, and parts without a machine-checkable key
(show-that, explain) only get a suggestion: their marks stay with the teacher. All marks remain PROVISIONAL.
"""

from __future__ import annotations

import json

from olympus_platform.learner import models as M

ASSIST = "olympus-step-assist/1"
_S = {"type": "string"}
SCHEMA = {
    "type": "object",
    "properties": {"parts": {"type": "array", "items": {"type": "object", "properties": {
        "part_id": _S,
        "criteria": {"type": "array", "items": {"type": "object", "properties": {
            "criterion": _S, "kind": {"type": "string", "enum": ["method", "answer"]}, "marks_available": {"type": "number"},
            "awarded": {"type": "number"}, "evidence_line": _S, "reason": _S},
            "required": ["criterion", "kind", "marks_available", "awarded", "evidence_line", "reason"], "additionalProperties": False}}},
        "required": ["part_id", "criteria"], "additionalProperties": False}}},
    "required": ["parts"],
    "additionalProperties": False,
}
SYSTEM = """You are a VCE Mathematical Methods assessor applying a marking guide to a student's written working.
For each criterion decide the marks earned from the working shown, following VCE practice: method marks for a correct
method clearly shown, consequential marks where a correct method is applied to an earlier wrong value, no marks for
unsupported answers. For every mark awarded, copy in evidence_line the exact student line that earns it. Award nothing
you cannot point to. Label each criterion "answer" if it rewards the final result itself, otherwise "method"."""


def _norm(s: str) -> str:
    return "".join(s.split()).lower()


def assist(gw, questions, submission: M.StudentSubmission, evidence: list[M.MarkingEvidence], *, school_id: str,
           data_classes=frozenset({"generated_original"}), envelope=None):
    """Returns (updated evidence list, cost). Evidence ids stay the same; changed records carry detail.step_assist."""
    from olympus_platform.gateway.tasks import run_task

    parts = {p.id: (q, p) for q in questions for p in q.parts}
    resp = {r.part_id: r for r in submission.responses}
    todo = []
    for e in evidence:
        q, p = parts.get(e.part_id, (None, None))
        r = resp.get(e.part_id)
        if p is None or q.kind == "multiple_choice" or r is None or not r.steps or e.awarded >= e.available:
            continue
        if e.method == "not_attempted" or (e.method == "abstained" and "machine_mark_withheld" in e.detail):
            continue  # unread handwriting stays with the teacher
        todo.append({"part_id": p.id, "question": q.context_text[:1500], "part": p.text, "marks": p.marks,
                     "marking_guide": [{"criterion": c.description, "marks": c.marks} for c in p.rubric],
                     "worked_solution": list(p.solution)[:12], "student_lines": [s.text for s in r.steps],
                     "student_final": r.final_answer})
    if not todo:
        return evidence, 0.0
    out = run_task(gw, "step_grading_assist", school_id=school_id, prompt=json.dumps(todo, ensure_ascii=False), system=SYSTEM,
                   schema=SCHEMA, data_classes=data_classes, learner_envelope=envelope, prompt_version="assist-v1")
    by = {d["part_id"]: d for d in out.data["parts"]}
    new = []
    for e in evidence:
        d, t = by.get(e.part_id), next((x for x in todo if x["part_id"] == e.part_id), None)
        if d is None or t is None:
            new.append(e)
            continue
        q, p = parts[e.part_id]
        written = [_norm(x) for x in [*t["student_lines"], t["student_final"]] if x.strip()]
        kept, voided = [], []
        for c in d["criteria"]:
            ok = c["awarded"] > 0 and c["evidence_line"].strip() and any(
                _norm(c["evidence_line"]) in w or (len(w) > 3 and w in _norm(c["evidence_line"])) for w in written)
            (kept if ok else voided).append(c)
        method_marks = sum(min(c["awarded"], c["marks_available"]) for c in kept if c["kind"] == "method")
        answer_marks = sum(min(c["awarded"], c["marks_available"]) for c in kept if c["kind"] == "answer")
        keyed = any(k.role == "final" for k in p.answer_keys)
        if keyed and e.method != "abstained":
            answer_marks = 0  # the CAS check already refused the answer; the model cannot overrule it
        proposal = min(float(p.marks), round(method_marks + answer_marks, 1))
        info = {"assist": ASSIST, "proposal": proposal, "criteria": kept, "voided_without_evidence": len(voided),
                "deterministic_awarded": e.awarded}
        if not keyed or e.method == "abstained":
            new.append(e.model_copy(update={"detail": {**e.detail, "step_assist": {**info, "applied": False,
                                                                                    "note": "suggestion for the teacher only"}}}))
        elif proposal > e.awarded:
            new.append(e.model_copy(update={"awarded": proposal, "method": "rubric_step",
                                            "detail": {**e.detail, "step_assist": {**info, "applied": True}}}))
        else:
            new.append(e.model_copy(update={"detail": {**e.detail, "step_assist": {**info, "applied": False}}}))
    return new, (out.cost_usd or 0.0)

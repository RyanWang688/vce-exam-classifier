"""Evidence-based error diagnosis (olympus-diagnosis/2).

The grader's rule diagnoses (sign error, chain-rule omission, ...) stay. For every part where marks were lost and the
student's work is readable, a diagnosis model proposes up to three possible causes, each tied to a quoted line of the
student's own work and a confidence. A cause without quoted evidence is dropped; a part with no supported cause is
recorded as `undetermined` with a suggested diagnostic follow-up, so the teacher decides. Diagnoses are PROVISIONAL
until a teacher confirms or rejects them.
"""

from __future__ import annotations

import json

from olympus_platform.learner import models as M

DIAGNOSER = "olympus-diagnosis/2"
CATEGORIES = ["concept", "formula_misuse", "modelling", "domain_ignored", "sign_error", "algebra_error", "arithmetic_error",
              "logic_error", "graph_misread", "probability_condition", "incomplete", "units_precision", "exact_value_required",
              "undetermined"]
_S = {"type": "string"}
DIAG_SCHEMA = {
    "type": "object",
    "properties": {"parts": {"type": "array", "items": {"type": "object", "properties": {
        "part_id": _S,
        "causes": {"type": "array", "items": {"type": "object", "properties": {
            "category": {"type": "string", "enum": CATEGORIES}, "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "evidence_line": _S, "explanation": _S},
            "required": ["category", "confidence", "evidence_line", "explanation"], "additionalProperties": False}},
        "follow_up": _S},
        "required": ["part_id", "causes", "follow_up"], "additionalProperties": False}}},
    "required": ["parts"],
    "additionalProperties": False,
}
SYSTEM = """You are an experienced VCE Mathematical Methods teacher diagnosing why a student lost marks.
For each part, list up to three plausible causes. Every cause must quote, in evidence_line, the exact line of the
student's work that shows it (copy it character for character). If the work does not show why marks were lost (for
example the work is blank, too short or unclear), give no cause and suggest a short diagnostic follow-up question
instead. Do not guess. Use category "incomplete" only when the student stopped before the required result."""


def _norm(s: str) -> str:
    return "".join(s.split()).lower()


def diagnose(gw, questions, submission: M.StudentSubmission, evidence: list[M.MarkingEvidence], *, school_id: str,
             data_classes=frozenset({"generated_original"}), envelope=None) -> list[M.ErrorDiagnosis]:
    from olympus_platform.gateway.tasks import run_task

    parts = {p.id: (q, p) for q in questions for p in q.parts}
    resp = {r.part_id: r for r in submission.responses}
    todo = []
    for e in evidence:
        r = resp.get(e.part_id)
        if e.method in ("abstained", "not_attempted") or r is None or e.awarded >= e.available or e.part_id not in parts:
            continue
        q, p = parts[e.part_id]
        if q.kind == "multiple_choice":
            continue
        todo.append({"part_id": p.id, "question": q.context_text[:1500], "part": p.text, "marks": p.marks, "awarded": e.awarded,
                     "marking_guide": [r_.description for r_ in p.rubric], "correct_answer": next((k.answer for k in p.answer_keys if k.role == "final"), ""),
                     "student_lines": [s.text for s in r.steps], "student_final": r.final_answer})
    if not todo:
        return []
    out = run_task(gw, "error_diagnosis", school_id=school_id, prompt=json.dumps(todo, ensure_ascii=False), system=SYSTEM,
                   schema=DIAG_SCHEMA, data_classes=data_classes, learner_envelope=envelope, prompt_version="diagnose-v1")
    by_part = {t["part_id"]: t for t in todo}
    recs = []
    for d in out.data["parts"]:
        t = by_part.get(d["part_id"])
        if not t:
            continue
        written = [_norm(x) for x in [*t["student_lines"], t["student_final"]]]
        kept = [c for c in d["causes"] if c["category"] != "undetermined" and c["evidence_line"].strip()
                and any(_norm(c["evidence_line"]) in w or w in _norm(c["evidence_line"]) for w in written if w)]
        q, p = parts[d["part_id"]]
        eid = f"{submission.id}:{p.id}:m"
        if not kept:
            recs.append(M.ErrorDiagnosis(id=f"{submission.id}:{p.id}:x0", school_id=submission.school_id, submission_id=submission.id,
                                         part_id=p.id, category="undetermined", curriculum_nodes=p.curriculum_nodes,
                                         explanation=f"the work does not show the cause; follow-up: {d['follow_up'][:300]}",
                                         confidence="low", evidence=(eid,)))
            continue
        for i, c in enumerate(kept[:3]):
            idx = next((j for j, s in enumerate(t["student_lines"]) if _norm(c["evidence_line"]) in _norm(s) or _norm(s) in _norm(c["evidence_line"])), None)
            recs.append(M.ErrorDiagnosis(id=f"{submission.id}:{p.id}:x{i}", school_id=submission.school_id, submission_id=submission.id,
                                         part_id=p.id, category=c["category"], step_index=idx, curriculum_nodes=p.curriculum_nodes,
                                         explanation=f"{c['explanation'][:400]} [evidence: {c['evidence_line'][:160]}]",
                                         confidence=c["confidence"], evidence=(eid,)))
    return recs

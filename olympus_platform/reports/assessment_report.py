"""Student Assessment Report for one sitting (olympus-assessment-report/1).

Every statement points at evidence: marking evidence ids, diagnosis ids and the student's own lines. Marks the
machine could not assess are reported as pending, never as lost; a node is only called weak from graded work;
unanswered or unreadable parts are listed but do not count as evidence of weakness.
"""

from __future__ import annotations

from collections import defaultdict

from olympus_platform.learner import models as M
from olympus_platform.learner.states import submission_states

REPORT = "olympus-assessment-report/1"


def build(questions, submission: M.StudentSubmission, evidence: list[M.MarkingEvidence], diagnoses: list[M.ErrorDiagnosis],
          node_names: dict[str, str], states: dict[str, dict] | None = None, upload: M.HandwrittenUpload | None = None) -> dict:
    parts = {p.id: (q, p) for q in questions for p in q.parts}
    ev = {e.part_id: e for e in evidence}
    diag = defaultdict(list)
    for d in diagnoses:
        if d.status != "REJECTED":
            diag[d.part_id].append(d)
    st = submission_states(questions, evidence)
    marks = st["marks_by_state"]
    pending = marks["not_yet_graded"] + marks["cannot_auto_grade"]
    node = defaultdict(lambda: {"awarded": 0.0, "assessed": 0.0, "pending": 0.0, "unanswered": 0, "parts": []})
    analyses, unanswered = [], []
    resp = {r.part_id: r for r in submission.responses}
    for pid, (q, p) in parts.items():
        e = ev.get(pid)
        if e is None:
            continue
        pend = e.available if e.method == "abstained" else float(e.detail.get("pending_teacher_marks", 0) or 0)
        for n in p.curriculum_nodes[:1]:
            row = node[n]
            row["parts"].append(e.id)
            if e.method == "not_attempted":
                row["unanswered"] += 1
            else:
                row["awarded"] += e.awarded
                row["assessed"] += e.available - pend
                row["pending"] += pend
        label = f"Question {q.number}" + ("" if q.kind == "multiple_choice" else f" {pid.rsplit(':', 1)[-1]}")
        if e.method == "not_attempted":
            unanswered.append(label)
            continue
        if e.awarded < e.available - pend:
            r = resp.get(pid)
            analyses.append({
                "part": label, "marks": f"{e.awarded:g}/{e.available}", "evidence": e.id,
                "your_answer": (r.final_answer if r else ""), "your_working": [s.text for s in (r.steps if r else ())][:12],
                "what_went_wrong": [{"category": d.category, "confidence": d.confidence, "explanation": d.explanation, "id": d.id}
                                    for d in diag.get(pid, [])] or [{"category": "undetermined", "confidence": "low",
                                                                     "explanation": "no cause could be read from the work; the teacher will look at it"}],
                "correct_method": list(p.solution)[:10],
                "correct_answer": next((k.answer for k in p.answer_keys if k.role == "final"), "") or (q.mc_key or ""),
                "nodes": list(p.curriculum_nodes[:2])})
    perf = []
    for n, r in node.items():
        rate = r["awarded"] / r["assessed"] if r["assessed"] else None
        perf.append({"node": n, "name": node_names.get(n, n), "awarded": r["awarded"], "assessed_marks": r["assessed"],
                     "pending_marks": r["pending"], "unanswered_parts": r["unanswered"], "rate": None if rate is None else round(rate, 3),
                     "evidence": r["parts"], "state": (states or {}).get(n, {}).get("state")})
    perf.sort(key=lambda x: (x["rate"] is None, -(x["rate"] or 0)))
    strengths = [x for x in perf if x["rate"] is not None and x["rate"] >= 0.8 and x["assessed_marks"] >= 2]
    weak = [x for x in perf if x["rate"] is not None and x["rate"] < 0.5 and x["assessed_marks"] >= 2]
    recommend = []
    for w in weak[:3]:
        cats = sorted({d["category"] for a in analyses if w["node"] in a["nodes"] for d in a["what_went_wrong"]} - {"undetermined"})
        recommend.append({"node": w["node"], "name": w["name"], "why": f"{w['awarded']:g}/{w['assessed_marks']:g} assessed marks",
                          "error_types": cats, "task": "targeted practice on a different question structure, then a re-check"})
    reading = None
    if upload is not None:
        reading = {"pages": len(upload.pages), "parts_read": len(upload.transcription),
                   "parts_unclear": [t.part_id for t in upload.transcription if t.illegible or t.final_confidence < 0.6],
                   "synthetic_handwriting": upload.synthetic}
    return {
        "report": REPORT, "submission": submission.id, "assessment": submission.assessment_id,
        "score": {"awarded": sum(e.awarded for e in evidence), "available": sum(e.available for e in evidence),
                  "marks_by_state": marks, "pending_teacher_marks": pending,
                  "completion": {"answered_parts": sum(1 for e in evidence if e.method != "not_attempted"), "parts": len(evidence)}},
        "knowledge_performance": perf,
        "strengths": [{"node": s["node"], "name": s["name"], "evidence": s["evidence"]} for s in strengths],
        "weaknesses": [{"node": w["node"], "name": w["name"], "evidence": w["evidence"]} for w in weak],
        "not_judged": {"unanswered": unanswered,
                       "note": "Unanswered parts and marks still waiting for the teacher are not counted as weaknesses."},
        "question_analysis": analyses,
        "recommended_tasks": recommend,
        "next_goals": [f"Secure {r['name'][:80]} on a new question structure" for r in recommend] or
                      ["Keep practising mixed questions at the same level"],
        "handwriting_reading": reading,
        "teacher_comment": "",
        "status_note": "Draft: machine-marked results are provisional until the teacher confirms them.",
    }

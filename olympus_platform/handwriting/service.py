"""Paper answers end to end: upload -> page reading -> part linking -> grading -> teacher correction -> regrade.

Rules:
- the original pages are stored (content-addressed) and never altered; every transcription version is kept;
- what the reader wrote is the student's work only as far as the reader is confident: a final answer read with
  confidence below READ_MIN, or marked illegible, is never auto-marked (the marks wait for the teacher), and a
  low-confidence working line is not used as method evidence;
- a part is "not attempted" only when the reader is confident its space is blank;
- real (non-synthetic) pages go to an external reader only with the student's recorded consent, under a
  pseudonym, with the name band of the page blanked first.
"""

from __future__ import annotations

import io
import re
import time
import uuid

from olympus_platform.grading.grader import GRADER, grade_submission
from olympus_platform.handwriting import reader as R
from olympus_platform.learner import models as M
from olympus_platform.learner.store import Actor, Store

READ_MIN = 0.6
STEP_MIN = 0.5
NAME_BAND = 0.075  # top fraction of an answer-booklet page that carries the student's name and number


def _norm_q(s: str) -> str:
    s = re.sub(r"(?i)\b(question|q)\b\.?", "", s or "")
    return re.sub(r"[\s.:()]", "", s).upper()


def _norm_p(s: str) -> str:
    return re.sub(r"[\s.:()]", "", s or "").lower()


def expected_labels(questions) -> list[str]:
    out = []
    for q in questions:
        if q.kind == "multiple_choice":
            out.append(f"Question {q.number}")
        else:
            out += [f"Question {q.number} {p.id.rsplit(':', 1)[-1]}" for p in q.parts]
    return out


def part_lookup(questions) -> dict:
    look = {}
    for q in questions:
        for p in q.parts:
            look[(_norm_q(q.number), "" if q.kind == "multiple_choice" else _norm_p(p.id.rsplit(":", 1)[-1]))] = p.id
            if q.kind == "multiple_choice":
                look[(_norm_q(q.number), "a")] = p.id
    return look


def receive(store: Store, actor: Actor, *, student_id: str, assessment_id: str, files: list[tuple[str, bytes]],
            synthetic: bool = False) -> M.HandwrittenUpload:
    """Stores the original files and splits PDFs into pages. files: [(media_type, bytes)]."""
    pages, n = [], 0
    for mt, data in files:
        if mt not in ("application/pdf", "image/png", "image/jpeg", "image/webp"):
            raise ValueError(f"unsupported file type {mt}")
        if len(data) > 25_000_000:
            raise ValueError("file larger than 25 MB")
        for pmt, img in R.page_images(data, mt):
            n += 1
            pages.append({"sha256": store.put_blob(img), "media_type": pmt, "bytes": len(img), "page": n,
                          "original_sha256": store.put_blob(data)})
    up = M.HandwrittenUpload(id=f"up-{uuid.uuid4().hex[:12]}", school_id=actor.school_id, student_id=student_id,
                             assessment_id=assessment_id, pages=tuple(pages), synthetic=synthetic)
    store.add_upload(actor, up)
    return up


def _mask_name_band(data: bytes) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.open(io.BytesIO(data)).convert("RGB")
    ImageDraw.Draw(im).rectangle([0, 0, im.size[0], int(im.size[1] * NAME_BAND)], fill="white")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def transcribe(store: Store, system: Actor, gw, upload_id: str, route=None) -> M.HandwrittenUpload:
    up = store.upload(system, upload_id)
    qs = store.questions_internal(up.assessment_id)
    expected, look = expected_labels(qs), part_lookup(qs)
    if up.synthetic:
        classes, env = {"generated_original"}, None
    else:
        classes = {"learner"}
        env = store.external_payload(system, up.student_id, "processing", {"task": "handwriting_read", "upload": up.id})
    merged: dict[str, dict] = {}
    unmatched, calls, t0 = [], [], time.time()
    for pg in up.pages:
        data = (store.blob_dir() / pg["sha256"]).read_bytes()
        if not up.synthetic:
            data = _mask_name_band(data)
        out, meta = R.read_page(gw, (pg["media_type"], data), expected, school_id=up.school_id, data_classes=classes,
                                envelope=env, route=route)
        calls.append({**meta, "page": pg["page"]})
        for prt in out["parts"]:
            pid = look.get((_norm_q(prt["question"]), _norm_p(prt["part"]))) or look.get((_norm_q(prt["question"]), ""))
            if pid is None:
                unmatched.append({"page": pg["page"], "question": prt["question"], "part": prt["part"],
                                  "text": " / ".join(ln["text"] for ln in prt["lines"])[:500]})
                continue
            m = merged.setdefault(pid, {"lines": [], "final": "", "conf": 0.0, "illegible": False, "blank": True})
            for ln in prt["lines"]:
                box = ln.get("box") or []
                m["lines"].append(M.TranscribedLine(text=ln["text"][:1900], confidence=float(ln["confidence"]),
                                                    crossed_out=bool(ln["crossed_out"]), page=pg["page"],
                                                    region=tuple(box[:4]) if len(box) >= 4 else None))
            if prt["final_answer"].strip():
                m["final"], m["conf"] = prt["final_answer"], float(prt["final_confidence"])
                m["illegible"] = bool(prt["illegible"])
            m["blank"] = m["blank"] and bool(prt["blank"]) and not prt["lines"]
        unmatched += [{"page": pg["page"], "text": u["text"][:500]} for u in out["unmatched"]]
    trans = tuple(M.PartTranscription(part_id=pid, lines=tuple(m["lines"]), final_answer=m["final"][:1900], final_confidence=m["conf"],
                                      illegible=m["illegible"], blank=m["blank"]) for pid, m in merged.items())
    up = up.model_copy(update={"transcription": trans, "unmatched": tuple(unmatched), "status": "TRANSCRIBED",
                               "reader": {"reader": R.READER, "prompt_version": R.PROMPT_VERSION, "calls": calls,
                                          "seconds": round(time.time() - t0, 1)}})
    return store.update_upload(system, up, note="machine transcription")


def responses_from(up: M.HandwrittenUpload, questions) -> tuple[list[M.PartResponse], dict]:
    """Transcription -> responses, plus per-part reading flags the grader must respect."""
    kinds = {p.id: q.kind for q in questions for p in q.parts}
    out, flags = [], {}
    for t in up.transcription:
        if t.blank and not t.final_answer.strip():
            flags[t.part_id] = "blank"
            continue  # not attempted
        steps = [ln for ln in t.lines if not ln.crossed_out]
        usable = tuple(M.WorkingStep(index=i, text=ln.text, kind="handwriting_transcribed" if t.source == "machine" else "typed",
                                     confidence=ln.confidence) for i, ln in enumerate(steps) if ln.confidence >= STEP_MIN)
        if t.source == "machine" and (t.illegible or t.final_confidence < READ_MIN or t.final_answer.strip() == "?"):
            flags[t.part_id] = "unclear_reading"
        if len(usable) < len(steps):
            flags.setdefault(t.part_id, "some_lines_unclear")
        if kinds.get(t.part_id) == "multiple_choice":
            out.append(M.PartResponse(part_id=t.part_id, final_answer=t.final_answer, choice=t.final_answer.strip()[:1] or None))
        else:
            out.append(M.PartResponse(part_id=t.part_id, final_answer=t.final_answer, steps=usable))
    return out, flags


def grade_upload(store: Store, system: Actor, upload_id: str, submitter: Actor, submitted_at: str | None = None, gw=None) -> dict:
    """Submit the current transcription (superseding the last one) and grade it with reading safeguards."""
    up = store.upload(system, upload_id)
    qs = store.questions_internal(up.assessment_id)
    responses, flags = responses_from(up, qs)
    sub = M.StudentSubmission(id=f"sub-{uuid.uuid4().hex[:12]}", school_id=up.school_id, student_id=up.student_id,
                              assessment_id=up.assessment_id, responses=tuple(responses), channel="upload",
                              supersedes=up.submission_id, **({"submitted_at": submitted_at} if submitted_at else {}))
    store.submit(submitter, sub)
    evidence, diagnoses = grade_submission(qs, sub)
    fixed = []
    for e in evidence:
        f = flags.get(e.part_id)
        if f == "unclear_reading":
            e = e.model_copy(update={"awarded": 0.0, "method": "abstained", "detail": {
                **e.detail, "grader": GRADER, "machine_mark_withheld": e.awarded, "pending_teacher_marks": e.available,
                "reason": "the handwriting of the final answer could not be read reliably; the teacher reads the original page"}})
            diagnoses = [d for d in diagnoses if d.part_id != e.part_id]
        elif f == "some_lines_unclear":
            e = e.model_copy(update={"detail": {**e.detail, "unclear_lines": True,
                                                "review": "some working lines could not be read reliably and were not used"}})
        fixed.append(e)
    cost, model_failures = 0.0, []
    if gw is not None:
        from olympus_platform.grading import diagnosis, step_assist

        if up.synthetic:
            classes, env = frozenset({"generated_original"}), None
        else:
            classes = frozenset({"learner"})
            env = store.external_payload(system, up.student_id, "processing", {"task": "step_grading", "upload": up.id})
        # A failed model step never blocks marking: the CAS marks stand, and the failure is recorded for the teacher.
        try:
            fixed, c1 = step_assist.assist(gw, qs, sub, fixed, school_id=up.school_id, data_classes=classes, envelope=env)
            cost += c1
        except Exception as e:  # noqa: BLE001 - any provider or schema failure degrades to CAS-only marking
            model_failures.append({"step": "step_assist", "error": f"{type(e).__name__}: {e}"[:300]})
        try:
            diagnoses = list(diagnoses) + diagnosis.diagnose(gw, qs, sub, fixed, school_id=up.school_id, data_classes=classes,
                                                             envelope=env)
        except Exception as e:  # noqa: BLE001 - rule diagnoses stay; the model's are simply absent
            model_failures.append({"step": "diagnosis", "error": f"{type(e).__name__}: {e}"[:300]})
    store.add_records(system, "marking_evidence", fixed)
    if diagnoses:
        store.add_records(system, "error_diagnosis", diagnoses)
    store.update_upload(system, up.model_copy(update={"status": "GRADED", "submission_id": sub.id}))
    return {"upload": up.id, "submission": sub.id, "awarded": sum(e.awarded for e in fixed),
            "available": sum(e.available for e in fixed), "withheld_for_reading": [p for p, f in flags.items() if f == "unclear_reading"],
            "not_attempted": [p for p, f in flags.items() if f == "blank"], "model_cost_usd": round(cost, 5),
            "model_failures": model_failures}


def teacher_correct(store: Store, teacher: Actor, upload_id: str, corrections: dict, note: str) -> M.HandwrittenUpload:
    """corrections: {part_id: {"final_answer": str, "lines": [str, ...] (optional)}}. Corrected parts become teacher-sourced."""
    if teacher.role != "teacher":
        raise PermissionError("only a teacher corrects a transcription")
    up = store.upload(teacher, upload_id)
    trans = {t.part_id: t for t in up.transcription}
    for pid, c in corrections.items():
        old = trans.get(pid, M.PartTranscription(part_id=pid))
        lines = old.lines if "lines" not in c else tuple(M.TranscribedLine(text=s, confidence=1.0) for s in c["lines"])
        trans[pid] = old.model_copy(update={"final_answer": c.get("final_answer", old.final_answer), "final_confidence": 1.0,
                                            "illegible": False, "blank": False, "lines": lines, "source": "teacher"})
    up = up.model_copy(update={"transcription": tuple(trans.values()), "status": "TEACHER_CORRECTED"})
    return store.update_upload(teacher, up, note=note)

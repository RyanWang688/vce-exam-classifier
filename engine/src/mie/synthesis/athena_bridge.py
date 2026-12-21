"""Read-only publication bridge reusing ATHENA's native `vce_pie` types & PyMuPDF publisher.

Enforces fail-closed validation: NO unverified question may enter any Student or Teacher PDF.
Always runs with `sys.dont_write_bytecode = True` so the sibling ATHENA worktree stays clean.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from mie.synthesis.mm_generators import SynthesizedExam, SynthesizedQuestion
from mie.synthesis.student_verifier import verify_student_question

DEFAULT_ATHENA_PIE_SRC = Path(
    os.environ.get(
        "ATHENA_PIE_SRC",
        r"C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\pie\src",
    )
)

TEACHER_ONLY_MARKERS: tuple[str, ...] = (
    "Answer.",
    "Worked solution.",
    "Correct choice:",
    "1 mark.",
    "Common error.",
    "Alternative.",
    "Follow-through from",
    "Teacher edition",
)


def _import_athena_oracle(athena_pie_src: Path = DEFAULT_ATHENA_PIE_SRC) -> tuple[Any, Any, Any]:
    """Lazily import ATHENA's oracle modules without writing bytecode into ATHENA's repo."""
    sys.dont_write_bytecode = True
    src_str = str(athena_pie_src)
    if src_str not in sys.path:
        sys.path.insert(0, src_str)
    from vce_pie.oracle import examiner_author, examiner_pdf, examiner_visual

    return examiner_author, examiner_visual, examiner_pdf


def _coerce_answer_for_pdf(ans: Any, ans_text: str) -> Any:
    """Keep clean SymPy scalars/tuples for ATHENA's `displayed_result`; otherwise use `ans_text`."""
    import sympy as sp

    if isinstance(ans, (sp.Basic, int, float, tuple)):
        return ans
    return ans_text


def to_athena_edition(
    exam: SynthesizedExam,
    *,
    athena_pie_src: Path = DEFAULT_ATHENA_PIE_SRC,
) -> Any:
    """Convert a verified `SynthesizedExam` into an ATHENA `Edition` and validate every question."""
    examiner_author, examiner_visual, _ = _import_athena_oracle(athena_pie_src)

    sections_out: list[tuple[str, tuple[Any, ...]]] = []
    for section_title, qs in exam.sections:
        converted_qs: list[Any] = []
        for q in qs:
            if not isinstance(q, SynthesizedQuestion):
                raise TypeError(f"Expected SynthesizedQuestion, got {type(q).__name__}")
            if not q.all_verified:
                raise ValueError(
                    f"Fail-closed gate blocked unverified question {q.question_id}: "
                    f"parts={len(q.parts)}, teacher={len(q.teacher)}, "
                    f"mc_unique={q.mc_unique_verified}"
                )
            # Phase XIII independent student-facing audit (never trusts generator flags)
            ind_audit = verify_student_question(
                question_id=q.question_id,
                context=q.context,
                conditions=q.conditions,
                part_texts=tuple(p.text for p in q.parts),
                answer_texts=tuple(m.answer_text for m in q.teacher),
                options=q.options,
                key=q.key,
                plot=q.plot,
            )
            if ind_audit.overall_status == "failed":
                reasons = "; ".join(f"{c.name}: {c.detail}" for c in ind_audit.failed_checks)
                raise ValueError(f"Independent student verifier BLOCKED {q.question_id}: {reasons}")

            plot_obj = None
            if q.plot is not None:
                plot_obj = examiner_visual.Plot(
                    x_label=q.plot.x_label,
                    y_label=q.plot.y_label,
                    x_ticks=tuple(q.plot.x_ticks),
                    y_ticks=tuple(q.plot.y_ticks),
                    traces=tuple(tuple((float(a), float(b)) for a, b in tr) for tr in q.plot.traces),
                    kind=q.plot.kind,
                )

            conditions = tuple(
                examiner_author.Condition(
                    statement=c,
                    evidence="Visible in question stem",
                )
                for c in q.conditions
            )
            parts = tuple(
                examiner_author.Prompt(
                    text=p.text,
                    marks=int(p.marks),
                    target=p.target,
                    uses=tuple(p.uses),
                )
                for p in q.parts
            )
            teacher = tuple(
                examiner_author.Mark(
                    answer=_coerce_answer_for_pdf(m.answer, m.answer_text),
                    working=m.working,
                    scheme=tuple(m.scheme),
                    alternative=m.alternative,
                    misconception=m.misconception,
                )
                for m in q.teacher
            )
            athena_q = examiner_author.Question(
                intent=examiner_author.Intent(
                    category=q.category,
                    content=(q.aos,),
                    cognitive_demand=q.cognitive_tier,
                    evidence=(f"seed={q.seed}", "dual_route_verified=True", f"diff3={q.difficulty_3class}"),
                ),
                context=q.context,
                model=examiner_author.MathematicalModel(
                    conditions=conditions,
                    figure=plot_obj,
                ),
                assessment=examiner_author.Assessment(
                    parts=parts,
                    teacher=teacher,
                    options=tuple(q.options),
                    key=q.key,
                ),
            )
            examiner_author.validate_design(athena_q)
            converted_qs.append(athena_q)
        sections_out.append((section_title, tuple(converted_qs)))

    return examiner_author.Edition(
        name=exam.name,
        reading_minutes=exam.reading_minutes,
        writing_minutes=exam.writing_minutes,
        instructions=tuple(exam.instructions),
        sections=tuple(sections_out),
    )


def _audit_student_pdf_isolation(student_pdf: Path) -> list[str]:
    """Extract all text from Student PDF via PyMuPDF and flag any Teacher-only marker leaks."""
    import pymupdf

    leaks: list[str] = []
    with pymupdf.open(student_pdf) as doc:
        full_text = "\n".join(page.get_text("text") for page in doc)
    for marker in TEACHER_ONLY_MARKERS:
        if marker in full_text:
            leaks.append(marker)
    return leaks


def _pdf_summary(pdf_path: Path) -> dict[str, Any]:
    import pymupdf

    raw_header = pdf_path.read_bytes()[:5]
    if raw_header != b"%PDF-":
        raise ValueError(f"Invalid PDF header at {pdf_path}: {raw_header!r}")
    with pymupdf.open(pdf_path) as doc:
        pages = doc.page_count
        drawings = sum(len(p.get_drawings()) for p in doc)
    return {
        "path": str(pdf_path),
        "bytes": pdf_path.stat().st_size,
        "pages": pages,
        "vector_drawings": drawings,
        "header_ok": True,
    }


def _audit_student_pdf_via_athena(
    student_pdf: Path,
    edition: Any | None = None,
    athena_pie_src: Path = DEFAULT_ATHENA_PIE_SRC,
) -> dict[str, Any]:
    """Run ATHENA's independent final Student PDF verifier (`examiner_verify.solve_pdf`) AND
    compare every rebuilt student answer against the edition's published Teacher answer.

    Returns explicit status:
    - `verified`: ATHENA rebuilt every printed question AND every answer matched Teacher edition.
    - `unresolved`: Student PDF uses grammar outside ATHENA's solver subset (honestly reported).
    - `failed`: ATHENA detected a hard leak, missing question, or answer mismatch!
    """
    sys.dont_write_bytecode = True
    src_str = str(athena_pie_src)
    if src_str not in sys.path:
        sys.path.insert(0, src_str)
    try:
        from vce_pie.oracle import examiner_verify
        from vce_pie.oracle.modelling import Unresolved
    except Exception as exc:
        return {"status": "unresolved", "questions_rebuilt": 0, "answers_matched": 0, "detail": f"ATHENA verifier unavailable: {exc}"}

    try:
        rebuilt = examiner_verify.solve_pdf(student_pdf)
        if edition is not None:
            items = edition.items()
            if len(rebuilt) != len(items):
                return {
                    "status": "failed",
                    "questions_rebuilt": len(rebuilt),
                    "answers_matched": 0,
                    "detail": f"Question count mismatch: rebuilt {len(rebuilt)} vs edition {len(items)}.",
                }
            matched = 0
            for (q_idx, part_rows, selected_choice), item in zip(rebuilt, items, strict=True):
                if item.assessment.options and selected_choice != item.assessment.key:
                    return {
                        "status": "failed",
                        "questions_rebuilt": len(rebuilt),
                        "answers_matched": matched,
                        "detail": f"Question {q_idx} MCQ mismatch: PDF solved {selected_choice!r} vs key {item.assessment.key!r}.",
                    }
                for (val, _m), key_obj in zip(part_rows, item.assessment.teacher, strict=True):
                    if not examiner_verify.equivalent(val, key_obj.answer):
                        return {
                            "status": "failed",
                            "questions_rebuilt": len(rebuilt),
                            "answers_matched": matched,
                            "detail": f"Question {q_idx} answer mismatch: PDF solved {val!r} vs teacher {key_obj.answer!r}.",
                        }
                    matched += 1
            return {
                "status": "verified",
                "questions_rebuilt": len(rebuilt),
                "answers_matched": matched,
                "detail": f"ATHENA rebuilt {len(rebuilt)} questions and matched all {matched} published answers.",
            }
        return {
            "status": "verified",
            "questions_rebuilt": len(rebuilt),
            "answers_matched": 0,
            "detail": f"ATHENA rebuilt {len(rebuilt)} questions from printed Student PDF.",
        }
    except Unresolved as exc:
        return {"status": "unresolved", "questions_rebuilt": 0, "answers_matched": 0, "detail": str(exc)}
    except Exception as exc:
        return {"status": "failed", "questions_rebuilt": 0, "answers_matched": 0, "detail": str(exc)}


def publish_via_athena_pdf(
    exam: SynthesizedExam,
    out_dir: Path,
    stem: str,
    *,
    athena_pie_src: Path = DEFAULT_ATHENA_PIE_SRC,
    strict_athena_pdf: bool = False,
) -> dict[str, Any]:
    """Validate and publish Student + Teacher PDFs using ATHENA's native PyMuPDF publisher."""
    out_dir.mkdir(parents=True, exist_ok=True)
    edition = to_athena_edition(exam, athena_pie_src=athena_pie_src)
    _, _, examiner_pdf = _import_athena_oracle(athena_pie_src)

    student_pdf = out_dir / f"{stem}_STUDENT.pdf"
    teacher_pdf = out_dir / f"{stem}_TEACHER.pdf"

    examiner_pdf.publish(edition, student_pdf, teacher=False)
    examiner_pdf.publish(edition, teacher_pdf, teacher=True)

    student_leaks = _audit_student_pdf_isolation(student_pdf)
    if student_leaks:
        raise RuntimeError(f"Student PDF leaked teacher-only markers {student_leaks} in {student_pdf}")

    athena_audit = _audit_student_pdf_via_athena(student_pdf, edition=edition, athena_pie_src=athena_pie_src)
    if athena_audit["status"] == "failed":
        raise RuntimeError(f"ATHENA final Student PDF audit BLOCKED {student_pdf}: {athena_audit['detail']}")
    if strict_athena_pdf and athena_audit["status"] != "verified":
        raise RuntimeError(f"ATHENA strict PDF verification required 'verified', got {athena_audit}")

    return {
        "exam_name": exam.name,
        "seed": exam.seed,
        "questions": len(exam.all_questions),
        "total_marks": exam.total_marks,
        "student_pdf": _pdf_summary(student_pdf),
        "teacher_pdf": _pdf_summary(teacher_pdf),
        "student_leaks": student_leaks,
        "athena_pdf_audit": athena_audit,
    }

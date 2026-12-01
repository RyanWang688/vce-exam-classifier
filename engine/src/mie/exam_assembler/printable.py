"""Printable Assessment Document Generators (LaTeX Booklet, Print-CSS HTML & Assessor Solutions)."""

from __future__ import annotations

import html
from typing import TYPE_CHECKING

from mie.data.schemas import QuestionType

if TYPE_CHECKING:
    from mie.exam_assembler.assembler import AssembledExamPaper


def render_exam_latex_booklet(paper: AssembledExamPaper) -> str:
    """Render student examination paper as compilable LaTeX document."""
    cas_note = "CAS / Approved Technology Permitted" if "CAS" in paper.exam_mode.value or "cas" in paper.exam_mode.value else "Technology-Free Examination (No Calculator, No Notes)"
    lines = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage{amsmath,amssymb,geometry}",
        r"\geometry{margin=2cm}",
        rf"\title{{{paper.title} ({paper.spec_version})}}",
        r"\date{}",
        r"\begin{document}",
        r"\maketitle",
        rf"\noindent\textbf{{Subject:}} {paper.subject.value} \hfill \textbf{{Total Marks:}} {paper.summary.total_marks} \\",
        rf"\textbf{{Writing Time:}} {paper.duration_minutes} minutes (+ {paper.reading_minutes} min reading) \hfill \textbf{{Technology:}} {cas_note} \\",
        rf"\textit{{Source Standard: {paper.spec_source_ref}}}",
        r"\hrule\vspace{1em}",
    ]
    for idx, q in enumerate(paper.questions, 1):
        lines.append(rf"\noindent\textbf{{Question {idx}}} ({q.marks} {'mark' if q.marks == 1 else 'marks'}) \textit{{[{q.topic}]}}")
        lines.append("")
        lines.append(q.stem)
        if q.question_type == QuestionType.MULTIPLE_CHOICE and q.options:
            lines.append(r"\begin{enumerate}")
            for opt_i, opt in enumerate(q.options):
                lines.append(rf"  \item[\textbf{{{chr(65 + opt_i)}.}}] \({opt}\)")
            lines.append(r"\end{enumerate}")
        elif q.parts:
            lines.append(r"\begin{enumerate}")
            for pt in q.parts:
                lines.append(rf"  \item[\textbf{{({pt.label})}}] {pt.text} \hfill \textbf{{[{pt.marks} {'mark' if pt.marks == 1 else 'marks'}]}}")
            lines.append(r"\end{enumerate}")
        lines.append(r"\vspace{1.2em}")
    lines.append(r"\end{document}")
    return "\n".join(lines)


def render_solutions_latex_booklet(paper: AssembledExamPaper) -> str:
    """Render worked solutions and VCE marking scheme as compilable LaTeX."""
    lines = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage{amsmath,amssymb,geometry}",
        r"\geometry{margin=2cm}",
        rf"\title{{Worked Solutions \& Marking Guide: {paper.title}}}",
        r"\date{}",
        r"\begin{document}",
        r"\maketitle",
        rf"\noindent\textbf{{Approval Provenance:}} {paper.approval_origin.value} \quad \textbf{{Reviewer:}} {paper.reviewer_id or 'Pending Human Review'}",
        r"\hrule\vspace{1em}",
    ]
    for idx, q in enumerate(paper.questions, 1):
        ans_s = ", ".join(f"{a.label}: \\({a.value_latex}\\)" for a in q.answers)
        lines.append(rf"\noindent\textbf{{Question {idx}}} ({q.marks}m) — \textbf{{Answers:}} {ans_s}")
        lines.append(rf"\\ \textit{{Worked Solution:}} {q.solution}")
        lines.append(rf"\\ \textit{{Marking Guide:}} {q.marking}")
        lines.append(r"\vspace{1em}")
    lines.append(r"\end{document}")
    return "\n".join(lines)


def render_exam_printable_html(paper: AssembledExamPaper) -> str:
    """Render standalone print-ready HTML booklet with A4 CSS media rules."""
    body_blocks: list[str] = []
    for idx, q in enumerate(paper.questions, 1):
        stem_h = html.escape(q.stem)
        inner = ""
        if q.question_type == QuestionType.MULTIPLE_CHOICE and q.options:
            items = "".join(f"<li><strong>{chr(65+i)}.</strong> {html.escape(o)}</li>" for i, o in enumerate(q.options))
            inner = f"<ul class='mc-opts'>{items}</ul>"
        elif q.parts:
            items = "".join(
                f"<li><strong>({html.escape(pt.label)})</strong> {html.escape(pt.text)} <span class='marks'>[{pt.marks}m]</span></li>"
                for pt in q.parts
            )
            inner = f"<ul class='parts'>{items}</ul>"
        body_blocks.append(
            f"<section class='question'><h3>Question {idx} <span class='marks'>[{q.marks} marks — {html.escape(q.topic)}]</span></h3><p>{stem_h}</p>{inner}</section>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{html.escape(paper.title)}</title>
<style>
@page {{ size: A4; margin: 18mm; }}
body {{ font-family: Georgia, serif; max-width: 780px; margin: 24px auto; color: #111; line-height: 1.5; }}
header {{ border-bottom: 2px solid #111; padding-bottom: 10px; margin-bottom: 18px; }}
.meta {{ display: flex; justify-content: space-between; font-size: 0.92em; color: #333; }}
.question {{ margin-bottom: 18px; page-break-inside: avoid; }}
.marks {{ float: right; font-weight: bold; font-size: 0.9em; }}
.mc-opts, .parts {{ list-style: none; padding-left: 16px; }}
</style>
</head>
<body>
<header>
  <h1>{html.escape(paper.title)}</h1>
  <div class="meta"><span><strong>Subject:</strong> {html.escape(paper.subject.value)}</span><span><strong>Total Marks:</strong> {paper.summary.total_marks} | <strong>Time:</strong> {paper.duration_minutes}m + {paper.reading_minutes}m reading</span></div>
  <p><em>{html.escape(paper.spec_source_ref)}</em></p>
</header>
{"".join(body_blocks)}
</body>
</html>"""

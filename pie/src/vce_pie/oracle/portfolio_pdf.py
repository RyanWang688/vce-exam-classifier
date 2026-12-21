"""Assemble, then read only the published student pages."""

import re
from fractions import Fraction

import pymupdf as pdf

from . import (
    assessment,
    assessment_read,
    density_page,
    density_read,
    sampling_page,
    sampling_reader,
)
from .portfolio import plan

TITLES = {
    "decision": "Measurement decisions",
    "motion": "Mathematical Methods   /   Motion",
    "density": "Mathematical Methods   /   Probability densities",
}
RATIONALE = {
    "exception": "A particular result may be unique even when the measurements give no guarantee.",
    "law": "Seek a proof for all models. Ask which observations can be removed.",
    "open": "Ask for a pair with matching readings and different targets.",
    "motion": "Check what fails when the polynomial assumption is relaxed.",
    "density": "Distinguish matching summary statistics from matching cumulative probabilities.",
}


def cover(outline, total, minutes, teacher=False):
    doc, _, put = sampling_page.page(
        "Mathematical Methods   /   "
        + ("Teacher guide" if teacher else "Classroom assessment")
    )
    put(109, "Evidence and mathematical models", 19, True)
    put(
        150,
        f"{total} marks     /     Allow {minutes} minutes     /     Research draft",
        12,
    )
    if teacher:
        put(
            195, "Seek independent evidence of calculation, justification and transfer."
        )
        put(
            216,
            "Withhold the key. Ask for an argument before offering a counterexample.",
        )
    else:
        put(
            195,
            "Attempt all questions in order. Each begins on a new page. Use separate working paper.",
        )
        put(
            216,
            "Give exact results and show your reasoning. You may use technology to check your work.",
        )
    for i, (name, mark, reason) in enumerate(outline):
        y = 290 + 77 * i
        put(
            y,
            f"{i + 1}     {TITLES[name].split('/')[-1].strip()}     /     {mark} marks",
            12,
            True,
        )
        if teacher:
            put(y + 23, RATIONALE[reason], 10)
    if teacher:
        put(
            715,
            "Time and demand are estimates. Review curriculum fit and accept other valid arguments.",
            10,
        )
        put(
            740,
            "Local checks only. External review and originality clearance pending. HOLD.",
        )
    else:
        put(732, "Check each argument against the assumptions in that question.")
    data = doc.tobytes(no_new_id=True)
    doc.close()
    return data


def join(pages):
    with pdf.open() as out:
        for data in pages:
            with pdf.open(stream=data, filetype="pdf") as source:
                if len(source) != 1:
                    raise ValueError("Expected single sheet")
                out.insert_pdf(source)
        return out.tobytes(no_new_id=True)


def split(data):
    with pdf.open(stream=data, filetype="pdf") as doc:
        for i in range(len(doc)):
            with pdf.open() as out:
                out.insert_pdf(doc, from_page=i, to_page=i)
                yield out.tobytes(no_new_id=True)


def proof(data):
    with pdf.open(stream=data, filetype="pdf") as doc:
        p = doc[0]
        return p.get_text(), p.get_pixmap(colorspace=pdf.csGRAY, dpi=144).digest


def audit(data):
    readers = {
        "decision": assessment_read.read,
        "motion": sampling_reader.solve,
        "density": density_read.challenge,
    }
    front, *sheets = split(data)
    results = []
    for sheet in sheets:
        text, _ = proof(sheet)
        name = next(
            (k for k, v in TITLES.items() if text.splitlines()[:1] == [v]), None
        )
        if not name:
            raise ValueError("Unknown student page")
        marks = sum(map(int, re.findall(r"\[(\d+)\]", text)))
        results.append((name, marks, readers[name](sheet)))
    header = proof(front)[0]
    if not results or f"\n{sum(m for _, m, _ in results)} marks " not in header:
        raise ArithmeticError("Printed mark mismatch")
    return results


def bind(data, pages):
    for actual, expected in zip(split(data), pages, strict=True):
        if proof(actual) != proof(expected):
            raise ArithmeticError("Changed sheet or page order")


def build(intent, seed):
    cases, visual, total, minutes = plan(intent, seed)
    student = [assessment.render(q) for q in cases]
    outline = [("decision", 7, q.status) for q in cases]
    extra = []
    for kind in visual:
        if kind == "motion":
            s, t, r = sampling_page.publish(seed, "velocity", ("position", "mean"))
        else:
            s, t, r = density_page.publish(seed, (Fraction(1, 2),))
        student.append(s)
        extra.append((t, r))
        outline.append((kind, 13 if kind == "motion" else 12, kind))
    student.insert(0, cover(outline, total, minutes))
    paper = join(student)
    results = audit(paper)
    bind(paper, student)
    if [(n, m) for n, m, _ in results] != [(n, m) for n, m, _ in outline]:
        raise ArithmeticError("Printed outline mismatch")
    reports = [r for _, _, r in results]
    teacher = [cover(outline, total, minutes, True)]
    for q, r in zip(cases, reports[: len(cases)], strict=True):
        assessment.compare(q, r)
        teacher.append(assessment.notes(q, r))
    for (key, original), r in zip(extra, reports[len(cases) :], strict=True):
        if original != r:
            raise ArithmeticError("Visual result changed")
        teacher.append(key)
    guide = join(teacher)
    bind(guide, teacher)
    return paper, guide, reports[: len(cases)], total, minutes

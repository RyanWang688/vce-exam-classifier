"""Teacher demand routing and post-publication comparison."""

from pathlib import Path
from tempfile import TemporaryDirectory

from .applications import CALIBRATION, applied
from .booklet import render
from .choices import Choice, choice
from .examiner_author import Edition
from .examiner_pdf import check, publish
from .examiner_planner import Demand, construct
from .local_law import Contact, contact
from .reservoir import design
from .retries import retries
from .student_read import read


def plan(
    form, topic, parts, marks, figure, seed, priority=None, parameter=None, goal=None
):
    if form == "A":
        if (parts, marks) != (1, 1) or topic == "graph" and not figure:
            raise ValueError(
                "Section A requires one mark and graph options require figures."
            )
        return choice(topic, seed, figure, parameter)
    if form in ("E1", "B") and topic in ("binomial", "conditional"):
        return retries(form, topic, seed, parts, marks, figure, parameter)
    if form == "E1":
        return contact(topic, seed, parts, marks, figure, parameter)
    if form == "B" and topic in ("motion", "density", "optimisation", *CALIBRATION):
        return applied(topic, seed, parts, marks, figure, parameter)
    if form == "B" and topic == "piecewise":
        return design(seed, parts, marks, parameter, goal, figure=figure)
    if parameter is not None or goal is not None:
        raise ValueError("No editable coefficient for this family.")
    mode = {"E1": "Exam 1", "B": "Exam 2 / B"}[form]
    if topic == "conditional":
        topic, priority = "binomial", "condition"
    priority = priority or ("expectation" if topic == "binomial" else "gradient")
    q = construct(Demand(mode, topic, priority, figure, parts, marks, seed))
    return Edition(mode, 0, 20, ("Show working.",), ((mode, (q,)),))


def verify(items):
    student = render(items)
    answers = read(student)
    for question, actual in zip(items, answers, strict=True):
        if isinstance(question, Choice):
            expected = question.key
        elif isinstance(question, Contact):
            expected = list(question.keys)
        else:
            expected = [str(key.answer) for key in question.assessment.teacher]
        if actual != expected:
            raise ArithmeticError(
                f"Independent local readback differs: {actual} versus {expected}"
            )
    return student, render(items, True)


def issue(item):
    if not isinstance(item, Edition):
        return verify([item])
    with TemporaryDirectory(prefix="athena-pages-") as folder:
        student = Path(folder) / "student.pdf"
        teacher = Path(folder) / "teacher.pdf"
        publish(item, student)
        check(item, student)
        publish(item, teacher, teacher=True)
        return student.read_bytes(), teacher.read_bytes()

"""Publish and independently audit the Examiner research editions."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from .examiner_author import validate_design
from .examiner_verify import equivalent, solve_pdf
from .examiner_visual import render_plot

INK = (0.10, 0.15, 0.21)
MUTED = (0.28, 0.32, 0.37)
LINE = (0.73, 0.76, 0.79)


def displayed_result(value):
    import sympy as s

    if isinstance(value, tuple):
        return (
            "(" + ", ".join(map(displayed_result, value)) + ")"
            if value
            else "No solution"
        )
    return (
        s.sstr(value)
        .replace("log(", "ln(")
        .replace("sqrt(", "√(")
        .replace("**2", "²")
        .replace("**3", "³")
        .replace("*", "×")
        .replace("pi", "π")
        .replace("-", "−")
    )


def publish(edition, output, teacher=False, axes_only=False):
    import pymupdf as f

    base = Path("C:/Windows/Fonts")
    font = str(base / "cambria.ttc")
    bold = str(base / "cambriab.ttf")
    doc = f.open()
    doc.set_metadata(
        {"title": f"Mathematical Methods – {edition.name}", "author": "Athena Examiner"}
    )

    def page_for(section):
        page = doc.new_page(width=595.28, height=841.89)
        page.insert_font(fontname="ExamBody", fontfile=font)
        page.insert_font(fontname="ExamBold", fontfile=bold)

        def label(box, text, size=11.4, align=0, bold=False, color=INK):
            remaining = page.insert_textbox(
                box,
                text,
                fontname="ExamBold" if bold else "ExamBody",
                fontsize=size,
                color=color,
                align=align,
                lineheight=1.16,
            )
            if remaining < -0.03:
                raise ValueError(f"PDF text did not fit: {text[:100]}")
            return box.y1 - remaining

        def put(y, text, size=11.4, bold=False, x=58, width=480, space=7):
            return (
                label(f.Rect(x, y, x + width, min(y + 250, 800)), text, size, bold=bold)
                + space
            )

        label(
            f.Rect(58, 32, 533, 47),
            "ATHENA EXAMINER   /   MATHEMATICAL METHODS",
            size=8.8,
            bold=True,
            color=MUTED,
        )
        page.draw_line((58, 50), (537, 50), color=LINE, width=0.65)
        label(
            f.Rect(58, 809, 538, 824),
            f"RESEARCH DRAFT / NOT CERTIFIED               {section}",
            size=8.8,
            color=MUTED,
        )
        label(
            f.Rect(495, 809, 536, 823),
            str(doc.page_count),
            size=8.8,
            align=2,
            color=MUTED,
        )
        return page, label, put

    view = "Teacher edition" if teacher else "Student edition"
    page, label, put = page_for(view)
    y = put(116, "Mathematical Methods", 27, True, space=11)
    y = put(y, edition.name, 18, True, space=12)
    y = put(y, view, 15, space=27)
    y = put(y, f"Reading time: {edition.reading_minutes} minutes", 12, space=9)
    y = put(y, f"Writing time: {edition.writing_minutes} minutes", 12, space=9)
    y = put(y, f"Total marks: {edition.marks}", 12, True, space=25)
    for instruction in edition.instructions:
        y = put(y, instruction, 11.5, space=12)
    if teacher:
        put(
            y + 20,
            "Difficulty, timing and examination authenticity remain research hypotheses pending teacher review.",
            11.5,
        )

    number = 0
    for section, items in edition.sections:
        y = 800
        for item in items:
            validate_design(item)
            multiple = bool(item.assessment.options)
            can_share = multiple and not item.model.figure
            if not can_share or y > 440:
                page, label, put = page_for(section)
                y = 70
            number += 1
            y = put(y, f"Question {number}", 16, True, space=10)
            if item.context:
                y = put(y, item.context)
            for condition in item.model.conditions:
                y = put(y, condition.statement)
            if item.model.figure:
                y = put(y + 3, "Figure 1", 10, True, space=23)
                y = render_plot(page, item.model.figure, y, label, axes_only)
            for i, (part, key) in enumerate(
                zip(item.assessment.parts, item.assessment.teacher, strict=True)
            ):
                if teacher and y > 530:
                    page, label, put = page_for(section)
                    y = put(70, f"Question {number} continued", 14, True, space=14)
                suffix = "mark" if part.marks == 1 else "marks"
                prefix = "" if multiple else f"({chr(97 + i)}) "
                y = put(y, f"{prefix}{part.text} [{part.marks} {suffix}]", space=7)
                if multiple and not teacher:
                    for letter, option in zip(
                        "ABCDE", item.assessment.options, strict=True
                    ):
                        y = put(y, f"{letter}. {option}", space=3, x=73, width=450)
                    y += 19
                elif teacher:
                    y = put(
                        y,
                        "Answer. " + displayed_result(key.answer),
                        10.6,
                        True,
                        space=5,
                        x=71,
                        width=459,
                    )
                    y = put(
                        y,
                        "Worked solution. " + key.working,
                        10.4,
                        space=5,
                        x=71,
                        width=459,
                    )
                    for criterion in key.scheme:
                        y = put(
                            y, "1 mark. " + criterion, 9.9, space=4, x=71, width=459
                        )
                    y = put(
                        y,
                        "Alternative. " + key.alternative,
                        9.9,
                        space=4,
                        x=71,
                        width=459,
                    )
                    y = put(
                        y,
                        "Common error. " + key.misconception,
                        9.9,
                        space=9,
                        x=71,
                        width=459,
                    )
                    if part.uses:
                        prev = ", ".join(f"({chr(97 + j)})" for j in part.uses)
                        y = put(
                            y,
                            "Follow-through from "
                            + prev
                            + " may earn method marks if the later reasoning is valid. "
                            "Check that the carried value remains admissible.",
                            9.4,
                            space=7,
                            x=71,
                            width=459,
                        )
                    if multiple:
                        y = put(
                            y, f"Correct choice: {item.assessment.key}.", 10.3, True
                        )
                else:
                    dense = item.model.figure and len(item.assessment.parts) >= 4
                    lines = (
                        (3 if part.marks >= 3 else 2)
                        if dense
                        else min(5, part.marks + 1)
                    )
                    for _ in range(lines):
                        y += 11 if dense else 15
                        page.draw_line((72, y), (537, y), color=LINE, width=0.4)
                    y += 8 if dense else 13
                if y > 799:
                    raise ValueError(
                        f"Question {number} exceeds the available page height."
                    )
            if not can_share:
                y = 800
        if section.startswith("Section A") and not teacher:
            page, label, put = page_for("Section A answer sheet")
            put(72, "Section A answer sheet", 17, True)
            put(111, "Shade or circle one letter for each question.", 11.5)
            for row in range(10):
                ypos = 156 + row * 29
                for col in range(2):
                    origin = 67 + col * 247
                    put(ypos, str(row + 1 + col * 10), 10.5, True, x=origin, width=30)
                    for j, letter in enumerate("ABCDE"):
                        x = origin + 44 + j * 28
                        page.draw_circle((x, ypos + 7), 8, color=LINE, width=0.65)
                        label(
                            f.Rect(x - 6, ypos + 0.8, x + 6, ypos + 14),
                            letter,
                            8.5,
                            align=1,
                        )
    doc.save(output, garbage=4, deflate=True, no_new_id=True)
    pages = doc.page_count
    doc.close()
    return pages


def check(edition, path):
    figures = {}
    solved = solve_pdf(path, figures)
    items = edition.items()
    if len(solved) != len(items):
        raise AssertionError("The final student PDF has a different item count.")
    for (n, values, selected), q in zip(solved, items, strict=True):
        figure = q.model.figure
        observed = figures.get(n)
        if figure and (
            not observed
            or (observed.x_label, observed.y_label, observed.traces, observed.kind)
            != (figure.x_label, figure.y_label, figure.traces, figure.kind)
        ):
            raise AssertionError(
                f"Question {n}: the drawn page differs from the intended geometry."
            )
        if selected != q.assessment.key or len(values) != len(q.assessment.parts):
            raise AssertionError(f"Question {n}: printed choice or part count differs.")
        for i, ((value, marks), ref, part) in enumerate(
            zip(values, q.assessment.teacher, q.assessment.parts, strict=True), 1
        ):
            if not equivalent(value, ref.answer) or marks != part.marks:
                raise AssertionError(
                    f"Question {n} part {i}: visible result {value} disagrees with reference {ref.answer}."
                )
    return sum(len(rows) for _, rows, _ in solved)


def main():
    from .examiner_items import editions

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--only", choices=("flagship", "exam-1", "exam-2"))
    parser.add_argument("--metrics", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    report = {}
    for name, edition in editions().items():
        if args.only and name != args.only:
            continue
        start = perf_counter()
        student, teacher = (
            args.output / f"oracle-iv-{name}-{v}.pdf" for v in ("student", "teacher")
        )
        sp = publish(edition, student)
        verified = check(edition, student)
        tp = publish(edition, teacher, teacher=True)
        report[name] = {
            "items": len(edition.items()),
            "marks": edition.marks,
            "verified_parts": verified,
            "student_pages": sp,
            "teacher_pages": tp,
            "student_sha256": sha256(student.read_bytes()).hexdigest(),
            "teacher_sha256": sha256(teacher.read_bytes()).hexdigest(),
            "seconds": round(perf_counter() - start, 3),
        }
    raw = json.dumps(report, indent=2) + "\n"
    if args.metrics:
        args.metrics.write_text(raw, encoding="utf-8", newline="\n")
    print(raw, end="")


if __name__ == "__main__":
    main()

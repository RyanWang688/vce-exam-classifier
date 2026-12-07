"""Audit ORACLE III local visual evidence and export original research copies."""

import argparse
import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import sympy as s

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vce_pie.oracle.modelling import Unresolved, solve_copy
from vce_pie.oracle.modelling_examples import PROTOTYPES
from vce_pie.oracle.vector import Edition, Trace, render_graph, render_table
from vce_pie.oracle.vector_verify import inspect

EDITIONS = (
    Edition(),
    Edition(origin=(105, 72), width=648, height=360, font="serif", size=19, palette=1),
)


def expect_equal(actual, expected, label):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected}, observed {actual}")


def need_refusal(question, figure):
    try:
        solve_copy(question, figure)
    except Unresolved as exc:
        return str(exc)
    raise AssertionError("An invalid or underspecified student copy passed.")


def answer(question, picture):
    ir, proof = solve_copy(question, picture)
    return tuple(
        i.value for d, i in zip(ir.declarations, proof, strict=True) if d.marks
    )


def picture_for(prototype, edition):
    if prototype.graph:
        return render_graph(prototype.graph, edition)
    if prototype.table:
        return render_table(prototype.table, edition)
    return None


def replacement(image, old, new):
    if old not in image:
        raise AssertionError("The intended visible mutation no longer applies.")
    return image.replace(old, new, 1)


def counterfactuals():
    flow, motion, _, _, _, _, density, risk, *_ = PROTOTYPES
    original = picture_for(flow, EDITIONS[0])
    switched = replace(flow.graph, traces=(Trace("A", ((0, 6, (8, 4, 0, -4)),)),))
    revised = render_graph(switched)
    inspect(revised)
    expect_equal(answer(flow.student(), revised), (4, 30), "changed curve")
    expect_equal(answer(flow.student(), original), (3, 23), "unchanged copy")
    question = flow.student().replace(
        "Find largest = 14 + integral(TraceA, t, 0, switch) [2 marks]",
        "Find signedChange = integral(TraceA, t, 0, 6) [2 marks]",
    )
    expect_equal(answer(question, original), (3, 0), "same image, different question")
    twice = replace(
        density.graph, y_extent=(0, 24), traces=(Trace("A", ((0, 6, (0, 12, 12, 0)),)),)
    )
    scaled = render_graph(twice)
    inspect(scaled)
    expect_equal(
        answer(density.student(), scaled),
        (s.Rational(1, 36), s.Rational(7, 27)),
        "axis and magnitude",
    )
    opened = replace(
        motion.graph,
        traces=tuple(replace(t, open_start=True) for t in motion.graph.traces),
    )
    open_figure = render_graph(opened)
    inspect(open_figure)
    need_refusal(motion.student(), open_figure)
    revised_domain = motion.student().replace("[0, 6]", "(0, 6]")
    expect_equal(
        answer(revised_domain, open_figure), (4, 9), "consistent open boundary"
    )
    alternative_table = render_table(((10, 10), (15, 5)))
    inspect(alternative_table)
    expect_equal(
        answer(risk.student(), alternative_table),
        (s.Rational(1, 4), 10),
        "table counts",
    )
    attacks = {
        "missing required image": need_refusal(flow.student(), None),
        "conflicting axis label": need_refusal(
            flow.student(), replacement(original, b">6</text>", b">7</text>")
        ),
        "wrong unit": need_refusal(
            flow.student(),
            replacement(original, b">litre/minute</text>", b">kilogram/minute</text>"),
        ),
        "false labelled sample": need_refusal(
            flow.student(), replacement(original, b"A (2, 2)", b"A (2, 8)")
        ),
        "extra path": need_refusal(
            flow.student(),
            replacement(
                original,
                b"</svg>",
                b'<path d="M 90 100 C 120 100 150 100 180 100" fill="none" stroke="#333333" stroke-width="2" /></svg>',
            ),
        ),
        "clipping": need_refusal(
            flow.student(),
            replacement(original, b'viewBox="0 0 723 575"', b'viewBox="0 0 723 400"'),
        ),
        "invisible stroke": need_refusal(
            flow.student(),
            replacement(original, b'stroke="#194577"', b'stroke="#ffffff"'),
        ),
        "swapped visual type": need_refusal(flow.student(), alternative_table),
        "conflicting endpoint": need_refusal(motion.student(), open_figure),
    }
    return {
        "legitimate_changes": [
            "required curve changes the peak and stock",
            "same curve supports a different goal",
            "calibrated axis change alters normalisation",
            "declared and visible open domain agree",
            "different contingency counts change decision",
        ],
        "rejections": attacks,
    }


def save_markdown(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def verify(folder=None):
    started = perf_counter()
    records = []
    student = [
        "# ORACLE III development prototypes",
        "",
        "The notation is part of the research copy. Function arguments in value or rate are rule, variable and point.",
        "For integral, the last two arguments are interval bounds. root asks for the unique admissible solution;",
        "zeros asks for all admissible solutions. peak gives the greatest value and maximiser gives its location.",
        "mass is the integral of a nonnegative relative density over its declared support.",
        "The figure label A or B denotes TraceA or TraceB. The table cells use printed row and column indices.",
        "",
    ]
    teacher = ["# ORACLE III analytical references and marks", ""]
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
    for idx, example in enumerate(PROTOTYPES, 1):
        code = f"M{idx:02}"
        question = example.student()
        student.extend(
            (f"## {code} · {example.name}", "", "```text", question, "```", "")
        )
        teacher.extend(
            (
                f"## {code} · {example.name}",
                "",
                example.mechanism,
                "",
                example.proof,
                "",
            )
        )
        record = {
            "code": code,
            "mechanism": example.mechanism,
            "level_3": "BLOCKED",
            "editions": [],
        }
        expected = example.answer
        for edition in EDITIONS if (example.table or example.graph) else (EDITIONS[0],):
            svg = picture_for(example, edition)
            expect_equal(answer(question, svg), expected, code)
            if svg is not None:
                png = inspect(svg)
                record["editions"].append(
                    {
                        "svg_sha256": hashlib.sha256(svg).hexdigest(),
                        "rendered_png_sha256": hashlib.sha256(png).hexdigest(),
                    }
                )
                if folder and edition == EDITIONS[0]:
                    (folder / f"{code}.svg").write_bytes(svg)
                    (folder / f"{code}.png").write_bytes(png)
                    student.extend((f"![Student figure]({code}.png)", ""))
        problem, proof = solve_copy(question, picture_for(example, EDITIONS[0]))
        record["answers"] = [str(v) for v in expected]
        record["reasoning"] = [
            {"operation": p.operation, "dependencies": list(p.uses)}
            for p in problem.graph.parts
        ]
        operations = [
            (d, p) for d, p in zip(problem.declarations, proof, strict=True) if d.marks
        ]
        for (step, evidence), rubric in zip(operations, example.marking, strict=True):
            teacher.append(
                f"- **{step.name}** = {evidence.value} ({step.marks} marks). {rubric}"
            )
        teacher.extend(
            (
                "",
                "Verification is local. Historical structure review and teacher difficulty signoff are pending.",
                "",
            )
        )
        records.append(record)
    attacks = counterfactuals()
    if folder:
        save_markdown(folder / "student.md", student)
        save_markdown(folder / "teacher.md", teacher)
    return {
        "development_prototypes": len(records),
        "verified_vector_cases": sum(bool(r["editions"]) for r in records),
        "verified_vector_editions": sum(len(r["editions"]) for r in records),
        "elapsed_s": round(perf_counter() - started, 3),
        "paid_calls": 0,
        "cases": records,
        "counterfactuals": attacks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--metrics", type=Path)
    args = parser.parse_args()
    result = verify(args.export)
    if args.metrics:
        args.metrics.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "cases"},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

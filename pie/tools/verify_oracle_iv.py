"""Test Examiner PDFs after altering only student-visible information."""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from sympy import Rational

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vce_pie.oracle.examiner_author import Condition, Edition
from vce_pie.oracle.examiner_items import A1, C1, C4, H1, H2, V1, V2, V3, V4
from vce_pie.oracle.examiner_pdf import publish
from vce_pie.oracle.examiner_verify import equivalent, solve_pdf
from vce_pie.oracle.modelling import Unresolved


def altered(question, old, new):
    conditions = question.model.conditions
    found = tuple(
        replace(c, statement=c.statement.replace(old, new)) for c in conditions
    )
    if found == conditions:
        raise AssertionError(f"No visible condition contained {old}")
    return replace(question, model=replace(question.model, conditions=found))


def as_pdf(question, path, axes_only=False):
    edition = Edition(
        "Visible-material validation",
        0,
        15,
        (),
        (("Research validation", (question,)),),
    )
    publish(edition, path, axes_only=axes_only)
    return solve_pdf(path)[0]


def check(out=None):
    began = perf_counter()
    records = []
    with TemporaryDirectory(prefix="athena-examiner-verified-") as tmp:
        dest = Path(tmp) / "mutation.pdf"

        def valid(label, q, parts):
            _, rows, _ = as_pdf(q, dest)
            for index, value in parts.items():
                if not equivalent(rows[index][0], value):
                    raise AssertionError(
                        f"{label}: expected {value}, observed {rows[index][0]}"
                    )
            records.append(
                {
                    "case": label,
                    "status": "VERIFIED",
                    "answers": {str(i + 1): str(rows[i][0]) for i in parts},
                }
            )

        def invalid(label, q, axes=False):
            try:
                as_pdf(q, dest, axes_only=axes)
            except Unresolved as exc:
                records.append({"case": label, "status": "REFUSED", "reason": str(exc)})
            else:
                raise AssertionError(f"{label}: the underdetermined copy was accepted")

        valid(
            "initial storage changes",
            altered(V1, "= 7 kilowatt-hours", "= 9 kilowatt-hours"),
            {0: 17, 2: 21},
        )
        valid(
            "compatible units are converted",
            altered(V1, "7 kilowatt-hours", "7000 watt-hours"),
            {0: 15, 2: 19},
        )
        invalid(
            "incompatible units are rejected",
            altered(V1, "7 kilowatt-hours", "7 grams"),
        )
        valid(
            "sample count changes",
            altered(H2, "uses 4", "uses 5"),
            {2: 1 - Rational(7, 8) ** 5, 3: Rational(5, 8)},
        )
        a = replace(
            A1,
            assessment=replace(
                A1.assessment,
                options=(),
                key=None,
                parts=(
                    replace(
                        A1.assessment.parts[0],
                        text=A1.assessment.parts[0].text.replace("outdoor", "indoor"),
                    ),
                ),
            ),
        )
        valid("conditioning group changes", a, {0: Rational(1, 5)})
        valid(
            "resource limit changes",
            altered(C1, "26 metres", "24 metres"),
            {1: 6, 2: 72, 3: ()},
        )
        valid("time boundary changes", altered(C4, "t ≤ 6", "t ≤ 5"), {2: (0, 3)})
        invalid(
            "a contradiction in written and graphical meanings",
            altered(
                V1,
                "shows the rate of change of E with respect to t",
                "shows E as a function of t",
            ),
        )
        invalid(
            "written measurement contradicts the visible formula",
            replace(
                H1,
                model=replace(
                    H1.model,
                    conditions=H1.model.conditions
                    + (Condition("At x = 2, f = 9.", "measurement counterfactual"),),
                ),
            ),
        )
        for i, q in enumerate((V1, V2, V3, V4), 1):
            invalid(f"figure {i}: curve removed, axes and ticks retained", q, True)
        varied = replace(
            V3.model.figure,
            y_ticks=(-3, -2, -1, 0, 1, 2),
            traces=(((0, -2), (2, 0), (4, 0), (6, -2)),),
        )
        modified = replace(
            V3,
            model=replace(V3.model, figure=varied),
            assessment=replace(
                V3.assessment,
                parts=V3.assessment.parts[:1],
                teacher=V3.assessment.teacher[:1],
            ),
        )
        valid("same prompt with changed visible curve", modified, {0: 1})
    payload = {
        "valid_changes": sum(r["status"] == "VERIFIED" for r in records),
        "rejected": sum(r["status"] == "REFUSED" for r in records),
        "tests": records,
        "seconds": round(perf_counter() - began, 3),
        "paid_calls": 0,
    }
    if out:
        out.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.metrics), indent=2))


if __name__ == "__main__":
    main()

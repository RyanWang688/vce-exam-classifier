"""Export challenge preflight and misconception witnesses without reading protected sources."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vce_pie.oracle.challenge import MISCONCEPTIONS, audit, options
from vce_pie.oracle.modelling_examples import PROTOTYPES
from vce_pie.oracle.vector import render_graph, render_table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path)
    parser.add_argument("--choices", type=Path)
    args = parser.parse_args()
    started = perf_counter()
    result = audit()
    notes = ["# ORACLE III · choice design witnesses", ""]
    for code in MISCONCEPTIONS:
        p = PROTOTYPES[int(code[1:]) - 1]
        picture = render_graph(p.graph) if p.graph else render_table(p.table)
        right, wrong = options(code, p.student(), picture)
        if right not in p.answer:
            raise AssertionError(
                "The choice key differs from the analytical reference."
            )
        notes.extend(
            (
                f"## {code}",
                "",
                f"Correct choice value: {right}.",
                "",
                *(f"- {value}. {reason}." for reason, value in wrong),
                "",
            )
        )
    result["verified_choice_sets"] = len(MISCONCEPTIONS)
    result["distinct_executed_distractors"] = sum(
        len(items[1]) for items in MISCONCEPTIONS.values()
    )
    result["elapsed_s"] = round(perf_counter() - started, 3)
    result["paid_calls"] = 0
    raw = json.dumps(result, indent=2) + "\n"
    if args.metrics:
        args.metrics.write_text(raw, encoding="utf-8", newline="\n")
    if args.choices:
        args.choices.write_text("\n".join(notes), encoding="utf-8", newline="\n")
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "development_cases"}, indent=2
        )
    )


if __name__ == "__main__":
    main()

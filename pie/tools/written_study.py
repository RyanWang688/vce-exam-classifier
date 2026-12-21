"""Local author workflow. The benchmark and formal ten are not inputs."""

import argparse
import json
from itertools import product
from pathlib import Path
from time import perf_counter, process_time

from vce_pie.oracle.architect_books import save
from vce_pie.oracle.assessment_author import rules_for_author
from vce_pie.oracle.evidence_policy import demonstrations, derive
from vce_pie.oracle.written_exam import written_exam


def experiment():
    results = []
    for answer, decision in product((0, 1), repeat=2):
        model = derive(answer, decision)
        examples = demonstrations(answer, decision)
        held = [x for x in range(64) if x not in dict(examples)]

        def reference(x, answer=answer, decision=decision):
            # Independent truth specification of the four reviewed classroom policies.
            return (
                int(bool(x & 1) and (answer or bool(x & 6))),
                int(bool(x & 6)),
                int(bool(x & 8) and (decision or bool(x & 16))),
                int(bool(x & 16)),
            )

        def nearest(x, examples=examples):
            return tuple(
                min(
                    ((x ^ y).bit_count(), y, labels[i])
                    for y, labels in examples
                    if labels[i] is not None
                )[2]
                for i in range(4)
            )

        def simple(x):
            return tuple(int(bool(x & mask)) for mask in (1, 6, 8, 16))

        results.append(
            {
                "settings": [answer, decision],
                "rows": model.rules,
                "held": len(held),
                "disagreements": {
                    name: [x for x in held if fn(x) != reference(x)]
                    for name, fn in [
                        ("induced", model.award),
                        ("nearest", nearest),
                        ("independent", simple),
                        (
                            "explicit_policy",
                            lambda x, a=answer, d=decision: (
                                bool(x & 1) and (a or bool(x & 6)),
                                bool(x & 6),
                                bool(x & 8) and (d or bool(x & 16)),
                                bool(x & 16),
                            ),
                        ),
                    ]
                },
            }
        )
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    start, cpu = perf_counter(), process_time()
    rules = rules_for_author()
    policy = experiment()
    trace = {"policies": policy, "papers": {}}
    seen = set()
    for name, seed, a, d in [("rates", 7, 1, 0), ("proportions", 16, 0, 1)]:
        books, plan = written_exam(rules, seed, name, a, d)
        stems = set(plan["stems"].values())
        if seen & stems or len(stems) != len(plan["pages"]):
            raise ValueError("repeated stem in study")
        seen.update(stems)
        plan["seed"] = seed
        save(args.output / name, books)
        trace["papers"][name] = plan
        print(name, plan["pages"], plan["claim"])
    trace.update(seconds=perf_counter() - start, cpu=process_time() - cpu)
    with (args.output / "study.json").open("x") as f:
        json.dump(trace, f, indent=2)
    print(
        {
            k: sum(len(x["disagreements"][k]) for x in policy)
            for k in policy[0]["disagreements"]
        },
        trace["seconds"],
        trace["cpu"],
    )


if __name__ == "__main__":
    main()

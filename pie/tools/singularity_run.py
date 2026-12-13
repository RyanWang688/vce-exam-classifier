"""Local authoring only. No retrieval during independent evaluation."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from itertools import product
from pathlib import Path
from time import perf_counter, process_time

from vce_pie.oracle.architect_books import save
from vce_pie.oracle.exam_learning import VERSION, authorised
from vce_pie.oracle.logos import learn
from vce_pie.oracle.singularity import acquire_operation, primitives
from vce_pie.oracle.singularity_book import Budget, build, designs
from vce_pie.oracle.singularity_tasks import ledger, step


def trial(rules):
    rows = []
    for d in (3, 4, 5):
        for i in range(d + 1):
            row = {"powers": [i, d - i]}
            for mode, width, repair in (
                ("one", 1, False),
                ("periodic", 3, False),
                ("extended", 3, True),
            ):
                answer = primitives(rules, i, d - i, 1, width, repair)
                row[mode] = str(answer[2]) if answer else None
            rows.append(row)
    ops = [acquire_operation(f) for f in (rules.combine, step)]
    # External Cartesian grid disjoint from both the basis and validation sets.
    grid = list(product((-4, -1, 2, 5), repeat=4))
    comparisons = [
        [sum(op(*x) == fn(*x) for x in grid) for fn in (rules.combine, step)]
        for op in ops
    ]
    ledgers = []
    for seed in range(12):
        try:
            ledgers.append([seed, ledger(seed)[1]])
        except ValueError as e:
            ledgers.append([seed, str(e)])
    plans = []
    for m in range(20, 41):
        for allow in (False, True):
            b = Budget(m, 2, 17, allow)
            pool = designs(b)
            plans.append([asdict(b), pool[0] if pool else None])
    return {
        "programs": rows,
        "weights": [list(map(str, op.weights)) for op in ops],
        "grid": comparisons,
        "ledger": ledgers,
        "budgets": plans,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--marks", type=int, default=40)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--visuals", type=int, choices=(1, 2), default=2)
    parser.add_argument(
        "--focus", choices=("calculus", "balanced", "probability"), default="balanced"
    )
    parser.add_argument("--no-frame", action="store_true")
    parser.add_argument("--study", action="store_true")
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    start, cpu = perf_counter(), process_time()
    votes, stats = learn(authorised())
    if len(votes) != 1 or stats["ink_accepted"] < 2:
        raise ValueError("unconfirmed law")
    rules = next(iter(votes)).audit()
    if args.study:
        budgets = {
            "balanced": Budget(),
            "calculus": Budget(36, 2, 6, False, "calculus"),
        }
    else:
        budgets = {
            "assessment": Budget(
                args.marks, args.visuals, args.seed, not args.no_frame, args.focus
            )
        }
    args.out.mkdir(parents=True, exist_ok=False)
    result = {"version": VERSION, "stats": stats, "editions": {}}
    for name, budget in budgets.items():
        try:
            books, trace = build(budget, rules)
        except ValueError as e:
            with (args.out / "abstain.json").open("x") as f:
                json.dump([asdict(budget), str(e)], f)
            raise
        save(args.out / name, books)
        result["editions"][name] = trace
        print(name, trace["provenance"])
    if args.study:
        study = trial(rules)
        result["study"] = study
        print(
            Counter(
                k
                for r in study["programs"]
                for k in ("one", "periodic", "extended")
                if r[k]
            ),
            study["grid"],
        )
        print("ledger misses", [x for x, v in study["ledger"] if isinstance(v, str)])
        print(
            "plan gaps",
            [(x["marks"], x["allow_frame"]) for x, v in study["budgets"] if not v],
        )
    result["elapsed"] = perf_counter() - start
    result["cpu"] = process_time() - cpu
    print(result["elapsed"], result["cpu"])
    with (args.out / "author.json").open("x") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()

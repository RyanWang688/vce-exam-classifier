"""Generate a new local bundle or run paired development experiments without CC1."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import perf_counter, process_time

from vce_pie.oracle.architect_books import save
from vce_pie.oracle.olympus import K, choices, continuous, discrete
from vce_pie.oracle.olympus_books import crosscheck, edition, rank
from vce_pie.oracle.olympus_visible import solve


def partition(plan):
    # Canonicalise outputs by first occurrence. Permit k -> -k, ignore clause order.
    def labels(values):
        seen = {}
        return tuple(seen.setdefault(v, len(seen)) for v in values)

    _, k, obs, t, _ = plan
    return min(
        (
            K.index(sign * k),
            tuple(sorted(labels(r.values[::sign]) for r in obs)),
            labels(t.values[::sign]),
        )
        for sign in (1, -1)
    )


def evaluate():
    counts = Counter()
    rows = []
    signatures = set()
    portfolio = set()
    for seed in range(12):
        pool = list(continuous(seed))
        first = pool[0][0] if pool else None
        counts["visual"] += int(next(choices(seed), None) is not None)
        for d in (2, 3, 4):
            try:
                discrete(seed, d)
                counts[f"depth {d}"] += 1
            except ValueError as e:
                rows.append([seed, d, str(e)])
        for goal in ("value", "slope", "integral"):
            valid = [v for v in pool if v[3].tag == goal]
            counts["requests"] += 1
            counts["first feasible polynomial"] += any(v[0] == first for v in valid)
            if not valid:
                rows.append([seed, goal, "abstain"])
                continue
            a, b = [max(valid, key=lambda v: rank(v, mode)) for mode in (False, True)]
            crosscheck(b)
            counts["checked"] += 1
            counts["changed with support"] += int(a != b)
            signatures.add(partition(b))
            rows.append([seed, goal, repr(b)])
            # Online comparison under the same search budget and goal sequence.
            for candidate in sorted(valid, key=lambda v: rank(v, True), reverse=True):
                signature = partition(candidate)
                if signature not in portfolio:
                    crosscheck(candidate)
                    portfolio.add(signature)
                    rows.append([seed, goal, "portfolio", repr(candidate)])
                    break
            else:
                rows.append([seed, goal, "portfolio abstention"])
        if pool:
            raw = max(pool, key=lambda v: rank(v, True, False))
            plain = max(pool, key=lambda v: rank(v, False, False))
            counts["raw " + raw[3].tag] += 1
            counts["plain " + plain[3].tag] += 1
            counts["raw changes"] += int(raw != plain)
            a, b = [max(pool, key=lambda v: rank(v, mode)) for mode in (False, True)]
            counts["unconstrained changes"] += int(a != b)
            counts["baseline " + a[3].tag] += 1
            counts["weighted " + b[3].tag] += 1
    return dict(counts, partitions=len(signatures), portfolio=len(portfolio)), rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output", type=Path)
    ap.add_argument("--seed", type=int, default=17)
    ap.add_argument("--year", type=int, default=2027)
    ap.add_argument(
        "--goal", choices=("auto", "value", "slope", "integral"), default="auto"
    )
    ap.add_argument("--depth", type=int, choices=(2, 3), default=3)
    ap.add_argument("--experiment", action="store_true")
    args = ap.parse_args()
    start, cpu = perf_counter(), process_time()
    books, evidence = edition(args.seed, args.goal, args.year, args.depth)
    save(args.output, books)
    print("visual", solve(books["exam-2"][1]))
    with (args.output / "author.json").open("x") as f:
        json.dump({"args": vars(args), "proof": evidence}, f, default=str, indent=2)
    if args.experiment:
        summary, rows = evaluate()
        print(summary)
        with (args.output / "development.json").open("x") as f:
            json.dump([summary, rows], f, indent=2)
    print("seconds elapsed / cpu", perf_counter() - start, process_time() - cpu)


if __name__ == "__main__":
    main()

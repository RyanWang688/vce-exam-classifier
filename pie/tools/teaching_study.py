"""Reproduce the teacher builds and response design controls, only in the authorised project."""

import argparse
import json
import re
from collections import Counter
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from random import Random
from time import perf_counter, process_time

import pymupdf
import sympy as sp
from vce_pie.oracle.architect_books import save
from vce_pie.oracle.assessment_author import Budget, generate, rules_for_author
from vce_pie.oracle.contrast import cases, teach
from vce_pie.oracle.exam_learning import authorised
from vce_pie.oracle.factor_evidence import infer


def precision():
    counts = [Counter(), Counter()]
    client = authorised()
    for row in client.catalog():
        if str(row["exam"]) != "2":
            continue
        with pymupdf.open(stream=client.read(row["sha"]), filetype="pdf") as d:
            for page in d:
                t = " ".join(page.get_text().lower().split())
                for m in re.finditer(
                    r"(?:correct|rounded|accurate) to (one|two|three|four|[1-4]) decimal places?",
                    t,
                ):
                    counts[int(row["year"] > 2021)][
                        {"one": 1, "two": 2, "three": 3, "four": 4}.get(
                            m[1], int(m[1]) if m[1].isdigit() else 0
                        )
                    ] += 1
    return counts


def controls(rules, places):
    summary = {}
    for topic in ("gradient", "conditional"):
        domain, fn, _, _ = cases(topic, rules)
        inputs = list(product(domain, repeat=4))
        responses = [tuple(map(F, fn(*r))) for r in inputs]
        summary[topic] = {}
        for dp in (None, *sorted(places)):
            observed = (
                responses
                if dp is None
                else [tuple(round(z, dp) for z in r) for r in responses]
            )
            counts = Counter()
            for seed in range(24):
                try:
                    lesson = teach(inputs, responses, seed, places=dp)
                except ValueError:
                    counts["abstain"] += 1
                    continue
                first = lesson.indices[0]
                trials = [
                    i
                    for i, x in enumerate(inputs)
                    if sum(a != b for a, b in zip(inputs[first], x)) == 1
                ]
                width = len(lesson.indices) - 1
                counts[f"width{width}"] += 1

                def separated(ids, lesson=lesson, observed=observed):
                    return len(
                        {tuple(observed[i][m] for i in ids) for m in lesson.methods}
                    )

                def greedy(trials=trials, width=width, sep=separated):
                    chosen = []
                    for _ in range(width):
                        chosen.append(
                            max(
                                (i for i in trials if i not in chosen),
                                key=lambda i: sep([*chosen, i]),
                            )
                        )
                    return chosen

                for name, indices in [
                    ("search", lesson.indices[1:]),
                    ("random", Random(seed).sample(trials, width)),
                    ("greedy", greedy()),
                ]:
                    counts[name] += int(separated(indices) == len(lesson.methods))
            counts["false_equalities"] = sum(
                r[0] != r[j] and z[0] == z[j]
                for r, z in zip(responses, observed)
                for j in range(1, 6)
            )
            summary[topic][str(dp)] = counts
    return summary


def models():
    # All methods receive the same finite grid. This measures representation, not extrapolation.
    domain = list(product(range(-2, 3), repeat=2))
    tasks = [
        lambda u, v, a, b: u * b + v * a,
        lambda u, v, a, b: u * b + v * a + a * b,
        lambda u, v, a, b: u * b + v * a + a * b + a * a * b,
        lambda u, v, a, b: abs(u - a) + abs(v - b),
        lambda u, v, a, b: int((u, v) == (a, b)),
    ]
    features = sp.Matrix(
        [[u * v, u * b, v * a, a * b] for (u, a), (v, b) in product(domain, repeat=2)]
    )
    res = []
    for fn in tasks:
        target = [[fn(u, v, a, b) for v, b in domain] for u, a in domain]
        matrix = sp.Matrix(target)
        y = sp.Matrix([x for line in target for x in line])
        coeff = (features.T * features).inv() * features.T * y
        try:
            z = infer(target)
            if any(
                z.predict(i, j) != matrix[i, j] for i, j in product(range(25), repeat=2)
            ):
                raise ArithmeticError("incorrect finite extension")
            rank = len(z.rows)
        except ValueError:
            rank = None
        res.append([features * coeff == y, matrix.rank(), rank])
    return res


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    start, cpu = perf_counter(), process_time()
    rules = rules_for_author()
    info = {}
    for name, marks, seed in (("gradient", 40, 10), ("conditional", 30, 11)):
        books, trace = generate(Budget(marks, 2, seed, False), name, rules)
        save(args.out / name, books)
        info[name] = trace
        print(trace["provenance"])
    counts = precision()
    info["precision"] = counts
    info["controls"] = controls(rules, counts[0])
    info["models"] = models()
    info["elapsed"] = perf_counter() - start
    info["cpu"] = process_time() - cpu
    with (args.out / "author.json").open("x") as f:
        json.dump(info, f, indent=2)
    print(counts, info["models"], info["elapsed"], info["cpu"])
    print(info["controls"])


if __name__ == "__main__":
    main()

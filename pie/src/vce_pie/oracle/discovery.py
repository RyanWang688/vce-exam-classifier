"""Finite relational synthesis. The search kernel knows no sampling laws."""

from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from itertools import combinations, combinations_with_replacement
from math import factorial, perm, prod
from random import Random


@dataclass(frozen=True)
class Space:
    worlds: tuple
    labels: tuple
    values: tuple
    denominator: int


@lru_cache(maxsize=12)
def draws(n, k, replace):
    if n not in range(7, 16) or k not in (2, 3) or type(replace) is not bool:
        raise ValueError("Outside finite model")
    worlds = tuple((i, j, n - i - j) for i in range(1, n) for j in range(1, n - i))
    weights = []
    outcomes = []
    for seq in combinations_with_replacement((1, 2, 3), k):
        counts = [seq.count(i) for i in (1, 2, 3)]
        mult = factorial(k) // prod(factorial(c) for c in counts)
        weights.append(
            [
                mult
                * prod(
                    (v**c if replace else perm(v, c))
                    for v, c in zip(w, counts, strict=True)
                )
                for w in worlds
            ]
        )
        outcomes.append((sum(seq), prod(seq), max(seq) - min(seq)))
    den = n**k if replace else perm(n, k)
    if any(sum(col) != den for col in zip(*weights, strict=True)):
        raise ArithmeticError("Missing mass")
    labels = []
    columns = []
    for index, name in enumerate(("S", "P", "R")):
        for v in sorted({o[index] for o in outcomes}):
            labels.append(f"{name} = {v}")
            columns.append(
                tuple(
                    sum(
                        w[i]
                        for w, o in zip(weights, outcomes, strict=True)
                        if o[index] == v
                    )
                    for i in range(len(worlds))
                )
            )
    return Space(worlds, tuple(labels), tuple(columns), den)


def partitions(s):
    result = []
    for col in s.values:
        classes = {}
        for i, v in enumerate(col):
            classes[v] = classes.get(v, 0) | (1 << i)
        result.append(tuple(classes[v] for v in col))
    return result


def members(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def affine(s, facts, target):
    """Can one linear identity over the whole domain bypass model inversion?"""
    basis = {}
    for j in (*facts, target):
        vector = [v - s.values[j][0] for v in s.values[j]]
        for pivot, row in basis.items():
            if vector[pivot]:
                vector = [
                    x * row[pivot] - y * vector[pivot]
                    for x, y in zip(vector, row, strict=True)
                ]
        if any(vector):
            basis[next(i for i, v in enumerate(vector) if v)] = vector
    return not any(vector)


def discover(s, seed, goal=None, require_contrast=True, avoid_affine=False):
    """Intersect equality classes. Every fact must remove a target counterexample."""
    rng = Random(seed)
    blocks = partitions(s)
    order = list(range(len(blocks)))
    rng.shuffle(order)
    worlds = list(range(len(s.worlds)))
    rng.shuffle(worlds)
    den = s.denominator
    for i in worlds:
        active = [j for j in order if 0 < s.values[j][i] < den]

        def determines(mask, j, i=i):
            return not mask & ~blocks[j][i]

        for a, b in combinations(active, 2):
            left, right = blocks[a][i], blocks[b][i]
            both = left & right
            if not 2 <= both.bit_count() <= 4 or both in (left, right):
                continue
            for t in active:
                if goal and not s.labels[t].startswith(goal + " "):
                    continue
                if (
                    not determines(both, t)
                    or determines(left, t)
                    or determines(right, t)
                ):
                    continue
                if require_contrast and any(
                    s.values[t][i] in (s.values[j][i], den - s.values[j][i])
                    for j in (a, b)
                ):
                    continue
                if avoid_affine and affine(s, (a, b), t):
                    continue
                for extra in active:
                    third = blocks[extra][i]
                    final = both & third
                    if final.bit_count() != 1:
                        continue
                    for u in active:
                        if any(
                            determines(mask, u)
                            for mask in (both, left & third, right & third)
                        ):
                            continue
                        if require_contrast and any(
                            s.values[u][i] in (s.values[j][i], den - s.values[j][i])
                            for j in (a, b, extra, t)
                        ):
                            continue
                        if avoid_affine and affine(s, (a, b, extra, t), u):
                            continue
                        return {
                            "facts": (a, b),
                            "target": t,
                            "update": extra,
                            "last": u,
                            "world": i,
                            "initial": tuple(members(both)),
                            "answer": tuple(
                                str(Fraction(s.values[j][i], den)) for j in (t, u)
                            ),
                        }
    raise ValueError("No irreducible plan")


def audit(s, q):
    """Direct set scan, including every one-fact intervention."""
    i = q["world"]
    a, b = q["facts"]
    e = q["update"]

    def possible(facts, target):
        return {
            s.values[target][j]
            for j in range(len(s.worlds))
            if all(s.values[f][j] == s.values[f][i] for f in facts)
        }

    return [
        [len(possible(facts[:j] + facts[j + 1 :], t)) for j in range(len(facts))]
        for facts, t in (((a, b), q["target"]), ((a, b, e), q["last"]))
    ]

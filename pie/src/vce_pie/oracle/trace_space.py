"""Exact inverse inference of counted outcomes. No catalogue of misconceptions.
Assumes the writer counts each ordered label string either once or not at all.
"""

from fractions import Fraction
from itertools import product
from math import prod


def weights(counts, k, replace):
    if (
        len(counts) != 3
        or any(type(v) is not int or v < 1 for v in counts)
        or not 7 <= sum(counts) <= 15
        or k not in (2, 3)
        or type(replace) is not bool
    ):
        raise ValueError("Outside model")

    def weight(word):
        factors = []
        available = list(counts)
        for v in word:
            factors.append(available[v - 1])
            if not replace:
                available[v - 1] -= 1
        return prod(factors)

    return {"".join(map(str, w)): weight(w) for w in product((1, 2, 3), repeat=k)}


def infer(counts, k, replace, answer, working=()):
    """working contains explicit (word, included) observations, never a key."""
    mass = weights(counts, k, replace)
    observed = {}
    for word, included in working:
        if word not in mass or type(included) is not bool or not mass[word]:
            raise ValueError("Invalid trace")
        if word in observed and observed[word] != included:
            return {"state": "conflict", "candidates": 0}
        observed[word] = included
    remaining = Fraction(answer) * sum(mass.values()) - sum(
        mass[w] for w in observed if observed[w]
    )
    if remaining.denominator != 1 or remaining < 0 or remaining > sum(mass.values()):
        return {"state": "outside", "candidates": 0}
    goal = int(remaining)
    free = {w: v for w, v in mass.items() if w not in observed and v > 0}
    # Coefficient of x^goal in the product of (1+x^weight).
    ways = [1] + [0] * goal
    for v in free.values():
        for j in range(goal, v - 1, -1):
            ways[j] += ways[j - v]
    total = ways[-1]
    if not total:
        return {"state": "outside", "candidates": 0}

    def split(v):
        # Divide once by (1+x^v) to count interpretations excluding this word.
        excluded = sum((-1) ** j * ways[goal - j * v] for j in range(goal // v + 1))
        return (excluded, total - excluded)

    choices = {w: split(v) for w, v in free.items()}
    result = {
        "state": "compatible",
        "candidates": total,
        "unobservable": [w for w, v in mass.items() if not v],
    }
    if total > 1:
        word = min(choices, key=lambda w: max(choices[w]))
        result.update(
            ask=word, split=choices[word], first=max(next(iter(choices.values())))
        )
    return result


def orbit(k, events):
    """Quotient event predicates by all single-label permutations and fact order."""
    from itertools import permutations

    if len(events) != 5:
        raise ValueError(
            "Expected two initial events, a goal, a disclosure and a later goal"
        )

    def codes(mapping):
        masks = []
        for event in events:
            op, number = event.split(" = ")
            mask = 0
            for index, word in enumerate(product(mapping, repeat=k)):
                value = {"S": sum(word), "P": prod(word), "R": max(word) - min(word)}[
                    op
                ]
                if value == int(number):
                    mask |= 1 << index
            masks.append(mask)
        return (*sorted(masks[:2]), *masks[2:])

    return min(codes(p) for p in permutations((1, 2, 3)))


def subtotal(counts, k, replace, answer, branch, reported=None):
    """Condition the exact event space on a written first-label subtotal."""
    if branch not in ("1", "2", "3"):
        raise ValueError("First label must be 1, 2 or 3")
    mass = weights(counts, k, replace)
    total = Fraction(answer) * sum(mass.values())
    if total.denominator != 1 or total < 0 or total > sum(mass.values()):
        return {}
    goal = int(total)

    def coefficients(inside):
        ways = [1] + [0] * goal
        for word, v in mass.items():
            if v and (word[0] == branch) == inside:
                for j in range(goal, v - 1, -1):
                    ways[j] += ways[j - v]
        return ways

    left, right = coefficients(True), coefficients(False)
    cases = {j: a * right[goal - j] for j, a in enumerate(left) if a * right[goal - j]}
    if reported is not None:
        return cases.get(reported, 0)
    return cases

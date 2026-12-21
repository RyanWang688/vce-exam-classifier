"""Learn finite policies from annotated examples, never from free-text student scripts."""

from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations, product
from random import Random

from .virtuoso import Question, frac, p

ANSWER, WORK, OTHER, DECISION, WHY, LABEL = BITS = (1, 2, 4, 8, 16, 32)


def clauses():
    terms = [sum(t) for n in (1, 2) for t in combinations(BITS, n)]
    for a in terms:
        yield (a,)
    for a, b in combinations(terms, 2):
        if a & b not in (a, b):
            yield a, b


def fires(rule, case):
    return int(any(case & term == term for term in rule))


@dataclass(frozen=True)
class Policy:
    rules: tuple

    def award(self, mask):
        if type(mask) is not int or not 0 <= mask < 64:
            raise ValueError("invalid annotations")
        return tuple(fires(rule, mask) for rule in self.rules)


def infer(examples):
    """Infer minimal sufficient evidence sets for four independent rubric rows."""
    if not examples or len(examples) > 64:
        raise ValueError("demonstration budget")
    opts = list(clauses())
    for mask, scores in examples:
        if (
            type(mask) is not int
            or mask not in range(64)
            or len(scores) != 4
            or any(
                x is not None and (type(x) is not int or x not in (0, 1))
                for x in scores
            )
        ):
            raise ValueError("invalid demonstration")
    result = []
    for col in range(4):
        valid = [
            r
            for r in opts
            if all(y[col] is None or fires(r, x) == y[col] for x, y in examples)
        ]
        # Swapping calculation evidence cannot by itself support a verbal verdict.
        if col == 2:
            valid = [
                rule
                for rule in valid
                if all(
                    fires(rule, x) == fires(rule, x & (DECISION | WHY))
                    for x in range(64)
                )
            ]
        if not valid:
            raise ValueError("conflicting or unrepresentable examples")
        if len(valid) > 1:
            splits = [(sum(fires(r, x) for r in valid), x) for x in range(64)]
            _, probe = min(
                splits,
                key=lambda item: (
                    abs(2 * item[0] - len(valid)),
                    item[1].bit_count(),
                    item[1],
                ),
            )
            raise ValueError(f"ambiguous row {col + 1}: request evidence mask {probe}")
        result.append(valid[0])
    model = Policy(tuple(result))
    for x in range(64):
        swap = (x & ~6) | ((x & WORK) << 1) | ((x & OTHER) >> 1)
        if model.award(x) != model.award(swap) or model.award(x) != model.award(
            x ^ LABEL
        ):
            raise ValueError("unfair rubric")
    if any(model.award(LABEL)) or model.award(31) != (1, 1, 1, 1):
        raise ValueError("invalid rubric")
    return model


def demonstrations(answer, decision):
    # Author calibration examples. Order: accuracy, working, conclusion, reasoning.
    # Two teacher decisions only. A blank is unknown, never a negative example.
    return [
        (0, (0, 0, 0, 0)),
        (32, (0, 0, 0, 0)),
        (1, (answer, 0, 0, 0)),
        (2, (0, 1, 0, 0)),
        (4, (0, 1, 0, 0)),
        (3, (1, 1, 0, 0)),
        (5, (1, 1, 0, 0)),
        (8, (0, 0, decision, 0)),
        (16, (0, 0, 0, 1)),
        (24, (0, 0, 1, 1)),
        (62, (0, 1, 1, 1)),
        (55, (1, 1, 0, 1)),
        (47, (1, 1, None, 0)),
        (57, (None, 0, 1, 1)),
        (29, (1, 1, 1, 1)),
        (31, (1, 1, 1, 1)),
        (23, (1, 1, 0, 1)),
    ]


def derive(answer, decision):
    model = infer(demonstrations(answer, decision))
    # Reject any novel clause not covered by the reviewed English renderer.
    if (
        model.rules[0] not in ((1,), (3, 5))
        or model.rules[1] != (2, 4)
        or model.rules[2] not in ((8,), (24,))
        or model.rules[3] != (16,)
    ):
        raise ValueError("unrenderable policy")
    return model


def contrast(seed, domain, policy):
    if domain not in ("rates", "proportions"):
        raise ValueError("unsupported transfer")
    trials = []
    for a, b, n, m in product(range(1, 9), range(1, 9), range(1, 6), range(1, 6)):
        scale = 1 if domain == "rates" else 10
        simple = F(a + b, 2 * scale)
        actual = F(n * a + m * b, (n + m) * scale)
        if actual != simple and actual.denominator <= 10:
            trials.append((a, b, n, m, simple, actual))
    a, b, n, m, simple, actual = Random(seed).choice(trials)
    if domain == "rates":
        first = "one minute" if n == 1 else f"${n}$ minutes"
        second = "one minute" if m == 1 else f"${m}$ minutes"
        start = f"A pump delivers water at ${a}$ litres per minute for {first}, then at ${b}$ litres per minute for the same length of time."
        change = f"Only the second stage changes. It now lasts {second}."
        noun = "mean flow rate over the entire operation"
        unit = " litres per minute"
        work = f"Divide total volume by total time, $({a} times {n}+{b} times {m})/({n}+{m})$."
        reason = "The longer stage has greater weight because the volume depends on the time at each rate."
    else:
        start = f"Two classes each have ${10 * n}$ students. In the first class {10 * a}% travel by bus, compared with {10 * b}% in the second class."
        change = f"In another year only the size of the second class changes, to ${10 * m}$ students. The percentages stay the same."
        noun = "probability that a student chosen uniformly from both classes travels by bus"
        unit = ""
        work = f"Use the combined counts, $({a * n}+{b * m})/{10 * (n + m)}$."
        reason = "A uniform choice of student gives the larger class a greater weight."
    lone = policy.award(ANSWER)[0]
    bare = policy.award(DECISION)[2]
    ask = "Calculate" if lone else "Show the calculation for"
    claim = (
        "State whether this rule still works and justify your conclusion."
        if bare
        else "Give a mathematical argument establishing whether this rule still works."
    )
    diff = "higher" if actual > simple else "lower"
    note = (
        (
            "In b, a correct number alone earns the accuracy mark."
            if lone
            else "In b, the accuracy mark requires a valid method as well as the number."
        )
        + " "
        + (
            "A clear verdict can earn one mark independently."
            if bare
            else "Award the verdict mark only with supporting reasoning."
        )
        + " Accept an equivalent weighted calculation. A name or letter alone is not a verdict."
    )
    q = Question(
        start,
        [
            p(f"Find the {noun}.", f"${frac(simple)}${unit}."),
            p(f"{change} {ask} the new {noun}.", work, f"${frac(actual)}${unit}."),
            p(
                f"A student averages the two original values without using weights. This worked in part a. {claim}",
                f"No. The new value is {diff} than ${frac(simple)}$.",
                reason,
            ),
        ],
        note=note,
    )
    return q, {
        "inputs": [a, b, n, m],
        "answers": [str(simple), str(actual)],
        "policy": policy.rules,
    }

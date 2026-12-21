"""Recover a Bernoulli model from adjacent masses, then redesign the retry rule."""

from fractions import Fraction as F
from random import Random

from .applications import Diagram, assemble
from .examiner_mechanisms import query


def retries(form, topic, seed, parts, marks, figure, parameter=None):
    short = form == "E1"
    if (
        parts not in ((2, 3) if short else (4, 5, 6))
        or not 2 * parts <= marks <= 3 * parts
    ):
        raise ValueError("Use 2-3 marks per part and the appropriate number of parts.")
    rng = Random(seed)
    n = (
        parameter
        if parameter is not None
        else rng.choice([3, 4] if short else [4, 5, 6])
    )
    if not 3 <= n <= 8:
        raise ValueError("Use 3-8 messages.")
    scale = rng.choice([1, 2, 3])
    p = F(1, scale + 1)
    misses = (1 - p) ** n
    one = n * p * (1 - p) ** (n - 1)
    conditional = one / (1 - misses)
    context = (
        f"A batch contains {n} messages. Each transmission succeeds independently with probability p, where 0 < p < 1. "
        "Let X count the messages delivered on their first attempt. "
        + (
            "The bars show the first two probabilities on a common relative scale."
            if figure
            else f"The ratio P(X = 0) : P(X = 1) is {scale} : {n}."
        )
    )
    mechanism = query(
        "Exam 1" if short else "Exam 2 / B", "binomial", "sample", figure
    )[0]
    pool = {}

    def node(op, prompt, value, method, alt, *uses):
        pool[op] = (op, prompt, str(value), method, alt, uses)

    node(
        "weight",
        "Determine p.",
        p,
        [
            f"Use the mass ratio {n}/{scale}",
            "Set it equal to np/(1-p)",
            "Solve inside (0,1)",
        ],
        "Cancel the common factors of the two binomial masses.",
    )
    node(
        "expectation",
        "Find the expected value of X.",
        n * p,
        ["Identify independent Bernoulli trials", "Use np", "Evaluate in messages"],
        "Add the expectations of the individual indicators.",
        "weight",
    )
    node(
        "condition",
        "Given X is positive, find the probability that X is exactly one.",
        conditional,
        [
            f"The single-success mass is {one}",
            f"Exclude zero mass {misses}",
            "Divide the masses",
        ],
        "Normalise the positive terms of the binomial expansion.",
        "weight",
    )
    node(
        "tail",
        "Find the probability of at least one first-attempt success.",
        1 - misses,
        [
            "Identify the complement",
            "Use independence",
            "Subtract the zero mass from one",
        ],
        "Sum the nonzero terms of the binomial expansion.",
        "weight",
    )
    order = ["weight"]
    if short:
        if parts == 3:
            order += ["tail"]
        order += ["condition" if topic == "conditional" else "expectation"]
    else:
        order += [
            op
            for op in mechanism.chain
            if op == "expectation" or op == "condition" and parts >= 5
        ]
        q = 1 - (1 - p) ** 2
        node(
            "sample",
            "A new policy retries each failed message once. What is the expected number delivered per batch?",
            n * q,
            [
                "A message is lost only after two failures",
                f"Delivery probability is {q}",
                "Multiply by the batch size",
            ],
            "Add the expected recoveries to the previous expectation.",
            "expectation",
        )
        order += ["sample"]
        if parts == 6:
            node(
                "joint",
                "Under this policy, find the probability every message is delivered.",
                q**n,
                [
                    "Use the revised delivery probability",
                    "Use independent messages",
                    "Raise to the batch size",
                ],
                "Take the zero-loss mass in the revised model.",
                "sample",
            )
            order += ["joint"]
        confidence = rng.choice([F(9, 10), F(19, 20)])
        m = 2
        while (1 - (1 - p) ** m) ** n < confidence:
            m += 1
        node(
            "compare",
            f"Instead allow at most m attempts per message, stopping after success. Find the smallest m giving probability at least {confidence} that every message is delivered. Justify minimality.",
            m,
            [
                f"Per-message failure is ({1 - p})^m",
                f"Require the {n}th power of the delivery probability to meet the target",
                f"Compare m = {m - 1} and {m} and use monotonicity",
            ],
            "Take the positive nth root of the target and solve using logarithms.",
            "joint" if parts == 6 else "sample",
        )
        order += ["compare"]
    chart = Diagram("masses", scale, n) if figure else None
    return assemble(
        "short-retry" if short else "retry",
        context,
        [pool[k] for k in order],
        parts,
        marks,
        chart,
        (mechanism.code,),
    )

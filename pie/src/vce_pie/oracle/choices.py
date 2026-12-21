"""One-step decisions. Choice values carry their generating error, including endpoint errors."""

from dataclasses import dataclass
from fractions import Fraction as F
from random import Random

from .examiner_mechanisms import query

TOPICS = [
    "range",
    "parameter",
    "derivative",
    "graph",
    "probability",
    "logic",
    "domain",
    "optimisation",
    "binomial",
    "periodic",
]


@dataclass(frozen=True)
class Choice:
    stem: str
    options: tuple
    reasons: tuple
    key: int
    evidence: str
    scale: int | None
    channel: str


def choice(topic, seed, figure=False, parameter=None):
    rng = Random(seed)
    a = rng.randint(3, 8) if parameter is None else parameter
    b = rng.randint(2, 5)
    if not 3 <= a <= 8 or topic not in TOPICS:
        raise ValueError("Choose a scale from 3 to 8 and a supported topic")
    family = {
        "parameter": "polynomial",
        "optimisation": "optimisation",
        "periodic": "periodic",
        "binomial": "binomial",
    }.get(topic)
    rules = query("Exam 2 / A", family, "domain", figure) if family else ()
    x = "a" if figure and topic != "graph" else str(a)
    if topic in ("parameter", "domain", "range"):
        if topic == "parameter":
            if "threshold" not in rules[0].chain:
                raise ValueError("No strict boundary mechanism")
            stem = f"For which k is (x - {b})^2 + k - {x} strictly positive for every real x?"
            edge, closed = a, False
            proof = f"At x = {b} the minimum is k - {a}. Exclude equality."
        elif topic == "domain":
            stem = f"What is the real domain of f(x) = 1/sqrt(x - {x})?"
            edge, closed = a, False
            proof = "The radicand must be positive because the root divides 1."
        else:
            stem = f"Find the range of f(x) = (x + {b})^2 - {x} on the real line."
            edge, closed = -a, True
            proof = "The square attains zero at the vertex and has no upper bound."
        t = "k" if topic == "parameter" else "x" if topic == "domain" else "y"
        op, alt = (">=", ">") if closed else (">", ">=")
        opts = [
            f"{t} {o} {v}"
            for o, v in [
                (op, edge),
                (alt, edge),
                (op, -edge),
                (op.replace(">", "<"), edge),
                (alt, -edge),
            ]
        ]
        errors = [
            "endpoint inclusion",
            "sign of shift",
            "reverse order",
            "shift and endpoint",
        ]
    elif topic == "derivative":
        stem = f"Find the derivative of ({x} x + 1)^{b}."
        opts = [
            f"{c}({a}x + 1)^{n}"
            for c, n in [(a * b, b - 1), (b, b - 1), (a, b), (a * b, b), (1, b - 1)]
        ]
        proof = f"Multiply the outer factor {b} by the inner slope {a} and reduce the exponent."
        errors = [
            "omit inner slope",
            "differentiate inner only",
            "keep power",
            "drop both factors",
        ]
    elif topic == "graph":
        stem = f"Which graph shows part of y = |x - {a}| - {b}?"
        opts = [(a, -b), (-a, -b), (a, b), (-a, b), (0, -b)]
        proof = f"The minimum occurs at ({a}, {-b}) where the absolute value vanishes."
        errors = [
            "reverse horizontal shift",
            "reverse vertical shift",
            "reverse both",
            "omit horizontal shift",
        ]
    elif topic == "probability":
        stem = f"Of 30 pupils, 12 study art, {x} study both art and music and 10 study music. Find P(music | art)."
        opts = [F(a, 12), F(a, 10), F(a, 30), F(10, 30), F(a, 22 - a)]
        proof = "Restrict the sample to the 12 artists, then count the overlap."
        errors = [
            "reverse conditioning",
            "joint probability",
            "ignore condition",
            "condition on union",
        ]
        if opts[0] == opts[3]:
            opts[3] = F(20, 30)
            errors[2] = "use the unconditional complement of music"
    elif topic == "logic":
        stem = (
            f"For real x, which condition is necessary and sufficient for x^2 > {x}^2?"
        )
        opts = [f"|x| > {a}", f"x > {a}", f"|x| >= {a}", f"x < {-a}", f"|x| < {a}"]
        proof = "Both outside rays are needed and neither endpoint qualifies."
        errors = [
            "positive branch only",
            "include equality",
            "negative branch only",
            "inside interval",
        ]
    elif topic == "optimisation":
        if "compare" not in rules[0].chain:
            raise ValueError("No feasible decision mechanism")
        stem = (
            f"For integers n from 0 to 20, which n maximises 100 - (n - {x} - 0.7)^2?"
        )
        opts = [a + 1, a, F(10 * a + 7, 10), 0, 20]
        proof = (
            f"Compare squared distances 0.09 and 0.49 to the continuous vertex {a}.7."
        )
        errors = ["truncate", "continuous optimum", "minimum input", "largest input"]
    elif topic == "binomial":
        stem = f"In {x} independent trials with success probability 1/3, what is the expected number of successes?"
        opts = [F(a, 3), F(2 * a, 3), F(1, 3), F(2 * a, 9), F(1, 3**a)]
        proof = "Sum the expectations of the success indicators."
        errors = ["count failures", "single trial", "variance", "all successes"]
    else:
        stem = f"Find the least positive period of y = {b} + sin({x} x) in radians."
        opts = [f"2pi/{a}", f"pi/{a}", f"{2 * a}pi", "2pi", f"{a}pi"]
        proof = "The argument must increase by exactly two pi for one full cycle."
        errors = [
            "half cycle",
            "multiply by scale",
            "ignore scale",
            "multiply half cycle",
        ]
    if topic != "graph":
        opts = list(map(str, opts))
    if len(set(opts)) != 5:
        raise ValueError("Colliding error models")
    order = rng.sample(range(5), 5)
    scale = a if figure and topic != "graph" else None
    channel = topic if scale else "none"
    if scale and topic == "probability":
        stem = "The diagram shows pupil counts. A pupil is chosen at random. Find P(music | art)."
    elif scale and topic == "binomial":
        stem = f"A fair spinner lands uniformly by angle. In {a} independent spins, find the expected number in the shaded sector."
    elif scale and topic == "derivative":
        stem = (
            f"The graph shows the linear function g. Find the derivative of g(x)^{b}."
        )
    elif scale and topic == "periodic":
        stem = "The graph shows a sinusoidal function. Find its least positive period."
        proof = "Adjacent maxima are one cycle apart. Subtract their horizontal coordinates."
    elif scale:
        stem = "Let a be the positive zero of the graphed function. " + stem
    reasons = [proof, *errors]
    return Choice(
        stem,
        tuple(opts[i] for i in order),
        tuple(reasons[i] for i in order),
        order.index(0),
        rules[0].code if rules else "development",
        scale,
        channel,
    )

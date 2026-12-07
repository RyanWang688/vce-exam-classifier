"""Compose Examiner objectives around a newly constructed mathematical model."""

import re
from dataclasses import dataclass
from hashlib import sha256
from random import Random

import sympy as s

from .examiner_author import (
    Assessment,
    Condition,
    Intent,
    Mark,
    MathematicalModel,
    Prompt,
    Question,
)
from .examiner_mechanisms import query
from .examiner_visual import Plot
from .modelling import Unresolved

Q = s.Rational


@dataclass(frozen=True)
class Demand:
    mode: str
    family: str
    priority: str
    figure: bool
    parts: int
    marks: int
    seed: int


@dataclass(frozen=True)
class Goal:
    operation: str
    prompt: str
    result: object
    method: str
    alternative: str
    wrong: str
    weight: int
    distractors: tuple = ()


def from_text(text):
    mode = (
        "Exam 2 / B"
        if re.search(r"section\s*b|第.?二卷.*B", text, re.IGNORECASE)
        else (
            "Exam 2 / A"
            if re.search(r"section\s*a", text, re.IGNORECASE)
            else "Exam 1"
            if re.search(r"exam\s*1", text, re.IGNORECASE)
            else ""
        )
    )
    families = {
        "exponential": ("exponential", "指数"),
        "polynomial": ("polynomial", "多项式"),
        "binomial": ("binomial", "二项"),
        "periodic": ("periodic", "周期"),
    }
    family = next(
        (
            name
            for name, hints in families.items()
            if any(word in text.lower() for word in hints)
        ),
        "",
    )
    parts = re.search(r"(\d+)\s*(?:parts|subparts|个.*?小问)", text, re.IGNORECASE)
    marks = re.search(r"(\d+)\s*(?:marks?|分)", text, re.IGNORECASE)
    if not mode or not family or not parts or not marks:
        raise Unresolved(
            "The request needs a form, model family, part count and mark total."
        )
    priority = (
        "gradient"
        if re.search(r"calculus|gradient|微积分", text, re.IGNORECASE)
        else ("expectation" if family == "binomial" else "value")
    )
    figure = bool(re.search(r"graph|image|visual|图像|图表", text, re.IGNORECASE))
    seed = int.from_bytes(sha256(text.encode()).digest()[:6], "big")
    return Demand(mode, family, priority, figure, int(parts[1]), int(marks[1]), seed)


def exponential(rng, figure):
    half = rng.choice((2, 4, 6))
    base = rng.choice((64, 80, 96, 112))
    context = "A conservation laboratory measures the amount of tracer remaining in a test vessel."
    facts = (
        "t is the elapsed time in hours.",
        "M is the mass in milligrams.",
        f"The model applies for 0 ≤ t ≤ {6 * half}.",
        "The model applies for 0 < k ≤ 1.",
        f"Let M(t) = {base}e^(−kt).",
    )
    plot = None
    if figure:
        facts += ("The calibration readings for M are plotted against t.",)
        plot = Plot(
            "t (hours)",
            "M (milligrams)",
            tuple(range(0, 6 * half + 1, half)),
            tuple(range(0, base + 1, base // 8)),
            (tuple((i * half, base // (2**i)) for i in range(4)),),
            "observations",
        )
    else:
        facts += (f"At t = {half}, M = {base // 2}.",)
    k = s.log(2) / half
    core = Goal(
        "calibration",
        "Find the constant k.",
        k,
        f"The half-life is {half} hours, so the positive decay constant is ln(2)/{half}.",
        "Use the ratio of two readings in the exponential equation.",
        "Using the half-life itself as the exponent coefficient.",
        3,
    )
    choices = (
        Goal(
            "value",
            f"Find M({2 * half}).",
            Q(base, 4),
            "Two half-lives give one-quarter of the original mass.",
            "Substitute the fitted coefficient into the printed rule.",
            "Subtracting the same absolute mass at each half-life.",
            2,
            (base, base // 2, base // 8, base // 16),
        ),
        Goal(
            "threshold",
            f"Determine the value of t for which M = {base // 8}.",
            3 * half,
            "One eighth of the initial mass is reached after three half-lives.",
            "Invert the exponential model using logarithms.",
            "Using the target ratio as the time.",
            2,
            (half, 2 * half, 4 * half, 5 * half),
        ),
        Goal(
            "gradient",
            f"Find the gradient of M at t = {2 * half}.",
            -k * base / 4,
            f"The derivative is −kM. The required rate is −{base}/({4 * half}) ln(2) milligrams per hour.",
            "Use the constant fractional decay rate and multiply by the remaining mass.",
            "Dropping the negative sign or using the initial mass.",
            2,
        ),
        Goal(
            "accumulation",
            f"Find the average value of M from 0 to {half}.",
            Q(base, 2) / s.log(2),
            "The integrated mass is the loss of half the initial amount divided by k. Divide this mass-time total by the half-life.",
            "Integrate the exponential directly and divide by the length of the interval.",
            "Using the average of the two endpoints for a curved model.",
            3,
        ),
        Goal(
            "change",
            f"Find the change in M between {half} and {3 * half}.",
            -Q(3 * base, 8),
            "After one half-life the mass is one half of the initial value; after three it is one eighth. The signed difference is −3/8 of the initial amount.",
            "Evaluate the fitted rule twice before subtracting.",
            "Reporting the positive amount lost when a signed change is requested.",
            2,
        ),
    )
    return context, facts, plot, core, choices


def polynomial(rng):
    h, a, c = (rng.randint(2, 5), rng.randint(1, 4), rng.randint(2, 9))
    end = 2 * h
    facts = (
        f"Let f(x) = {a}(x − {h})² + {c}.",
        f"The model applies for 0 ≤ x ≤ {end}.",
    )
    goals = (
        Goal(
            "value",
            "Find f(0).",
            a * h * h + c,
            "Substitute zero in the printed rule.",
            "Expand the square and take the constant term.",
            "Dropping the additive constant.",
            1,
            (a * h * h, c, a * h + c, a * h * h + 2 * c),
        ),
        Goal(
            "gradient",
            f"Find the gradient of f at x = {h + 1}.",
            2 * a,
            "Differentiate the squared term. The input is one unit above the vertex.",
            "Expand the quadratic first and differentiate term by term.",
            "Omitting the power-rule factor 2.",
            2,
            (0, a, -2 * a, 4 * a),
        ),
        Goal(
            "threshold",
            f"Determine the value of x for which f = {c}.",
            h,
            "The squared term must be zero, so the unique input is the vertex.",
            "Intersect the horizontal line through the minimum with the parabola.",
            "Giving the ordinate instead of the input.",
            2,
            (0, -h, h + 1, 2 * h),
        ),
        Goal(
            "accumulation",
            f"Find the average value of f from 0 to {end}.",
            Q(a * h * h, 3) + c,
            "Integrate the square about the vertex; each half contributes a times h cubed divided by three. Divide by the whole interval and include the additive constant.",
            "Expand and integrate term by term over the printed interval.",
            "Averaging the endpoint heights.",
            3,
            (c, a * h * h + c, Q(a * h * h, 2) + c, Q(a * h * h, 3)),
        ),
        Goal(
            "shape",
            "Find the least possible value of f.",
            c,
            "The nonnegative square vanishes at an interior point.",
            "Check the stationary point and compare the endpoints.",
            "Reporting the vertex input instead of the minimum value.",
            2,
            (0, -c, c + 1, c + a * h * h),
        ),
    )
    return "", facts, None, None, goals


def binomial(rng):
    n = rng.randint(4, 8)
    den = rng.choice((2, 3, 4, 5))
    p = Q(1, den)
    zero = (1 - p) ** n
    one = n * p * (1 - p) ** (n - 1)
    exactly_two = s.binomial(n, 2) * p**2 * (1 - p) ** (n - 2)
    return (
        "",
        (
            f"There are {n} independent trials, each with probability 1/{den} of success.",
            "Let X be the number of successes.",
        ),
        None,
        None,
        (
            Goal(
                "value",
                "Find P(X = 2).",
                exactly_two,
                "Multiply the probability of one arrangement with two successes by the number of arrangements.",
                "Expand the binomial generating expression and take the degree-two coefficient.",
                "Ignoring the arrangement count.",
                2,
                (p**2, zero, one, exactly_two / 2, 1 - exactly_two),
            ),
            Goal(
                "threshold",
                "Find P(X ≥ 1).",
                1 - zero,
                "Use the complement of no successes.",
                "Sum the binomial probabilities for all positive counts.",
                "Taking the probability of zero successes as the requested event.",
                2,
                (zero, p, 1 - p, one, exactly_two),
            ),
            Goal(
                "condition",
                "Find P(X = 1 | X ≥ 1).",
                one / (1 - zero),
                "Divide the mass at exactly one by the total mass of positive counts.",
                "Cancel the zero term after listing the admissible probabilities.",
                "Conditioning on the exact event instead of the positive-count event.",
                3,
                (one, zero, p, 1 - p, 1 - zero),
            ),
            Goal(
                "expectation",
                "Find the expected value of X.",
                n * p,
                "The expectation is the number of trials times the event probability.",
                "Add the expected values of the success indicators.",
                "Giving just the success probability.",
                1,
                (p, 0, n, n * (1 - p), n * p + 1),
            ),
        ),
    )


def periodic(rng):
    a = rng.randint(2, 6)
    c = rng.randint(7, 15)
    return (
        "",
        (f"Let f(x) = {c} + {a}cos(π x/4).", "The model applies for 0 ≤ x ≤ 8."),
        None,
        None,
        (
            Goal(
                "value",
                "Find f(4).",
                c - a,
                "The cosine at an argument of π is −1.",
                "Use the midpoint of one full cycle.",
                "Confusing the midpoint with the start.",
                1,
                (c, c + a, a, 0),
            ),
            Goal(
                "shape",
                "Find the greatest possible value of f.",
                c + a,
                "Cosine attains one at the interval start, so the upper extreme is the centre plus amplitude.",
                "Compare the endpoint and stationary values.",
                "Using the amplitude as the response.",
                2,
                (c - a, c, a, 0),
            ),
            Goal(
                "threshold",
                f"Find all values of x for which f = {c}.",
                (2, 6),
                "The centre crossings occur at the odd quarter cycles.",
                "Solve the cosine equation for the two admissible angles.",
                "Recording the zero of cosine in radians without converting back.",
                2,
            ),
            Goal(
                "gradient",
                "Find the gradient of f at x = 2.",
                -a * s.pi / 4,
                "Differentiate the cosine and multiply by the angular factor. Sine at π/2 is one.",
                "Use the directed slope at the descending centre crossing.",
                "Omitting the angular scaling.",
                2,
                (0, a * s.pi / 4, -a, -s.pi / 4),
            ),
            Goal(
                "accumulation",
                "Find the average value of f from 0 to 8.",
                c,
                "There is one complete cycle, so the deviations above and below the centre cancel.",
                "Integrate the analytic rule over its full period.",
                "Averaging a high endpoint twice rather than integrating.",
                2,
                (0, a, c + a, c - a),
            ),
        ),
    )


def candidate_options(goal, rng):
    if isinstance(goal.result, tuple):
        raise Unresolved("This Section A target requires a non-scalar choice layout.")
    wrong = list(
        dict.fromkeys(s.sympify(v) for v in goal.distractors if v != goal.result)
    )
    if len(wrong) < 4:
        raise Unresolved(
            "Too few distinct misconception-based alternatives for this target."
        )
    choices = [goal.result, *wrong[:4]]
    rng.shuffle(choices)

    def print_value(v):
        return s.sstr(v).replace("log(", "ln(").replace("pi", "π ").replace("*", "×")

    return tuple(map(print_value, choices)), "ABCDE"[choices.index(goal.result)]


def construct(request):
    if (
        request.mode not in {"Exam 1", "Exam 2 / A", "Exam 2 / B"}
        or request.parts < 1
        or request.parts > 6
    ):
        raise Unresolved(
            "This request is outside the supported examination mode or part count."
        )
    multiple = request.mode == "Exam 2 / A"
    if multiple and (request.parts, request.marks) != (1, 1):
        raise Unresolved("Section A requires one single-mark question.")
    if not request.parts <= request.marks <= request.parts * 3:
        raise Unresolved(
            "The mark budget does not fit the requested part count and method evidence."
        )
    if request.figure and request.family != "exponential":
        raise Unresolved(
            "This family has no certified required-figure route in the current planner."
        )
    if multiple and request.family == "exponential":
        raise Unresolved(
            "An exponential calibration needs a separate scored inference before using its result."
        )
    rng = Random(request.seed)
    builders = {"polynomial": polynomial, "binomial": binomial, "periodic": periodic}
    if request.family == "exponential":
        context, facts, chart, prerequisite, pool = exponential(rng, request.figure)
    elif request.family in builders:
        context, facts, chart, prerequisite, pool = builders[request.family](rng)
    else:
        raise Unresolved("An unsupported mathematics family was requested.")
    candidates = {g.operation: g for g in pool}
    if request.priority not in candidates:
        raise Unresolved(
            "The requested model cannot assess that operation in the supported scope."
        )
    count = request.parts - int(prerequisite is not None)
    selected = [candidates.pop(request.priority)]
    if count < 1 or count - 1 > len(candidates):
        raise Unresolved(
            "The model has too few distinct operations for the requested chain."
        )
    if request.figure and request.priority == "gradient" and count >= 3:
        selected.append(candidates.pop("accumulation"))
    picked = rng.sample(tuple(candidates.values()), count - len(selected))
    source = query(request.mode, request.family, request.priority, request.figure)
    order = (
        source[0].chain
        if source
        else (
            "value",
            "gradient",
            "threshold",
            "condition",
            "shape",
            "accumulation",
            "expectation",
        )
    )
    proposed = sorted(
        [*selected, *picked],
        key=lambda g: (
            order.index(g.operation) if g.operation in order else len(order),
            g.weight,
        ),
    )
    ordered = ([prerequisite] if prerequisite else []) + proposed
    weights = [1] * len(ordered)
    for _ in range(request.marks - len(weights)):
        slot = max(
            (i for i, n in enumerate(weights) if n < 3),
            key=lambda i: (ordered[i].weight - weights[i], i),
        )
        weights[slot] += 1
    parts = []
    teacher = []
    for i, (g, n) in enumerate(zip(ordered, weights, strict=True)):
        uses = (0,) if prerequisite and i else ()
        parts.append(Prompt(g.prompt, n, g.operation, uses))
        rubric = ("Reports the correct exact result in the applicable model.",)
        if n > 1:
            rubric = (
                ("Selects the relevant relation and applies the visible constraints.",)
                if n == 2
                else (
                    "Identifies the right mathematical object.",
                    "Shows a valid transformation or calculation.",
                )
            ) + rubric
        teacher.append(Mark(g.result, g.method, rubric, g.alternative, g.wrong))
    options, key = candidate_options(ordered[0], rng) if multiple else ((), None)
    intent = Intent(
        "planned",
        (request.family, request.priority),
        "Research hypothesis",
        tuple(record.code for record in source),
    )
    model = MathematicalModel(
        tuple(Condition(f, "student statement or figure") for f in facts), chart
    )
    return Question(
        intent, context, model, Assessment(tuple(parts), tuple(teacher), options, key)
    )

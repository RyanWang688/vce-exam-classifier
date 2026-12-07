"""Deterministic Methods practice questions with an answer-free solver request."""

from dataclasses import dataclass
from fractions import Fraction
from math import comb

from .core import Difficulty, MarkStep, PedagogicalIR, methods


@dataclass(frozen=True)
class Problem:
    kind: str
    conditions: tuple[str, ...]


@dataclass(frozen=True)
class Question:
    id: str
    stem: str
    problem: Problem
    intent: PedagogicalIR
    expected_answer: str
    solution: tuple[str, ...]


def quadratic(level, a, b):
    if level == 1:
        equation, domain = f"x^2={a * a}", "Reals"
        steps = ("Take both square roots.", f"The two roots are {-a} and {a}.")
        reason = "Recognise that squaring erases the sign."
        roots = [-a, a]
    else:
        linear, constant = -(a + b), a * b
        expanded = f"x^2{linear:+d}*x{constant:+d}"
        factor = f"(x{-a:+d})(x{-b:+d})"
        roots = sorted([a, b])
        domain = "Reals"
        steps = (f"Rewrite as {factor}=0.", f"Apply the zero product rule to get {roots}.")
        if level == 3:
            equation = f"{expanded}=0"
            reason = "Select two numbers using the sum and product."
        elif level == 5:
            equation = f"x^2{linear+4:+d}*x{constant+3:+d}=4*x+3"
            steps = (f"Move both terms on the right to obtain {expanded}=0.", *steps)
            reason = "Collect terms across both sides before identifying the factors."
        elif level == 7:
            equation, domain = f"{expanded}=0", "[0,oo)"
            roots = [x for x in roots if x >= 0]
            steps += (f"Intersect the solution set with x ≥ 0 to get {roots}.",)
            reason = "Apply an explicit domain after establishing all algebraic roots."
        elif level == 9:
            equation, domain = f"(x{-a:+d})*(x{-b:+d})/(x{-a:+d})=0", "Reals"
            roots = [b]
            steps = (
                f"The original denominator excludes x={a}.",
                f"On that domain cancel the common factor, leaving x{-b:+d}=0.",
                f"The remaining root x={b} is permitted.",
            )
            reason = "Track the implicit domain through cancellation and reject the hole."
        elif level == 10:
            equation, domain = f"x*({a+b}-x)={a*b}", f"(0,{min(a,b)}]"
            roots = [min(a, b)]
            steps = (
                "Use the shorter side as x and subtract it from the half-perimeter for the longer side.",
                f"Set the product equal to the area to get {equation}.",
                f"Rearrange and factor as {factor}=0.",
                f"Of the two algebraic roots, {roots[0]} fits the shorter side and the stated width limit.",
            )
            reason = "Model the constraints, distinguish the sides, and interpret the feasible solution."
        else:
            raise ValueError(f"Unsupported quadratic level: {level}")

    stem = f"Solve {equation} over the reals. Give the full solution set."
    if level == 7:
        stem = f"Solve {equation} for real x ≥ 0. Give the full solution set."
    if level == 10:
        stem = (
            f"A rectangular light panel uses {2*(a+b)} dm of edge trim and covers {a*b} dm². "
            f"Its shorter side must fit within a {min(a,b)} dm bay. "
            "Let x be the length of the shorter side in dm. Model the panel and determine x."
        )
    return (
        stem, Problem("quadratic", (equation, domain)), str(set(roots)), steps, reason,
    )


def derivative(a, b, power, quadratic_inner):
    inner = f"{a}*x{b:+d}"
    inner_derivative = str(a)
    if quadratic_inner:
        inner = f"{a}*x^2{b:+d}"
        inner_derivative = f"{2*a}*x"
    function = f"({inner})^{power}"
    answer = f"{power}*({inner})^{power-1}*({inner_derivative})"
    return (
        f"Find f′(x) for f(x) = {function}, valid for all real x. Show your working.",
        Problem("derivative", (function,)),
        answer,
        (
            f"Set u={inner} and find du/dx={inner_derivative}.",
            f"The outer derivative of u^{power} is {power}*u^{power-1}.",
            f"Use the chain rule and substitute u to obtain {answer}.",
        ),
        "Identify inner and outer functions and compose both derivative operations.",
    )


def binomial(n, probability, lower, upper):
    p = Fraction(probability)
    if lower == upper:
        event = f"exactly {lower}"
    elif upper == n:
        event = f"at least {lower}"
    else:
        event = f"between {lower} and {upper}, inclusive"
    terms = [
        comb(n, k) * p**k * (1-p)**(n-k)
        for k in range(lower, upper + 1)
    ]
    answer = str(sum(terms))
    return (
        f"A quality checker tests {n} newly assembled sensors independently. Each passes with "
        f"probability {p}. Find the exact probability that {event} pass.",
        Problem("binomial", (str(n), str(p), str(lower), str(upper))),
        answer,
        (
            f"Let X count passes. Independence and constant probability give X ~ Bin({n}, {p}).",
            f"Sum C({n}, k) ({p})^k ({1-p})^({n}-k) for k from {lower} through {upper}.",
            f"The exact sum is {' + '.join(str(term) for term in terms)} = {answer}.",
        ),
        "Translate the event wording into integer count bounds before computing the probability.",
    )


def development_batch() -> tuple[Question, ...]:
    curriculum = methods()
    questions = []

    def add(prefix, skill, level, procedural, conceptual, design):
        stem, problem, answer, steps, reason = design
        alternative_methods = {
            "solve-quadratic": ("Use the quadratic formula after a valid reduction, then check feasibility.",),
            "chain-rule": ("Expand the polynomial and differentiate term by term.",),
            "binomial-event": ("Count ordered binary outcomes with exact weights.",),
        }
        criteria = tuple(MarkStep(step) for step in steps)
        difficulty = Difficulty(level, procedural, conceptual, 3 if level >= 9 else 1, len(steps), reason)
        intent = PedagogicalIR.create(
            curriculum, skill, difficulty, criteria, reason,
            alternative_methods=alternative_methods[skill],
        )
        number = 1 + sum(question.id.startswith(prefix + "-") for question in questions)
        questions.append(Question(f"{prefix}-{number:02}", stem, problem, intent, answer, steps))

    for level, a, b in (
        (1, 4, 0), (3, -2, 7), (5, 3, -5), (7, -3, 2), (9, 1, -3),
        (10, 5, 9), (3, -1, -6), (5, 7, -2), (7, 3, -6), (9, -4, 2),
    ):
        add("ALG", "solve-quadratic", level, min(level, 5), level, quadratic(level, a, b))

    for a, b, power, curved in (
        (2, -3, 3, False), (3, 4, 4, True), (-3, 1, 5, False), (5, -7, 2, True),
        (1, 6, 6, True), (7, -1, 2, False), (-2, 5, 3, True), (4, 1, 5, True),
        (6, -5, 4, False), (3, 2, 7, True),
    ):
        level = 5 if curved else 3
        add("CAL", "chain-rule", level, level, 3, derivative(a, b, power, curved))

    for n, p, lower, upper in (
        (4, "1/3", 2, 2), (5, "2/3", 4, 5), (6, "1/2", 1, 3), (5, "1/4", 0, 0),
        (7, "3/4", 6, 7), (6, "2/5", 2, 3), (4, "3/5", 4, 4), (8, "1/2", 6, 8),
        (8, "1/4", 1, 2), (7, "4/5", 5, 5),
    ):
        level = 3 if lower == upper else 5
        add("PROB", "binomial-event", level, level, level, binomial(n, p, lower, upper))

    return tuple(questions)

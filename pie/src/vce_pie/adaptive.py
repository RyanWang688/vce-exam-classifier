"""Step-linked wrong rules and conservative, minimal student evidence records."""

from dataclasses import dataclass
from fractions import Fraction
from importlib.resources import files
from math import comb
from re import fullmatch

from .construction import FAMILIES, QuestionSpecification, construct
from .quality import exact_match
from .student_solver import StudentSolution


@dataclass(frozen=True)
class ErrorMechanism:
    id: str
    rule: str
    correction: str
    remedial_objective: str


def mechanism_seeds():
    rows = files("vce_pie").joinpath("misconceptions.txt").read_text(encoding="utf-8").splitlines()
    return {
        mechanism.id: mechanism for row in rows if row and not row.startswith("#")
        for mechanism in (ErrorMechanism(*row.split("|")),)
    }


@dataclass(frozen=True)
class WrongPath:
    mechanism: ErrorMechanism
    step: str
    answer: tuple
    observation: str


def distractors(solution: StudentSolution) -> tuple[WrongPath, ...]:
    import sympy as sp
    from mie.math_engine import parse_math_expression

    c = solution.evidence.conditions
    task = c.task
    actual = solution.answers
    proposals = []
    if task.startswith("binomial-"):
        n, p = int(c.trials), Fraction(c.probability)
        weights = tuple(comb(n, k)*p**k*(1-p)**(n-k) for k in range(n+1))
        if task == "binomial-tail":
            k = int(c.arguments[0])
            proposals.extend((
                ("binomial-point-for-tail", "Select the lower-bound count only.", (weights[k],)),
                ("binomial-exclude-bound", "Start one count above the inclusive boundary.", (sum(weights[k+1:]),)),
            ))
        elif task == "binomial-conditional":
            proposals.append(("condition-unscaled", "Calculate the joint event and omit the division.",
                              (sum(weights[max(map(int, c.arguments)):]),)))
        elif task == "binomial-not-all":
            proposals.append(("binomial-all-for-complement", "Compute the all-success event.", (weights[-1],)))
        elif task == "binomial-variance":
            proposals.append(("variance-mean-square", "Compute the uncentred second moment.",
                              (sum(k*k*w for k, w in enumerate(weights)),)))
    else:
        x = sp.Symbol("x", real=True)
        f = parse_math_expression(c.function).sympy_obj
        if task == "roots" and len(actual[0]) > 1:
            proposals.append(("factor-sign", "Read each factor constant as its root without reversing sign.",
                              (sp.FiniteSet(*(-root for root in actual[0])),)))
        elif task == "intersection":
            unrestricted = sp.solveset(f - sp.Rational(c.arguments[0]), x, domain=sp.S.Reals)
            proposals.append(("domain-ignored", "Solve on the real line and skip the interval filter.", (unrestricted,)))
        elif task == "derivative":
            composition = fullmatch(r"\(([^()]+)\)\^3(?:[+-]\d+)?", c.function)
            if composition:
                inner = parse_math_expression(composition[1]).sympy_obj
                proposals.append(("chain-inner-omitted", "Differentiate the cube while omitting the inner factor.",
                                  (3*inner**2,)))
        elif task in {"rate", "unit-rate"}:
            proposals.append(("value-for-rate", "Evaluate the original rule at the stated input.",
                              (f.subs(x, sp.Rational(c.arguments[0])),)))
        elif task in {"tangent", "tangent-parts"}:
            proposals.append(("tangent-height-intercept", "Use the tangent point's ordinate as the intercept.",
                              (actual[0], f.subs(x, sp.Rational(c.arguments[0])))))
        elif task == "area":
            lower, upper = map(sp.Rational, c.domain[1:-1].split(", "))
            proposals.append(("signed-for-area", "Integrate once over the whole interval.",
                              (sp.integrate(f, (x, lower, upper)),)))
        elif task == "average":
            lower, upper = map(sp.Rational, c.domain[1:-1].split(", "))
            proposals.append(("mean-without-length", "Keep the integral without dividing by length.",
                              (sp.integrate(f, (x, lower, upper)),)))
        elif task == "initial":
            proposals.append(("missing-constant", "Integrate the derivative and leave the constant at zero.",
                              (sp.integrate(f, x),)))

    mechanisms = mechanism_seeds()
    result = []
    for key, step, answer in proposals:
        if any(len(option.answer) == len(answer) and all(
            exact_match(e, a) for e, a in zip(option.answer, answer)
        ) for option in result):
            continue
        if len(answer) == len(actual) and all(exact_match(a, b) for a, b in zip(answer, actual)):
            continue
        result.append(WrongPath(mechanisms[key], step, answer,
                               "An exactly matching response makes this mechanism possible."))
    return tuple(result)


@dataclass(frozen=True)
class AttemptEvidence:
    question_digest: str
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class StudentMasteryProfile:
    attempts: tuple[AttemptEvidence, ...] = ()

    def record(self, solution, response):
        matches = tuple(option.mechanism.id for option in distractors(solution)
                        if len(response) == len(option.answer)
                        and all(exact_match(a, b) for a, b in zip(response, option.answer)))
        remaining = tuple(row for row in self.attempts if row.question_digest != solution.evidence.digest)
        return StudentMasteryProfile(remaining + (AttemptEvidence(solution.evidence.digest, matches),))

    def next_practice(self, seed: int):
        counts = {}
        for attempt in self.attempts:
            for key in attempt.candidates:
                counts[key] = counts.get(key, 0) + 1
        if not counts:
            return "insufficient evidence", None, None
        key = max(sorted(counts), key=counts.__getitem__)
        rule = mechanism_seeds()[key]
        available = {family.objective for family in FAMILIES}
        objective = rule.remedial_objective
        if objective not in available:
            return "candidate misconception; no supported practice", rule, None
        confidence = "possible misconception" if counts[key] == 1 else "repeated evidence; teacher review needed"
        return confidence, rule, construct(QuestionSpecification(objective, seed))

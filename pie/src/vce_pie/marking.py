"""Research scoring over explicitly keyed mathematical claims."""

from dataclasses import dataclass
from fractions import Fraction

from .quality import exact_match
from .student_solver import StudentSolution


@dataclass(frozen=True)
class MarkCriterion:
    id: str
    category: str
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class MarkResult:
    earned: tuple[str, ...]
    missed: tuple[str, ...]
    follow_through: tuple[str, ...] = ()


@dataclass(frozen=True)
class MarkingRubric:
    criteria: tuple[MarkCriterion, ...]

    @property
    def marks(self):
        return len(self.criteria)


RUBRICS = {
    "product-derivative": MarkingRubric((
        MarkCriterion("method", "M"), MarkCriterion("derivative", "A", ("method",)),
    )),
    "tangent-parts": MarkingRubric((
        MarkCriterion("method", "M"), MarkCriterion("slope", "A", ("method",)),
        MarkCriterion("intercept", "A", ("method", "slope")),
    )),
    "area": MarkingRubric((
        MarkCriterion("antiderivative", "M"), MarkCriterion("partition", "M"),
        MarkCriterion("area", "A", ("antiderivative", "partition")),
    )),
    "binomial-tail": MarkingRubric((
        MarkCriterion("model", "M"), MarkCriterion("counts", "M"),
        MarkCriterion("probability", "A", ("model", "counts")),
    )),
}


def score_solution(solution: StudentSolution, claims: dict) -> MarkResult:
    """Score the supported tasks from typed evidence. Missing claims receive no credit."""
    import sympy as sp
    from mie.math_engine import parse_math_expression

    c = solution.evidence.conditions
    rubric = RUBRICS[c.task]
    earned = set()
    follow_through = ()
    x = sp.Symbol("x", real=True)

    def matches(expected, claim):
        if isinstance(expected, tuple):
            return isinstance(claim, tuple) and len(expected) == len(claim) and all(
                matches(e, a) for e, a in zip(expected, claim)
            )
        if not isinstance(claim, (int, Fraction, sp.Expr, sp.Set)):
            return False
        return exact_match(expected, claim)

    def award(key, condition):
        criterion = next(row for row in rubric.criteria if row.id == key)
        if condition and set(criterion.depends_on) <= earned:
            earned.add(key)

    if c.task == "binomial-tail":
        n, p, lower = int(c.trials), Fraction(c.probability), int(c.arguments[0])
        award("model", matches((n, p), claims.get("model")))
        award("counts", matches(tuple(range(lower, n+1)), claims.get("counts")))
        award("probability", matches(solution.answers[0], claims.get("probability")))
    else:
        f = parse_math_expression(c.function).sympy_obj
        gradient = sp.diff(f, x)
        if c.task == "product-derivative":
            g = parse_math_expression(c.other_function).sympy_obj
            expanded = matches(sp.expand(f*g), claims.get("expanded"))
            contributions = (gradient*g, f*sp.diff(g, x))
            product_rule = matches(contributions, claims.get("product_rule")) or matches(
                contributions[::-1], claims.get("product_rule")
            )
            award("method", expanded or product_rule)
            award("derivative", matches(solution.answers[0], claims.get("derivative")))
        elif c.task == "tangent-parts":
            point = sp.Rational(c.arguments[0])
            h = sp.Symbol("h", real=True)
            quotient = sp.expand((f.subs(x, point+h)-f.subs(x, point))/h)
            limit_route = matches(quotient, claims.get("difference_quotient"))
            award("method", matches(gradient, claims.get("gradient")) or limit_route)
            slope, intercept = solution.answers
            award("slope", matches(slope, claims.get("slope")))
            award("intercept", matches(intercept, claims.get("intercept")))
            candidate_slope = claims.get("slope")
            if "method" in earned and "slope" not in earned and isinstance(candidate_slope, (int, Fraction, sp.Rational)):
                candidate_intercept = f.subs(x, point)-candidate_slope*point
                if matches(candidate_intercept, claims.get("intercept")):
                    earned.add("intercept")
                    follow_through = ("intercept",)
        elif c.task == "area":
            primitive = claims.get("antiderivative")
            valid_primitive = isinstance(primitive, sp.Expr) and matches(f, sp.diff(primitive, x))
            award("antiderivative", valid_primitive)
            lower, upper = map(sp.Rational, c.domain[1:-1].split(", "))
            breakpoints = sp.solveset(f, x, domain=sp.Interval.open(lower, upper))
            award("partition", matches((lower, *sorted(breakpoints), upper), claims.get("partition")))
            award("area", matches(solution.answers[0], claims.get("area")))

    return MarkResult(
        tuple(row.id for row in rubric.criteria if row.id in earned),
        tuple(row.id for row in rubric.criteria if row.id not in earned),
        follow_through,
    )

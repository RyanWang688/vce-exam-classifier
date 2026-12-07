"""Local adapter for MIE's parser, SymPy backend and exact proof interface."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from re import fullmatch

from .questions import Problem, Question


@dataclass(frozen=True)
class MathEvidence:
    independent_answer: str | None
    verdict: str
    detail: str

    @property
    def state(self) -> str:
        if self.verdict == "proved_correct" and self.independent_answer is not None:
            return "MATH_VERIFIED"
        if self.verdict == "proved_incorrect":
            return "REJECTED"
        return "SOLVED" if self.independent_answer is not None else "DRAFT"


def as_zero_equation(raw: str) -> str:
    left, right = raw.split("=", 1)
    return f"({left})-({right})=0"


def solve(problem: Problem) -> str | None:
    """Recompute from public conditions, with no access to the expected answer."""
    import sympy as sp
    from mie.math_engine import parse_math_expression

    if problem.kind == "binomial":
        n, p, lower, upper = problem.conditions
        n, lower, upper = int(n), int(lower), int(upper)
        probability = Fraction(p)
        if not (1 <= n <= 12 and 0 <= lower <= upper <= n and 0 <= probability <= 1):
            return None
        result = sum(
            probability**sum(outcome) * (1-probability)**(n-sum(outcome))
            for outcome in product((0, 1), repeat=n)
            if lower <= sum(outcome) <= upper
        )
        return str(result)

    if problem.kind not in {"quadratic", "derivative"}:
        return None
    raw = problem.conditions[0]
    parsed = parse_math_expression(as_zero_equation(raw) if problem.kind == "quadratic" else raw)
    if not parsed.parse_ok or parsed.sympy_obj is None:
        return None
    x = sp.Symbol("x", real=True)
    if problem.kind == "derivative":
        return str(sp.diff(parsed.sympy_obj, x))
    domain = {
        "Reals": sp.S.Reals,
        "[0,oo)": sp.Interval(0, sp.oo),
    }.get(problem.conditions[1])
    if domain is None:
        match = fullmatch(r"\(0,(\d+)\]", problem.conditions[1])
        if match is None:
            return None
        domain = sp.Interval.Lopen(0, int(match[1]))
    result = sp.solveset(parsed.sympy_obj, x, domain=domain)
    # The independent route also checks the original rational expression's domain.
    if "/" in raw:
        denominator = parse_math_expression(raw.split("/", 1)[1].rsplit("=", 1)[0])
        if not denominator.parse_ok:
            return None
        result -= sp.solveset(denominator.sympy_obj, x, domain=domain)
    return str(result) if isinstance(result, sp.FiniteSet) else None


def review(question: Question) -> MathEvidence:
    from mie.math_engine import MathVerificationEngine

    problem = question.problem
    independent = solve(problem)
    if independent is None:
        return MathEvidence(None, "unverifiable", "Independent solve did not yield a supported answer.")
    verifier = MathVerificationEngine()
    if problem.kind == "derivative":
        proof = verifier.verify_derivative(problem.conditions[0], question.expected_answer)
        corroboration = verifier.verify_equivalence(independent, question.expected_answer)
    elif problem.kind == "quadratic":
        # Verify both the constructed answer and the independent recomputation
        # against the original equation and its stated restrictions.
        equation, domain = problem.conditions
        domain = None if domain == "Reals" else domain
        equation = as_zero_equation(equation)
        proof = verifier.verify_solution_set(equation, question.expected_answer, domain_raw=domain)
        corroboration = verifier.verify_solution_set(equation, independent, domain_raw=domain)
    else:
        proof = corroboration = verifier.verify_equivalence(independent, question.expected_answer)

    if proof.status.value != "proved_correct":
        return MathEvidence(independent, proof.status.value, "; ".join(proof.proof_trace))
    return MathEvidence(independent, corroboration.status.value, "; ".join(corroboration.proof_trace))

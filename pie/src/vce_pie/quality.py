"""Bind independent mathematical evidence to the frozen student copy."""

from dataclasses import dataclass
from fractions import Fraction

from .construction import ConstructionIR
from .question_language import UnsupportedQuestion, parse_question, question_digest
from .student_solver import StudentSolution, solve_visible


@dataclass(frozen=True)
class Review:
    state: str
    reason: str
    understood: bool = False
    solution: StudentSolution | None = None


def exact_match(expected, actual):
    import sympy as sp

    if isinstance(expected, sp.Set) or isinstance(actual, sp.Set):
        return isinstance(expected, sp.Set) and isinstance(actual, sp.Set) and expected.symmetric_difference(actual) == sp.S.EmptySet
    if isinstance(expected, Fraction) or isinstance(actual, Fraction):
        return expected == actual
    return sp.expand(expected - actual) == 0


def review_student_copy(construction: ConstructionIR, student_text: str) -> Review:
    try:
        evidence = parse_question(student_text)
    except UnsupportedQuestion as exc:
        return Review("ABSTAINED", str(exc))
    if evidence.conditions != construction.public_conditions:
        return Review("REJECTED", "The observed student conditions disagree with the construction.", True)
    if question_digest(student_text) != construction.digest:
        return Review("REJECTED", "The submitted text differs from the frozen student copy.", True)
    try:
        # The sole argument is the student document, with no expected answer or builder IR.
        solution = solve_visible(student_text)
    except (UnsupportedQuestion, ArithmeticError) as exc:
        return Review("ABSTAINED", str(exc), True)
    if len(solution.answers) != len(construction.expected) or not all(
        exact_match(expected, actual) for expected, actual in zip(construction.expected, solution.answers)
    ):
        return Review("REJECTED", "The independently calculated answer disagrees with the proposal.", True, solution)
    return Review("MATH_VERIFIED", "Exact agreement in the controlled student-facing protocol.", True, solution)

"""Regression tests for ADR-0001 defects fixed in P1 (unified branch).

D2: a domain qualifier inside a question part restricts that part, intersected with the inherited
question domain; an empty intersection fails closed and an unparsable qualifier abstains.
"""

import sympy as sp

from mie.archimedes.student_bridge import solve_anonymous_student_problem

STEM = "Let x ∈ [0, 2] and define f(x) = 2 + 1/(x + 1). a. "


def _solve(parts):
    return solve_anonymous_student_problem(
        problem_id="p1-d2", student_text=STEM, parts=parts, options=[]
    )


def test_part_domain_restricts_only_that_part():
    r = _solve([
        {"label": "a", "text": "For x ∈ [0, 1], state the range of f and its asymptote.", "marks": 2, "uses": []},
        {"label": "b", "text": "State the range of f and its asymptote.", "marks": 2, "uses": []},
    ])
    by = {p["label"]: p for p in r.parts_solved}
    assert by["a"]["status"] == "solved"
    assert str(sp.Interval(sp.Rational(5, 2), 3)) in by["a"]["answer"]
    # part b inherits the question domain [0, 2] only
    assert by["b"]["status"] == "solved"
    assert str(sp.Interval(sp.Rational(7, 3), 3)) in by["b"]["answer"]


def test_part_domain_disjoint_from_question_domain_fails_closed():
    r = _solve([
        {"label": "a", "text": "For x ∈ [5, 6], state the range of f and its asymptote.", "marks": 2, "uses": []},
        {"label": "b", "text": "State the range of f and its asymptote.", "marks": 2, "uses": []},
    ])
    by = {p["label"]: p for p in r.parts_solved}
    assert by["a"]["status"] == "failed" and by["a"]["category"] == "domain_conflict"
    assert r.status != "solved"

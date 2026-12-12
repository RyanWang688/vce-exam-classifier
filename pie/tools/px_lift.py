"""Remove the known count lattice for i.i.d. draws only."""

import json
from collections import Counter
from functools import lru_cache
from itertools import product
from math import prod
from pathlib import Path

import sympy as s

X, Y, Z = s.symbols("x y z")


@lru_cache(maxsize=64)
def event(k, description):
    op, key = description.split(" = ")
    weights = {1: X, 2: Y, 3: 1 - X - Y}
    return s.expand(
        sum(
            prod(weights[i] for i in word)
            for word in product((1, 2, 3), repeat=k)
            if {"S": sum(word), "P": prod(word), "R": max(word) - min(word)}[op]
            == int(key)
        )
    )


def enclosure(poly, a, b):
    lo = hi = 0
    for c in s.Poly(poly, Z).all_coeffs():
        terms = [lo * a, lo * b, hi * a, hi * b]
        lo, hi = min(terms) + c, max(terms) + c
    return lo, hi


def restrict_simplex(constraints, target, expected):
    # Seek a separating projection. Only accept an actual triangular basis.
    for slope in (2, 3, 5, 7):
        g = s.groebner(
            [*constraints, Z - X - slope * Y], X, Y, Z, order="lex", domain=s.QQ
        )
        if len(g.polys) != 3:
            continue
        one, two, last = [p.as_expr() for p in g.polys]
        x, y = X - one, Y - two
        if any(p.has(X, Y) for p in (x, y, last)):
            continue
        polynomial = s.Poly(last, Z)
        if polynomial.degree() < 1:
            continue
        delta = s.rem(target.subs({X: x, Y: y}) - expected, last, Z)
        if any(s.rem(f.subs({X: x, Y: y}), last, Z) != 0 for f in constraints):
            continue
        certificate = {
            "projection": slope,
            "x": str(x),
            "y": str(y),
            "polynomial": str(last),
        }
        roots = []
        unknown = False
        for (a, b), _ in polynomial.intervals(eps=s.Rational(1, 10**26)):
            domain = [enclosure(p, a, b) for p in (x, y, 1 - x - y)]
            if any(hi <= 0 for lo, hi in domain):
                status = "excluded"
            elif s.Poly(s.gcd(last, delta), Z).count_roots(a, b):
                status = "same"
            else:
                lo, hi = enclosure(delta, a, b)
                if all(low > 0 for low, _ in domain) and (lo > 0 or hi < 0):
                    return dict(
                        certificate,
                        state="algebraic_counterexample",
                        interval=[str(a), str(b)],
                        approximate=[
                            str(s.N(p.subs(Z, (a + b) / 2), 8))
                            for p in (x, y, 1 - x - y, delta + expected)
                        ],
                    )
                unknown = True
                status = "unknown"
            roots.append([str(a), str(b), status])
        if not unknown and any(r[-1] == "same" for r in roots):
            return dict(certificate, state="simplex_proof", roots=roots)
    return {"state": "unresolved"}


def lift(k, design, late, simplex=True):
    expressions = [event(k, key) for key in design["actions"]]
    values = [s.Rational(v, design["den"]) for v in design["values"]]
    constraints = [expressions[j] - values[j] for j in ((0, 1, 3) if late else (0, 1))]
    goal = 4 if late else 2
    target = expressions[goal]
    expected = values[goal]
    # Verify existence independently of elimination. Zero remainder alone
    # would otherwise certify every claim from inconsistent equations.
    known = False
    for a, b, c in design["models"]:
        point = {X: s.Rational(a, a + b + c), Y: s.Rational(b, a + b + c)}
        if all(f.subs(point) == 0 for f in constraints):
            if target.subs(point) != expected:
                raise ArithmeticError("Contradiction at a printed model")
            known = True
    if not known:
        raise ArithmeticError("No existence witness")
    basis = s.groebner(constraints, X, Y, domain=s.QQ)
    result = {
        "expected": str(expected),
        "facts": list(map(str, constraints)),
        "target": str(target),
    }
    if basis.contains(target - expected):
        return dict(result, state="identity", basis=list(map(str, basis.polys)))
    elimination = s.groebner(
        [*constraints, Z - target], X, Y, Z, order="lex", domain=s.QQ
    )
    only_z = [
        s.Poly(p.as_expr(), Z) for p in elimination.polys if not p.as_expr().has(X, Y)
    ]
    if only_z:
        p = only_z[0]
        if p.eval(expected) != 0:
            raise ArithmeticError("Lost a feasible value")
        result["eliminant"] = str(p.as_expr().factor())
        if p.count_roots(0, 1) == 1:
            return dict(result, state="single_root")
    # Exact rational counterexamples only, never convert grid exhaustion into proof.
    solutions = (
        s.solve_poly_system(constraints, X, Y) if basis.is_zero_dimensional else []
    )
    for x, y in solutions or []:
        if not (x.is_Rational and y.is_Rational and min(x, y, 1 - x - y) > 0):
            continue
        q = {X: x, Y: y}
        if all(f.subs(q) == 0 for f in constraints) and target.subs(q) != expected:
            return dict(
                result,
                state="counterexample",
                other=list(map(str, (x, y, 1 - x - y))),
                value=str(target.subs(q)),
            )
    if not simplex:
        return dict(result, state="unresolved")
    return dict(result, **restrict_simplex(constraints, target, expected))


def run(*, simplex=True):
    rows = []
    jobs = json.loads(Path("docs/pie/reports/PX-design.json").read_text())["rows"]
    for i, j in enumerate(jobs, 1):
        if not j["replace"] or j["inverse"]["state"] != "survives":
            continue
        rows.append(
            {
                "id": i,
                "initial": lift(j["k"], j["inverse"], False, simplex),
                "updated": lift(j["k"], j["inverse"], True, simplex),
            }
        )
    return {
        "all_requests": len(jobs),
        "iid_requests": sum(j["replace"] for j in jobs),
        "counts": {
            stage: Counter(r[stage]["state"] for r in rows)
            for stage in ("initial", "updated")
        },
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

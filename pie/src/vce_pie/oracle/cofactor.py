"""Extend the observable language only when a divisor has a polynomial cofactor."""

from itertools import product

import sympy as s

from .eureka import primitive, residual, x, y


def directions(flow):
    # For an invariant line L+c=0, its direction is parallel to the
    # highest-degree velocity there. L divides x Q_d - y P_d.
    p, q = flow[1:]
    angular = s.Poly(x * q - y * p, x, y)
    degree = 1 + max(s.total_degree(p), s.total_degree(q))
    top = sum(v * x**i * y**j for (i, j), v in angular.terms() if i + j == degree)
    if not top:
        return
    c = s.Dummy("offset")
    for line, _ in s.factor_list(top)[1]:
        if s.total_degree(line) != 1:
            continue
        a, b = line.coeff(x), line.coeff(y)
        rate = residual(flow, line)
        restricted = rate.subs(y, -(a * x + c) / b) if b else rate.subs(x, -c / a)
        conditions = s.Poly(restricted, x if b else y).all_coeffs()
        offsets = s.gcd_list(conditions)
        if offsets and offsets.has(c):
            for offset in s.Poly(offsets, c, domain=s.QQ).ground_roots():
                yield primitive(line + offset)


def extend(flow, radius=0):
    if flow[0] != "flow":
        raise ValueError("Differentiation rule required")
    candidates = {primitive(f) for rate in flow[1:] for f, _ in s.factor_list(rate)[1]}
    if radius == "direction":
        candidates.update(directions(flow))
        radius = 0
    for a, b, c in product(range(-radius, radius + 1), repeat=3):
        if a or b:
            candidates.add(primitive(a * x + b * y + c))
    atoms = [x, y]
    rates = list(flow[1:])
    guards = []
    for f in sorted(candidates, key=str):
        quotient, remainder = s.div(residual(flow, f), f, x, y, domain=s.QQ)
        if not remainder:
            atoms.append(s.log(f))
            rates.append(quotient)
            guards.append(f)
    cols = [s.Poly(r, x, y) for r in rates]
    monomials = sorted({m for p in cols for m in p.monoms()})
    matrix = s.Matrix([[p.coeff_monomial(m) for p in cols] for m in monomials])
    for coeff in matrix.nullspace():
        domain = tuple(g for g, v in zip(guards, coeff[2:], strict=True) if v)
        if not domain:
            continue
        h = s.expand(sum(a * v for a, v in zip(atoms, coeff, strict=True)))
        if s.cancel(residual(flow, h)) != 0:
            raise ArithmeticError("False logarithmic claim")
        yield h, domain


def allowed(guards, point):
    return all(g.subs({x: point[0], y: point[1]}) > 0 for g in guards)

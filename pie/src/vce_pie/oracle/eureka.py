"""Discover low-complexity observables and compile their level sets back to maps."""

from functools import lru_cache
from itertools import product

import sympy as s

x, y, t = s.symbols("x y t")


def residual(operator, f):
    mode, a, b = operator
    if mode == "flow":
        return s.expand(a * f.diff(x) + b * f.diff(y))
    if mode == "step":
        return s.expand(f.xreplace({x: s.sympify(a), y: s.sympify(b)}) - f)
    raise ValueError("Expected a continuous or discrete law")


def primitive(f):
    p = s.Poly(f, x, y, domain=s.QQ).clear_denoms(convert=True)[1].primitive()[1]
    return s.expand(p.as_expr() * (1 if p.LC() > 0 else -1))


@lru_cache(maxsize=128)
def invent(laws, degree=4, samples=()):
    if not laws or degree not in range(1, 6):
        raise ValueError("Outside research bounds")
    terms = [x ** (d - i) * y**i for d in range(1, degree + 1) for i in range(d + 1)]
    matrix = []
    for law in laws:
        polys = [s.Poly(residual(law, f), x, y) for f in terms]
        if samples:
            matrix.extend([[p.eval(point) for p in polys] for point in samples])
        else:
            powers = sorted({mon for p in polys for mon in p.monoms()})
            matrix.extend(
                [[p.coeff_monomial(power) for p in polys] for power in powers]
            )
    solutions = s.Matrix(matrix).nullspace()
    found = [
        primitive(sum(a * f for a, f in zip(vec, terms, strict=True)))
        for vec in solutions
    ]
    return tuple(
        sorted(found, key=lambda h: (s.total_degree(h), s.count_ops(h), str(h)))
    )


def disprove(laws, h):
    for law in laws:
        r = residual(law, h)
        if not r:
            continue
        p = s.Poly(r, x, y)
        # A nonzero degree-d polynomial cannot vanish on a full (d+1)^2 grid.
        for a, b in product(range(p.total_degree() + 1), repeat=2):
            if v := p.eval((a, b)):
                return (a, b, str(v))
        raise ArithmeticError("No counterexample found for nonzero residual")
    return None


def companions(h):
    """Intersect the same level with lines through an arbitrary symbolic point.
    Keep globally polynomial second intersections only.
    """
    found = set()
    for a, b in product(range(-2, 3), repeat=2):
        if a < 0 or a == 0 and b <= 0 or s.gcd(a, b) != 1:
            continue
        delta = s.Poly(h.xreplace({x: x + a * t, y: y + b * t}) - h, t)
        if delta.degree() != 2 or not delta.nth(1):
            continue
        step = s.cancel(-delta.nth(1) / delta.nth(2))
        if not step.is_polynomial(x, y):
            continue
        op = ("step", s.expand(x + a * step), s.expand(y + b * step))
        if op in found or residual(op, h) != 0:
            continue
        found.add(op)
        yield op


def flow_from(h):
    return ("flow", h.diff(y), -h.diff(x))


def exact_shift(h, distance):
    """Solve for the missing ordinate by polynomial elimination."""
    poly = s.Poly(h.xreplace({x: x + distance, y: t}) - h, t)
    if poly.degree() != 1 or poly.LC().free_symbols:
        raise ValueError("No unique global polynomial ordinate")
    update = ("step", x + distance, s.expand(-poly.nth(0) / poly.LC()))
    if residual(update, h) != 0:
        raise ArithmeticError("Invalid transport")
    return update


def equivalent(a, b):
    # Affine renormalisation of a scalar observable is intentionally narrow.
    return primitive(a - a.subs({x: 0, y: 0})) == primitive(b - b.subs({x: 0, y: 0}))


def refine(laws, degree=4):
    """The sampled kernel contains the exact kernel. Each witness lowers dimension."""
    points = [(0, 0)]
    path = []
    while True:
        candidates = invent(laws, degree, tuple(points))
        path.append(len(candidates))
        for h in candidates:
            witness = disprove(laws, h)
            if witness is not None:
                points.append(witness[:2])
                break
        else:
            return candidates, points, path
        if len(path) > 1 and path[-1] >= path[-2]:
            raise ArithmeticError("Counterexample did not lower dimension")


def action(law, h):
    """Classify the operator on an observable modulo constants."""
    value = residual(law, h)
    if law[0] == "step":
        value += h
    ratio = (
        s.Poly(value, x, y).coeff_monomial(s.Poly(h, x, y).monoms()[0])
        / s.Poly(h, x, y).LC()
    )
    offset = s.expand(value - ratio * h)
    if offset.free_symbols:
        return None
    return str(ratio), str(offset)

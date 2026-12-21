"""Local alternatives under point observations and global moment constraints."""

from fractions import Fraction as F
from math import factorial

import sympy as s


def jet(p, u, order):
    return sum(
        F(c) * F(u) ** (j - order) * F(factorial(j), factorial(j - order))
        for j, c in enumerate(p)
        if j >= order
    )


def integral(p, a, b, moment=0):
    return sum(
        F(c) * (F(b) ** (i + 1) - F(a) ** (i + 1)) / (i + 1)
        for i, c in enumerate(p, moment)
    )


def synthesize(center, observed, order=1, smooth=1, moments=1):
    """Construct a piece supported in a sample gap on [0,1].
    A target already directly measured must never receive a countermodel.
    """
    center = F(center)
    points = {F(v) for v in observed}
    if (
        not 0 < center < 1
        or not 0 <= order <= smooth <= 4
        or not 0 <= moments <= 6
        or any(not 0 <= i <= 1 for i in points)
    ):
        raise ValueError("Outside supported compact interval")
    if center in points:
        raise ValueError("Target directly observed")
    width = min(abs(i - center) for i in points | {F(0), F(1)})
    u = s.Symbol("u")
    # Force zero boundary jets. Solve for a polynomial multiplier of growing degree.
    basis = (1 - u * u) ** (smooth + 1)
    for degree in range(order, order + moments + 3):
        terms = [s.Poly(basis * u**i, u) for i in range(degree + 1)]
        rows = [[v.nth(j) for v in terms] for j in range(smooth + 1)]
        rhs = [
            s.Rational(width) ** order / factorial(order) if j == order else 0
            for j in range(smooth + 1)
        ]
        for k in range(moments):
            rows.append(
                [
                    sum(
                        2 * v.nth(i) / s.Integer(i + k + 1)
                        for i in range(k % 2, v.degree() + 1, 2)
                    )
                    for v in terms
                ]
            )
            rhs.append(0)
        result = s.linsolve((s.Matrix(rows), s.Matrix(rhs)))
        if result is s.EmptySet:
            continue
        vector = next(iter(result))
        poly = sum(
            (t.as_expr() * v for t, v in zip(terms, vector, strict=True)), s.Integer(0)
        )
        poly = s.Poly(poly.subs({v: 0 for v in poly.free_symbols - {u}}), u)
        p = [F(poly.nth(i)) for i in range(poly.degree() + 1)]
        verify(p, center, width, points, order, smooth, moments)
        return width, p
    raise ValueError("Bound exhausted")


def verify(p, center, width, points, order, smooth, moments):
    if (
        width <= 0
        or center - width < 0
        or center + width > 1
        or any(abs(z - center) < width for z in points)
    ):
        raise ArithmeticError("Support")
    for k in range(smooth + 1):
        if jet(p, -1, k) or jet(p, 1, k) or jet(p, 0, k) / width**k != int(k == order):
            raise ArithmeticError("Derivative mismatch")
    # Expand t^k in the original coordinate, independently of the synthesis rows.
    from math import comb

    for k in range(moments):
        if sum(
            comb(k, j) * center ** (k - j) * width ** (j + 1) * integral(p, -1, 1, j)
            for j in range(k + 1)
        ):
            raise ArithmeticError("Moment changed")


def density(p, width):
    """Turn a zero-mass patch into a perturbation of the uniform density."""
    if integral(p, -1, 1) or not any(p):
        raise ValueError("Mass or degeneracy")
    scale = 1 / (2 * sum(map(abs, p)))
    delta = width * scale * integral(p, -1, 0)
    if not delta:
        raise ValueError("No change to the requested cumulative probability")
    return scale, delta

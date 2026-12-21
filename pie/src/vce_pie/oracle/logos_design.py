"""Compose recovered laws in a polynomial algebra. No fallback differentiator."""

import re
from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import product
from math import gcd, isqrt
from random import Random

import sympy as sp

from .sampling_page import page

s, c = sp.symbols("s c")


def apply(rules, f, k):
    if not rules:
        raise ValueError("No rule evidence")

    def slope(z):
        if z == s or z == c:
            op, m = rules.atom("sin" if z == s else "cos", k)
            return m * {"sin": s, "cos": c}[op]
        if z.is_number:
            return 0
        if z.is_Add:
            return sum(slope(t) for t in z.args)
        if z.is_Mul:
            a, b = z.as_coeff_Mul()
            if a != 1:
                return a * slope(b)
            u = z.args[0]
            v = sp.Mul(*z.args[1:])
        elif z.is_Pow and z.exp.is_Integer and 2 <= z.exp <= 8:
            u, v = z.base, z.base ** (z.exp - 1)
        else:
            raise ValueError("Unlicensed expression")
        return rules.combine(u, v, slope(u), slope(v))

    return sp.expand(slope(f))


@dataclass(frozen=True)
class Problem:
    u: tuple
    v: tuple
    k: int
    r: int
    h: int
    p: Q
    q: Q
    offset: Q
    radius: Q


def derive(rules, u, v, k):
    f = (u[0] * s + u[1] * c) * (v[0] * s + v[1] * c)
    deriv = sp.Poly(apply(rules, f, k), s, c)
    r = int(deriv.coeff_monomial(c * c))
    h = Q(int(deriv.coeff_monomial(s * c)), 2)
    if (
        h.denominator != 1
        or sp.expand(deriv.as_expr() - r * (c * c - s * s) - int(h) * 2 * s * c) != 0
    ):
        raise ArithmeticError("Unsupported harmonics")
    mapping = {}
    for op, name in (("sin", "p"), ("cos", "q")):
        out, m = rules.atom(op, 2 * k)
        mapping[name] = Q(r if out == "cos" else int(h), m)
    p, q = mapping["p"], mapping["q"]
    offset = u[1] * v[1] - q
    a = p * p + q * q
    radius = Q(isqrt(a.numerator), isqrt(a.denominator))
    if radius**2 != a or not all((r, h, p, q, offset)) or abs(offset) >= radius:
        return None
    return Problem(u, v, k, r, int(h), p, q, offset, radius)


def design(rules, seed, k=None):
    rng = Random(seed)
    k = k or rng.choice((1, 2, 3, 4, 5))
    if k not in range(1, 6):
        raise ValueError("Frequency")
    pairs = [
        (a, b) for a, b in product(range(1, 9), range(-8, 9)) if b and gcd(a, b) <= 2
    ]
    rng.shuffle(pairs)
    for u, v in product(pairs, pairs):
        if u == v or max(*map(abs, u), *map(abs, v)) > 8:
            continue
        if (a := design_norm(u, v)) != isqrt(a) ** 2:
            continue
        result = derive(rules, u, v, k)
        if result:
            return result
    raise ValueError("No admissible product")


def design_norm(u, v):
    return sum(t * t for t in u) * sum(t * t for t in v)


def parse(text):
    m = re.fullmatch(
        "让学生(判断|解释)导数相同的函数是否一定相同(?:，频率([1-5]))?。?", text.strip()
    )
    if not m:
        raise ValueError("可指定频率 1 至 5，暂不接受其他限制。")
    return int(m[2]) if m[2] else None


def linear(ab, k):
    a, b = ab
    return f"{a} sin({k}x) {'+' if b > 0 else '-'} {abs(b)} cos({k}x)"


def student(t):
    d, _, put = page("Mathematical Methods   /   Comparing curves")
    put(89, "All angles are in radians. For real x let")
    put(126, "U(x) = " + linear(t.u, t.k), 13, True, 65)
    put(153, "V(x) = " + linear(t.v, t.k), 13, True, 65)
    put(185, "F(x) = U(x) V(x).", 13, True, 65)
    put(
        228,
        f"(a) Find R and S such that F'(x) = R cos({2 * t.k}x) + S sin({2 * t.k}x) for all x.   [3]",
    )
    put(249, "Show your reasoning. You may use any valid method.", left=63)
    put(
        365, f"(b) Let G(x) = p sin({2 * t.k}x) + q cos({2 * t.k}x), with p and q real."
    )
    put(
        386,
        "Find the unique pair (p, q) for which F - G is constant. Prove uniqueness.   [3]",
        left=63,
    )
    put(
        505,
        "(c) A student argues that equal derivatives force the two functions to be identical.",
    )
    put(
        526,
        "Evaluate this claim for your pair by determining F(x) - G(x) exactly.   [2]",
        left=63,
    )
    put(
        635,
        f"(d) On the interval 0 <= x < pi/{t.k}, for which real values of m does F(x) = m have",
    )
    put(
        656,
        "exactly two distinct solutions? Explain what happens at each boundary value.   [3]",
        left=63,
    )
    put(
        784,
        "Research draft     /     11 marks     /     Use extra working paper as needed.",
        9,
    )
    raw = d.tobytes(no_new_id=True)
    d.close()
    return raw


def teacher(t):
    d, _, put = page("Comparing curves   /   Worked solution")
    a, b = t.u
    e, f = t.v
    k = t.k
    lines = [
        f"Write s = sin({k}x), c = cos({k}x). Coefficients below follow the order s^2, sc, c^2.",
        "(a)   Two routes to the same derivative",
        f"U' = {a * k}c - ({b * k})s,   V' = {e * k}c - ({f * k})s.   [1]",
        f"F' = U'V + UV'. Its coefficients are {(-t.r, 2 * t.h, t.r)}.   [1]",
        f"Using c^2 - s^2 and 2sc gives R = {t.r}, S = {t.h}.   [1]",
        f"Alternatively expand F first. Its coefficients are {(a * e, a * f + b * e, b * f)}.",
        "Award the two method marks for expansion and a valid double-angle reduction with differentiation.",
        "(b)   Matching the two independent components",
        "F - G is constant exactly when the derivatives agree on the real line.   [1]",
        f"Match {2 * k}p = {t.r} and {-2 * k}q = {t.h}. Thus (p, q) = ({t.p}, {t.q}).   [1]",
        f"The two coefficients are forced by evaluating at x = 0 and pi/{4 * k}.   [1]",
        "(c)   The missing constant",
        f"Evaluate at x = 0. F(0) = {b * f} and G(0) = {t.q}.   [1]",
        f"F - G = {t.offset} everywhere. The claim fails because this is nonzero.   [1]",
        "(d)   Count intersections over one complete cycle",
        f"The amplitude is sqrt(p^2 + q^2) = {t.radius} about the level {t.offset}.   [1]",
        f"One full cycle with the last endpoint excluded gives two roots for {t.offset - t.radius} < m < {t.offset + t.radius}.   [1]",
        "Each extremal level is attained once. Outside the closed range there are no solutions.   [1]",
        "Accept equivalent arguments. Record correct later work on earlier values separately.",
        "Ask which one point would settle equality after the derivatives have been matched.",
        "Local checks only. Teacher review, curriculum fit and originality clearance pending. HOLD.",
    ]
    for i, line in enumerate(lines):
        put(90 + 33 * i, line, 10, line.startswith(("(", "Local")))
    data = d.tobytes(no_new_id=True)
    d.close()
    return data


def publish(rules, seed, k=None):
    from .logos_verify import solve

    t = design(rules, seed, k)
    data = student(t)
    r = solve(data)
    if (
        r["pair"] != (t.p, t.q)
        or r["offset"] != t.offset
        or r["slope"] != (t.r, t.h)
        or r["radius"] != t.radius
        or r["factors"] != (t.u, t.v)
        or r["k"] != t.k
    ):
        raise ArithmeticError("Printed task differs from proof")
    return data, teacher(t), r

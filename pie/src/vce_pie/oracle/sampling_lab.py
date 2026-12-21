"""Synthesis of a transport law, a polynomial lift and an invisible perturbation."""

from functools import lru_cache
from itertools import combinations
from random import Random

import sympy as s

from .eureka import exact_shift, invent, residual, x, y


def measure(f, goal):
    half = s.Rational(1, 2)
    return s.simplify(
        {
            "position": lambda: f.subs(x, half),
            "velocity": lambda: f.diff(x).subs(x, half),
            "mean": lambda: s.integrate(f, (x, 0, 1)),
            "net": lambda: f.subs(x, 1) - f.subs(x, 0),
        }[goal]()
    )


def invisible(goal, band=3, extra=()):
    """Find a lowest-band simple countermodel subject to visible anchors.
    Each atom is one-periodic and vanishes at t=0.
    """
    atoms = []
    for n in range(1, band + 1):
        atoms.extend([s.cos(2 * s.pi * n * x) - 1, s.sin(2 * s.pi * n * x)])
        for count in range(1, min(4, len(atoms)) + 1):
            for subset in combinations(atoms, count):
                constraints = [[f.diff(x).subs(x, 0) for f in subset]]
                constraints.extend([[measure(f, g) for f in subset] for g in extra])
                for v in s.Matrix(constraints).nullspace():
                    mode = s.expand(sum(a * b for a, b in zip(v, subset, strict=True)))
                    if measure(mode, goal) != 0:
                        return mode, n
    return None


@lru_cache(maxsize=1)
def grammar():
    # Canonical coefficient vectors avoid expanding the same expression many times.
    pool = {(0, 1, 0), (1, 0, 0)}
    for _ in range(3):
        previous = tuple(pool)
        for a, b, c in previous:
            for d, e, f in previous:
                pool.update([(a + d, b + e, c + f), (a - d, b - e, c - f)])
                if not c * f and not (b * f + c * e):
                    pool.add((a * d, a * e + b * d, a * f + b * e + c * d))
    return tuple(sorted(pool))


def design(seed, goal, extra=()):
    if goal not in {"velocity", "position", "mean"} or goal in extra:
        raise ValueError("Unsupported or directly observed objective")
    rng = Random(seed)
    # Build a program for a displacement law from operations on the time coordinate.
    # Prefer a non-monotone law and an interior reversal of the motion.
    programs = list(grammar())
    rng.shuffle(programs)
    for a, b, c in programs:
        if not c:
            continue
        heights = tuple(a + b * j + c * j * j for j in range(3))
        if (
            0 in heights
            or max(map(abs, heights)) > 5
            or not min(heights) < 0 < max(heights)
        ):
            continue
        if (heights[1] - heights[0]) * (heights[2] - heights[1]) >= 0:
            continue
        g = a + b * x + c * x**2
        op = ("step", x + 1, y + g)
        candidates = invent((op,), 3)
        if not candidates:
            continue
        h = candidates[0]
        if h.diff(y) == 0 or h.diff(y).free_symbols:
            continue
        p = s.expand(-h.subs(y, 0) / h.diff(y))
        if exact_shift(h, 1) != op or residual(("flow", 1, p.diff(x)), h):
            raise ArithmeticError("Joint invariant failed")
        result = invisible(goal, extra=extra)
        if not result:
            raise ValueError("No counterexample within search budget")
        mode, band = result
        return {
            "heights": heights,
            "h": h,
            "p": p,
            "g": g,
            "goal": goal,
            "mode": mode,
            "band": band,
            "answer": measure(p, goal),
            "change": measure(mode, goal),
            "extra": tuple(extra),
        }
    raise ValueError("No readable physical law")

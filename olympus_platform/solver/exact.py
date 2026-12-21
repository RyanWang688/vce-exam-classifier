"""Exact values without sympy's nsimplify surprises.

`sp.nsimplify` is meant for floats, but on some exact rationals it returns a different number in a strange form:
`nsimplify(Rational(1561, 5))` gives `50000000*2**(68/113)*3**(47/113)*5**(71/113)*7**(64/113)/3176523`, which
is only approximately 1561/5. In a sweep of 9438 rationals, 59 were changed this way. That made a correct MC
key unconfirmable (seed 490 A11). An exact value is therefore returned unchanged. A float is converted to a
short closed form only when that form is simple and numerically equal; otherwise it becomes the rational the
decimal denotes.
"""

from __future__ import annotations

import sympy as sp

MAX_OPS = 6


def exact(v):
    v = sp.sympify(v)
    if not v.has(sp.Float):
        return v
    guess = sp.nsimplify(v)
    if not guess.has(sp.Float) and sp.count_ops(guess) <= MAX_OPS:
        if not v.free_symbols:
            fv, fg = complex(v), complex(guess)
            if abs(fv - fg) <= 1e-9 * max(1.0, abs(fv)):
                return guess
        elif sp.simplify(guess - sp.nsimplify(v, rational=True)).is_zero is not False:
            return guess
    return sp.nsimplify(v, rational=True)

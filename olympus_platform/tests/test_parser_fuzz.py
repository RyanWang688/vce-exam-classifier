"""Seeded fuzz of the student answer parser (a small, fast slice of the overnight fuzzers, ADR-0015).

Round trip: a random expression written the way students type it must read back as the same value. Wrong answers
(sign, factor, offset, argument changes) must never be judged equal to the key. Unreadable is allowed (the part goes
to the teacher); a misread or a false acceptance is not.
"""

from __future__ import annotations

import random
import re
import unittest

import sympy as sp

from olympus_platform.grading.answers import equivalent, parse_answer

x = sp.Symbol("x")
FN = (sp.sin, sp.cos, sp.tan, sp.exp, sp.log, sp.sqrt)


def _atom(r):
    c = r.random()
    if c < 0.4:
        return x
    if c < 0.7:
        return sp.Integer(r.randint(1, 9))
    if c < 0.85:
        return sp.Rational(r.randint(1, 9), r.randint(2, 9))
    return sp.pi


def _gen(r, d):
    if d == 0 or r.random() < 0.25:
        return _atom(r)
    op = r.choice(["add", "sub", "mul", "div", "pow", "fn", "fn", "neg"])
    a = _gen(r, d - 1)
    if op == "fn":
        return r.choice(FN)(_gen(r, d - 1))
    if op == "neg":
        return -a
    if op == "pow":
        return a ** r.randint(2, 3)
    b = _gen(r, d - 1)
    return {"add": a + b, "sub": a - b, "mul": a * b, "div": a / b if b != 0 else a}[op]


def _styles(e):
    s = sp.sstr(e)
    t = s.replace("**", "^")
    u = re.sub(r"(?<=\d)\*(?=[a-z(])", "", t)
    u = re.sub(r"(?<=[\w)])\*(?=\()", "", u)
    return [s, t, u, u.replace("exp(", "e^(").replace("log(", "ln("), re.sub(r"([+\-*/])", r" \1 ", u), "y = " + u]


def _same(a, b):
    try:
        if sp.simplify(a - b) == 0:
            return True
    except Exception:  # noqa: BLE001, S110 - fall through to sampling
        pass
    for v in (sp.Rational(3, 7), sp.Rational(5, 4)):
        try:
            va, vb = complex(sp.N(a.subs(x, v), 30)), complex(sp.N(b.subs(x, v), 30))
        except (TypeError, ValueError):
            return None
        if abs(va - vb) > 1e-12 * max(1, abs(vb)):
            return False
    return True


class ParserFuzz(unittest.TestCase):
    def test_round_trip_never_misreads(self):
        r = random.Random(20261222)
        misread = []
        for _ in range(60):
            e = _gen(r, 3)
            if e.has(sp.zoo, sp.nan):
                continue
            for st in _styles(e):
                a = parse_answer(st)
                if a is not None and a.kind == "expr" and _same(a.value, e) is False:
                    misread.append((st, str(a.value)))
        self.assertEqual(misread, [])

    def test_wrong_answers_never_accepted(self):
        r, pick = random.Random(7), random.Random(11)
        accepted = []
        for _ in range(60):
            e = _gen(r, 3)
            if e.has(sp.zoo, sp.nan):
                continue
            for m in (-e, 2 * e, e + sp.Rational(1, 7), e.subs(x, x + 1)):
                try:
                    if sp.simplify(m - e) == 0:
                        continue
                except Exception:  # noqa: BLE001, S112 - skip mutants sympy cannot decide
                    continue
                k, w = parse_answer(pick.choice(_styles(e))), parse_answer(pick.choice(_styles(m)))
                if k is not None and w is not None and equivalent(w, k):
                    accepted.append((str(e), str(m)))
        self.assertEqual(accepted, [])


if __name__ == "__main__":
    unittest.main()

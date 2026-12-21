import unittest

import sympy as s
from vce_pie.oracle.denotation import decide, parse


class Semantics(unittest.TestCase):
    def test_lost_domain(self):
        expr = parse("sqrt(2x - 6)/sqrt(2x - 6)")
        self.assertEqual(expr.value, 1)
        self.assertEqual(expr.domain, s.Interval.open(3, s.oo))
        for text in (
            "sqrt(x) + unknown",
            "x^10000",
            "2**6",
            "x.__class__",
            "sqrt(x*x)",
            "x//2",
        ):
            with self.assertRaises(ValueError):
                parse(text)

    def test_collision(self):
        with self.assertRaises(ValueError):
            decide("Find the derivative of x^2.", ["2x", "x + x", "0", "x", "1"])

    def test_affine_transport(self):
        for shift in range(1, 10):
            opts = [f"x {op} {shift}" for op in (">", ">=", "<", "<=")] + ["x > 0"]
            for den, expected in [("1/", 0), ("", 1)]:
                task = f"What is the real domain of f(x) = {den}sqrt(3x - {3 * shift})?"
                self.assertEqual(decide(task, opts), expected)

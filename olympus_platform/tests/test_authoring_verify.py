"""Authoring verifier: the safe SymPy namespace and answer comparison (defects found in the exam runs)."""

import unittest

import sympy as sp

from olympus_platform.authoring import safe_math as SM
from olympus_platform.authoring.pipeline import close_decimal, places_of, same_math


class SafeMath(unittest.TestCase):
    def test_round_of_symbolic_normal_tail(self):
        v = SM.evaluate("round(Rational(1,2)*erfc(sqrt(2)), 4)", {})
        self.assertAlmostEqual(float(v), 0.0228, places=4)

    def test_binomial_tail_with_sum(self):
        v = SM.evaluate("1 - Sum(binomial(20, k)*Rational(4,5)**k*Rational(1,5)**(20-k), (k, 0, 15)).doit()", {})
        self.assertAlmostEqual(float(v), 0.6296, places=3)

    def test_unsafe_text_refused(self):
        for bad in ("__import__('os')", "lambda x: x", "[k for k in range(3)]", "open('f')"):
            with self.assertRaises((SM.UnsafeText, SyntaxError, TypeError, ValueError)):
                SM.evaluate(bad, {})

    def test_interval_open_allowed(self):
        self.assertEqual(SM.evaluate("Interval.open(0, 1)", {}), sp.Interval.open(0, 1))


class Compare(unittest.TestCase):
    def test_confidence_interval_pair_vs_interval(self):
        self.assertTrue(close_decimal(sp.Tuple(sp.Float("0.772"), sp.Float("0.868")), sp.Interval(0.7724, 0.8676), 3))
        self.assertFalse(close_decimal(sp.Tuple(0.772, 0.868), sp.Interval(0.7724, 0.8776), 3))

    def test_rounded_answer_compared_at_its_places(self):
        self.assertEqual(places_of("0.83", "0.8276"), 2)
        self.assertTrue(close_decimal(sp.Float("0.83"), sp.Float("0.8276"), 2))

    def test_sets_order_free(self):
        self.assertTrue(same_math(sp.FiniteSet(0, sp.pi / 3), [sp.pi / 3, 0]))


if __name__ == "__main__":
    unittest.main()

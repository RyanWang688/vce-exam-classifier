"""Points whose coordinates contain brackets (found when Exam 1 Q8's key '(1/k, -log(k) - 1)' could not be read)."""

import unittest

import sympy as sp

from olympus_platform.grading.answers import parse_answer


class PointsWithFunctions(unittest.TestCase):
    def test_coordinates_with_function_calls(self):
        k = sp.Symbol("k")
        a = parse_answer("(1/k, -log(k) - 1)")
        self.assertIsNotNone(a)
        self.assertEqual(a.value, (1 / k, -sp.log(k) - 1))
        self.assertEqual(parse_answer("(2, -log(3) - 1)").value, (2, -sp.log(3) - 1))
        self.assertEqual(parse_answer("(2, sin(pi/6))").value, (2, sp.Rational(1, 2)))
        self.assertEqual(parse_answer("{log(2), 3}").value, (sp.log(2), 3))

    def test_products_and_ambiguities_unchanged(self):
        x = sp.Symbol("x")
        self.assertEqual(parse_answer("(x+1)(x-2)").value, (x + 1) * (x - 2))
        self.assertIsNone(parse_answer("(1, 2), (3, 4)"))
        self.assertEqual(parse_answer("(1/2, 3)").value, (sp.Rational(1, 2), 3))


if __name__ == "__main__":
    unittest.main()

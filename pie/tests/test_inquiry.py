import unittest

try:
    import pymupdf as pymupdf
    import sympy as sympy
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Needs PDF and algebra runtime") from exc

from vce_pie.oracle.genesis import design, issue, student
from vce_pie.oracle.inquiry import challenge, solve


class Investigation(unittest.TestCase):
    def test_unique(self):
        q = design(3, ("I", -2, 2), ["f", "f'"], 10)
        _page, notes, result = issue(q)
        self.assertEqual(result["initial"]["base"]["target"], "44/3")
        self.assertEqual(result["prior"]["state"], "ambiguous")
        self.assertEqual(len(result["deletions"]), 3)
        with self.assertRaises(ValueError):
            challenge(notes)
        q["weights"] *= 2
        with self.assertRaises(ArithmeticError):
            issue(q)

    def test_ambiguity(self):
        with self.assertRaises(ValueError):
            design(2, ("f", 0), ["f'"], 2)
        facts = [("f(1)", 1), ("f(1)", 2)]
        self.assertEqual(solve(2, facts, "f'(1)")["state"], "conflict")
        q = design(3, ("I", -2, 2), ["f", "f'"], 10)
        q["last"] = q["target"]
        with self.assertRaises(ValueError):
            challenge(student(q))

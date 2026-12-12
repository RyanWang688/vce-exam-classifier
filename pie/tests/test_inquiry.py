import unittest

try:
    from vce_pie.oracle.genesis import design, issue, student
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Needs PDF and algebra runtime") from exc

from vce_pie.oracle.inquiry import challenge, solve
from vce_pie.oracle.probes import propose


class Investigation(unittest.TestCase):
    def test_policy_ambiguity(self):
        facts = [("f(-1)", 0), ("f(1)", 4)]
        self.assertEqual(propose(2, facts, "f'(0)", "17")["compatible"], [])
        r = propose(2, facts, "f'(0)", "2")
        self.assertEqual(len(r["compatible"]), 4)
        self.assertEqual(r["certificate"]["state"], "ambiguous")
        self.assertLess(r["selected"]["worst"], 4)

    def test_inverse(self):
        args = (3, ("f'", 0), ["f"], 10)
        with self.assertRaises(ValueError):
            design(*args)
        q = design(*args, inverse=True)
        self.assertTrue(any("/" in str(x) for _, x in q["ops"]))
        issue(q)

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

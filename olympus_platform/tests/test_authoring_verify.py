"""Authoring verifier: the safe SymPy namespace and answer comparison (defects found in the exam runs)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sympy as sp

from olympus_platform.authoring import pipeline as PL
from olympus_platform.authoring import render as RD
from olympus_platform.authoring import safe_math as SM
from olympus_platform.authoring.pipeline import close_decimal, places_of, same_math


class SafeMath(unittest.TestCase):
    def test_round_of_symbolic_normal_tail(self):
        v = SM.evaluate("round(Rational(1,2)*erfc(sqrt(2)), 4)", {})
        self.assertAlmostEqual(float(v), 0.0228, places=4)

    def test_inverse_normal_with_erfinv(self):
        """Exam 2 slot B3: an inverse-normal key was read as an unknown symbol, so a correct solver answer disagreed."""
        v = SM.evaluate("Rational(9,10) + Rational(3,200)*sqrt(2)*erfinv(2*Rational(1,100)-1)", {})
        self.assertFalse(v.free_symbols)
        self.assertTrue(close_decimal(v, SM.evaluate("0.8651", {})))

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


GOOD = {"verdict": "accept", "curriculum_fit": "in_scope", "technology_fit": "fits", "mathematically_sound": True,
        "answer_leak_in_student_text": False, "mc_single_correct": "not_applicable", "required_changes": [], "issues": []}


class Recheck(unittest.TestCase):
    """A stored attempt judged again keeps every gate: verification, independent solution, quality review."""

    def run_it(self, solver="0.8651", review=GOOD, stored_solver=True):
        part = {"label": "a", "marks": 1, "answer_sympy": "0.8651"}
        old = {"id": "S-old", "item": {"kind": "extended_response", "definitions": [], "parts": [part]}}
        if stored_solver:
            old["solver"] = {"model": "m", "answers": {"answers": [{"label": "a", "answer_sympy": solver}], "choice": ""}}
        slot = PL.Slot("S", "extended_response", 1, "cas", [], "standard", "")
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(PL, "verify", return_value={"ok": True, "findings": [], "parts": {"a": "cas_verified"}}), \
                mock.patch.object(PL, "review", return_value={"data": review, "cost": 0.04, "model": "m"}) as rv:
            rec = PL.recheck(None, slot, old, Path(d))
            logged = [json.loads(x) for x in (Path(d) / "attempts.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["recheck_of"] for x in logged], ["S-old"])
        return rec, rv.call_count

    def test_accepted_only_after_review(self):
        rec, calls = self.run_it()
        self.assertEqual((rec["status"], calls, rec["cost"]), ("ACCEPTED", 1, 0.04))

    def test_review_refusal_rejects(self):
        rec, _ = self.run_it(review={**GOOD, "verdict": "revise", "required_changes": ["fix it"]})
        self.assertEqual((rec["status"], rec["findings"]), ("REJECTED", ["review: fix it"]))

    def test_solver_disagreement_or_absence_rejects_without_review(self):
        for kw in ({"solver": "0.8700"}, {"stored_solver": False}):
            rec, calls = self.run_it(**kw)
            self.assertEqual((rec["status"], calls), ("REJECTED", 0))


class Figure(unittest.TestCase):
    """Exam 2 printed axes without curves: the author listed rules, the renderer looked up names and skipped silently."""

    def item(self, *functions):
        return {"stem": "S", "kind": "extended_response", "parts": [],
                "definitions": [{"name": "D", "variable": "t", "expr": "5 + 3*cos(pi*t/6)", "domain": "R"}],
                "figure": {"show": True, "functions": list(functions), "x_min": 0, "x_max": 12, "y_min": 0, "y_max": 10,
                           "caption": "when a = 2"}}

    def test_name_or_rule_draws_the_same_labelled_curve(self):
        a, b = RD.figure_svg(self.item("D")), RD.figure_svg(self.item("5+3*cos(pi*x/6)"))
        self.assertEqual(a, b)
        self.assertIn("<polyline", a)
        self.assertIn("y = D(t)", a)

    def test_any_undrawable_function_is_refused(self):
        for bad in ("nonsense(", "100 + x", "k*x"):
            self.assertIsNone(RD.figure_svg(self.item("D", bad)))

    def test_solver_and_reviewer_see_the_caption(self):
        self.assertIn("when a = 2", PL.student_view(self.item("D")))

    def test_subscripted_function_keeps_its_argument(self):
        self.assertEqual(RD._subscript_calls("f_a(x) $f_a(x) + e^sqrt(x)$"), "f_a(x) $f_a (x) + e^sqrt(x)$")


if __name__ == "__main__":
    unittest.main()

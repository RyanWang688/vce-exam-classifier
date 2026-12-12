import importlib.util
import itertools
import unittest
from fractions import Fraction as F


@unittest.skipUnless(importlib.util.find_spec("typst"), "requires publishing runtime")
class Design(unittest.TestCase):
    def test_stationary_and_coordinates(self):
        import sympy as s
        from vce_pie.oracle.architect import worlds

        t = s.Symbol("t")
        for w in worlds(False):
            v = w.sign * s.prod(t - r for r in w.factors)
            primitive = s.Poly(v, t).integrate()
            self.assertEqual(
                tuple(
                    primitive.eval(b) - primitive.eval(a)
                    for a, b in zip(w.times, w.times[1:])
                ),
                w.changes,
            )
            self.assertEqual(sum(m % 2 for m in s.roots(v, t).values()), len(w.turns))

    def test_critical_levels(self):
        from vce_pie.oracle.architect import worlds

        # Reconstruct with independent subinterval quadrature. Count hits on half-open legs.
        for w in worlds(True)[::11]:
            stops = [F(0)]
            for x, y in zip(w.knots, w.knots[1:]):
                stops.append(stops[-1] + F(3 * x + y, 8) + F(x + 3 * y, 8))
            self.assertEqual(tuple(stops[t] for t in w.times), w.levels)
            for h in set(w.levels) | {F(0), F(1, 4)}:
                count = int(stops[-1] == h) + sum(
                    x <= h < y or y < h <= x for x, y in itertools.pairwise(stops)
                )
                self.assertEqual(count, w.hits(h))

    def test_visible_change(self):
        from dataclasses import replace

        from vce_pie.oracle.architect import Brief, edition, linear, search
        from vce_pie.oracle.architect_visible import read_rates

        a = search(Brief("B", ("sample", "level"), 12, 5, True, 2))[0]
        b = replace(a, w=linear((3, *a.w.knots[1:])))
        self.assertNotEqual(
            read_rates(edition(a)["student"][1])[0][1:],
            read_rates(edition(b)["student"][1])[0][1:],
        )
        self.assertNotIn("<-", edition(a)["teacher"][0])

    def test_competition(self):
        from vce_pie.oracle.architect import Brief, options, search

        bad = Brief("B", ("balance",), 6, 3, True, 1, conditions=("closed",))
        self.assertIsNone(search(bad)[0])
        plan, counts = search(Brief("A", ("distance",), 1, 1, True, 2))
        self.assertGreater(counts["collision"], 0)
        self.assertEqual(len({v for v, _ in options(plan.w)}), 5)
        with self.assertRaises(ValueError):
            search(Brief("A", ("distance",), 1, 1, True, 2, 2028))

    def test_mixture(self):
        from vce_pie.oracle.mixture_design import infer

        self.assertIsNone(infer(("reverse", "tie")))
        for goal in ("reverse", "tie"):
            z = infer((goal,))
            a, b, c, d = z.rates
            u, _v = z.weights
            x, y = z.pooled
            self.assertEqual(x == y, goal == "tie")
            self.assertTrue(a > c and b > d and x <= y)
            self.assertEqual(z.threshold() * a + (1 - z.threshold()) * b, y)
            self.assertEqual(x, F(int(100 * u * a) + int(100 * (1 - u) * b), 100))

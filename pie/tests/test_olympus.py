import unittest
from fractions import Fraction as F

from vce_pie.oracle.olympus import Probe, choices, conditional, inverse
from vce_pie.oracle.olympus_books import crosscheck, edition, select
from vce_pie.oracle.olympus_transfer import closure, discover, publish
from vce_pie.oracle.olympus_visible import solve


class Olympus(unittest.TestCase):
    def test_insufficient_transfer(self):
        a = Probe("a", "", (0, 0, 1))
        b = Probe("b", "", (0, 1, 0))
        self.assertFalse(list(inverse((1, 2, 3), [a, b, Probe("c", "", (2, 2, 1))])))

    def test_program_search(self):
        rows = [[2, 4, 6, 1, 3, 5, 7], [3, 3, 6, 6, 1, 1, 4], [1, 2, 3, 1, 2, 3, 2]]
        with self.assertRaises(ValueError):
            discover(rows, 3, 4, 2)
        k, _obs, target, sets = discover(rows, 3, 4, 3)
        self.assertEqual({k}, set.intersection(*map(set, sets)))
        self.assertEqual(target.values[k - 1], 3)
        for i in range(3):
            keep = set.intersection(*(set(s) for j, s in enumerate(sets) if i != j))
            self.assertGreater(len({target.values[x - 1] for x in keep}), 1)
        self.assertIn("student", publish(rows, 3, 4, 3))
        outputs = [o.values for o in closure(rows, 3)]
        self.assertEqual(len(outputs), len(set(outputs)))
        for bad in ([[1] * 4, [0] * 4], [[1] * 4, [True] * 4], [[1] * 4, [1] * 3]):
            with self.assertRaises(ValueError):
                discover(bad)

    def test_independent_changes(self):
        _, (f, g, a, b, opts, changes) = next(choices(17))
        self.assertEqual(len(set(opts)), 5)
        for side, x, y, val in changes:
            rows = [list(f), list(g)]
            rows[side][x - 1] = y
            left, right = conditional(*rows, a, b)
            self.assertEqual(F(len(left & right), len(right)), val)
            self.assertNotEqual(opts[0], val)

    def test_functionals(self):
        for tag in ["value", "slope", "integral"]:
            plan, mc = select(17, tag)
            self.assertEqual(plan[3].tag, tag)
            self.assertEqual(len(set(mc[-1])), 5)
            crosscheck(plan)
        with self.assertRaises(ValueError):
            select(17, "limit")

    def test_press(self):
        books, _ = edition(17, "auto", 2027)
        self.assertEqual(solve(books["exam-2"][1]), (F(1, 4), "C"))
        with self.assertRaises(ValueError):
            solve(books["transfer"][1])

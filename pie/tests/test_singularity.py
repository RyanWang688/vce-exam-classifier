import unittest
from itertools import product

from vce_pie.oracle.logos import Rules
from vce_pie.oracle.singularity import X, acquire_operation, induce, primitives, sparse
from vce_pie.oracle.singularity_book import Budget, build, designs
from vce_pie.oracle.singularity_tasks import ledger, step


def fixture():
    return Rules(
        (("sin", ("cos", 1)), ("cos", ("sin", -1))), (("u", "v", 1), ("v", "u", 1))
    )


class Singularity(unittest.TestCase):
    def test_evidence(self):
        with self.assertRaises(ValueError):
            induce([(0, 0, 0, 0, 0)], [(1, 1, 1, 1, 1)])
        with self.assertRaises(ValueError):
            acquire_operation(lambda u, v, a, b: u * u * b + a * v)
        with self.assertRaises(ValueError):
            primitives(None, 2, 2, 1)
        for fn in (step, fixture().combine):
            rule = acquire_operation(fn)
            for args in product((-7, 4), repeat=4):
                self.assertEqual(rule(*args), fn(*args))

    def test_non_periodic_term(self):
        r = fixture()
        self.assertIsNone(primitives(r, 2, 2, 1, repair=False))
        self.assertIn(X, primitives(r, 2, 2, 1)[0])
        self.assertIsNone(sparse([(1, 2, 4)], (1, 2, 3), 1))

    def test_replan(self):
        with self.assertRaises(ValueError):
            ledger(3)
        self.assertFalse(designs(Budget(40, 2, 1, False)))
        books, trace = build(Budget(seed=3), fixture())
        self.assertTrue(trace["rejected"])
        self.assertNotIn("game", trace["replay"])
        self.assertEqual(sum(q[2] for q in trace["provenance"]), 40)
        self.assertEqual(set(books), {"student", "teacher"})

    def test_visible(self):
        _, trace = build(Budget(36, 2, 6, False), fixture())
        self.assertEqual(trace["replay"]["game"], ["1/2", "1/2", -6])
        self.assertAlmostEqual(trace["replay"]["density"][1], 0.5)

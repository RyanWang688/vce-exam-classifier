import unittest

try:
    from vce_pie.oracle.eureka import (
        action,
        companions,
        disprove,
        equivalent,
        exact_shift,
        invent,
        refine,
        residual,
        x,
        y,
    )
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Symbolic runtime required") from exc


class Invariants(unittest.TestCase):
    def test_operator(self):
        flow = ("flow", x, -2 * y)
        step = ("step", 2 * x, y / 4)
        self.assertEqual(refine((flow, step))[0], (x**2 * y,))
        self.assertEqual(invent((flow, step), 2), ())
        self.assertTrue(equivalent(4 * x * y + 5, -x * y))
        self.assertFalse(equivalent((x * y) ** 2, x * y))
        self.assertEqual(disprove((step,), y), (0, 1, "-3/4"))

    def test_factor(self):
        op = ("step", y, x + y)
        h = x**2 + x * y - y**2
        self.assertEqual(action(op, h), ("-1", "0"))
        self.assertNotEqual(residual(op, h), 0)
        self.assertEqual(residual(op, h**2), 0)

    def test_reverse(self):
        h = x**2 + y**2
        for rec in companions(h):
            self.assertEqual(residual(rec, h), 0)
        with self.assertRaises(ValueError):
            exact_shift(h, 1)
        self.assertEqual(exact_shift(x**2 - y, 1)[2], 2 * x + y + 1)

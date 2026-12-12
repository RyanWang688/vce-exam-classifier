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


class Sampling(unittest.TestCase):
    def test_claims(self):
        from vce_pie.oracle.harmonics import check_mode

        for expression, expected in [
            ("sin(pi*t)^3", "shift"),
            ("cos(2*pi*t)", "origin"),
            ("sin(2*pi*t)", "slope"),
            ("1-cos(2*pi*t)", "unchanged"),
            ("sin(4*pi*t)-2*sin(2*pi*t)", "witness"),
        ]:
            self.assertEqual(check_mode(expression, "velocity")[0], expected)
        self.assertEqual(check_mode("sin(pi*t)^2", "position")[0], "witness")
        self.assertEqual(
            check_mode("sin(pi*t)^2", "position", ("mean",))[0], "evidence"
        )
        for expr in ["1/t", "cos(t)", "tan(pi*t)", "1/0", "sin(pi*t)**4", "1.0"]:
            with self.assertRaises(ValueError):
                check_mode(expr, "mean")

    def test_visible(self):
        try:
            import pymupdf
        except ModuleNotFoundError:
            self.skipTest("Requires PDF")
        from vce_pie.oracle.sampling_page import design, verify
        from vce_pie.oracle.sampling_reader import solve

        q = design(7, "velocity", ("position", "mean"))
        data, _, r = verify(q)
        self.assertEqual(r["answer"], "5/6")
        with pymupdf.open(stream=data, filetype="pdf") as d:
            page = d[0]
            dot = next(
                k
                for k in page.get_contents()
                if b" c" in d.xref_stream(k) and b"BT" not in d.xref_stream(k)
            )
            raw = d.xref_stream(dot)
            d.update_stream(dot, b"")
            with self.assertRaises(ValueError):
                solve(d.tobytes())
            d.update_stream(dot, b"q 1 0 0 1 0 19 cm " + raw + b" Q")
            self.assertNotEqual(solve(d.tobytes())["answer"], "5/6")
        q["mode"] = q["mode"] * 2
        with self.assertRaises(ArithmeticError):
            verify(q)


class Transfer(unittest.TestCase):
    def test_patch(self):
        from fractions import Fraction as F

        from vce_pie.oracle.jets import density, synthesize, verify

        samples = [F(i, 101) for i in range(102)]
        width, p = synthesize(F(1, 2), samples, moments=5)
        self.assertEqual(width, F(1, 202))
        self.assertEqual(len(p), 10)
        self.assertTrue(density(p, width)[1])
        with self.assertRaises(ValueError):
            synthesize(F(1, 2), samples + [F(1, 2)])
        p[1] += 1
        with self.assertRaises(ArithmeticError):
            verify(p, F(1, 2), width, samples, 1, 1, 5)

    def test_opposite_plots(self):
        from fractions import Fraction as F

        try:
            import pymupdf
        except ModuleNotFoundError:
            self.skipTest("Requires PDF")
        from vce_pie.oracle.density_page import problem, student
        from vce_pie.oracle.density_read import challenge

        c, r, g, k = problem(2, [F(1, 2)])
        pages = [student(c, r, g, v) for v in (k, -k)]
        first, second = map(challenge, pages)
        self.assertEqual(first["cdf"], second["alternative"])
        self.assertNotEqual(first["cdf"], second["cdf"])
        with (
            pymupdf.open(stream=pages[0], filetype="pdf") as a,
            pymupdf.open(stream=pages[1], filetype="pdf") as b,
        ):
            self.assertEqual(a[0].get_text(), b[0].get_text())
            curve = max(a[0].get_contents(), key=lambda obj: len(a.xref_stream(obj)))
            a.update_stream(curve, b"")
            with self.assertRaises(ValueError):
                challenge(a.tobytes())

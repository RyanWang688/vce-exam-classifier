import unittest
from fractions import Fraction

from vce_pie.oracle.discovery import Space, affine, audit, discover, draws


class Discovery(unittest.TestCase):
    def test_bypass(self):
        s = draws(10, 2, True)
        for guard in (False, True):
            q = discover(s, 13, "R", avoid_affine=guard)
            self.assertEqual(affine(s, q["facts"], q["target"]), not guard)
            self.assertGreater(min(map(min, audit(s, q))), 1)
            self.assertEqual(Fraction(q["answer"][0]), Fraction(8, 25))

    def test_abstain(self):
        with self.assertRaises(ValueError):
            discover(draws(8, 3, False), 13, "P")

    def test_rank(self):
        s = Space(
            tuple(range(4)),
            tuple("abcd"),
            ((0, 1, 2, 3), (1, 2, 3, 4), (0, 1, 4, 9), (5, 7, 9, 11)),
            12,
        )
        self.assertTrue(affine(s, (0, 1), 3))
        self.assertFalse(affine(s, (0, 1), 2))


class Publication(unittest.TestCase):
    def test_erase(self):
        try:
            import pymupdf
        except ModuleNotFoundError:
            self.skipTest("Needs PDF runtime")
        from vce_pie.oracle.draw_page import publish
        from vce_pie.oracle.witness import read

        data, notes, result = publish(10, 2, True, "R", 13)
        self.assertEqual(result["other_cell"]["value"], "12/25")
        self.assertEqual(result["extension"]["answer"], "112/225")
        self.assertEqual(sum(result["extension"]["counts"]), 30)
        with self.assertRaises(ValueError):
            read(notes)
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            p = doc[0]
            doc.update_stream(p.get_contents()[-5], b"")
            with self.assertRaises(ValueError):
                read(doc.tobytes())

    def test_text(self):
        try:
            from vce_pie.oracle.draw_page import publish
        except ModuleNotFoundError:
            self.skipTest("Needs PDF runtime")
        result = publish(10, 3, False, "R", 13, 2, False)[2]
        self.assertEqual(len(result["deletions"]), 5)
        self.assertFalse(result["visual"])


class TraceSpace(unittest.TestCase):
    def test_all_subsets(self):
        from collections import Counter
        from itertools import product

        from vce_pie.oracle.trace_space import infer, subtotal

        # Enumerate all 512 events using independent labelled-card weights.
        labels = [1, 2, 2, 3, 3, 3, 3]
        frequencies = Counter(product(labels, repeat=2))
        by_mass = Counter()
        for bits in product([0, 1], repeat=9):
            v = sum(a * b for a, b in zip(frequencies.values(), bits, strict=True))
            by_mass[v] += 1
        for numerator in range(50):
            args = ((1, 2, 4), 2, True, Fraction(numerator, 49))
            self.assertEqual(infer(*args)["candidates"], by_mass[numerator])
            self.assertEqual(sum(subtotal(*args, "1").values()), by_mass[numerator])

    def test_evidence(self):
        from vce_pie.oracle.trace_space import infer

        args = ((1, 6, 7), 2, True, "3/7")
        self.assertEqual(infer(*args)["candidates"], 5)
        self.assertEqual(infer(*args, [("12", False)])["candidates"], 3)
        self.assertEqual(infer(*args, [("12", False), ("21", False)])["candidates"], 1)
        self.assertEqual(
            infer(*args, [("12", False), ("12", True)])["state"], "conflict"
        )
        self.assertEqual(infer((1, 6, 7), 2, False, "1/100")["state"], "outside")

    def test_identity(self):
        from vce_pie.oracle.trace_space import orbit

        x = ["S = 2", "R = 0", "S = 4", "P = 9", "S = 3"]
        y = ["R = 0", "P = 1", "S = 4", "S = 6", "P = 2"]
        self.assertEqual(orbit(2, x), orbit(2, y))
        y[2], y[4] = y[4], y[2]
        self.assertNotEqual(orbit(2, x), orbit(2, y))

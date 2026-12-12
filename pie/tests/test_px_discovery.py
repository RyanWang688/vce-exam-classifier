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

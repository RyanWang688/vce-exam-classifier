import unittest
from dataclasses import replace

try:
    from vce_pie.oracle.assessment import (
        Case,
        compare,
        conflicts,
        letters,
        rank_profile,
        render,
    )
    from vce_pie.oracle.assessment_read import read
    from vce_pie.oracle.discovery import draws
    from vce_pie.oracle.genesis import row
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Needs PDF and symbolic runtime") from exc


class Decisions(unittest.TestCase):
    def test_local_guarantee_split(self):
        s = draws(7, 2, True)
        labels = ("R = 1", "S = 5", "P = 4", "S = 4")
        bits = conflicts([s.values[s.labels.index(key)] for key in labels])
        q = Case("cards", 7, labels, 5, ("24/49", "16/49"), "20/49", bits)
        r = read(render(q))
        compare(q, r)
        self.assertEqual(q.status, "exception")
        self.assertIn("AC", r["maximal"])
        self.assertEqual(set(r["minimal"]), {"AB", "BC"})
        with self.assertRaises(ArithmeticError):
            compare(replace(q, answer="?"), r)
        with self.assertRaises(ValueError):
            read(render(replace(q, data=("3", "5"))))

    def test_normalisation(self):
        positions = [("f", -1), ("f", 1), ("f", 0), ("f'", 0)]
        bits = rank_profile([row(2, p) for p in positions])
        q = Case(
            "curve", 2, ("f(-1)", "f(1)", "f(0)", "f'(0)"), 3, ("0", "4"), "2", bits
        )
        compare(q, read(render(q)))
        self.assertEqual([letters(j) for j in q.minimal], ["AB"])
        alt = replace(q, pair=5, data=("0", "1"), answer="?")
        compare(alt, read(render(alt)))
        self.assertEqual(alt.identity(False), q.identity(False))
        self.assertNotEqual(alt.identity(), q.identity())
        self.assertEqual(q.identity(), replace(q, data=("1", "5")).identity())

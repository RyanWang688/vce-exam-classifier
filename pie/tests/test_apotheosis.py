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

    def test_teacher_constraints(self):
        from vce_pie.oracle.portfolio import interpret, visual_options

        for bad in ("无图，两题读图", "预估学生成绩", "45分", "两题读图，72分钟"):
            with self.assertRaises(ValueError):
                visual_options(interpret("设计一份信息充分性测验，" + bad))

    def test_assessment(self):
        from vce_pie.oracle.portfolio import (
            controls,
            feedback,
            gaps,
            interpret,
            plan,
            twin,
        )
        from vce_pie.oracle.portfolio_pdf import audit, bind, build, join, split

        intent = interpret("让学生区分个例和普遍规律，跨主题，两题读图，46分，75分钟")
        cases, *_ = plan(intent, 7)
        self.assertFalse(gaps(cases, intent))
        q = next(c for c in cases if c.status == "exception")
        other = next(c for c in cases if c.status == "open")
        self.assertIn(other, controls(q))
        self.assertEqual(q.data, other.data)
        self.assertEqual(q.identity(), twin(q).identity())
        with self.assertRaises(ArithmeticError):
            compare(q, read(render(twin(q))))
        student, teacher, reports, total, minutes = build(intent, 7)
        self.assertEqual((total, minutes), (46, 73))
        self.assertEqual(len(list(split(student))), 6)
        pages = list(split(teacher))
        with self.assertRaises(ArithmeticError):
            bind(teacher, [pages[0], pages[2], pages[1], *pages[3:]])
        with self.assertRaises(ArithmeticError):
            audit(join(list(split(student))[:-1]))
        for report in reports:
            self.assertIn("分别为", feedback(report, ""))
            self.assertIn("最小充分", feedback(report, next(iter(report["minimal"]))))
            self.assertIn("删去", feedback(report, "ABC"))
            with self.assertRaises(ValueError):
                feedback(report, "AA")

    def test_log_domain(self):
        from vce_pie.oracle.cofactor import allowed, extend, x, y

        _, guards = next(extend(("flow", x * (1 - y), y * (x - 1))))
        self.assertTrue(allowed(guards, (1, 1)))
        self.assertFalse(allowed(guards, (0, 1)))
        self.assertFalse(allowed(guards, (1, -1)))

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

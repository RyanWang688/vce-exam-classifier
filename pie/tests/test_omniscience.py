import unittest

from vce_pie.oracle.exam_learning import Task, features, fit, shuffled, tokens


class Transfer(unittest.TestCase):
    def test_printed_evidence(self):
        import pymupdf
        from vce_pie.oracle.exam_learning import extract

        def form(text):
            with pymupdf.open() as doc:
                p = doc.new_page()
                for x, t in ((50, "a."), (80, "Find the displacement"), (490, text)):
                    p.insert_text((x, 100), t)
                return list(extract(doc.tobytes(), "1", "synthetic"))

        (one,) = form("1 mark")
        (two,) = form("2 marks")
        self.assertEqual((one.marks, two.marks), (1, 2))
        self.assertEqual(list(features(one)), list(features(two)))
        self.assertFalse(form("unreadable"))

    def test_graph_and_challenge(self):
        from dataclasses import replace

        from vce_pie.oracle.motion_challenge import solve
        from vce_pie.oracle.motion_transfer import (
            choose,
            invent,
            parse,
            student,
            teacher,
            values,
        )

        for seed, n in ((7, 4), (0, 5)):
            q = invent(seed, n)
            marks, flags = choose(q, 11, None)
            data = student(q, marks, flags)
            r = solve(data)
            self.assertEqual(q.works, r["valid"])
            self.assertEqual(r["answers"], values(q, flags)[2])
            with self.assertRaises(ValueError):
                solve(teacher(q, marks, flags, r))
            h = q.heights[0]
            shifted = replace(
                q,
                heights=(
                    (1 if h > 0 else -1) * (2 if abs(h) == 3 else 3),
                    *q.heights[1:],
                ),
            )
            self.assertNotEqual(
                solve(student(shifted, marks, flags))["answers"], r["answers"]
            )
        with self.assertRaises(ValueError):
            parse("让学生判断哪些观测足以确定总路程，必须无图")

    def test_contrasts(self):
        from vce_pie.oracle.page_order import fit_order, rank_scores

        group = [Task("1", False, ("test",), m, "synthetic", 1) for m in (2, 1)]
        scores = rank_scores(group, fit_order(group, language=False))
        self.assertGreater(scores[0], scores[1])
        with self.assertRaises(ValueError):
            fit_order(group[:1])

    def test_learning(self):
        rows = [
            Task(
                "1",
                False,
                tokens("reason" if j % 2 else "observe"),
                1 + j % 2,
                str(j // 4),
                1,
            )
            for j in range(80)
        ]
        self.assertGreater(fit(rows).predict(rows[1]), fit(rows).predict(rows[0]))
        self.assertEqual(
            fit(rows, "position").predict(rows[1]),
            fit(rows, "position").predict(rows[0]),
        )
        self.assertEqual(sum(t.marks for t in shuffled(rows)), 120)
        self.assertEqual(
            list(features(rows[1])),
            list(features(Task("1", False, ("reason",), 5, "hidden", 73))),
        )

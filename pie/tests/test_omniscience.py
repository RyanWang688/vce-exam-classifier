import unittest

from vce_pie.oracle.exam_learning import Task, features, fit, shuffled, tokens


class Transfer(unittest.TestCase):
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

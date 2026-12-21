"""The scorer sees the PDF, including when printing fails or the author is wrong."""

import unittest
from dataclasses import replace

try:
    import pymupdf
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("The PDF suite needs the PyMuPDF runtime.") from exc
from vce_pie.oracle.choices import TOPICS, choice
from vce_pie.oracle.daedalus import issue, plan, render, verify
from vce_pie.oracle.reservoir import design
from vce_pie.oracle.student_read import read


class Daedalus(unittest.TestCase):
    def test_options(self):
        for topic in TOPICS:
            samples = [choice(topic, 42 + i, True, i) for i in range(3, 9)]
            verify(samples)
        q = choice("probability", 3, False, 4)
        with self.assertRaises(ValueError):
            read(render([replace(q, options=("1/3",) * 5)]))
        with self.assertRaises(ArithmeticError):
            verify([replace(q, key=(q.key + 1) % 5)])

    def test_switches(self):
        for n in (4, 5, 6):
            for goal in ("excess", "capacity", "reserve"):
                q = design(n, n, 2 * n + 1, goal=goal)
                self.assertEqual(q.marks, 2 * n + 1)
                student, teacher = issue(q)
                self.assertNotIn(b"Alternative", student)
                with self.assertRaises(ValueError):
                    read(teacher)
                with pymupdf.open(stream=student, filetype="pdf") as doc:
                    page = doc[0]
                    # Remove the complete plot from the actual printed student copy.
                    box = page.search_for("Inflow rate")[0]
                    page.add_redact_annot((70, box.y0, 475, box.y1 + 185))
                    page.apply_redactions()
                    with self.assertRaises((IndexError, ValueError)):
                        read(doc.tobytes())

    def test_updated_policy(self):
        for topic in ("periodic", "composition", "inverse", "polynomial", "binomial"):
            for visual in (True, False):
                issue(plan("B", topic, 5, 12, visual, 28))
        for name in ("conditional", "binomial"):
            issue(plan("E1", name, 3, 7, True, 52))

    def test_compose(self):
        for topic in (
            "inverse",
            "rational",
            "logarithm",
            "tangent",
            "chain-rule",
            "periodic",
        ):
            for graph in (False, True):
                issue(plan("E1", topic, 3, 7, graph, 15))
        for topic in ("piecewise", "motion", "density", "optimisation"):
            for figure in (True, False):
                for n in (4, 5, 6):
                    issue(plan("B", topic, n, 2 * n + 1, figure, 12))
        with self.assertRaises(ValueError):
            plan("B", "piecewise", 5, 16, False, 1)
        with self.assertRaises(ValueError):
            plan("A", "domain", 2, 1, False, 1)

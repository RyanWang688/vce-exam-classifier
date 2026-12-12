import unittest
from dataclasses import replace

try:
    from vce_pie.oracle.assessment import Case, conflicts, render
    from vce_pie.oracle.discovery import draws
    from vce_pie.oracle.portfolio import controls, twin
    from vce_pie.oracle.task_identity import relation, signature
except ModuleNotFoundError as exc:
    if exc.name not in {"sympy", "pymupdf"}:
        raise
    raise unittest.SkipTest("Requires symbolic and PDF runtime") from exc


class Identity(unittest.TestCase):
    def test_semantics(self):
        s = draws(7, 2, True)
        labels = ("R = 1", "S = 5", "P = 4", "S = 4")
        q = Case(
            "cards",
            7,
            labels,
            5,
            ("24/49", "16/49"),
            "20/49",
            conflicts([s.values[s.labels.index(key)] for key in labels]),
        )
        a = signature(render(q))
        # Exchange A and C, reflect card labels 1 <-> 3 and express sum 3 as product 2.
        reflected = replace(
            q, labels=("P = 4", "P = 2", "R = 1", "S = 4"), data=q.data[::-1]
        )
        self.assertEqual(
            relation(a, signature(render(reflected))), "same_table_and_facts"
        )
        self.assertEqual(relation(a, signature(render(twin(q)))), "data_flip")
        control = controls(q)[0]
        self.assertEqual(q.identity(), control.identity())
        self.assertEqual(relation(a, signature(render(control))), "no_table_match")

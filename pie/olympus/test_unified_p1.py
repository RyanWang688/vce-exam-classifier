"""ADR-0001 P1 regressions: figure evidence (D3), condition capture (D2) and the unified lock (D1)."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine" / "src"))

from student_v2 import MATH, figures_from

CURVE = {
    "points": [[str(x / 10), str((x / 10) ** 2)] for x in range(21)],
    "x_intercepts": ["0.0"],
    "y_intercept": "0.0",
    "shaded_intervals": [["0.0", "2.0"]],
    "source_verified": True,
    "uncertainty_notes": ["Sampled ink, not exact symbolic values."],
    "extraction_method": "vector vertices relative to numbered unit ticks",
}


class FigureEvidence(unittest.TestCase):
    def test_measured_curve_keeps_intercepts_shading_and_scale(self):
        from mie.archimedes.student_contract import VisualEvidenceInput

        (fig,) = figures_from(CURVE, "Answer all questions.")
        v = VisualEvidenceInput.model_validate(fig)
        self.assertEqual(v.scale_status, "to_scale")
        self.assertEqual(v.claimed_y_intercept, "0.0")
        self.assertTrue(any("shaded region" in x for x in v.labels))
        self.assertTrue(any("x-intercepts" in x for x in v.labels))
        self.assertEqual(len(v.trace_points), 21)

    def test_paper_statement_not_to_scale_wins(self):
        (fig,) = figures_from(CURVE, "Diagrams are not drawn to scale.")
        self.assertEqual(fig["scale_status"], "not_to_scale")

    def test_unmeasured_figure_stays_unknown(self):
        (fig,) = figures_from(dict(CURVE, source_verified=False), "")
        self.assertEqual(fig["scale_status"], "unknown")

    def test_discrete_table_produces_two_series(self):
        table = {"discrete_table": [[str(i % 6 + 1), "2"] for i in range(12)], "notes": ["Left panel"],
                 "source_verified": True}
        figs = figures_from(table, "")
        self.assertEqual([f["y_label"] for f in figs], ["f(x)", "g(x)"])


class Conditions(unittest.TestCase):
    def test_strict_inequalities_and_not_equal_are_captured(self):
        for text in ("where a > 0", "for k < 3", "where p ≠ 0", "x ∈ [0, 2]"):
            self.assertTrue(MATH.search(text), text)


class UnifiedLock(unittest.TestCase):
    def test_lock_pins_exist_and_rules_pass_the_audit(self):
        lock = json.loads((ROOT / "olympus_platform" / "versions.lock.json").read_text(encoding="utf-8"))
        o = lock["olympus"]
        for key in ("titan", "data", "api", "knowledge", "nexus", "math", "student"):
            self.assertTrue(o[key], key)
        sys.path.insert(0, str(ROOT / "pie" / "src"))
        from vce_pie.oracle.logos import Rules

        r = lock["author_rules"]["rules"]
        Rules(tuple((k, tuple(v)) for k, v in r["unary"]), tuple(map(tuple, r["product"]))).audit()


if __name__ == "__main__":
    unittest.main()

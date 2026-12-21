"""Adversarial checks of the research runner and studio."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import pymupdf
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Needs PDF runtime") from exc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    import daedalus_run as runner
    import studio
finally:
    sys.path.pop(0)


class Gates(unittest.TestCase):
    def test_mismatch_veto(self):
        with pymupdf.open() as doc:
            doc.new_page()
            blank = doc.tobytes()
        with (
            patch.object(runner, "plan", return_value=None),
            patch.object(runner, "issue", return_value=(blank, blank)),
        ):
            rows = runner.challenge()["rows"]
        self.assertEqual(len(rows), 120)
        self.assertTrue(
            all(
                r["requirement"] == "MISMATCH" and r["status"] == "FAILED" for r in rows
            )
        )

    def test_residual(self):
        request = {
            "form": "B",
            "topic": "piecewise",
            "figure": True,
            "context": True,
            "parts": 5,
            "marks": 12,
            "seed": 19,
            "difficulty": "auto",
        }
        for brief in (
            "分段，必须包含复数",
            "分段5问",
            "5小问6小问",
            "容量和储备",
            "积分不要图像",
            "积分，禁止积分",
        ):
            with self.subTest(brief=brief), self.assertRaises(ValueError):
                studio.author(dict(request, brief=brief))
        self.assertIn(
            "student",
            studio.author(dict(request, brief="分段，积分，容量，5个小问，12分")),
        )

import runpy
import unittest
from pathlib import Path

from vce_pie.oracle.logos import Rules


class Logos(unittest.TestCase):
    def test_no_self_issue(self):
        triage = runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "tools" / "cc2_review.py")
        )["triage"]
        h = "1" * 64
        evidence = dict.fromkeys(
            (
                "rights",
                "source",
                "near_duplicate_review",
                "coverage_review",
                "version_review",
                "visual_review",
            ),
            "a" * 64,
        )
        row = {
            "sha": h,
            "active": True,
            "set": "dev",
            "publisher": "demo",
            "subject": "math",
            "year": 2025,
            "sitting": "normal",
            "paper": 1,
            "edition": "v1",
        }
        item = dict(
            row,
            **evidence,
            kind="rubric",
            purpose="ATHENA_LOCAL_RESEARCH",
            parents=[h],
            sealed_overlap=False,
            student_data=False,
        )
        item["sha"] = "2" * 64
        self.assertEqual(triage(item, {h: row})["state"], "AWAIT_CUSTODIAN")
        self.assertFalse(triage(item, {h: row})["read"])
        for k, v in (
            ("set", "blind"),
            ("paper", 2),
            ("sitting", "alternate"),
            ("active", False),
        ):
            self.assertEqual(triage(item, {h: {**row, k: v}})["state"], "QUARANTINE")
        self.assertEqual(triage(item, {h: row}, [h])["state"], "QUARANTINE")

    def test_silent_corruption(self):
        correct = (("sin", ("cos", 1)), ("cos", ("sin", -1)))
        with self.assertRaises(ValueError):
            Rules(correct, (("u", "v", 1), ("v", "u", -1))).audit()
        with self.assertRaises(ValueError):
            Rules(
                (correct[0], ("cos", ("sin", 1))), (("u", "v", 1), ("v", "u", 1))
            ).audit()

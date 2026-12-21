import runpy
import unittest
from pathlib import Path

from vce_pie.oracle.logos import Rules


class Logos(unittest.TestCase):
    def test_proof_kernel(self):
        from vce_pie.oracle.logos_design import publish
        from vce_pie.oracle.logos_verify import assess, solve

        rules = Rules(
            (("sin", ("cos", 1)), ("cos", ("sin", -1))), (("u", "v", 1), ("v", "u", 1))
        ).audit()
        data, key, r = publish(rules, 19, 2)

        def pack(values):
            return ",".join(map(str, values))

        (a, b), (e, f) = r["factors"]
        bad = pack([a * e + 1, a * f + b * e, b * f + 1])
        case = assess(data, "expand", bad, pack(r["slope"]), pack(r["pair"]))
        self.assertFalse(case["setup"])
        self.assertTrue(case["right"] and case["consistent"])
        self.assertIn("常数", case["message"])
        self.assertIsNone(assess(data, "other", "", pack(r["slope"]), "")["consistent"])
        with self.assertRaises(ValueError):
            solve(key)
        with self.assertRaises(ValueError):
            assess(data, "expand", bad, "1/0,1", "")

    def test_compose(self):
        from vce_pie.oracle.logos_design import apply, c, s

        rules = Rules(
            (("sin", ("cos", 1)), ("cos", ("sin", -1))), (("u", "v", 1), ("v", "u", 1))
        )
        self.assertEqual(apply(rules, s**2 + c**2, 2), 0)
        self.assertEqual(apply(rules, s * c, 3), 3 * c**2 - 3 * s**2)
        with self.assertRaises(ValueError):
            apply(Rules(rules.unary, ()), s * c, 3)
        with self.assertRaises(ValueError):
            apply(None, s, 3)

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

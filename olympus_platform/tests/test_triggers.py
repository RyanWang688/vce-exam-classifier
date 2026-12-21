import unittest
from datetime import UTC, datetime

from olympus_platform.learner import models as M
from olympus_platform.reports import triggers as T

NOW = datetime(2027, 3, 1, tzinfo=UTC)


def est(node, e, level, marks=8, at="2027-02-01T00:00:00+00:00"):
    return M.MasteryEstimate(id=f"{node}:{at}", school_id="s", student_id="v", node_id=node, model="t", estimate=e,
                             lower=0, upper=1, evidence_count=4, weighted_marks=marks, level=level, as_of=at)


def diag(i, cat, node, conf="high", status="TEACHER_CONFIRMED"):
    return M.ErrorDiagnosis(id=f"d{i}", school_id="s", submission_id="sub", part_id=f"a:Q{i}:a", category=cat,
                            curriculum_nodes=(node,), confidence=conf, status=status)


class Triggers(unittest.TestCase):
    def run_(self, current, diags=(), history=None):
        return T.evaluate(current, history or {}, list(diags), {}, {"sub": "2027-02-25T00:00:00+00:00"}, NOW)

    def test_spread_errors_trigger_without_weak_node(self):
        """The S3 pattern: every node 'developing', one error type spread across several nodes."""
        cur = {f"N{i}": est(f"N{i}", 0.7, "developing") for i in range(4)}
        out = self.run_(cur, [diag(i, "domain_restriction_ignored", f"N{i}") for i in range(4)])
        top = out["targets"][0]
        self.assertEqual((top["kind"], top["target"], top["propose"]), ("error", "domain_restriction_ignored", True))
        self.assertEqual(len(top["nodes"]), 3)
        self.assertIn("recurring_error", {r["signal"] for r in top["reasons"]})

    def test_single_low_severity_slip_does_not_trigger(self):
        cur = {"N": est("N", 0.85, "secure")}
        out = self.run_(cur, [diag(1, "arithmetic_or_rounding", "N", conf="low", status="PROVISIONAL")])
        self.assertFalse(any(t["propose"] for t in out["targets"]))

    def test_rejected_diagnoses_ignored(self):
        cur = {"N": est("N", 0.85, "secure")}
        out = self.run_(cur, [diag(i, "sign_error", "N", status="REJECTED") for i in range(5)])
        self.assertEqual(out["targets"], [])

    def test_declining_node(self):
        out = self.run_({"N": est("N", 0.62, "developing")}, history={"N": est("N", 0.85, "secure", at="2027-01-01T00:00:00+00:00")})
        self.assertEqual(out["targets"][0]["reasons"][0]["signal"], "declining")
        self.assertTrue(out["targets"][0]["propose"])

    def test_thin_evidence_asks_for_diagnosis(self):
        cur = {"N": est("N", 0.5, "insufficient_evidence", marks=1)}
        out = self.run_(cur, [diag(1, "sign_error", "N"), diag(2, "sign_error", "N")])
        kinds = {t["kind"]: t for t in out["targets"]}
        self.assertIn("diagnose", kinds)

    def test_weak_node_scaled_by_confidence(self):
        strong_ev = self.run_({"N": est("N", 0.2, "not_yet", marks=12)})["targets"][0]["priority"]
        weak_ev = self.run_({"N": est("N", 0.2, "not_yet", marks=3)})["targets"][0]["priority"]
        self.assertGreater(strong_ev, weak_ev)


    def test_new_clean_evidence_lowers_a_recurring_error(self):
        cur = {f"N{i}": est(f"N{i}", 0.7, "developing") for i in range(3)}
        ds = [diag(i, "sign_error", f"N{i % 3}") for i in range(12)]
        before = [{"at": "2027-02-01", "nodes": (f"N{i % 3}",), "categories": {"sign_error"}} for i in range(12)]
        after = before + [{"at": "2027-02-20", "nodes": (f"N{i % 3}",), "categories": set()} for i in range(6)]
        t1 = next(t for t in T.evaluate(cur, {}, ds, {}, {}, NOW, attempts=before)["targets"] if t["target"] == "sign_error")
        t2 = next(t for t in T.evaluate(cur, {}, ds, {}, {}, NOW, attempts=after)["targets"] if t["target"] == "sign_error")
        self.assertTrue(t1["propose"])
        self.assertFalse(t2["propose"])
        self.assertIn("historical", t2["reasons"][-1]["why"])

if __name__ == "__main__":
    unittest.main()

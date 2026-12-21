import unittest
from datetime import UTC, datetime, timedelta

from olympus_platform.mastery import model

NOW = datetime(2027, 3, 1, tzinfo=UTC)


def item(i, node, awarded, available=2, status="TEACHER_CONFIRMED", days=0, method="symbolic_equivalence", diags=(), nodes=None):
    return model.Item(evidence_id=f"e{i}", part_id=f"p{i}", nodes=nodes or (node,), awarded=awarded, available=available,
                      status=status, method=method, at=(NOW - timedelta(days=days)).isoformat(), diagnoses=diags)


class Mastery(unittest.TestCase):
    def summ(self, items):
        return {s["node"]: s for s in (model.summarise(x) for x in model.accumulate(items, NOW).values())}

    def test_insufficient_evidence_claims_no_level(self):
        s = self.summ([item(1, "N", 1, 2)])["N"]
        self.assertEqual(s["level"], "insufficient_evidence")
        self.assertEqual(len(s["evidence"]), 1)

    def test_strong_and_weak(self):
        strong = self.summ([item(i, "S", 2) for i in range(6)])["S"]
        weak = self.summ([item(i, "W", 0) for i in range(6)])["W"]
        self.assertEqual(strong["level"], "secure")
        self.assertEqual(weak["level"], "not_yet")
        self.assertLess(weak["upper"], strong["lower"])

    def test_weights_explainable(self):
        s = self.summ([item(1, "N", 2, status="PROVISIONAL"), item(2, "N", 2, method="abstained"),
                       item(3, "N", 0, nodes=("M", "N"))])["N"]
        self.assertEqual([e["weight"] for e in s["evidence"]], [0.5, 0.5])  # teacher-confirmed abstention is not evidence
        self.assertAlmostEqual(s["weighted_marks"], 2.0)
        self.assertIn("1.0 of 2.0 weighted marks", s["explanation"])

    def test_teacher_pending_marks_are_not_failures(self):
        it = item(1, "N", 1)
        it.available, it.pending, it.status = 2, 1.0, "PROVISIONAL"
        st = model.accumulate([it])["N"]
        self.assertEqual((st.s, st.f, st.marks), (0.5, 0.0, 0.5))
        it.status = "TEACHER_CONFIRMED"  # the teacher accepted 1/2: now the missing mark is a real deduction
        st = model.accumulate([it])["N"]
        self.assertEqual((st.s, st.f, st.marks), (1.0, 1.0, 2.0))

    def test_recency(self):
        old = self.summ([item(i, "N", 0, days=365) for i in range(4)] + [item(9 + i, "N", 2) for i in range(4)])["N"]
        self.assertGreater(old["estimate"], 0.75, "recent success outweighs year-old failures")

    def test_interval_narrows(self):
        few = self.summ([item(i, "N", 1) for i in range(2)])["N"]
        many = self.summ([item(i, "N", 1) for i in range(20)])["N"]
        self.assertLess(many["upper"] - many["lower"], few["upper"] - few["lower"])

    def test_misconceptions_and_rollup(self):
        s = self.summ([item(i, "N", 0, diags=("sign_error",)) for i in range(3)] + [item(5, "N", 2)])
        self.assertEqual(list(s["N"]["misconceptions"]), ["sign_error"])
        r = model.rollup(list(s.values()), {"N": "AOS3"})
        self.assertIn("AOS3", r)

    def test_readiness_keeps_bkt_irt_off(self):
        r = model.readiness({"i1": 50}, {("s", "n"): 3})
        self.assertFalse(r["irt_2pl"]["ready"])
        self.assertFalse(r["bkt"]["ready"])


if __name__ == "__main__":
    unittest.main()

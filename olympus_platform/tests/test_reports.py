import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from olympus_platform.learner import models as M
from olympus_platform.learner.store import AccessDenied, Actor, Rejected, Store
from olympus_platform.mastery import service as mastery_service
from olympus_platform.reports import service as R
from olympus_platform.tests.test_adaptive import bank_assessment

SYS = Actor("system", "system", "s1")
NOW = datetime(2027, 3, 8, tzinfo=UTC)


class Reports(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        s = self.s = Store(Path(self.tmp.name) / "l.sqlite")
        s.add_school(SYS, "s1", "S")
        self.t = s.add_user(SYS, "t1", "s1", "teacher", ["12A"])
        s.add_student(self.t, M.StudentProfile(id="v1", school_id="s1", class_ids=("12A",), display_name="Vee", labels={"kind": "virtual"}))
        self.stu = s.add_user(SYS, "u1", "s1", "student", ["12A"], student_id="v1")
        a, qs = bank_assessment()
        s.add_assessment(self.t, a, qs)
        s.review_assessment(self.t, a.id, "ok")

    def tearDown(self):
        self.tmp.cleanup()

    def test_schedule_drafts_only_due_entries(self):
        entries = R.plan_schedule(self.t, ["v1"], start=date(2027, 3, 1), every_days=7, count=3)
        self.s.add_schedule(self.t, entries)
        with self.assertRaises(AccessDenied):
            self.s.schedules(self.stu)
        done = R.run_due(self.s, SYS, date(2027, 3, 9))
        self.assertEqual(len(done), 2)
        self.assertEqual([e.status for e in self.s.schedules(self.t)], ["DRAFTED", "DRAFTED", "PLANNED"])
        a, _ = self.s.assessment(self.t, done[0]["assessments"][0])
        self.assertEqual((a.status, a.created_by), ("DRAFT", "t1"))
        self.assertEqual(R.run_due(self.s, SYS, date(2027, 3, 9)), [], "idempotent")
        with self.assertRaises(PermissionError):
            R.run_due(self.s, self.t, date(2027, 3, 9))

    def _graded_quiz(self):
        r = R.adaptive.adaptive_quizzes(self.s, self.t, "QZ", ["v1"], common_marks=4, personal_marks=4)[0]
        a, qs = self.s.assessment(self.t, r["assessment"])
        self.s.review_assessment(self.t, a.id, "ok")
        self.s.publish_assessment(self.t, a.id, [p["id"] for q in qs for p in q["parts"]], "checked")
        self.s.assign(self.t, a.id, ["v1"])
        sub = M.StudentSubmission(id="sub1", school_id="s1", student_id="v1", assessment_id=a.id,
                                  submitted_at=(NOW - timedelta(days=2)).isoformat(),
                                  responses=tuple(M.PartResponse(part_id=q["parts"][0]["id"], final_answer="0") for q in qs))
        self.s.submit(self.stu, sub)
        ev = [M.MarkingEvidence(id=f"m{i}", school_id="s1", submission_id="sub1", part_id=q["parts"][0]["id"],
                                awarded=2 if i == 0 else 0, available=2, method="symbolic_equivalence") for i, q in enumerate(qs)]
        self.s.add_records(SYS, "marking_evidence", ev)
        self.s.add_records(SYS, "error_diagnosis", [M.ErrorDiagnosis(id=f"d{i}", school_id="s1", submission_id="sub1",
                                                                      part_id=q["parts"][0]["id"], category="sign_error",
                                                                      curriculum_nodes=tuple(q["parts"][0]["curriculum_nodes"]))
                                                    for i, q in enumerate(qs) if i])
        return a, qs

    def test_weekly_report(self):
        a, qs = self._graded_quiz()
        mastery_service.recompute(self.s, SYS, "v1", now=NOW - timedelta(days=1))
        rep = R.build_report(self.s, SYS, "v1", "weekly", NOW)
        b = rep.body
        self.assertEqual(b["activity"]["submissions"], 1)
        res = b["results"][a.id]
        self.assertEqual((res["awarded"], res["available"]), (2, 2 * len(qs)))
        self.assertIsNotNone(res["common_block"])
        self.assertIsNotNone(res["personal_block"])
        self.assertEqual(b["misconceptions"]["sign_error"], len(qs) - 1)
        self.assertGreater(b["evidence_quality"]["machine_provisional_parts"], 0)
        self.assertNotIn("Vee", str(b))
        self.assertEqual(self.s.records(self.stu, "report", "v1"), [])
        with self.assertRaises(Rejected):
            self.s.teacher_decide(self.t, "report", rep.id, "RELEASED")
        self.s.teacher_decide(self.t, "report", rep.id, "TEACHER_APPROVED")
        self.s.teacher_decide(self.t, "report", rep.id, "RELEASED")
        self.assertEqual(len(self.s.records(self.stu, "report", "v1")), 1)

    def test_interventions_from_weak_nodes(self):
        mk = [M.MasteryEstimate(id="v1:N1:1", school_id="s1", student_id="v1", node_id="VCE.MM.U34.AOS3.C02", model="t",
                                estimate=0.25, lower=0.1, upper=0.4, evidence_count=5, weighted_marks=8, level="not_yet",
                                misconceptions={"sign_error": 2.0, "exact_answer_required": 1.0}, explanation="2 of 8 marks"),
              M.MasteryEstimate(id="v1:N2:1", school_id="s1", student_id="v1", node_id="VCE.MM.U34.AOS1.C01", model="t",
                                estimate=0.9, lower=0.8, upper=0.95, evidence_count=5, weighted_marks=8, level="secure")]
        self.s.add_records(SYS, "mastery", mk)
        plan = R.propose_interventions(self.s, SYS, "v1")
        self.assertEqual(plan.nodes, ("VCE.MM.U34.AOS3.C02",))
        self.assertEqual({a.get("misconception") for a in plan.actions} - {None}, {"sign_error", "exact_answer_required"})
        self.assertEqual(plan.status, "PROPOSED")
        self.assertEqual(self.s.records(self.stu, "intervention", "v1"), [])
        self.s.teacher_decide(self.t, "intervention", plan.id, "TEACHER_APPROVED")
        self.assertEqual(len(self.s.records(self.stu, "intervention", "v1")), 1)

    def test_regenerated_report_is_a_new_version(self):
        r1 = R.build_report(self.s, self.t, "v1", "weekly", NOW)
        r2 = R.build_report(self.s, self.t, "v1", "weekly", NOW)
        self.assertNotEqual(r1.id, r2.id)
        self.assertTrue(r2.id.endswith(":v2"))

if __name__ == "__main__":
    unittest.main()


class MasterySnapshots(unittest.TestCase):
    """Regression (live acceptance, seed 410): two recomputes in the same second mixed old and new node estimates,
    because records were ordered by a second-resolution time and a random id."""

    setUp, tearDown, _graded_quiz = Reports.setUp, Reports.tearDown, Reports._graded_quiz

    def test_current_is_the_latest_complete_snapshot(self):
        self._graded_quiz()
        first = mastery_service.recompute(self.s, SYS, "v1", now=NOW)
        self.s.add_records(SYS, "marking_evidence", [M.MarkingEvidence(
            id="extra", school_id="s1", submission_id="sub1", part_id=ev.part_id, awarded=0, available=2,
            method="symbolic_equivalence") for ev in self.s.records(SYS, "marking_evidence", "v1")[:1]])
        second = mastery_service.recompute(self.s, SYS, "v1", now=NOW)  # same instant
        cur = mastery_service.current(self.s, SYS, "v1")
        self.assertEqual({n: m.estimate for n, m in cur.items()}, {x["node"]: x["estimate"] for x in second})
        self.assertNotEqual(sorted(x["estimate"] for x in first), sorted(x["estimate"] for x in second))
        self.assertEqual(len({m.as_of for m in self.s.records(SYS, "mastery", "v1")}), 2)

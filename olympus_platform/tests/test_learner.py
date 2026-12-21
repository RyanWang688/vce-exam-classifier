import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from olympus_platform.learner import importers as I
from olympus_platform.learner import models as M
from olympus_platform.learner.store import AccessDenied, Actor, Rejected, Store

SYS = Actor("system", "system", "s1")


def bundle_fixture(root: Path):
    """A tiny sealed-bundle shaped fixture (original content written for this test)."""
    def part(pid, marks, text):
        return {"id": pid, "marks": marks, "text": text, "obligations": [],
                "rubric": [{"description": f"rubric {pid}", "marks": marks}], "solution": [{"working": f"working {pid}"}]}
    exam = {"paper_id": "MM-2-T", "version": 1, "blueprint": {"marks": 4, "minutes": 10, "technology": True},
            "questions": [
                {"id": "A1", "context": {"text": "Let f(x) = x^2. Find f'(3).", "figures": [], "tables": []},
                 "curriculum": {"area": "derivative"}, "difficulty": {"target": "short"}, "dependencies": {"prerequisites": {}},
                 "options": [{"label": "A", "expression": {"op": "integer", "args": [], "value": 6}},
                             {"label": "B", "expression": {"op": "integer", "args": [], "value": 9}}],
                 "parts": [part("A1.a", 1, "Let f(x) = x^2. Find f'(3).")]},
                {"id": "B1", "context": {"text": "Let g(x) = e^(2x) + 1 for x ∈ R.", "figures": [], "tables": []},
                 "curriculum": {"area": "exponential"}, "difficulty": {"target": "standard"},
                 "dependencies": {"prerequisites": {"B1a": [], "B1b": ["B1a"]}},
                 "parts": [part("B1a", 1, "Find g'(x)."), part("B1b", 2, "Find the equation of the tangent to g at x = 0.")]},
            ]}
    (root / "bundle.json").write_text(json.dumps({"protocol": "olympus-unified/1", "production": "HOLD", "papers": [{"exam": exam}],
                                                  "edition": {"engines": {"NEXUS": "n", "TITAN": "t"}}}), encoding="utf-8")
    (root / "qualification.json").write_text(json.dumps({"parts": [{"id": "A1", "decision": "MATCH"},
                                                                   {"id": "B1.a", "decision": "UNVERIFIED"},
                                                                   {"id": "B1.b", "decision": "MANUAL"}]}), encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.db = Store(root / "learner.sqlite")
        s = self.db
        s.add_school(SYS, "s1", "School One")
        s.add_school(Actor("system", "system", "s2"), "s2", "School Two")
        self.admin = s.add_user(SYS, "adm", "s1", "school_admin")
        self.t1 = s.add_user(SYS, "t1", "s1", "teacher", ["12A"])
        self.t2 = s.add_user(SYS, "t2", "s1", "teacher", ["12B"])
        self.tx = s.add_user(Actor("system", "system", "s2"), "tx", "s2", "teacher", ["12A"])
        for sid, cls, kind in (("v1", "12A", "virtual"), ("v2", "12A", "virtual"), ("r1", "12A", "real"), ("b1", "12B", "virtual")):
            s.add_student(self.t1 if cls == "12A" else self.t2,
                          M.StudentProfile(id=sid, school_id="s1", class_ids=(cls,), display_name=f"Name {sid}", labels={"kind": kind}))
        self.sv1 = s.add_user(SYS, "u-v1", "s1", "student", ["12A"], student_id="v1")
        self.sv2 = s.add_user(SYS, "u-v2", "s1", "student", ["12A"], student_id="v2")
        bundle_fixture(root)
        (self.a, self.qs), = I.assessments_from_bundle(root, "s1", "t1")
        s.add_assessment(self.t1, self.a, self.qs)

    def tearDown(self):
        self.tmp.cleanup()

    def publish(self):
        unver = [p.id for q in self.qs for p in q.parts if p.verification != "verified"]
        self.db.review_assessment(self.t1, self.a.id, "checked wording")
        self.db.publish_assessment(self.t1, self.a.id, unver, "teacher checked B1 by hand")
        self.db.assign(self.t1, self.a.id, ["v1"])


class Import(Base):
    def test_bundle_import(self):
        self.assertEqual(self.a.total_marks, 4)
        self.assertEqual(self.a.status, "DRAFT")
        self.assertEqual(self.a.production, "HOLD")
        parts = {p.id.split(":")[1]: p for q in self.qs for p in q.parts}
        self.assertEqual(parts["A1.a"].verification, "verified")
        self.assertEqual(parts["B1a"].verification, "unverified")
        self.assertEqual(parts["B1b"].verification, "manual")
        self.assertEqual(parts["B1b"].depends_on, (f"{self.a.id}:B1a",))
        self.assertEqual(self.qs[0].options, ("A. 6", "B. 9"))
        self.assertTrue(parts["B1a"].curriculum_nodes, "TITAN classify_item mapped the part")

    def test_curriculum_import(self):
        nodes = I.curriculum_nodes("MM")
        self.assertGreater(self.db.upsert_curriculum(SYS, nodes), 100)
        self.assertEqual(self.db.upsert_curriculum(SYS, nodes), 0, "idempotent")
        self.assertTrue(all(n.source_sha256 for n in self.db.curriculum("MM") if n.type == "content"))

    def test_migrations_idempotent(self):
        self.assertEqual(Store(self.db.path).schema_version(), 1)


class Isolation(Base):
    def test_cross_school(self):
        with self.assertRaises(AccessDenied):
            self.db.student(self.tx, "v1")
        with self.assertRaises(AccessDenied):
            self.db.assessment(self.tx, self.a.id)
        self.assertEqual(self.db.students(self.tx), [])

    def test_class_scope(self):
        self.assertEqual({s.id for s in self.db.students(self.t1)}, {"v1", "v2", "r1"})
        self.assertEqual({s.id for s in self.db.students(self.t2)}, {"b1"})
        with self.assertRaises(AccessDenied):
            self.db.student(self.t2, "v1")
        self.assertEqual({s.id for s in self.db.students(self.admin)}, {"v1", "v2", "r1", "b1"})

    def test_student_sees_self_only(self):
        self.assertEqual([s.id for s in self.db.students(self.sv1)], ["v1"])
        with self.assertRaises(AccessDenied):
            self.db.student(self.sv1, "v2")

    def test_teacher_cannot_enrol_into_other_class(self):
        with self.assertRaises(AccessDenied):
            self.db.add_student(self.t2, M.StudentProfile(id="x", school_id="s1", class_ids=("12A",), display_name="X"))


class Publication(Base):
    def test_student_cannot_see_draft_or_unassigned(self):
        with self.assertRaises(AccessDenied):
            self.db.assessment(self.sv1, self.a.id)
        self.publish()
        with self.assertRaises(AccessDenied):
            self.db.assessment(self.sv2, self.a.id)  # published, not assigned to v2

    def test_student_view_hides_marking(self):
        self.publish()
        _, qs = self.db.assessment(self.sv1, self.a.id)
        blob = json.dumps(qs)
        self.assertNotIn("rubric", blob)
        self.assertNotIn("working B1", blob)
        self.assertNotIn("verification", blob)
        _, tq = self.db.assessment(self.t1, self.a.id)
        self.assertIn("rubric B1a", json.dumps(tq))

    def test_publish_gates(self):
        with self.assertRaises(Rejected):
            self.db.publish_assessment(self.t1, self.a.id, [], "x")  # not reviewed
        self.db.review_assessment(self.t1, self.a.id, "ok")
        with self.assertRaises(Rejected):
            self.db.publish_assessment(self.t1, self.a.id, [], "x")  # unverified not acknowledged
        unver = [p.id for q in self.qs for p in q.parts if p.verification != "verified"]
        with self.assertRaises(Rejected):
            self.db.publish_assessment(self.t1, self.a.id, unver, " ")  # no reason
        with self.assertRaises(AccessDenied):
            self.db.publish_assessment(self.sv1, self.a.id, unver, "x")
        self.db.publish_assessment(self.t1, self.a.id, unver, "checked by hand")

    def test_hold_blocks_real_students(self):
        unver = [p.id for q in self.qs for p in q.parts if p.verification != "verified"]
        self.db.review_assessment(self.t1, self.a.id, "ok")
        self.db.publish_assessment(self.t1, self.a.id, unver, "checked")
        with self.assertRaises(Rejected):
            self.db.assign(self.t1, self.a.id, ["r1"])


class Integrity(Base):
    def sub(self, sid="sub1", supersedes=None):
        p = self.qs[1].parts[0].id
        return M.StudentSubmission(id=sid, school_id="s1", student_id="v1", assessment_id=self.a.id, supersedes=supersedes,
                                   responses=(M.PartResponse(part_id=p, final_answer="2e^(2x)",
                                                             steps=(M.WorkingStep(index=0, text="chain rule"),)),))

    def test_submission_immutable_and_audit_append_only(self):
        self.publish()
        self.db.submit(self.sv1, self.sub())
        raw = sqlite3.connect(self.db.path)
        with self.assertRaises(sqlite3.DatabaseError):
            raw.execute("update records set body='{}' where kind='submission'")
        with self.assertRaises(sqlite3.DatabaseError):
            raw.execute("delete from records where kind='student'")
        with self.assertRaises(sqlite3.DatabaseError):
            raw.execute("update events set actor='x'")
        with self.assertRaises(sqlite3.DatabaseError):
            raw.execute("delete from events")
        raw.close()
        self.assertGreater(self.db.verify_audit(), 10)
        self.db.submit(self.sv1, self.sub("sub2", supersedes="sub1"))
        with self.assertRaises(Rejected):
            self.db.submit(self.sv1, self.sub("sub1"))

    def test_submit_rules(self):
        with self.assertRaises(Rejected):
            self.db.submit(self.sv1, self.sub())  # not assigned yet
        self.publish()
        with self.assertRaises(AccessDenied):
            self.db.submit(self.sv2, self.sub())  # for another student
        with self.assertRaises(AccessDenied):
            self.db.submit(self.t1, self.sub())  # teacher cannot submit
        self.db.submit(SYS, self.sub())  # virtual student via system actor

    def test_marking_and_reports_visibility(self):
        self.publish()
        self.db.submit(self.sv1, self.sub())
        p = self.qs[1].parts[0].id
        ev = M.MarkingEvidence(id="m1", school_id="s1", submission_id="sub1", part_id=p, awarded=1, available=1, method="symbolic_equivalence")
        self.db.add_records(SYS, "marking_evidence", [ev])
        self.assertEqual(self.db.records(self.sv1, "marking_evidence", "v1"), [], "provisional marks hidden from student")
        with self.assertRaises(Rejected):
            self.db.teacher_decide(self.t1, "marking_evidence", "m1", "TEACHER_OVERRIDDEN", update={"awarded": 5})
        self.db.teacher_decide(self.t1, "marking_evidence", "m1", "TEACHER_CONFIRMED")
        self.assertEqual(len(self.db.records(self.sv1, "marking_evidence", "v1")), 1)
        rep = M.LearningReport(id="rep1", school_id="s1", student_id="v1", period="weekly", period_start="2027-01-04",
                               period_end="2027-01-10", body={"summary": "x"})
        self.db.add_records(SYS, "report", [rep])
        with self.assertRaises(Rejected):
            self.db.teacher_decide(self.t1, "report", "rep1", "RELEASED")
        self.db.teacher_decide(self.t1, "report", "rep1", "TEACHER_APPROVED")
        self.assertEqual(self.db.records(self.sv1, "report", "v1"), [])
        self.db.teacher_decide(self.t1, "report", "rep1", "RELEASED")
        self.assertEqual(len(self.db.records(self.sv1, "report", "v1")), 1)
        with self.assertRaises(AccessDenied):
            self.db.teacher_decide(self.t2, "report", "rep1", "RELEASED")


class Privacy(Base):
    def test_consent_defaults_and_external_payload(self):
        self.assertFalse(self.db.student(self.t1, "v1").consent.external_training)
        with self.assertRaises(AccessDenied):
            self.db.external_payload(self.t1, "v1", "processing", {"work": "2x"})
        with self.assertRaises(Rejected):
            self.db.set_consent(self.t1, "v1", external_model_processing=True, external_training=False, source=" ")
        with self.assertRaises(AccessDenied):
            self.db.set_consent(self.sv1, "v1", external_model_processing=True, external_training=True, source="x")
        self.db.set_consent(self.t1, "v1", external_model_processing=True, external_training=False, source="signed form 2027-02-01")
        out = self.db.external_payload(self.t1, "v1", "processing", {"work": "2x"})
        self.assertTrue(out["subject"].startswith("anon-"))
        self.assertNotIn("v1", json.dumps(out))
        with self.assertRaises(Rejected):
            self.db.external_payload(self.t1, "v1", "processing", {"work": "Name v1 wrote 2x"})
        with self.assertRaises(AccessDenied):
            self.db.external_payload(self.t1, "v1", "training", {"work": "2x"})

    def test_new_student_cannot_start_with_consent(self):
        with self.assertRaises(Rejected):
            self.db.add_student(self.t1, M.StudentProfile(id="c", school_id="s1", class_ids=("12A",), display_name="C",
                                                          consent=M.Consent(external_training=True)))


if __name__ == "__main__":
    unittest.main()

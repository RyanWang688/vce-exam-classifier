import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from olympus_platform.api.app import create_app, import_bundle
from olympus_platform.gateway.gateway import Gateway
from olympus_platform.learner import models as M
from olympus_platform.learner.store import Actor, Store
from olympus_platform.tests.test_grading import write_paper

SYS = Actor("system", "system", "s1")


class Api(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.paper = root / "paper"
        self.paper.mkdir()
        write_paper(self.paper)
        s = self.s = Store(root / "l.sqlite")
        s.add_school(SYS, "s1", "S")
        s.add_school(Actor("system", "system", "s2"), "s2", "T")
        t = s.add_user(SYS, "t1", "s1", "teacher", ["12A"])
        s.add_user(Actor("system", "system", "s2"), "tx", "s2", "teacher", ["12A"])
        s.add_student(t, M.StudentProfile(id="v1", school_id="s1", class_ids=("12A",), display_name="Vee", labels={"kind": "virtual"}))
        s.add_user(SYS, "u1", "s1", "student", ["12A"], student_id="v1")
        self.tok = {u: s.issue_token(SYS if u != "tx" else Actor("system", "system", "s2"), u) for u in ("t1", "u1", "tx")}

        def gen(store, jid, req, school, teacher):
            import_bundle(store, jid, str(self.paper), school, teacher)

        self.c = TestClient(create_app(s, Gateway(root / "ledger.sqlite"), generator=gen))

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def h(self, u):
        return {"Authorization": f"Bearer {self.tok[u]}"}

    def wait_job(self, jid):
        for _ in range(100):
            j = self.c.get(f"/v1/jobs/{jid}", headers=self.h("t1")).json()
            if j["status"] not in ("QUEUED", "RUNNING"):
                return j
            time.sleep(0.05)
        self.fail("job did not finish")

    def test_end_to_end(self):
        c = self.c
        self.assertEqual(c.get("/v1/health").json()["production"], "HOLD")
        self.assertEqual(c.post("/v1/assessments/generate", json={"seed": 1}).status_code, 401)
        self.assertEqual(c.post("/v1/assessments/generate", json={"seed": 1}, headers=self.h("u1")).status_code, 403)
        r = c.post("/v1/assessments/generate", json={"seed": 1, "difficulty": "standard"}, headers=self.h("t1"))
        self.assertEqual(r.status_code, 202)
        job = self.wait_job(r.json()["job"])
        self.assertEqual(job["status"], "REQUIRES_HUMAN_REVIEW")
        aid = job["result"]["assessments"][0]
        self.assertEqual(c.get(f"/v1/assessments/{aid}", headers=self.h("u1")).status_code, 403)
        self.assertEqual(c.get(f"/v1/assessments/{aid}", headers=self.h("tx")).status_code, 403)
        tq = c.get(f"/v1/assessments/{aid}", headers=self.h("t1")).json()["questions"]
        unver = [p["id"] for q in tq for p in q["parts"] if p["verification"] != "verified"]
        self.assertEqual(c.post(f"/v1/assessments/{aid}/publish", json={}, headers=self.h("t1")).status_code, 409)
        c.post(f"/v1/assessments/{aid}/review", json={"notes": "read every item"}, headers=self.h("t1"))
        self.assertEqual(c.post(f"/v1/assessments/{aid}/publish", json={"acknowledged_unverified": []}, headers=self.h("t1")).status_code, 409)
        self.assertEqual(c.post(f"/v1/assessments/{aid}/publish", json={"acknowledged_unverified": unver, "reason": "hand-checked"},
                                headers=self.h("t1")).status_code, 200)
        self.assertEqual(c.post(f"/v1/assessments/{aid}/assign", json={"student_ids": ["v1"]}, headers=self.h("t1")).status_code, 200)
        sq = c.get(f"/v1/assessments/{aid}", headers=self.h("u1")).json()
        self.assertNotIn("rubric", str(sq))
        self.assertNotIn("source", sq["assessment"])
        parts = {p["id"].split(":")[-1]: p["id"] for q in sq["questions"] for p in q["parts"]}
        r = c.post("/v1/submissions", headers=self.h("u1"), json={"assessment_id": aid, "responses": [
            {"part_id": parts["A1.a"], "choice": "D"}, {"part_id": parts["B1a"], "final_answer": "2e^(2x)"},
            {"part_id": parts["B2a"], "final_answer": "x = 1, 3, 5"}]})
        self.assertEqual(r.status_code, 201)
        sub = r.json()["submission"]
        self.assertEqual(c.post(f"/v1/submissions/{sub}/grade", headers=self.h("u1")).status_code, 403)
        g = c.post(f"/v1/submissions/{sub}/grade", headers=self.h("t1")).json()
        self.assertEqual((g["awarded"], g["available"]), (1, 11))
        self.assertEqual(sum(g["marks_by_state"].values()), 11)
        self.assertIn("domain_restriction_ignored", g["diagnoses"])
        self.assertEqual(c.get(f"/v1/submissions/{sub}/feedback", headers=self.h("u1")).json()["feedback"], [])
        tf = c.get(f"/v1/submissions/{sub}/feedback", headers=self.h("t1")).json()["feedback"]
        decisions = [{"kind": "marking_evidence", "id": f"{sub}:{f['part']}:m", "status": "TEACHER_CONFIRMED"} for f in tf]
        diag_ids = [f"{sub}:{parts['B2a']}:d0"]
        decisions += [{"kind": "error_diagnosis", "id": d, "status": "TEACHER_CONFIRMED"} for d in diag_ids]
        r = c.post(f"/v1/submissions/{sub}/feedback", json={"decisions": decisions}, headers=self.h("t1"))
        self.assertEqual(r.status_code, 200, r.text)
        sf = c.get(f"/v1/submissions/{sub}/feedback", headers=self.h("u1")).json()["feedback"]
        self.assertEqual(len([f for f in sf if f["status"] != "PROVISIONAL"]), len(tf))
        b2 = next(f for f in sf if f["part"] == parts["B2a"])
        self.assertIn("domain", b2["comment"].lower())
        self.assertEqual(c.get("/v1/students/v1/mastery", headers=self.h("u1")).status_code, 403)
        self.assertTrue(c.get("/v1/students/v1/mastery", headers=self.h("t1")).json()["nodes"])
        hist = c.get("/v1/students/v1/learning-history", headers=self.h("u1")).json()["history"]
        self.assertEqual(hist[0]["awarded"], 1)
        rep = c.post("/v1/students/v1/reports", json={"period": "weekly"}, headers=self.h("t1")).json()
        self.assertEqual(c.get("/v1/students/v1/reports", headers=self.h("u1")).json()["reports"], [])
        c.post(f"/v1/reports/{rep['id']}/decision", json={"status": "TEACHER_APPROVED"}, headers=self.h("t1"))
        c.post(f"/v1/reports/{rep['id']}/decision", json={"status": "RELEASED"}, headers=self.h("t1"))
        self.assertEqual(len(c.get("/v1/students/v1/reports", headers=self.h("u1")).json()["reports"]), 1)
        self.assertEqual(c.post("/v1/students/v1/interventions", headers=self.h("t1")).status_code, 201)
        r = c.post("/v1/assessments/schedule", json={"student_ids": ["v1"], "start": "2027-03-01", "count": 2}, headers=self.h("t1"))
        self.assertEqual(len(r.json()["schedule"]), 2)
        self.assertEqual(c.post("/v1/assessments/adaptive", json={"student_ids": ["v1"]}, headers=self.h("t1")).status_code, 200)
        self.assertEqual(c.get("/v1/students/v1/reports", headers=self.h("tx")).status_code, 403)
        self.assertEqual(self.s.verify_audit() > 50, True)


if __name__ == "__main__":
    unittest.main()


class Limits(Api):
    """One request must not be able to tie up the grader: oversized bodies and fields are refused up front."""

    test_end_to_end = None  # inherited fixture only

    def test_oversized_requests_are_refused(self):
        c = self.c
        big = "x" * 2_100_000
        r = c.post("/v1/submissions", content=big, headers={**self.h("u1"), "content-type": "application/json"})
        self.assertEqual(r.status_code, 413)
        many = [{"part_id": "p", "final_answer": "1", "steps": [{"index": i, "text": "1"} for i in range(81)]}]
        r = c.post("/v1/submissions", json={"assessment_id": "a", "responses": many}, headers=self.h("u1"))
        self.assertEqual(r.status_code, 422)
        r = c.post("/v1/submissions", json={"assessment_id": "a", "responses": [{"part_id": "p", "final_answer": "9" * 2001}]},
                   headers=self.h("u1"))
        self.assertEqual(r.status_code, 422)


class BusyDatabase(Api):
    def test_a_locked_database_is_a_retryable_503_not_a_500(self):
        import sqlite3
        from unittest import mock

        with mock.patch.object(self.s, "submission_internal", side_effect=sqlite3.OperationalError("database is locked")):
            r = self.c.post("/v1/submissions/x/grade", headers=self.h("t1"))
        self.assertEqual((r.status_code, r.headers.get("Retry-After")), (503, "2"))
        from olympus_platform.learner.store import BUSY_S

        self.assertGreaterEqual(BUSY_S, 30)

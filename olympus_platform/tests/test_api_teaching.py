"""API v1 teaching-loop routes: handwritten upload, teacher correction, grading without models, knowledge states,
assessment report, adaptive builder. No model calls (the gateway has no live provider)."""

import io
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from olympus_platform.api.app import create_app, import_bundle
from olympus_platform.gateway.gateway import Gateway
from olympus_platform.learner import models as M
from olympus_platform.learner.store import Actor, Store
from olympus_platform.tests.test_grading import write_paper

SYS = Actor("system", "system", "s1")


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (400, 560), "white").save(buf, "JPEG")
    return buf.getvalue()


class TeachingApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        paper = root / "paper"
        paper.mkdir()
        write_paper(paper)
        s = self.s = Store(root / "l.sqlite")
        s.add_school(SYS, "s1", "S")
        t = s.add_user(SYS, "t1", "s1", "teacher", ["12A"])
        for sid in ("v1", "v2"):
            s.add_student(t, M.StudentProfile(id=sid, school_id="s1", class_ids=("12A",), display_name=sid, labels={"kind": "virtual"}))
        s.add_user(SYS, "u1", "s1", "student", ["12A"], student_id="v1")
        self.tok = {u: s.issue_token(SYS, u) for u in ("t1", "u1")}

        def gen(store, jid, req, school, teacher):
            import_bundle(store, jid, str(paper), school, teacher)

        self.c = TestClient(create_app(s, Gateway(root / "ledger.sqlite"), generator=gen))

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def h(self, u):
        return {"Authorization": f"Bearer {self.tok[u]}"}

    def published(self):
        c = self.c
        jid = c.post("/v1/assessments/generate", json={"seed": 1}, headers=self.h("t1")).json()["job"]
        for _ in range(100):
            j = c.get(f"/v1/jobs/{jid}", headers=self.h("t1")).json()
            if j["status"] not in ("QUEUED", "RUNNING"):
                break
            time.sleep(0.05)
        aid = j["result"]["assessments"][0]
        tq = c.get(f"/v1/assessments/{aid}", headers=self.h("t1")).json()["questions"]
        unver = [p["id"] for q in tq for p in q["parts"] if p["verification"] != "verified"]
        c.post(f"/v1/assessments/{aid}/review", json={"notes": "read"}, headers=self.h("t1"))
        c.post(f"/v1/assessments/{aid}/publish", json={"acknowledged_unverified": unver, "reason": "test"}, headers=self.h("t1"))
        c.post(f"/v1/assessments/{aid}/assign", json={"student_ids": ["v1", "v2"]}, headers=self.h("t1"))
        return aid, {p["id"].split(":")[-1]: p["id"] for q in tq for p in q["parts"]}

    def test_upload_correct_grade_report(self):
        c = self.c
        aid, parts = self.published()
        bad = c.post(f"/v1/uploads?student_id=v1&assessment_id={aid}", content=b"x", headers={**self.h("u1"), "Content-Type": "text/plain"})
        self.assertEqual(bad.status_code, 415)
        r = c.post(f"/v1/uploads?student_id=v2&assessment_id={aid}", content=jpeg(), headers={**self.h("u1"), "Content-Type": "image/jpeg"})
        self.assertEqual(r.status_code, 403)  # a student uploads only their own work
        r = c.post(f"/v1/uploads?student_id=v1&assessment_id={aid}", content=jpeg(), headers={**self.h("u1"), "Content-Type": "image/jpeg"})
        self.assertEqual(r.status_code, 201, r.text)
        uid = r.json()["upload"]
        pg = c.get(f"/v1/uploads/{uid}/pages/1", headers=self.h("t1"))
        self.assertEqual(pg.headers["content-type"], "image/jpeg")
        # transcription needs a live model: refused, nothing marked
        self.assertIn(c.post(f"/v1/uploads/{uid}/transcribe", headers=self.h("t1")).status_code, (403, 503))
        self.assertEqual(c.post(f"/v1/uploads/{uid}/corrections", json={"corrections": {}, "note": "x"}, headers=self.h("u1")).status_code, 403)
        r = c.post(f"/v1/uploads/{uid}/corrections", headers=self.h("t1"), json={
            "corrections": {parts["B1a"]: {"final_answer": "2e^(2x)", "lines": ["f'(x) = 2e^(2x)"]}}, "note": "typed from the page"})
        self.assertEqual(r.status_code, 200, r.text)
        g = c.post(f"/v1/uploads/{uid}/grade?assist=false", headers=self.h("t1"))
        self.assertEqual(g.status_code, 200, g.text)
        sub = g.json()["submission"]
        self.assertGreater(g.json()["available"], 0)
        rep = c.get(f"/v1/submissions/{sub}/assessment-report", headers=self.h("t1")).json()
        self.assertIn("question_analysis", rep)
        self.assertIn("not_judged", rep)
        ks = c.get("/v1/students/v1/knowledge-states", headers=self.h("u1"))
        self.assertEqual(ks.status_code, 200)
        self.assertEqual(c.get("/v1/students/v2/knowledge-states", headers=self.h("u1")).status_code, 403)
        states = {n["state"] for n in ks.json()["nodes"]}
        self.assertTrue(states <= {"mastered", "learning", "needs_reinforcement", "regressed", "insufficient_evidence", "pending_grading"})

    def test_builder_and_blueprint(self):
        c = self.c
        self.published()
        r = c.post("/v1/assessments/build", headers=self.h("t1"), json={"period": "weekly", "student_ids": ["v1", "v2"],
                                                                         "n_common": 2, "n_personal": 1})
        self.assertEqual(r.status_code, 201, r.text)
        out = r.json()["assessments"]
        self.assertEqual({o["student"] for o in out}, {"v1", "v2"})
        self.assertEqual(out[0]["common"], out[1]["common"])
        self.assertEqual(c.post("/v1/assessments/build", headers=self.h("u1"), json={"period": "weekly", "student_ids": ["v1"]}).status_code, 403)
        bp = c.get("/v1/exams/blueprints/2", headers=self.h("t1")).json()
        self.assertEqual(bp["marks"], 80)
        self.assertEqual(sum(s["marks"] for s in bp["slots"]), 80)


if __name__ == "__main__":
    unittest.main()

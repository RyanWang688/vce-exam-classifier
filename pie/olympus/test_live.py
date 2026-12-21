"""Local acceptance only. Requires the real gateway and pinned Git objects."""

import unittest
import uuid

from adapter import Store
from audit import profile, read
from engines import HOME, LOCK


class LiveTest(unittest.TestCase):
    def test_end_to_end(self):
        area = HOME / ("acceptance-" + uuid.uuid4().hex)
        print(area, flush=True)
        db = Store(area)
        teacher = db.account("internal-check", "teacher")
        student = db.account("internal-student", "student")
        req = {"seed": 401, "domain": "rates", "variant": 0, "focus": "mixed", "difficulty": "standard"}
        job = db.call(teacher, "generate", req)
        db.work(once=True)
        db = Store(area)
        db.recover()
        self.assertEqual(
            db.call(teacher, "list", {})[0]["status"], "REQUIRES_HUMAN_REVIEW"
        )
        result = db.call(teacher, "detail", job)
        self.assertEqual(result["verified"], 0)
        self.assertEqual(result["claims"], 20)
        self.assertEqual(sum(a["marks"] for a in result["parts"]), 120)
        expected = read(HOME / "methods-01", "summary")[0]
        self.assertNotEqual(result["binding"], expected["binding"])
        self.assertEqual(result["conformance"]["titan"], "tki-227416690a928238")
        self.assertGreater(result["written"], 0)
        from collections import Counter

        from conformance import code
        from engines import NATIVE

        paper = next(area.glob("*/paper"))
        generated = read(paper, "edition")
        self.assertEqual(
            Counter(code(q["family"], [None], {})[0] for q in generated["mc"]),
            {"1": 6, "2": 2, "3": 8, "4": 4},
        )
        self.assertIn("suggestion", generated["figures"]["B1"]["program"])
        self.assertEqual(read(paper, "native2-review")["commit"], NATIVE)
        for n in [1, 2]:
            envelope = db.call(teacher, "exchange", {**job, "paper": n})
            self.assertEqual(envelope["exam"]["blueprint"]["marks"], 40 * n)
            for role in ["student", "teacher"]:
                args = {**job, "name": f"exam{n}-{role}"}
                self.assertEqual(db.call(teacher, "artifact", args)[:4], b"%PDF")
                with self.assertRaises(PermissionError):
                    db.call(student, "artifact", args)
        with self.assertRaises(ValueError):
            db.call(teacher, "artifact", {**job, "name": "../other"})
        review = {
            **job,
            "decision": "COMMENT",
            "note": "internal regression",
            "binding": "invalid",
        }
        with self.assertRaises(ValueError):
            db.call(teacher, "review", review)
        review["binding"] = result["binding"]
        for decision in ["COMMENT", "REJECTED"]:
            review["decision"] = decision
            self.assertTrue(db.call(teacher, "review", review)["recorded"])
        self.assertEqual(len(db.call(teacher, "detail", job)["history"]), 2)
        with self.assertRaises(PermissionError):
            db.call(teacher, "publish", job)
        meta = next(area.glob("*/inputs.json")).parent
        raw = read(meta, "negative")
        self.assertEqual([q["status"] for q in raw[:7]], ["verified"] * 7)
        self.assertTrue(all(q["status"] == "failed" for q in raw[7:11]))
        self.assertEqual(
            len(profile(HOME / "methods-01" / "401", expected["report"])), 32
        )
        self.assertEqual(read(meta, "inputs")["lock"], LOCK)

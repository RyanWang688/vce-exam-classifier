import random
import tempfile
import unittest
from pathlib import Path

from adapter import Store
from audit import inspect
from engines import HOME, digest
from exchange import migrate, structured_tasks
from longform import redesign, storage


class LocalTests(unittest.TestCase):
    def test_access(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Store(Path(folder))
            t = db.account("t", "teacher")
            b = db.account("b", "teacher")
            s = db.account("s", "student")
            request = {"domain": "rates", "seed": 401, "variant": 0, "focus": "mixed", "difficulty": "standard"}
            job = db.call(t, "generate", request)
            self.assertEqual(db.call(t, "generate", request), job)
            self.assertEqual(len(db.call(t, "list", {})), 1)
            for token in (b, s, "invalid"):
                with self.assertRaises(PermissionError):
                    db.call(token, "artifact", dict(**job, name="exam2-teacher"))
            for op in ("assign", "publish", "approve"):
                with self.assertRaises(PermissionError):
                    db.call(t, op, job)
            self.assertFalse(db.call(s, "assignments", {})["assignments"])
            with self.assertRaises(ValueError):
                db.call(t, "generate", dict(**request, marks=999))

    def test_real_evidence(self):
        from audit import read

        base = HOME / "methods-01"
        for r in read(base, "summary"):
            q, report = inspect(base / str(r["seed"]), r["report"])
            for i in (1, 2):
                e = migrate(q, report, i)
                self.assertEqual(e.exam.blueprint.marks, 40 * i)
            self.assertEqual(len(structured_tasks(e, q)), 20)
            q["figures"]["B1"]["root"] += 1
            with self.assertRaises(ValueError):
                structured_tasks(e, q)
        with self.assertRaises(ValueError):
            inspect(base / "401", digest("fake"))

    def test_revise(self):
        q = storage(random.Random(7))
        for i in [1, 2]:
            new = redesign(q, i)
            self.assertEqual(new.total, q.total)
            self.assertEqual(new.parts[:-1], q.parts[:-1])
            self.assertNotEqual(new.parts[-1], q.parts[-1])

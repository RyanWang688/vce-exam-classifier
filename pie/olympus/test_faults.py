"""Fault injection only. Does not contribute to real-paper verification."""

import unittest
import uuid
from unittest.mock import patch

import pymupdf
from adapter import Store
from audit import read
from engines import HOME, digest
from exchange import Envelope, MathematicalExpression, migrate, structured_tasks
from press import questions
from readback import extract


class Faults(unittest.TestCase):
    def test_print_omissions(self):
        def synthetic(body):
            with pymupdf.open() as d:
                d.new_page().insert_text((80, 80), "Instructions")
                d.new_page().insert_text((80, 80), body)
                return d.tobytes()

        for prompt, error in [
            ("Question 1\n1 marks\na.\nFind a root.\n1 mark", "incomplete exam"),
            ("Question 1\n2 marks\na.\nFind a root.\n1 mark", "part total"),
            ("Question 1\n2 marks\na.\nFind a root.", "lost mark"),
            ("Section A\nQuestion 1\nValue?\nA.\n1\nB.\n2", "choice labels"),
            (
                "Section A\nQuestion 1\nValue?\nA.\n1\nB.\n2\nC.\n3\nD.\n4\nE.\n1",
                "choice collision",
            ),
        ]:
            with self.assertRaisesRegex(ValueError, error):
                extract(synthetic(prompt))

    def test_mutations(self):
        base = HOME / "methods-01" / "401"
        edition = read(base, "edition")
        report = read(base, "review")
        packet = migrate(edition, report, 2)
        for k in ("dependency", "choice", "budget"):
            updated = packet.model_dump()
            exam = updated["exam"]
            mc = exam["questions"][0]
            if k == "dependency":
                mc["dependencies"]["prerequisites"] = {"missing": []}
            if k == "choice":
                mc["options"][1]["expression"] = mc["options"][0]["expression"]
            if k == "budget":
                exam["blueprint"]["marks"] = 79
            updated["binding"] = digest(exam)
            with self.assertRaises(ValueError):
                Envelope.model_validate(updated)
        with self.assertRaises(ValueError):
            MathematicalExpression(op="integer", value="x")
        for op in ["pi", "integer"]:
            q = packet.model_dump()
            q["exam"]["questions"][0]["objects"][0]["expression"] = {
                "op": op,
                "args": [],
                "value": 999 if op == "integer" else None,
            }
            q["binding"] = digest(q["exam"])
            q["evidence"][0]["binding"] = q["binding"]
            altered = Envelope.model_validate(q)
            with self.assertRaises(ValueError):
                structured_tasks(altered, edition)
        changed = questions(401, edition["knowledge"], "rates", 1)
        self.assertIn("lower bound", changed[4][3].parts[-1].criteria[-1])

    def test_upstream_interruption(self):
        db = Store(HOME / ("outage-" + uuid.uuid4().hex))
        t = db.account("test", "teacher")
        job = db.call(t, "generate", {"seed": 401, "variant": 0, "domain": "rates", "focus": "mixed", "difficulty": "standard"})
        with patch("adapter.open_batch", side_effect=TimeoutError):
            db.work(once=True)
        self.assertEqual(db.call(t, "list", {})[0]["status"], "FAILED")
        with self.assertRaises(ValueError):
            db.call(t, "artifact", {**job, "name": "exam1-student"})
        with self.assertRaises(PermissionError):
            db.call(t, "approve", job)

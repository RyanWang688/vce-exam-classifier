import json
import unittest

from engines import LOCK, digest
from exchange import Envelope, Exam, tree
from exchange import MathematicalExpression as Expr


class ContractTests(unittest.TestCase):
    def test_expression(self):
        for x in (3, "x", ["div", -3, 2], ["add", 2, ["pow", "x", 3]]):
            Expr.model_validate(tree(x))
        for x in (["div", 1, 0], "sin(x)", "1+2"):
            with self.assertRaises((ValueError, IndexError)):
                if isinstance(x, str):
                    Expr(op="symbol", value=x)
                else:
                    Expr.model_validate(tree(x))
        with self.assertRaises(ValueError):
            Expr(op="integer", value=True)

    def test_drift(self):
        part = {
            "id": "a",
            "text": "prompt",
            "marks": 1,
            "solution": [{"working": "step"}],
            "rubric": [{"description": "method", "marks": 1}],
            "obligations": [{"part": "a", "target": "method"}],
        }
        q = {
            "id": "I",
            "curriculum": {"subject": "Methods 3/4", "area": "Calculus"},
            "context": {"text": "context", "tables": [], "figures": []},
            "objects": [],
            "parts": [part],
            "dependencies": {"prerequisites": {}},
            "options": [],
            "difficulty": {"target": "test", "predicted": None},
        }
        exam = Exam(
            protocol=LOCK["protocol"],
            paper_id="test",
            version=1,
            seed=0,
            blueprint={"minutes": 1, "technology": False, "marks": 1},
            provenance={
                "engines": {},
                "source_version": "test",
                "aggregate_sha256": "test",
            },
            questions=[q],
            artifacts=[],
        )
        obj = Envelope(
            exam=exam, binding=digest(exam.model_dump()), evidence=[], reviews=[]
        )
        for field in ("text", "marks", "solution", "rubric"):
            row = obj.model_dump()
            p = row["exam"]["questions"][0]["parts"][0]
            p[field] = {"text": "reworded", "marks": 2, "solution": [], "rubric": []}[
                field
            ]
            with self.assertRaises(ValueError):
                Envelope.model_validate(row)
        q["dependencies"]["prerequisites"] = {"a": ["a"]}
        with self.assertRaises(ValueError):
            Exam.model_validate({**exam.model_dump(), "questions": [q]})

    def test_lock(self):
        self.assertEqual(len(set(LOCK["seeds"])), 10)
        self.assertEqual(sum(LOCK["marks"]), 120)
        self.assertEqual(LOCK["production"], "HOLD")
        json.dumps(Envelope.model_json_schema())

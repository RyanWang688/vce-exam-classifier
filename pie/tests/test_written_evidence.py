import runpy
import unittest
from hashlib import sha256
from pathlib import Path

import pymupdf
from vce_pie.oracle.assessment_author import teacher
from vce_pie.oracle.evidence_policy import contrast, demonstrations, derive, infer
from vce_pie.oracle.logos import Rules
from vce_pie.oracle.written_exam import (
    check_context,
    outline,
    recover,
    visible_values,
    written_exam,
)

module = runpy.run_path(str(Path(__file__).parents[1] / "tools" / "ten_readiness.py"))


class EvidenceTests(unittest.TestCase):
    def test_contradictions(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            infer([(0, (0, 0, 0, 0))])
        with self.assertRaisesRegex(ValueError, "conflicting"):
            infer(demonstrations(0, 0) + [(1, (1, 0, 0, 0))])
        with self.assertRaises(ValueError):
            teacher({"mode": "written", "seed": "4"})

    def test_method(self):
        for a in (0, 1):
            for d in (0, 1):
                policy = derive(a, d)
                for i in range(64):
                    y = policy.award(i)
                    self.assertEqual(y, policy.award(i ^ 32))
                    self.assertEqual(
                        y, policy.award((i & ~6) | ((i & 2) << 1) | ((i & 4) >> 1))
                    )
                    self.assertEqual(
                        y,
                        (
                            bool(i & 1) and (a or bool(i & 6)),
                            bool(i & 6),
                            bool(i & 8) and (d or bool(i & 16)),
                            bool(i & 16),
                        ),
                    )
        for domain in ("rates", "proportions"):
            x, left = contrast(23, domain, derive(1, 0))
            y, right = contrast(23, domain, derive(0, 1))
            self.assertEqual(left["answers"], right["answers"])
            self.assertNotEqual(*left["answers"])
            self.assertNotEqual(x.note, y.note)
            self.assertNotEqual(x.parts, y.parts)

    def test_print(self):
        rules = Rules(
            (("sin", ("cos", 1)), ("cos", ("sin", -1))), (("u", "v", 1), ("v", "u", 1))
        )
        books, meta = written_exam(rules, 7, "rates", 1, 0)
        self.assertEqual(sum(x[2] for x in meta["pages"]), 40)
        self.assertTrue(all(sum(t) == 35 for _, t in outline("rates")))
        with pymupdf.open(stream=books["student"][1], filetype="pdf") as doc:
            self.assertIn("Do not use", doc[0].get_text())
            self.assertEqual(visible_values(doc[2].get_text()), ["6", "20/3"])
            with self.assertRaisesRegex(ValueError, "changed definition"):
                check_context(
                    doc[-2].get_text(), doc[-1].get_text().replace("cos", "sin")
                )
            with self.assertRaises(ValueError):
                visible_values(
                    doc[2].get_text().replace("same length", "unknown length")
                )
            doc.select([0, *range(2, len(doc))])
            with self.assertRaisesRegex(ValueError, "paired diagram"):
                recover(doc.tobytes())

    def test_triage(self):
        def h(k):
            return sha256(str(k).encode()).hexdigest()

        rows = [
            {
                "id": h(i)[:32],
                "paper_sha256": h("p"),
                "request_sha256": h(i + 10),
                "evidence_status": "question_confirmed",
                "visual_role": "none",
                "visual_sha256": None,
                "page_chain_sha256": h(i + 20),
                "response_kind": "working",
            }
            for i in range(10)
        ]
        data = {
            "protocol": "convergence-ten/proposal-1",
            "receipts": {k: h(k) for k in module["RECEIPTS"]},
            "items": rows,
        }
        check = module["triage"]
        self.assertEqual(check(data), [])
        for bad in (
            {"visual_role": "essential"},
            {"answer": 0},
            {"evidence_status": "unknown"},
            {"id": rows[1]["id"]},
            {"request_sha256": rows[1]["request_sha256"]},
            *({"paper_sha256": s} for s in module["EXPOSED"]),
        ):
            self.assertTrue(check({**data, "items": [{**rows[0], **bad}, *rows[1:]]}))
        self.assertTrue(check({**data, "items": rows[:-1]}))

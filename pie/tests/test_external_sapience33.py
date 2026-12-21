"""External comparator controls. Synthetic fixtures only, never a solver."""

import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "external33", Path(__file__).resolve().parents[1] / "tools/grade_sapience33.py"
)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


class Controls(unittest.TestCase):
    def setUp(self):
        q = {
            "record_id": "synthetic",
            "subject": "Mathematical Methods",
            "question_type": "short answer",
            "marks": 1,
            "text": "x",
            "sub_parts": [],
            "figures": [],
            "evidence": {"question": "not_verified", "defects": []},
        }
        sr = {
            "problem_id": "synthetic",
            "latency_ms": 2.0,
            "part_results": [{"label": "main", "answer_latex": "x"}],
            "reasoning_ir": {
                "question_id": "synthetic",
                "goals": [{"part_label": "main"}],
            },
        }
        attestation = {
            "independent_mode": True,
            "retrieval_disabled": True,
            "author_materials_excluded": True,
            "schema_extra_forbidden": True,
            "fresh_reasoner_instance": True,
            "retrieval_calls_during_solve": 0,
            "evidence_tier": "student_visible_only",
        }
        self.q = q
        self.r = {
            "problem_id": "synthetic",
            "request_version": g.VERSION,
            "contract_version": g.VERSION,
            "engine_commit": g.BASE,
            "input_sha256": g.canonical(g.request(q)),
            "isolation_attestation": attestation,
            "prediction_sha256": g.canonical(
                {k: v for k, v in sr.items() if k != "latency_ms"}
            ),
            "solve_result": sr,
        }

    def test_hash_policy(self):
        self.r["solve_result"]["latency_ms"] = 900
        g.verify_record(self.q, self.r)
        self.r["solve_result"]["part_results"][0]["answer_latex"] = "y"
        with self.assertRaisesRegex(ValueError, "prediction digest"):
            g.verify_record(self.q, self.r)

    def test_input_not_covered_by_prediction(self):
        self.q["text"] = "z"
        with self.assertRaisesRegex(ValueError, "input digest"):
            g.verify_record(self.q, self.r)

    def test_linkage(self):
        self.r["problem_id"] = "other"
        with self.assertRaisesRegex(ValueError, "identity"):
            g.verify_record(self.q, self.r)

    def test_isolation_not_covered_by_prediction(self):
        self.r["isolation_attestation"]["retrieval_calls_during_solve"] = 1
        with self.assertRaisesRegex(ValueError, "attestation"):
            g.verify_record(self.q, self.r)

    def test_raw_pin_even_if_rehashed(self):
        candidate = json.dumps(self.r).encode()
        self.assertNotEqual(hashlib.sha256(candidate).hexdigest(), g.FROZEN)
        with self.assertRaisesRegex(ValueError, "artifact mismatch"):
            g.pinned(Path(__file__), g.FROZEN)


if __name__ == "__main__":
    unittest.main()

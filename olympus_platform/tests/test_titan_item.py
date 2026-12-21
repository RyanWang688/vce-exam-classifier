import json
import unittest
from typing import ClassVar

from titan_ki import service


class ClassifyItem(unittest.TestCase):
    REQ: ClassVar[dict] = {"subject": "MM", "stem": "Let f(x) = x^3 - 3x for x ∈ [-2, 2].",
           "parts": [{"label": "a", "text": "Find the coordinates of the stationary points of f.", "marks": 2},
                     {"label": "b", "text": "Find the area bounded by the graph of f and the x-axis between x = 0 and x = 2.", "marks": 3}]}

    def test_labels_and_redaction(self):
        env = service.call("classify_item", self.REQ)
        self.assertEqual(env["status"], "ok")
        self.assertNotIn("stationary", json.dumps(env["request"]), "wording never echoed")
        self.assertNotIn("x^3", json.dumps(env["request"]))
        parts = {p["label"]: p for p in env["result"]["parts"]}
        self.assertIn("derivative", parts["a"]["math_objects"])
        self.assertIn("antiderivative_integral", parts["b"]["math_objects"])
        self.assertTrue(all(c["node"].startswith("VCE.MM.U34.") for p in parts.values() for c in p["curriculum_nodes"]))
        self.assertEqual(env["result"]["question"]["cognitive"]["multi_step"], True)
        self.assertIn("classify_item", service.call("capabilities")["capabilities"])

    def test_empty_request_rejected(self):
        with self.assertRaises(service.ServiceError):
            service.call("classify_item", {"subject": "MM"})


if __name__ == "__main__":
    unittest.main()

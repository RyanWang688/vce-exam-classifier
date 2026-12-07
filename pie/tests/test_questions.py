from dataclasses import replace
from os import environ
from pathlib import Path
from unittest import TestCase

from vce_pie.questions import development_batch


class BatchTests(TestCase):
    def test_development_batch(self):
        batch = development_batch()
        self.assertEqual(len(batch), 30)
        self.assertEqual(len({q.id for q in batch}), 30)
        self.assertEqual(len({q.stem for q in batch}), 30)
        self.assertEqual(
            {q.intent.difficulty.level for q in batch if q.id.startswith("ALG-")},
            {1, 3, 5, 7, 9, 10},
        )
        self.assertTrue(all(q.intent.marks == len(q.solution) for q in batch))
        for prefix in ("ALG", "CAL", "PROB"):
            self.assertEqual(sum(q.id.startswith(prefix + "-") for q in batch), 10)

    def test_gateway_with_mie(self):
        try:
            import mie
            from vce_pie.math_gateway import review
        except ImportError as exc:
            if environ.get("ATHENA_STRICT_MIE") == "1":
                self.fail(f"MIE import required for strict acceptance: {exc}")
            self.skipTest("Local MIE runtime is required")
        if expected := environ.get("ATHENA_MIE_SOURCE"):
            self.assertEqual(Path(mie.__file__).resolve().parent, Path(expected).resolve())

        batch = development_batch()
        for q in batch:
            with self.subTest(id=q.id):
                self.assertEqual(review(q).state, "MATH_VERIFIED")
        for index, wrong in ((0, "{4}"), (4, "{-3,1}"), (10, "0"), (20, "1")):
            with self.subTest(wrong=wrong):
                self.assertEqual(review(replace(batch[index], expected_answer=wrong)).state, "REJECTED")
        unsupported = replace(batch[0], problem=replace(batch[0].problem, kind="unsupported"))
        self.assertEqual(review(unsupported).state, "DRAFT")

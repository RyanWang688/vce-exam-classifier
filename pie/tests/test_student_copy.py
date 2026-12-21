from collections import Counter
from dataclasses import replace
from inspect import signature
from os import environ
from unittest import TestCase

from vce_pie.adversarial import A1
from vce_pie.construction import FAMILIES, QuestionSpecification, construct, research_cohort
from vce_pie.quality import review_student_copy
from vce_pie.question_language import UnsupportedQuestion, parse_question
from vce_pie.student_solver import solve_visible


def require_mie(test):
    try:
        from mie.math_engine import parse_math_expression  # noqa: F401
    except ImportError as exc:
        if environ.get("ATHENA_STRICT_MIE") == "1":
            test.fail(f"MIE required: {exc}")
        test.skipTest("Local MIE runtime is required")


class StudentCopyTests(TestCase):
    def test_graph_selection(self):
        selected = construct(QuestionSpecification("definite-integral", 1, ("secant-rate",)))
        self.assertEqual(selected.family.task, "average")
        linked = construct(QuestionSpecification("tangent-line", 0, cognitive_targets=("connect-prior-result",)))
        self.assertEqual(linked.family.task, "tangent-parts")
        with self.assertRaises(ValueError):
            construct(QuestionSpecification("definite-integral", 1, ("binomial-event",)))

    def test_cohort_end_to_end(self):
        require_mie(self)
        self.assertEqual(tuple(signature(solve_visible).parameters), ("student_text",))
        results = Counter()
        items = list(research_cohort())
        self.assertEqual(len(items), 128)
        self.assertEqual(len({q.student_text for q in items}), len(items))
        self.assertEqual(len({q.family.objective for q in items}), 25)
        for item in items:
            with self.subTest(family=item.family.id, seed=item.specification.seed):
                result = review_student_copy(item, item.student_text)
                results[result.state] += 1
                self.assertIsNotNone(result.solution, result.reason)
                self.assertEqual(result.solution.evidence.digest, item.digest)
                self.assertTrue(all(step.source_lines for step in result.solution.steps))
        self.assertEqual(results, {"MATH_VERIFIED": 128})

    def test_frozen_a1_conditions_and_wrong_answer(self):
        require_mie(self)
        families = {family.task: family for family in FAMILIES}
        self.assertEqual(len(A1), 30)
        for challenge in A1:
            with self.subTest(challenge=challenge):
                f = families[challenge.task]
                item = construct(QuestionSpecification(f.objective, challenge.seed, family=f.id))
                mutated = challenge.apply(item.student_text)
                result = review_student_copy(item, mutated)
                self.assertIn(result.state, {"ABSTAINED", "REJECTED"})
                self.assertIsNone(result.solution)
        wrong = replace(item, expected=(999, 999))
        self.assertEqual(review_student_copy(wrong, item.student_text).state, "REJECTED")

    def test_plain_text_and_mathematical_limits(self):
        require_mie(self)
        published = "Let f(x) = x^2.\nDomain of x: [0, 3].\nFind the single input with f(x) = 4."
        self.assertEqual(solve_visible(published).answers, (2,))
        for variant in (
            published.replace("[0, 3]", "[-3, 3]"),
            published.replace("[0, 3]", "[3, 0]"),
            published.replace("x^2", "x^99"),
            published.replace("x^2", "x^2. A note."),
        ):
            with self.subTest(variant=variant), self.assertRaises(UnsupportedQuestion):
                solve_visible(variant)
        with self.assertRaises(UnsupportedQuestion):
            parse_question("X counts successes in 5 independent trials! Each has success probability 3/5.\nFind P(X = 2).")

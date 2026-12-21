from dataclasses import replace
from unittest import TestCase

from vce_pie.core import Difficulty, MarkStep, PedagogicalIR, methods


class CurriculumTests(TestCase):
    def test_graph_and_intent(self):
        graph = methods()
        intent = PedagogicalIR.create(
            graph, "chain-rule", Difficulty(3, 3, 2, 1, 2, "Identify the inner derivative."),
            [MarkStep("Show the outer rule."), MarkStep("Multiply by the inner derivative.")],
            "Assess the role of the inner derivative.",
        )
        self.assertEqual(intent.prerequisite_skills, ("power-rule",))
        self.assertEqual(intent.marks, 2)
        self.assertEqual(intent.curriculum_version, "vcaa-2023-2027")

    def test_invalid_graphs(self):
        graph = methods()
        first = graph.skills[0]
        for invalid in (("missing",), ("solve-quadratic",)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                replace(graph, skills=(replace(first, prerequisites=invalid), *graph.skills[1:]))
        with self.assertRaises(ValueError):
            replace(graph, skills=graph.skills + (first,))

    def test_invalid_intent(self):
        graph = methods()
        with self.assertRaises(ValueError):
            Difficulty(11, 2, 1, 1, 1, "Outside the range.")
        with self.assertRaises(ValueError):
            MarkStep("Criterion", 0)
        with self.assertRaises(ValueError):
            PedagogicalIR.create(graph, "unknown", None, [], "Missing skill")

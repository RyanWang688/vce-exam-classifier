"""Regression tests for the public ORACLE III declaration boundary."""

import unittest

import sympy as s
from vce_pie.oracle.modelling import Unresolved, solve_copy
from vce_pie.oracle.modelling_examples import PROTOTYPES
from vce_pie.oracle.vector import render_graph, render_table


def scored(student, figure=None):
    model, evidence = solve_copy(student, figure)
    return tuple(
        i.value for d, i in zip(model.declarations, evidence, strict=True) if d.marks
    )


def figure_for(prototype):
    if prototype.graph:
        return render_graph(prototype.graph)
    if prototype.table:
        return render_table(prototype.table)
    return None


class ModellingTests(unittest.TestCase):
    def test_twelve_mechanisms_and_analytical_references(self):
        signatures = set()
        for example in PROTOTYPES:
            with self.subTest(mechanism=example.name):
                student, figure = example.student(), figure_for(example)
                problem, _ = solve_copy(student, figure)
                steps = tuple((p.operation, p.uses) for p in problem.graph.parts)
                signatures.add(steps)
                self.assertEqual(scored(student, figure), example.answer)
        self.assertEqual(len(signatures), 12)

    def test_new_composition_requires_no_registered_prose(self):
        original = PROTOTYPES[1]
        student = original.student().replace(
            "Find place = value(TraceA, t, meet) [1 marks]",
            "Find lead = value(TraceA - TraceB, t, meet + 1) [2 marks]",
        )
        student = student.replace("Two robots", "Two calibration sleds")
        self.assertEqual(scored(student, figure_for(original)), (4, 3))
        problem, _ = solve_copy(student, figure_for(original))
        self.assertEqual(problem.graph.parts[-1].uses, (0,))

    def test_exact_math_rejects_unproven_results(self):
        failing = (
            "Domain x = [-3, 3]\nFind result = root(x^2-1,x) [1 mark]",
            "Domain x = (0, 2]\nFind result = peak(-x,x) [1 mark]",
            "Domain x = [0, 4]\nGiven f = segment(x,2,x,2,1)\nFind result = rate(f,x,2) [1 mark]",
            "Domain x = [0, 2]\nFind result = mass(x-1,x) [1 mark]",
            "Find result = probability(9,5) [1 mark]",
            "Find result = 1/0 [1 mark]",
            "Given TraceA = 14\nFind result = TraceA [1 mark]",
            "Figure: table\nFind result = cell(1,1) [1 mark]",
        )
        for question in failing:
            with self.subTest(question=question), self.assertRaises(Unresolved):
                scored(question)

    def test_piecewise_differentiable_joint(self):
        student = (
            "Domain x = [0, 4]\nGiven v = segment(x^2,4*x-4,x,2,1)\n"
            "Find result = rate(v,x,2) [1 mark]"
        )
        self.assertEqual(scored(student), (s.Integer(4),))

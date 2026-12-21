from fractions import Fraction
from unittest import TestCase

from test_student_copy import require_mie
from vce_pie.adaptive import StudentMasteryProfile, distractors, mechanism_seeds
from vce_pie.cognitive import CognitiveDemandEvaluator
from vce_pie.construction import research_cohort
from vce_pie.curriculum import research_graph
from vce_pie.marking import score_solution
from vce_pie.quality import exact_match
from vce_pie.student_solver import solve_visible


class TeachingTests(TestCase):
    def test_mechanism_seeds(self):
        graph = research_graph()
        seeds = mechanism_seeds()
        self.assertEqual(len(seeds), 55)
        self.assertEqual(len({row.rule for row in seeds.values()}), 55)
        self.assertTrue(all(row.remedial_objective in graph.skills for row in seeds.values()))

    def test_demand_changes_with_work_not_numbers(self):
        require_mie(self)
        evaluator = CognitiveDemandEvaluator()
        solutions = [solve_visible(item.student_text) for item in research_cohort()]
        blocks = {}
        for s in solutions:
            profile = evaluator.evaluate(s)
            self.assertTrue(profile.uncertainty.startswith("PROVISIONAL"))
            blocks.setdefault(s.evidence.conditions.task, []).append(profile)
        self.assertTrue(all(len(set(levels)) == 1 for levels in blocks.values()))
        self.assertGreater(blocks["area"][0].level, blocks["integral"][0].level)
        self.assertGreater(blocks["binomial-conditional"][0].level, blocks["binomial-point"][0].level)

    def test_qualified_wrong_paths_and_student_evidence(self):
        require_mie(self)
        tail_solutions = []
        activated = set()
        options = 0
        for item in research_cohort():
            solution = solve_visible(item.student_text)
            wrong = distractors(solution)
            options += len(wrong)
            activated.update(row.mechanism.id for row in wrong)
            for proposal in wrong:
                self.assertFalse(all(exact_match(e, a) for e, a in zip(proposal.answer, solution.answers)))
            if item.family.task == "binomial-tail" and len(wrong) == 2:
                tail_solutions.append((solution, wrong[0]))
        self.assertGreaterEqual(options, 50)
        self.assertGreaterEqual(len(activated), 10)
        first, second = tail_solutions[:2]
        self.assertEqual(StudentMasteryProfile().next_practice(0)[0], "insufficient evidence")
        one = StudentMasteryProfile().record(first[0], first[1].answer)
        self.assertEqual(one.next_practice(1)[0], "possible misconception")
        self.assertIsNotNone(one.next_practice(1)[2])
        self.assertEqual(one.record(first[0], first[1].answer).next_practice(2)[0], "possible misconception")
        two = one.record(second[0], second[1].answer)
        self.assertEqual(two.next_practice(2)[0], "repeated evidence; teacher review needed")

    def test_structured_64_marking_simulations(self):
        require_mie(self)
        import sympy as sp
        from mie.math_engine import parse_math_expression

        x = sp.Symbol("x", real=True)
        h = sp.Symbol("h", real=True)
        checked = 0
        for item in research_cohort():
            task = item.family.task
            if task not in {"product-derivative", "tangent-parts", "area", "binomial-tail"}:
                continue
            s = solve_visible(item.student_text)
            c = s.evidence.conditions
            if task == "product-derivative":
                f, g = [parse_math_expression(raw).sympy_obj for raw in (c.function, c.other_function)]
                correct = {"expanded": sp.expand(f*g), "derivative": s.answers[0]}
                alternative = {"product_rule": (sp.diff(g, x)*f, sp.diff(f, x)*g), "derivative": s.answers[0]}
                cases = (
                    (correct, ("method", "derivative"), ()),
                    (alternative, ("method", "derivative"), ()),
                    ({"expanded": correct["expanded"]}, ("method",), ()),
                    ({"expanded": 0, "derivative": s.answers[0]}, (), ()),
                )
            elif task == "tangent-parts":
                f = parse_math_expression(c.function).sympy_obj
                point = int(c.arguments[0])
                correct = {"gradient": sp.diff(f, x), "slope": s.answers[0], "intercept": s.answers[1]}
                alternative = (correct | {
                    "difference_quotient": sp.cancel((f.subs(x, point+h)-f.subs(x, point))/h)
                })
                del alternative["gradient"]
                follow = correct | {"slope": s.answers[0]+1, "intercept": s.answers[1]-point}
                cases = (
                    (correct, ("method", "slope", "intercept"), ()),
                    (alternative, ("method", "slope", "intercept"), ()),
                    (follow, ("method", "intercept"), ("intercept",)),
                    ({"slope": s.answers[0], "intercept": s.answers[1]}, (), ()),
                )
            elif task == "area":
                f = parse_math_expression(c.function).sympy_obj
                a, b = map(int, c.domain[1:-1].split(", "))
                root, = sp.solve(f, x)
                correct = {"antiderivative": sp.integrate(f, x), "partition": (a, root, b), "area": s.answers[0]}
                cases = (
                    (correct, ("antiderivative", "partition", "area"), ()),
                    (correct | {"antiderivative": correct["antiderivative"]+7}, ("antiderivative", "partition", "area"), ()),
                    (correct | {"area": sp.integrate(f, (x, a, b))}, ("antiderivative", "partition"), ()),
                    (correct | {"partition": (a, b)}, ("antiderivative",), ()),
                )
            else:
                n, p, k = int(c.trials), Fraction(c.probability), int(c.arguments[0])
                correct = {"model": (n, p), "counts": tuple(range(k, n+1)), "probability": s.answers[0]}
                cases = (
                    (correct, ("model", "counts", "probability"), ()),
                    (correct | {"counts": tuple(range(k+1, n+1))}, ("model",), ()),
                    (correct | {"probability": 0}, ("model", "counts"), ()),
                    ({"probability": s.answers[0]}, (), ()),
                )
            for claims, awarded, carry in cases:
                with self.subTest(task=task, seed=item.specification.seed, claims=claims):
                    result = score_solution(s, claims)
                    self.assertEqual(result.earned, awarded)
                    self.assertEqual(result.follow_through, carry)
                checked += 1
        self.assertEqual(checked, 64)

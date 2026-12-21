from fractions import Fraction
from pathlib import Path
from unittest import TestCase

from test_student_copy import require_mie
from vce_pie.prometheus.cohorts import advanced_requests, c1_metrics, demand_signature, ladder_requests
from vce_pie.prometheus.construction import construct
from vce_pie.prometheus.curriculum import audit_legacy, crosswalk
from vce_pie.prometheus.model import Request
from vce_pie.prometheus.nexus import VERSION, solve_request
from vce_pie.prometheus.verification import review


class PrometheusTests(TestCase):
    def test_six_ladders_and_advanced_cohort(self):
        require_mie(self)
        known = {}
        for name, band, spec in ladder_requests():
            item = construct(spec)
            evidence = review(item, item.text)
            self.assertEqual(evidence.mathematics, "LOCALLY VERIFIED", evidence.reason)
            self.assertEqual(evidence.semantics, "EQUIVALENT")
            observed = set(evidence.solution.problem.graph.operations)
            self.assertLess(known.get(name, set()), observed, (name, band))
            known[name] = observed
        self.assertEqual(len(known), 6)
        unique = set()
        for name, spec in advanced_requests():
            item = construct(spec)
            result = review(item, item.text)
            self.assertEqual(result.mathematics, "LOCALLY VERIFIED", (name, result.reason))
            self.assertGreaterEqual(len(demand_signature(result.solution)), 3)
            self.assertGreaterEqual(result.solution.problem.graph.depth, 3)
            unique.add(item.digest)
        self.assertEqual(len(unique), 60)

    def test_c1_preserves_denominators(self):
        require_mie(self)
        result = c1_metrics(Path(__file__).with_name("fixtures") / "prometheus-C1.json")
        self.assertEqual(sum(g["requests"] for g in result["by_request_group"].values()), 100)
        self.assertEqual(result["by_request_group"]["existing"]["engineering_delivery"], 25)
        self.assertEqual(result["by_request_group"]["novel"]["engineering_delivery"], 70)
        self.assertEqual(sum(result["failure_reasons"].values()), 5)

    def test_alternative_channels_and_same_answer_changes(self):
        require_mie(self)
        item = construct(Request(("compose", "parameter", "integral"), 8, alternatives=2))
        base = review(item, item.text)
        self.assertTrue(base.integrity)
        self.assertEqual(base.mathematics, "LOCALLY VERIFIED", base.reason)
        alternative = item.text.replace("Let ", "Suppose ").replace("^2","²").replace(
            "Expand the formula for h(x).", "Write an expanded rule for h."
        ).replace("Give the exact range of h.", "State the image of h.")
        changed = review(item, alternative)
        self.assertFalse(changed.integrity)
        self.assertEqual(changed.semantics, "EQUIVALENT", changed.reason)
        self.assertEqual(tuple(x.value for x in base.solution.steps), tuple(x.value for x in changed.solution.steps))
        p = construct(Request(("variance",), 20))
        target = p.problem.model.trial.event
        changed = review(p, p.text.replace(f"The target event is X >= {target}.",
                                           f"The target event is X >= {target-1}."))
        self.assertEqual(changed.semantics, "CHANGED")
        self.assertEqual(changed.mathematics, "LOCALLY VERIFIED")
        self.assertEqual(changed.solution.steps[-1].value, review(p,p.text).solution.steps[-1].value)
        omitted = review(item, item.text.replace("Define h = f composed with g.\n", ""))
        self.assertEqual(omitted.semantics, "ABSTAINED")

    def test_semantic_variants_and_scope_edges(self):
        require_mie(self)
        for seed in (3, 17, 44, 109, 502, 829):
            q = construct(Request(("roots", "area"), seed))
            for candidate, sem, state in (
                (q.text.replace("Let ", "Suppose ").replace("^2", "²"), "EQUIVALENT", "LOCALLY VERIFIED"),
                (q.text.replace("Determine the admissible inputs of f.", "State the domain of f."), "EQUIVALENT", "LOCALLY VERIFIED"),
                (q.text.replace("Find all zeros of f on its admissible domain.", "Solve f(x) = 0 on the domain."), "EQUIVALENT", "LOCALLY VERIFIED"),
                (q.text.replace("Use (a).", "Use (z).", 1), "ABSTAINED", "NOT RUN"),
                (q.text.replace(" for x in ", " on or near "), "ABSTAINED", "NOT RUN"),
            ):
                observed = review(q,candidate)
                self.assertFalse(observed.integrity)
                self.assertEqual((observed.semantics,observed.mathematics), (sem,state), observed.reason)
        q = construct(Request(("conditional",), 17))
        trial = q.problem.model.trial
        changed = q.text.splitlines()
        changed[0] = f"A batch contains {trial.count} independent tests, each passing with probability {trial.chance}. Let X be the number of passes."
        self.assertEqual(review(q,"\n".join(changed)).semantics,"EQUIVALENT")
        from vce_pie.prometheus.solve import solve_student_text
        for source in (
            "Let f(x) = x^2+1 for x in [-2, 2].\n(a) State the domain of f.\n(b) Solve f(x) = 0 on the domain. Use (a).",
            "Let f(x) = x^2-1 for x in [-2, 2].\n(a) State the domain of f.\n(b) Solve f(x) = 0 on the domain. Use (a).",
        ):
            result = solve_student_text(source)
            self.assertIn(len(result.steps[-1].value), (0,2))

    def test_adapter_does_not_accept_private_hints(self):
        require_mie(self)
        q = construct(Request(("roots",), 1))
        payload = {"version": VERSION, "student_text": q.text}
        self.assertEqual(solve_request(payload)["upstream"], "BLOCKED")
        with self.assertRaises(ValueError):
            solve_request(payload | {"expected": Fraction(2)})

    def test_additional_forms_certify_edges(self):
        require_mie(self)
        from vce_pie.prometheus.solve import solve_student_text
        for goals in (("trigonometry","roots","parameter"),("piecewise","extrema","integral"),
                      ("exponential","range","integral")):
            q = construct(Request(goals,8))
            result = review(q,q.text)
            self.assertEqual(result.mathematics,"LOCALLY VERIFIED",result.reason)
            if goals[0]=="trigonometry":
                self.assertEqual([count for _,count in result.solution.steps[-1].value],[0,2,2,1,0])
            if goals[0]=="piecewise":
                self.assertEqual(len(next(s.value for s in result.solution.steps if s.operation=="stationary")),0)
                bad = q.text.replace("3 - 3*x", "4 - 3*x")
                self.assertEqual(review(q,bad).mathematics,"ABSTAINED")
    def test_legacy_semantic_bias(self):
        problems = {a[0]: a[2] for a in audit_legacy()}
        self.assertEqual(problems["roots"], "solve-quadratic")
        self.assertEqual(problems["binomial-variance"], "discrete-variance")
        self.assertEqual(problems["binomial-not-all"], "probability-complement")
        self.assertEqual(len(crosswalk()), 25)

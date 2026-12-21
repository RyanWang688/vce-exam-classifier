import re
import unittest
from pathlib import Path

from olympus_platform.learner import models as M
from olympus_platform.solver.adjudicate import (
    adjudicate_questions,
    compare,
    student_view,
)
from olympus_platform.solver.independent import solve_question


def Q(ctx, *texts, keys=()):
    parts = []
    for i, t in enumerate(texts):
        ak = (M.AnswerKey(operation="stated_result", answer=keys[i], role="final", source="rubric", verified=False),) if i < len(keys) and keys[i] else ()
        parts.append(M.QuestionPart(id=f"a:Q1:{'abcdef'[i]}", question_id="a:Q1", marks=2, text=t, answer_keys=ak))
    return M.Question(id="a:Q1", assessment_id="a", number="Q1", kind="short_answer", context_text=ctx, parts=tuple(parts))


def solve(q):
    return {r.part_id[-1]: r for r in solve_question(student_view(q))}


class Isolation(unittest.TestCase):
    def test_refuses_teacher_fields(self):
        q = Q("Let $f(x)=k x$.", "Find $k$ such that $f(1)=2$.", keys=("k=2",))
        with self.assertRaises(PermissionError):
            solve_question(q.model_dump(mode="json"))

    def test_solver_source_never_reads_teacher_fields(self):
        root = Path(__file__).resolve().parents[1] / "solver"
        for f in ("independent.py", "typmath.py", "tasks.py", "figure.py"):
            src = (root / f).read_text(encoding="utf-8")
            body = src.split("FORBIDDEN = ", 1)[-1].split("\n", 1)[-1] if "FORBIDDEN = " in src else src
            for word in ("answer_keys", "rubric", "mc_key", "distractors", ".solution"):
                self.assertIsNone(re.search(rf"\b{re.escape(word)}\b", body), f"{f} mentions {word}")


class Solving(unittest.TestCase):
    def test_constant_from_integral_condition(self):
        r = solve(Q("Let $u(x)=x^2$.", "Find the real constant $k$ such that $k integral_0^(1) (2+2u(x))^2 u'(x) dif x=1$."))
        self.assertEqual((r["a"].status, r["a"].answer), ("solved", "k=3/28"))

    def test_conditions_accumulate_across_parts(self):
        r = solve(Q("Let $f(x)=2k x^3-2k^2+2$ and $k$ is a real constant.",
                    "Given that $f(-1)=2$, find all possible values of $k$.",
                    "It is now known that $integral_(-1)^1 f(x) dif x=0$. Determine $k$."))
        self.assertEqual(r["a"].answer, "k=-1 or k=0")
        self.assertEqual(r["b"].answer, "k=-1")

    def test_ambiguous_single_value_abstains(self):
        r = solve(Q("Let $f(x)=x^2-k^2$.", "Determine $k$ given that $f(0)=-4$."))
        self.assertEqual(r["a"].status, "abstained")
        self.assertIn("several solutions", r["a"].reason)

    def test_instead_does_not_carry(self):
        r = solve(Q("Let $f(x)=k x$.", "Given that $f(1)=3$, find $k$.", "Instead, suppose $f(2)=4$. Find $k$."))
        self.assertEqual((r["a"].answer, r["b"].answer), ("k=3", "k=2"))

    def test_identity_coefficients(self):
        r = solve(Q("Let $F(x)=A sin(x) + B cos^2 (x) sin(x)$.", "Find the coefficients such that $F'(x)=cos(x) sin^2 (x)$ for all real $x$."))
        self.assertEqual(r["a"].answer, "A=1/3, B=-1/3")

    def test_density_and_survival(self):
        r = solve(Q("A delay $X$ has density $f(x)=k(6-x)$ for $0<=x<=6$ and zero elsewhere.",
                    "Find $k$ and verify the density conditions.", "Obtain a formula for $Pr(X>t)$ within the support."))
        self.assertEqual(r["a"].answer, "k=1/18")
        self.assertIn({"density_nonnegative": "proved"}, r["a"].checks)
        self.assertEqual(r["b"].answer, "(t - 6)^2/36")

    def test_negative_density_rejected(self):
        r = solve(Q("A delay $X$ has density $f(x)=k(x-2)$ for $0<=x<=6$ and zero elsewhere.", "Find $k$."))
        self.assertEqual(r["a"].status, "abstained")  # k=1/6 normalises but is negative on [0, 2): Z3 refutes it
        self.assertIn({"density_nonnegative": "refuted"}, r["a"].checks)
        ok = solve(Q("A delay $X$ has density $f(x)=k(x-6)$ for $0<=x<=6$ and zero elsewhere.", "Find $k$."))
        self.assertEqual(ok["a"].answer, "k=-1/18")  # negative k, non-negative density: valid

    def test_fastest_rise_and_maximum(self):
        r = solve(Q("The depth is $D(t)=7-4 cos((pi t)/10)$, where $0<=t<=20$.",
                    "State the range and the time of maximum depth.", "At what time is the water rising fastest? Give this rate."))
        self.assertEqual(r["a"].components, {"range": ["[3, 11]"], "time": ["t=10"]})
        self.assertEqual(r["b"].components, {"time": ["t=5"], "rate": ["2*pi/5"]})

    def test_unrecognised_task_abstains(self):
        r = solve(Q("A pump delivers water.", "Give a mathematical argument establishing whether this rule still works."))
        self.assertEqual(r["a"].status, "abstained")


class Adjudication(unittest.TestCase):
    def test_agreement_trusts_key_conflict_does_not(self):
        q = Q("A delay $X$ has density $f(x)=k(6-x)$ for $0<=x<=6$.", "Find $k$.", "Find $k$.", keys=("k=2/36", "k=1/12"))
        q2, rep = adjudicate_questions([q])
        ks = [p.answer_keys[0] for p in q2[0].parts]
        self.assertEqual([k.verified for k in ks], [True, False])
        self.assertEqual(rep["newly_trusted_marks"], 2)
        self.assertEqual(len(rep["conflicts"]), 1)

    def test_judgement_part_is_never_confirmed(self):
        """Seed 440 B3e: the key 12/15 is the saving the conclusion rejects; agreeing on it confirms nothing."""
        q = Q("A delay $X$ has density $f(x)=k(6-x)$ for $0<=x<=6$.", "Find $k$.",
              "A manager claims the same benefit if both shuttles experience exactly the same delay. Assess this claim quantitatively.",
              keys=("k=2/36", "12/15"))
        q2, rep = adjudicate_questions([q])
        self.assertEqual([p.answer_keys[0].verified for p in q2[0].parts], [True, False])
        self.assertEqual(rep["verdicts"]["judgement"], 1)
        self.assertIn("judgement", [t["verdict"] for t in rep["teacher_review"]])

    def test_compare_uses_rhs_of_named_lhs(self):
        r = solve(Q("A delay $X$ has density $f(x)=k(6-x)$ for $0<=x<=6$.", "Find $k$.", "Obtain a formula for $Pr(X>t)$."))
        self.assertEqual(compare(r["b"], "Pr(X>t)=(1-t/6)^2")["verdict"], "agree")


if __name__ == "__main__":
    unittest.main()


class ExactValues(unittest.TestCase):
    """sympy's nsimplify turned 1561/5 into a product of fractional powers, so a correct MC key went unconfirmed."""

    def test_rationals_are_left_alone(self):
        import sympy as sp

        from olympus_platform.solver.exact import exact
        from olympus_platform.solver.mc import solve_mc

        self.assertEqual(exact(sp.Rational(1561, 5)), sp.Rational(1561, 5))
        self.assertEqual(exact(312.2), sp.Rational(1561, 5))
        self.assertEqual(exact(1.4142135623730951), sp.sqrt(2))
        changed = [r for q in (1, 2, 3, 5) for p in range(-3000, 3000, 7) if exact(r := sp.Rational(p, q)) != r]
        self.assertEqual(changed, [])
        r = solve_mc({"context_text": "The mean value of $f(x)=6x^4+5$ on $[0,4]$ is",
                      "options": ["A. 6244/5", "B. 1541", "C. 1561/5", "D. 773", "E. 1536/5"]})
        self.assertEqual((r.status, r.choice), ("solved", "C"))

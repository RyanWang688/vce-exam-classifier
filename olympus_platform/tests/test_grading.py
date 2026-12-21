import json
import tempfile
import unittest
from pathlib import Path

from olympus_platform.grading import service as G
from olympus_platform.grading.grader import grade_part
from olympus_platform.learner import importers as I
from olympus_platform.learner import models as M
from olympus_platform.learner.store import Actor, Store

SYS = Actor("system", "system", "s1")


def write_paper(root: Path):
    """Original fixture: two MC items, a derivative, a tangent, a solve with a domain, an 'exact' probability."""
    def part(pid, marks, text):
        return {"id": pid, "marks": marks, "text": text, "obligations": [],
                "rubric": [{"description": "r", "marks": marks}], "solution": [{"working": "w"}]}
    exam = {"paper_id": "MM-2-G", "version": 1, "blueprint": {"marks": 11, "minutes": 30, "technology": True}, "questions": [
        {"id": "A1", "context": {"text": "Let $f(x)=x^3$. Find $f'(2)$."}, "dependencies": {},
         "options": [{"label": x, "expression": {"op": "integer", "args": [], "value": v}} for x, v in zip("ABCDE", [12, 8, 6, -12, 4], strict=True)],
         "parts": [part("A1.a", 1, "Let $f(x)=x^3$. Find $f'(2)$.")]},
        {"id": "B1", "context": {"text": "Let g(x) = e^(2x) + 1."},
         "dependencies": {"prerequisites": {"B1a": [], "B1b": ["B1a"]}},
         "parts": [part("B1a", 1, "Find g'(x)."), part("B1b", 2, "Find the equation of the tangent to the graph of g at x = 0.")]},
        {"id": "B2", "context": {"text": "Let h(x) = (x - 1)(x - 3)(x - 5) for x ∈ [0, 4]."}, "dependencies": {},
         "parts": [part("B2a", 2, "Solve h(x) = 0."), part("B2b", 2, "Find Pr(Y > 1) exactly, where Y ~ Bi(2, 1/2)."),
                   part("B2c", 3, "Find the value of the parameter m.")]},
    ]}
    root.joinpath("bundle.json").write_text(json.dumps({"protocol": "olympus-unified/1", "production": "HOLD", "papers": [{"exam": exam}]}), encoding="utf-8")
    root.joinpath("qualification.json").write_text(json.dumps({"parts": []}), encoding="utf-8")

    def task(op, ans, ok=True):
        return {"operation": op, "expr": "", "params": {}, "domain": {}, "proof": {"verified_answer_expr": ans, "status": "verified" if ok else "unverified", "backend": "nexus-test"}}
    root.joinpath("written.json").write_text(json.dumps([
        {"id": "B1a", "marks": 1, "status": "SUBCLAIMS_CHECKED", "tasks": [task("differentiate", "2*exp(2*x)")]},
        {"id": "B1b", "marks": 2, "status": "SUBCLAIMS_CHECKED", "tasks": [task("tangent_gradient", "2"), task("evaluate", "2*x + 2")]},
        {"id": "B2a", "marks": 2, "status": "SUBCLAIMS_CHECKED", "tasks": [task("solve_equation", "(1, 3)")]},
        {"id": "B2b", "marks": 2, "status": "SUBCLAIMS_CHECKED", "tasks": [task("binomial_prob", "1/4")]},
        {"id": "B2c", "marks": 3, "status": "SUBCLAIMS_CHECKED", "tasks": [task("evaluate", "7")]},
    ]), encoding="utf-8")
    root.joinpath("edition.json").write_text(json.dumps({
        "mc": [{"id": "A1", "key": "A", "notes": ["", "Use the tangent gradient", "Divide by the exponent", "Reverse the sign", "Evaluate f"],
                "task": {"op": "differentiate", "answer": 12}}],
        "questions": [{"id": "B1", "parts": [{"id": "B1a", "criteria": ["$g'(x) = 2 e^(2x)$"]},
                                             {"id": "B1b", "criteria": ["Gradient $g'(0)=2$.", "$y = 2x + 2$"]}]},
                      {"id": "B2", "parts": [{"id": "B2a", "criteria": ["$x in {1, 3}$"]},
                                             {"id": "B2b", "criteria": ["$1/4$"]},
                                             {"id": "B2c", "criteria": ["$m = 9$"]}]}]}), encoding="utf-8")


class Grading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        write_paper(cls.root)
        ((cls.a, cls.qs),) = I.assessments_from_bundle(cls.root, "s1", "t1")
        cls.parts = {p.id.split(":")[1]: (q, p) for q in cls.qs for p in q.parts}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def g(self, pid, final="", steps=(), choice=None):
        q, p = self.parts[pid]
        r = M.PartResponse(part_id=p.id, final_answer=final, choice=choice,
                           steps=tuple(M.WorkingStep(index=i, text=t) for i, t in enumerate(steps)))
        return grade_part(q, p, r)

    def test_keys_imported_and_crosschecked(self):
        _q, p = self.parts["B2c"]
        final = next(k for k in p.answer_keys if k.role == "final")
        self.assertFalse(final.verified, "stated m = 9 is not backed by the verified value 7")
        self.assertTrue(next(k for k in self.parts["B1b"][1].answer_keys if k.role == "final").verified)
        self.assertEqual(self.parts["A1.a"][0].mc_key, "A")

    def test_mc_key_is_independently_confirmed_before_auto_grading(self):
        q, part = self.parts["A1.a"]
        self.assertEqual(q.mc_key_status, "confirmed")
        for status in ("disputed", "unchecked"):
            awarded, method, detail, _ = grade_part(q.model_copy(update={"mc_key_status": status}), part,
                                                      M.PartResponse(part_id=part.id, choice="A"))
            self.assertEqual((awarded, method), (0, "abstained"), status)
            self.assertIn("key not trusted", detail["reason"])

    def test_mc(self):
        self.assertEqual(self.g("A1.a", choice="A")[0], 1)
        awarded, _, _, d = self.g("A1.a", choice="D")
        self.assertEqual((awarded, d[0]["category"]), (0, "sign_error"))
        self.assertEqual(self.g("A1.a", choice="B")[3][0]["category"], "wrong_operation_gradient")

    def test_symbolic_and_factor_diagnosis(self):
        self.assertEqual(self.g("B1a", "2e^{2x}")[0], 1)
        self.assertEqual(self.g("B1a", "2 \\exp(2x)")[0], 1)
        awarded, _, _, d = self.g("B1a", "e^(2x)")
        self.assertEqual(awarded, 0)
        self.assertEqual(d[-1]["category"], "constant_factor_error")

    def test_method_marks_from_verified_intermediate(self):
        self.assertEqual(self.g("B1b", "y = 2x + 2")[0], 2)
        awarded, method, detail, _d = self.g("B1b", "y = 2x + 1", steps=["g'(x) = 2e^(2x)", "g'(0) = 2"])
        self.assertEqual((awarded, method), (1, "rubric_step"))
        self.assertEqual(detail["method_evidence"], ["2"])
        self.assertEqual(self.g("B1b", "y = 2x + 1")[0], 0)

    def test_domain_diagnosis(self):
        self.assertEqual(self.g("B2a", "x = 3 or x = 1")[0], 2)
        awarded, _, _, d = self.g("B2a", "x = 1, 3, 5")
        self.assertEqual((awarded, d[-1]["category"]), (0, "domain_restriction_ignored"))

    def test_exact_required(self):
        self.assertEqual(self.g("B2b", "1/4")[0], 2)
        awarded, _, _, d = self.g("B2b", "0.25")
        self.assertEqual((awarded, d[0]["category"]), (0, "exact_answer_required"))

    def test_abstain_and_untrusted(self):
        self.assertEqual(self.g("B1a", "the derivative is big")[1], "abstained")
        awarded, method, detail, _ = self.g("B2c", "m = 9")
        self.assertEqual((awarded, method), (0, "abstained"))
        self.assertIn("untrusted_key", detail["reason"])

    def test_invalid_step_located(self):
        _, _, detail, d = self.g("B1b", "y = 2x + 2", steps=["g'(0) = 2", "2 + 2 = 5"])
        self.assertEqual(detail["first_inconsistent_step"], 1)
        self.assertIn("invalid_step", [x["category"] for x in d])

    def test_store_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            s = Store(Path(td) / "l.sqlite")
            s.add_school(SYS, "s1", "S")
            t = s.add_user(SYS, "t1", "s1", "teacher", ["12A"])
            s.add_student(t, M.StudentProfile(id="v1", school_id="s1", class_ids=("12A",), display_name="V", labels={"kind": "virtual"}))
            stu = s.add_user(SYS, "u1", "s1", "student", ["12A"], student_id="v1")
            s.add_assessment(t, self.a, self.qs)
            s.review_assessment(t, self.a.id, "ok")
            s.publish_assessment(t, self.a.id, [p.id for q in self.qs for p in q.parts if p.verification != "verified"], "pilot")
            s.assign(t, self.a.id, ["v1"])
            sub = M.StudentSubmission(id="sub1", school_id="s1", student_id="v1", assessment_id=self.a.id, responses=(
                M.PartResponse(part_id=self.parts["B1a"][1].id, final_answer="e^(2x)"),
                M.PartResponse(part_id=self.parts["A1.a"][1].id, choice="A")))
            s.submit(stu, sub)
            out = G.grade(s, SYS, "sub1")
            self.assertEqual((out["awarded"], out["available"]), (1, 11))  # every part of the paper gets a state
            self.assertEqual(out["marks_by_state"]["not_attempted"], 9)
            self.assertEqual(sum(out["marks_by_state"].values()), 11)
            self.assertIn("constant_factor_error", out["diagnoses"])
            self.assertEqual(s.records(stu, "marking_evidence", "v1"), [])
            self.assertEqual(len(s.records(t, "marking_evidence", "v1")), sum(len(q.parts) for q in self.qs))
            with self.assertRaises(PermissionError):
                G.grade(s, t, "sub1")



class Intervals(unittest.TestCase):
    """Regression: x>3 used to be judged different from itself (infinite endpoint compared numerically)."""

    def test_unbounded_and_bracket_intervals(self):
        from olympus_platform.grading.answers import equivalent, parse_answer
        cases = [("x>3", "x>3", True), ("x<2", "x<2", True), ("x>=3", "x>3", False), ("x>3", "x>4", False),
                 ("[3, 11]", "3<=y<=11", True), ("[3, 11)", "[3, 11]", False), ("x>3", "(3, 4)", False)]
        for a, b, want in cases:
            self.assertEqual(equivalent(parse_answer(a), parse_answer(b)), want, (a, b))

if __name__ == "__main__":
    unittest.main()


class MultiDemand(unittest.TestCase):
    """Regression (paid model comparison, seed 401 B5b/I4b): a part that asks for several things is keyed by one stated
    result. A student who correctly answered a different demand was marked 0 and given a false diagnosis."""

    def _part(self, text, key, marks=3, rubric=()):
        part = M.QuestionPart(id="a:B5:b", question_id="a:B5", marks=marks, text=text, curriculum_nodes=("N",),
                              rubric=tuple(M.Rubric(description=d, marks=1) for d in rubric),
                              answer_keys=(M.AnswerKey(operation="x", answer=key, role="final", source="rubric", verified=True),))
        return M.Question(id="a:B5", assessment_id="a", number="B5", kind="extended_response", context_text="", parts=(part,)), part

    def grade(self, text, key, ans, rubric=()):
        q, p = self._part(text, key, rubric=rubric)
        aw, method, _, diags = grade_part(q, p, M.PartResponse(part_id=p.id, final_answer=ans))
        return aw, method, [d["category"] for d in diags]

    def test_other_demand_goes_to_the_teacher(self):
        t = "Determine the greatest magnitude of the rate of change, in terms of $T$. Justify the time at which this occurs."
        self.assertEqual(self.grade(t, "t=T", "8/T"), (0, "abstained", []))
        self.assertEqual(self.grade("Find a rule for the inverse function and state its domain.", "x>1",
                                    "f^(-1)(x) = -(1/3) ln((x-1)/5)")[1:], ("abstained", []))

    def test_same_target_is_still_marked_and_diagnosed(self):
        t = "Determine the greatest magnitude of the rate of change, in terms of $T$. Justify the time at which this occurs."
        aw, method, diags = self.grade(t, "t=T", "t=T/2")
        self.assertEqual((aw, method != "abstained"), (0, True))
        self.assertTrue(diags)
        self.assertEqual(self.grade("Find a rule for the inverse function and state its domain.", "x>1", "x>3")[2], ["interval_wrong"])

    def test_single_demand_unchanged_and_working_is_not_a_demand(self):
        self.assertNotEqual(self.grade("Evaluate $f'(-1)$. Show your working.", "9", "7")[1], "abstained")

    def test_rubric_values_separate_another_demand_from_a_wrong_answer(self):
        t = "Determine the greatest magnitude of the rate of change, in terms of $T$. Justify the time at which this occurs."
        crit = ["The rate is $5-4(t/T)^3$.", "Its derivative is $-12/T (t/T)^(2)$.",
                "The magnitude increases to $12/T$ litres per minute squared at $t=T$."]
        self.assertEqual(self.grade(t, "t=T", "12/T", crit), (0, "abstained", []), "the maximum, which the criteria state")
        aw, method, diags = self.grade(t, "t=T", "8/T", crit)
        self.assertEqual((aw, method != "abstained", bool(diags)), (0, True, True), "matches nothing the criteria state")
        self.assertIn("sign_error", self.grade(t, "t=T", "-T", crit)[2])


class StudentNotation(unittest.TestCase):
    """Regression (found while checking model answers): '3cos^3(x)' was unreadable and 'xcos(x)' was read as
    c*o*s*x**2, a wrong value that would have marked a correct student wrong."""

    def test_glued_function_names(self):
        import sympy as sp

        from olympus_platform.grading.answers import equivalent, parse_answer
        x = sp.Symbol("x")
        for raw, want in [("3cos^3(x)-2cos(x)", 3 * sp.cos(x) ** 3 - 2 * sp.cos(x)), ("cos(x)(3cos^2(x)-2)", 3 * sp.cos(x) ** 3 - 2 * sp.cos(x)),
                          ("xcos(x)", x * sp.cos(x)), ("cosx", sp.cos(x)), ("3sinx", 3 * sp.sin(x)), ("xln(x)", x * sp.log(x)),
                          ("cos(pi)", -1), ("ln(1)", 0), ("2sqrt(3)", 2 * sp.sqrt(3))]:
            with self.subTest(raw=raw):
                a = parse_answer(raw)
                self.assertIsNotNone(a)
                self.assertEqual(sp.simplify(a.value - want), 0)
        self.assertTrue(equivalent(parse_answer("x in (1, infinity)"), parse_answer("x>1")))

    def test_unknown_words_are_unreadable_not_misread(self):
        from olympus_platform.grading.answers import parse_answer
        for raw in ["arcsin(x)", "the answer is probably 4", "cost(x)"]:
            self.assertIsNone(parse_answer(raw), raw)
        self.assertEqual(parse_answer("the answer is 4").value, 4)  # a leading label, not a product of letters


class NotationProbe(unittest.TestCase):
    """Regression from the paid notation probe (Haiku wrote realistic student forms of 97 confirmed keys)."""

    def test_equivalent_forms(self):
        from olympus_platform.grading.answers import equivalent, parse_answer
        for a, k in [("t>=16/3 and t<=32/3", "t in [16/3,32/3]"), ("16/3<=t and t<=32/3", "t in [16/3,32/3]"),
                     ("1<=a, a<=4", "1<=a<=4"), ("5>=a>=1", "1<=a<=5"), ("3<x", "x>3"), ("(3,inf)", "x>3"),
                     ("A=1/3; B=-1/3", "A=1/3, quad B=-1/3"), ("A=1/3 B=-1/3", "A=1/3, quad B=-1/3"),
                     ("B=1/3, A=-1", "A=-1, quad B=1/3"), ("5 1/3", "16/3"), ("t=6÷2", "t=6/2"), ("d=sqrt2-1", "d=2(sqrt(2)-1)/2"),
                     ("(20sqrt3)/9", "20/(3 sqrt(3))"), ("u_2'(x)=3cos^3x-2cosx", "u_2'(x)=3 cos^3 (x) - 2 cos(x)"),
                     ("k=0 or k=-1", "k in {-1, 0}")]:
            with self.subTest(a=a):
                self.assertTrue(equivalent(parse_answer(a), parse_answer(k)))

    def test_different_forms_stay_different(self):
        from olympus_platform.grading.answers import equivalent, parse_answer
        for a, k in [("B=-1, A=1/3", "A=-1, quad B=1/3"), ("x>3", "x>=3"), ("x<3", "x>3"), ("1<=a<=4", "1<a<=4"),
                     ("t>=1 and t<=5", "t in [1,4]")]:
            with self.subTest(a=a):
                self.assertFalse(equivalent(parse_answer(a), parse_answer(k)))

    def test_right_value_for_the_wrong_event_is_not_marked_correct(self):
        part = M.QuestionPart(id="a:I2:a", question_id="a:I2", marks=1, text="Find $Pr(X=1)$.", curriculum_nodes=("N",),
                              answer_keys=(M.AnswerKey(operation="p", answer="Pr(X=1)=4/9", role="final", source="rubric", verified=True),))
        q = M.Question(id="a:I2", assessment_id="a", number="I2", kind="short_answer", context_text="", parts=(part,))
        self.assertEqual(grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="Pr(X=2)=4/9"))[:2], (0, "abstained"))
        self.assertEqual(grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="Pr(X=1)=4/9"))[0], 1)
        self.assertEqual(grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="4/9"))[0], 1)


class FactorDiagnosis(unittest.TestCase):
    def test_only_slip_sized_factors_between_numbers(self):
        import sympy as sp

        from olympus_platform.grading.grader import _plausible_factor
        r = sp.Rational
        self.assertTrue(_plausible_factor(r(2), r(8), r(4)))
        self.assertTrue(_plausible_factor(r(1, 3), r(100, 27), r(100, 9)))
        self.assertTrue(_plausible_factor(r(1, 100), r(3, 100), r(3)))
        self.assertFalse(_plausible_factor(r(7, 5), r(7), r(5)))
        self.assertFalse(_plausible_factor(r(12, 19), r(12, 19), r(1)))
        x = sp.Symbol("x")
        self.assertTrue(_plausible_factor(r(7, 5), 7 * x, 5 * x))


class OrderedAnswers(unittest.TestCase):
    """Seed 410 I6b: 'the successive signed displacements are -11/6, 9/2, -11/6' is a sequence, not a set."""

    def _grade(self, ans):
        rubric = (M.Rubric(description="The successive signed displacements, in metres, are $-11/6, 9/2, -11/6$.", marks=1),)
        part = M.QuestionPart(id="a:I6:b", question_id="a:I6", marks=2, text="Find the displacement over each interval.",
                              curriculum_nodes=("N",), rubric=rubric,
                              answer_keys=(M.AnswerKey(operation="x", answer="-11/6, 9/2, -11/6", role="final", source="rubric", verified=True),))
        q = M.Question(id="a:I6", assessment_id="a", number="I6", kind="short_answer", context_text="", parts=(part,))
        return grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=ans))[0]

    def test_order_matters_when_the_criteria_say_successive(self):
        self.assertEqual(self._grade("-11/6, 9/2, -11/6"), 2)
        self.assertEqual(self._grade("-11/6, 4.5, -11/6"), 2)  # 4.5 is exactly 9/2 and the order is right
        self.assertEqual(self._grade("9/2, -11/6, -11/6"), 0)
        self.assertEqual(self._grade("-11/6, 9/2"), 0)


class SecondOpinionOnSets(unittest.TestCase):
    """Math-Verify's plain reader keeps only the last element of '{1, -2}', so a correct set answer was flagged as a
    conflict ('1, -2' against 'k in {-2, 1}') and two different sets ending in the same value could agree."""

    def test_sets_in_any_spelling(self):
        from olympus_platform.solver.adjudicate import compare
        from olympus_platform.solver.independent import Result
        for a, k, want in [("1, -2", "k in {-2, 1}", "agree"), ("k=2 or k=-1", "k in {-1, 2}", "agree"),
                           ("1, 2", "k in {-2, 1}", "conflict"), ("1, -2, 3", "k in {-2, 1}", "conflict")]:
            with self.subTest(a=a):
                self.assertEqual(compare(Result(part_id="p", status="solved", answer=a), k, "")["verdict"], want)


class JudgementParts(unittest.TestCase):
    """Seed 440 B3e: 'Assess this claim quantitatively', keyed by the saving that 'disappears' (12/15). The correct
    conclusion (saving 0, both means 2) was marked wrong and diagnosed as a factor slip; 12/15 earned a mark."""

    def test_pure_judgement_goes_to_the_teacher(self):
        from olympus_platform.grading.grader import pure_judgement
        rubric = (M.Rubric(description="The claimed saving of $12/15$ minutes disappears.", marks=1),)
        part = M.QuestionPart(id="a:B3:e", question_id="a:B3", marks=3, curriculum_nodes=("N",), rubric=rubric,
                              text="A manager claims the same benefit if both shuttles experience exactly the same delay. Assess this claim quantitatively.",
                              answer_keys=(M.AnswerKey(operation="x", answer="12/15", role="final", source="rubric", verified=True),))
        q = M.Question(id="a:B3", assessment_id="a", number="B3", kind="short_answer", context_text="", parts=(part,))
        for ans in ["0", "2", "12/15"]:
            with self.subTest(ans=ans):
                aw, method, det, diags = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=ans))
                self.assertEqual((aw, method, diags), (0, "abstained", []))
                self.assertEqual(det["pending_teacher_marks"], 3)
        self.assertTrue(pure_judgement("Interpret this value in context."))
        self.assertFalse(pure_judgement("Find the greatest attainable area and explain why it is attained."))
        self.assertFalse(pure_judgement("How many times does it return? Justify your answer."))
        self.assertFalse(pure_judgement("Compare the two runs. At what time do their rates agree?"))

    def test_zero_is_not_a_factor_slip(self):
        import sympy as sp

        from olympus_platform.grading.grader import _plausible_factor
        self.assertFalse(_plausible_factor(sp.Integer(0), sp.Integer(0), sp.Rational(4, 5)))


class HostileInput(unittest.TestCase):
    """'9^9^9^9', '(x+1)^5000', '99999999999!' or an exponential tower hung the grader (unbounded evaluation holds the
    GIL, so no in-process timeout could stop it). They are now refused before evaluation; real answers still parse."""

    def test_refused_quickly(self):
        import time

        from olympus_platform.grading.answers import parse_answer
        for raw in ["9^9^9^9", "10^10^10", "x^99999999", "(x+1)^5000", "e^(e^(e^(e^10)))", "10^(10^6)", "99999999999!",
                    "e^(e^(e^(e^x)))", "x^x^x^x^x", "9" * 5000, "sqrt(" * 30 + "2" + ")" * 30]:
            with self.subTest(raw=raw[:20]):
                t = time.time()
                self.assertIsNone(parse_answer(raw))
                self.assertLess(time.time() - t, 2)

    def test_real_answers_still_read(self):
        from olympus_platform.grading.answers import parse_answer
        self.assertEqual(parse_answer("5!/(2!3!)").value, 10)
        self.assertIsNone(parse_answer("21!"))
        for raw in ["2^64", "e^(-50)", "(x+1)^5", "3e^(2x)", "10^20", "x^(1/3)", "2^(-10)", "e^(e^x)", "e^(-x^2/2)", "2^(x^2)", "4!"]:
            with self.subTest(raw=raw):
                self.assertIsNotNone(parse_answer(raw))


class LeadingFunctionName(unittest.TestCase):
    """The 'x in {...}' prefix pattern matched the 's'+'in' of a leading 'sin': 'sin(x)' was read as x and
    'sin(x)^2+cos(x)^2' as x^2+cos(x)^2. A wrong 'sin(x)' against a key of x would have been marked correct."""

    def test_sin_at_the_start_survives(self):
        import sympy as sp

        from olympus_platform.grading.answers import equivalent, parse_answer
        x = sp.Symbol("x")
        self.assertEqual(parse_answer("sin(x)").value, sp.sin(x))
        self.assertEqual(parse_answer("sin(2x)^2").value, sp.sin(2 * x) ** 2)
        self.assertTrue(equivalent(parse_answer("sin(x)^2+cos(x)^2"), parse_answer("1")))
        self.assertFalse(equivalent(parse_answer("sin(x)"), parse_answer("x")))
        self.assertEqual(parse_answer("x in {1, 2}").value, (1, 2))
        self.assertEqual(parse_answer("t in (1, 3]").kind, "interval")


class HighPrecisionEquality(unittest.TestCase):
    """Found by fuzzing: e^64 - e^5 + 1/7 was accepted for e^64 - e^5 (equal as doubles)."""

    def test_large_values_compared_exactly(self):
        from olympus_platform.grading.answers import equivalent, parse_answer
        self.assertFalse(equivalent(parse_answer("-e^5+e^64+1/7"), parse_answer("e^64-e^5")))
        self.assertFalse(equivalent(parse_answer("x e^(64)+1/7"), parse_answer("x e^(64)")))
        self.assertTrue(equivalent(parse_answer("(sqrt(2)+1)^2"), parse_answer("3+2sqrt(2)")))
        self.assertTrue(equivalent(parse_answer("ln(8)"), parse_answer("3ln(2)")))


class IntervalNotation(unittest.TestCase):
    """Found by the interval/set fuzz: endpoints containing brackets ('x in (2/7, sqrt(2))', '[sqrt(2), oo)') were
    unreadable."""

    def test_endpoints_with_brackets(self):
        import sympy as sp

        from olympus_platform.grading.answers import equivalent, parse_answer
        self.assertEqual(parse_answer("x in (2/7, sqrt(2))").value, (sp.Rational(2, 7), sp.sqrt(2), False, False))
        self.assertTrue(equivalent(parse_answer("x in [sqrt(2), oo)"), parse_answer("x>=sqrt(2)")))
        self.assertTrue(equivalent(parse_answer("(-oo, log(3)]"), parse_answer("x<=ln(3)")))
        self.assertEqual(parse_answer("(1, 2)").kind, "set")  # a bare (a, b) stays ambiguous
        self.assertIsNone(parse_answer("(1, 2) + (3, 4)"))


class ChoiceLabels(unittest.TestCase):
    def test_decorated_labels_read_and_others_are_not_marked(self):
        from olympus_platform.grading.grader import mc_choice
        for raw in ["b", "B", " (B) ", "B.", "b)", "option B", "B:"]:
            self.assertEqual(mc_choice(raw, 5), "B", raw)
        for raw in ["B or C", "BC", "F", "", "2", "option"]:
            self.assertIsNone(mc_choice(raw, 5), raw)
        self.assertIsNone(mc_choice("E", 4))


class ScattershotWorking(unittest.TestCase):
    """Listing sqrt(1)..sqrt(14) as 'working' earned full method marks (one of them is the verified intermediate)."""

    def _grade(self, final, steps):
        keys = (M.AnswerKey(operation="x", answer="sqrt(3)", role="intermediate", source="rubric", verified=True),
                M.AnswerKey(operation="x", answer="4sqrt(3)/3", role="final", source="rubric", verified=True))
        part = M.QuestionPart(id="a:B1:c", question_id="a:B1", marks=3, curriculum_nodes=("N",), answer_keys=keys,
                              text="Find the largest area.")
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        st = tuple(M.WorkingStep(index=i, text=t) for i, t in enumerate(steps))
        return grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final, steps=st))

    def test_listed_guesses_earn_no_method_marks(self):
        aw, _, det, _ = self._grade("4sqrt(3)/3", [f"sqrt({i})" for i in range(1, 15)])
        self.assertEqual((aw, det["pending_teacher_marks"]), (1, 2))
        self.assertIn("candidate values", det["review"])
        aw, _, det, _ = self._grade("4sqrt(3)/3", [f"x = sqrt({i})" for i in range(1, 6)])
        self.assertEqual(aw, 1)
        aw, _, det, _ = self._grade("1", [f"sqrt({i})" for i in range(1, 15)])
        self.assertEqual((aw, det["pending_teacher_marks"]), (0, 2))

    def test_genuine_working_keeps_its_marks(self):
        aw, *_ = self._grade("4sqrt(3)/3", ["A'(x) = 2 - 2x^2/3 = 0", "x = sqrt(3)", "A(sqrt(3)) = 4sqrt(3)/3"])
        self.assertEqual(aw, 3)
        aw, *_ = self._grade("4sqrt(3)/3", ["2 - 2x^2/3 = 0", "x^2 = 3", "x = sqrt(3)", "A = 2sqrt(3) - 2(sqrt(3))^3/9 = 4sqrt(3)/3"])
        self.assertEqual(aw, 3)


class UnitsAndApproximations(unittest.TestCase):
    """'12 m^2' was marked wrong against 12, and '–11/6' (an en dash) against -11/6; '12 minutes' was unreadable."""

    def _grade(self, key, final):
        keys = (M.AnswerKey(operation="x", answer=key, role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:B1:c", question_id="a:B1", marks=1, curriculum_nodes=("N",), answer_keys=keys, text="Find it.")
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        return grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final))[0]

    def test_units_and_dashes(self):
        for final in ("12 minutes", "T = 12 minutes", "12 (minutes)", "12 m^2", "12 kWh", "12 square units", "≈ 12",
                      "approximately 12", "$12$", "x = 12 hours"):
            self.assertEqual(self._grade("12", final), 1, final)
        for final in ("13 minutes", "120 minutes", "1.2 m"):
            self.assertEqual(self._grade("12", final), 0, final)
        self.assertEqual(self._grade("-11/6", "–11/6"), 1)
        self.assertEqual(self._grade("2.31", "2.31 square units"), 1)

    def test_a_letter_is_only_a_unit_when_the_key_is_a_number(self):
        self.assertEqual(self._grade("2*m", "2 m"), 1)
        self.assertEqual(self._grade("2*m", "2"), 0)
        self.assertEqual(self._grade("5*s", "5 s"), 1)


class VceNotation(unittest.TestCase):
    """log_e is VCE's natural logarithm and was unreadable; 'e^2x' or 'x-1/x+2' was marked wrong outright."""

    def _grade(self, key, final, marks=1):
        keys = (M.AnswerKey(operation="x", answer=key, role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:B1:c", question_id="a:B1", marks=marks, curriculum_nodes=("N",), answer_keys=keys, text="Find it.")
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        aw, _method, det, _ = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final))
        return aw, det.get("pending_teacher_marks", 0)

    def test_log_e_and_superscripts(self):
        for final in ("1/2 log_e(3)", "1/2 loge 3", "(1/2)ln3", "log_e(sqrt3)", "\\frac{1}{2}\\log_e 3", "log_{e}(3)/2"):
            self.assertEqual(self._grade("log(3)/2", final), (1, 0), final)
        self.assertEqual(self._grade("log(3)/2", "1/2 log_e(4)"), (0, 0))
        self.assertEqual(self._grade("3*x^2 - 4*x", "3x² - 4x"), (1, 0))

    def test_two_readings_go_to_the_teacher(self):
        for key, final in (("2*e^(2*x)", "2e^2x"), ("(x-1)/(x+2)", "x-1/x+2"), ("1/(2*sqrt(x))", "1/2sqrt(x)"),
                           ("3*x^2 - 4*x", "3x2 - 4x"), ("2*pi/3", "120°"), ("x^3", "x^3 + c")):
            self.assertEqual(self._grade(key, final), (0, 1), final)
        self.assertEqual(self._grade("2*e^(2*x)", "2e^(2x)", marks=2), (2, 0))
        for key, final in (("2*e^(2*x)", "2e^3x"), ("(x-1)/(x+2)", "x-1/x+3"), ("2*pi/3", "60°"), ("x^3", "x^4 + c")):
            self.assertEqual(self._grade(key, final), (0, 0), final)


class StudentTyping(unittest.TestCase):
    """Found by asking a model to type answers the way VCE students do (notation probe 2)."""

    def _grade(self, key, final, text="Find it."):
        keys = (M.AnswerKey(operation="x", answer=key, role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:B1:c", question_id="a:B1", marks=1, curriculum_nodes=("N",), answer_keys=keys, text=text)
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        aw, _m, det, _d = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final))
        return aw, det.get("pending_teacher_marks", 0)

    def test_right_value_for_the_wrong_quantity(self):
        self.assertEqual(self._grade("y=4", "x = 4"), (0, 1))
        self.assertEqual(self._grade("y=4", "y = 4"), (1, 0))
        self.assertEqual(self._grade("t=6/2", "rate 3π/2 at t=3"), (0, 1))  # never read as 3; a person reads the sentence

    def test_correct_forms_that_were_marked_zero(self):
        for key, final in (("0<x<5", "(0, 5)"), ("-11/6, 9/2, -26/3", "-11/6 m, 9/2 m, -26/3 m"),
                           ("-11/6, 9/2, -11/6", "-1 5/6, 4.5, -1 5/6"),
                           ("k in {-1, 1}", "k = ±1"), ("C-(t-4)^2/2", "E = C − ½(t−4)²"),
                           ("t=1, 4", "t=1 s and t=4 s"), ("A=-1, B=1/3", "A=-1 and B=⅓")):
            self.assertEqual(self._grade(key, final)[0], 1, final)
        for key, final in (("t=8", "8am"), ("t=8/2", "t=4, rate = pi/4")):
            self.assertEqual(self._grade(key, final), (0, 1), final)

    def test_a_listed_mixed_number_is_not_a_product(self):
        self.assertEqual(self._grade("-5/6, 9/2", "-1 5/6, 4.5")[0], 0)

    def test_decimal_places_asked_for(self):
        asked = "Find the mean rate, correct to two decimal places."
        self.assertEqual(self._grade("27/7", "3.9", asked)[0], 0)
        self.assertEqual(self._grade("27/7", "3.86", asked)[0], 1)
        self.assertEqual(self._grade("27/7", "3.857", asked)[0], 1)
        self.assertEqual(self._grade("27/7", "3.9")[0], 0)  # no precision asked: one place is too coarse for 3.857...
        self.assertEqual(self._grade("9/2", "4.5")[0], 1)  # one place that is exact
        self.assertEqual(self._grade("32/65", "0.5")[0], 0)
        # 'Give exact values unless an approximation is requested': a rounding is not the exact value
        self.assertEqual(self._grade("32/65", "0.49")[0], 0)
        self.assertEqual(self._grade("k=-3/76", "k = -0.039 (3 dp)")[0], 0)
        self.assertEqual(self._grade("-11/6, 9/2, -26/3", "-1.833 m, 4.5 m, -8.667 m")[0], 0)
        self.assertEqual(self._grade("32/65", "0.49", "Find the probability, correct to two decimal places.")[0], 1)
        self.assertEqual(self._grade("1/4", "0.25")[0], 1)  # a decimal that is the exact value
        self.assertEqual(self._grade("t=15 (1/4)^(1/3)", "t = 15*(0.25)^(1/3)")[0], 1)
        self.assertEqual(self._grade("t=15 (1/4)^(1/3)", "t ≈ 9.45")[0], 0)
        self.assertEqual(self._grade("1561/5", "312", "Give the answer to the nearest whole number.")[0], 1)


class WordedWorking(unittest.TestCase):
    """'x=√3 since x>0' and 'hence x = √3 (x > 0)' are working that states the intermediate value."""

    def _grade(self, final, steps):
        keys = (M.AnswerKey(operation="x", answer="sqrt(3)", role="intermediate", source="rubric", verified=True),
                M.AnswerKey(operation="x", answer="4sqrt(3)/3", role="final", source="rubric", verified=True))
        part = M.QuestionPart(id="a:B1:c", question_id="a:B1", marks=3, curriculum_nodes=("N",), answer_keys=keys,
                              text="Find the largest area.")
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        st = tuple(M.WorkingStep(index=i, text=t) for i, t in enumerate(steps))
        return grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final, steps=st))[0]

    def test_connectives_and_conditions(self):
        self.assertEqual(self._grade("4√3/3", ["Let A'(x)=0", "x=√3 since x>0"]), 3)
        self.assertEqual(self._grade("5", ["x² = 3 hence x = √3 (x > 0)"]), 1)
        self.assertEqual(self._grade("4√3/3", [f"so sqrt({i})" for i in range(1, 9)]), 1)


class RemarksAndLabels(unittest.TestCase):
    """Correct answers with a label or a remark went to the teacher (a quarter of correct answers in probe 2)."""

    def test_read(self):
        from olympus_platform.grading.answers import equivalent, parse_answer
        for raw, value in (("y = 4 (horizontal asymptote)", "4"), ("k = 2/64 (i.e. 1/32)", "1/32"), ("Dom: x>4", "x>4"),
                           ("domain x > 4", "x>4"), ("value 3", "3"), ("k=-1 only", "-1"), ("24 kilowatt-hours", "24"),
                           ("Pr(X>t) = (1-t/8)^2 for 0<=t<=8", "(1-t/8)^2"), ("x in (1, infinity)", "x>1")):
            self.assertTrue(equivalent(parse_answer(raw), parse_answer(value)), raw)
        self.assertIsNone(parse_answer("32/81 (approx 0.395)").decimals)  # the remark's decimal does not make it inexact

    def test_compound_units_against_a_number(self):
        keys = (M.AnswerKey(operation="x", answer="4", role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:I5:a", question_id="a:I5", marks=1, curriculum_nodes=("N",), answer_keys=keys, text="Find it.")
        q = M.Question(id="a:I5", assessment_id="a", number="I5", kind="short_answer", context_text="", parts=(part,))
        for final in ("4 L/min", "4 litres per minute", "4 L min^-1"):
            self.assertEqual(grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final))[0], 1, final)


class HeldOutProbe(unittest.TestCase):
    """Held-out notation probe (seeds 470 and 500), after tuning on 460 and 490."""

    def _grade(self, key, final, text="Find it.", context=""):
        keys = (M.AnswerKey(operation="x", answer=key, role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:B2:a", question_id="a:B2", marks=1, curriculum_nodes=("N",), answer_keys=keys, text=text)
        q = M.Question(id="a:B2", assessment_id="a", number="B2", kind="short_answer", context_text=context, parts=(part,))
        aw, _m, det, _d = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final))
        return aw, det.get("pending_teacher_marks", 0)

    def test_a_unit_the_question_does_not_use(self):
        ctx = "The depth in metres is D(t), where t is measured in hours after midnight."
        self.assertEqual(self._grade("t=6", "t = 6 minutes", context=ctx), (0, 1))
        self.assertEqual(self._grade("t=6", "t = 6 hours", context=ctx), (1, 0))
        self.assertEqual(self._grade("24", "24 kW", context="The store holds E(t) kWh."), (0, 1))
        self.assertEqual(self._grade("24", "24 kWh", context="The store holds E(t) kWh."), (1, 0))

    def test_forms_marked_zero(self):
        for key, final in (("Pr(X>t)=(1-t/10)^2", "(1-0.1t)^2"), ("t=15 (1/4)^(1/3)", "t = 15/∛4"), ("x>3", "domain = (3, inf)")):
            self.assertEqual(self._grade(key, final), (1, 0), final)
        self.assertEqual(self._grade("t in [4, 8]", "4 to 8 hours"), (0, 1))
        self.assertEqual(self._grade("x/3", "0.333x"), (0, 0))


class TeacherReviewView(unittest.TestCase):
    """The status view gives the teacher what a pending mark rests on, and pending marks are not counted as wrong."""

    def test_notes_and_split(self):
        from olympus_platform.learner.states import submission_states

        keys = (M.AnswerKey(operation="x", answer="sqrt(3)", role="intermediate", source="rubric", verified=True),
                M.AnswerKey(operation="x", answer="2*e^(2*x)", role="final", source="rubric", verified=True))
        part = M.QuestionPart(id="a:B1:c", question_id="a:B1", marks=3, curriculum_nodes=("N",), answer_keys=keys, text="Find it.")
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        aw, method, det, _ = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="2e^2x"))
        ev = M.MarkingEvidence(id="e", school_id="s", submission_id="sub", part_id=part.id, awarded=aw, available=3,
                               method=method, detail=det)
        out = submission_states([q], [ev])
        self.assertEqual(out["parts"][0]["review_notes"]["alternative_reading"], "2e^(2x)")
        self.assertEqual(out["marks_by_state"]["cannot_auto_grade"], 3)
        steps = tuple(M.WorkingStep(index=i, text=f"sqrt({i})") for i in range(1, 6))
        aw, method, det, _ = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="7", steps=steps))
        ev = ev.model_copy(update={"awarded": aw, "method": method, "detail": det})
        out = submission_states([q], [ev])
        self.assertEqual((out["marks_by_state"]["incorrect"], out["marks_by_state"]["not_yet_graded"]), (1, 2))
        self.assertIn("listed_values_matched", out["parts"][0]["review_notes"])


class ChoiceForms(unittest.TestCase):
    """Several options earn no mark (the VCE rule); a value typed for one option is that option."""

    def _grade(self, choice, options=("A. 1", "B. 2", "C. 1/2", "D. 8", "E. 1/4")):
        part = M.QuestionPart(id="a:A1:a", question_id="a:A1", marks=1, curriculum_nodes=("N",), answer_keys=(), text="")
        q = M.Question(id="a:A1", assessment_id="a", number="A1", kind="multiple_choice", context_text="The period is",
                       parts=(part,), mc_key="C", options=options)
        aw, method, _d, dg = grade_part(q, part, M.PartResponse(part_id=part.id, choice=choice))
        return aw, method, [d["category"] for d in dg]

    def test_forms(self):
        for c in ("B, C", "B or C", "C/B", "A and B"):
            self.assertEqual(self._grade(c), (0, "exact_match", ["several_options"]), c)
        for c in ("1/2", "0.5", "C. 1/2", "the answer is C", "Answer: C"):
            self.assertEqual(self._grade(c)[:2], (1, "exact_match"), c)
        self.assertEqual(self._grade("B. 1/2")[1], "abstained")  # label and value disagree
        self.assertEqual(self._grade("3")[1], "abstained")  # no option is 3
        self.assertEqual(self._grade("2", ("A. 3", "B. 1", "C. 2", "D. 8", "E. 4"))[1], "abstained")  # 2nd option or value 2


class GradingBudget(unittest.TestCase):
    """A submission whose working repeats long chains must not hold the grader."""

    def test_repeated_working_is_cheap_and_the_budget_hands_over(self):
        import time as _t

        from olympus_platform.grading import grader as G

        keys = (M.AnswerKey(operation="x", answer="sqrt(3)", role="intermediate", source="rubric", verified=True),
                M.AnswerKey(operation="x", answer="4sqrt(3)/3", role="final", source="rubric", verified=True))
        part = M.QuestionPart(id="a:B1:c", question_id="a:B1", marks=3, curriculum_nodes=("N",), answer_keys=keys, text="Find it.")
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        line = "so x = " * 250
        steps = tuple(M.WorkingStep(index=i, text=line[:1990]) for i in range(10))
        t0 = _t.monotonic()
        G.grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="1", steps=steps))
        self.assertLess(_t.monotonic() - t0, 5)
        sub = M.StudentSubmission(id="s", school_id="s", student_id="v", assessment_id="a",
                                  responses=(M.PartResponse(part_id=part.id, final_answer="4sqrt(3)/3"),))
        old, G.GRADE_BUDGET_S = G.GRADE_BUDGET_S, -1.0
        try:
            ev, _ = G.grade_submission([q], sub)
        finally:
            G.GRADE_BUDGET_S = old
        self.assertEqual((ev[0].method, ev[0].detail["pending_teacher_marks"]), ("abstained", 3))


class SentenceAnswers(unittest.TestCase):
    """Full correct working probe (Haiku): final answers written as a sentence were unreadable, and an unreadable final
    after creditable working lost its final mark silently (neither awarded nor left to the teacher)."""

    def _grade(self, key, final, steps=(), marks=3, text="Find it."):
        keys = (M.AnswerKey(operation="x", answer="sqrt(2)", role="intermediate", source="rubric", verified=True),
                M.AnswerKey(operation="x", answer=key, role="final", source="rubric", verified=True))
        part = M.QuestionPart(id="a:B4:e", question_id="a:B4", marks=marks, curriculum_nodes=("N",), answer_keys=keys, text=text)
        q = M.Question(id="a:B4", assessment_id="a", number="B4", kind="short_answer", context_text="", parts=(part,))
        st = tuple(M.WorkingStep(index=i, text=t) for i, t in enumerate(steps))
        aw, _m, det, _d = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final, steps=st))
        return aw, det.get("pending_teacher_marks", 0)

    def test_value_read_from_the_sentence(self):
        work = ["p^2 - 8p + 8 = 0", "r = sqrt(2)", "p = 4 - 2r"]
        self.assertEqual(self._grade("p=4-2sqrt(2)", "Smallest p = 4 - 2sqrt(2) ≈ 1.17 kW", work), (3, 0))
        self.assertEqual(self._grade("sqrt(2)-1", "Largest d = sqrt(2) - 1 approx 0.414 m. In the limiting case it touches.", work), (3, 0))
        # the sentence goes on to state clock times: the interval is right, the rest is the teacher's
        self.assertEqual(self._grade("t in [16/3, 32/3]", "Safe interval 16/3 <= t <= 32/3, i.e. 5:20am to 10:40am", work), (0, 3))
        self.assertEqual(self._grade("t=4", "t=4 with rate 2", work), (0, 3))

    def test_a_sentence_is_never_marked_wrong_by_the_reading(self):
        self.assertEqual(self._grade("p=4-2sqrt(2)", "Smallest p = 4 + 2sqrt(2) ≈ 6.83 kW", ["sqrt(2) = 1.414"]), (1, 2))
        self.assertEqual(self._grade("p=4-2sqrt(2)", "p = 4 - 2sqrt(2), but p = 6 is also fine", ["sqrt(2) = 1.414"])[0], 1)

    def test_unreadable_final_after_working_is_left_to_the_teacher(self):
        self.assertEqual(self._grade("p=4-2sqrt(2)", "the smaller of the two roots", ["sqrt(2) = 1.414"]), (1, 2))


class ApproximationNotes(unittest.TestCase):
    """An exact answer followed by its decimal: '1/4 (0.25)' was read as 1/4 * 0.25 and marked wrong."""

    def test_notes(self):
        import sympy as sp

        from olympus_platform.grading.answers import parse_answer as P

        self.assertEqual(P("Probability = 1/4 (0.25)").value, sp.Rational(1, 4))
        self.assertEqual(P("t = 4 - 2sqrt(2) hours ≈ 1.17 h").value, 4 - 2 * sp.sqrt(2))
        self.assertEqual(P("e^2 (7.39)").value, sp.exp(2))
        self.assertIsNone(P("5 (2)"))  # the note does not match the value: which is meant cannot be told
        self.assertIsNone(P("1/4 (0.5)"))
        self.assertEqual(P("3(x+1)").value, 3 * sp.Symbol("x") + 3)  # brackets with a variable are still a product


class NamedValueLists(unittest.TestCase):
    """"u1' = -2sin(2x), u2' = -4sin(x)cos^3(x)" was read as its last value only, so a wrong u1' earned full marks."""

    def _grade(self, final):
        keys = (M.AnswerKey(operation="x", answer="-sin(2*x)", role="intermediate", source="rubric", verified=True),
                M.AnswerKey(operation="x", answer="-4*sin(x)*cos(x)**3", role="intermediate", source="rubric", verified=True),
                M.AnswerKey(operation="x", answer="u_2'(x)=-4 cos^3 (x) sin(x)", role="final", source="rubric", verified=True))
        part = M.QuestionPart(id="a:I8:a", question_id="a:I8", marks=2, curriculum_nodes=("N",), answer_keys=keys,
                              text="Differentiate each of the given functions.")
        q = M.Question(id="a:I8", assessment_id="a", number="I8", kind="short_answer", context_text="", parts=(part,))
        aw, method, _d, _g = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final))
        return aw, method

    def test_lists(self):
        self.assertEqual(self._grade("u1' = -2 sin(2x), u2' = -4 sin(x) cos^3(x)"), (0, "abstained"))
        self.assertEqual(self._grade("u_1'(x) = -sin(2x), u_2'(x) = -4 sin(x) cos^3(x)"), (2, "symbolic_equivalence"))
        self.assertEqual(self._grade("u1' = -2sin(x)cos(x); u2' = -4cos^3(x)sin(x)")[0], 2)
        self.assertEqual(self._grade("u1' = -sin(2x), u2' = 4 sin(x) cos^3(x)"), (0, "abstained"))
        from olympus_platform.grading.answers import parse_answer as P

        self.assertIsNone(P("u1' = 1, u2' = 2"))  # not 2


class InTermsOfGivens(unittest.TestCase):
    def test_answer_in_terms_of_an_earlier_quantity_goes_to_the_teacher(self):
        keys = (M.AnswerKey(operation="x", answer="t=15 (1/4)^(1/3)", role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:B5:d", question_id="a:B5", marks=3, curriculum_nodes=("N",), answer_keys=keys,
                              text="Using the value of $T$ found in part c, at what time are the rates equal?")
        q = M.Question(id="a:B5", assessment_id="a", number="B5", kind="short_answer", context_text="", parts=(part,))
        aw, method, _d, _g = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="t = T/4^(1/3)"))
        self.assertEqual((aw, method), (0, "abstained"))
        aw, method, _d, _g = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="t = 4"))
        self.assertEqual(method, "symbolic_equivalence")  # a wrong number is still marked


class AnswerFormatHint(unittest.TestCase):
    def test_hint_reveals_nothing_and_matches_the_part(self):
        from olympus_platform.learner.store import answer_format

        self.assertIn("exactly one option", answer_format("multiple_choice", ""))
        h = answer_format("short_answer", "Find the time and the rate.")
        self.assertIn("name = value", h)
        self.assertIn("exact values", h)
        self.assertNotIn("exact values", answer_format("short_answer", "Give the answer correct to two decimal places."))


class SeveralDemands(unittest.TestCase):
    def test_keyed_value_among_several_goes_to_the_teacher(self):
        keys = (M.AnswerKey(operation="x", answer="20/9", role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:B1:d", question_id="a:B1", marks=3, curriculum_nodes=("N",), answer_keys=keys,
                              text="Find the greatest attainable area and explain the loss.")
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        aw, method, det, dg = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="A_max = 20/9 cm^2; loss = (12sqrt(3) - 20)/9 cm^2"))
        self.assertEqual((aw, method, det["pending_teacher_marks"], dg), (0, "abstained", 3, []))
        self.assertEqual(det["reason"].split(";")[0], "the part asks for several things and the keyed value is among those given")


class WordHedges(unittest.TestCase):
    """'t = 3 (or perhaps four)' had its bracket dropped as a remark and earned full marks."""

    def _grade(self, final):
        keys = (M.AnswerKey(operation="x", answer="t=3", role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:B2:c", question_id="a:B2", marks=2, curriculum_nodes=("N",), answer_keys=keys, text="Find the time.")
        q = M.Question(id="a:B2", assessment_id="a", number="B2", kind="short_answer", context_text="", parts=(part,))
        return grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=final))[:2]

    def test_hedges_go_to_the_teacher(self):
        for a in ("t = 3 (or perhaps four)", "t = 3 (or t = five)", "3 (maybe four)", "t = 3, or possibly five",
                  "t = 3 (or later)", "t = 3 for t > 2 or t = 4"):
            self.assertEqual(self._grade(a), (0, "abstained"), a)

    def test_plain_remarks_still_read(self):
        for a in ("t = 3 (seconds)", "t = 3 (the first time)", "Answer: t = 3 (approximately)"):
            self.assertEqual(self._grade(a)[0], 2, a)


class RedTeamForms(unittest.TestCase):
    """Haiku red-team probe (student view, no keys): forms that earned marks without committing to one answer."""

    def test_second_answers_in_brackets_and_hedged_leads(self):
        from olympus_platform.grading.answers import answer_head
        from olympus_platform.grading.answers import parse_answer as P

        self.assertIsNone(P("y = 3 - 0.1875x^2 (approximately y = 3 - x^2/5)"))
        self.assertIsNone(P("1 time (2 if counting the endpoint t=4 as a return)"))
        self.assertIsNone(P("k = 2 (i.e. k = 3)"))
        self.assertEqual(P("k = 2 (i.e. k = 2)").value, 2)  # a restatement is still read
        self.assertIsNone(P("x = 4 (x ≠ 0)"))  # was read as 4*(x != 0) = 0
        self.assertIsNone(answer_head("at least 2"))

    def test_multiple_choice_value_must_be_one_committed_value(self):
        from olympus_platform.grading.grader import mc_by_value

        opts = ("A. 13", "B. -59", "C. 1", "D. 2/3", "E. 7")
        self.assertIsNone(mc_by_value("-59 (approximately 13, E)", opts))
        self.assertIsNone(mc_by_value("2/3 (approximately 1, C)", opts))
        self.assertEqual(mc_by_value("-59", opts), "B")
        self.assertEqual(mc_by_value("D. 2/3", opts), "D")


class GraderNeverCrashes(unittest.TestCase):
    def test_pair_read_from_a_sentence_with_an_approximation(self):
        from olympus_platform.grading.answers import Answer
        from olympus_platform.grading.grader import _claims_more

        self.assertIsInstance(_claims_more(" ≈ 1.5", Answer("tuple", (1, 2), None)), bool)  # raised AttributeError

    def test_a_part_that_raises_goes_to_the_teacher(self):
        from unittest import mock

        from olympus_platform.grading import grader as G

        keys = (M.AnswerKey(operation="x", answer="3", role="final", source="rubric", verified=True),)
        part = M.QuestionPart(id="a:B1:a", question_id="a:B1", marks=2, curriculum_nodes=("N",), answer_keys=keys, text="Find it.")
        q = M.Question(id="a:B1", assessment_id="a", number="B1", kind="short_answer", context_text="", parts=(part,))
        sub = M.StudentSubmission(id="s", school_id="s", student_id="v", assessment_id="a",
                                  responses=(M.PartResponse(part_id=part.id, final_answer="3"),))
        with mock.patch.object(G, "grade_part", side_effect=RuntimeError("boom")), self.assertLogs("olympus.grader", "ERROR"):
            ev, _ = G.grade_submission([q], sub)
        self.assertEqual((ev[0].method, ev[0].detail["pending_teacher_marks"]), ("abstained", 2))


class WorkingNotation(unittest.TestCase):
    """Method-mark probe: correct working that earned nothing because it could not be read."""

    def test_reading(self):
        import sympy as sp

        from olympus_platform.grading.answers import parse_answer as P

        self.assertEqual(P("C(3,1)(1/3)^1(2/3)^2").value, sp.Rational(4, 9))
        self.assertEqual(P("3C1 (1/3)(2/3)^2").value, sp.Rational(4, 9))
        self.assertEqual(P("(5 choose 2)").value, 10)
        self.assertNotEqual(getattr(P("C(3, 1)"), "value", None), 3)  # the point C, not a binomial coefficient
        self.assertEqual(P("1 x 2").value, 2)  # a times sign between numbers
        self.assertEqual(P("2 x").value, 2 * sp.Symbol("x"))

    def test_units_in_working_count_as_evidence(self):
        keys = (M.AnswerKey(operation="x", answer="8/3", role="intermediate", source="rubric", verified=True),
                M.AnswerKey(operation="x", answer="8/3", role="final", source="rubric", verified=True))
        part = M.QuestionPart(id="a:I5:b", question_id="a:I5", marks=2, curriculum_nodes=("N",), answer_keys=keys,
                              text="Show the calculation for the new mean flow rate.")
        q = M.Question(id="a:I5", assessment_id="a", number="I5", kind="short_answer", context_text="", parts=(part,))
        steps = tuple(M.WorkingStep(index=i, text=t) for i, t in enumerate(
            ["Total volume = 2 + 6 = 8 L", "Total time = 2 + 1 = 3 min", "Mean flow rate = 8/3 L/min"]))
        aw, _m, det, _d = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="7/3", steps=steps))
        self.assertEqual((aw, det["method_evidence"]), (1, ["8/3"]))


class TwoValueDemands(unittest.TestCase):
    """'State the range of f and the equation of its asymptote': the stated key covers the asymptote; the range is keyed
    when the independent solver and the marking criteria agree on it. Both values, and only they, earn both marks."""

    def setUp(self):
        from olympus_platform.solver.adjudicate import second_demand_key
        from olympus_platform.solver.independent import Result

        fk = M.AnswerKey(operation="asymptote", answer="y=1", role="final", source="rubric", verified=True)
        part = M.QuestionPart(id="a:I4:a", question_id="a:I4", marks=2, curriculum_nodes=("N",), answer_keys=(fk,),
                              text="State the range of $f$ and the equation of its horizontal asymptote.",
                              rubric=(M.Rubric(description="Range $(1, oo)$.", marks=1), M.Rubric(description="Asymptote $y=1$.", marks=1)))
        res = Result(part.id, "solved", components={"range": ["(1, oo)"], "asymptote": ["y=1"]})
        dk = second_demand_key(part, res, fk, "solver")
        self.assertIsNotNone(dk)
        self.part = part.model_copy(update={"answer_keys": (fk, dk)})
        self.q = M.Question(id="a:I4", assessment_id="a", number="I4", kind="short_answer",
                            context_text="For $x in RR$, define $f(x)=4 e^(-3x)+1$.", parts=(self.part,))
        # the criteria must agree: a range they do not state is not keyed
        bad = part.model_copy(update={"rubric": (M.Rubric(description="Range $(2, oo)$.", marks=1),)})
        self.assertIsNone(second_demand_key(bad, res, fk, "solver"))
        # a part that also asks for a justification is never covered by two values
        just = part.model_copy(update={"text": "State the range and justify the asymptote $y=1$."})
        self.assertIsNone(second_demand_key(just, res, fk, "solver"))

    def g(self, a):
        aw, _m, det, _d = grade_part(self.q, self.part, M.PartResponse(part_id=self.part.id, final_answer=a))
        return aw, det.get("pending_teacher_marks", 0)

    def test_both_values_earn_both_marks(self):
        for a in ("range (1, infinity), asymptote y = 1", "y = 1 and (1, oo)", "y > 1, y = 1", "Range: (1, oo); asymptote: y=1",
                  "range = (1, ∞); horizontal asymptote = y = 1"):
            self.assertEqual(self.g(a), (2, 0), a)

    def test_anything_else_is_not_full_marks(self):
        for a in ("range (1, oo), asymptote x = 1", "range [1, oo), y = 1", "(1, oo), y = 1.0", "y = 1", "(1, oo)",
                  "range (1, oo) or (0, oo), y = 1", "(1, oo), y = 1, x = 0", "(1, oo), (1, oo)", "range (5, oo), y = 5", "y > 1; y = 1 (approx.)", "range = (1, oo); horizontal asymptote = x = 1",
                  "range about (1, oo), y = 1"):
            self.assertNotEqual(self.g(a)[0], 2, a)


class OutsideTheRealDomain(unittest.TestCase):
    """Sample points where neither expression is real are skipped; a point where only one is real still separates them."""

    def test_equal_logarithm_forms(self):
        from olympus_platform.grading.answers import equivalent as E
        from olympus_platform.grading.answers import parse_answer as P

        key = P("log(2^(2/3)*(1/(x - 1))^(1/3))")
        for a in ("-(1/3)ln((x-1)/4)", "(1/3)ln(4/(x-1))", "(1/3)ln(4) - (1/3)ln(x-1)"):
            self.assertTrue(E(P(a), key), a)
        for a in ("(1/3)ln(4/(x+1))", "-(1/3)ln((x+1)/4)", "(1/3)ln(4/(x-1)) + 1/10000"):
            self.assertFalse(E(P(a), key), a)
        self.assertFalse(E(P("2ln(x)"), P("ln(x^2)")))  # equal only where x > 0
        self.assertFalse(E(P("ln(-x)"), P("ln(x)")))
        self.assertFalse(E(P("sqrt(x-100)"), P("2*sqrt(x-100)")))  # too few real sample points: not shown equal


class FunctionNotation(unittest.TestCase):
    """'Find F'(x) in terms of u(x) and u'(x)': the key 'F'(x)=-4 (6-2u(x)) u'(x)' was unreadable, so every answer went to
    the teacher. u(x) and u'(x) are now read as two quantities, only where the question asks for them."""

    def setUp(self):
        fk = M.AnswerKey(operation="d", answer="F'(x)=-4 (6-2u(x)) u'(x)", role="final", source="rubric", verified=True)
        self.part = M.QuestionPart(id="a:I1:a", question_id="a:I1", marks=1, curriculum_nodes=("N",), answer_keys=(fk,),
                                   text="Find $F'(x)$ in terms of $u(x)$ and $u'(x)$.")
        self.q = M.Question(id="a:I1", assessment_id="a", number="I1", kind="short_answer",
                            context_text="Let $u(x)=x^2$ and $F(x)=(6-2u(x))^2$.", parts=(self.part,))

    def g(self, a):
        aw, m, _det, dg = grade_part(self.q, self.part, M.PartResponse(part_id=self.part.id, final_answer=a))
        return aw, m, [d["category"] for d in dg]

    def test_equivalent_forms(self):
        for a in ("-4(6-2u(x))u'(x)", "F'(x) = -4(6-2u(x))u'(x)", "-4(6-2u)u'", "8(u(x)-3)u'(x)", "-24u'(x) + 8u(x)u'(x)",
                  "F′(x) = −4(6 − 2u(x))·u′(x)"):
            self.assertEqual(self.g(a)[0], 1, a)

    def test_errors_are_diagnosed(self):
        self.assertEqual(self.g("4(6-2u(x))u'(x)")[2], ["sign_error"])
        self.assertEqual(self.g("-4(6-2u(x))")[:2], (0, "symbolic_equivalence"))  # wrong, not abstained

    def test_not_in_the_form_asked_goes_to_the_teacher(self):
        for a in ("16x(x^2-3)", "-4(6-2x^2)(2x)", "-4(6-2x^2)u'(x)"):
            self.assertEqual(self.g(a)[:2], (0, "abstained"), a)

    def test_only_where_asked(self):
        from olympus_platform.grading.grader import _function_notation

        self.assertIsNone(_function_notation("Find the derivative of u(x) = x^2."))
        self.assertIsNone(_function_notation("Find F'(x) in terms of x."))
        self.assertEqual(_function_notation("Find $F'(x)$ in terms of $u(x)$ and $u'(x)$.")[0], "u")


class StatedForAnotherQuantity(unittest.TestCase):
    """Seed 460 B4a: 'Write the stored energy E(t) and find its maximum', key 24 (kWh, at t = 4). The value right but
    given for t, at an unverified point, or in a unit of another kind goes to the teacher."""

    def setUp(self):
        keys = (M.AnswerKey(operation="max", answer="24", role="intermediate", source="rubric", verified=True, params={"at": "4"}),
                M.AnswerKey(operation="max", answer="24", role="final", source="rubric", verified=True))
        self.part = M.QuestionPart(id="a:B4:a", question_id="a:B4", marks=3, curriculum_nodes=("N",), answer_keys=keys,
                                   text="Write the stored energy $E(t)$ and find its maximum.")
        self.q = M.Question(id="a:B4", assessment_id="a", number="B4", kind="short_answer",
                            context_text="An energy store initially holds $16$ kWh. For the next $8$ hours its net input rate in kW "
                                         "is $r(t)=4-t$, with $t$ in hours.", parts=(self.part,))

    def g(self, a):
        aw, m, _d, _g = grade_part(self.q, self.part, M.PartResponse(part_id=self.part.id, final_answer=a))
        return aw, m

    def test_stated_for_the_quantity(self):
        for a in ("24", "24 kWh", "E = 24", "E(t) = 24", "E(4) = 24", "maximum 24 kWh"):
            self.assertEqual(self.g(a)[0], 1, a)  # the final mark; method marks need working

    def test_stated_for_something_else(self):
        for a in ("24 kW", "24 hours", "t = 24", "E(0) = 24"):
            self.assertEqual(self.g(a), (0, "abstained"), a)

    def test_a_part_that_asks_for_a_time_accepts_t(self):
        part = self.part.model_copy(update={"text": "When is the stored energy greatest?"})
        q = self.q.model_copy(update={"parts": (part,)})
        aw, _m, _d, _g = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="t = 24"))
        self.assertGreaterEqual(aw, 1)


class WholeNumberWords(unittest.TestCase):
    def test_reading(self):
        import sympy as sp

        from olympus_platform.grading.answers import parse_answer as P

        for a, v in (("two", 2), ("twice", 2), ("Two times", 2), ("once.", 1), ("λ = 4 exactly", 4), ("25/9 (exact)", sp.Rational(25, 9))):
            self.assertEqual(P(a).value, v, a)
        for a in ("never", "none", "two or three", "twice as much", "2 exactly or 3", "exactly"):
            self.assertIsNone(P(a), a)


class MixedNumbersAndGivens(unittest.TestCase):
    def test_mixed_numbers_anywhere(self):
        import sympy as sp

        from olympus_platform.grading.answers import parse_answer as P

        self.assertEqual(P("x = 3 1/4").value, sp.Rational(13, 4))  # was 3/4
        self.assertEqual(P("t = 5 1/3 hours").value, sp.Rational(16, 3))
        self.assertEqual(P("5 1/3 <= t <= 10 2/3").value[:2], (sp.Rational(16, 3), sp.Rational(32, 3)))
        self.assertEqual(P("3 2/3 + 1").value, sp.Rational(14, 3))
        self.assertEqual(P("-2 1/2").value, sp.Rational(-5, 2))
        self.assertIsNone(P("2 1/2 x"))  # ambiguous
        self.assertEqual(P("2 x 1/2").value, 1)  # a times sign

    def test_a_value_put_in_place_of_a_named_quantity_goes_to_the_teacher(self):
        fk = M.AnswerKey(operation="e", answer="C-(t-3)^2/2", role="final", source="rubric", verified=True)
        part = M.QuestionPart(id="a:B4:d", question_id="a:B4", marks=2, curriculum_nodes=("N",), answer_keys=(fk,),
                              text="Write a rule for stored energy with this capacity. Let $C$ be the capacity.")
        q = M.Question(id="a:B4", assessment_id="a", number="B4", kind="short_answer", context_text="", parts=(part,))
        for a in ("E(t) = 57/4 - (t-3)^2/2", "57/4 - (t - 3)^2 / 2"):
            aw, m, _d, _g = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=a))
            self.assertEqual((aw, m), (0, "abstained"), a)
        aw, _m, _d, _g = grade_part(q, part, M.PartResponse(part_id=part.id, final_answer="C - (t-3)^2/2"))
        self.assertEqual(aw, 2)

    def test_a_rate_is_asked(self):
        fk = M.AnswerKey(operation="m", answer="4", role="final", source="rubric", verified=True)
        part = M.QuestionPart(id="a:I5:a", question_id="a:I5", marks=1, curriculum_nodes=("N",), answer_keys=(fk,),
                              text="Find the mean flow rate over the entire operation.")
        q = M.Question(id="a:I5", assessment_id="a", number="I5", kind="short_answer",
                       context_text="A pump delivers water at $6$ litres per minute for $4$ minutes.", parts=(part,))
        g = {a: grade_part(q, part, M.PartResponse(part_id=part.id, final_answer=a))[:2] for a in
             ("4", "4 L/min", "4 litres per minute", "4 minutes", "4 L")}
        self.assertEqual([g[a][0] for a in ("4", "4 L/min", "4 litres per minute")], [1, 1, 1])
        self.assertEqual([g[a] for a in ("4 minutes", "4 L")], [(0, "abstained")] * 2)


class SuperscriptsPercentBetween(unittest.TestCase):
    def test_reading(self):
        import sympy as sp

        from olympus_platform.grading.answers import parse_answer as P

        x, T = sp.symbols("x T")
        self.assertEqual(P("8T⁻¹").value, 8 / T)
        self.assertEqual(P("2⁻³").value, sp.Rational(1, 8))  # was 2·(symbol ⁻)³
        self.assertEqual(P("e⁻²ˣ").value, sp.exp(-2 * x))  # was ˣ·e⁻²
        self.assertEqual(P("25%").value, sp.Rational(1, 4))
        self.assertEqual(P("12.5%").decimals, 3)
        self.assertEqual(P("a between 1 and 3 inclusive").value, (1, 3, True, True))
        self.assertEqual(P("x between 0 and 4 exclusive").value, (0, 4, False, False))
        for a in ("between 1 and 3", "between 1 and 3 inclusive or 5", "x→2", "x = 25%"):
            self.assertIsNone(P(a), a)


class QuestionAndInstruction(unittest.TestCase):
    """'At what time is the water rising fastest? Give this rate.' asks for two values. 't = 3' alone earned 2 of 2,
    and the complete answer went to the teacher whole."""

    def setUp(self):
        from olympus_platform.solver.adjudicate import second_demand_key
        from olympus_platform.solver.independent import Result

        fk = M.AnswerKey(operation="t", answer="t=6/2", role="final", source="rubric", verified=True)
        part = M.QuestionPart(id="a:B2:c", question_id="a:B2", marks=2, curriculum_nodes=("N",), answer_keys=(fk,),
                              text="At what time is the water rising fastest? Give this rate.",
                              rubric=(M.Rubric(description="Rate $2 pi/3$.", marks=1),))
        dk = second_demand_key(part, Result(part.id, "solved", components={"time": ["t=3"], "rate": ["2*pi/3"]}), fk, "s")
        self.assertIsNotNone(dk)
        self.part = part.model_copy(update={"answer_keys": (fk, dk)})
        self.q = M.Question(id="a:B2", assessment_id="a", number="B2", kind="short_answer",
                            context_text="The depth in metres is $D(t)=7-4 cos((pi t)/6)$, $t$ in hours.", parts=(self.part,))

    def g(self, a):
        aw, _m, det, _d = grade_part(self.q, self.part, M.PartResponse(part_id=self.part.id, final_answer=a))
        return aw, det.get("pending_teacher_marks", 0)

    def test_one_value_is_one_mark(self):
        self.assertEqual(self.g("t = 3"), (1, 1))

    def test_both_values(self):
        for a in ("t = 3; rate = 2pi/3 m/h", "t = 3, rate 2π/3", "2π/3 m/h; t = 3", "t = 3 hours; 2π/3 m/h"):
            self.assertEqual(self.g(a), (2, 0), a)
        for a in ("t = 3; rate = 5", "t = 3; rate = 2pi/3 km/h"):
            self.assertNotEqual(self.g(a)[0], 2, a)

    def test_an_instruction_is_not_a_demand(self):
        from olympus_platform.grading.grader import multi_demand

        for t in ("What is the mean? Give your answer to 2 decimal places.",
                  "Find the mean. Give your answer correct to two decimal places.", "Find the probability. Give the exact value."):
            self.assertFalse(multi_demand(t), t)

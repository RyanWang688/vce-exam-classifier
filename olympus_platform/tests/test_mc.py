import re
import unittest
from pathlib import Path

import sympy as sp

from olympus_platform.learner import models as M
from olympus_platform.solver.adjudicate import adjudicate_questions, student_view
from olympus_platform.solver.mc import solve_mc, solve_stem

STEMS = [
    ("The area under the graph of $f(x)=6x^2+2$ on $[0,5]$ is", 260),
    ("Let $f(x)=5-2x$, $g(x)=x^2$ and $h(x)=f(g(x)) - g(x)$. Find $h(2)$.", -7),
    ("For $f(x)=2x^4+2$, the gradient of the chord joining the points at $x=0$ and $x=5$ is", 250),
    ("Let $f(x)=2+3x$, $g(x)=x^4$ and $h(x)=f(g(x)) - g(x)$. Find the mean value of $h$ on $[0,1]$.", sp.Rational(12, 5)),
    ("Let $f(x)=1+2x$, $g(x)=x^3$ and $h(x)=f(g(x)) + f(x)$. Find $integral_0^1 h(x) dif x$.", sp.Rational(7, 2)),
    (("A bag holds $2$ blue and $5$ green beads. Two are drawn without replacement. Given that the first is blue, the "
     "probability that the second is blue is"), sp.Rational(1, 6)),
    ("A normal variable has mean $3$ and standard deviation $3$. Its standardised value at $6$ is", 1),
    ("A variable has density $2x/16$ for $0<=x<=4$ and zero elsewhere. Its mean is", sp.Rational(8, 3)),
    ("The local rate of change of $y=6x^4+3$ at $x=2$ is", 192),
    (("A random sample of $30$ items contains $4$ defects. A second sample of $60$ items contains $2$ defects. The combined "
     "sample proportion of defects is"), sp.Rational(1, 15)),
    ("Let $f(x)=5-2x$, $g(x)=x^2$ and $h(x)=f(g(x))$. Find $h'(2)$.", -8),
    ("The slope of the normal to $y=4x^3+5$ at $x=5$ is", sp.Rational(-1, 300)),
    ("The graph $y=x^2$ is translated $2$ units right and $1$ units up. Its new height at $x=4$ is", 5),
    ("The quadratic $x^2-10x+k$ has a repeated real zero. The value of $k$ is", 25),
    ("The minimum value of $x^2-12x+4$ is", -32),
    ("For $f(x)=5x+3$, the preimage of $5$ is", sp.Rational(2, 5)),
    ("The period of $y=2 cos(4 pi x)+4$ is", sp.Rational(1, 2)),
    ("If $X$ has variance $4$ then the variance of $4 X+5$ is", 64),
    ("The solution of $ln(x-5)=3 ln 3$ is", 32),
    ("Let $f(x)=1+3x$, $g(x)=x^2$ and $h(x)=integral_0^x g(f(t)) dif t$. Find $integral_0^3 h(x) dif x$.", sp.Rational(369, 4)),
    ("A batch contains $6$ independent trials with success probability $1/5$. The probability of exactly one success is",
     sp.Rational(6144, 15625)),
    ("The mean value of $f(x)=3x^2+5$ on $[0,4]$ is", 21),
    ("For $f(x)=4x+3$ and $g(x)=x^4$, the value of $f(g(3))$ is", 327),
    (("Two independent switches each close with probability $4/9$. A circuit operates only when both close, and always then. "
     "Its operating probability is"), sp.Rational(16, 81)),
    ("A sequence starts with $u_0=4$ and satisfies $u_(n+1)=3u_n+5$. Find $u_2$.", 56),
    ("A sequence starts with $a_1=2$ and satisfies $a_(n+1)=a_n/2 - 1$. Find $a_4$.", sp.Rational(-3, 2)),
]


def MCQ(stem, opts, key, value_key=None):
    keys = (M.AnswerKey(operation="mc", answer=str(value_key), role="final", source="mc_key", verified=False),) if value_key is not None else ()
    part = M.QuestionPart(id="a:A1:a", question_id="a:A1", marks=1, text=stem, answer_keys=keys)
    return M.Question(id="a:A1", assessment_id="a", number="A1", kind="multiple_choice", context_text=stem,
                      options=tuple(f"{lab}. {o}" for lab, o in zip("ABCDE", opts, strict=True)), mc_key=key, parts=(part,))


class Stems(unittest.TestCase):
    def test_every_stem_family(self):
        for stem, want in STEMS:
            with self.subTest(stem=stem[:50]):
                got, _ = solve_stem(stem)
                self.assertEqual(sp.simplify(got - want), 0)

    def test_crossing_area_and_unknown_stem_abstain(self):
        self.assertEqual(solve_mc(student_view(MCQ("The area under the graph of $f(x)=x-1$ on $[0,2]$ is", [0, 1, 2, 3, 4], "B"))).status,
                         "abstained")
        self.assertEqual(solve_mc(student_view(MCQ("Which statement about $f$ is true?", [1, 2, 3, 4, 5], "A"))).status, "abstained")


class Choice(unittest.TestCase):
    STEM = "The minimum value of $x^2-12x+4$ is"

    def test_options_are_matched_not_guessed(self):
        r = solve_mc(student_view(MCQ(self.STEM, [4, 40, -6, 6, -32], "E")))
        self.assertEqual((r.status, r.choice), ("solved", "E"))
        r = solve_mc(student_view(MCQ(self.STEM, [4, 40, -6, 6, 32], "E")))
        self.assertEqual((r.status, r.reason), ("abstained", "no option equals the independent value"))
        r = solve_mc(student_view(MCQ(self.STEM, [-32, 40, -6, 6, "-64/2"], "E")))
        self.assertEqual(r.status, "abstained", "two equal options are a defective item")

    def test_isolation(self):
        with self.assertRaises(PermissionError):
            solve_mc(MCQ(self.STEM, [4, 40, -6, 6, -32], "E").model_dump(mode="json"))
        src = (Path(__file__).resolve().parents[1] / "solver" / "mc.py").read_text(encoding="utf-8")
        for word in ("mc_key", "distractors", "answer_keys", "rubric"):
            self.assertIsNone(re.search(rf"\b{word}\b", src), word)

    def test_adjudication_confirms_disputes_and_rejects(self):
        opts = [4, 40, -6, 6, -32]
        (ok,), rep = adjudicate_questions([MCQ(self.STEM, opts, "E", -32)])
        self.assertEqual(ok.mc_key_status, "confirmed")
        self.assertTrue(ok.parts[0].answer_keys[0].verified)
        (bad,), rep = adjudicate_questions([MCQ(self.STEM, opts, "C", -32)])
        self.assertEqual(bad.mc_key_status, "disputed")
        self.assertEqual(rep["teacher_review"][0]["solver_suggests"], "E (-32)")
        (vk,), _ = adjudicate_questions([MCQ(self.STEM, opts, "E", -30)])
        self.assertEqual(vk.mc_key_status, "disputed", "letter right but the author's value key disagrees")
        (un,), _ = adjudicate_questions([MCQ("Which is true?", opts, "E", -32)])
        self.assertEqual(un.mc_key_status, "unchecked")


if __name__ == "__main__":
    unittest.main()

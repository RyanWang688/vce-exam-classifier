"""The virtual-student answer profiles must stay what the acceptance report says they are."""

import unittest

from olympus_platform.acceptance.virtual_students import answer_for
from olympus_platform.learner import models as M


def part(answer, op="differentiate", text="Find f'(x).", verified=True):
    return M.QuestionPart(id="a:Q1:a", question_id="a:Q1", marks=2, text=text,
                          answer_keys=(M.AnswerKey(operation=op, answer=answer, role="final", source="rubric", verified=verified),
                                       M.AnswerKey(operation=op, answer=answer, role="intermediate", source="engine", verified=True)))


def q(p, kind="short_answer", **kw):
    return M.Question(id="a:Q1", assessment_id="a", number="Q1", kind=kind, context_text=p.text, parts=(p,), **kw)


class Profiles(unittest.TestCase):
    def test_strong_gives_key_with_working(self):
        p = part("2*x")
        r = answer_for("strong", q(p), p)
        self.assertEqual(r["final_answer"], "2*x")
        self.assertTrue(r["steps"])

    def test_sign_negates_calculus_and_picks_sign_distractor(self):
        p = part("2*x")
        self.assertEqual(answer_for("sign", q(p), p)["final_answer"], "-(2*x)")
        mp = M.QuestionPart(id="a:A1:a", question_id="a:A1", marks=1, text="Pick")
        mq = q(mp, kind="multiple_choice", options=("1", "2", "3", "4"), mc_key="B", distractors={"C": "sign error in derivative"})
        self.assertEqual(answer_for("sign", mq, mp)["choice"], "C")
        self.assertEqual(answer_for("strong", mq, mp)["choice"], "B")

    def test_domain_adds_root_and_decimal_for_exact(self):
        p = part("{1, 3}", op="solve")
        self.assertEqual(answer_for("domain", q(p), p)["final_answer"], "1, 3, 10.0")
        e = part("sqrt(2)", op="evaluate", text="Find the exact value.")
        self.assertEqual(answer_for("domain", q(e), e)["final_answer"], "1.414")

    def test_no_key_means_no_answer(self):
        p = M.QuestionPart(id="a:Q1:a", question_id="a:Q1", marks=2, text="Explain.")
        self.assertEqual(answer_for("strong", q(p), p)["final_answer"], "I am not sure")


if __name__ == "__main__":
    unittest.main()

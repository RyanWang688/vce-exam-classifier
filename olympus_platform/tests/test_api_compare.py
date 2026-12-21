"""The API comparison harness, offline: a fake client stands in for the network; nothing is sent."""
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace as NS

from olympus_platform.acceptance import api_compare as AC


class FakeStream:
    def __init__(self, text, usage=(1000, 3000), stop="end_turn", model="claude-haiku-5-5"):
        self.msg = NS(content=[NS(type="thinking", thinking=""), NS(type="text", text=text)], stop_reason=stop, model=model,
                      usage=NS(input_tokens=usage[0], output_tokens=usage[1]))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


class FakeClient:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.messages = NS(stream=self._stream)
        self.beta = NS(messages=NS(stream=self._beta))

    def _stream(self, **kw):
        self.calls.append(kw)
        return FakeStream(self.replies.pop(0), model=kw["model"])

    def _beta(self, **kw):
        assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["extra_body"] == {"fallbacks": "default"}
        return self._stream(**kw)


def items():
    w = AC.Item("p:B1", "p", "written", "Let $f(x)=x^2$. Part a (1 mark): Find $f'(3)$. Part b (1 mark): Show it.",
                {"a": "p:B1:a", "b": "p:B1:b"}, {"a": "6"}, {"a": 1, "b": 1})
    m = AC.Item("p:A1", "p", "mc", "The minimum value of $x^2-12x+4$ is\nA. 4\nB. -32", {"choice": "p:A1:a"}, {"choice": "B"}, {"choice": 1})
    return [w, m]


class Harness(unittest.TestCase):
    def test_reply_parsing_and_scoring(self):
        w, m = items()
        self.assertEqual(AC.parse_reply('work...\n```json\n{"a": "6", "b": "shown"}\n```'), {"a": "6", "b": "shown"})
        self.assertIsNone(AC.parse_reply("no json here"))
        self.assertEqual(AC.score(w, {"a": "12/2"}), {"a": "agree", "b": "no_gold"})
        self.assertEqual(AC.score(w, {"a": "9"})["a"], "disagree")
        self.assertEqual(AC.score(w, None)["a"], "missing")
        self.assertEqual(AC.score(m, {"choice": "b"})["choice"], "agree")
        self.assertEqual(AC.score(m, {"choice": "A"})["choice"], "disagree")

    def test_labels_without_question_number_and_multi_component_answers(self):
        w = AC.Item("p:B4", "p", "written", "Part B4a (1 mark): Find the maximum of $E(t)=24+6t-t^2/2$.", {"B4a": "p:B4:a"},
                    {"B4a": "42"}, {"B4a": 1})
        self.assertEqual(AC.score(w, {"a": "42"}), {"B4a": "agree"})
        self.assertEqual(AC.score(w, {"(a)": "E(t) = 24 + 6*t - t^2/2, maximum 42 at t = 6"}), {"B4a": "contains_key"})
        self.assertEqual(AC.score(w, {"a": "E(t) = 24 + 6*t - t^2/2, maximum 40 at t = 6"}), {"B4a": "disagree"})
        self.assertIn("-4/3, 4/3, -4/3", AC.components("[0,1]: -4/3; [1,3]: 4/3; [3,4]: -4/3"))
        i = AC.Item("p:B1", "p", "written", "Part B1b (1 mark): State the domain.", {"B1b": "p:B1:b"}, {"B1b": "0<x<3"}, {"B1b": 1})
        self.assertEqual(AC.score(i, {"b": "0 < x < 3"}), {"B1b": "agree"})
        s = AC.summarise([w], {"p:B4": {"verdicts": {"B4a": "contains_key"}, "usd": 0.0}})
        self.assertEqual((s["marks_agree"], s["marks_contains_key"]), (0, 1), "contains_key is never counted as agree")

    def test_run_records_usage_and_uses_fallback_for_sonnet(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            budget = AC.Budget(1.0, out / "ledger.jsonl")
            fc = FakeClient(['```json\n{"a": "6"}\n```', '```json\n{"choice": "A"}\n```'])
            res = AC.run_model(fc, "claude-haiku-5-5", items(), budget, out)
            self.assertEqual(fc.calls[0]["output_config"], {"effort": "high"})
            self.assertEqual(fc.calls[0]["thinking"], {"type": "adaptive"})
            s = AC.summarise(items(), res)
            self.assertEqual((s["agree"], s["disagree"], s["no_gold"], s["marks_agree"], s["marks_with_confirmed_key"]), (1, 1, 1, 1, 2))
            self.assertEqual(len((out / "ledger.jsonl").read_text().splitlines()), 2)
            self.assertAlmostEqual(budget.spent, 2 * (1000 * 0.10 + 3000 * 0.50) / 1e6)
            AC.run_model(FakeClient(['```json\n{"choice": "B"}\n```']), "claude-sonnet-5-5", items()[1:], budget, out)

    def test_budget_cap_stops_before_the_call(self):
        with tempfile.TemporaryDirectory() as d:
            fc = FakeClient(["x", "x"])
            res = AC.run_model(fc, "claude-sonnet-5-5", items(), AC.Budget(0.05, Path(d) / "l.jsonl"), Path(d))
            self.assertEqual((res, fc.calls), ({}, []), "worst case 16k output on Sonnet exceeds $0.05")

    def test_refusal_is_recorded_not_scored_as_an_answer(self):
        with tempfile.TemporaryDirectory() as d:
            fc = FakeClient(["```json\n{\"a\": \"6\"}\n```"])
            fc._stream = lambda **kw: FakeStream('```json\n{"a": "6"}\n```', stop="refusal")
            fc.messages = NS(stream=fc._stream)
            res = AC.run_model(fc, "claude-haiku-5-5", items()[:1], AC.Budget(1, Path(d) / "l.jsonl"), Path(d))
            self.assertEqual(res["p:B1"]["verdicts"]["a"], "missing")

    def test_only_generated_papers_are_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "paper"
            p.mkdir()
            with self.assertRaises(PermissionError):
                AC.check_generated_paper(str(p))
            (p / "edition.json").write_text(json.dumps({"protocol": "olympus/2.0-rc1", "seed": 7}))
            (p / "bundle.json").write_text(json.dumps({"protocol": "olympus-unified/1"}))
            with self.assertRaises(PermissionError):
                AC.check_generated_paper(str(p))  # no originality record
            (p / "similarity.json").write_text("{}")
            AC.check_generated_paper(str(p))
            s = Path(d) / "sealed" / "paper"
            s.parent.mkdir()
            p.rename(s)
            with self.assertRaises(PermissionError):
                AC.check_generated_paper(str(s))

    def test_run_requires_a_budget_cap(self):
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(AC, "build_items", return_value=items()):
            self.assertEqual(AC.main([d, "--paper", "x", "--run"]), 2)
            self.assertEqual(AC.main([d, "--paper", "x"]), 0)
            self.assertEqual(json.loads((Path(d) / "dry_run.json").read_text())["calls_per_model"], 2)



if __name__ == "__main__":
    unittest.main()


class MalformedAnswers(unittest.TestCase):
    """Regression: an unbalanced ')' in a model's or student's answer crashed to_sympy with IndexError."""

    def test_parsers_never_crash(self):
        from olympus_platform.grading.answers import parse_answer
        from olympus_platform.solver.adjudicate import compare
        from olympus_platform.solver.independent import Result
        from olympus_platform.solver.typmath import Unsupported, to_sympy

        for x in [")", "x^2)/3 +", "3x=)", "$x$)", "(((", "1/(", "2]", "sqrt(", "{x", "e^", "^2", "**", ")(", "", " "]:
            with self.subTest(x=x):
                try:
                    to_sympy(x)
                except Unsupported:
                    pass
                parse_answer(x)
                compare(Result(part_id="p", status="solved", answer=x), "3", "")


class TrailingNotes(unittest.TestCase):
    def test_bracketed_commentary_is_a_component(self):
        from olympus_platform.acceptance.api_compare import components
        self.assertIn("18/T", components("18/T (at t = T)"))
        self.assertIn("4*sqrt(3)/3", components("4*sqrt(3)/3 (attained at x = sqrt(3))"))

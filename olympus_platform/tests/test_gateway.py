import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from olympus_platform.gateway.gateway import (
    DEFAULT_PROVIDERS,
    AnthropicAdapter,
    Gateway,
    PolicyRefused,
    Provider,
    Request,
)


class FakeMessages:
    def __init__(self, stop="end_turn"):
        self.calls, self.stop = [], stop

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="hint: check the sign")], model=kw["model"],
                               stop_reason=self.stop, usage=SimpleNamespace(input_tokens=1000, output_tokens=500,
                                                                            cache_creation_input_tokens=0, cache_read_input_tokens=0))


def fake_client(stop="end_turn"):
    m = FakeMessages(stop)
    return SimpleNamespace(beta=SimpleNamespace(messages=m)), m


class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.client, self.msgs = fake_client()
        provs = tuple(p if p.name != "anthropic" else Provider(**{**p.__dict__, "enabled": True}) for p in DEFAULT_PROVIDERS)
        self.g = Gateway(Path(self.tmp.name) / "ledger.sqlite", providers=provs,
                         adapters={"anthropic": AnthropicAdapter(self.client)}, budgets={"s1": {"tokens": 5000, "usd": 1.0}})

    def tearDown(self):
        self.tmp.cleanup()

    def req(self, **kw):
        return Request(**{"school_id": "s1", "purpose": "feedback_draft", "prompt": "Explain a sign error in 2x-3=5.", **kw})

    def test_external_off_by_default(self):
        with mock.patch.dict(os.environ, {"OLYMPUS_GATEWAY_LIVE": ""}), self.assertRaises(PolicyRefused):
            self.g.complete("anthropic", self.req())
        self.assertEqual(self.msgs.calls, [])

    def test_live_call_accounting_and_request_shape(self):
        with mock.patch.dict(os.environ, {"OLYMPUS_GATEWAY_LIVE": "1"}):
            r = self.g.complete("anthropic", self.req())
        kw = self.msgs.calls[0]
        self.assertEqual(kw["model"], "claude-opus-5-5")
        self.assertEqual(kw["fallbacks"], "default")
        self.assertEqual(kw["output_config"], {"effort": "medium"})
        self.assertNotIn("thinking", kw)
        self.assertEqual((r.input_tokens, r.output_tokens, r.cost_usd), (1000, 500, 0.014))
        self.assertEqual(self.g.usage("s1")["tokens"], 1500)
        with closing(sqlite3.connect(self.g.path)) as db:
            rows = db.execute("select * from calls").fetchall()
        self.assertNotIn("Explain a sign error", str(rows), "ledger never stores prompt text")

    def test_policies(self):
        with mock.patch.dict(os.environ, {"OLYMPUS_GATEWAY_LIVE": "1"}):
            for kw in ({"data_classes": frozenset({"pii"})}, {"data_classes": frozenset({"protected_exam"})},
                       {"purpose": "independent_solve", "data_classes": frozenset({"answer_key"})},
                       {"data_classes": frozenset({"learner"})},
                       {"data_classes": frozenset({"learner"}), "learner_envelope": {"subject": "v1", "purpose": "processing"}}):
                with self.assertRaises(PolicyRefused, msg=str(kw)):
                    self.g.complete("anthropic", self.req(**kw))
            ok = self.g.complete("anthropic", self.req(data_classes=frozenset({"learner"}),
                                                       learner_envelope={"subject": "anon-123", "purpose": "processing"}))
            self.assertEqual(ok.stop_reason, "end_turn")
            for name in ("openai", "gemini"):
                with self.assertRaises(PolicyRefused):
                    self.g.complete(name, self.req())
        self.assertEqual(len(self.msgs.calls), 1)

    def test_protected_content_allowed_locally_only(self):
        r = self.g.complete("local-rules", self.req(data_classes=frozenset({"protected_exam"}),
                                                     meta={"template": "Check line {n}.", "fields": {"n": 2}}))
        self.assertEqual(r.text, "Check line 2.")

    def test_budget(self):
        with mock.patch.dict(os.environ, {"OLYMPUS_GATEWAY_LIVE": "1"}):
            self.g.complete("anthropic", self.req(max_tokens=2000))
            self.g.complete("anthropic", self.req(max_tokens=2000))
            with self.assertRaises(PolicyRefused):
                self.g.complete("anthropic", self.req(max_tokens=2000))

    def test_refusal_logged(self):
        client, _ = fake_client("refusal")
        provs = (Provider("anthropic", "anthropic", "claude-opus-5-5", external=True, enabled=True, price_in_per_mtok=4, price_out_per_mtok=20),)
        g = Gateway(Path(self.tmp.name) / "l2.sqlite", providers=provs, adapters={"anthropic": AnthropicAdapter(client)})
        with mock.patch.dict(os.environ, {"OLYMPUS_GATEWAY_LIVE": "1"}):
            r = g.complete("anthropic", self.req())
        self.assertEqual((r.text, r.stop_reason), ("", "refusal"))

    def test_ledger_append_only(self):
        self.g.complete("local-rules", self.req())
        with closing(sqlite3.connect(self.g.path)) as db, self.assertRaises(sqlite3.DatabaseError):
            db.execute("delete from calls")


if __name__ == "__main__":
    unittest.main()

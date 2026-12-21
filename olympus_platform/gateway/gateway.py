"""OLYMPUS AI Gateway (olympus-gateway/1): one policy-enforcing entry point for every model call.

Providers are adapters behind one interface: Anthropic, local rules and models, and future
fine-tuned models. OpenAI and Gemini are registered but disabled until a reviewed adapter exists.
The gateway, not the caller, enforces:

- data classes: `pii` never leaves; `protected_exam` (authorised papers) goes to no external
  provider; `learner` data needs the consent-checked, pseudonymised envelope from
  Store.external_payload; author answers and hidden parameters are refused for `independent_solve`
  purposes;
- live switch: external calls happen only when OLYMPUS_GATEWAY_LIVE=1 *and* the provider is enabled;
- budgets: monthly token and cost caps per school, checked before the call with an upper-bound
  estimate;
- ledger: every call (allowed, refused or failed) is logged with tokens, cost, model version,
  latency and a request hash. Prompt and response text are never stored.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime

GATEWAY = "olympus-gateway/1"
DATA_CLASSES = {"public", "generated_original", "learner", "protected_exam", "answer_key", "pii"}


class PolicyRefused(PermissionError):
    pass


@dataclass(frozen=True)
class Provider:
    name: str
    kind: str  # anthropic | local | fine_tuned | openai | gemini
    model: str
    external: bool
    enabled: bool = False
    price_in_per_mtok: float | None = None
    price_out_per_mtok: float | None = None
    note: str = ""


DEFAULT_PROVIDERS = (
    Provider("anthropic", "anthropic", "claude-opus-5-5", external=True, enabled=False,
             price_in_per_mtok=4.0, price_out_per_mtok=20.0, note="official anthropic SDK; fallbacks='default'"),
    Provider("local-rules", "local", "olympus-local-rules/1", external=False, enabled=True,
             price_in_per_mtok=0.0, price_out_per_mtok=0.0, note="deterministic templates, no model"),
    Provider("openai", "openai", "", external=True, enabled=False, note="adapter not implemented in this build"),
    Provider("gemini", "gemini", "", external=True, enabled=False, note="adapter not implemented in this build"),
)


@dataclass
class Request:
    school_id: str
    purpose: str  # feedback_draft | explanation | item_variant | independent_solve | ...
    prompt: str
    system: str = ""
    data_classes: frozenset = frozenset({"generated_original"})
    learner_envelope: dict | None = None  # from Store.external_payload(..., "processing", ...)
    max_tokens: int = 2000
    effort: str = "medium"
    meta: dict = field(default_factory=dict)


@dataclass
class Response:
    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    stop_reason: str
    ledger_id: int


class Adapter:
    def call(self, provider: Provider, req: Request) -> dict:  # pragma: no cover - interface
        raise NotImplementedError


class LocalRulesAdapter(Adapter):
    """Deterministic, model-free text (used for templated feedback and as the offline default)."""

    def call(self, provider, req):
        text = req.meta.get("template", "").format(**req.meta.get("fields", {})) if req.meta.get("template") else ""
        return {"text": text, "model": provider.model, "input_tokens": 0, "output_tokens": 0, "cache_read": 0,
                "stop_reason": "end_turn" if text else "no_template"}


class AnthropicAdapter(Adapter):
    """Claude via the official SDK (not a dependency of the platform lock; imported only when live)."""

    def __init__(self, client=None):
        self._client = client

    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    def call(self, provider, req):
        kw = {"model": provider.model, "max_tokens": req.max_tokens,
              "messages": [{"role": "user", "content": req.prompt}],
              "output_config": {"effort": req.effort},
              "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        if req.system:
            kw["system"] = req.system
        r = self.client().beta.messages.create(**kw)
        text = "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
        u = r.usage
        return {"text": text if r.stop_reason != "refusal" else "", "model": getattr(r, "model", provider.model),
                "input_tokens": (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0),
                "output_tokens": u.output_tokens or 0, "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                "stop_reason": r.stop_reason}


class Gateway:
    def __init__(self, ledger_path, providers=DEFAULT_PROVIDERS, adapters=None, budgets=None):
        self.providers = {p.name: p for p in providers}
        self.adapters = {"local": LocalRulesAdapter(), "anthropic": AnthropicAdapter(), **(adapters or {})}
        self.budgets = budgets or {}  # school_id -> {"tokens": int, "usd": float}
        self.path = str(ledger_path)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""create table if not exists calls(id integer primary key autoincrement, at text, school_id text,
                purpose text, provider text, model text, data_classes text, status text, reason text, input_tokens integer,
                output_tokens integer, cache_read integer, cost_usd real, latency_ms integer, request_sha256 text)""")
            db.execute("create trigger if not exists calls_no_delete before delete on calls begin select raise(abort,'ledger is append-only'); end")
            db.commit()

    # -- policy ----------------------------------------------------------------------------
    def check(self, provider: Provider, req: Request):
        unknown = set(req.data_classes) - DATA_CLASSES
        if unknown:
            raise PolicyRefused(f"unknown data classes {sorted(unknown)}")
        if "pii" in req.data_classes:
            raise PolicyRefused("personal data never goes to a model; pseudonymise first")
        if provider.external and "protected_exam" in req.data_classes:
            raise PolicyRefused("authorised exam content is not sent to external providers")
        if req.purpose == "independent_solve" and "answer_key" in req.data_classes:
            raise PolicyRefused("independent solving may not see author answers or hidden parameters")
        if "learner" in req.data_classes:
            env = req.learner_envelope or {}
            if not (str(env.get("subject", "")).startswith("anon-") and env.get("purpose") == "processing"):
                raise PolicyRefused("learner data must come from Store.external_payload (consent + pseudonym)")
        if not provider.enabled:
            raise PolicyRefused(f"provider {provider.name} is disabled ({provider.note})")
        if provider.external and os.environ.get("OLYMPUS_GATEWAY_LIVE") != "1":
            raise PolicyRefused("external calls are off (set OLYMPUS_GATEWAY_LIVE=1 to allow)")
        b = self.budgets.get(req.school_id)
        if b and provider.external:
            used = self.usage(req.school_id)
            est_in = len(req.prompt + req.system) // 3 + 1
            if used["tokens"] + est_in + req.max_tokens > b.get("tokens", float("inf")):
                raise PolicyRefused("monthly token budget would be exceeded")
            est_cost = self._cost(provider, est_in, req.max_tokens) or 0.0
            if used["usd"] + est_cost > b.get("usd", float("inf")):
                raise PolicyRefused("monthly cost budget would be exceeded")

    @staticmethod
    def _cost(p: Provider, tin, tout):
        if p.price_in_per_mtok is None or p.price_out_per_mtok is None:
            return None
        return round(tin / 1e6 * p.price_in_per_mtok + tout / 1e6 * p.price_out_per_mtok, 6)

    def usage(self, school_id: str, month: str | None = None):
        month = month or datetime.now(UTC).strftime("%Y-%m")
        with closing(sqlite3.connect(self.path)) as db:
            r = db.execute("select coalesce(sum(input_tokens+output_tokens),0), coalesce(sum(cost_usd),0) from calls "
                           "where school_id=? and status='ok' and substr(at,1,7)=?", (school_id, month)).fetchone()
        return {"tokens": r[0], "usd": round(r[1], 6)}

    def _log(self, **kw):
        cols = ",".join(kw)
        with closing(sqlite3.connect(self.path)) as db:
            cur = db.execute(f"insert into calls({cols}) values({','.join('?' * len(kw))})", tuple(kw.values()))
            db.commit()
            return cur.lastrowid

    # -- call ------------------------------------------------------------------------------
    def complete(self, provider_name: str, req: Request) -> Response:
        p = self.providers.get(provider_name)
        rsha = hashlib.sha256(json.dumps([req.system, req.prompt, req.purpose], ensure_ascii=False).encode()).hexdigest()
        base = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "school_id": req.school_id, "purpose": req.purpose,
                "provider": provider_name, "model": p.model if p else "", "data_classes": ",".join(sorted(req.data_classes)),
                "request_sha256": rsha}
        if p is None:
            self._log(**base, status="refused", reason="unknown provider")
            raise PolicyRefused("unknown provider")
        try:
            self.check(p, req)
        except PolicyRefused as e:
            self._log(**base, status="refused", reason=str(e))
            raise
        adapter = self.adapters.get(p.kind)
        if adapter is None:
            self._log(**base, status="refused", reason="no adapter")
            raise PolicyRefused(f"no adapter for {p.kind}")
        t0 = time.perf_counter()
        try:
            out = adapter.call(p, req)
        except Exception as e:
            self._log(**base, status="error", reason=type(e).__name__, latency_ms=int((time.perf_counter() - t0) * 1000))
            raise
        cost = self._cost(p, out["input_tokens"], out["output_tokens"])
        status = "refusal" if out["stop_reason"] == "refusal" else "ok"
        lid = self._log(**{**base, "model": out["model"]}, status=status, reason=out["stop_reason"],
                        input_tokens=out["input_tokens"], output_tokens=out["output_tokens"], cache_read=out["cache_read"],
                        cost_usd=cost, latency_ms=int((time.perf_counter() - t0) * 1000))
        return Response(out["text"], p.name, out["model"], out["input_tokens"], out["output_tokens"], cost, out["stop_reason"], lid)

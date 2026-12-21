"""OLYMPUS AI Gateway (olympus-gateway/1): one policy-enforcing entry point for every model call.

Providers are adapters behind one interface: Anthropic, OpenAI, Gemini, local rules and models, and
future fine-tuned models. A provider is called only when it is enabled and its credential exists; the
OpenAI and Gemini adapters follow the official SDKs but stay disabled until a credential is configured
and their contract test has been run against the live service (see `olympus_platform.gateway.tasks`).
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
    prices: tuple = ()  # ((model, in $/MTok, out $/MTok), ...) for providers serving several models


DEFAULT_PROVIDERS = (
    Provider("anthropic", "anthropic", "claude-opus-5-5", external=True, enabled=False,
             price_in_per_mtok=4.0, price_out_per_mtok=20.0, note="official anthropic SDK; fallbacks='default'",
             prices=(("claude-opus-5-5", 4.0, 20.0), ("claude-sonnet-5-5", 2.0, 10.0), ("claude-haiku-5-5", 0.10, 0.50))),
    Provider("local-rules", "local", "olympus-local-rules/1", external=False, enabled=True,
             price_in_per_mtok=0.0, price_out_per_mtok=0.0, note="deterministic templates, no model"),
    Provider("openai", "openai", "", external=True, enabled=False,
             note="official openai SDK (Responses API); no credential configured, contract untested"),
    Provider("gemini", "gemini", "", external=True, enabled=False,
             note="official google-genai SDK; no credential configured, contract untested"),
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
    model: str = ""  # override the provider's default model (task routing, model comparison)
    images: tuple = ()  # ((media_type, bytes), ...) for multimodal tasks
    schema: dict | None = None  # JSON schema: the reply must be one JSON object of this shape
    timeout_s: float = 300.0
    task: str = ""
    prompt_version: str = ""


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
        model = req.model or provider.model
        kw["model"] = model
        if "haiku" in model:  # no server-side refusal fallback for Haiku
            kw.pop("betas")
            kw.pop("fallbacks")
        if req.images:
            import base64

            blocks = [{"type": "image", "source": {"type": "base64", "media_type": mt,
                                                    "data": base64.standard_b64encode(data).decode()}} for mt, data in req.images]
            kw["messages"] = [{"role": "user", "content": [*blocks, {"type": "text", "text": req.prompt}]}]
        if req.schema:
            kw["output_config"] = {**kw["output_config"], "format": {"type": "json_schema", "schema": req.schema}}
        if req.system:
            kw["system"] = req.system
        client = self.client()
        if hasattr(client, "with_options"):
            client = client.with_options(timeout=req.timeout_s)
        r = client.beta.messages.create(**kw)
        text = "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
        u = r.usage
        return {"text": text if r.stop_reason != "refusal" else "", "model": getattr(r, "model", model),
                "input_tokens": (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0),
                "output_tokens": u.output_tokens or 0, "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                "stop_reason": r.stop_reason}


class OpenAIAdapter(Adapter):
    """OpenAI via the official SDK's Responses API. Disabled until OPENAI_API_KEY exists and the contract test passed."""

    def __init__(self, client=None):
        self._client = client

    def call(self, provider, req):
        if self._client is None:
            import openai

            self._client = openai.OpenAI(timeout=req.timeout_s)
        content = [{"type": "input_text", "text": req.prompt}]
        if req.images:
            import base64

            content = [*({"type": "input_image", "image_url": f"data:{mt};base64,{base64.standard_b64encode(d).decode()}"}
                         for mt, d in req.images), *content]
        kw = {"model": req.model or provider.model, "input": [{"role": "user", "content": content}],
              "max_output_tokens": req.max_tokens}
        if req.system:
            kw["instructions"] = req.system
        if req.schema:
            kw["text"] = {"format": {"type": "json_schema", "name": "olympus", "schema": req.schema, "strict": False}}
        r = self._client.responses.create(**kw)
        u = r.usage
        return {"text": r.output_text, "model": r.model, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                "cache_read": 0, "stop_reason": r.status}


class GeminiAdapter(Adapter):
    """Gemini via the official google-genai SDK. Disabled until GEMINI_API_KEY exists and the contract test passed."""

    def __init__(self, client=None):
        self._client = client

    def call(self, provider, req):
        if self._client is None:
            from google import genai

            self._client = genai.Client()
        from google.genai import types

        parts = [types.Part.from_bytes(data=d, mime_type=mt) for mt, d in req.images] + [req.prompt]
        cfg = {"max_output_tokens": req.max_tokens}
        if req.system:
            cfg["system_instruction"] = req.system
        if req.schema:
            cfg["response_mime_type"] = "application/json"
            cfg["response_json_schema"] = req.schema
        r = self._client.models.generate_content(model=req.model or provider.model, contents=parts,
                                                 config=types.GenerateContentConfig(**cfg))
        u = r.usage_metadata
        return {"text": r.text or "", "model": req.model or provider.model, "input_tokens": u.prompt_token_count or 0,
                "output_tokens": u.candidates_token_count or 0, "cache_read": 0, "stop_reason": "end_turn"}


class Gateway:
    def __init__(self, ledger_path, providers=DEFAULT_PROVIDERS, adapters=None, budgets=None):
        self.providers = {p.name: p for p in providers}
        self.adapters = {"local": LocalRulesAdapter(), "anthropic": AnthropicAdapter(), "openai": OpenAIAdapter(),
                         "gemini": GeminiAdapter(), **(adapters or {})}
        self.budgets = budgets or {}  # school_id -> {"tokens": int, "usd": float}
        self.path = str(ledger_path)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""create table if not exists calls(id integer primary key autoincrement, at text, school_id text,
                purpose text, provider text, model text, data_classes text, status text, reason text, input_tokens integer,
                output_tokens integer, cache_read integer, cost_usd real, latency_ms integer, request_sha256 text)""")
            have = {r[1] for r in db.execute("pragma table_info(calls)")}
            for col in ("task", "prompt_version"):
                if col not in have:
                    db.execute(f"alter table calls add column {col} text")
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
            est_cost = self._cost(provider, est_in, req.max_tokens, req.model or provider.model) or 0.0
            if used["usd"] + est_cost > b.get("usd", float("inf")):
                raise PolicyRefused("monthly cost budget would be exceeded")

    @staticmethod
    def _cost(p: Provider, tin, tout, model: str = ""):
        price = next(((i, o) for m, i, o in p.prices if model and model.startswith(m)), None)
        if price is None and (not model or model == p.model):
            price = (p.price_in_per_mtok, p.price_out_per_mtok)
        if price is None or price[0] is None or price[1] is None:
            return None
        return round(tin / 1e6 * price[0] + tout / 1e6 * price[1], 6)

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
                "provider": provider_name, "model": (req.model or p.model) if p else "", "task": req.task,
                "prompt_version": req.prompt_version, "data_classes": ",".join(sorted(req.data_classes)),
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
        cost = self._cost(p, out["input_tokens"], out["output_tokens"], out["model"] or req.model)
        status = "refusal" if out["stop_reason"] == "refusal" else "ok"
        lid = self._log(**{**base, "model": out["model"]}, status=status, reason=out["stop_reason"],
                        input_tokens=out["input_tokens"], output_tokens=out["output_tokens"], cache_read=out["cache_read"],
                        cost_usd=cost, latency_ms=int((time.perf_counter() - t0) * 1000))
        return Response(out["text"], p.name, out["model"], out["input_tokens"], out["output_tokens"], cost, out["stop_reason"], lid)

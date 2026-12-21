"""Task-level model calls (olympus-tasks/1).

Callers name a *task*, not a model. The routing table says which provider and model serve each task, at what
effort, with which prompt version, timeout and token limit. Every reply of a structured task must be one JSON
object matching the task's schema; anything else is a failed call (logged, never repaired by guessing).

Routing is chosen from the task comparison experiments recorded in ADR-0016, not from model rankings. It can be
overridden per deployment with OLYMPUS_ROUTES (JSON: {"task": {"provider": ..., "model": ...}}), which is how a
future fine-tuned or local model replaces a hosted one without touching business code: the schema contract and
the mathematical verification that follows every call stay the same.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace

from olympus_platform.gateway.gateway import (
    DEFAULT_PROVIDERS,
    Gateway,
    PolicyRefused,
    Request,
)

TASKS_VERSION = "olympus-tasks/1"


@dataclass(frozen=True)
class Route:
    provider: str
    model: str
    effort: str = "medium"
    max_tokens: int = 8000
    timeout_s: float = 600.0


# task -> route. Independent solving and review deliberately use a different model family member from authoring
# so that an author's systematic slip is not reproduced by its own checker.
ROUTES: dict[str, Route] = {
    "item_authoring": Route("anthropic", "claude-sonnet-5-5", "high", 16000),
    "independent_solve": Route("anthropic", "claude-haiku-5-5", "high", 12000),
    "independent_solve_strong": Route("anthropic", "claude-sonnet-5-5", "high", 16000),
    "quality_review": Route("anthropic", "claude-opus-5-5", "medium", 8000),
    "handwriting_read": Route("anthropic", "claude-sonnet-5-5", "medium", 6000),
    "step_grading_assist": Route("anthropic", "claude-sonnet-5-5", "medium", 6000),
    "error_diagnosis": Route("anthropic", "claude-haiku-5-5", "medium", 4000),
    "feedback_draft": Route("anthropic", "claude-haiku-5-5", "low", 3000),
    "task_tagging": Route("anthropic", "claude-haiku-5-5", "low", 4000),
    # synthetic learners for acceptance runs only (never real students)
    "student_simulation": Route("anthropic", "claude-haiku-5-5", "medium", 12000),
    # reference marking of simulated work for acceptance (a model reference, not a human one)
    "reference_marking": Route("anthropic", "claude-opus-5-5", "medium", 12000),
}


def routes() -> dict[str, Route]:
    out = dict(ROUTES)
    raw = os.environ.get("OLYMPUS_ROUTES")
    if raw:
        for task, over in json.loads(raw).items():
            out[task] = replace(out.get(task, Route("anthropic", "claude-sonnet-5-5")), **over)
    return out


def live_providers():
    """Providers enabled by available credentials (keys are only checked for presence, never read out)."""
    keys = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}
    return tuple(replace(p, enabled=True) if p.kind in keys and os.environ.get(keys[p.kind]) else p for p in DEFAULT_PROVIDERS)


class SchemaError(ValueError):
    pass


def validate(obj, schema, path="$"):
    """The subset of JSON Schema the task schemas use: type, properties, required, items, enum, additionalProperties."""
    t = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}
    if t and not isinstance(obj, types[t]) or (t in ("integer", "number") and isinstance(obj, bool)):
        raise SchemaError(f"{path}: expected {t}")
    if "enum" in schema and obj not in schema["enum"]:
        raise SchemaError(f"{path}: {obj!r} not in {schema['enum']}")
    if t == "object":
        for k in schema.get("required", []):
            if k not in obj:
                raise SchemaError(f"{path}: missing {k}")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = set(obj) - set(props)
            if extra:
                raise SchemaError(f"{path}: unexpected {sorted(extra)}")
        for k, v in obj.items():
            if k in props:
                validate(v, props[k], f"{path}.{k}")
    if t == "array":
        for i, v in enumerate(obj):
            validate(v, schema.get("items", {}), f"{path}[{i}]")
    return obj


@dataclass
class TaskResult:
    data: dict
    text: str
    provider: str
    model: str
    cost_usd: float | None
    ledger_id: int
    input_tokens: int
    output_tokens: int


def run_task(gw: Gateway, task: str, *, school_id: str, prompt: str, system: str = "", schema: dict | None = None,
             data_classes=frozenset({"generated_original"}), images=(), prompt_version: str = "", route: Route | None = None,
             learner_envelope: dict | None = None) -> TaskResult:
    r = route or routes()[task]
    req = Request(school_id=school_id, purpose=task, prompt=prompt, system=system, data_classes=frozenset(data_classes),
                  learner_envelope=learner_envelope, max_tokens=r.max_tokens, effort=r.effort, model=r.model,
                  images=tuple(images), schema=schema, timeout_s=r.timeout_s, task=task, prompt_version=prompt_version)
    resp = gw.complete(r.provider, req)
    if resp.stop_reason == "refusal":
        raise PolicyRefused(f"{task}: the model declined (ledger {resp.ledger_id})")
    data = {}
    if schema is not None:
        try:
            data = validate(json.loads(resp.text), schema)
        except (json.JSONDecodeError, SchemaError) as e:
            raise SchemaError(f"{task}: reply is not the task's JSON ({e}); ledger {resp.ledger_id}") from e
    return TaskResult(data, resp.text, resp.provider, resp.model, resp.cost_usd, resp.ledger_id, resp.input_tokens, resp.output_tokens)


def spent(gw: Gateway, task_prefix: str = "") -> float:
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(gw.path)) as db:
        r = db.execute("select coalesce(sum(cost_usd),0) from calls where status='ok' and coalesce(task,'') like ?",
                       (task_prefix + "%",)).fetchone()
    return round(r[0], 4)

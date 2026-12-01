"""Model-agnostic AI Gateway with caching, rate limiting, circuit breaker, failover, budget, and secret redaction."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from mie.ai_gateway.models import (
    AIGatewayRequest,
    AIGatewayResponse,
    BudgetExceededError,
    CircuitOpenError,
    RateLimitExceededError,
    TaskComplexity,
)
from mie.ai_gateway.providers import LLMProviderPort, sanitize_untrusted_text
from mie.memory.store import PersistentMemoryEngine

SECRET_REDACT_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z]{20,}|Bearer\s+[0-9A-Za-z\.\-_]+)")


def redact_secrets(text: str) -> str:
    return SECRET_REDACT_RE.sub("[REDACTED_SECRET]", text)


@dataclass
class TokenBucketLimiter:
    capacity: float = 60.0
    refill_per_sec: float = 10.0
    tokens: float = 60.0
    last_refill: float = field(default_factory=time.monotonic)

    def allow(self, cost: float = 1.0) -> bool:
        now = time.monotonic()
        elapsed = max(0.0, now - self.last_refill)
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_sec)
        self.last_refill = now
        if self.tokens >= cost:
            self.tokens -= cost
            return True
        return False


@dataclass
class CircuitState:
    failures: int = 0
    opened_until: float = 0.0
    threshold: int = 3
    cooldown_sec: float = 30.0

    def is_open(self) -> bool:
        return time.monotonic() < self.opened_until

    def record_success(self) -> None:
        self.failures = 0
        self.opened_until = 0.0

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_until = time.monotonic() + self.cooldown_sec


class BudgetLedger:
    def __init__(self, max_budget_usd_per_tenant: float = 10.0) -> None:
        self.max_budget_usd = max_budget_usd_per_tenant
        self._spent: dict[str, float] = {}

    def check_and_add(self, tenant_id: str, amount_usd: float) -> float:
        cur = self._spent.get(tenant_id, 0.0)
        if cur + amount_usd > self.max_budget_usd:
            raise BudgetExceededError(
                f"Tenant {tenant_id} exceeded budget (${cur:.4f} + ${amount_usd:.4f} > ${self.max_budget_usd:.4f})"
            )
        self._spent[tenant_id] = cur + amount_usd
        return self._spent[tenant_id]

    def spent(self, tenant_id: str) -> float:
        return self._spent.get(tenant_id, 0.0)


class SmartModelRouter:
    """Selects ordered candidate models by complexity, telemetry pass rate, and cost."""

    def __init__(
        self,
        providers: list[LLMProviderPort],
        memory: PersistentMemoryEngine | None = None,
    ) -> None:
        self.providers = providers
        self.memory = memory

    def rank_providers(self, req: AIGatewayRequest) -> list[LLMProviderPort]:
        if req.preferred_model:
            exact = [p for p in self.providers if p.model_id == req.preferred_model]
            rest = [p for p in self.providers if p.model_id != req.preferred_model]
            if exact:
                return exact + rest

        def score(p: LLMProviderPort) -> float:
            stats = self.memory.get_model_stats(p.model_id) if self.memory else {"pass_rate": 0.5, "avg_latency_ms": 100.0}
            cost_weight = 0.4 if req.complexity == TaskComplexity.LOW else 0.1
            return stats["pass_rate"] * 10.0 - p.output_cost_per_1m * cost_weight

        return sorted(self.providers, key=score, reverse=True)


class AIGateway:
    """Unified, vendor-agnostic gateway with idempotency cache, retry, failover, rate limit, and tracing."""

    def __init__(
        self,
        providers: list[LLMProviderPort],
        *,
        memory: PersistentMemoryEngine | None = None,
        max_budget_usd: float = 10.0,
        rate_capacity: float = 1000.0,
        max_retries_per_provider: int = 1,
    ) -> None:
        if not providers:
            raise ValueError("AIGateway requires at least one provider")
        self.router = SmartModelRouter(providers, memory=memory)
        self.memory = memory
        self.budget = BudgetLedger(max_budget_usd_per_tenant=max_budget_usd)
        self.limiter = TokenBucketLimiter(capacity=rate_capacity, refill_per_sec=rate_capacity)
        self.max_retries_per_provider = max_retries_per_provider
        self._circuits: dict[str, CircuitState] = {p.model_id: CircuitState() for p in providers}
        self._cache: dict[str, AIGatewayResponse] = {}
        self.traces: list[dict[str, Any]] = []

    def _sanitize_payload(self, obj: Any) -> Any:
        if isinstance(obj, str):
            cleaned, _ = sanitize_untrusted_text(obj)
            return cleaned
        if isinstance(obj, list):
            return [self._sanitize_payload(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self._sanitize_payload(v) for k, v in obj.items()}
        return obj

    def _cache_key(self, req: AIGatewayRequest) -> str:
        if req.idempotency_key:
            return f"idem:{req.tenant_id}:{req.idempotency_key}"
        raw = json.dumps(
            {
                "task": req.task_name,
                "schema": req.output_schema_name,
                "model": req.preferred_model,
                "payload": req.user_payload,
            },
            sort_keys=True,
            default=str,
        )
        return "hash:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def invoke(self, req: AIGatewayRequest) -> AIGatewayResponse:
        if self.budget.spent(req.tenant_id) >= self.budget.max_budget_usd:
            raise BudgetExceededError(f"Tenant {req.tenant_id} budget exhausted")
        if not self.limiter.allow():
            raise RateLimitExceededError("AI Gateway rate limit exceeded")

        ckey = self._cache_key(req)
        if ckey in self._cache:
            cached = self._cache[ckey]
            return cached.model_copy(update={"cache_hit": True, "request_id": req.request_id, "cost_usd": 0.0})

        clean_req = req.model_copy(update={"user_payload": self._sanitize_payload(req.user_payload)})
        candidates = self.router.rank_providers(clean_req)
        last_err: Exception | None = None
        total_attempts = 0
        failover_used = False

        for idx, prov in enumerate(candidates):
            circuit = self._circuits.setdefault(prov.model_id, CircuitState())
            if circuit.is_open():
                continue
            if idx > 0:
                failover_used = True
            for _attempt in range(self.max_retries_per_provider + 1):
                total_attempts += 1
                t0 = time.perf_counter()
                try:
                    parsed, p_tok, c_tok = prov.complete_structured(clean_req)
                    lat_ms = (time.perf_counter() - t0) * 1000.0
                    cost = (p_tok * prov.input_cost_per_1m + c_tok * prov.output_cost_per_1m) / 1_000_000.0
                    self.budget.check_and_add(req.tenant_id, cost)
                    circuit.record_success()
                    if self.memory:
                        self.memory.record_model_telemetry(
                            model_id=prov.model_id,
                            stage=req.task_name,
                            passed=True,
                            latency_ms=lat_ms,
                            cost_usd=cost,
                        )
                    resp = AIGatewayResponse(
                        request_id=req.request_id,
                        provider=prov.provider_kind,
                        model_id=prov.model_id,
                        parsed_output=parsed,
                        prompt_tokens=p_tok,
                        completion_tokens=c_tok,
                        cost_usd=round(cost, 6),
                        latency_ms=round(lat_ms, 3),
                        cache_hit=False,
                        failover_used=failover_used,
                        attempts=total_attempts,
                    )
                    self._cache[ckey] = resp
                    self.traces.append(
                        {
                            "request_id": req.request_id,
                            "tenant_id": req.tenant_id,
                            "model_id": prov.model_id,
                            "cost_usd": resp.cost_usd,
                            "latency_ms": resp.latency_ms,
                            "note": redact_secrets(req.task_name),
                        }
                    )
                    return resp
                except BudgetExceededError:
                    raise
                except Exception as exc:
                    last_err = exc
                    circuit.record_failure()
                    if self.memory:
                        self.memory.record_model_telemetry(
                            model_id=prov.model_id,
                            stage=req.task_name,
                            passed=False,
                            latency_ms=(time.perf_counter() - t0) * 1000.0,
                            cost_usd=0.0,
                        )

        if all(self._circuits[p.model_id].is_open() for p in candidates):
            raise CircuitOpenError(f"All provider circuits open; last error: {last_err}")
        raise RuntimeError(f"AI Gateway exhausted all providers/retries: {last_err}")

"""Data contracts and exceptions for the Multi-Provider AI Gateway."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from mie.data.schemas import StrictModel


class PaidApiAuthorizationError(PermissionError):
    """Raised when an external paid LLM adapter is invoked without MIE_ALLOW_PAID_API=1."""


class BudgetExceededError(RuntimeError):
    """Raised when a tenant or run exceeds its configured USD budget."""


class RateLimitExceededError(RuntimeError):
    """Raised when token-bucket rate limiting rejects a request."""


class CircuitOpenError(RuntimeError):
    """Raised when a provider circuit breaker is open due to consecutive failures."""


class ProviderKind(StrEnum):
    MOCK = "mock"
    GEMINI = "gemini"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OLLAMA_LOCAL = "ollama_local"


class TaskComplexity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AIGatewayRequest(StrictModel):
    request_id: str
    idempotency_key: str | None = None
    tenant_id: str = "shared_vcaa"
    project_id: str = "vce-mie"
    task_name: str
    complexity: TaskComplexity = TaskComplexity.MEDIUM
    priority: int = Field(default=1, ge=0, le=3)
    cache_policy: str = "reusable"
    fingerprint: dict[str, Any] | None = None
    system_prompt: str = ""
    user_payload: dict[str, Any] = Field(default_factory=dict)
    output_schema_name: str = "generic_json"
    preferred_model: str | None = None
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=64, le=16384)
    timeout_sec: float = Field(default=30.0, gt=0.1, le=120.0)


class AIGatewayResponse(StrictModel):
    request_id: str
    provider: ProviderKind
    model_id: str
    parsed_output: dict[str, Any]
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    cache_hit: bool = False
    failover_used: bool = False
    attempts: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

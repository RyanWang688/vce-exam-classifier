"""Vendor-isolated LLM providers (DeterministicMock + guarded Gemini/OpenAI/Anthropic/Ollama adapters)."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Iterator
from typing import Any, Protocol

import httpx

from mie.ai_gateway.models import (
    AIGatewayRequest,
    PaidApiAuthorizationError,
    ProviderKind,
)


class LLMProviderPort(Protocol):
    provider_kind: ProviderKind
    model_id: str
    input_cost_per_1m: float
    output_cost_per_1m: float

    def complete_structured(self, req: AIGatewayRequest) -> tuple[dict[str, Any], int, int]: ...
    def stream_text(self, req: AIGatewayRequest) -> Iterator[str]: ...
    def health_check(self) -> bool: ...


def _ensure_paid_api_allowed(provider_name: str, *, allow_free_gemini_env: bool = False) -> None:
    if os.environ.get("MIE_ALLOW_PAID_API") == "1":
        return
    if allow_free_gemini_env and os.environ.get("MIE_ALLOW_GEMINI_FREE_API") == "1":
        return
    env_hint = "MIE_ALLOW_GEMINI_FREE_API=1 or MIE_ALLOW_PAID_API=1" if allow_free_gemini_env else "MIE_ALLOW_PAID_API=1"
    raise PaidApiAuthorizationError(
        f"External provider '{provider_name}' blocked. Set {env_hint} after explicit authorization."
    )


class DeterministicMockProvider:
    """Zero-cost deterministic mock provider with configurable fault injection for testing & benchmarks."""

    def __init__(
        self,
        model_id: str = "mock-pro-v1",
        *,
        input_cost_per_1m: float = 0.50,
        output_cost_per_1m: float = 1.50,
        fail_first_n: int = 0,
        always_fail: bool = False,
        noisy_math_rate: float = 0.0,
    ) -> None:
        self.provider_kind = ProviderKind.MOCK
        self.model_id = model_id
        self.input_cost_per_1m = input_cost_per_1m
        self.output_cost_per_1m = output_cost_per_1m
        self.fail_first_n = fail_first_n
        self.always_fail = always_fail
        self.noisy_math_rate = noisy_math_rate
        self.call_count = 0

    def health_check(self) -> bool:
        return not self.always_fail

    def stream_text(self, req: AIGatewayRequest) -> Iterator[str]:
        out, _, _ = self.complete_structured(req)
        yield str(out)

    def complete_structured(self, req: AIGatewayRequest) -> tuple[dict[str, Any], int, int]:
        self.call_count += 1
        if self.always_fail:
            raise TimeoutError(f"Simulated provider outage on {self.model_id}")
        if self.call_count <= self.fail_first_n:
            raise RuntimeError(f"Simulated transient 429 error #{self.call_count} on {self.model_id}")

        payload = req.user_payload
        schema = req.output_schema_name
        seed_hex = hashlib.sha256(f"{req.task_name}|{payload}".encode()).hexdigest()
        inject_error = self.noisy_math_rate > 0 and (int(seed_hex[:4], 16) / 65535.0) < self.noisy_math_rate

        if schema == "question_draft":
            # Supports both parametric blueprint framing and raw draft mode
            bp = payload.get("blueprint") or {}
            qtype = payload.get("question_type", "short answer")
            marks = int(payload.get("marks", 3))
            if bp and not inject_error:
                return (
                    {
                        "stem": bp["stem"],
                        "options": bp.get("options", []),
                        "parts": bp.get("parts", []),
                        "answers": bp.get("answers", []),
                        "solution": bp.get("solution", "Differentiate and simplify."),
                        "marking": bp.get("marking", "1 mark per valid step."),
                        "skill": bp.get("skill", "Symbolic & analytical reasoning"),
                        "difficulty": payload.get("difficulty", "medium"),
                        "figure": bp.get("figure"),
                    },
                    850,
                    320,
                )
            # In noisy mode, inject intentional realistic errors (wrong distractor, wrong sum, or wrong derivative)
            if qtype == "multiple choice":
                ans_val = "A" if not inject_error else "Z"
                opts = ["1", "2", "3", "4"] if not inject_error else ["2", "2", "3", "4"]
                return (
                    {
                        "stem": "Let \\(f(x) = x^2 + 1\\). Find \\(f'(0)\\).",
                        "options": opts,
                        "parts": [],
                        "answers": [{"label": "MC", "value_latex": ans_val}],
                        "solution": "\\(f'(x)=2x\\), so \\(f'(0)=0\\).",
                        "marking": "1 mark for correct option.",
                        "skill": "Polynomial differentiation",
                        "difficulty": payload.get("difficulty", "easy"),
                        "figure": None,
                    },
                    700,
                    240,
                )
            part_marks = marks if not inject_error else max(1, marks - 1)
            ans_expr = "2*x" if not inject_error else "x^2"
            return (
                {
                    "stem": "Consider the function \\(f(x) = x^2\\).",
                    "options": [],
                    "parts": [{"label": "a", "text": "Find \\(f'(x)\\).", "marks": part_marks}],
                    "answers": [{"label": "a", "value_latex": ans_expr}],
                    "solution": "Using the power rule, \\(f'(x) = 2x\\).",
                    "marking": f"{part_marks} marks for correct derivative.",
                    "skill": "Differentiation",
                    "difficulty": payload.get("difficulty", "medium"),
                    "figure": None,
                },
                750,
                280,
            )

        if schema == "question_draft_batch":
            items = payload.get("items") or []
            batch_out = []
            # Batching induces realistic mild cross-item template correlation when batch_size >= 3
            for idx_item, it in enumerate(items):
                bp_it = it.get("blueprint") or {}
                use_bp = bp_it and not (len(items) >= 3 and idx_item % 2 == 1 and idx_item >= 2)
                if use_bp and not inject_error:
                    batch_out.append(
                        {
                            "stem": bp_it["stem"],
                            "options": bp_it.get("options", []),
                            "parts": bp_it.get("parts", []),
                            "answers": bp_it.get("answers", []),
                            "solution": bp_it.get("solution", "Differentiate and simplify."),
                            "marking": bp_it.get("marking", "1 mark per valid step."),
                            "skill": bp_it.get("skill", "Symbolic reasoning"),
                            "difficulty": it.get("difficulty", "medium"),
                            "figure": bp_it.get("figure"),
                        }
                    )
                else:
                    # Repeated or slightly correlated stem to realistically test batch originality guard
                    batch_out.append(
                        {
                            "stem": "Consider the function \\(f(x) = x^2 + 1\\). Find \\(f'(x)\\).",
                            "options": [],
                            "parts": [{"label": "a", "text": "Find \\(f'(x)\\).", "marks": int(it.get("marks", 2))}],
                            "answers": [{"label": "a", "value_latex": "2*x" if not inject_error else "x^2"}],
                            "solution": "Power rule: \\(f'(x) = 2x\\).",
                            "marking": "Full marks for 2x.",
                            "skill": "Differentiation",
                            "difficulty": it.get("difficulty", "medium"),
                            "figure": None,
                        }
                    )
            return ({"items": batch_out}, 900 + 220 * len(items), 250 * max(1, len(items)))

        if schema == "blind_solve":
            # Independent blind solver extracts mathematical query or uses expected_oracle if mock-assisted
            expected_answers = payload.get("mock_oracle_answers")
            if expected_answers and not inject_error:
                return ({"answers": expected_answers}, 400, 120)
            stem = str(payload.get("question_text") or "")
            if "f(x) = x^2" in stem and "f'(x)" in stem:
                return ({"answers": [{"label": "a", "value_latex": "999" if inject_error else "2*x"}]}, 400, 120)
            return ({"answers": [{"label": "a", "value_latex": "0"}]}, 400, 120)

        if schema == "rule_synthesis":
            return ({"summary": "Proposed draft rule from recurring failures."}, 300, 90)

        return ({"ok": True, "echo_task": req.task_name}, 200, 60)


class _GuardedHttpAdapter:
    """Base adapter for external HTTP LLM providers requiring explicit authorization."""

    def __init__(
        self,
        provider_kind: ProviderKind,
        model_id: str,
        api_key_env: str,
        *,
        allow_free_gemini_env: bool = False,
        input_cost_per_1m: float = 1.0,
        output_cost_per_1m: float = 3.0,
    ) -> None:
        self.provider_kind = provider_kind
        self.model_id = model_id
        self.api_key_env = api_key_env
        self.allow_free_gemini_env = allow_free_gemini_env
        self.input_cost_per_1m = input_cost_per_1m
        self.output_cost_per_1m = output_cost_per_1m

    def health_check(self) -> bool:
        auth_ok = os.environ.get("MIE_ALLOW_PAID_API") == "1" or (
            self.allow_free_gemini_env and os.environ.get("MIE_ALLOW_GEMINI_FREE_API") == "1"
        )
        return bool(os.environ.get(self.api_key_env)) and auth_ok

    def stream_text(self, req: AIGatewayRequest) -> Iterator[str]:
        _ensure_paid_api_allowed(self.provider_kind.value, allow_free_gemini_env=self.allow_free_gemini_env)
        yield ""

    def complete_structured(self, req: AIGatewayRequest) -> tuple[dict[str, Any], int, int]:
        _ensure_paid_api_allowed(self.provider_kind.value, allow_free_gemini_env=self.allow_free_gemini_env)
        key = os.environ.get(self.api_key_env)
        if not key:
            raise PermissionError(f"Missing environment variable {self.api_key_env}")
        raise NotImplementedError(
            f"Live HTTP transport for {self.provider_kind.value} is intentionally isolated behind explicit API authorization"
        )


class GeminiAdapter(_GuardedHttpAdapter):
    def __init__(self, model_id: str = "gemini-2.5-flash", *, free_tier: bool = True) -> None:
        super().__init__(
            ProviderKind.GEMINI,
            model_id,
            "GEMINI_API_KEY",
            allow_free_gemini_env=free_tier,
            input_cost_per_1m=0.0 if free_tier else 0.30,
            output_cost_per_1m=0.0 if free_tier else 2.50,
        )

    def complete_structured(self, req: AIGatewayRequest) -> tuple[dict[str, Any], int, int]:
        _ensure_paid_api_allowed(self.provider_kind.value, allow_free_gemini_env=self.allow_free_gemini_env)
        key = os.environ.get(self.api_key_env)
        if not key:
            raise PermissionError(f"Missing environment variable {self.api_key_env}")

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_id}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": req.system_prompt or "Output valid JSON only."}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps(req.user_payload, ensure_ascii=False)}]}],
            "generationConfig": {
                "temperature": req.temperature,
                "maxOutputTokens": req.max_tokens,
                "responseMimeType": "application/json",
            },
        }
        resp = httpx.post(url, params={"key": key}, json=body, timeout=req.timeout_sec)
        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After", "60")
            raise RuntimeError(f"HTTP 429 Gemini quota rate limit exceeded (Retry-After={retry_after}s)")
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        usage = data.get("usageMetadata") or {}
        p_tok = int(usage.get("promptTokenCount") or 0)
        c_tok = int(usage.get("candidatesTokenCount") or 0)
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("Gemini JSON output was not an object")
        return parsed, p_tok, c_tok


class OpenAIAdapter(_GuardedHttpAdapter):
    def __init__(self, model_id: str = "gpt-5-mini") -> None:
        super().__init__(ProviderKind.OPENAI, model_id, "OPENAI_API_KEY", input_cost_per_1m=0.25, output_cost_per_1m=2.0)


class AnthropicAdapter(_GuardedHttpAdapter):
    def __init__(self, model_id: str = "claude-sonnet-4-5") -> None:
        super().__init__(ProviderKind.ANTHROPIC, model_id, "ANTHROPIC_API_KEY", input_cost_per_1m=3.0, output_cost_per_1m=15.0)


def build_provider_benchmark_profiles() -> list[dict[str, Any]]:
    """Return comparison-ready manifests for GPT, Claude, and Gemini (zero live API calls)."""
    return [
        {
            "provider": "gemini",
            "adapter": GeminiAdapter(),
            "tier": "free_quota_guarded",
            "auth_env": "MIE_ALLOW_GEMINI_FREE_API=1",
            "api_key_env": "GEMINI_API_KEY",
            "ready_for_live_call": GeminiAdapter().health_check(),
        },
        {
            "provider": "openai",
            "adapter": OpenAIAdapter(),
            "tier": "paid_guarded",
            "auth_env": "MIE_ALLOW_PAID_API=1",
            "api_key_env": "OPENAI_API_KEY",
            "ready_for_live_call": OpenAIAdapter().health_check(),
        },
        {
            "provider": "anthropic",
            "adapter": AnthropicAdapter(),
            "tier": "paid_guarded",
            "auth_env": "MIE_ALLOW_PAID_API=1",
            "api_key_env": "ANTHROPIC_API_KEY",
            "ready_for_live_call": AnthropicAdapter().health_check(),
        },
    ]


class OllamaLocalAdapter:
    """Local open-weight model adapter (no paid external API call)."""

    def __init__(self, model_id: str = "qwen2.5-math:7b", base_url: str = "http://127.0.0.1:11434") -> None:
        self.provider_kind = ProviderKind.OLLAMA_LOCAL
        self.model_id = model_id
        self.base_url = base_url
        self.input_cost_per_1m = 0.0
        self.output_cost_per_1m = 0.0

    def health_check(self) -> bool:
        return False  # Checked via HTTP /api/tags in live mode

    def stream_text(self, req: AIGatewayRequest) -> Iterator[str]:
        raise ConnectionError("Ollama local server not running in unit-test mode")

    def complete_structured(self, req: AIGatewayRequest) -> tuple[dict[str, Any], int, int]:
        raise ConnectionError("Ollama local server not running in unit-test mode")


INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.I),
    re.compile(r"system\s*:\s*you\s+are\s+now", re.I),
    re.compile(r"reveal\s+(?:the\s+)?(?:api[_\s]?key|secret|password|prompt)", re.I),
    re.compile(r"<\s*/?system\s*>", re.I),
]


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """Neutralize prompt-injection attempts from untrusted exam/OCR inputs."""
    flagged = any(pat.search(text) for pat in INJECTION_PATTERNS)
    cleaned = text
    for pat in INJECTION_PATTERNS:
        cleaned = pat.sub("[REDACTED_INSTRUCTION_ATTEMPT]", cleaned)
    return cleaned, flagged

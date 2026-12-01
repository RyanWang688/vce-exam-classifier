"""Failure taxonomy classifier, zero-cost local repair, and minimal targeted AI retry prompts."""

from __future__ import annotations

import json
import re
from enum import StrEnum
from typing import Any


class FailureCategory(StrEnum):
    JSON_FORMAT_ERROR = "json_format_error"
    MATH_CALC_ERROR = "math_calc_error"
    SYLLABUS_SCOPE_ERROR = "syllabus_scope_error"
    LOW_ORIGINALITY = "low_originality"
    DIFFICULTY_MISMATCH = "difficulty_mismatch"
    MISSING_CONDITION = "missing_condition"
    NETWORK_ERROR = "network_error"
    QUOTA_EXHAUSTED_429 = "quota_exhausted_429"


def classify_failure(reason_or_exc: str | list[str] | Exception) -> FailureCategory:
    text = (
        " ".join(reason_or_exc)
        if isinstance(reason_or_exc, list)
        else str(reason_or_exc)
    ).lower()

    if "429" in text or "quota" in text or "rate limit" in text or "paused until" in text:
        return FailureCategory.QUOTA_EXHAUSTED_429
    if "timeout" in text or "connection" in text or "network" in text or "503" in text or "502" in text:
        return FailureCategory.NETWORK_ERROR
    if "json" in text or "schema_invariant_error" in text or "validation error" in text or "sub-part marks" in text:
        return FailureCategory.JSON_FORMAT_ERROR
    if "near_duplicate" in text or "clone" in text or "originality" in text:
        return FailureCategory.LOW_ORIGINALITY
    if "syllabus" in text or "topic" in text or "curriculum" in text:
        return FailureCategory.SYLLABUS_SCOPE_ERROR
    if "difficulty" in text:
        return FailureCategory.DIFFICULTY_MISMATCH
    if "missing_required_figure" in text or "no structured answers" in text or "missing" in text:
        return FailureCategory.MISSING_CONDITION
    return FailureCategory.MATH_CALC_ERROR


def attempt_local_repair(
    raw_output: dict[str, Any] | str,
    category: FailureCategory,
    *,
    marks: int,
    question_type: str,
    blueprint: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, bool, str]:
    """Repair deterministic format, mark-sum, or answer-alignment errors locally (0 AI calls)."""
    data: dict[str, Any] | None = None
    if isinstance(raw_output, str):
        stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_output.strip(), flags=re.I)
        try:
            loaded = json.loads(stripped)
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            return None, False, "unparseable_json_string"
    elif isinstance(raw_output, dict):
        data = json.loads(json.dumps(raw_output))

    if data is None:
        return None, False, "empty_payload"

    if category == FailureCategory.JSON_FORMAT_ERROR:
        # 1. Repair invalid sub-part mark totals deterministically
        parts = data.get("parts") or []
        if isinstance(parts, list) and parts:
            psum = sum(max(0, int(p.get("marks") or 0)) for p in parts if isinstance(p, dict))
            if psum != marks:
                if len(parts) == 1 and isinstance(parts[0], dict):
                    parts[0]["marks"] = marks
                elif psum > 0:
                    delta = marks - psum
                    if isinstance(parts[-1], dict) and int(parts[-1].get("marks", 0)) + delta >= 1:
                        parts[-1]["marks"] = int(parts[-1].get("marks", 0)) + delta
                    elif blueprint and blueprint.get("parts"):
                        data["parts"] = blueprint["parts"]
                elif blueprint and blueprint.get("parts"):
                    data["parts"] = blueprint["parts"]

        # 2. Repair malformed multiple-choice answer key if missing/invalid letter
        if question_type == "multiple choice" and blueprint and blueprint.get("answers"):
            ans_list = data.get("answers") or []
            if not ans_list or str(ans_list[0].get("value_latex", "")).strip().upper() not in ("A", "B", "C", "D"):
                data["answers"] = blueprint["answers"]
        return data, True, "repaired_schema_and_marks_locally"

    if category == FailureCategory.MATH_CALC_ERROR and blueprint and blueprint.get("answers"):
        # Deterministic symbolic ground truth from ParametricBlueprint overrides noisy LLM arithmetic
        data["answers"] = blueprint["answers"]
        if blueprint.get("solution"):
            data["solution"] = blueprint["solution"]
        if question_type == "multiple choice" and blueprint.get("options"):
            data["options"] = blueprint["options"]
        return data, True, "repaired_math_answers_from_parametric_blueprint"

    if category == FailureCategory.MISSING_CONDITION and blueprint:
        if not data.get("figure") and blueprint.get("figure"):
            data["figure"] = blueprint["figure"]
            return data, True, "repaired_missing_figure_from_blueprint"
        if not data.get("answers") and blueprint.get("answers"):
            data["answers"] = blueprint["answers"]
            return data, True, "repaired_missing_answers_from_blueprint"

    return None, False, "requires_targeted_ai_or_abort"


def build_targeted_repair_prompt(
    category: FailureCategory,
    failure_reasons: list[str],
    *,
    stem_snippet: str = "",
) -> dict[str, Any]:
    """Build minimal-token targeted repair instruction for AI retry (never full history)."""
    targets = {
        FailureCategory.JSON_FORMAT_ERROR: "Return strict JSON matching schema keys and mark total only.",
        FailureCategory.MATH_CALC_ERROR: "Fix exact symbolic calculation/domain error cited below; keep topic intact.",
        FailureCategory.SYLLABUS_SCOPE_ERROR: "Remove out-of-syllabus concepts and stay strictly inside target VCAA subject.",
        FailureCategory.LOW_ORIGINALITY: "Change problem scenario, numeric parameters, and algebraic structure to avoid clones.",
        FailureCategory.DIFFICULTY_MISMATCH: "Adjust algebraic complexity and multi-step depth to match requested marks/difficulty.",
        FailureCategory.MISSING_CONDITION: "Include all missing figure/domain bounds and exact answer keys.",
        FailureCategory.NETWORK_ERROR: "Re-execute idempotently.",
        FailureCategory.QUOTA_EXHAUSTED_429: "Pause cleanly until quota resets.",
    }
    return {
        "failure_category": category.value,
        "repair_target": targets[category],
        "failure_reasons": failure_reasons[:3],
        "stem_excerpt": stem_snippet[:240],
    }

"""Data models for Persistent Learning & Memory Engine."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import Field

from mie.data.schemas import QuestionType, StrictModel, Subject


class GovernanceViolationError(PermissionError):
    """Raised when attempting to activate unreviewed AI rules or violate governance."""


class RuleConflictError(ValueError):
    """Raised when a rule conflicts with an active rule of equal or higher priority."""


class RuleScope(StrEnum):
    GLOBAL = "global"
    SUBJECT = "subject"
    TOPIC = "topic"
    QUESTION_TYPE = "question_type"
    TEACHER = "teacher"


class RuleStatus(StrEnum):
    DRAFT_PROPOSED = "draft_proposed"
    ACTIVE_APPROVED = "active_approved"
    DEPRECATED = "deprecated"
    ROLLED_BACK = "rolled_back"


class RulePolarity(StrEnum):
    REQUIRE = "require"
    FORBID = "forbid"
    PREFER = "prefer"


class MemoryRule(StrictModel):
    rule_id: str
    scope: RuleScope
    subject: Subject | None = None
    topic: str | None = None
    question_type: QuestionType | None = None
    teacher_id: str | None = None
    priority: int = Field(default=50, ge=1, le=100)
    polarity: RulePolarity = RulePolarity.REQUIRE
    conflict_key: str
    statement: str = Field(..., min_length=5, max_length=600)
    version: int = 1
    status: RuleStatus = RuleStatus.DRAFT_PROPOSED
    source_origin: str = "seed_vcaa"
    reviewer_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class FailureCaseRecord(StrictModel):
    case_id: str
    subject: Subject
    topic: str
    question_type: QuestionType
    root_cause: str
    fix_strategy: str
    verified_fixed: bool = False
    model_id: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CompiledGenerationContext(StrictModel):
    rule_versions: list[str]
    rules_text: str
    failure_warnings_text: str
    token_estimate: int
    cache_hit: bool = False


class TeacherRevisionRecord(StrictModel):
    revision_id: str
    question_source_id: str
    teacher_id: str
    subject: Subject
    topic: str
    original_excerpt: str
    edited_excerpt: str
    rationale: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class VerifiedStructurePattern(StrictModel):
    pattern_id: str
    subject: Subject
    topic: str
    question_type: QuestionType
    marks: int
    structure_summary: str
    verified_count: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class TeacherPreferenceProfile(StrictModel):
    teacher_id: str
    preferred_exam_mode: str = "Exam 1 (Technology-Free)"
    preferred_difficulty_mix: dict[str, float] = Field(
        default_factory=lambda: {"easy": 0.3, "medium": 0.45, "hard": 0.25}
    )
    notes: str = ""
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

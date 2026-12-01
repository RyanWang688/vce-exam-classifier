"""Canonical v3 data contracts for questions, papers, verification, and provenance."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class DatasetLeakageError(PermissionError):
    """Raised when non-evaluation code attempts to read sealed holdout/blind-test splits."""


class Subject(StrEnum):
    MATHEMATICAL_METHODS = "Mathematical Methods"
    SPECIALIST_MATHEMATICS = "Specialist Mathematics"
    GENERAL_MATHEMATICS = "General Mathematics"
    FURTHER_MATHEMATICS = "Further Mathematics"
    FOUNDATION_MATHEMATICS = "Foundation Mathematics"
    CHEMISTRY = "Chemistry"
    PHYSICS = "Physics"
    BIOLOGY = "Biology"
    OTHER = "Other"


class Unit(StrEnum):
    UNIT_1_2 = "Unit 1/2"
    UNIT_3_4 = "Unit 3/4"


class QuestionType(StrEnum):
    MULTIPLE_CHOICE = "multiple choice"
    SHORT_ANSWER = "short answer"
    EXTENDED_RESPONSE = "extended response"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class DatasetSplit(StrEnum):
    DEV = "dev"
    VAL = "val"
    HOLDOUT_SEALED = "holdout_sealed"
    BLIND_EXTERNAL_SEALED = "blind_external_sealed"
    SYNTHETIC_BENCHMARK = "synthetic_benchmark"
    PRODUCTION = "production"


SEALED_SPLITS = frozenset({DatasetSplit.HOLDOUT_SEALED, DatasetSplit.BLIND_EXTERNAL_SEALED})


class QualityTier(StrEnum):
    RAW_PARSED = "raw_parsed"
    AUTO_VERIFIED = "auto_verified"
    PENDING_TEACHER_REVIEW = "pending_teacher_review"
    TEACHER_APPROVED = "teacher_approved"
    GOLD_GROUND_TRUTH = "gold_ground_truth"
    REJECTED = "rejected"


class VerificationEpistemicStatus(StrEnum):
    PROVED_CORRECT = "proved_correct"
    PROVED_INCORRECT = "proved_incorrect"
    NUMERICALLY_PLAUSIBLE_UNPROVED = "numerically_plausible_unproved"
    UNVERIFIABLE = "unverifiable"


class OriginType(StrEnum):
    EXAM_PARSED = "exam_parsed"
    AI_GENERATED = "ai_generated"
    HUMAN_AUTHORED = "human_authored"
    SYNTHETIC = "synthetic"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MathExpressionRecord(StrictModel):
    raw_latex: str = Field(..., min_length=1, max_length=4096)
    canonical_latex: str | None = None
    sympy_srepr: str | None = None
    operator_signature: list[str] = Field(default_factory=list)
    variables: list[str] = Field(default_factory=list)
    parse_ok: bool = False
    parse_error: str | None = None


class MarkingStep(StrictModel):
    step: str = Field(..., min_length=1)
    marks: int = Field(..., ge=0)
    criterion: str = ""


class AnswerSpec(StrictModel):
    label: str = Field(..., min_length=1, max_length=32)
    value_latex: str = Field(..., min_length=1, max_length=4096)
    canonical_expr: str | None = None
    numeric_approx: float | None = None
    tolerance: float = Field(default=1e-6, gt=0)
    units: str | None = None
    domain_condition: str | None = None


class SubPart(StrictModel):
    label: str = Field(..., min_length=1, max_length=32)
    text: str = ""
    marks: int = Field(..., ge=0)
    topic_override: str | None = None
    answer: AnswerSpec | None = None
    marking_steps: list[MarkingStep] = Field(default_factory=list)


class FigureCurve(StrictModel):
    expr: str = Field(..., min_length=1, max_length=512)
    from_x: float | None = Field(default=None, alias="from")
    to_x: float | None = Field(default=None, alias="to")
    label: str | None = None
    dashed: bool = False

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class FigurePoint(StrictModel):
    x: float
    y: float
    label: str | None = None
    open: bool = False


class FigureSpec(StrictModel):
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    x_label: str = "x"
    y_label: str = "y"
    functions: list[FigureCurve] = Field(default_factory=list)
    points: list[FigurePoint] = Field(default_factory=list)
    vertical: list[float] = Field(default_factory=list)
    horizontal: list[float] = Field(default_factory=list)

    @model_validator(mode="after")
    def _bounds_valid(self) -> FigureSpec:
        if not (self.x_max > self.x_min and self.y_max > self.y_min):
            raise ValueError("Figure axis bounds must satisfy x_max > x_min and y_max > y_min")
        return self


class Provenance(StrictModel):
    origin_type: OriginType
    paper_id: str | None = None
    file_sha256: str | None = None
    source_label: str = ""
    publisher: str | None = None
    year: int | None = Field(default=None, ge=1980, le=2035)
    paper_type: str | None = None
    adapted_from: str | None = None
    based_on_ids: list[str] = Field(default_factory=list)
    generator_run_id: str | None = None
    spec_rule_versions: list[str] = Field(default_factory=list)
    model_id: str | None = None
    created_by: str = "system"
    reviewed_by: str | None = None
    tenant_id: str = "shared_vcaa"


class CanonicalQuestion(StrictModel):
    schema_version: Literal["3.0"] = "3.0"
    source_id: str = Field(..., min_length=1, max_length=256)
    subject: Subject
    unit: Unit = Unit.UNIT_3_4
    topic: str = Field(..., min_length=1, max_length=256)
    alternative_topics: list[str] = Field(default_factory=list)
    question_type: QuestionType
    marks: int = Field(..., ge=0)
    difficulty: Difficulty | None = None
    difficulty_source: str | None = None
    facility: float | None = Field(default=None, ge=0.0, le=1.0)
    stem: str = ""
    options: list[str] = Field(default_factory=list)
    parts: list[SubPart] = Field(default_factory=list)
    answers: list[AnswerSpec] = Field(default_factory=list)
    solution: str = ""
    marking: str = ""
    skill: str = ""
    figure: FigureSpec | None = None
    math_expressions: list[MathExpressionRecord] = Field(default_factory=list)
    split_set: DatasetSplit = DatasetSplit.DEV
    quality_tier: QualityTier = QualityTier.RAW_PARSED
    verification_status: VerificationEpistemicStatus = VerificationEpistemicStatus.UNVERIFIABLE
    marks_mismatch: bool = False
    provenance: Provenance
    content_hash: str | None = None
    snapshot_asset: str | None = None
    legacy_passthrough: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def _validate_invariants(self) -> CanonicalQuestion:
        if self.question_type == QuestionType.MULTIPLE_CHOICE:
            if self.quality_tier != QualityTier.RAW_PARSED and len(self.options) < 4:
                raise ValueError("Multiple-choice questions require at least 4 options")
            if self.answers:
                mc_ans = next((a for a in self.answers if a.label.upper() == "MC"), None)
                if mc_ans:
                    letter = mc_ans.value_latex.strip().upper()
                    if len(letter) != 1 or not ("A" <= letter <= "E"):
                        raise ValueError(f"Invalid MC answer letter: {mc_ans.value_latex}")
                    if self.options and (ord(letter) - 65) >= len(self.options):
                        raise ValueError(f"MC answer {letter} out of range for {len(self.options)} options")

        if self.parts and not self.marks_mismatch and self.quality_tier != QualityTier.RAW_PARSED:
            part_sum = sum(p.marks for p in self.parts)
            if part_sum != self.marks:
                raise ValueError(
                    f"Sub-part marks sum ({part_sum}) must equal total marks ({self.marks})"
                )

        if self.provenance.origin_type == OriginType.AI_GENERATED and self.quality_tier == QualityTier.TEACHER_APPROVED:
            if not self.provenance.reviewed_by:
                raise ValueError("AI-generated questions cannot be teacher_approved without reviewed_by")
            if self.verification_status == VerificationEpistemicStatus.PROVED_INCORRECT:
                raise ValueError("Questions proved mathematically incorrect cannot be teacher_approved")

        return self


class PaperAttachment(StrictModel):
    kind: Literal["solutions", "examination_report", "marking_guide", "other"]
    asset_id: str
    file_name: str


class CanonicalPaper(StrictModel):
    schema_version: Literal["3.0"] = "3.0"
    paper_id: str = Field(..., min_length=1, max_length=256)
    subject: Subject
    unit: Unit = Unit.UNIT_3_4
    year: int | None = Field(default=None, ge=1980, le=2035)
    publisher: str | None = None
    paper_title: str = ""
    paper_type: str | None = None
    kind: Literal["exam", "solutions", "report", "other"] = "exam"
    file_name: str = ""
    file_type: str = "pdf"
    file_sha256: str | None = None
    split_set: DatasetSplit = DatasetSplit.DEV
    tenant_id: str = "shared_vcaa"
    question_ids: list[str] = Field(default_factory=list)
    attachments: list[PaperAttachment] = Field(default_factory=list)
    source_assets: list[str] = Field(default_factory=list)
    legacy_passthrough: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AuditLogEntry(StrictModel):
    seq: int = 0
    timestamp: datetime = Field(default_factory=utc_now)
    actor_id: str
    tenant_id: str
    action: str
    resource_id: str
    details: dict[str, Any] = Field(default_factory=dict)
    prev_hash: str = ""
    entry_hash: str = ""

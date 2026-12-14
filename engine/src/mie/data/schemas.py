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


class UsagePermissionTier(StrEnum):
    """Granular, policy-enforced usage permission levels decoupled from extraction confidence."""

    ARCHIVE_ONLY = "archive_only"
    DEV_DIAGNOSTIC = "dev_diagnostic"
    PENDING_HUMAN_REVIEW = "pending_human_review"
    PENDING_SEMANTIC_VERIFICATION = "pending_semantic_verification"
    VERIFIED_MATH_CONTENT = "verified_math_content"
    VERIFIED_ANSWERS = "verified_answers"
    HIGH_TRUST_GENERATION_REF = "high_trust_generation_ref"
    TEACHER_APPROVED_CURATED = "teacher_approved_curated"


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


class SourceFidelityEvidence(StrictModel):
    """Upstream source-document fidelity certification evidence."""

    status: Literal["not_verified", "verified", "failed", "undeterminable"] = "not_verified"
    method: str | None = None
    scope: str | None = None
    evidence_ref: str | None = None


class VerificationEvidenceBundle(StrictModel):
    """9-dimensional decoupled verification evidence state for fail-closed admission."""

    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    warning_free: bool = False
    latex_syntax_ok: bool = False
    structure_valid: bool | None = None
    source_fidelity: SourceFidelityEvidence = Field(default_factory=SourceFidelityEvidence)
    semantics_status: Literal["not_assessed", "verified", "failed"] = "not_assessed"
    answers_status: Literal["not_assessed", "verified", "failed"] = "not_assessed"
    teacher_review_status: Literal["not_assessed", "approved", "rejected"] = "not_assessed"
    uncertainty_flags: list[str] = Field(default_factory=list)
    titan_evidence_status: Literal["known_defect", "insufficient_evidence", "not_verified", "unprovided"] = "unprovided"
    titan_defects: list[str] = Field(default_factory=list)
    contract_version: str = "legacy-bank/v2"
    policy_version: str = "admission-v1.0"
    kb_eligible_legacy_hint: bool | None = None


class FormulaCandidateEvidence(StrictModel):
    """Preserved upstream/OCR/MFR candidate for hybrid math recognition without silent substitution."""

    candidate_id: str = Field(..., min_length=1, max_length=256)
    source_kind: Literal["text-layer", "glyph_runs", "ocr", "pix2text_mfr", "omml", "other"] = "text-layer"
    route: str | None = None
    latex: str = ""
    raw_payload: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    font_decoding_evidence: dict[str, Any] = Field(default_factory=dict)
    producer: dict[str, Any] = Field(default_factory=dict)
    glyph_verification: dict[str, Any] = Field(default_factory=dict)
    spatial_bbox: dict[str, Any] | None = None
    renders_syntax_ok: bool = False
    math_ir_parse_ok: bool = False
    structural_hash: str = ""
    degeneracy_flags: list[str] = Field(default_factory=list)


class FormulaEvidenceRecord(StrictModel):
    """Formula-level provenance, MathIR lowering, multi-candidate evidence, and verification chain."""

    formula_id: str = Field(..., min_length=1, max_length=256)
    occurrence_id: str | None = None
    source_anchor: str | None = None
    content_fingerprint: str | None = None
    structural_fingerprint: str | None = None
    localisation: dict[str, Any] | None = None
    extraction_meta: dict[str, Any] = Field(default_factory=dict)
    record_id: str = Field(..., min_length=1, max_length=256)
    document_id: str = ""
    split_set: DatasetSplit = DatasetSplit.DEV
    in_part: str = "stem"
    index_in_text: int = 0
    page_numbers: list[int] = Field(default_factory=list)
    crop_regions: list[dict[str, Any]] = Field(default_factory=list)
    source_kind: Literal["text-layer", "ocr", "docx", "mixed", "synthetic"] = "text-layer"
    raw_source: Literal["none", "omml", "glyph_runs"] = "none"
    ocr_raw: str | None = None
    omml_raw: str | None = None
    latex_extracted: str = ""
    latex_normalized: str = ""
    canonical_latex: str = ""
    math_ast_sexpr: str = ""
    structural_hash: str = ""
    math_object_kind: str = ""
    variables: list[str] = Field(default_factory=list)
    domain_str: str = ""
    assumptions: list[str] = Field(default_factory=list)
    units: str = ""
    conversion_loss_flags: list[str] = Field(default_factory=list)
    renders_syntax_ok: bool = False
    structure_valid: bool | None = None
    source_fidelity_status: str = "not_verified"
    semantic_parse_ok: bool = False
    diagnostic_category: str = ""
    epistemic_status: VerificationEpistemicStatus = VerificationEpistemicStatus.UNVERIFIABLE
    uncertainty_flags: list[str] = Field(default_factory=list)
    candidates: list[FormulaCandidateEvidence] = Field(default_factory=list)
    candidate_conflict: bool = False
    candidate_agreement_status: Literal["single_source", "agreed", "conflicting", "unverified"] = "single_source"
    selection_rationale: str = ""
    uncertainty_reasons: list[str] = Field(default_factory=list)
    contract_version: str = "question-record/v1.1"
    engine_version: str = "mie-phase4c"
    semantic_version: str = "mathir-v2.2"
    verification_version: str = "verifier-v2.2"
    bound_content_fingerprint: str | None = None
    evidence_stale: bool = False
    # Contract v1.2 (proposal) revocation / supersession — optional, fail-closed when revoked
    revoked: bool = False
    revocation_reason: str | None = None
    supersedes_occurrence_id: str | None = None
    superseded_by_occurrence_id: str | None = None

    @property
    def unusable_evidence_reasons(self) -> list[str]:
        reasons = []
        if self.revoked:
            reasons.append("formula_evidence_revoked")
        if self.evidence_stale:
            reasons.append("formula_evidence_stale")
        if self.candidate_conflict:
            reasons.append("formula_candidate_conflict")
        return reasons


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
    usage_tier: UsagePermissionTier = UsagePermissionTier.PENDING_HUMAN_REVIEW
    input_type: str = "vce"
    retrievable: bool = True
    admitted_for_generation: bool = False
    verification_status: VerificationEpistemicStatus = VerificationEpistemicStatus.UNVERIFIABLE
    verification_evidence: VerificationEvidenceBundle = Field(default_factory=VerificationEvidenceBundle)
    formula_records: list[FormulaEvidenceRecord] = Field(default_factory=list)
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

        # Hard fail-closed bounds across sealed/archive/non-dev scopes
        if self.split_set in SEALED_SPLITS or self.input_type != "vce" or self.quality_tier == QualityTier.REJECTED:
            self.admitted_for_generation = False
            if self.split_set in SEALED_SPLITS or self.input_type != "vce":
                self.retrievable = False
                if self.input_type != "vce":
                    self.usage_tier = UsagePermissionTier.ARCHIVE_ONLY
        elif self.split_set != DatasetSplit.DEV and self.split_set != DatasetSplit.PRODUCTION:
            # Validation & benchmark splits may be evaluated but never enter generation RAG
            self.admitted_for_generation = False
        elif (
            self.provenance.origin_type in (OriginType.HUMAN_AUTHORED, OriginType.SYNTHETIC, OriginType.AI_GENERATED)
            and self.verification_evidence.contract_version == "legacy-bank/v2"
            and self.quality_tier in (QualityTier.GOLD_GROUND_TRUTH, QualityTier.TEACHER_APPROVED, QualityTier.AUTO_VERIFIED)
        ):
            # Explicitly constructed non-exam fixtures/teacher-authored items
            self.admitted_for_generation = True
            if self.usage_tier == UsagePermissionTier.PENDING_HUMAN_REVIEW:
                self.usage_tier = (
                    UsagePermissionTier.TEACHER_APPROVED_CURATED
                    if self.quality_tier in (QualityTier.TEACHER_APPROVED, QualityTier.GOLD_GROUND_TRUTH)
                    else UsagePermissionTier.HIGH_TRUST_GENERATION_REF
                )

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

"""Student Intelligence entities (OLYMPUS unified P2).

Every record belongs to one school (tenant). Student-visible and teacher-only fields are separated
at the model level: QuestionPart.text is student-visible; rubric, solution and hidden generation
parameters are teacher-only and never leave the store for a student actor.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA = "olympus-learner/1"
Role = Literal["student", "teacher", "school_admin", "system"]


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Consent(Strict):
    """Defaults are the most private choice. Only a teacher/school admin records a change, with a source."""

    external_model_processing: bool = False  # send de-identified work to an external AI provider
    external_training: bool = False  # use records to train or fine-tune any model
    recorded_by: str | None = None
    recorded_at: str | None = None
    source: str | None = None  # e.g. "signed school form 2027-02-01"


class StudentProfile(Strict):
    id: str
    school_id: str
    class_ids: tuple[str, ...]
    display_name: str  # PII: never sent to an external provider
    year_level: int = 12
    subject: str = "MM"
    consent: Consent = Consent()
    labels: dict[str, str] = Field(default_factory=dict)  # e.g. virtual-student tag
    created_at: str = Field(default_factory=now)


class CurriculumNode(Strict):
    id: str
    subject: str
    type: str
    name: str
    area_of_study: str | None = None
    unit: str | None = None
    math_objects: tuple[str, ...] = ()
    curriculum_version: str
    source_sha256: str | None = None


class Rubric(Strict):
    description: str
    marks: int


class AnswerKey(Strict):
    """A machine-checked reference result (teacher-only). role=final is the part's answer; intermediate
    keys are verified sub-results a correct method passes through (used for method marks)."""

    operation: str
    answer: str  # sympy-parsable; sets/tuples as "(1, 3, 4)"
    expr: str = ""
    params: dict = Field(default_factory=dict)
    domain: dict = Field(default_factory=dict)
    role: Literal["final", "intermediate"] = "final"
    source: Literal["engine", "rubric", "mc_key"] = "engine"
    verified: bool = False  # engine: NEXUS proof verified; rubric: stated result equals a verified engine value
    engine: str = ""


class QuestionPart(Strict):
    id: str
    question_id: str
    marks: int
    text: str
    curriculum_nodes: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    # teacher-only
    rubric: tuple[Rubric, ...] = ()
    solution: tuple[str, ...] = ()
    verification: Literal["verified", "unverified", "manual", "failed"] = "unverified"
    answer_keys: tuple[AnswerKey, ...] = ()
    show_that: bool = False


class Question(Strict):
    id: str
    assessment_id: str
    number: str
    kind: Literal["multiple_choice", "short_answer", "extended_response"]
    context_text: str
    options: tuple[str, ...] = ()
    mc_key: str | None = None  # teacher-only
    # teacher-only: None = not machine-generated (teacher-authored key); otherwise the independent check of the key
    mc_key_status: Literal["confirmed", "disputed", "unchecked"] | None = None
    distractors: dict[str, str] = Field(default_factory=dict)  # teacher-only: option label -> designed misconception
    curriculum_area: str | None = None
    difficulty_target: str | None = None
    origin: Literal["olympus_generated", "teacher_authored", "authorised_source"] = "olympus_generated"
    parts: tuple[QuestionPart, ...]


AssessmentStatus = Literal["DRAFT", "REVIEWED", "PUBLISHED", "RETIRED"]


class Assessment(Strict):
    id: str
    school_id: str
    title: str
    subject: str
    kind: Literal["exam", "quiz", "diagnostic", "practice"]
    status: AssessmentStatus = "DRAFT"
    production: Literal["HOLD"] = "HOLD"
    total_marks: int
    minutes: int | None = None
    technology: str | None = None
    source: dict = Field(default_factory=dict)  # bundle sha, engine pins
    created_by: str
    created_at: str = Field(default_factory=now)


# Size limits on what a student can send: far above any real answer, low enough that one submission cannot tie up
# the grader (every line of working is parsed).
MAX_ANSWER_CHARS = 2000
MAX_STEPS = 80


class WorkingStep(Strict):
    index: int
    text: str = Field(max_length=MAX_ANSWER_CHARS)
    kind: Literal["typed", "ocr", "handwriting_transcribed"] = "typed"
    confidence: float | None = None


class PartResponse(Strict):
    part_id: str = Field(max_length=200)
    final_answer: str = Field("", max_length=MAX_ANSWER_CHARS)
    steps: tuple[WorkingStep, ...] = Field((), max_length=MAX_STEPS)
    choice: str | None = Field(None, max_length=40)


class StudentSubmission(Strict):
    """Immutable once stored. A resubmission is a new record with `supersedes`."""

    id: str
    school_id: str
    student_id: str
    assessment_id: str
    responses: tuple[PartResponse, ...]
    submitted_at: str = Field(default_factory=now)
    channel: Literal["typed", "upload", "virtual"] = "typed"
    supersedes: str | None = None


class MarkingEvidence(Strict):
    id: str
    school_id: str
    submission_id: str
    part_id: str
    awarded: float
    available: int
    method: Literal["exact_match", "symbolic_equivalence", "numeric_tolerance", "rubric_step", "teacher", "abstained",
                    "not_attempted"]
    detail: dict = Field(default_factory=dict)
    engine: str = ""  # pinned engine commit / grader version
    status: Literal["PROVISIONAL", "TEACHER_CONFIRMED", "TEACHER_OVERRIDDEN"] = "PROVISIONAL"
    created_at: str = Field(default_factory=now)


class ErrorDiagnosis(Strict):
    id: str
    school_id: str
    submission_id: str
    part_id: str
    category: str  # e.g. sign_error, domain_omitted, chain_rule_missing
    step_index: int | None = None
    curriculum_nodes: tuple[str, ...] = ()
    explanation: str = ""
    confidence: Literal["high", "medium", "low"] = "low"
    evidence: tuple[str, ...] = ()  # MarkingEvidence ids
    status: Literal["PROVISIONAL", "TEACHER_CONFIRMED", "REJECTED"] = "PROVISIONAL"


class MasteryEstimate(Strict):
    id: str
    school_id: str
    student_id: str
    node_id: str
    model: str
    estimate: float  # 0..1
    lower: float
    upper: float
    evidence_count: int
    weighted_marks: float = 0.0
    level: str = "insufficient_evidence"
    misconceptions: dict[str, float] = Field(default_factory=dict)
    explanation: str = ""
    evidence: tuple[str, ...] = ()
    as_of: str = Field(default_factory=now)


class InterventionPlan(Strict):
    id: str
    school_id: str
    student_id: str
    nodes: tuple[str, ...]
    actions: tuple[dict, ...]
    rationale: str
    status: Literal["PROPOSED", "TEACHER_APPROVED", "ACTIVE", "DONE", "CANCELLED"] = "PROPOSED"
    created_by: str
    created_at: str = Field(default_factory=now)


class LearningReport(Strict):
    id: str
    school_id: str
    student_id: str
    period: Literal["weekly", "monthly", "annual", "assessment"]
    period_start: str
    period_end: str
    body: dict
    status: Literal["DRAFT", "TEACHER_APPROVED", "RELEASED"] = "DRAFT"
    created_at: str = Field(default_factory=now)


class ScheduleEntry(Strict):
    id: str
    school_id: str
    teacher_id: str
    student_ids: tuple[str, ...]
    kind: Literal["adaptive", "diagnostic"]
    due: str  # ISO date the quiz should be ready for teacher review
    common_marks: int = 6
    personal_marks: int = 10
    status: Literal["PLANNED", "DRAFTED", "CANCELLED"] = "PLANNED"
    assessment_ids: tuple[str, ...] = ()
    created_at: str = Field(default_factory=now)


class TranscribedLine(Strict):
    text: str = Field("", max_length=MAX_ANSWER_CHARS)
    confidence: float = 0.0
    crossed_out: bool = False
    page: int = 0
    region: tuple[float, float, float, float] | None = None  # x0, y0, x1, y1 as fractions of the page


class PartTranscription(Strict):
    part_id: str
    lines: tuple[TranscribedLine, ...] = ()
    final_answer: str = Field("", max_length=MAX_ANSWER_CHARS)
    final_confidence: float = 0.0
    illegible: bool = False
    blank: bool = False
    source: Literal["machine", "teacher"] = "machine"


class HandwrittenUpload(Strict):
    """Original pages of a paper answer, what the reader saw on them, and every teacher correction (versions kept)."""
    id: str
    school_id: str
    student_id: str
    assessment_id: str
    pages: tuple[dict, ...]  # {sha256, media_type, bytes, page}
    status: Literal["RECEIVED", "TRANSCRIBED", "TEACHER_CORRECTED", "GRADED", "FAILED"] = "RECEIVED"
    transcription: tuple[PartTranscription, ...] = ()
    unmatched: tuple[dict, ...] = ()  # writing the reader could not link to a part (shown to the teacher)
    reader: dict = Field(default_factory=dict)  # model, prompt version, ledger ids, seconds
    submission_id: str | None = None
    history: tuple[dict, ...] = ()  # earlier transcriptions with who changed them and why
    synthetic: bool = False  # simulated handwriting used for system acceptance, never real student work
    created_at: str = Field(default_factory=now)


ENTITIES = {
    "student": StudentProfile,
    "curriculum_node": CurriculumNode,
    "assessment": Assessment,
    "question": Question,
    "submission": StudentSubmission,
    "marking_evidence": MarkingEvidence,
    "error_diagnosis": ErrorDiagnosis,
    "mastery": MasteryEstimate,
    "intervention": InterventionPlan,
    "report": LearningReport,
    "schedule": ScheduleEntry,
    "upload": HandwrittenUpload,
}

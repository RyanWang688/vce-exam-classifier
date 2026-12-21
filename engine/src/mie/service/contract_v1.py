"""Canonical Versioned Cross-Engine Data Contract: `nexus-math-service/v1`.

Single shared protocol for:
- Codex / ATHENA (sole system integration lead, original authoring & PDF publishing)
- Claude / TITAN (authorized VCE Dev corpus, structure & facility priors)
- Gemini / NEXUS (math feasibility, independent solving, per-part verification & grading)

Strictly pure math contract — no UI, no PDF rendering, no competing authoring state.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

CONTRACT_VERSION = "nexus-math-service/v1"

VerificationStatus = Literal["verified", "unverified", "failed", "unavailable"]


class ConstraintInput(BaseModel):
    name: str
    kind: Literal[
        "int_sample_count",
        "domain_nonneg",
        "fencing_inequality",
        "quadratic_roots",
        "linear_solution",
        "linear_system_coincident",
        "pythagorean_triple",
        "vector_dot",
    ]
    params: dict[str, Any]
    target_part_id: str | None = None
    target_obligation_id: str | None = None


class PartInput(BaseModel):
    part_id: str
    prompt_text: str
    marks: int = Field(gt=0)
    target: str = "general"
    uses: list[str] = Field(default_factory=list)
    claimed_answer_text: str
    claimed_answer_latex: str = ""
    claimed_answer_value: str | int | float | bool | None = None


class QuestionVerificationRequest(BaseModel):
    contract_version: str = CONTRACT_VERSION
    question_id: str
    subject: str
    aos: str
    context: str
    conditions: list[str] = Field(default_factory=list)
    constraints: list[ConstraintInput] = Field(default_factory=list)
    parts: list[PartInput]
    options: list[str] = Field(default_factory=list)
    key: str | None = None
    is_mock_fixture: bool = False


class BackendEvidence(BaseModel):
    backend: str
    check_name: str
    status: VerificationStatus
    detail: str
    elapsed_ms: float = 0.0


class PartVerificationEvidence(BaseModel):
    part_id: str
    obligation_id: str
    marks: int
    status: VerificationStatus
    backends: list[BackendEvidence] = Field(default_factory=list)
    detail: str = ""


class QuestionVerificationResponse(BaseModel):
    contract_version: str = CONTRACT_VERSION
    question_id: str
    overall_status: VerificationStatus
    feasibility_status: VerificationStatus
    total_marks: int
    verified_marks: int
    unverified_marks: int
    failed_marks: int
    parts: list[PartVerificationEvidence]
    is_mock_fixture: bool = False
    production_status: Literal["HOLD"] = "HOLD"


class StudentAnswerEvalRequest(BaseModel):
    contract_version: str = CONTRACT_VERSION
    question_id: str
    part_id: str
    obligation_id: str = ""
    gold_latex: str
    student_answer_latex: str
    marks_possible: int = Field(gt=0)
    assumptions: list[str] = Field(default_factory=list)


class StudentAnswerEvalResponse(BaseModel):
    contract_version: str = CONTRACT_VERSION
    question_id: str
    part_id: str
    obligation_id: str
    status: VerificationStatus
    marks_awarded: int
    marks_possible: int
    feedback: str
    backends: list[BackendEvidence] = Field(default_factory=list)


class ExamBundleVerificationResponse(BaseModel):
    contract_version: str = CONTRACT_VERSION
    exam_name: str
    total_questions: int
    total_marks: int
    verified_marks: int
    unverified_marks: int
    failed_marks: int
    complete_verified: bool
    maxima_available: bool
    questions: list[QuestionVerificationResponse]
    production_status: Literal["HOLD"] = "HOLD"


def export_contract_json_schema() -> dict[str, Any]:
    """Export canonical JSON Schema bundle for Codex / ATHENA & Claude / TITAN."""
    return {
        "contract_version": CONTRACT_VERSION,
        "schemas": {
            "QuestionVerificationRequest": QuestionVerificationRequest.model_json_schema(),
            "QuestionVerificationResponse": QuestionVerificationResponse.model_json_schema(),
            "StudentAnswerEvalRequest": StudentAnswerEvalRequest.model_json_schema(),
            "StudentAnswerEvalResponse": StudentAnswerEvalResponse.model_json_schema(),
            "ExamBundleVerificationResponse": ExamBundleVerificationResponse.model_json_schema(),
        },
    }

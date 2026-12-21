"""Formal Separated Student-Problem Input Contract (`student-problem-input/v2`).

Eliminates cover-page boilerplate contamination by strictly separating:
- exam_instructions
- question_context
- student_stem
- mathematical_expressions
- question_parts
- options
- visual_evidence
- marks

Strictly excludes teacher answers, keys, solutions, and internal generator state.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

STUDENT_INPUT_CONTRACT_VERSION = "student-problem-input/v2"


class StudentPartInput(BaseModel):
    label: str
    text: str
    marks: int = Field(gt=0)
    uses: list[str] = Field(default_factory=list)


class VisualEvidenceInput(BaseModel):
    figure_id: str
    kind: str = "curve"
    x_label: str = "x"
    y_label: str = "y"
    trace_points: list[tuple[float, float]] = Field(default_factory=list)
    scale_status: Literal["to_scale", "not_to_scale", "unknown"] = "unknown"
    labels: list[str] = Field(default_factory=list)
    asymptotes: list[str] = Field(default_factory=list)
    claimed_y_intercept: str | float | int | None = None


class SeparatedStudentProblem(BaseModel):
    contract_version: str = STUDENT_INPUT_CONTRACT_VERSION
    problem_id: str
    exam_instructions: str = ""
    question_context: str = ""
    student_stem: str
    mathematical_expressions: list[str] = Field(default_factory=list)
    question_parts: list[StudentPartInput] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)
    visual_evidence: list[VisualEvidenceInput] = Field(default_factory=list)
    marks: int = Field(gt=0)


def export_student_input_schema() -> dict[str, Any]:
    return {
        "contract_version": STUDENT_INPUT_CONTRACT_VERSION,
        "schema": SeparatedStudentProblem.model_json_schema(),
    }

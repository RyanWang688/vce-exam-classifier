"""Ground truth models with provenance, review state, and uncertainty tracking."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from mie.data.schemas import DatasetSplit, StrictModel, Subject


class GroundTruthSubPart(StrictModel):
    label: str
    marks: int | None = Field(default=None, ge=0)
    expected_answer_latex: str | None = None
    marking_rubric: list[str] = Field(default_factory=list)


class GroundTruthQuestion(StrictModel):
    section: str = "-"
    question_number: str
    marks: int = Field(..., ge=0)
    sub_parts: list[GroundTruthSubPart] = Field(default_factory=list)
    topic: str | None = None
    question_type: str | None = None
    stem_sha256: str | None = None
    bounding_boxes: list[dict[str, float]] = Field(default_factory=list)
    expected_answer_latex: str | None = None

    @model_validator(mode="after")
    def _check_part_sum(self) -> GroundTruthQuestion:
        if self.sub_parts and all(p.marks is not None for p in self.sub_parts):
            s = sum(p.marks or 0 for p in self.sub_parts)
            if s != self.marks:
                raise ValueError(f"GT question {self.section}{self.question_number}: parts sum {s} != {self.marks}")
        return self


class GroundTruthPaper(StrictModel):
    paper_rel: str
    subject: Subject
    exam_number: int | None = None
    total_marks: int = Field(..., ge=0)
    parts_completeness: Literal["complete", "partial"] = "partial"
    evidence_source: str = ""
    annotator: str = ""
    annotation_version: str = "1.0"
    review_status: Literal["unreviewed_ai", "teacher_verified"] = "unreviewed_ai"
    uncertainty_notes: list[str] = Field(default_factory=list)
    split_set: DatasetSplit = DatasetSplit.VAL
    questions: list[GroundTruthQuestion] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_paper_total(self) -> GroundTruthPaper:
        if self.questions:
            s = sum(q.marks for q in self.questions)
            if s != self.total_marks:
                raise ValueError(f"GT paper {self.paper_rel}: sum {s} != total {self.total_marks}")
        return self

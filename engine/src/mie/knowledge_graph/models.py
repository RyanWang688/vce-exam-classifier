"""Minimal, typed, source-attributed schema for VCE Mathematics Knowledge Graph."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field

from mie.data.schemas import StrictModel, Subject


class EdgeRelation(StrEnum):
    PREREQUISITE_OF = "prerequisite_of"
    USES_FORMULA = "uses_formula"
    SOLVED_BY_STRATEGY = "solved_by_strategy"
    HAS_MISCONCEPTION = "has_misconception"
    COMPOSES_WITH = "composes_with"
    MAPS_STUDY_DESIGN_VERSION = "maps_study_design_version"
    ASSESSED_BY = "assessed_by"


class ConceptNode(StrictModel):
    node_id: str
    subject: Subject
    topic: str
    title: str
    definition: str
    domain_constraints: str = "R"
    study_design_versions: list[str] = Field(default_factory=lambda: ["2023-2027"])
    source_ref: str = "VCAA VCE Mathematics Study Design 2023-2027"


class FormulaTheoremNode(StrictModel):
    node_id: str
    title: str
    latex: str
    applicability_conditions: str
    proof_conditions: str = ""
    source_ref: str = "VCAA VCE Mathematics Formula Sheet 2023-2027"


class SolutionStrategyNode(StrictModel):
    node_id: str
    name: str
    steps: list[str]
    cognitive_load: str = "moderate"
    keywords: list[str] = Field(default_factory=list)
    ir_tags: list[str] = Field(default_factory=list)


class MisconceptionNode(StrictModel):
    node_id: str
    code: str
    title: str
    description: str
    error_pattern: str
    remediation: str


class AssessmentSkillNode(StrictModel):
    node_id: str
    topic: str
    ao1_weight: float = Field(..., ge=0.0, le=1.0)
    ao2_weight: float = Field(..., ge=0.0, le=1.0)
    ao3_weight: float = Field(..., ge=0.0, le=1.0)
    typical_marks: str = "2-5"
    marking_criteria: str = "M1 valid method, A1 exact simplified value"


class KnowledgeEdge(StrictModel):
    source_id: str
    target_id: str
    relation: EdgeRelation
    rationale: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)

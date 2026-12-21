"""Module V: Source-Attributed VCAA VCE Assessment Intelligence Layer (2023-2027)."""

from mie.vcaa.intelligence import (
    EXAM_FORMAT_PROFILES,
    VCAA_TOPIC_INTELLIGENCE,
    AssessmentObjective,
    CurriculumSourceAttribution,
    DistractorCandidate,
    ExamFormatProfile,
    ExamMode,
    MisconceptionSpec,
    TopicIntelligenceSpec,
    WorkloadEstimate,
    check_historical_applicability,
    estimate_cognitive_workload,
    generate_diagnostic_distractors,
    get_exam_profile,
    get_topic_intelligence,
)

__all__ = [
    "EXAM_FORMAT_PROFILES",
    "VCAA_TOPIC_INTELLIGENCE",
    "AssessmentObjective",
    "CurriculumSourceAttribution",
    "DistractorCandidate",
    "ExamFormatProfile",
    "ExamMode",
    "MisconceptionSpec",
    "TopicIntelligenceSpec",
    "WorkloadEstimate",
    "check_historical_applicability",
    "estimate_cognitive_workload",
    "generate_diagnostic_distractors",
    "get_exam_profile",
    "get_topic_intelligence",
]

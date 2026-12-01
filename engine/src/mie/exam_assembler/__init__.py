"""Module J: Full VCE Mock Exam Paper Assembler with Coverage, Difficulty & Leakage Guards."""

from mie.exam_assembler.assembler import (
    AssembledExamPaper,
    AssessmentBlueprint,
    CrossQuestionLeak,
    ExamAssemblyEngine,
    ExamQualitySummary,
    ExamSlotSpec,
    build_vcaa_exam_blueprint,
    detect_cross_question_leakage,
)

__all__ = [
    "AssembledExamPaper",
    "AssessmentBlueprint",
    "CrossQuestionLeak",
    "ExamAssemblyEngine",
    "ExamQualitySummary",
    "ExamSlotSpec",
    "build_vcaa_exam_blueprint",
    "detect_cross_question_leakage",
]

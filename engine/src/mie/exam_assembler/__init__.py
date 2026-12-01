"""Module J: Full VCE Mock Exam Paper Assembler with Official 4-Subject Specs & Printable Booklets."""

from mie.exam_assembler.assembler import (
    ApprovalOrigin,
    AssembledExamPaper,
    AssessmentBlueprint,
    CrossQuestionLeak,
    ExamAssemblyEngine,
    ExamProvenanceManifest,
    ExamQualitySummary,
    ExamSlotSpec,
    build_purpose_blueprint,
    build_vcaa_exam_blueprint,
    detect_cross_question_leakage,
)
from mie.exam_assembler.printable import (
    render_exam_latex_booklet,
    render_exam_printable_html,
    render_solutions_latex_booklet,
)
from mie.exam_assembler.specifications import (
    OFFICIAL_VCAA_EXAM_SPECS,
    AssemblyPurpose,
    OfficialVCAAExamSpec,
    get_official_vcaa_spec,
)

__all__ = [
    "OFFICIAL_VCAA_EXAM_SPECS",
    "ApprovalOrigin",
    "AssembledExamPaper",
    "AssemblyPurpose",
    "AssessmentBlueprint",
    "CrossQuestionLeak",
    "ExamAssemblyEngine",
    "ExamProvenanceManifest",
    "ExamQualitySummary",
    "ExamSlotSpec",
    "OfficialVCAAExamSpec",
    "build_purpose_blueprint",
    "build_vcaa_exam_blueprint",
    "detect_cross_question_leakage",
    "get_official_vcaa_spec",
    "render_exam_latex_booklet",
    "render_exam_printable_html",
    "render_solutions_latex_booklet",
]

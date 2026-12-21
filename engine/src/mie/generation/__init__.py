"""Module G: Autonomous, Compositional & Independently Verified Question Generation Engine."""

from mie.generation.compositional import (
    CompositionalQuestionGenerator,
    StructuralOriginalityReport,
    audit_question_set_originality,
)
from mie.generation.independent_solver import IndependentCandidateSolver, IndependentSolveReport
from mie.generation.parametric_templates import ParametricBlueprint, ParametricMathSynthesizer
from mie.generation.pipeline import (
    AutonomousGenerationPipeline,
    GenerationPipelineResult,
    GenerationRequest,
    StageTrace,
    render_figure_svg,
)

__all__ = [
    "AutonomousGenerationPipeline",
    "CompositionalQuestionGenerator",
    "GenerationPipelineResult",
    "GenerationRequest",
    "IndependentCandidateSolver",
    "IndependentSolveReport",
    "ParametricBlueprint",
    "ParametricMathSynthesizer",
    "StageTrace",
    "StructuralOriginalityReport",
    "audit_question_set_originality",
    "render_figure_svg",
]

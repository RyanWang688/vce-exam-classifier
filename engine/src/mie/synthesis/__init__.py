"""Phase XII–XIII: Math-First Verified Synthesis, Independent Student-Facing Verifier,
Composable Construction Engine, TITAN Dev Priors & ATHENA Native Publication Bridge."""

from mie.synthesis.athena_bridge import (
    DEFAULT_ATHENA_PIE_SRC,
    publish_via_athena_pdf,
    to_athena_edition,
)
from mie.synthesis.composable_engine import synthesize_composable_suite
from mie.synthesis.mm_generators import (
    SynthesizedExam,
    SynthesizedMark,
    SynthesizedPart,
    SynthesizedPlot,
    SynthesizedQuestion,
    synthesize_mm_exam1,
    synthesize_mm_exam2,
    synthesize_sm_and_k12_samples,
)
from mie.synthesis.student_verifier import (
    IndependentAuditResult,
    IndependentCheck,
    verify_student_question,
)
from mie.synthesis.titan_priors import (
    CalibratedDifficultyModel,
    TitanExamPriors,
    fit_honest_difficulty_model,
    load_titan_mm_priors,
)

__all__ = [
    "CalibratedDifficultyModel",
    "DEFAULT_ATHENA_PIE_SRC",
    "IndependentAuditResult",
    "IndependentCheck",
    "SynthesizedExam",
    "SynthesizedMark",
    "SynthesizedPart",
    "SynthesizedPlot",
    "SynthesizedQuestion",
    "TitanExamPriors",
    "fit_honest_difficulty_model",
    "load_titan_mm_priors",
    "publish_via_athena_pdf",
    "synthesize_composable_suite",
    "synthesize_mm_exam1",
    "synthesize_mm_exam2",
    "synthesize_sm_and_k12_samples",
    "to_athena_edition",
    "verify_student_question",
]

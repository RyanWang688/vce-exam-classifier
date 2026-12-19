"""Open-Source Convergence Package: Unified QuestionIR, Z3 SMT + Math-Verify + PRT Verifier,
Multi-Track Exam Synthesizers, and Teacher-Assisted 3-Engine Studio."""

from mie.convergence.ir import ConstraintSpec, ExamIR, PartIR, PRTNode, QuestionIR
from mie.convergence.track_synthesizers import (
    ALL_TRACK_IDS,
    build_track_exam_ir,
    exam_ir_to_synthesized,
)
from mie.convergence.verifier_backends import (
    BackendCheckResult,
    math_verify_equiv,
    verify_question_ir,
    z3_verify_constraint,
)

__all__ = [
    "ALL_TRACK_IDS",
    "BackendCheckResult",
    "ConstraintSpec",
    "ExamIR",
    "PRTNode",
    "PartIR",
    "QuestionIR",
    "build_track_exam_ir",
    "exam_ir_to_synthesized",
    "math_verify_equiv",
    "verify_question_ir",
    "z3_verify_constraint",
]

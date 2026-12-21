"""Open-Source Convergence Package: Unified QuestionIR, Z3 SMT + Math-Verify + Maxima + PRT,
Numbas Exporter, SQLite-Persistent Three-Engine Studio & Multi-Track Exam Synthesizers."""

from mie.convergence.ir import ConstraintSpec, ExamIR, PartIR, PRTNode, QuestionIR, compute_obligation_id
from mie.convergence.maxima_backend import find_maxima_binary, maxima_check_equiv, run_maxima_batch
from mie.convergence.numbas_exporter import (
    export_exam_ir_to_numbas,
    question_ir_to_numbas_dict,
    validate_numbas_export_with_node,
)
from mie.convergence.persistent_studio import PersistentStudioStore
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
    "PersistentStudioStore",
    "QuestionIR",
    "build_track_exam_ir",
    "compute_obligation_id",
    "exam_ir_to_synthesized",
    "export_exam_ir_to_numbas",
    "find_maxima_binary",
    "math_verify_equiv",
    "maxima_check_equiv",
    "question_ir_to_numbas_dict",
    "run_maxima_batch",
    "validate_numbas_export_with_node",
    "verify_question_ir",
    "z3_verify_constraint",
]

"""PROJECT ARCHIMEDES — Unified Canonical Mathematical Intelligence Kernel."""

from mie.archimedes.graph_verifier import GraphVerificationResult, verify_graph_spec
from mie.archimedes.kernel import (
    KERNEL_VERSION,
    PROTOCOL_VERSION,
    CanonicalDomain,
    EvidenceLevel,
    ObligationBundle,
    ObligationProof,
    ProofStatus,
    canonical_content_hash,
    solve_and_verify,
    validate_math_object,
    verify_proof_token,
)
from mie.archimedes.registry import PersistentVerifiedRegistry
from mie.archimedes.student_bridge import (
    IndependentStudentSolution,
    normalize_pdf_math,
    parse_domain_qualifier,
    solve_anonymous_student_problem,
    solve_separated_student_problem,
    strip_exam_cover_boilerplate,
)
from mie.archimedes.student_contract import (
    STUDENT_INPUT_CONTRACT_VERSION,
    SeparatedStudentProblem,
    StudentPartInput,
    VisualEvidenceInput,
    export_student_input_schema,
)

__all__ = [
    "KERNEL_VERSION",
    "PROTOCOL_VERSION",
    "STUDENT_INPUT_CONTRACT_VERSION",
    "CanonicalDomain",
    "EvidenceLevel",
    "GraphVerificationResult",
    "IndependentStudentSolution",
    "ObligationBundle",
    "ObligationProof",
    "PersistentVerifiedRegistry",
    "ProofStatus",
    "SeparatedStudentProblem",
    "StudentPartInput",
    "VisualEvidenceInput",
    "canonical_content_hash",
    "export_student_input_schema",
    "normalize_pdf_math",
    "parse_domain_qualifier",
    "solve_and_verify",
    "solve_anonymous_student_problem",
    "solve_separated_student_problem",
    "strip_exam_cover_boilerplate",
    "validate_math_object",
    "verify_graph_spec",
    "verify_proof_token",
]

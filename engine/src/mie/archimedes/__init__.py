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

__all__ = [
    "KERNEL_VERSION",
    "PROTOCOL_VERSION",
    "CanonicalDomain",
    "EvidenceLevel",
    "GraphVerificationResult",
    "ObligationBundle",
    "ObligationProof",
    "PersistentVerifiedRegistry",
    "ProofStatus",
    "canonical_content_hash",
    "solve_and_verify",
    "validate_math_object",
    "verify_graph_spec",
    "verify_proof_token",
]

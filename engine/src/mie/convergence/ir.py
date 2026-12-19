"""Unified Mathematical Question Intermediate Representation (Open-Source Convergence).

Design synthesis from:
- STACK (`maths/moodle-qtype_stack`, GPL-3.0): Potential Response Tree (PRT) node grading & answer notes.
- Numbas (`numbas/Numbas`, Apache-2.0): Symbolic variable-dependency records & adaptive follow-through DAG.
- PrairieLearn (`PrairieLearn/PrairieLearn`, GPL-3.0): Strict separation of generation, student prompt, and grading.
- Z3 (`Z3Prover/z3`, MIT): First-class SMT constraint specifications & formal satisfiability proofs.
- Math-Verify (`huggingface/Math-Verify`, Apache-2.0): Independent LaTeX/symbolic equivalence evidence.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Literal

from mie.synthesis.mm_generators import SynthesizedPlot

VerificationStatus = Literal["unverified", "verified", "failed"]
BackendName = Literal["z3_smt", "math_verify", "sympy_student_resolver", "plot_audit", "mcq_uniqueness"]


def compute_obligation_id(question_id: str, part_id: str, text: str, claimed_answer_text: str, marks: int) -> str:
    """Deterministic SHA-256 identity binding a part's prompt, claimed answer, and mark value."""
    payload = f"{question_id}|{part_id}|{marks}|{text.strip()}|{claimed_answer_text.strip()}".encode()
    return "obl_" + hashlib.sha256(payload).hexdigest()[:16]


@dataclass(frozen=True)
class ConstraintSpec:
    """Declarative mathematical constraint verified independently by Z3 SMT."""

    name: str
    kind: Literal[
        "int_sample_count",
        "domain_nonneg",
        "fencing_inequality",
        "quadratic_roots",
        "linear_solution",
        "linear_system_coincident",
        "pythagorean_triple",
        "vector_dot",
    ]
    params: dict[str, Any]
    target_part_id: str | None = None
    target_obligation_id: str | None = None


@dataclass(frozen=True)
class PRTNode:
    """STACK-style Potential Response Tree node mapped to a specific marking criterion."""

    node_id: str
    answer_test: Literal[
        "AlgEquiv",
        "Z3Proof",
        "Z3DomainSat",
        "MathVerifyEquiv",
        "PlotMatch",
        "MCQUnique",
        "NumericExact",
    ]
    marks_awarded: int
    answer_note: str
    feedback_pass: str
    feedback_fail: str
    status: VerificationStatus = "unverified"
    backend: str = ""
    evidence: str = ""
    obligation_id: str = ""


@dataclass(frozen=True)
class PartIR:
    """Single assessable sub-part with explicit dependency DAG and PRT grading nodes."""

    part_id: str
    text: str
    marks: int
    target: str
    uses: tuple[int, ...] = ()
    claimed_answer: Any = None
    claimed_answer_text: str = ""
    claimed_answer_latex: str = ""
    working: str = ""
    scheme: tuple[str, ...] = ()
    alternative: str = ""
    misconception: str = ""
    prt_nodes: tuple[PRTNode, ...] = ()
    obligation_id: str = ""


@dataclass(frozen=True)
class QuestionIR:
    """Unified, self-contained Question Intermediate Representation (starts `unverified`)."""

    question_id: str
    subject: str
    curriculum_code: str
    aos: str
    family_signature: str
    cognitive_demand: Literal["foundational_practice", "exam_basic", "integrated_application", "high_discrimination_challenge"]
    difficulty_intent: Literal["easy", "medium", "hard"]
    expected_minutes: float
    seed: int
    context: str
    conditions: tuple[str, ...] = ()
    variables: dict[str, str] = field(default_factory=dict)
    constraints: tuple[ConstraintSpec, ...] = ()
    parts: tuple[PartIR, ...] = ()
    options: tuple[str, ...] = ()
    key: str | None = None
    plot: SynthesizedPlot | None = None
    is_unseen_variant: bool = False
    # Always starts unverified; populated ONLY by independent verifier backends.
    verification_status: VerificationStatus = "unverified"
    verification_evidence: dict[str, Any] = field(default_factory=dict)

    @property
    def total_marks(self) -> int:
        return sum(p.marks for p in self.parts)


@dataclass(frozen=True)
class ExamIR:
    """Complete multi-section examination specification in Unified IR."""

    exam_id: str
    name: str
    subject: str
    exam_mode: str
    reading_minutes: int
    writing_minutes: int
    instructions: tuple[str, ...]
    sections: tuple[tuple[str, tuple[QuestionIR, ...]], ...]
    seed: int

    @property
    def all_questions(self) -> tuple[QuestionIR, ...]:
        return tuple(q for _, qs in self.sections for q in qs)

    @property
    def total_marks(self) -> int:
        return sum(q.total_marks for q in self.all_questions)

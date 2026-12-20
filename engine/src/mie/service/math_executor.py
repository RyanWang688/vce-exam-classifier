"""Compatibility Facade over PROJECT ARCHIMEDES Canonical Kernel (`mie.archimedes.kernel`).

No duplicate verification logic lives here — every `MathTaskSpec` is mapped to a canonical
`ObligationBundle` and verified by `archimedes.kernel.solve_and_verify()`, enforcing all
four universal mathematical invariants (object validity, answer completeness, solveset
solution-set completeness, MCQ & canonical SHA-256 content hashing).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal

import sympy as sp

from mie.archimedes.kernel import CanonicalDomain, ObligationBundle, solve_and_verify
from mie.service.safe_cas import TrustedPartRecord, VerifiedQuestionRegistry

MathOp = Literal[
    "evaluate",
    "differentiate",
    "tangent_gradient",
    "definite_integral",
    "average_value",
    "solve_equation",
    "fencing_inequality",
    "inverse_function",
    "period_amplitude",
    "pdf_normalize",
    "pdf_mean",
    "pdf_variance",
    "pdf_tail_prob",
    "pdf_median",
    "sample_se",
    "binomial_prob",
    "linear_system_coincident",
    "linear_domain",
    "ode_check",
    "indep_square_prob",
]


@dataclass(frozen=True)
class MathTaskSpec:
    question_id: str
    part_id: str
    content_version: int
    marks: int
    op: MathOp
    expr: Any = None
    var: sp.Symbol = field(default_factory=lambda: sp.Symbol("x", real=True))
    domain: tuple[Any, Any] | None = None
    params: dict[str, Any] = field(default_factory=dict)
    claimed_answer: Any = None
    claimed_answer_text: str = ""
    options: tuple[Any, ...] = ()
    key: str | None = None


@dataclass(frozen=True)
class TaskVerificationResult:
    question_id: str
    part_id: str
    obligation_id: str
    marks: int
    status: Literal["verified", "failed", "unverified"]
    backend: str
    computed: str
    claimed: str
    detail: str


def verify_math_task(
    spec: MathTaskSpec,
    *,
    registry: VerifiedQuestionRegistry | None = None,
) -> TaskVerificationResult:
    """Delegate directly to `archimedes.kernel.solve_and_verify()` — single source of truth."""
    canon_dom = (
        CanonicalDomain("closed", lo=spec.domain[0], hi=spec.domain[1])
        if spec.domain is not None
        else CanonicalDomain("reals")
    )
    bundle = ObligationBundle(
        question_id=spec.question_id,
        part_id=spec.part_id,
        content_version=spec.content_version,
        expr=spec.expr,
        var=spec.var,
        domain=canon_dom,
        goal=spec.op,
        params=spec.params,
        options=spec.options,
        key=spec.key,
        claimed_answer=spec.claimed_answer,
        marks=spec.marks,
    )
    proof = solve_and_verify(bundle)
    # Collapse 8-state status into legacy 3-state wrapper cleanly
    legacy_status: Literal["verified", "failed", "unverified"] = (
        "verified" if proof.status == "verified" else ("failed" if proof.status == "failed" else "unverified")
    )
    if registry is not None and legacy_status == "verified" and isinstance(spec.claimed_answer, (int, float, sp.Basic)):
        try:
            ev = sp.sympify(spec.claimed_answer)
            is_ok = True if ev.free_symbols else not math.isnan(float(ev.evalf()))
        except Exception:
            is_ok = False
        if is_ok:
            registry.register(TrustedPartRecord(
                question_id=spec.question_id,
                content_version=spec.content_version,
                part_id=spec.part_id,
                obligation_id=proof.obligation_id,
                verified_answer_expr=str(spec.claimed_answer),
                verified_marks=spec.marks,
                status="verified",
            ))
    return TaskVerificationResult(
        question_id=proof.question_id,
        part_id=proof.part_id,
        obligation_id=proof.obligation_id,
        marks=proof.marks,
        status=legacy_status,
        backend=proof.backend,
        computed=proof.computed,
        claimed=proof.claimed,
        detail=proof.detail,
    )

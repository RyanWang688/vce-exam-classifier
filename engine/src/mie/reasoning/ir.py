"""Typed Question-Level Mathematical Reasoning Intermediate Representation (Operation NEXUS P2)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import ConfigDict, Field

from mie.data.schemas import (
    CanonicalQuestion,
    QuestionType,
    StrictModel,
    Subject,
    VerificationEpistemicStatus,
)
from mie.math_semantic.ir import CanonicalMathIR


class SolverInputPart(StrictModel):
    """Answer-free sub-part input passed to the independent solver orchestrator."""

    model_config = ConfigDict(extra="forbid")

    label: str
    text: str
    marks: int = Field(default=1, ge=0)


class SolverInputQuestion(StrictModel):
    """Physically answer-isolated question representation (forbids answers/marking steps)."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    subject: Subject
    question_type: QuestionType
    marks: int = Field(default=1, ge=0)
    stem: str
    parts: list[SolverInputPart] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)
    has_figure: bool = False
    formula_evidence_clean: bool = True
    uncertainty_flags: list[str] = Field(default_factory=list)

    @classmethod
    def from_canonical_question(cls, q: CanonicalQuestion) -> SolverInputQuestion:
        """Build an answer-free solver input from a CanonicalQuestion (physically drops answers)."""
        has_bad = any(f.revoked or f.evidence_stale or f.candidate_conflict for f in q.formula_records)
        unc = list(dict.fromkeys([*q.verification_evidence.uncertainty_flags]))
        if has_bad and "unusable_formula_evidence" not in unc:
            unc.append("unusable_formula_evidence")
        return cls(
            source_id=q.source_id,
            subject=q.subject,
            question_type=q.question_type,
            marks=q.marks,
            stem=q.stem,
            parts=[SolverInputPart(label=p.label, text=p.text, marks=p.marks) for p in q.parts],
            options=list(q.options),
            has_figure=q.figure is not None,
            formula_evidence_clean=not has_bad,
            uncertainty_flags=unc,
        )


class GoalKind(StrEnum):
    """Supported deterministic VCE whole-question solve goal categories."""

    DIFFERENTIATE = "differentiate"
    EVAL_DERIVATIVE_AT = "eval_derivative_at"
    TANGENT_LINE = "tangent_line"
    NORMAL_LINE = "normal_line"
    STATIONARY_POINTS = "stationary_points"
    INDEFINITE_INTEGRAL = "indefinite_integral"
    DEFINITE_INTEGRAL = "definite_integral"
    AREA_BETWEEN_CURVES = "area_between_curves"
    AVERAGE_VALUE = "average_value"
    AVERAGE_RATE = "average_rate"
    MAXIMAL_DOMAIN = "maximal_domain"
    INVERSE_FUNCTION = "inverse_function"
    SOLVE_EQUATION = "solve_equation"
    SOLVE_SYSTEM = "solve_system"
    SOLVE_PARAMETER = "solve_parameter"
    SOLVE_INEQUALITY = "solve_inequality"
    BINOMIAL_PROB = "binomial_prob"
    BINOMIAL_EXPECTED_VAR = "binomial_expected_var"
    NORMAL_PROB = "normal_prob"
    NORMAL_QUANTILE = "normal_quantile"
    DISCRETE_PMF_PARAM = "discrete_pmf_param"
    DISCRETE_PMF_EXPECTED_VAR = "discrete_pmf_expected_var"
    CONTINUOUS_PDF_PARAM = "continuous_pdf_param"
    CONTINUOUS_PDF_PROB_OR_EV = "continuous_pdf_prob_or_ev"
    CONDITIONAL_PROB = "conditional_prob"
    MATRIX_DET_OR_INVERSE = "matrix_det_or_inverse"
    MARKOV_STEADY_OR_STEP = "markov_steady_or_step"
    VECTOR_MAGNITUDE_OR_UNIT = "vector_magnitude_or_unit"
    VECTOR_DOT_PERPENDICULAR = "vector_dot_perpendicular"
    VECTOR_RESOLUTE = "vector_resolute"
    COMPLEX_CONVERT_OR_MOD_ARG = "complex_convert_or_mod_arg"
    COMPLEX_EQUATION_OR_ROOTS = "complex_equation_or_roots"
    ODE_SOLVE = "ode_solve"
    FINANCE_RECURRENCE = "finance_recurrence"
    TRIG_PERIOD_RANGE_AMP = "trig_period_range_amp"
    FUNCTION_RANGE = "function_range"
    ASYMPTOTES = "asymptotes"
    CONFIDENCE_INTERVAL = "confidence_interval"
    PSEUDOCODE_TRACE = "pseudocode_trace"
    NEWTON_STEP = "newton_step"
    QUADRATIC_DISCRIMINANT = "quadratic_discriminant"
    EVAL_EXPRESSION = "eval_expression"
    UNSUPPORTED = "unsupported"


class GivenFact(StrictModel):
    fact_id: str
    kind: str  # function | equation | inequality | domain_constraint | initial_condition | matrix | vector | complex | probability | recurrence
    raw_latex: str
    parsed_ir: CanonicalMathIR | None = None
    symbol_names: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class FunctionSpec(StrictModel):
    name: str = "f"
    arg_var: str = "x"
    rule_latex: str
    domain_latex: str = r"\mathbb{R}"
    codomain_latex: str = r"\mathbb{R}"
    origin: str = "stem"


class ProbabilityModelSpec(StrictModel):
    model_kind: Literal["binomial", "normal", "discrete_pmf", "continuous_pdf", "event_prob"]
    params: dict[str, Any] = Field(default_factory=dict)
    raw_latex: str = ""


class SolveGoal(StrictModel):
    part_label: str
    goal_kind: GoalKind
    target_symbol: str = ""
    raw_prompt: str
    expr_latex: str = ""
    lower_bound: str = ""
    upper_bound: str = ""
    eval_point: str = ""
    rounding_dp: int | None = None
    exact_required: bool = True
    references_prior_parts: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PartDependencyEdge(StrictModel):
    from_part: str
    to_part: str
    dependency_type: Literal["hence_continuation", "shared_parameter", "function_reuse"]
    shared_symbols: list[str] = Field(default_factory=list)


class QuestionReasoningIR(StrictModel):
    """Unified whole-question mathematical structure IR extracted without answer leakage."""

    question_id: str
    subject: Subject
    question_type: QuestionType
    extracted_options: list[str] = Field(default_factory=list)
    variables: list[str] = Field(default_factory=list)
    parameters: list[str] = Field(default_factory=list)
    domain_constraints: list[str] = Field(default_factory=list)
    givens: list[GivenFact] = Field(default_factory=list)
    functions: list[FunctionSpec] = Field(default_factory=list)
    probability_models: list[ProbabilityModelSpec] = Field(default_factory=list)
    goals: list[SolveGoal] = Field(default_factory=list)
    part_dependencies: list[PartDependencyEdge] = Field(default_factory=list)
    requires_visual_context: bool = False
    has_unusable_evidence: bool = False
    abstention_triggers: list[str] = Field(default_factory=list)


class ReasoningStep(StrictModel):
    step_num: int
    operation: str
    input_refs: list[str] = Field(default_factory=list)
    formula_latex: str
    constraint_note: str = ""


class SolvedPartResult(StrictModel):
    label: str
    goal_kind: GoalKind
    status: Literal["solved_verified", "abstained", "failed_verification"]
    answer_latex: str = ""
    exact_latex: str = ""
    numeric_approx: float | None = None
    selected_mc_option: str | None = None
    domain_condition: str = ""
    units: str = ""
    steps: list[ReasoningStep] = Field(default_factory=list)
    abstention_reason: str = ""
    self_verification_status: VerificationEpistemicStatus = VerificationEpistemicStatus.UNVERIFIABLE
    derived_bindings: dict[str, str] = Field(default_factory=dict)


class QuestionSolveResult(StrictModel):
    question_id: str
    overall_status: Literal["solved_verified", "partial_solved", "abstained", "failed_verification"]
    supported: bool
    all_parts_solved: bool
    part_results: list[SolvedPartResult] = Field(default_factory=list)
    reasoning_ir: QuestionReasoningIR
    constraint_fidelity_verified: bool = True
    step_trace_valid: bool = True
    abstention_reason: str = ""
    engine_version: str = "mie-nexus-v5b"

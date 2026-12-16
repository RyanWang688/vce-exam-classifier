"""Phase VII NOESIS: Universal Mathematical Cognition Graph & Proof Obligation Schema."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field

from mie.data.schemas import StrictModel
from mie.sapience.world_model import AnonymousStudentProblem


class ObligationKind(StrEnum):
    """Typed mathematical proof/derivation obligations compiled from student text."""

    FIND_ZEROS = "find_zeros"
    SOLVE_INEQUALITY_SIGN = "solve_inequality_sign"
    AREA_ENCLOSED_AXIS = "area_enclosed_axis"
    AREA_BETWEEN_CURVES = "area_between_curves"
    DIFFERENTIATE = "differentiate"
    EVAL_DERIVATIVE_AT = "eval_derivative_at"
    TANGENT_LINE = "tangent_line"
    NORMAL_LINE = "normal_line"
    STATIONARY_POINTS = "stationary_points"
    INDEFINITE_INTEGRAL = "indefinite_integral"
    DEFINITE_INTEGRAL = "definite_integral"
    AVERAGE_VALUE = "average_value"
    MAXIMAL_DOMAIN = "maximal_domain"
    ASYMPTOTES = "asymptotes"
    TRIG_PERIOD_AMP_RANGE = "trig_period_amp_range"
    INVERSE_RULE = "inverse_rule"
    MONOTONIC_RESTRICTED_DOMAIN = "monotonic_restricted_domain"
    SOLVE_EQUATION = "solve_equation"
    PARAMETRIC_LINEAR_REGIME = "parametric_linear_regime"
    FACTOR_REMAINDER = "factor_remainder"
    FUNCTION_COMPOSITION = "function_composition"
    TRANSFORMATIONS = "transformations"
    IVP_RECONSTRUCTION = "ivp_reconstruction"
    CONDITIONAL_PROB = "conditional_prob"
    BINOMIAL_PROB = "binomial_prob"
    NORMAL_PROB = "normal_prob"
    DISCRETE_PMF = "discrete_pmf"
    CONTINUOUS_PDF = "continuous_pdf"
    SAMPLE_PROPORTION_CI = "sample_proportion_ci"
    VISUAL_CONSTRAINT_FIT = "visual_constraint_fit"
    EVAL_EXPRESSION = "eval_expression"
    UNSUPPORTED_OPEN_TASK = "unsupported_open_task"


class PiecewiseBranch(StrictModel):
    """Single explicit branch of a piecewise rule or continuous PDF."""

    expr_latex: str
    condition_latex: str = ""
    lower: str | None = None
    upper: str | None = None
    lower_inclusive: bool = True
    upper_inclusive: bool = True
    is_otherwise: bool = False


class SymbolicFunction(StrictModel):
    """Compiled mathematical function entity with domain, codomain, and piecewise structure."""

    name: str = "f"
    arg_var: str = "x"
    rule_latex: str
    domain_latex: str = r"\mathbb{R}"
    codomain_latex: str = r"\mathbb{R}"
    branches: list[PiecewiseBranch] = Field(default_factory=list)


class ProbabilityModel(StrictModel):
    """Compiled statistical/probabilistic model over events, discrete PMFs, or continuous PDFs."""

    model_kind: str
    variable: str = "X"
    branches: list[PiecewiseBranch] = Field(default_factory=list)
    discrete_rows: list[tuple[str, str]] = Field(default_factory=list)
    parameters: dict[str, str] = Field(default_factory=dict)
    events: dict[str, str] = Field(default_factory=dict)


class MathObligation(StrictModel):
    """Single atomic problem obligation that must be derived AND certified for part completion."""

    obligation_id: str
    part_label: str = ""
    prompt_text: str
    kind: ObligationKind
    target_symbol: str = ""
    target_expr_latex: str = ""
    lower_bound: str = ""
    upper_bound: str = ""
    eval_point: str = ""
    rounding_dp: int | None = None
    exact_required: bool = True
    mc_options: list[str] = Field(default_factory=list)
    legacy_goal_kind: str = ""
    subgoal_plan: list[str] = Field(default_factory=list)


class ProofCertificate(StrictModel):
    """Independent machine-checkable verification record attached to a derived obligation result."""

    obligation_id: str
    method: str
    passed: bool
    residual: float | None = None
    note: str = ""


class MathCognitionGraph(StrictModel):
    """Unified declarative world representation produced by SemanticProblemCompiler."""

    problem: AnonymousStudentProblem
    functions: list[SymbolicFunction] = Field(default_factory=list)
    equations: list[str] = Field(default_factory=list)
    inequalities: list[str] = Field(default_factory=list)
    expressions: list[str] = Field(default_factory=list)
    domain_constraints: list[str] = Field(default_factory=list)
    probability_models: list[ProbabilityModel] = Field(default_factory=list)
    obligations: list[MathObligation] = Field(default_factory=list)
    mc_options: list[str] = Field(default_factory=list)
    has_unusable_evidence: bool = False
    requires_visual_context: bool = False
    visual_evidence_verified: bool = False


class CognitionState(StrictModel):
    """Mutable propagation state tracking verified parameter bindings & proof certificates across sub-parts."""

    bindings_latex: dict[str, str] = Field(default_factory=dict)
    certificates: list[ProofCertificate] = Field(default_factory=list)
    operators_used: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

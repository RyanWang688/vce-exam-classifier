"""Unified Canonical Mathematical Semantic Intermediate Representation (CanonicalMathIR)."""

from __future__ import annotations

import hashlib
from enum import StrEnum
from typing import Any

from pydantic import Field

from mie.data.schemas import StrictModel


class MathObjectKind(StrEnum):
    """All 17 mathematical semantic categories supported by MIE."""

    ALGEBRAIC_EXPR = "algebraic_expr"
    EQUATION_OR_SYSTEM = "equation_or_system"
    INEQUALITY = "inequality"
    CHAINED_COMPARISON = "chained_comparison"
    FUNCTION_SIGNATURE_AND_RULE = "function_signature_and_rule"
    PIECEWISE_FUNCTION = "piecewise_function"
    EXP_LOG_EXPR = "exp_log_expr"
    TRIG_EXPR = "trig_expr"
    CALCULUS_OBJ = "calculus_obj"
    PROBABILITY_STAT_OBJ = "probability_stat_obj"
    MATRIX_VECTOR_OBJ = "matrix_vector_obj"
    DIFFERENTIAL_EQUATION = "differential_equation"
    COMPLEX_EXPR = "complex_expr"
    SEQUENCE_RECURRENCE = "sequence_recurrence"
    PARAMETRIC_GEOMETRIC_OBJ = "parametric_geometric_obj"
    PROOF_OBLIGATION = "proof_obligation"
    MULTIPART_DEPENDENCY = "multipart_dependency"


class ParseDiagnosticCategory(StrEnum):
    """Root-cause taxonomy preventing uninformative generic 'Unverifiable' collapse."""

    VALID_PARSED = "valid_parsed"
    SOURCE_EXTRACTION_NON_MATH_ARTIFACT = "source_extraction_non_math_artifact"
    OCR_OR_FONT_ENCODING_CORRUPTION = "ocr_or_font_encoding_corruption"
    MALFORMED_LATEX_SYNTAX = "malformed_latex_syntax"
    UNSUPPORTED_MATH_SYNTAX = "unsupported_math_syntax"
    SEMANTIC_LOWERING_ERROR = "semantic_lowering_error"
    SANDBOX_SAFETY_BLOCK = "sandbox_safety_block"
    MISSING_EXTERNAL_CONTEXT = "missing_external_context"


class MathValueType(StrEnum):
    """Typed value sort of a parsed mathematical object without ungrounded CAS collapse."""

    SCALAR = "scalar"
    REAL_SCALAR = "real_scalar"
    COMPLEX_SCALAR = "complex_scalar"
    INTEGER_SCALAR = "integer_scalar"
    VECTOR = "vector"
    MATRIX = "matrix"
    SET = "set"
    INTERVAL = "interval"
    FUNCTION_RULE = "function_rule"
    FUNCTION_SIGNATURE = "function_signature"
    MAPPING_TRANSFORM = "mapping_transform"
    EQUATION = "equation"
    IDENTITY = "identity"
    INEQUALITY = "inequality"
    LOGICAL_PROPOSITION = "logical_proposition"
    PROBABILITY_EXPR = "probability_expr"
    DISTRIBUTION_SPEC = "distribution_spec"
    TUPLE_COORDS = "tuple_coords"
    DERIVATION_CONTINUATION = "derivation_continuation"
    QUANTITY_WITH_UNIT = "quantity_with_unit"
    UNIT_SPEC = "unit_spec"
    EQUATION_SYSTEM = "equation_system"


class AssumptionOrigin(StrEnum):
    """Tracks whether variable/domain assumptions were explicitly stated, operator-inferred, or unknown."""

    EXPLICIT = "explicit"
    INFERRED_FROM_OPERATOR = "inferred_from_operator"
    UNKNOWN = "unknown"


class ConstraintKind(StrEnum):
    """Domain-agnostic taxonomy of explicit and operator-inferred mathematical constraints."""

    EXPLICIT_DOMAIN = "explicit_domain"
    SIDE_CONDITION = "side_condition"
    NUMBER_SET_MEMBERSHIP = "number_set_membership"
    DENOMINATOR_NONZERO = "denominator_nonzero"
    REMOVABLE_SINGULARITY = "removable_singularity"
    LOG_POSITIVE = "log_positive"
    LOG_BASE_VALID = "log_base_valid"
    EVEN_ROOT_NONNEGATIVE = "even_root_nonnegative"
    INVERSE_TRIG_BOUNDS = "inverse_trig_bounds"
    TRIG_POLE_EXCLUSION = "trig_pole_exclusion"
    PIECEWISE_BRANCH_GUARD = "piecewise_branch_guard"
    INTERVAL_BOUNDS = "interval_bounds"
    RELATIONAL_PROPOSITION = "relational_proposition"


class MathConstraint(StrictModel):
    """Provenance-tracked mathematical precondition or domain restriction on CanonicalMathIR."""

    kind: ConstraintKind
    origin: AssumptionOrigin
    condition_latex: str
    canonical_sexpr: str = ""
    variables: list[str] = Field(default_factory=list)
    preserved_in_lowering: bool = True


class QuantitySpec(StrictModel):
    """Subject-independent physical/mathematical quantity & dimensional metadata (Phase V-A P5)."""

    magnitude_sexpr: str = ""
    unit_raw: str = ""
    canonical_unit: str = ""
    dimensions: dict[str, int] = Field(default_factory=dict)
    si_scale_factor: float | None = None


class VariableBinding(StrictModel):
    """Distinguishes free unknowns, parameters, and bound dummy variables (dx, sum index, set var)."""

    name: str
    role: str = "free"  # free | bound_integral | bound_sum | bound_limit | bound_set_builder | function_arg | parameter
    value_type: MathValueType = MathValueType.SCALAR
    domain_constraint: str = ""
    assumption_origin: AssumptionOrigin = AssumptionOrigin.UNKNOWN


class MathASTNode(StrictModel):
    """Typed operator-first semantic AST node with canonical S-expression & structural hashing."""

    op: str
    args: list[MathASTNode] = Field(default_factory=list)
    value: str | None = None

    def to_sexpr(self) -> str:
        if not self.args:
            return f"({self.op}:{self.value})" if self.value is not None else f"({self.op})"
        inner = " ".join(a.to_sexpr() for a in self.args)
        val = f":{self.value}" if self.value is not None else ""
        return f"({self.op}{val} {inner})"


class CanonicalMathIR(StrictModel):
    """Loss-preserving intermediate representation bridging LaTeX, OMML, Content MathML, SymPy & Retrieval."""

    raw_input: str
    source_format: str = "latex"
    cleaned_latex: str = ""
    kind: MathObjectKind = MathObjectKind.ALGEBRAIC_EXPR
    ast_root: MathASTNode | None = None
    canonical_sexpr: str = ""
    structural_hash: str = ""
    operator_signature: list[str] = Field(default_factory=list)
    variables: list[str] = Field(default_factory=list)
    defined_symbols: list[str] = Field(default_factory=list)
    value_type: MathValueType = MathValueType.SCALAR
    assumptions: list[str] = Field(default_factory=lambda: ["unconstrained"])
    assumption_origin: AssumptionOrigin = AssumptionOrigin.UNKNOWN
    bound_variables: list[str] = Field(default_factory=list)
    variable_bindings: list[VariableBinding] = Field(default_factory=list)
    numeric_precision: str = "exact_symbolic"
    conversion_warnings: list[str] = Field(default_factory=list)
    domain_str: str = ""
    domain_constraints: list[MathASTNode] = Field(default_factory=list)
    constraints: list[MathConstraint] = Field(default_factory=list)
    units: str = ""
    quantity: QuantitySpec | None = None
    layer_status: dict[str, bool] = Field(default_factory=dict)
    provenance: str = "unknown"
    parse_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    diagnostic: ParseDiagnosticCategory = ParseDiagnosticCategory.VALID_PARSED
    diagnostic_detail: str = ""
    parse_ok: bool = False
    sympy_obj_repr: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class FormulaEvaluationLedgerRow(StrictModel):
    """12-stage auditable evaluation ledger row separating syntax, AST/IR, domain, semantics & proof."""

    formula_id: str
    record_id: str
    document_id: str
    raw_input_present: bool
    input_structurally_complete: bool
    claude_extracted_latex: str
    source_evidence_available: bool
    latex_syntax_valid: bool
    math_structure_complete: bool
    math_ast_built: bool
    math_ir_built: bool
    domain_and_assumptions_preserved: bool
    math_semantics_status: str = "unassessed"  # valid | partial | failed | diagnostic_excluded
    symbolic_proof_status: str = "not_checked"  # proved_correct | unverifiable | proved_incorrect | not_checked
    abstention_required: bool = True
    diagnostic_category: str = ParseDiagnosticCategory.VALID_PARSED.value
    structural_hash: str = ""


def compute_structural_skeleton(node: MathASTNode) -> str:
    """Alpha-normalize scalar variable names & abstract numbers while preserving signs, calculus ops, & relations."""
    var_map: dict[str, str] = {}

    def _walk(n: MathASTNode) -> str:
        if n.op == "Num":
            return "(Num)"
        if n.op == "Sym":
            name = n.value or "x"
            if name in ("pi", "E", "I", "oo", "e", "i"):
                return f"(Const:{name})"
            if name not in var_map:
                var_map[name] = f"V{len(var_map)}"
            return f"(Sym:{var_map[name]})"
        if not n.args:
            return f"({n.op}:{n.value})" if n.value is not None else f"({n.op})"
        parts = [_walk(a) for a in n.args]
        val = f":{n.value}" if n.value is not None else ""
        return f"({n.op}{val} {' '.join(parts)})"

    return _walk(node)


def compute_structural_hash(node: MathASTNode | None) -> str:
    if node is None:
        return ""
    skel = compute_structural_skeleton(node)
    return hashlib.sha256(skel.encode("utf-8")).hexdigest()[:16]


def extract_subexpression_skeletons(
    node: MathASTNode | None,
    *,
    min_args: int = 1,
    max_hashes: int = 16,
) -> list[str]:
    """Extract alpha-invariant structural hashes for root and non-trivial operator subtrees."""
    if node is None:
        return []
    hashes: list[str] = []
    seen: set[str] = set()
    trivial_ops = frozenset({"Num", "Sym", "Const", "Rat", "Atom", "Row", "Otherwise"})

    def _visit(cur: MathASTNode, depth: int) -> None:
        if len(hashes) >= max_hashes or depth > 14:
            return
        if cur.op not in trivial_ops and len(cur.args) >= min_args:
            # Skip unary Neg over a bare literal so sub-skeletons carry genuine operator structure
            if not (cur.op == "Neg" and len(cur.args) == 1 and cur.args[0].op in trivial_ops):
                skel = compute_structural_skeleton(cur)
                h = hashlib.sha256(skel.encode("utf-8")).hexdigest()[:12]
                if h not in seen:
                    seen.add(h)
                    hashes.append(h)
        for child in cur.args:
            _visit(child, depth + 1)

    _visit(node, 0)
    return hashes

"""Unified Canonical Mathematical Semantic Representation Engine (`mie.math_semantic`)."""

# isort: off
from mie.math_semantic.codecs import (
    ast_to_canonical_latex,
    content_mathml_to_ir,
    ir_to_content_mathml,
    omml_to_ir,
    verify_semantic_roundtrip,
)
from mie.math_semantic.diagnostics import classify_input_corruption_or_artifact
from mie.math_semantic.ir import (
    AssumptionOrigin,
    CanonicalMathIR,
    ConstraintKind,
    FormulaEvaluationLedgerRow,
    MathASTNode,
    MathConstraint,
    MathObjectKind,
    MathValueType,
    ParseDiagnosticCategory,
    QuantitySpec,
    VariableBinding,
    compute_structural_hash,
    compute_structural_skeleton,
    extract_subexpression_skeletons,
)
from mie.math_semantic.layers import (
    Layer1EvidenceResult,
    Layer2TokenizationResult,
    compute_layer_status_ledger,
    run_layer1_source_evidence,
    run_layer2_lossless_tokenization,
)
from mie.math_semantic.scientific import (
    DimensionalAuditResult,
    parse_compound_unit_expression,
    verify_dimensional_consistency,
)
from mie.math_semantic.parser import extract_multipart_dependencies, parse_to_canonical_ir, sympy_to_math_ast
from mie.math_semantic.attribution import (
    AttributionCertainty,
    ErrorAttributionCategory,
    FormulaErrorAttribution,
    ResponsibleEngine,
    attribute_formula_outcome,
    build_formula_evaluation_ledger_row,
    build_formula_evidence_record,
    detect_ocr_degeneracy_flags,
    ingest_formula_candidates,
)
# isort: on

__all__ = [
    "AssumptionOrigin",
    "AttributionCertainty",
    "CanonicalMathIR",
    "ConstraintKind",
    "DimensionalAuditResult",
    "ErrorAttributionCategory",
    "FormulaErrorAttribution",
    "FormulaEvaluationLedgerRow",
    "Layer1EvidenceResult",
    "Layer2TokenizationResult",
    "MathASTNode",
    "MathConstraint",
    "MathObjectKind",
    "MathValueType",
    "ParseDiagnosticCategory",
    "QuantitySpec",
    "ResponsibleEngine",
    "VariableBinding",
    "ast_to_canonical_latex",
    "attribute_formula_outcome",
    "build_formula_evaluation_ledger_row",
    "build_formula_evidence_record",
    "classify_input_corruption_or_artifact",
    "compute_layer_status_ledger",
    "compute_structural_hash",
    "compute_structural_skeleton",
    "content_mathml_to_ir",
    "detect_ocr_degeneracy_flags",
    "extract_multipart_dependencies",
    "extract_subexpression_skeletons",
    "ingest_formula_candidates",
    "ir_to_content_mathml",
    "omml_to_ir",
    "parse_compound_unit_expression",
    "parse_to_canonical_ir",
    "run_layer1_source_evidence",
    "run_layer2_lossless_tokenization",
    "sympy_to_math_ast",
    "verify_dimensional_consistency",
    "verify_semantic_roundtrip",
]

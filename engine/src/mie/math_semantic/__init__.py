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
    VariableBinding,
    compute_structural_hash,
    compute_structural_skeleton,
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
    "ErrorAttributionCategory",
    "FormulaErrorAttribution",
    "FormulaEvaluationLedgerRow",
    "MathASTNode",
    "MathConstraint",
    "MathObjectKind",
    "MathValueType",
    "ParseDiagnosticCategory",
    "ResponsibleEngine",
    "VariableBinding",
    "ast_to_canonical_latex",
    "attribute_formula_outcome",
    "build_formula_evaluation_ledger_row",
    "build_formula_evidence_record",
    "classify_input_corruption_or_artifact",
    "compute_structural_hash",
    "compute_structural_skeleton",
    "content_mathml_to_ir",
    "detect_ocr_degeneracy_flags",
    "extract_multipart_dependencies",
    "ingest_formula_candidates",
    "ir_to_content_mathml",
    "omml_to_ir",
    "parse_to_canonical_ir",
    "sympy_to_math_ast",
    "verify_semantic_roundtrip",
]

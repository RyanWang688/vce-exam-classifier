"""Cross-Engine Formula Evidence Chain, Loss Detection & Unified A–G Error Attribution."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field

from mie.data.schemas import (
    DatasetSplit,
    FormulaEvidenceRecord,
    StrictModel,
    VerificationEpistemicStatus,
)
from mie.math_semantic.codecs import ast_to_canonical_latex, omml_to_ir
from mie.math_semantic.ir import CanonicalMathIR, ParseDiagnosticCategory
from mie.math_semantic.parser import parse_to_canonical_ir


class ErrorAttributionCategory(StrEnum):
    """Unified cross-engine A–G root-cause attribution categories."""

    A_DOCUMENT_EXTRACTION = "A_document_extraction_error"
    B_STRUCTURE_FORMAT_CONVERSION = "B_structure_format_conversion_error"
    C_CONTRACT_SERIALIZATION = "C_contract_serialization_error"
    D_MATH_SEMANTIC_ERROR = "D_math_semantic_error"
    E_VERIFICATION_LIMITATION = "E_verification_limitation"
    F_SOURCE_DOCUMENT_DEFECT = "F_source_document_defect"
    G_EVALUATION_ERROR = "G_evaluation_error"


class ResponsibleEngine(StrEnum):
    CLAUDE_EXTRACTOR = "claude_document_intelligence"
    GEMINI_MIE = "gemini_mathematical_intelligence"
    SHARED_CONTRACT = "shared_cross_engine_contract"
    SOURCE_DOCUMENT = "original_exam_document"
    EVAL_INFRASTRUCTURE = "evaluation_harness"


class FormulaErrorAttribution(StrictModel):
    """Structured diagnostic attribution entry linking a formula failure to first-fault root cause."""

    formula_id: str
    record_id: str
    split_set: DatasetSplit
    primary_category: ErrorAttributionCategory
    secondary_categories: list[ErrorAttributionCategory] = Field(default_factory=list)
    first_fault_stage: str
    responsible_engine: ResponsibleEngine
    semantic_impact: str
    severity: int = Field(default=0, ge=0, le=4)
    raw_evidence: dict[str, Any] = Field(default_factory=dict)
    repro_path: str = ""
    engine_version: str = "mie-phase4"
    contract_version: str = "question-record/v1.1"
    fix_status: str = "open"
    regression_status: str = "tracked_in_dev"


def build_formula_evidence_record(
    *,
    formula_id: str,
    record_id: str,
    document_id: str,
    split_set: DatasetSplit,
    in_part: str = "stem",
    index_in_text: int = 0,
    page_numbers: list[int] | None = None,
    crop_regions: list[dict[str, Any]] | None = None,
    source_kind: str = "text-layer",
    raw_source: str = "none",
    latex_extracted: str = "",
    latex_normalized: str | None = None,
    omml_raw: str | None = None,
    ocr_raw: str | None = None,
    renders_syntax_ok: bool = True,
    structure_valid: bool | None = None,
    source_fidelity_status: str = "not_verified",
    upstream_flags: list[str] | None = None,
    contract_version: str = "question-record/v1.1",
    parse_ir: bool = True,
    precomputed_ir: CanonicalMathIR | None = None,
) -> tuple[FormulaEvidenceRecord, CanonicalMathIR | None]:
    """Build a complete FormulaEvidenceRecord preserving raw payloads and honest conversion loss."""
    norm_ltx = latex_normalized if latex_normalized is not None else latex_extracted
    loss_flags: list[str] = []
    if raw_source == "none":
        loss_flags.append("raw_glyph_runs_unavailable")

    ir: CanonicalMathIR | None = precomputed_ir
    if ir is None and parse_ir:
        if omml_raw and not norm_ltx.strip():
            ir = omml_to_ir(omml_raw, provenance=f"{record_id}:{formula_id}")
        else:
            ir = parse_to_canonical_ir(
                norm_ltx or latex_extracted,
                provenance=f"{record_id}:{formula_id}",
                source_format="omml" if omml_raw else "latex",
            )
        if omml_raw and norm_ltx.strip():
            om_ir = omml_to_ir(omml_raw, provenance=f"{record_id}:{formula_id}:omml")
            if om_ir.parse_ok and ir.parse_ok and om_ir.structural_hash != ir.structural_hash:
                loss_flags.append("omml_latex_structural_mismatch")

    canonical_ltx = ""
    if ir is not None and ir.parse_ok:
        canonical_ltx = ast_to_canonical_latex(ir.ast_root)
        if not ir.domain_str and ("domain" in norm_ltx.lower() or r"\to \mathbb{R}" in norm_ltx):
            loss_flags.append("domain_clause_partially_preserved")
        if ir.metadata.get("has_uninterpreted_func"):
            loss_flags.append("contains_uninterpreted_function_symbol")
        ep_status = VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED
    elif ir is not None:
        loss_flags.append(f"ir_lowering:{ir.diagnostic.value}")
        ep_status = VerificationEpistemicStatus.UNVERIFIABLE
    else:
        ep_status = VerificationEpistemicStatus.UNVERIFIABLE

    valid_src = source_kind if source_kind in ("text-layer", "ocr", "docx", "mixed", "synthetic") else "text-layer"
    valid_raw = raw_source if raw_source in ("none", "omml", "glyph_runs") else "none"
    uncertainty = list(upstream_flags or [])
    if source_fidelity_status != "verified" and "source_fidelity_not_verified" not in uncertainty:
        uncertainty.append("source_fidelity_not_verified")

    rec = FormulaEvidenceRecord(
        formula_id=formula_id,
        record_id=record_id,
        document_id=document_id,
        split_set=split_set,
        in_part=in_part,
        index_in_text=index_in_text,
        page_numbers=list(page_numbers or []),
        crop_regions=list(crop_regions or []),
        source_kind=valid_src,  # type: ignore[arg-type]
        raw_source=valid_raw,  # type: ignore[arg-type]
        ocr_raw=ocr_raw,
        omml_raw=omml_raw,
        latex_extracted=latex_extracted,
        latex_normalized=norm_ltx,
        canonical_latex=canonical_ltx,
        math_ast_sexpr=ir.canonical_sexpr if ir else "",
        structural_hash=ir.structural_hash if ir else "",
        math_object_kind=ir.kind.value if ir else "",
        variables=list(ir.variables) if ir else [],
        domain_str=ir.domain_str if ir else "",
        assumptions=list(ir.assumptions) if ir else [],
        units=ir.units if ir else "",
        conversion_loss_flags=loss_flags,
        renders_syntax_ok=renders_syntax_ok,
        structure_valid=structure_valid,
        source_fidelity_status=source_fidelity_status,
        semantic_parse_ok=bool(ir and ir.parse_ok),
        diagnostic_category=ir.diagnostic.value if ir else "",
        epistemic_status=ep_status,
        uncertainty_flags=uncertainty,
        contract_version=contract_version,
    )
    return rec, ir


def attribute_formula_outcome(
    *,
    formula_rec: FormulaEvidenceRecord,
    question_flags: list[str] | None = None,
    diagnostic: ParseDiagnosticCategory | None = None,
    epistemic_status: VerificationEpistemicStatus | None = None,
    dev_review_cause: str | None = None,
    dev_review_severity: int | None = None,
    contract_error: str | None = None,
) -> FormulaErrorAttribution | None:
    """Assign primary & secondary A–G root-cause attribution preserving first-fault responsibility."""
    q_flags = list(question_flags or [])
    secondary: list[ErrorAttributionCategory] = []

    if contract_error:
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.C_CONTRACT_SERIALIZATION,
            first_fault_stage="contract_import_validation",
            responsible_engine=ResponsibleEngine.SHARED_CONTRACT,
            semantic_impact=f"Contract serialization/schema failure: {contract_error}",
            severity=3,
            raw_evidence={"contract_error": contract_error},
        )

    if dev_review_cause:
        lc = dev_review_cause.lower()
        sev = dev_review_severity if dev_review_severity is not None else 3
        if lc in ("none", "minor_formatting"):
            return None if sev == 0 else FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION,
                first_fault_stage="latex_serialisation",
                responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
                semantic_impact="Minor formatting wrapper around clean prose.",
                severity=sev,
                raw_evidence={"dev_review_cause": dev_review_cause},
            )
        if any(k in lc for k in ("ocr", "font", "glyph", "hidden_ocr", "r1", "r3", "r5", "decimal")):
            return FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.A_DOCUMENT_EXTRACTION,
                first_fault_stage="pdf_glyph_or_ocr",
                responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
                semantic_impact=f"Upstream extraction corruption ({dev_review_cause}) alters mathematical symbols/digits.",
                severity=sev,
                raw_evidence={"dev_review_cause": dev_review_cause},
            )
        if any(k in lc for k in ("decoration", "overline", "fraction", "limits", "bracket", "overflow", "r2", "r4", "r6")):
            return FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION,
                first_fault_stage="2d_layout_reconstruction",
                responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
                semantic_impact=f"2D math layout reconstruction loss ({dev_review_cause}).",
                severity=sev,
                raw_evidence={"dev_review_cause": dev_review_cause},
            )
        if "source_defect" in lc or "typo" in lc:
            return FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.F_SOURCE_DOCUMENT_DEFECT,
                first_fault_stage="source_exam_pdf",
                responsible_engine=ResponsibleEngine.SOURCE_DOCUMENT,
                semantic_impact=f"Defect present in original published exam ({dev_review_cause}).",
                severity=sev,
                raw_evidence={"dev_review_cause": dev_review_cause},
            )

    # Check upstream OCR / glyph / unparsed extraction signals before blaming MIE semantics
    if diagnostic == ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION or (
        any(
            f in ("ocr-text", "glyph_mapping_error", "latex_replacement_glyph") or f.startswith("review:字体")
            for f in q_flags
        )
        and not formula_rec.semantic_parse_ok
    ):
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.A_DOCUMENT_EXTRACTION,
            first_fault_stage="upstream_ocr_or_font_map",
            responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
            semantic_impact="OCR/glyph corruption prevents faithful formula parsing.",
            severity=4 if diagnostic == ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION else 3,
            raw_evidence={"flags": q_flags, "diagnostic": diagnostic.value if diagnostic else ""},
        )

    if not formula_rec.renders_syntax_ok or "formula-unparsed" in q_flags or "formula-structure-damaged" in q_flags:
        if "omml_latex_structural_mismatch" in formula_rec.conversion_loss_flags:
            secondary.append(ErrorAttributionCategory.D_MATH_SEMANTIC_ERROR)
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION,
            secondary_categories=secondary,
            first_fault_stage="latex_delimiter_or_fraction_serialization",
            responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
            semantic_impact="Damaged LaTeX delimiter/brace/structure blocks symbolic lowering.",
            severity=3,
            raw_evidence={"flags": q_flags, "latex": formula_rec.latex_extracted[:120]},
        )

    if "omml_latex_structural_mismatch" in formula_rec.conversion_loss_flags:
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION,
            first_fault_stage="omml_vs_latex_codec",
            responsible_engine=ResponsibleEngine.GEMINI_MIE,
            semantic_impact="OMML lowering diverges structurally from extracted LaTeX.",
            severity=3,
            raw_evidence={"loss_flags": formula_rec.conversion_loss_flags},
        )

    if not formula_rec.semantic_parse_ok and diagnostic is not None:
        if diagnostic == ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT:
            return FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.G_EVALUATION_ERROR,
                first_fault_stage="formula_segment_boundary",
                responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
                semantic_impact="Non-mathematical prose/label extracted inside formula span.",
                severity=1,
                raw_evidence={"diagnostic": diagnostic.value, "latex": formula_rec.latex_extracted[:120]},
            )
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.D_MATH_SEMANTIC_ERROR,
            first_fault_stage="mie_canonical_ir_lowering",
            responsible_engine=ResponsibleEngine.GEMINI_MIE,
            semantic_impact=f"Clean formula failed MIE CanonicalMathIR lowering ({diagnostic.value}).",
            severity=3,
            raw_evidence={"diagnostic": diagnostic.value, "latex": formula_rec.latex_extracted[:120]},
        )

    if epistemic_status in (
        VerificationEpistemicStatus.UNVERIFIABLE,
        VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
    ):
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.E_VERIFICATION_LIMITATION,
            first_fault_stage="symbolic_proof_engine",
            responsible_engine=ResponsibleEngine.GEMINI_MIE,
            semantic_impact=f"Formula parsed cleanly into MathIR, but proof remained {epistemic_status.value}.",
            severity=2,
            raw_evidence={"structural_hash": formula_rec.structural_hash},
        )

    return None

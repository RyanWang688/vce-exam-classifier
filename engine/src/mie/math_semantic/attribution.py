"""Cross-Engine Formula Evidence Chain, Loss Detection & Unified A–G Error Attribution."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from pydantic import Field

from mie.data.schemas import (
    DatasetSplit,
    FormulaCandidateEvidence,
    FormulaEvidenceRecord,
    StrictModel,
    VerificationEpistemicStatus,
)
from mie.math_semantic.ir import CanonicalMathIR, FormulaEvaluationLedgerRow, ParseDiagnosticCategory
from mie.math_semantic.parser import parse_to_canonical_ir


class AttributionCertainty(StrEnum):
    """Epistemic evidence certainty separating confirmed vs suspected faults & missing evidence."""

    CONFIRMED_EXTRACTION_ERROR = "confirmed_extraction_error"
    SUSPECTED_EXTRACTION_ERROR = "suspected_extraction_error"
    CONFIRMED_CONVERSION_ERROR = "confirmed_conversion_error"
    SUSPECTED_CONVERSION_ERROR = "suspected_conversion_error"
    CONFIRMED_SEMANTIC_ERROR = "confirmed_semantic_error"
    SUSPECTED_SEMANTIC_ERROR = "suspected_semantic_error"
    UNSUPPORTED_MATH_STRUCTURE = "unsupported_math_structure"
    VERIFICATION_LIMITATION = "verification_limitation"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    UNKNOWN = "unknown"


class ErrorAttributionCategory(StrEnum):
    """Unified cross-engine A–G root-cause attribution categories."""

    A_DOCUMENT_EXTRACTION = "A_document_extraction_error"
    B_STRUCTURE_FORMAT_CONVERSION = "B_structure_format_conversion_error"
    C_CONTRACT_SERIALIZATION = "C_contract_serialization_error"
    D_MATH_SEMANTIC_ERROR = "D_math_semantic_error"
    E_VERIFICATION_LIMITATION = "E_verification_limitation"
    F_SOURCE_DOCUMENT_DEFECT = "F_source_document_defect"
    G_EVALUATION_ERROR = "G_EVALUATION_ERROR" if False else "G_evaluation_error"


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
    attribution_certainty: AttributionCertainty = AttributionCertainty.SUSPECTED_SEMANTIC_ERROR
    first_fault_stage: str
    responsible_engine: ResponsibleEngine
    semantic_impact: str
    severity: int = Field(default=0, ge=0, le=4)
    raw_evidence: dict[str, Any] = Field(default_factory=dict)
    repro_path: str = ""
    engine_version: str = "mie-phase4b"
    contract_version: str = "question-record/v1.1"
    fix_status: str = "open"
    regression_status: str = "tracked_in_dev"


def detect_ocr_degeneracy_flags(latex_str: str) -> list[str]:
    """Flag known math-OCR / MFR failure signatures (repetition loops, detached radicals, spurious superscripts)."""
    flags: list[str] = []
    s = (latex_str or "").strip()
    if not s:
        return ["empty_candidate"]
    if re.search(r"\b([A-Za-z])(?:\s+\1){3,}\b", s):
        flags.append("token_repetition_loop")
    if re.search(r"\\sqrt\s*\{\s*\\overline\{", s):
        flags.append("detached_overline_radical")
    if re.fullmatch(r"\^\{\\pi\}|\^\\pi", s):
        flags.append("isolated_pi_superscript")
    return flags


def ingest_formula_candidates(
    formula_rec: FormulaEvidenceRecord,
    raw_candidates: list[dict[str, Any]],
) -> FormulaEvidenceRecord:
    """Attach competing OCR/glyph/OMML candidates without silently overwriting original latex_extracted."""
    built: list[FormulaCandidateEvidence] = []
    hashes_ok: set[str] = set()
    unc_reasons = list(formula_rec.uncertainty_reasons)

    for idx, rc in enumerate(raw_candidates):
        if not isinstance(rc, dict):
            continue
        ltx = str(rc.get("latex") or rc.get("latex_normalized") or rc.get("latex_extracted") or "").strip()
        src_k = str(rc.get("source_kind") or rc.get("source") or "other")
        if src_k not in ("text-layer", "glyph_runs", "ocr", "pix2text_mfr", "omml", "other"):
            src_k = "other"
        deg = detect_ocr_degeneracy_flags(ltx)
        ir_c = parse_to_canonical_ir(ltx, provenance=f"{formula_rec.record_id}:cand#{idx}") if ltx else None
        ok_ir = bool(ir_c and ir_c.parse_ok and not deg)
        sh = ir_c.structural_hash if (ir_c and ir_c.parse_ok) else ""
        if sh:
            hashes_ok.add(sh)
        conf_raw = rc.get("confidence")
        conf_f = max(0.0, min(1.0, float(conf_raw))) if isinstance(conf_raw, (int, float)) else None
        built.append(
            FormulaCandidateEvidence(
                candidate_id=str(rc.get("candidate_id") or f"{formula_rec.formula_id}#c{idx}"),
                source_kind=src_k,  # type: ignore[arg-type]
                route=str(rc["route"]) if rc.get("route") is not None else None,
                latex=ltx,
                raw_payload=str(rc["raw"]) if rc.get("raw") is not None else None,
                confidence=conf_f,
                producer=dict(rc["producer"]) if isinstance(rc.get("producer"), dict) else {},
                font_decoding_evidence=dict(rc.get("font_decoding_evidence") or {}),
                glyph_verification=dict(rc.get("verification") or {}) if isinstance(rc.get("verification"), dict) else {},
                spatial_bbox=rc.get("spatial_bbox") if isinstance(rc.get("spatial_bbox"), dict) else None,
                renders_syntax_ok=bool(rc.get("renders", True)) and not bool(deg),
                math_ir_parse_ok=ok_ir,
                structural_hash=sh,
                degeneracy_flags=deg,
            )
        )
        for df in deg:
            tag = f"candidate_degeneracy:{df}"
            if tag not in unc_reasons:
                unc_reasons.append(tag)

    conflict = len(hashes_ok) > 1 or any(bool(c.degeneracy_flags) for c in built)
    if not built:
        status = "single_source"
        rationale = "Only primary extracted string available; candidate list empty."
    elif len(hashes_ok) == 1 and all(c.math_ir_parse_ok for c in built):
        status = "agreed"
        rationale = "All preserved candidates lower to identical CanonicalMathIR structural_hash; awaiting source_fidelity."
    elif conflict:
        status = "conflicting"
        if "candidate_structural_conflict" not in unc_reasons:
            unc_reasons.append("candidate_structural_conflict")
        rationale = "Candidates diverge structurally or trigger degeneracy detectors; primary latex_extracted retained unmodified."
    else:
        status = "unverified"
        rationale = "Partial candidate parsing; original extracted evidence retained without substitution."

    return formula_rec.model_copy(
        update={
            "candidates": built,
            "candidate_conflict": conflict,
            "candidate_agreement_status": status,
            "selection_rationale": rationale,
            "uncertainty_reasons": unc_reasons,
        }
    )


def build_formula_evaluation_ledger_row(
    formula_rec: FormulaEvidenceRecord,
    ir: CanonicalMathIR | None,
    *,
    epistemic_status: VerificationEpistemicStatus = VerificationEpistemicStatus.UNVERIFIABLE,
) -> FormulaEvaluationLedgerRow:
    """Construct the 12-stage formula evaluation ledger row cleanly separating parse vs correctness."""
    raw_present = bool((formula_rec.latex_extracted or "").strip() or formula_rec.omml_raw or formula_rec.ocr_raw)
    src_avail = formula_rec.raw_source != "none" or bool(formula_rec.crop_regions)
    diag = ir.diagnostic if ir is not None else ParseDiagnosticCategory.SEMANTIC_LOWERING_ERROR
    syntax_ok = bool(formula_rec.renders_syntax_ok and diag != ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX)
    struct_ok = bool(
        syntax_ok
        and diag
        not in (
            ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION,
            ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT,
        )
    )
    ast_ok = bool(ir is not None and ir.parse_ok and ir.ast_root is not None)
    ir_ok = bool(ast_ok and bool(ir.structural_hash))
    domain_need = bool(
        re.search(r"\\to\s*(?:\\mathbb\{R\}|R)|\\in\b|\\setminus|\\overline|\\le|\\ge|<|>|\\ne", formula_rec.latex_normalized or "")
    )
    domain_kept = (not domain_need) or bool(
        ir
        and (
            ir.constraints
            or ir.domain_str
            or ir.domain_constraints
            or any(
                t in ir.canonical_sexpr
                for t in (
                    "Conjugate",
                    "SetIn",
                    "Complement",
                    "FunctionSignature",
                    "ConditionSet",
                    "SetBuilder",
                    "MappingTransform",
                    "LessThan",
                    "StrictLessThan",
                    "GreaterThan",
                    "StrictGreaterThan",
                    "ChainedAnd",
                    "Piecewise",
                    "Interval",
                )
            )
        )
    )
    sem_state = "valid" if (ir_ok and not formula_rec.unusable_evidence_reasons) else (
        "diagnostic_excluded" if not struct_ok else "failed"
    )
    abstain = (not ir_ok) or (formula_rec.source_fidelity_status != "verified") or bool(formula_rec.unusable_evidence_reasons)
    return FormulaEvaluationLedgerRow(
        formula_id=formula_rec.formula_id,
        record_id=formula_rec.record_id,
        document_id=formula_rec.document_id,
        raw_input_present=raw_present,
        input_structurally_complete=struct_ok,
        claude_extracted_latex=formula_rec.latex_extracted,
        source_evidence_available=src_avail,
        latex_syntax_valid=syntax_ok,
        math_structure_complete=struct_ok,
        math_ast_built=ast_ok,
        math_ir_built=ir_ok,
        domain_and_assumptions_preserved=bool(ir_ok and domain_kept),
        math_semantics_status=sem_state,
        symbolic_proof_status=epistemic_status.value,
        abstention_required=abstain,
        diagnostic_category=diag.value,
        structural_hash=ir.structural_hash if ir else "",
    )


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
    from mie.math_semantic.codecs import ast_to_canonical_latex, omml_to_ir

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
    formula_flags: list[str] | None = None,
    diagnostic: ParseDiagnosticCategory | None = None,
    epistemic_status: VerificationEpistemicStatus | None = None,
    dev_review_cause: str | None = None,
    dev_review_severity: int | None = None,
    contract_error: str | None = None,
) -> FormulaErrorAttribution | None:
    """Assign primary/secondary A–G root cause + epistemic certainty respecting raw evidence boundaries."""
    q_ctx_flags = list(question_flags or [])
    f_flags = list(formula_flags if formula_flags is not None else formula_rec.uncertainty_flags)
    has_raw_source = formula_rec.raw_source != "none"
    secondary: list[ErrorAttributionCategory] = []

    if contract_error:
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.C_CONTRACT_SERIALIZATION,
            attribution_certainty=AttributionCertainty.CONFIRMED_SEMANTIC_ERROR,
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
                attribution_certainty=AttributionCertainty.CONFIRMED_EXTRACTION_ERROR,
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
                attribution_certainty=AttributionCertainty.CONFIRMED_EXTRACTION_ERROR,
                first_fault_stage="pdf_glyph_or_ocr",
                responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
                semantic_impact=f"Human crop/page review confirmed extraction corruption ({dev_review_cause}).",
                severity=sev,
                raw_evidence={"dev_review_cause": dev_review_cause},
            )
        if any(k in lc for k in ("decoration", "overline", "fraction", "limits", "bracket", "overflow", "r2", "r4", "r6")):
            return FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION,
                attribution_certainty=AttributionCertainty.CONFIRMED_EXTRACTION_ERROR,
                first_fault_stage="2d_layout_reconstruction",
                responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
                semantic_impact=f"Human crop/page review confirmed 2D layout reconstruction loss ({dev_review_cause}).",
                severity=sev,
                raw_evidence={"dev_review_cause": dev_review_cause},
            )
        if "source_defect" in lc or "typo" in lc:
            return FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.F_SOURCE_DOCUMENT_DEFECT,
                attribution_certainty=AttributionCertainty.CONFIRMED_EXTRACTION_ERROR,
                first_fault_stage="source_exam_pdf",
                responsible_engine=ResponsibleEngine.SOURCE_DOCUMENT,
                semantic_impact=f"Defect present in original published exam ({dev_review_cause}).",
                severity=sev,
                raw_evidence={"dev_review_cause": dev_review_cause},
            )

    # Without raw glyph/OMML or human crop verification, heuristic extraction faults remain SUSPECTED (never CONFIRMED)
    explicit_ocr_glyph = diagnostic == ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION
    flag_ocr_hint = any(
        f in ("ocr-text", "glyph_mapping_error", "latex_replacement_glyph") or f.startswith("review:字体")
        for f in [*f_flags, *q_ctx_flags]
    )
    if explicit_ocr_glyph or (flag_ocr_hint and not formula_rec.semantic_parse_ok):
        cert = (
            AttributionCertainty.CONFIRMED_EXTRACTION_ERROR
            if (explicit_ocr_glyph and has_raw_source)
            else AttributionCertainty.SUSPECTED_EXTRACTION_ERROR
        )
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.A_DOCUMENT_EXTRACTION,
            attribution_certainty=cert,
            first_fault_stage="upstream_ocr_or_font_map",
            responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
            semantic_impact="OCR/glyph corruption prevents faithful formula parsing.",
            severity=4 if explicit_ocr_glyph else 3,
            raw_evidence={"formula_flags": f_flags, "question_flags": q_ctx_flags, "raw_source": formula_rec.raw_source, "diagnostic": diagnostic.value if diagnostic else ""},
        )

    # Never mis-attribute a cleanly parsed formula solely because a sibling formula on the parent question had a flag
    formula_syntax_damaged = (not formula_rec.renders_syntax_ok) or any(
        fl in ("formula-unparsed", "formula-structure-damaged") for fl in f_flags
    ) or (not formula_rec.semantic_parse_ok and any(fl in ("formula-unparsed", "formula-structure-damaged") for fl in q_ctx_flags))
    if formula_syntax_damaged or (diagnostic == ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX and not formula_rec.semantic_parse_ok):
        if "omml_latex_structural_mismatch" in formula_rec.conversion_loss_flags:
            secondary.append(ErrorAttributionCategory.D_MATH_SEMANTIC_ERROR)
        cert = (
            AttributionCertainty.CONFIRMED_CONVERSION_ERROR
            if (has_raw_source or not formula_rec.renders_syntax_ok)
            else AttributionCertainty.SUSPECTED_CONVERSION_ERROR
        )
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION,
            secondary_categories=secondary,
            attribution_certainty=cert,
            first_fault_stage="latex_delimiter_or_fraction_serialization",
            responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
            semantic_impact="Damaged LaTeX delimiter/brace/structure blocks symbolic lowering.",
            severity=3,
            raw_evidence={"formula_flags": f_flags, "raw_source": formula_rec.raw_source, "latex": formula_rec.latex_extracted[:120]},
        )

    if "omml_latex_structural_mismatch" in formula_rec.conversion_loss_flags:
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION,
            attribution_certainty=AttributionCertainty.CONFIRMED_CONVERSION_ERROR,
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
                attribution_certainty=AttributionCertainty.SUSPECTED_EXTRACTION_ERROR if not has_raw_source else AttributionCertainty.CONFIRMED_EXTRACTION_ERROR,
                first_fault_stage="formula_segment_boundary",
                responsible_engine=ResponsibleEngine.CLAUDE_EXTRACTOR,
                semantic_impact="Non-mathematical prose/label extracted inside formula span.",
                severity=1,
                raw_evidence={"diagnostic": diagnostic.value, "latex": formula_rec.latex_extracted[:120]},
            )
        if diagnostic == ParseDiagnosticCategory.MISSING_EXTERNAL_CONTEXT:
            return FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.D_MATH_SEMANTIC_ERROR,
                attribution_certainty=AttributionCertainty.INSUFFICIENT_EVIDENCE,
                first_fault_stage="missing_external_context",
                responsible_engine=ResponsibleEngine.SHARED_CONTRACT,
                semantic_impact="Insufficient context / diagram definition for standalone semantic lowering.",
                severity=2,
                raw_evidence={"diagnostic": diagnostic.value},
            )
        if diagnostic == ParseDiagnosticCategory.UNSUPPORTED_MATH_SYNTAX:
            return FormulaErrorAttribution(
                formula_id=formula_rec.formula_id,
                record_id=formula_rec.record_id,
                split_set=formula_rec.split_set,
                primary_category=ErrorAttributionCategory.D_MATH_SEMANTIC_ERROR,
                attribution_certainty=AttributionCertainty.UNSUPPORTED_MATH_STRUCTURE,
                first_fault_stage="unsupported_math_structure",
                responsible_engine=ResponsibleEngine.GEMINI_MIE,
                semantic_impact=f"Structure explicitly outside supported grammar ({diagnostic.value}).",
                severity=2,
                raw_evidence={"diagnostic": diagnostic.value, "latex": formula_rec.latex_extracted[:120]},
            )
        cert = (
            AttributionCertainty.CONFIRMED_SEMANTIC_ERROR
            if (formula_rec.source_fidelity_status == "verified" or diagnostic == ParseDiagnosticCategory.SANDBOX_SAFETY_BLOCK)
            else AttributionCertainty.SUSPECTED_SEMANTIC_ERROR
        )
        return FormulaErrorAttribution(
            formula_id=formula_rec.formula_id,
            record_id=formula_rec.record_id,
            split_set=formula_rec.split_set,
            primary_category=ErrorAttributionCategory.D_MATH_SEMANTIC_ERROR,
            attribution_certainty=cert,
            first_fault_stage="mie_canonical_ir_lowering",
            responsible_engine=ResponsibleEngine.GEMINI_MIE,
            semantic_impact=f"Formula failed MIE CanonicalMathIR lowering ({diagnostic.value}).",
            severity=3,
            raw_evidence={"diagnostic": diagnostic.value, "raw_source": formula_rec.raw_source, "latex": formula_rec.latex_extracted[:120]},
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
            attribution_certainty=AttributionCertainty.VERIFICATION_LIMITATION,
            first_fault_stage="symbolic_proof_engine",
            responsible_engine=ResponsibleEngine.GEMINI_MIE,
            semantic_impact=f"Formula parsed cleanly into MathIR, but proof remained {epistemic_status.value}.",
            severity=2,
            raw_evidence={"structural_hash": formula_rec.structural_hash},
        )

    return None

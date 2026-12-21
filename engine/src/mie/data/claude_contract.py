"""Cross-Engine Contract v1.0 / v1.1 & Bank v2 Interoperability, Evidence Admission & Ledger Reconciliation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import Field

from mie.data.admission import (
    POLICY_VERSION,
    EvidenceDrivenAdmissionPolicy,
    has_damaged_latex_syntax,
)
from mie.data.dedupe import (
    CorpusRelationshipAnalyzer,
    QuestionDeduplicator,
    QuestionRelationshipType,
    compute_content_hash,
)
from mie.data.migration import VceBankAdapter, _normalize_difficulty, _normalize_parts, _normalize_qtype
from mie.data.reconciliation import LedgerEntry, ReconciliationReport
from mie.data.schemas import (
    SEALED_SPLITS,
    AnswerSpec,
    CanonicalPaper,
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    FormulaEvidenceRecord,
    OriginType,
    Provenance,
    QualityTier,
    SourceFidelityEvidence,
    StrictModel,
    Unit,
    UsagePermissionTier,
    VerificationEpistemicStatus,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.data.taxonomy import canonicalize_topic, normalize_subject, normalize_unit
from mie.math_engine.latex_parser import extract_latex_blocks
from mie.math_semantic.attribution import (
    FormulaErrorAttribution,
    attribute_formula_outcome,
    build_formula_evidence_record,
    ingest_formula_candidates,
)
from mie.math_semantic.ir import CanonicalMathIR, ParseDiagnosticCategory
from mie.math_semantic.parser import parse_to_canonical_ir

SPLIT_NAME_MAP: dict[str, DatasetSplit] = {
    "dev": DatasetSplit.DEV,
    "val": DatasetSplit.VAL,
    "holdout": DatasetSplit.HOLDOUT_SEALED,
    "holdout_sealed": DatasetSplit.HOLDOUT_SEALED,
    "blind_vcaa": DatasetSplit.BLIND_EXTERNAL_SEALED,
    "blind_itute": DatasetSplit.BLIND_EXTERNAL_SEALED,
    "blind_external_sealed": DatasetSplit.BLIND_EXTERNAL_SEALED,
    "synthetic_benchmark": DatasetSplit.SYNTHETIC_BENCHMARK,
    "production": DatasetSplit.PRODUCTION,
}


def has_damaged_latex(text: str) -> str | None:
    """Backward-compatible wrapper around EvidenceDrivenAdmissionPolicy's LaTeX syntax checker."""
    return has_damaged_latex_syntax(text)


class ClaudeBankHandoffReport(StrictModel):
    run_id: str = ""
    schema_version_seen: int = 2
    contract_version_seen: str = "vce-question-bank/v2"
    policy_version: str = POLICY_VERSION
    tenant_id: str
    default_split: DatasetSplit
    papers_imported: int
    questions_parsed: int
    questions_accepted: int
    stored_in_db_count: int = 0
    duplicates_skipped: int = 0
    exact_duplicates_linked: int = 0
    near_duplicates_linked: int = 0
    template_families_count: int = 0
    structural_links_count: int = 0
    archive_only_count: int = 0
    missing_answers_count: int = 0
    rag_eligible_count: int = 0
    admitted_for_generation_count: int = 0
    retrievable_count: int = 0
    quarantined_count: int = 0
    quarantine_reasons: dict[str, int] = Field(default_factory=dict)
    formulas_extracted_count: int = 0
    attributions_count: int = 0
    warnings: list[str] = Field(default_factory=list)
    reconciliation: ReconciliationReport | None = None
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ContractV12LifecycleReplayReport(StrictModel):
    """Structured audit report for Cross-Engine Contract v1.2 occurrence lifecycle event replay."""

    events_seen: int = 0
    events_applied: int = 0
    corrected_count: int = 0
    withdrawn_count: int = 0
    inserted_count: int = 0
    stale_marked_count: int = 0
    revoked_marked_count: int = 0
    questions_updated_count: int = 0
    index_invalidated_count: int = 0
    skipped_other_split_count: int = 0
    unmatched_record_count: int = 0


def _normalize_fingerprint(fp: Any) -> tuple[str | None, str | None]:
    """Extract canonical fingerprint hex value and optional scorer_version from v1.1 str or v1.2 dict."""
    if isinstance(fp, dict):
        val = fp.get("value")
        ver = fp.get("scorer_version")
        return (str(val) if val else None, str(ver) if ver else None)
    if fp:
        return (str(fp), None)
    return (None, None)


def _is_contract_v1_record(item: Any) -> bool:
    return isinstance(item, dict) and item.get("contract") == "question-record/v1" or (
        isinstance(item, dict) and "contract" in item and "record_id" in item and "document" in item
    )


def _cached_parse_ir(raw_ltx: str, provenance: str, cache: dict[str, CanonicalMathIR]) -> CanonicalMathIR:
    hit = cache.get(raw_ltx)
    if hit is not None:
        return hit
    ir = parse_to_canonical_ir(raw_ltx, provenance=provenance)
    if len(cache) < 25_000:
        cache[raw_ltx] = ir
    return ir


def _convert_contract_v1_record(
    rec: dict[str, Any],
    *,
    default_split: DatasetSplit,
    tenant_id: str,
    allow_sealed: bool,
) -> tuple[CanonicalPaper, CanonicalQuestion, dict[str, Any], bool, str | None]:
    policy = EvidenceDrivenAdmissionPolicy()
    c_name = str(rec.get("contract") or "")
    c_minor = rec.get("contract_minor")
    contract_valid, contract_err = policy.validate_contract_header(
        c_name,
        int(c_minor) if isinstance(c_minor, int) else None,
    )

    doc = rec.get("document") or {}
    ds = rec.get("dataset") or {}
    raw_set_opt = ds.get("set")
    if raw_set_opt is not None and str(raw_set_opt).strip():
        raw_set = str(raw_set_opt).strip().lower()
        if raw_set not in SPLIT_NAME_MAP:
            raise DatasetLeakageError(
                f"Refusing unknown dataset split '{raw_set}' on record '{rec.get('record_id')}' (fail-closed)"
            )
        split = SPLIT_NAME_MAP[raw_set]
    else:
        raw_set = default_split.value
        split = default_split
    if split in SEALED_SPLITS and not allow_sealed:
        raise DatasetLeakageError(
            f"Refusing sealed split record '{rec.get('record_id')}' ({raw_set}) during contract import"
        )

    sha = str(doc.get("sha256") or "")
    subj = normalize_subject(doc.get("subject"))
    year_raw = doc.get("year")
    year_val = int(year_raw) if isinstance(year_raw, int) and 1980 <= year_raw <= 2035 else None
    input_type = str(doc.get("input_type") or "vce")
    paper_id = sha or str(rec.get("record_id") or "").split(":", 1)[0] or "unknown-paper"

    paper = CanonicalPaper(
        paper_id=paper_id,
        subject=subj,
        unit=Unit.UNIT_3_4,
        year=year_val,
        publisher=doc.get("publisher"),
        paper_title=str(doc.get("file_name") or ""),
        paper_type=doc.get("paper_type"),
        kind="report" if "report" in input_type else "exam",
        file_name=str(doc.get("file_name") or ""),
        file_type=str(doc.get("file_type") or "pdf"),
        file_sha256=sha or None,
        split_set=split,
        tenant_id=tenant_id,
    )

    q_blk = rec.get("question") or {}
    content = rec.get("content") or {}
    marks_blk = rec.get("marks") or {}
    assets = rec.get("assets") or {}
    qual = rec.get("quality") or {}
    raw_parts = q_blk.get("parts") or []
    parts = _normalize_parts({"sub_parts": raw_parts})
    marks_val = marks_blk.get("value")
    marks_int = max(0, int(marks_val)) if isinstance(marks_val, (int, float)) else 0
    parts_consistent = marks_blk.get("parts_consistent")
    marks_mismatch = (marks_val is None) or (parts_consistent is False) or (
        bool(parts) and sum(p.marks for p in parts) != marks_int
    )

    # Answers may optionally be attached downstream in tests or enriched exports
    answers: list[AnswerSpec] = []
    for a in rec.get("answers") or []:
        if isinstance(a, dict):
            lbl = str(a.get("label") or "ans")
            val = str(a.get("value") or a.get("value_latex") or "").strip()
            if val:
                answers.append(AnswerSpec(label=lbl, value_latex=val))

    ver_blk = rec.get("verification") if isinstance(rec.get("verification"), dict) else None
    adm_blk = rec.get("admission") if isinstance(rec.get("admission"), dict) else {}
    q_flags = [str(f) for f in (qual.get("flags") or [])]

    titan_ev_raw = rec.get("evidence")
    titan_status: Any = "unprovided"
    titan_defects: list[str] = []
    if isinstance(titan_ev_raw, dict) and titan_ev_raw.get("schema") == "titan-evidence/v1":
        raw_tstat = str(titan_ev_raw.get("question") or "not_verified").strip()
        titan_status = raw_tstat if raw_tstat in ("known_defect", "insufficient_evidence", "not_verified") else "not_verified"
        titan_defects = [str(d) for d in (titan_ev_raw.get("defects") or [])]
        for td in titan_defects:
            if td not in q_flags:
                q_flags.append(td)

    try:
        conf_val: float | None = float(content["confidence"]) if content.get("confidence") is not None else None
        if conf_val is not None:
            conf_val = max(0.0, min(1.0, conf_val))
    except (TypeError, ValueError):
        conf_val = 0.0
        q_flags.append("invalid_extraction_confidence")

    if ver_blk is not None:
        sf_raw = ver_blk.get("source_fidelity") or {}
        sf_ev = SourceFidelityEvidence(
            status=str(sf_raw.get("status") or "not_verified"),  # type: ignore[arg-type]
            method=sf_raw.get("method"),
            scope=sf_raw.get("scope"),
            evidence_ref=sf_raw.get("evidence_ref"),
        )
        unc_flags = [str(u) for u in (ver_blk.get("uncertainty") or [])]
        for qf in q_flags:
            if qf not in unc_flags:
                unc_flags.append(qf)
        ev_bundle = policy.build_evidence_bundle(
            extraction_confidence=conf_val,
            warning_free=bool(ver_blk.get("warning_free", not q_flags)),
            latex_syntax_ok=bool(ver_blk.get("latex_syntax_ok", False)),
            structure_valid=ver_blk.get("structure_valid"),
            source_fidelity=sf_ev,
            semantics_status=str(ver_blk.get("semantics") or "not_assessed"),  # type: ignore[arg-type]
            answers_status=str(ver_blk.get("answers") or "not_assessed"),  # type: ignore[arg-type]
            teacher_review_status=str(ver_blk.get("teacher_review") or "not_assessed"),  # type: ignore[arg-type]
            uncertainty_flags=unc_flags,
            titan_evidence_status=titan_status,
            titan_defects=titan_defects,
            contract_version=f"{c_name or 'unknown'}.{c_minor or 0}",
            kb_eligible_legacy_hint=qual.get("kb_eligible"),
        )
    else:
        # Contract v1.0 without v1.1 verification -> fail-closed: source_fidelity = not_verified
        ev_bundle = policy.build_evidence_bundle(
            extraction_confidence=conf_val,
            warning_free=(not q_flags and bool(qual.get("kb_eligible", False))),
            latex_syntax_ok=(has_damaged_latex_syntax(str(content.get("text") or "")) is None),
            structure_valid=None,
            source_fidelity=SourceFidelityEvidence(status="not_verified"),
            semantics_status="not_assessed",
            answers_status="not_assessed",
            teacher_review_status="not_assessed",
            uncertainty_flags=list(dict.fromkeys([*q_flags, "missing_v1_1_verification_evidence"])),
            titan_evidence_status=titan_status,
            titan_defects=titan_defects,
            contract_version=f"{c_name or 'question-record/v1'}.{c_minor or 0}",
            kb_eligible_legacy_hint=qual.get("kb_eligible"),
        )

    rid = str(rec.get("record_id") or "")
    q = CanonicalQuestion(
        source_id=rid,
        subject=subj,
        unit=normalize_unit(doc.get("unit") if isinstance(doc.get("unit"), str) else None),
        topic=canonicalize_topic(str(rec.get("topic") or "Unclassified")),
        question_type=_normalize_qtype(q_blk.get("type")),
        marks=marks_int,
        difficulty=_normalize_difficulty(rec.get("difficulty") if isinstance(rec.get("difficulty"), str) else None),
        stem=str(content.get("text") or ""),
        parts=parts,
        answers=answers,
        split_set=split,
        quality_tier=QualityTier.RAW_PARSED,
        input_type=input_type,
        verification_status=VerificationEpistemicStatus.UNVERIFIABLE,
        verification_evidence=ev_bundle,
        marks_mismatch=marks_mismatch,
        provenance=Provenance(
            origin_type=OriginType.EXAM_PARSED,
            paper_id=paper_id,
            file_sha256=sha or None,
            source_label=f"{doc.get('file_name', '')}#{q_blk.get('section', '-')}:{q_blk.get('number', '')}",
            publisher=doc.get("publisher"),
            year=year_val,
            paper_type=doc.get("paper_type"),
            spec_rule_versions=[f"parser:{(rec.get('parser') or {}).get('commit', 'unknown')}"],
            created_by="claude_contract_v1",
            tenant_id=tenant_id,
        ),
        snapshot_asset=assets.get("snapshot"),
        legacy_passthrough={
            "pages": q_blk.get("pages") or [],
            "regions": q_blk.get("regions") or [],
            "heading_box": q_blk.get("heading_box"),
            "section": q_blk.get("section"),
            "number": q_blk.get("number"),
            "assets": assets,
            "quality_flags": q_flags,
            "content_source": content.get("source"),
            "upstream_admission_tier": adm_blk.get("tier"),
            "formulas_count": len(rec.get("formulas") or []),
        },
    )
    q.content_hash = compute_content_hash(q)
    return paper, q, rec, contract_valid, contract_err


def ingest_claude_bank_export(
    payload: dict[str, Any] | list[dict[str, Any]],
    *,
    repo: SQLiteQuestionRepository | None = None,
    deduper: QuestionDeduplicator | None = None,
    default_split: DatasetSplit = DatasetSplit.DEV,
    tenant_id: str = "shared_vcaa",
    allow_sealed: bool = False,
    min_rag_confidence: float = 0.85,
    parse_formula_ir: bool = False,
    run_id: str | None = None,
) -> tuple[ClaudeBankHandoffReport, list[CanonicalPaper], list[CanonicalQuestion]]:
    """Ingest Contract v1.0/v1.1 or Bank v2 exports with EvidenceDrivenAdmission & Zero-Loss Reconciliation."""
    if default_split in SEALED_SPLITS and not allow_sealed:
        raise DatasetLeakageError(
            f"Refusing to ingest into sealed split '{default_split.value}' via interactive handoff"
        )

    batch_run_id = run_id or f"ingest-{uuid.uuid4().hex[:10]}"
    policy = EvidenceDrivenAdmissionPolicy()
    ir_cache: dict[str, CanonicalMathIR] = {}
    warnings: list[str] = []

    raw_items = payload if isinstance(payload, list) else (
        [payload] if _is_contract_v1_record(payload) else (payload.get("questions") or [])
    )
    is_contract_v1 = bool(raw_items and _is_contract_v1_record(raw_items[0]))

    papers_by_id: dict[str, CanonicalPaper] = {}
    questions: list[CanonicalQuestion] = []
    raw_by_sid: dict[str, dict[str, Any]] = {}
    contract_state_by_sid: dict[str, tuple[bool, str | None, str | None]] = {}
    schema_ver = 1
    contract_ver_seen = "question-record/v1.1" if is_contract_v1 else "vce-question-bank/v2"

    if is_contract_v1:
        schema_ver = int(raw_items[0].get("contract_minor") or 0) if isinstance(raw_items[0], dict) else 1
        contract_ver_seen = f"question-record/v1.{schema_ver}"
        for rec in raw_items:
            if not isinstance(rec, dict):
                continue
            p, q, orig, c_valid, c_err = _convert_contract_v1_record(
                rec,
                default_split=default_split,
                tenant_id=tenant_id,
                allow_sealed=allow_sealed,
            )
            papers_by_id.setdefault(p.paper_id, p)
            questions.append(q)
            raw_by_sid[q.source_id] = orig
            adm_tier = str((orig.get("admission") or {}).get("tier") or "")
            contract_state_by_sid[q.source_id] = (c_valid, c_err, adm_tier or None)
    else:
        schema_ver = 1 if isinstance(payload, list) else int(payload.get("schema_version", 2))
        if schema_ver not in (1, 2, 3):
            warnings.append(f"Unexpected schema_version={schema_ver}; failing closed on admission unless verified")
        raw_q_list = raw_items
        for rq in raw_q_list:
            if isinstance(rq, dict) and rq.get("source_id"):
                raw_by_sid[str(rq["source_id"])] = rq

        papers_list, questions = VceBankAdapter.import_payload(
            payload,
            default_split=default_split,
            tenant_id=tenant_id,
        )
        for p in papers_list:
            papers_by_id[p.paper_id] = p

        for q in questions:
            if q.split_set in SEALED_SPLITS and not allow_sealed:
                raise DatasetLeakageError(f"Blocked sealed split record {q.source_id} during Claude handoff")
            rq = raw_by_sid.get(q.source_id, {})
            if rq.get("input_type"):
                q.input_type = str(rq["input_type"])
            # Upgrade legacy OriginType to EXAM_PARSED unless explicitly authored
            q.provenance.origin_type = OriginType.EXAM_PARSED

            raw_conf = rq.get("extraction_confidence", rq.get("confidence", 1.0))
            flags: list[str] = []
            try:
                conf_v = max(0.0, min(1.0, float(raw_conf)))
            except (TypeError, ValueError):
                conf_v = 0.0
                flags.append("invalid_extraction_confidence")
            if conf_v < min_rag_confidence:
                flags.append("low_extraction_confidence")

            ver_raw = rq.get("verification") if isinstance(rq.get("verification"), dict) else None
            if ver_raw is not None:
                sf_raw = ver_raw.get("source_fidelity") or {}
                sf_ev = SourceFidelityEvidence(
                    status=str(sf_raw.get("status") or "not_verified"),  # type: ignore[arg-type]
                    method=sf_raw.get("method"),
                    scope=sf_raw.get("scope"),
                    evidence_ref=sf_raw.get("evidence_ref"),
                )
                unc = [str(u) for u in (ver_raw.get("uncertainty") or [])]
                for fl in flags:
                    if fl not in unc:
                        unc.append(fl)
                q.verification_evidence = policy.build_evidence_bundle(
                    extraction_confidence=conf_v,
                    warning_free=bool(ver_raw.get("warning_free", not flags)),
                    latex_syntax_ok=bool(ver_raw.get("latex_syntax_ok", has_damaged_latex_syntax(q.stem + " " + " ".join(p.text for p in q.parts)) is None)),
                    structure_valid=ver_raw.get("structure_valid"),
                    source_fidelity=sf_ev,
                    semantics_status=str(ver_raw.get("semantics") or "not_assessed"),  # type: ignore[arg-type]
                    answers_status=str(ver_raw.get("answers") or "not_assessed"),  # type: ignore[arg-type]
                    teacher_review_status=str(ver_raw.get("teacher_review") or "not_assessed"),  # type: ignore[arg-type]
                    uncertainty_flags=unc,
                    contract_version=f"vce-question-bank/v{schema_ver}",
                )
            else:
                q.verification_evidence = policy.build_evidence_bundle(
                    extraction_confidence=conf_v,
                    warning_free=(conf_v >= min_rag_confidence and not flags),
                    latex_syntax_ok=(has_damaged_latex_syntax(q.stem + " " + " ".join(p.text for p in q.parts)) is None),
                    source_fidelity=SourceFidelityEvidence(status="not_verified"),
                    uncertainty_flags=list(dict.fromkeys([*flags, "missing_source_fidelity_evidence"])),
                    contract_version=f"vce-question-bank/v{schema_ver}",
                )
            contract_ok = schema_ver in (1, 2, 3)
            adm_tier = str((rq.get("admission") or {}).get("tier") or "") if isinstance(rq.get("admission"), dict) else ""
            contract_state_by_sid[q.source_id] = (
                contract_ok,
                None if contract_ok else f"unsupported_schema_version:{schema_ver}",
                adm_tier or None,
            )

    # Extract formula-level evidence records & A-G attributions cleanly
    all_formula_recs: list[FormulaEvidenceRecord] = []
    all_attributions: list[FormulaErrorAttribution] = []
    for q in questions:
        rq = raw_by_sid.get(q.source_id, {})
        raw_formulas = rq.get("formulas") if isinstance(rq.get("formulas"), list) else None
        q_flags = q.legacy_passthrough.get("quality_flags") or []
        pages = list(q.legacy_passthrough.get("pages") or [])
        regions = list(q.legacy_passthrough.get("regions") or [])
        sf_status = q.verification_evidence.source_fidelity.status
        q_formula_recs: list[FormulaEvidenceRecord] = []

        if raw_formulas is not None:
            for f_entry in raw_formulas:
                if not isinstance(f_entry, dict):
                    continue
                ltx_ext = str(f_entry.get("latex_extracted") or "")
                ltx_norm = str(f_entry.get("latex_normalized") or ltx_ext)
                renders = bool(f_entry.get("renders", True))
                f_flags = [str(x) for x in (f_entry.get("flags") or [])]
                ir = _cached_parse_ir(ltx_norm, q.source_id, ir_cache) if parse_formula_ir else None
                frec, ir_obj = build_formula_evidence_record(
                    formula_id=str(f_entry.get("formula_id") or f"{q.source_id}#f{len(q_formula_recs)}"),
                    record_id=q.source_id,
                    document_id=q.provenance.paper_id or "",
                    split_set=q.split_set,
                    in_part=str(f_entry.get("in") or "stem"),
                    index_in_text=int(f_entry.get("index_in_text") or 0),
                    page_numbers=pages,
                    crop_regions=regions,
                    source_kind=str(f_entry.get("source") or "text-layer"),
                    raw_source=str(f_entry.get("raw_source") or "none"),
                    latex_extracted=ltx_ext,
                    latex_normalized=ltx_norm,
                    renders_syntax_ok=renders,
                    structure_valid=q.verification_evidence.structure_valid,
                    source_fidelity_status=sf_status,
                    upstream_flags=f_flags,
                    contract_version=contract_ver_seen,
                    parse_ir=parse_formula_ir,
                    precomputed_ir=ir,
                )
                if ir is not None:
                    frec.semantic_parse_ok = ir.parse_ok
                    frec.math_ast_sexpr = ir.canonical_sexpr
                    frec.structural_hash = ir.structural_hash
                    frec.structural_fingerprint = ir.structural_hash
                    frec.math_object_kind = ir.kind.value
                    frec.variables = list(ir.variables)
                    frec.domain_str = ir.domain_str
                    frec.units = ir.units
                    frec.diagnostic_category = ir.diagnostic.value
                # Preserve optional Contract v1.2 identity/localisation/versioning without fabricating missing evidence
                occ_id = f_entry.get("occurrence_id")
                src_anc = f_entry.get("source_anchor")
                c_fp_val, c_fp_ver = _normalize_fingerprint(f_entry.get("content_fingerprint"))
                loc_d = f_entry.get("localisation") if isinstance(f_entry.get("localisation"), dict) else None
                ext_meta = dict(f_entry.get("extraction")) if isinstance(f_entry.get("extraction"), dict) else {}
                if c_fp_ver and "fingerprint_scorer_version" not in ext_meta:
                    ext_meta["fingerprint_scorer_version"] = c_fp_ver
                if f_entry.get("anchor_granularity"):
                    ext_meta.setdefault("anchor_granularity", str(f_entry["anchor_granularity"]))
                if f_entry.get("glyph_evidence"):
                    ext_meta.setdefault("glyph_evidence", str(f_entry["glyph_evidence"]))
                bound_fp_val, _ = _normalize_fingerprint(f_entry.get("bound_content_fingerprint"))
                rev_blk = f_entry.get("revocation") if isinstance(f_entry.get("revocation"), dict) else {}
                is_revoked = bool(f_entry.get("revoked") or rev_blk.get("revoked"))
                rev_reason = f_entry.get("revocation_reason") or rev_blk.get("reason")
                sup_of = f_entry.get("supersedes_occurrence_id") or rev_blk.get("supersedes")
                sup_by = f_entry.get("superseded_by_occurrence_id") or rev_blk.get("superseded_by")
                eff_bound_fp = bound_fp_val or c_fp_val
                frec = frec.model_copy(
                    update={
                        "occurrence_id": str(occ_id) if occ_id else None,
                        "source_anchor": str(src_anc) if src_anc else None,
                        "content_fingerprint": c_fp_val,
                        "structural_fingerprint": frec.structural_hash or None,
                        "localisation": loc_d,
                        "extraction_meta": ext_meta,
                        "bound_content_fingerprint": eff_bound_fp,
                        "evidence_stale": bool(bound_fp_val and (not c_fp_val or bound_fp_val != c_fp_val)),
                        "revoked": is_revoked or bool(sup_by),
                        "revocation_reason": str(rev_reason) if rev_reason else ("superseded" if sup_by else None),
                        "supersedes_occurrence_id": str(sup_of) if sup_of else None,
                        "superseded_by_occurrence_id": str(sup_by) if sup_by else None,
                    }
                )
                if frec.revoked:
                    unc_rev = list(frec.uncertainty_reasons)
                    if "upstream_evidence_revoked" not in unc_rev:
                        unc_rev.append("upstream_evidence_revoked")
                    frec = frec.model_copy(
                        update={
                            "uncertainty_reasons": unc_rev,
                            "epistemic_status": VerificationEpistemicStatus.UNVERIFIABLE,
                        }
                    )
                if isinstance(f_entry.get("candidates"), list):
                    frec = ingest_formula_candidates(frec, f_entry["candidates"])
                # Respect upstream conflict / unselected v1.2 marker even if candidate parsing happens to agree
                if f_entry.get("uncertainty") == "conflict" or (
                    isinstance(f_entry.get("selected"), dict) and f_entry["selected"].get("reason") == "none"
                ):
                    unc_list = list(frec.uncertainty_reasons)
                    if "upstream_candidate_conflict" not in unc_list:
                        unc_list.append("upstream_candidate_conflict")
                    frec = frec.model_copy(
                        update={
                            "candidate_conflict": True,
                            "candidate_agreement_status": "conflicting",
                            "uncertainty_reasons": unc_list,
                        }
                    )
                q_formula_recs.append(frec)
                if not frec.renders_syntax_ok or (parse_formula_ir and not frec.semantic_parse_ok):
                    attr = attribute_formula_outcome(
                        formula_rec=frec,
                        question_flags=q_flags,
                        formula_flags=f_flags,
                        diagnostic=ir.diagnostic if ir is not None else (
                            None if parse_formula_ir else ParseDiagnosticCategory.VALID_PARSED
                        ),
                    )
                    if attr is not None:
                        all_attributions.append(attr)
        elif parse_formula_ir:
            segments = extract_latex_blocks(q.stem)
            for idx_seg, seg in enumerate(segments):
                ir = _cached_parse_ir(seg, q.source_id, ir_cache)
                frec, _ = build_formula_evidence_record(
                    formula_id=f"{q.source_id}#f{idx_seg}",
                    record_id=q.source_id,
                    document_id=q.provenance.paper_id or "",
                    split_set=q.split_set,
                    in_part="stem",
                    index_in_text=idx_seg,
                    latex_extracted=seg,
                    latex_normalized=seg,
                    renders_syntax_ok=(has_damaged_latex_syntax(seg) is None),
                    source_fidelity_status=sf_status,
                    contract_version=contract_ver_seen,
                    parse_ir=True,
                    precomputed_ir=ir,
                )
                q_formula_recs.append(frec)

        q.formula_records = q_formula_recs
        all_formula_recs.extend(q_formula_recs)
        # A successful parse supplies structural evidence only. Preserve the producer semantic verdict.

    # Evaluate fail-closed admission for every record (no destructive drops!)
    missing_ans = 0
    rag_ok_cnt = 0
    admitted_gen_cnt = 0
    ret_cnt = 0
    quarantined_cnt = 0
    archive_cnt = 0
    q_reasons: dict[str, int] = {}

    for q in questions:
        # Propagate Contract v1.2 formula-level revocation, staleness & candidate conflict into question admission
        unusable_reasons = list(dict.fromkeys(r for f in q.formula_records for r in f.unusable_evidence_reasons))
        has_revoked_or_stale_formula = any(f.revoked or f.evidence_stale for f in q.formula_records)
        if unusable_reasons:
            merged_unc = list(dict.fromkeys([*q.verification_evidence.uncertainty_flags, *unusable_reasons]))
            q.verification_evidence = q.verification_evidence.model_copy(
                update={
                    "uncertainty_flags": merged_unc,
                    "warning_free": False,
                    **(
                        {"semantics_status": "not_assessed"}
                        if has_revoked_or_stale_formula and q.verification_evidence.semantics_status == "verified"
                        else {}
                    ),
                }
            )
        c_valid, c_err, adm_tier = contract_state_by_sid.get(q.source_id, (True, None, None))
        dec = policy.evaluate(
            q,
            evidence=q.verification_evidence,
            upstream_admission_tier=adm_tier,
            contract_valid=c_valid,
            contract_error=c_err,
            allow_sealed=allow_sealed,
        )
        q.quality_tier = dec.quality_tier
        q.usage_tier = UsagePermissionTier.ARCHIVE_ONLY if has_revoked_or_stale_formula else dec.usage_tier
        q.retrievable = False if has_revoked_or_stale_formula else dec.retrievable
        q.admitted_for_generation = False if unusable_reasons else dec.admitted_for_generation

        if not q.answers:
            missing_ans += 1
        if q.usage_tier == UsagePermissionTier.ARCHIVE_ONLY:
            archive_cnt += 1
        if q.retrievable:
            ret_cnt += 1
        if q.admitted_for_generation:
            admitted_gen_cnt += 1
        if not dec.quarantined and dec.quality_tier in (QualityTier.AUTO_VERIFIED, QualityTier.TEACHER_APPROVED, QualityTier.GOLD_GROUND_TRUTH):
            rag_ok_cnt += 1
        else:
            quarantined_cnt += 1
            for r in dec.quarantine_reasons:
                q_reasons[r] = q_reasons.get(r, 0) + 1

    # Non-destructive 6-relationship analysis (retains 100% of records, links duplicates cleanly)
    graph = CorpusRelationshipAnalyzer().analyze(questions)
    if deduper is not None:
        deduper.index([q for q in questions if q.input_type == "vce"])

    edges_by_src: dict[str, list[Any]] = {}
    for e in graph.edges:
        edges_by_src.setdefault(e.source_id, []).append(e)

    exact_linked = 0
    near_linked = 0
    ledger_entries: list[LedgerEntry] = []
    for q in questions:
        q_edges = edges_by_src.get(q.source_id, [])
        is_exact = any(e.relationship_type == QuestionRelationshipType.EXACT_DUPLICATE for e in q_edges)
        is_near = any(e.relationship_type == QuestionRelationshipType.NEAR_DUPLICATE for e in q_edges)
        if is_exact:
            exact_linked += 1
        if is_near:
            near_linked += 1
        rep_id = graph.canonical_representatives.get(q.source_id, q.source_id)
        primary_edge = q_edges[0] if q_edges else None
        is_fts = SQLiteQuestionRepository.is_fts_eligible(q)
        ledger_entries.append(
            LedgerEntry(
                run_id=batch_run_id,
                source_id=q.source_id,
                paper_id=q.provenance.paper_id,
                split_set=q.split_set.value,
                input_type=q.input_type,
                content_version_hash=q.content_hash or compute_content_hash(q),
                received=True,
                accepted=True,
                stored=repo is not None,
                exact_duplicate=is_exact,
                linked_near_duplicate=is_near,
                canonical_representative_id=rep_id,
                relationship_target_id=primary_edge.target_id if primary_edge else None,
                relationship_reason=primary_edge.match_method if primary_edge else None,
                quarantined=q.quality_tier == QualityTier.RAW_PARSED,
                rejected=q.quality_tier == QualityTier.REJECTED,
                failed=False,
                indexed=is_fts,
                retrievable=q.retrievable,
                admitted_for_generation=q.admitted_for_generation,
                usage_tier=q.usage_tier.value,
                quality_tier=q.quality_tier.value,
                algo_version=graph.algo_version,
                policy_version=POLICY_VERSION,
            )
        )

    papers = list(papers_by_id.values())
    reconciliation_rep: ReconciliationReport | None = None
    stored_count = 0
    if repo is not None:
        repo.upsert_papers(papers)
        stored_count = repo.upsert_questions(questions)
        repo.upsert_relationships(graph.edges)
        repo.upsert_formula_records(all_formula_recs)
        repo.upsert_error_attributions(all_attributions)
        repo.upsert_ledger_entries(ledger_entries)
        reconciliation_rep = repo.reconcile_run(batch_run_id, tenant_id=tenant_id)
        repo.append_audit_log(
            actor_id="claude_handoff",
            tenant_id=tenant_id,
            action="claude_bank_ingest",
            resource_id=batch_run_id,
            details={
                "papers": len(papers),
                "accepted": len(questions),
                "stored": stored_count,
                "duplicates_skipped": 0,
                "exact_duplicates_linked": exact_linked,
                "near_duplicates_linked": near_linked,
                "archive_only": archive_cnt,
                "rag_eligible": rag_ok_cnt,
                "admitted_for_generation": admitted_gen_cnt,
                "quarantined": quarantined_cnt,
                "split": default_split.value,
                "policy_version": POLICY_VERSION,
            },
        )

    report = ClaudeBankHandoffReport(
        run_id=batch_run_id,
        schema_version_seen=schema_ver,
        contract_version_seen=contract_ver_seen,
        policy_version=POLICY_VERSION,
        tenant_id=tenant_id,
        default_split=default_split,
        papers_imported=len(papers),
        questions_parsed=len(questions),
        questions_accepted=len(questions),
        stored_in_db_count=stored_count,
        duplicates_skipped=0,
        exact_duplicates_linked=exact_linked,
        near_duplicates_linked=near_linked,
        template_families_count=graph.template_family_count,
        structural_links_count=graph.structural_links,
        archive_only_count=archive_cnt,
        missing_answers_count=missing_ans,
        rag_eligible_count=rag_ok_cnt,
        admitted_for_generation_count=admitted_gen_cnt,
        retrievable_count=ret_cnt,
        quarantined_count=quarantined_cnt,
        quarantine_reasons=q_reasons,
        formulas_extracted_count=len(all_formula_recs),
        attributions_count=len(all_attributions),
        warnings=warnings,
        reconciliation=reconciliation_rep,
    )
    return report, papers, questions


def apply_contract_v12_events(
    events: list[dict[str, Any]],
    *,
    repo: SQLiteQuestionRepository,
    retrieval_engine: Any | None = None,
    tenant_id: str = "shared_vcaa",
    target_splits: tuple[DatasetSplit, ...] | None = None,
    allow_sealed: bool = False,
    reparse_corrected_ir: bool = False,
) -> ContractV12LifecycleReplayReport:
    """Replay Cross-Engine Contract v1.2 occurrence lifecycle events (`corrected`, `withdrawn`, `inserted`, `revoked`).

    Enforces fail-closed downstream propagation:
      - `withdrawn` / `revoked`: marks occurrence `revoked=True`, forces question `retrievable=False`,
        `admitted_for_generation=False`, `usage_tier=ARCHIVE_ONLY`, updates SQLite & evicts from retrieval index.
      - `corrected`: detects `content_fingerprint` drift; marks prior bound evidence `evidence_stale=True` unless
        `reparse_corrected_ir=True` explicitly re-parses the new LaTeX and re-binds the fingerprint, syncing index.
      - `inserted`: appends new `FormulaEvidenceRecord` for the inserted `occurrence_id` and syncs index.
    """
    policy = EvidenceDrivenAdmissionPolicy()
    ir_cache: dict[str, CanonicalMathIR] = {}
    events_seen = 0
    events_applied = 0
    corrected_cnt = 0
    withdrawn_cnt = 0
    inserted_cnt = 0
    stale_cnt = 0
    revoked_cnt = 0
    skipped_split = 0
    unmatched_rec = 0

    touched_questions: dict[str, CanonicalQuestion] = {}
    touched_formulas: list[FormulaEvidenceRecord] = []
    invalidated_sids: set[str] = set()
    invalidated_occs: set[str] = set()

    for ev in events:
        if not isinstance(ev, dict):
            continue
        events_seen += 1
        raw_set = str(ev.get("set") or "dev").strip().lower()
        split = SPLIT_NAME_MAP.get(raw_set, DatasetSplit.DEV)
        if split in SEALED_SPLITS and not allow_sealed:
            raise DatasetLeakageError(
                f"Blocked sealed split lifecycle event '{ev.get('occurrence_id')}' ({raw_set})"
            )
        if target_splits is not None and split not in target_splits:
            skipped_split += 1
            continue

        rec_id = str(ev.get("record_id") or "").strip()
        occ_id = str(ev.get("occurrence_id") or "").strip()
        ev_type = str(ev.get("event") or ev.get("action") or "").strip().lower()
        if not rec_id or not ev_type:
            continue

        q = touched_questions.get(rec_id)
        if q is None:
            q = repo.get_question(rec_id, tenant_id=tenant_id, allow_sealed=allow_sealed)
            if q is None:
                unmatched_rec += 1
                continue
            touched_questions[rec_id] = q

        from_blk = ev.get("from") if isinstance(ev.get("from"), dict) else {}
        to_blk = ev.get("to") if isinstance(ev.get("to"), dict) else {}
        from_fp, _ = _normalize_fingerprint(from_blk.get("content_fingerprint"))
        to_fp, to_ver = _normalize_fingerprint(to_blk.get("content_fingerprint"))
        to_ltx = str(to_blk.get("latex") or "")

        matched_idx: int | None = None
        for idx, fr in enumerate(q.formula_records):
            if occ_id and fr.occurrence_id == occ_id:
                matched_idx = idx
                break
        if matched_idx is None and from_fp:
            for idx, fr in enumerate(q.formula_records):
                if fr.content_fingerprint == from_fp:
                    matched_idx = idx
                    break

        if ev_type in ("withdrawn", "revoked"):
            withdrawn_cnt += 1
            events_applied += 1
            revoked_cnt += 1
            if occ_id:
                invalidated_occs.add(occ_id)
            invalidated_sids.add(q.source_id)
            if matched_idx is not None:
                fr = q.formula_records[matched_idx]
                unc_r = list(dict.fromkeys([*fr.uncertainty_reasons, "upstream_evidence_revoked"]))
                fr_new = fr.model_copy(
                    update={
                        "revoked": True,
                        "revocation_reason": ev_type,
                        "epistemic_status": VerificationEpistemicStatus.UNVERIFIABLE,
                        "uncertainty_reasons": unc_r,
                    }
                )
                q.formula_records[matched_idx] = fr_new
                touched_formulas.append(fr_new)
            else:
                fr_stub, _ = build_formula_evidence_record(
                    formula_id=f"{q.source_id}#rev_{len(q.formula_records)}",
                    record_id=q.source_id,
                    document_id=q.provenance.paper_id or "",
                    split_set=q.split_set,
                    latex_extracted=str(from_blk.get("latex") or ""),
                    contract_version="question-record/v1.2",
                    parse_ir=False,
                )
                fr_stub = fr_stub.model_copy(
                    update={
                        "occurrence_id": occ_id or None,
                        "content_fingerprint": from_fp,
                        "bound_content_fingerprint": from_fp,
                        "revoked": True,
                        "revocation_reason": ev_type,
                        "uncertainty_reasons": ["upstream_evidence_revoked"],
                    }
                )
                q.formula_records.append(fr_stub)
                touched_formulas.append(fr_stub)

        elif ev_type == "corrected":
            corrected_cnt += 1
            events_applied += 1
            fp_changed = (from_fp != to_fp) or (matched_idx is not None and q.formula_records[matched_idx].bound_content_fingerprint != to_fp)
            if matched_idx is not None:
                fr = q.formula_records[matched_idx]
                ext_meta = dict(fr.extraction_meta)
                if to_blk.get("parser_commit"):
                    ext_meta["parser_commit"] = str(to_blk["parser_commit"])
                if to_ver:
                    ext_meta["fingerprint_scorer_version"] = to_ver
                if reparse_corrected_ir and to_ltx:
                    ir_new = _cached_parse_ir(to_ltx, q.source_id, ir_cache)
                    fr_new = fr.model_copy(
                        update={
                            "latex_extracted": to_ltx,
                            "latex_normalized": to_ltx,
                            "content_fingerprint": to_fp,
                            "bound_content_fingerprint": to_fp,
                            "evidence_stale": False,
                            "semantic_parse_ok": ir_new.parse_ok,
                            "math_ast_sexpr": ir_new.canonical_sexpr,
                            "structural_hash": ir_new.structural_hash,
                            "structural_fingerprint": ir_new.structural_hash or None,
                            "math_object_kind": ir_new.kind.value,
                            "variables": list(ir_new.variables),
                            "domain_str": ir_new.domain_str,
                            "units": ir_new.units,
                            "diagnostic_category": ir_new.diagnostic.value,
                            "extraction_meta": ext_meta,
                        }
                    )
                else:
                    is_stale = bool(fp_changed)
                    if is_stale:
                        stale_cnt += 1
                        if occ_id:
                            invalidated_occs.add(occ_id)
                        invalidated_sids.add(q.source_id)
                    unc_r = list(fr.uncertainty_reasons)
                    if is_stale and "upstream_fingerprint_changed_stale" not in unc_r:
                        unc_r.append("upstream_fingerprint_changed_stale")
                    fr_new = fr.model_copy(
                        update={
                            "latex_extracted": to_ltx or fr.latex_extracted,
                            "latex_normalized": to_ltx or fr.latex_normalized,
                            "content_fingerprint": to_fp,
                            "evidence_stale": is_stale,
                            "epistemic_status": VerificationEpistemicStatus.UNVERIFIABLE if is_stale else fr.epistemic_status,
                            "uncertainty_reasons": unc_r,
                            "extraction_meta": ext_meta,
                        }
                    )
                q.formula_records[matched_idx] = fr_new
                touched_formulas.append(fr_new)
            else:
                is_stale = not reparse_corrected_ir
                if is_stale:
                    stale_cnt += 1
                    invalidated_sids.add(q.source_id)
                ir_new = _cached_parse_ir(to_ltx, q.source_id, ir_cache) if (reparse_corrected_ir and to_ltx) else None
                fr_corr, _ = build_formula_evidence_record(
                    formula_id=f"{q.source_id}#corr_{len(q.formula_records)}",
                    record_id=q.source_id,
                    document_id=q.provenance.paper_id or "",
                    split_set=q.split_set,
                    latex_extracted=to_ltx,
                    latex_normalized=to_ltx,
                    contract_version="question-record/v1.2",
                    parse_ir=bool(ir_new is not None),
                    precomputed_ir=ir_new,
                )
                fr_corr = fr_corr.model_copy(
                    update={
                        "occurrence_id": occ_id or None,
                        "content_fingerprint": to_fp,
                        "bound_content_fingerprint": to_fp if reparse_corrected_ir else from_fp,
                        "evidence_stale": is_stale,
                    }
                )
                q.formula_records.append(fr_corr)
                touched_formulas.append(fr_corr)

        elif ev_type == "inserted":
            inserted_cnt += 1
            events_applied += 1
            ir_ins = _cached_parse_ir(to_ltx, q.source_id, ir_cache) if (reparse_corrected_ir and to_ltx) else None
            fr_ins, _ = build_formula_evidence_record(
                formula_id=f"{q.source_id}#ins_{len(q.formula_records)}",
                record_id=q.source_id,
                document_id=q.provenance.paper_id or "",
                split_set=q.split_set,
                latex_extracted=to_ltx,
                latex_normalized=to_ltx,
                contract_version="question-record/v1.2",
                parse_ir=bool(ir_ins is not None),
                precomputed_ir=ir_ins,
            )
            fr_ins = fr_ins.model_copy(
                update={
                    "occurrence_id": occ_id or None,
                    "content_fingerprint": to_fp,
                    "bound_content_fingerprint": to_fp,
                    "evidence_stale": False,
                }
            )
            q.formula_records.append(fr_ins)
            touched_formulas.append(fr_ins)

    # Re-evaluate fail-closed question admission and persist + sync retrieval index
    updated_q_list: list[CanonicalQuestion] = []
    for q in touched_questions.values():
        unusable = list(dict.fromkeys(r for f in q.formula_records for r in f.unusable_evidence_reasons))
        has_rev_or_stale = any(f.revoked or f.evidence_stale for f in q.formula_records)
        if unusable:
            merged_u = list(dict.fromkeys([*q.verification_evidence.uncertainty_flags, *unusable]))
            q.verification_evidence = q.verification_evidence.model_copy(
                update={
                    "uncertainty_flags": merged_u,
                    "warning_free": False,
                    **(
                        {"semantics_status": "not_assessed"}
                        if has_rev_or_stale and q.verification_evidence.semantics_status == "verified"
                        else {}
                    ),
                }
            )
        adm_tier = q.legacy_passthrough.get("upstream_admission_tier")
        dec = policy.evaluate(
            q,
            evidence=q.verification_evidence,
            upstream_admission_tier=str(adm_tier) if adm_tier else None,
            allow_sealed=allow_sealed,
        )
        q.quality_tier = dec.quality_tier
        q.usage_tier = UsagePermissionTier.ARCHIVE_ONLY if has_rev_or_stale else dec.usage_tier
        q.retrievable = False if has_rev_or_stale else dec.retrievable
        q.admitted_for_generation = False if unusable else dec.admitted_for_generation
        updated_q_list.append(q)

    if touched_formulas:
        repo.upsert_formula_records(touched_formulas)
    if updated_q_list:
        repo.upsert_questions(updated_q_list)

    idx_inv = 0
    if retrieval_engine is not None:
        for occ in invalidated_occs:
            evicted_sid = retrieval_engine.invalidate_occurrence(occ)
            if evicted_sid is not None:
                idx_inv += 1
        remaining_inv = [sid for sid in invalidated_sids if sid in getattr(retrieval_engine, "_sid_to_idx", {})]
        if remaining_inv:
            idx_inv += int(retrieval_engine.invalidate_questions(remaining_inv))
        for q in updated_q_list:
            if q.source_id not in invalidated_sids:
                retrieval_engine.sync_question(q)

    return ContractV12LifecycleReplayReport(
        events_seen=events_seen,
        events_applied=events_applied,
        corrected_count=corrected_cnt,
        withdrawn_count=withdrawn_cnt,
        inserted_count=inserted_cnt,
        stale_marked_count=stale_cnt,
        revoked_marked_count=revoked_cnt,
        questions_updated_count=len(updated_q_list),
        index_invalidated_count=idx_inv,
        skipped_other_split_count=skipped_split,
        unmatched_record_count=unmatched_rec,
    )

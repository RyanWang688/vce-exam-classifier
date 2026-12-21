"""Dual-Engine Synchronization & Operation TITAN Adapter (Operation NEXUS P1).

Aligns older Contract v1.x exports (`contract-r45`, `base65.v12`) and newer Claude outputs
(`base66.v12`, TITAN `base72/*.bank.json`) strictly under Split v4 isolation, computing exact
fingerprint diffs, invalidating stale/withdrawn evidence, re-parsing with NEXUS Parser v2.5,
and syncing SQLite + HybridMathRetrievalEngine incrementally with full audit lineage.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import Field

from mie.data.claude_contract import (
    ContractV12LifecycleReplayReport,
    _normalize_fingerprint,
    apply_contract_v12_events,
    ingest_claude_bank_export,
)
from mie.data.schemas import (
    SEALED_SPLITS,
    DatasetLeakageError,
    DatasetSplit,
    StrictModel,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.math_engine.latex_parser import extract_latex_blocks


class DualEngineSyncReport(StrictModel):
    """Versioned audit report for clean bank sync across Claude & MIE revisions."""

    source_version_label: str
    target_version_label: str
    split_scope: str = "dev"
    upstream_native_v12: bool = True
    records_old_count: int = 0
    records_new_count: int = 0
    occurrences_old_count: int = 0
    occurrences_new_count: int = 0
    occurrences_aligned: int = 0
    occurrences_unchanged: int = 0
    occurrences_corrected: int = 0
    occurrences_withdrawn: int = 0
    occurrences_inserted: int = 0
    denominator_delta: int = 0
    lifecycle_replay: ContractV12LifecycleReplayReport | None = None
    audit_chain_seq: int = 0
    upstream_blockers: list[str] = Field(default_factory=list)


def load_split_v4_manifest(manifest_path: str | Path) -> dict[str, dict[str, Any]]:
    """Load Split v4 JSON manifest indexed by 12-char sha256 prefix without inspecting sealed items."""
    raw = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    entries = raw.get("papers") or raw.get("files") or []
    by_sha12: dict[str, dict[str, Any]] = {}
    if isinstance(entries, list):
        for e in entries:
            sha = str(e.get("sha") or e.get("sha256") or "")
            if sha:
                by_sha12[sha[:12]] = e
    return by_sha12


def _stable_token_fp(ltx: str) -> str:
    norm = " ".join((ltx or "").split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def adapt_titan_bank_dir_to_v12_records(
    bank_dir: str | Path,
    manifest_path: str | Path,
    *,
    allowed_splits: tuple[str, ...] = ("dev",),
    producer_commit: str = "6e9ea1d",
    vce_only: bool = False,
    limit_papers: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read-only adapter translating Claude TITAN `base72/*.bank.json` papers into Contract v1.2 records.

    Strictly filters against `split-2026-12-01-v4.json`. Never reads or emits sealed splits
    (`holdout`, `blind_*`) unless explicitly passed in `allowed_splits` (blocked by default).
    """
    sealed_names = {s.value for s in SEALED_SPLITS} | {"holdout", "blind", "blind_vcaa", "blind_itute"}
    if any(sp_name in sealed_names for sp_name in allowed_splits):
        raise DatasetLeakageError(f"Refusing sealed split in adapt_titan_bank_dir_to_v12_records: {allowed_splits}")

    manifest = load_split_v4_manifest(manifest_path)
    root = Path(bank_dir)
    records: list[dict[str, Any]] = []
    papers_used = 0
    skipped_split = 0
    skipped_input_type = 0

    for bf in sorted(root.glob("*.bank.json")):
        sha12 = bf.name.split(".", 1)[0]
        meta = manifest.get(sha12)
        if meta is None:
            continue
        sp_set = str(meta.get("set") or "").strip().lower()
        if sp_set not in allowed_splits:
            skipped_split += 1
            continue
        in_type = str(meta.get("input_type") or "vce")
        if vce_only and in_type != "vce":
            skipped_input_type += 1
            continue

        obj = json.loads(bf.read_text(encoding="utf-8"))
        full_sha = str(meta.get("sha") or sha12)
        qs = obj.get("questions") or []
        papers_used += 1
        for q_idx, q in enumerate(qs):
            sec = str(q.get("section") or "-")
            qnum = str(q.get("question_number") or (q_idx + 1))
            rec_id = str(q.get("record_id") or f"{sha12}:{sec}:{qnum}")
            page = int(q.get("page") or 1)
            stem_txt = str(q.get("text") or "")
            raw_parts = q.get("sub_parts") or []

            # Collect deterministic formula occurrences across stem & ordered sub-parts
            formulas: list[dict[str, Any]] = []
            occ_ord = 0
            text_buckets: list[tuple[str, str]] = [("stem", stem_txt)]
            for sp_item in raw_parts:
                lbl = str(sp_item.get("label") or "part")
                text_buckets.append((f"part:{lbl}", str(sp_item.get("text") or "")))

            latex_segments: list[str] = []
            for part_tag, txt_val in text_buckets:
                for seg in extract_latex_blocks(txt_val):
                    latex_segments.append(seg)
                    occ_id = f"{full_sha[:16]}:p{page}:{sec}:{qnum}#{occ_ord}"
                    fp_val = _stable_token_fp(seg)
                    formulas.append(
                        {
                            "formula_id": f"{rec_id}#f{occ_ord}",
                            "in": part_tag,
                            "index_in_text": occ_ord,
                            "latex_extracted": seg,
                            "latex_normalized": seg,
                            "source": "titan-bank-compat",
                            "raw_source": "none",
                            "renders": True,
                            "flags": list(q.get("crop_flags") or []),
                            "source_anchor": f"{full_sha[:16]}:p{page}:{sec}:{qnum}",
                            "anchor_granularity": "question_region+ordinal",
                            "occurrence_id": occ_id,
                            "content_fingerprint": {"value": fp_val, "scorer_version": "tokens-v1"},
                            "extraction": {
                                "parser_commit": producer_commit,
                                "route": "titan-bank-v2-compat",
                                "scorer_version": "tokens-v1",
                            },
                            "uncertainty": "unverified",
                        }
                    )
                    occ_ord += 1

            conf_raw = q.get("confidence", 0.9)
            conf_f = float(conf_raw) if isinstance(conf_raw, (int, float)) else 0.9
            crop_flags = [str(x) for x in (q.get("crop_flags") or [])]
            has_flags = bool(crop_flags or q.get("marks_mismatch"))
            records.append(
                {
                    "contract": "question-record/v1",
                    "contract_minor": 2,
                    "record_id": rec_id,
                    "document": {
                        "sha256": full_sha,
                        "subject": q.get("subject") or meta.get("subject_hint") or "Methods",
                        "year": meta.get("year"),
                        "publisher": meta.get("publisher"),
                        "paper_type": (q.get("source") or {}).get("paper_type"),
                        "file_name": (q.get("source") or {}).get("file") or meta.get("rel") or f"{sha12}.pdf",
                        "file_type": meta.get("format") or "pdf",
                        "input_type": in_type,
                    },
                    "dataset": {"set": sp_set},
                    "parser": {"commit": producer_commit, "mode": "titan-bank-compat", "schema_version": 2},
                    "question": {
                        "section": sec,
                        "number": qnum,
                        "type": q.get("question_type") or "short answer",
                        "pages": [page],
                        "regions": [],
                        "parts": raw_parts,
                    },
                    "content": {
                        "text": stem_txt,
                        "latex_segments": latex_segments,
                        "source": "titan-bank-compat",
                        "confidence": max(0.0, min(1.0, conf_f)),
                    },
                    "marks": {
                        "value": q.get("marks"),
                        "parts_consistent": not bool(q.get("marks_mismatch")),
                    },
                    "assets": {},
                    "quality": {"flags": crop_flags, "kb_eligible": not has_flags and in_type == "vce"},
                    "evidence": q.get("evidence"),
                    "verification": {
                        "warning_free": not has_flags,
                        "latex_syntax_ok": True,
                        "structure_valid": not bool(q.get("marks_mismatch")),
                        "source_fidelity": {"status": "not_verified", "method": None, "scope": None, "evidence_ref": None},
                        "semantics": "not_assessed",
                        "answers": "not_assessed",
                        "teacher_review": "not_assessed",
                        "uncertainty": [*crop_flags, "source fidelity not verified"],
                    },
                    "admission": {
                        "tier": "structure_verified" if (in_type == "vce" and not has_flags) else "archive",
                        "reasons": [*crop_flags],
                    },
                    "formulas": formulas,
                }
            )
        if limit_papers is not None and papers_used >= limit_papers:
            break

    stats = {
        "bank_dir": str(root),
        "producer_commit": producer_commit,
        "upstream_native_v12": False,
        "papers_adapted": papers_used,
        "records_adapted": len(records),
        "skipped_other_splits": skipped_split,
        "skipped_non_vce": skipped_input_type,
    }
    return records, stats


class TitanContractSyncEngine:
    """Orchestrates incremental cross-version alignment, invalidation, re-parsing, and retrieval sync."""

    @staticmethod
    def _index_occurrences(
        records: list[dict[str, Any]],
        *,
        by_occurrence_id: bool = True,
    ) -> dict[str, tuple[dict[str, Any], dict[str, Any], str]]:
        idx: dict[str, tuple[dict[str, Any], dict[str, Any], str]] = {}
        for rec in records:
            rid = str(rec.get("record_id") or "")
            for ord_i, fm in enumerate(rec.get("formulas") or []):
                occ = str(fm.get("occurrence_id") or "")
                key = occ if (by_occurrence_id and occ) else f"{rid}#ord{ord_i}"
                fp_val, _ = _normalize_fingerprint(fm.get("content_fingerprint"))
                if not fp_val:
                    fp_val = _stable_token_fp(str(fm.get("latex_normalized") or fm.get("latex_extracted") or ""))
                idx[key] = (rec, fm, fp_val)
        return idx

    def diff_and_sync_corpus_versions(
        self,
        old_records: list[dict[str, Any]],
        new_records: list[dict[str, Any]],
        *,
        repo: SQLiteQuestionRepository,
        retrieval_engine: Any | None = None,
        source_version_label: str = "base65.v12",
        target_version_label: str = "base66.v12",
        explicit_events: list[dict[str, Any]] | None = None,
        reparse_corrected_ir: bool = True,
        upstream_native_v12: bool = True,
        ingest_old_first: bool = True,
    ) -> DualEngineSyncReport:
        """Align old->new exports, emit/verify lifecycle events, re-parse & recompute admission cleanly."""
        if ingest_old_first and old_records:
            ingest_claude_bank_export(old_records, repo=repo, parse_formula_ir=True)
            if retrieval_engine is not None and len(getattr(retrieval_engine, "_sids", [])) == 0:
                retrieval_engine.rebuild_index()

        # Prefer native occurrence_id alignment when both revisions provide it; otherwise ordinal per record_id
        use_occ = bool(
            old_records
            and new_records
            and any(fm.get("occurrence_id") for r in old_records[:20] for fm in (r.get("formulas") or []))
            and any(fm.get("occurrence_id") for r in new_records[:20] for fm in (r.get("formulas") or []))
        )
        old_idx = self._index_occurrences(old_records, by_occurrence_id=use_occ)
        new_idx = self._index_occurrences(new_records, by_occurrence_id=use_occ)

        aligned_keys = set(old_idx) & set(new_idx)
        withdrawn_keys = set(old_idx) - set(new_idx)
        inserted_keys = set(new_idx) - set(old_idx)

        unchanged = 0
        corrected = 0
        derived_events: list[dict[str, Any]] = []
        for k in sorted(aligned_keys):
            rec_o, fm_o, fp_o = old_idx[k]
            rec_n, fm_n, fp_n = new_idx[k]
            ltx_o = str(fm_o.get("latex_normalized") or fm_o.get("latex_extracted") or "")
            ltx_n = str(fm_n.get("latex_normalized") or fm_n.get("latex_extracted") or "")
            if fp_o == fp_n and ltx_o == ltx_n:
                unchanged += 1
                continue
            corrected += 1
            derived_events.append(
                {
                    "event": "corrected",
                    "occurrence_id": fm_n.get("occurrence_id") or fm_o.get("occurrence_id") or k,
                    "record_id": str(rec_n.get("record_id") or rec_o.get("record_id")),
                    "set": str((rec_n.get("dataset") or {}).get("set") or "dev"),
                    "from": {"content_fingerprint": {"value": fp_o}, "latex": ltx_o},
                    "to": {"content_fingerprint": {"value": fp_n}, "latex": ltx_n},
                }
            )

        for k in sorted(withdrawn_keys):
            rec_o, fm_o, fp_o = old_idx[k]
            derived_events.append(
                {
                    "event": "withdrawn",
                    "occurrence_id": fm_o.get("occurrence_id") or k,
                    "record_id": str(rec_o.get("record_id")),
                    "set": str((rec_o.get("dataset") or {}).get("set") or "dev"),
                    "from": {"content_fingerprint": {"value": fp_o}, "latex": fm_o.get("latex_normalized") or ""},
                    "to": None,
                }
            )

        for k in sorted(inserted_keys):
            rec_n, fm_n, fp_n = new_idx[k]
            derived_events.append(
                {
                    "event": "inserted",
                    "occurrence_id": fm_n.get("occurrence_id") or k,
                    "record_id": str(rec_n.get("record_id")),
                    "set": str((rec_n.get("dataset") or {}).get("set") or "dev"),
                    "from": None,
                    "to": {
                        "content_fingerprint": {"value": fp_n},
                        "latex": str(fm_n.get("latex_normalized") or fm_n.get("latex_extracted") or ""),
                    },
                }
            )

        events_to_apply = explicit_events if explicit_events is not None else derived_events
        lifecycle_rep = apply_contract_v12_events(
            events_to_apply,
            repo=repo,
            retrieval_engine=retrieval_engine,
            target_splits=(DatasetSplit.DEV,),
            reparse_corrected_ir=reparse_corrected_ir,
        )

        audit_entry = repo.append_audit_log(
            actor_id="titan_sync_engine",
            tenant_id="shared_vcaa",
            action="dual_engine_sync",
            resource_id=f"{source_version_label}->{target_version_label}",
            details={
                "source_version": source_version_label,
                "target_version": target_version_label,
                "upstream_native_v12": upstream_native_v12,
                "occurrences_old": len(old_idx),
                "occurrences_new": len(new_idx),
                "corrected": corrected,
                "withdrawn": len(withdrawn_keys),
                "inserted": len(inserted_keys),
                "events_applied": lifecycle_rep.events_applied,
            },
        )
        blockers = [] if upstream_native_v12 else [
            "BLOCKED_UPSTREAM_NATIVE_TITAN_V12_EXPORT: base72 emitted as v2 bank JSON; "
            "native v1.2 glyph-source fields awaited from upstream TITAN continuation."
        ]
        return DualEngineSyncReport(
            source_version_label=source_version_label,
            target_version_label=target_version_label,
            upstream_native_v12=upstream_native_v12,
            records_old_count=len(old_records),
            records_new_count=len(new_records),
            occurrences_old_count=len(old_idx),
            occurrences_new_count=len(new_idx),
            occurrences_aligned=len(aligned_keys),
            occurrences_unchanged=unchanged,
            occurrences_corrected=corrected,
            occurrences_withdrawn=len(withdrawn_keys),
            occurrences_inserted=len(inserted_keys),
            denominator_delta=len(new_idx) - len(old_idx),
            lifecycle_replay=lifecycle_rep,
            audit_chain_seq=audit_entry.seq,
            upstream_blockers=blockers,
        )


def load_titan_evidence_slice_v1(
    slice_path: str | Path,
    *,
    allowed_splits: tuple[str, ...] = ("dev",),
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load & validate TITAN `evidence-slice/v1` JSONL without fabricating missing `source_ids`."""
    sealed_names = {s.value for s in SEALED_SPLITS} | {"holdout", "blind", "blind_vcaa", "blind_itute"}
    if any(sp in sealed_names for sp in allowed_splits):
        raise DatasetLeakageError(f"Refusing sealed split in load_titan_evidence_slice_v1: {allowed_splits}")

    p = Path(slice_path)
    records: list[dict[str, Any]] = []
    by_category: dict[str, int] = {}
    verdict_counts: dict[str, int] = {}
    structure_decisions: dict[str, int] = {}
    uncertainty_total = 0
    conflicts_total = 0
    events_total = 0

    for line in p.read_text(encoding="utf-8").splitlines():
        line_s = line.strip()
        if not line_s:
            continue
        rec = json.loads(line_s)
        if rec.get("contract") != "evidence-slice/v1":
            raise ValueError(f"Unsupported evidence slice contract: {rec.get('contract')}")
        ds_set = str((rec.get("dataset") or {}).get("set") or "").strip().lower()
        if ds_set not in allowed_splits:
            raise DatasetLeakageError(f"Refusing evidence slice record with dataset.set={ds_set!r}")
        records.append(rec)
        cat = str((rec.get("sample") or {}).get("category") or "unknown")
        by_category[cat] = by_category.get(cat, 0) + 1
        verd = rec.get("verdict")
        v_key = str(verd.get("status") if isinstance(verd, dict) else (verd or "unknown"))
        verdict_counts[v_key] = verdict_counts.get(v_key, 0) + 1
        for st in rec.get("structures") or []:
            dec = str(st.get("decision") or "unknown")
            structure_decisions[dec] = structure_decisions.get(dec, 0) + 1
        unc = rec.get("uncertainty")
        if isinstance(unc, dict) and any(bool(v) for v in unc.values()):
            uncertainty_total += 1
        elif isinstance(unc, list) and unc:
            uncertainty_total += 1
        confl = rec.get("conflicts") or []
        conflicts_total += len(confl) if isinstance(confl, list) else 1
        events_total += len(rec.get("events") or [])

    summary = {
        "records": len(records),
        "sample_categories": by_category,
        "verdicts": verdict_counts,
        "structure_decisions": structure_decisions,
        "records_with_uncertainty": uncertainty_total,
        "total_conflicts": conflicts_total,
        "total_events": events_total,
    }
    return records, summary

"""Stable handoff contract & RAG quarantine validator for Claude's vce-exam-classifier parser."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from pydantic import Field

from mie.data.dedupe import QuestionDeduplicator
from mie.data.migration import VceBankAdapter
from mie.data.schemas import (
    SEALED_SPLITS,
    CanonicalPaper,
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    QualityTier,
    StrictModel,
)
from mie.data.storage import SQLiteQuestionRepository


def has_damaged_latex(text: str) -> str | None:
    """Detect broken LaTeX delimiters, unbalanced braces, or replacement glyphs from OCR."""
    if not text:
        return None
    if "\ufffd" in text or "[OCR_ERROR]" in text:
        return "ocr_replacement_glyph"
    if text.count(r"\(") != text.count(r"\)"):
        return "unbalanced_inline_math_delimiters"
    if text.count(r"\[") != text.count(r"\]"):
        return "unbalanced_display_math_delimiters"
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return "unbalanced_closing_brace"
    if depth != 0:
        return "unclosed_curly_brace"
    if re.search(r"\\(?:frac|sqrt)\s*\{\s*\}", text):
        return "empty_frac_or_sqrt"
    return None


class ClaudeBankHandoffReport(StrictModel):
    schema_version_seen: int
    tenant_id: str
    default_split: DatasetSplit
    papers_imported: int
    questions_parsed: int
    questions_accepted: int
    duplicates_skipped: int
    missing_answers_count: int
    rag_eligible_count: int = 0
    quarantined_count: int = 0
    quarantine_reasons: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def ingest_claude_bank_export(
    payload: dict[str, Any] | list[dict[str, Any]],
    *,
    repo: SQLiteQuestionRepository | None = None,
    deduper: QuestionDeduplicator | None = None,
    default_split: DatasetSplit = DatasetSplit.DEV,
    tenant_id: str = "shared_vcaa",
    allow_sealed: bool = False,
    min_rag_confidence: float = 0.85,
) -> tuple[ClaudeBankHandoffReport, list[CanonicalPaper], list[CanonicalQuestion]]:
    """Validate and ingest Claude parser v1/v2 bank exports into MIE Canonical v3 with RAG quarantine."""
    if default_split in SEALED_SPLITS and not allow_sealed:
        raise DatasetLeakageError(
            f"Refusing to ingest into sealed split '{default_split.value}' via interactive handoff"
        )

    schema_ver = 1 if isinstance(payload, list) else int(payload.get("schema_version", 2))
    raw_q_list = payload if isinstance(payload, list) else (payload.get("questions") or [])
    conf_by_sid: dict[str, float] = {}
    for rq in raw_q_list:
        if isinstance(rq, dict) and rq.get("source_id"):
            conf_raw = rq.get("extraction_confidence", rq.get("confidence", 1.0))
            try:
                conf_by_sid[str(rq["source_id"])] = float(conf_raw)
            except (TypeError, ValueError):
                conf_by_sid[str(rq["source_id"])] = 0.0

    papers, questions = VceBankAdapter.import_payload(
        payload,
        default_split=default_split,
        tenant_id=tenant_id,
    )

    warnings: list[str] = []
    if schema_ver not in (1, 2, 3):
        warnings.append(f"Unexpected schema_version={schema_ver}; normalized with v2 rules")

    accepted: list[CanonicalQuestion] = []
    dups = 0
    missing_ans = 0
    rag_ok_cnt = 0
    quarantined_cnt = 0
    q_reasons: dict[str, int] = {}
    ded = deduper or QuestionDeduplicator()

    for q in questions:
        if q.split_set in SEALED_SPLITS and not allow_sealed:
            raise DatasetLeakageError(f"Blocked sealed split record {q.source_id} during Claude handoff")
        if ded.check(q) is not None:
            dups += 1
            continue
        ded.index([q])

        reasons: list[str] = []
        conf = conf_by_sid.get(q.source_id, 1.0)
        if conf < min_rag_confidence:
            reasons.append("low_extraction_confidence")
        latex_err = has_damaged_latex(q.stem + " " + " ".join(p.text for p in q.parts))
        if latex_err:
            reasons.append(f"damaged_latex:{latex_err}")
        if not q.answers:
            missing_ans += 1
            reasons.append("missing_answers")
        if q.marks <= 0 or (q.parts and sum(p.marks for p in q.parts) != q.marks):
            reasons.append("marks_mismatch")

        if reasons:
            q.quality_tier = QualityTier.RAW_PARSED
            quarantined_cnt += 1
            for r in reasons:
                q_reasons[r] = q_reasons.get(r, 0) + 1
        else:
            q.quality_tier = QualityTier.AUTO_VERIFIED
            rag_ok_cnt += 1
        accepted.append(q)

    if repo is not None:
        repo.upsert_papers(papers)
        repo.upsert_questions(accepted)
        repo.append_audit_log(
            actor_id="claude_handoff",
            tenant_id=tenant_id,
            action="claude_bank_ingest",
            resource_id=f"batch_{len(accepted)}",
            details={
                "papers": len(papers),
                "accepted": len(accepted),
                "duplicates_skipped": dups,
                "rag_eligible": rag_ok_cnt,
                "quarantined": quarantined_cnt,
                "split": default_split.value,
            },
        )

    report = ClaudeBankHandoffReport(
        schema_version_seen=schema_ver,
        tenant_id=tenant_id,
        default_split=default_split,
        papers_imported=len(papers),
        questions_parsed=len(questions),
        questions_accepted=len(accepted),
        duplicates_skipped=dups,
        missing_answers_count=missing_ans,
        rag_eligible_count=rag_ok_cnt,
        quarantined_count=quarantined_cnt,
        quarantine_reasons=q_reasons,
        warnings=warnings,
    )
    return report, papers, accepted

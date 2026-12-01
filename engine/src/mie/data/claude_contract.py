"""Stable handoff contract & ingestion validator for Claude's vce-exam-classifier parser."""

from __future__ import annotations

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
    StrictModel,
)
from mie.data.storage import SQLiteQuestionRepository


class ClaudeBankHandoffReport(StrictModel):
    schema_version_seen: int
    tenant_id: str
    default_split: DatasetSplit
    papers_imported: int
    questions_parsed: int
    questions_accepted: int
    duplicates_skipped: int
    missing_answers_count: int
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
) -> tuple[ClaudeBankHandoffReport, list[CanonicalPaper], list[CanonicalQuestion]]:
    """Validate and ingest Claude parser v1/v2 bank exports into MIE Canonical v3 safely."""
    if default_split in SEALED_SPLITS and not allow_sealed:
        raise DatasetLeakageError(
            f"Refusing to ingest into sealed split '{default_split.value}' via interactive handoff"
        )

    schema_ver = 1 if isinstance(payload, list) else int(payload.get("schema_version", 2))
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
    ded = deduper or QuestionDeduplicator()

    for q in questions:
        if q.split_set in SEALED_SPLITS and not allow_sealed:
            raise DatasetLeakageError(f"Blocked sealed split record {q.source_id} during Claude handoff")
        if ded.check(q) is not None:
            dups += 1
            continue
        ded.index([q])
        if not q.answers:
            missing_ans += 1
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
        warnings=warnings,
    )
    return report, papers, accepted

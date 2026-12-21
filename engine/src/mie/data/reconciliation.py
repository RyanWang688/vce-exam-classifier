"""Record-level Ingestion Reconciliation Ledger proving zero silent data loss across persistence & consumers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import Field

from mie.data.schemas import StrictModel


class LedgerEntry(StrictModel):
    """Per-record conservation state spanning processing, persistence, indexing, and RAG admission."""

    run_id: str
    source_id: str
    paper_id: str | None = None
    split_set: str
    input_type: str = "vce"
    content_version_hash: str
    received: bool = True
    accepted: bool = True
    stored: bool = False
    exact_duplicate: bool = False
    linked_near_duplicate: bool = False
    canonical_representative_id: str
    relationship_target_id: str | None = None
    relationship_reason: str | None = None
    quarantined: bool = False
    rejected: bool = False
    failed: bool = False
    indexed: bool = False
    retrievable: bool = False
    admitted_for_generation: bool = False
    usage_tier: str = "pending_human_review"
    quality_tier: str = "raw_parsed"
    algo_version: str = "identity-graph-v2.0"
    policy_version: str = "admission-v1.0"
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ReconciliationReport(StrictModel):
    """Independent DB-verified conservation report proving stored + retrievable + admitted integrity."""

    run_id: str
    received_count: int
    accepted_count: int
    stored_count: int
    exact_duplicate_linked_count: int
    near_duplicate_linked_count: int
    quarantined_count: int
    rejected_count: int
    failed_count: int
    indexed_count: int
    retrievable_count: int
    admitted_for_generation_count: int
    archive_only_count: int
    # Independent DB table checks (never trusting API return counts alone)
    db_questions_count: int = 0
    db_vce_count: int = 0
    db_archive_count: int = 0
    db_fts_indexed_count: int = 0
    db_relationship_edges_count: int = 0
    db_admitted_generation_count: int = 0
    db_provenance_intact_count: int = 0
    conservation_verified: bool = False
    discrepancies: list[str] = Field(default_factory=list)
    notes: dict[str, Any] = Field(default_factory=dict)

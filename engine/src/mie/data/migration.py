"""Backward-compatible v1/v2 <-> v3 bank migration and reversible SQLite schema runner."""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from mie.data.dedupe import compute_content_hash
from mie.data.schemas import (
    AnswerSpec,
    CanonicalPaper,
    CanonicalQuestion,
    DatasetSplit,
    Difficulty,
    FigureSpec,
    OriginType,
    PaperAttachment,
    Provenance,
    QualityTier,
    QuestionType,
    SubPart,
    VerificationEpistemicStatus,
)
from mie.data.taxonomy import canonicalize_topic, normalize_subject, normalize_unit


class MigrationError(RuntimeError):
    """Raised when a schema migration fails and triggers rollback."""


def _parse_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val
    if isinstance(val, str) and val.strip():
        try:
            return datetime.fromisoformat(val.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(UTC)


def _normalize_qtype(raw: str | None) -> QuestionType:
    low = (raw or "").strip().lower()
    if "multi" in low or low == "mc":
        return QuestionType.MULTIPLE_CHOICE
    if "extend" in low:
        return QuestionType.EXTENDED_RESPONSE
    return QuestionType.SHORT_ANSWER


def _normalize_difficulty(raw: str | None) -> Difficulty | None:
    low = (raw or "").strip().lower()
    if low == "easy":
        return Difficulty.EASY
    if low == "medium":
        return Difficulty.MEDIUM
    if low == "hard":
        return Difficulty.HARD
    return None


def _normalize_quality(row: dict[str, Any]) -> QualityTier:
    if row.get("generated"):
        st = (row.get("status") or "pending").lower()
        if st == "approved":
            return QualityTier.TEACHER_APPROVED
        if st == "rejected":
            return QualityTier.REJECTED
        return QualityTier.PENDING_TEACHER_REVIEW
    if row.get("confirmed"):
        return QualityTier.TEACHER_APPROVED
    return QualityTier.RAW_PARSED


def _normalize_parts(row: dict[str, Any]) -> list[SubPart]:
    raw_parts = row.get("sub_parts") or row.get("gen_parts") or []
    out: list[SubPart] = []
    for i, p in enumerate(raw_parts):
        label = str(p.get("label") or chr(97 + i))
        text = str(p.get("text") or "")
        marks = max(0, int(p.get("marks") or 0))
        out.append(SubPart(label=label, text=text, marks=marks))
    return out


def _normalize_answers(row: dict[str, Any]) -> list[AnswerSpec]:
    out: list[AnswerSpec] = []
    for a in row.get("answers") or []:
        if not isinstance(a, dict):
            continue
        lbl = str(a.get("label") or "ans")
        val = str(a.get("value") or a.get("value_latex") or "").strip()
        if val:
            out.append(AnswerSpec(label=lbl, value_latex=val))
    return out


def _normalize_options(row: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for o in row.get("options") or []:
        if isinstance(o, str):
            out.append(o)
        elif isinstance(o, dict) and o.get("text"):
            out.append(str(o["text"]))
    return out


def _normalize_figure(fig: Any) -> FigureSpec | None:
    if not isinstance(fig, dict):
        return None
    try:
        return FigureSpec.model_validate(fig)
    except Exception:
        return None


def upgrade_v1_or_v2_to_v3(
    bank_payload: dict[str, Any] | list[dict[str, Any]],
    default_split: DatasetSplit = DatasetSplit.DEV,
    tenant_id: str = "shared_vcaa",
) -> tuple[list[CanonicalPaper], list[CanonicalQuestion]]:
    """Upgrade legacy v1 (list) or v2 (vce-question-bank) payloads into v3 canonical records."""
    if isinstance(bank_payload, list):
        raw_questions = bank_payload
        raw_papers: list[dict[str, Any]] = []
    else:
        raw_questions = list(bank_payload.get("questions") or [])
        raw_papers = list(bank_payload.get("papers") or [])

    papers: list[CanonicalPaper] = []
    seen_paper_ids: set[str] = set()
    for p in raw_papers:
        pid = str(p.get("paper_id") or "")
        if not pid or pid in seen_paper_ids:
            continue
        seen_paper_ids.add(pid)
        corpus_meta = (p.get("meta") or {}).get("corpus") or {}
        subj = normalize_subject(p.get("subject"))
        unit = normalize_unit(p.get("unit"))
        attachments = [
            PaperAttachment(
                kind="solutions" if "sol" in str(att.get("kind", "")).lower() else "other",
                asset_id=str(att.get("asset") or att.get("asset_id") or ""),
                file_name=str(att.get("file_name") or ""),
            )
            for att in (p.get("attachments") or [])
            if isinstance(att, dict)
        ]
        kind_raw = str(p.get("kind") or "exam").lower()
        kind = kind_raw if kind_raw in ("exam", "solutions", "report", "other") else "exam"
        year_val = p.get("year")
        year_int = int(year_val) if isinstance(year_val, int) or (isinstance(year_val, str) and year_val.isdigit()) else None
        if year_int is not None and not (1980 <= year_int <= 2035):
            year_int = None

        papers.append(
            CanonicalPaper(
                paper_id=pid,
                subject=subj,
                unit=unit,
                year=year_int,
                publisher=p.get("publisher"),
                paper_title=str(p.get("paper_title") or ""),
                paper_type=p.get("paper_type"),
                kind=kind,  # type: ignore[arg-type]
                file_name=str(p.get("file_name") or ""),
                file_type=str(p.get("file_type") or "pdf"),
                file_sha256=corpus_meta.get("sha"),
                split_set=default_split,
                tenant_id=tenant_id,
                question_ids=[str(qid) for qid in (p.get("question_ids") or [])],
                attachments=attachments,
                source_assets=[str(a) for a in (p.get("source_assets") or [])],
                legacy_passthrough={
                    k: v
                    for k, v in p.items()
                    if k not in {"schema_version", "paper_id", "subject", "unit", "year", "publisher", "paper_title", "paper_type", "kind", "file_name", "file_type", "question_ids", "attachments", "source_assets"}
                },
                created_at=_parse_dt(p.get("created_at")),
                updated_at=_parse_dt(p.get("updated_at")),
            )
        )

    questions: list[CanonicalQuestion] = []
    for row in raw_questions:
        sid = str(row.get("source_id") or "")
        if not sid:
            continue
        src = row.get("source") if isinstance(row.get("source"), dict) else {}
        is_gen = bool(row.get("generated"))
        origin = OriginType.AI_GENERATED if is_gen else OriginType.EXAM_PARSED
        subj = normalize_subject(row.get("subject"))
        unit = normalize_unit(row.get("unit"))
        topic = canonicalize_topic(str(row.get("topic") or "Unclassified"))
        qtype = _normalize_qtype(row.get("question_type"))
        marks = max(0, int(row.get("marks") or 0))
        parts = _normalize_parts(row)
        options = _normalize_options(row)
        answers = _normalize_answers(row)
        quality = _normalize_quality(row)
        year_val = src.get("year")
        year_int = int(year_val) if isinstance(year_val, int) or (isinstance(year_val, str) and year_val.isdigit()) else None
        if year_int is not None and not (1980 <= year_int <= 2035):
            year_int = None

        paper_id = row.get("paper_id") or src.get("file_sha256")
        if is_gen:
            paper_id = None

        marks_mismatch = bool(row.get("marks_mismatch"))
        if parts and sum(p.marks for p in parts) != marks:
            marks_mismatch = True

        ver_status = VerificationEpistemicStatus.UNVERIFIABLE
        if is_gen and ("check_ok" in row or isinstance(row.get("check"), dict)):
            # Downgrade legacy check_ok to NUMERICALLY_PLAUSIBLE_UNPROVED because v2 had no symbolic proof
            ver_status = (
                VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED
                if row.get("check_ok")
                else VerificationEpistemicStatus.PROVED_INCORRECT
            )

        prov = Provenance(
            origin_type=origin,
            paper_id=str(paper_id) if paper_id else None,
            file_sha256=src.get("file_sha256"),
            source_label=str(src.get("label") or sid),
            publisher=src.get("publisher"),
            year=year_int,
            paper_type=src.get("paper_type"),
            adapted_from=row.get("adapted_from") or src.get("adapted_from"),
            based_on_ids=[str(x) for x in (row.get("based_on") or [])],
            spec_rule_versions=[f"legacy-spec-v{row['spec_version']}"] if row.get("spec_version") is not None else [],
            model_id=row.get("model"),
            created_by=str(row.get("created_by") or "legacy_import"),
            reviewed_by=row.get("reviewed_by") or ("legacy_reviewer" if quality == QualityTier.TEACHER_APPROVED else None),
            tenant_id=tenant_id,
        )

        # Ensure v1 snapshot base64 isn't lost in passthrough if present, without crashing
        passthrough = {
            k: v
            for k, v in row.items()
            if k in {"crop", "crop_flags", "crop_edited", "heading_box", "figures", "section", "area", "page", "confidence", "math_problems", "review_reasons", "ai_original", "reason", "snapshot"}
        }

        q = CanonicalQuestion(
            source_id=sid,
            subject=subj,
            unit=unit,
            topic=topic,
            alternative_topics=[canonicalize_topic(str(t)) for t in (row.get("alternative_topics") or [])],
            question_type=qtype,
            marks=marks,
            difficulty=_normalize_difficulty(row.get("difficulty")),
            difficulty_source=row.get("difficulty_source"),
            facility=float(row["facility"]) if isinstance(row.get("facility"), (int, float)) and 0.0 <= float(row["facility"]) <= 1.0 else None,
            stem=str(row.get("stem") or row.get("text") or ""),
            options=options,
            parts=parts,
            answers=answers,
            solution=str(row.get("solution") or ""),
            marking=str(row.get("marking") or ""),
            skill=str(row.get("skill") or ""),
            figure=_normalize_figure(row.get("figure")),
            split_set=default_split,
            quality_tier=quality,
            verification_status=ver_status,
            marks_mismatch=marks_mismatch,
            provenance=prov,
            snapshot_asset=row.get("snapshot_asset") or (f"{sid}#snapshot" if row.get("snapshot") else None),
            legacy_passthrough=passthrough,
            created_at=_parse_dt(row.get("created_at") or row.get("created")),
            updated_at=_parse_dt(row.get("updated_at") or row.get("saved_at")),
        )
        q.content_hash = compute_content_hash(q)
        questions.append(q)

    return papers, questions


def export_v3_to_v2_bank(
    papers: list[CanonicalPaper],
    questions: list[CanonicalQuestion],
    specs: list[dict[str, Any]] | None = None,
    feedback: list[dict[str, Any]] | None = None,
    assets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Export canonical v3 records back into `vce-question-bank` schema_version=2 format."""
    v2_papers = []
    for p in papers:
        row: dict[str, Any] = {
            "schema_version": 2,
            "paper_id": p.paper_id,
            "subject": p.subject.value,
            "unit": p.unit.value,
            "year": p.year,
            "publisher": p.publisher,
            "paper_title": p.paper_title,
            "paper_type": p.paper_type,
            "kind": p.kind,
            "file_name": p.file_name,
            "file_type": p.file_type,
            "source_assets": p.source_assets,
            "question_ids": p.question_ids,
            "attachments": [{"kind": a.kind, "asset": a.asset_id, "file_name": a.file_name} for a in p.attachments],
            "created_at": p.created_at.isoformat(),
            "updated_at": p.updated_at.isoformat(),
            "created_by": p.tenant_id,
            "updated_by": p.tenant_id,
        }
        row.update(p.legacy_passthrough)
        v2_papers.append(row)

    v2_questions = []
    for q in questions:
        is_gen = q.provenance.origin_type == OriginType.AI_GENERATED
        status = "approved" if q.quality_tier == QualityTier.TEACHER_APPROVED else ("rejected" if q.quality_tier == QualityTier.REJECTED else "pending")
        qrow: dict[str, Any] = {
            "schema_version": 2,
            "source_id": q.source_id,
            "paper_id": q.provenance.paper_id,
            "subject": q.subject.value,
            "unit": q.unit.value,
            "topic": q.topic,
            "alternative_topics": q.alternative_topics,
            "question_number": q.legacy_passthrough.get("question_number"),
            "section": q.legacy_passthrough.get("section"),
            "area": q.legacy_passthrough.get("area"),
            "page": q.legacy_passthrough.get("page"),
            "text": q.stem,
            "marks": q.marks,
            "marks_mismatch": q.marks_mismatch,
            "question_type": q.question_type.value,
            "difficulty": q.difficulty.value if q.difficulty else None,
            "difficulty_source": q.difficulty_source,
            "facility": q.facility,
            "confirmed": q.quality_tier in (QualityTier.TEACHER_APPROVED, QualityTier.GOLD_GROUND_TRUTH),
            "edited": bool(q.provenance.reviewed_by),
            "snapshot_asset": q.snapshot_asset,
            "source": {
                "label": q.provenance.source_label,
                "publisher": q.provenance.publisher,
                "year": q.provenance.year,
                "paper_type": q.provenance.paper_type,
                "file_sha256": q.provenance.file_sha256,
            },
            "created_at": q.created_at.isoformat(),
            "updated_at": q.updated_at.isoformat(),
            "created_by": q.provenance.created_by,
            "updated_by": q.provenance.reviewed_by or q.provenance.created_by,
        }
        if is_gen:
            qrow.update(
                {
                    "generated": True,
                    "status": status,
                    "stem": q.stem,
                    "options": q.options,
                    "gen_parts": [{"label": p.label, "text": p.text, "marks": p.marks} for p in q.parts],
                    "answers": [{"label": a.label, "value": a.value_latex} for a in q.answers],
                    "solution": q.solution,
                    "marking": q.marking,
                    "skill": q.skill,
                    "figure": q.figure.model_dump(by_alias=True) if q.figure else None,
                    "based_on": q.provenance.based_on_ids,
                    "model": q.provenance.model_id,
                    "check_ok": q.verification_status == VerificationEpistemicStatus.PROVED_CORRECT,
                    "reviewed": q.created_at.isoformat() if q.provenance.reviewed_by else None,
                }
            )
        else:
            qrow["sub_parts"] = [{"label": p.label, "text": p.text, "marks": p.marks} for p in q.parts]

        for k, v in q.legacy_passthrough.items():
            qrow.setdefault(k, v)
        v2_questions.append(qrow)

    return {
        "format": "vce-question-bank",
        "schema_version": 2,
        "exported_at": datetime.now(UTC).isoformat(),
        "papers": v2_papers,
        "questions": v2_questions,
        "specs": specs or [],
        "feedback": feedback or [],
        "assets": assets or [],
    }


class VceBankAdapter:
    """Facade for importing/exporting legacy vce-question-bank files."""

    @staticmethod
    def import_payload(
        payload: dict[str, Any] | list[dict[str, Any]],
        default_split: DatasetSplit = DatasetSplit.DEV,
        tenant_id: str = "shared_vcaa",
    ) -> tuple[list[CanonicalPaper], list[CanonicalQuestion]]:
        return upgrade_v1_or_v2_to_v3(payload, default_split=default_split, tenant_id=tenant_id)

    @staticmethod
    def export_payload(
        papers: list[CanonicalPaper],
        questions: list[CanonicalQuestion],
        specs: list[dict[str, Any]] | None = None,
        feedback: list[dict[str, Any]] | None = None,
        assets: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return export_v3_to_v2_bank(papers, questions, specs=specs, feedback=feedback, assets=assets)


@dataclass(frozen=True)
class SchemaMigration:
    version: int
    name: str
    up_sql: str
    down_sql: str


class MigrationRunner:
    """Reversible SQLite schema migration runner with pre-migration backup and rollback."""

    def __init__(self, db_path: str, migrations: list[SchemaMigration]) -> None:
        self.db_path = db_path
        self.migrations = sorted(migrations, key=lambda m: m.version)

    def _ensure_table(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                checksum TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )

    def current_version(self) -> int:
        if not os.path.exists(self.db_path):
            return 0
        conn = sqlite3.connect(self.db_path)
        try:
            self._ensure_table(conn)
            row = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()

    def apply_all(self, backup_dir: str | None = None) -> list[int]:
        applied: list[int] = []
        backup_path: str | None = None
        if os.path.exists(self.db_path) and backup_dir:
            os.makedirs(backup_dir, exist_ok=True)
            backup_path = os.path.join(backup_dir, f"{os.path.basename(self.db_path)}.bak")
            shutil.copy2(self.db_path, backup_path)

        conn = sqlite3.connect(self.db_path)
        try:
            self._ensure_table(conn)
            existing = {
                r[0]: r[1]
                for r in conn.execute("SELECT version, checksum FROM schema_migrations").fetchall()
            }
            for mig in self.migrations:
                chk = hashlib.sha256(mig.up_sql.encode("utf-8")).hexdigest()[:16]
                if mig.version in existing:
                    if existing[mig.version] != chk:
                        raise MigrationError(f"Checksum mismatch for migration v{mig.version}")
                    continue
                conn.executescript(mig.up_sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, checksum, applied_at) VALUES (?, ?, ?, ?)",
                    (mig.version, mig.name, chk, datetime.now(UTC).isoformat()),
                )
                conn.commit()
                applied.append(mig.version)
        except Exception as exc:
            conn.close()
            if backup_path and os.path.exists(backup_path):
                shutil.copy2(backup_path, self.db_path)
            raise MigrationError(f"Migration failed and rolled back: {exc}") from exc
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return applied

    def rollback_to(self, target_version: int) -> list[int]:
        reverted: list[int] = []
        conn = sqlite3.connect(self.db_path)
        try:
            self._ensure_table(conn)
            for mig in reversed(self.migrations):
                if mig.version <= target_version:
                    continue
                row = conn.execute("SELECT 1 FROM schema_migrations WHERE version=?", (mig.version,)).fetchone()
                if not row:
                    continue
                conn.executescript(mig.down_sql)
                conn.execute("DELETE FROM schema_migrations WHERE version=?", (mig.version,))
                conn.commit()
                reverted.append(mig.version)
        finally:
            conn.close()
        return reverted

"""SQLite WAL repository with tenant isolation, split-leakage guard, FTS5, and tamper-evident audit log."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from mie.data.dedupe import RelationshipEdge
from mie.data.migration import MigrationRunner, SchemaMigration
from mie.data.reconciliation import LedgerEntry, ReconciliationReport
from mie.data.schemas import (
    SEALED_SPLITS,
    AuditLogEntry,
    CanonicalPaper,
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    FormulaEvidenceRecord,
    QualityTier,
    QuestionType,
    Subject,
    UsagePermissionTier,
)

CORE_MIGRATIONS = [
    SchemaMigration(
        version=1,
        name="core_tables_and_fts5",
        up_sql="""
        CREATE TABLE IF NOT EXISTS papers (
            paper_id TEXT PRIMARY KEY,
            subject TEXT NOT NULL,
            unit TEXT NOT NULL,
            year INTEGER,
            publisher TEXT,
            split_set TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            file_sha256 TEXT,
            updated_at TEXT NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_papers_tenant_split ON papers(tenant_id, split_set);

        CREATE TABLE IF NOT EXISTS questions (
            source_id TEXT PRIMARY KEY,
            paper_id TEXT,
            subject TEXT NOT NULL,
            unit TEXT NOT NULL,
            topic TEXT NOT NULL,
            question_type TEXT NOT NULL,
            marks INTEGER NOT NULL,
            difficulty TEXT,
            split_set TEXT NOT NULL,
            quality_tier TEXT NOT NULL,
            verification_status TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            content_hash TEXT,
            updated_at TEXT NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_q_filter ON questions(tenant_id, split_set, subject, topic, question_type, difficulty, marks, quality_tier);
        CREATE INDEX IF NOT EXISTS idx_q_hash ON questions(content_hash);

        CREATE VIRTUAL TABLE IF NOT EXISTS questions_fts USING fts5(
            source_id UNINDEXED,
            topic,
            stem_body,
            skill,
            math_tags,
            tokenize='porter unicode61'
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            action TEXT NOT NULL,
            resource_id TEXT NOT NULL,
            details_json TEXT NOT NULL,
            prev_hash TEXT NOT NULL,
            entry_hash TEXT NOT NULL
        );
        """,
        down_sql="""
        DROP TABLE IF EXISTS audit_log;
        DROP TABLE IF EXISTS questions_fts;
        DROP TABLE IF EXISTS questions;
        DROP TABLE IF EXISTS papers;
        """,
    ),
    SchemaMigration(
        version=2,
        name="ordered_filter_covering_indexes",
        up_sql="""
        CREATE INDEX IF NOT EXISTS idx_q_ordered_filter ON questions(
            tenant_id, subject, source_id, split_set, marks, topic, question_type, difficulty, quality_tier
        );
        CREATE INDEX IF NOT EXISTS idx_q_tenant_ordered ON questions(
            tenant_id, source_id, split_set, subject, marks
        );
        """,
        down_sql="""
        DROP INDEX IF EXISTS idx_q_ordered_filter;
        DROP INDEX IF EXISTS idx_q_tenant_ordered;
        """,
    ),
    SchemaMigration(
        version=3,
        name="reconciliation_relationships_admission_and_formula_evidence",
        up_sql="""
        ALTER TABLE questions ADD COLUMN input_type TEXT NOT NULL DEFAULT 'vce';
        ALTER TABLE questions ADD COLUMN usage_tier TEXT NOT NULL DEFAULT 'pending_human_review';
        ALTER TABLE questions ADD COLUMN retrievable INTEGER NOT NULL DEFAULT 1;
        ALTER TABLE questions ADD COLUMN admitted_for_generation INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE questions ADD COLUMN source_fidelity_status TEXT NOT NULL DEFAULT 'not_verified';

        CREATE INDEX IF NOT EXISTS idx_q_admission_gate ON questions(
            tenant_id, split_set, input_type, retrievable, admitted_for_generation, quality_tier
        );

        CREATE TABLE IF NOT EXISTS ingestion_ledger (
            run_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            paper_id TEXT,
            split_set TEXT NOT NULL,
            input_type TEXT NOT NULL,
            content_version_hash TEXT NOT NULL,
            received INTEGER NOT NULL,
            accepted INTEGER NOT NULL,
            stored INTEGER NOT NULL,
            exact_duplicate INTEGER NOT NULL,
            linked_near_duplicate INTEGER NOT NULL,
            canonical_representative_id TEXT NOT NULL,
            quarantined INTEGER NOT NULL,
            rejected INTEGER NOT NULL,
            failed INTEGER NOT NULL,
            indexed INTEGER NOT NULL,
            retrievable INTEGER NOT NULL,
            admitted_for_generation INTEGER NOT NULL,
            usage_tier TEXT NOT NULL,
            quality_tier TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            PRIMARY KEY (run_id, source_id)
        );
        CREATE INDEX IF NOT EXISTS idx_ledger_run ON ingestion_ledger(run_id, stored, retrievable, admitted_for_generation);

        CREATE TABLE IF NOT EXISTS question_relationships (
            edge_id TEXT PRIMARY KEY,
            source_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            relationship_type TEXT NOT NULL,
            status TEXT NOT NULL,
            confidence REAL NOT NULL,
            match_method TEXT NOT NULL,
            algo_version TEXT NOT NULL,
            reversible INTEGER NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_rel_source ON question_relationships(source_id, relationship_type);
        CREATE INDEX IF NOT EXISTS idx_rel_target ON question_relationships(target_id, relationship_type);

        CREATE TABLE IF NOT EXISTS formula_evidence_records (
            formula_id TEXT PRIMARY KEY,
            record_id TEXT NOT NULL,
            split_set TEXT NOT NULL,
            semantic_parse_ok INTEGER NOT NULL,
            diagnostic_category TEXT NOT NULL,
            source_fidelity_status TEXT NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_formula_rec ON formula_evidence_records(record_id, split_set, diagnostic_category);

        CREATE TABLE IF NOT EXISTS formula_error_attributions (
            formula_id TEXT PRIMARY KEY,
            record_id TEXT NOT NULL,
            split_set TEXT NOT NULL,
            primary_category TEXT NOT NULL,
            responsible_engine TEXT NOT NULL,
            severity INTEGER NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_attr_cat ON formula_error_attributions(primary_category, responsible_engine);
        """,
        down_sql="""
        DROP INDEX IF EXISTS idx_attr_cat;
        DROP TABLE IF EXISTS formula_error_attributions;
        DROP INDEX IF EXISTS idx_formula_rec;
        DROP TABLE IF EXISTS formula_evidence_records;
        DROP INDEX IF EXISTS idx_rel_target;
        DROP INDEX IF EXISTS idx_rel_source;
        DROP TABLE IF EXISTS question_relationships;
        DROP INDEX IF EXISTS idx_ledger_run;
        DROP TABLE IF EXISTS ingestion_ledger;
        DROP INDEX IF EXISTS idx_q_admission_gate;
        ALTER TABLE questions DROP COLUMN source_fidelity_status;
        ALTER TABLE questions DROP COLUMN admitted_for_generation;
        ALTER TABLE questions DROP COLUMN retrievable;
        ALTER TABLE questions DROP COLUMN usage_tier;
        ALTER TABLE questions DROP COLUMN input_type;
        """,
    ),
    SchemaMigration(
        version=4,
        name="physical_split_fts_and_reversible_relationships",
        up_sql="""
        ALTER TABLE question_relationships ADD COLUMN revoked INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE question_relationships ADD COLUMN revoked_reason TEXT;
        CREATE INDEX IF NOT EXISTS idx_rel_active ON question_relationships(source_id, revoked, relationship_type);

        CREATE VIRTUAL TABLE IF NOT EXISTS questions_fts_val USING fts5(
            source_id UNINDEXED,
            topic,
            stem_body,
            skill,
            math_tags,
            tokenize='porter unicode61'
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS questions_fts_bench USING fts5(
            source_id UNINDEXED,
            topic,
            stem_body,
            skill,
            math_tags,
            tokenize='porter unicode61'
        );

        INSERT INTO questions_fts_val(rowid, source_id, topic, stem_body, skill, math_tags)
        SELECT f.rowid, f.source_id, f.topic, f.stem_body, f.skill, f.math_tags
        FROM questions_fts f
        JOIN questions q ON q.rowid = f.rowid
        WHERE q.split_set = 'val'
          AND f.rowid NOT IN (SELECT rowid FROM questions_fts_val);

        INSERT INTO questions_fts_bench(rowid, source_id, topic, stem_body, skill, math_tags)
        SELECT f.rowid, f.source_id, f.topic, f.stem_body, f.skill, f.math_tags
        FROM questions_fts f
        JOIN questions q ON q.rowid = f.rowid
        WHERE q.split_set = 'synthetic_benchmark'
          AND f.rowid NOT IN (SELECT rowid FROM questions_fts_bench);

        DELETE FROM questions_fts
        WHERE rowid IN (
            SELECT rowid FROM questions WHERE split_set NOT IN ('dev', 'production')
        );
        """,
        down_sql="""
        DROP TABLE IF EXISTS questions_fts_bench;
        DROP TABLE IF EXISTS questions_fts_val;
        DROP INDEX IF EXISTS idx_rel_active;
        ALTER TABLE question_relationships DROP COLUMN revoked_reason;
        ALTER TABLE question_relationships DROP COLUMN revoked;
        """,
    ),
]


class SQLiteQuestionRepository:
    """Thread-safe SQLite WAL repository enforcing tenant isolation and blind-test sealing."""

    def __init__(self, db_path: str, *, persistent_connection: bool = False) -> None:
        self.db_path = db_path
        self.persistent_connection = persistent_connection
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        MigrationRunner(db_path, CORE_MIGRATIONS).apply_all()
        self._tls = threading.local()
        self._conns_lock = threading.Lock()
        self._open_conns: list[sqlite3.Connection] = []
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA cache_size=-32000;")
            conn.execute("PRAGMA temp_store=MEMORY;")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if not self.persistent_connection:
            conn = sqlite3.connect(self.db_path, timeout=30.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA cache_size=-32000;")
            conn.execute("PRAGMA temp_store=MEMORY;")
            try:
                yield conn
            finally:
                conn.close()
            return
        conn_tls: sqlite3.Connection | None = getattr(self._tls, "conn", None)
        if conn_tls is None:
            conn_tls = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
            conn_tls.row_factory = sqlite3.Row
            conn_tls.execute("PRAGMA cache_size=-32000;")
            conn_tls.execute("PRAGMA temp_store=MEMORY;")
            self._tls.conn = conn_tls
            with self._conns_lock:
                self._open_conns.append(conn_tls)
        yield conn_tls

    def close(self) -> None:
        """Close cached SQLite connections cleanly (required before external schema rollback/file deletion)."""
        with self._conns_lock:
            for c in self._open_conns:
                try:
                    c.close()
                except Exception:
                    pass
            self._open_conns.clear()
        if hasattr(self._tls, "conn"):
            delattr(self._tls, "conn")

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    @staticmethod
    def _fts_fields(q: CanonicalQuestion) -> tuple[str, str, str, str, str]:
        stem_body = " ".join([q.stem, *(p.text for p in q.parts), *q.options])
        tags = " ".join(op for rec in q.math_expressions for op in rec.operator_signature)
        return q.source_id, q.topic, stem_body, q.skill, tags

    @staticmethod
    def is_fts_eligible(q: CanonicalQuestion) -> bool:
        """Only retrievable VCE non-sealed non-rejected records belong in questions_fts."""
        return (
            q.retrievable
            and q.input_type == "vce"
            and q.split_set not in SEALED_SPLITS
            and q.quality_tier != QualityTier.REJECTED
            and q.usage_tier != UsagePermissionTier.ARCHIVE_ONLY
        )

    def upsert_papers(self, papers: Sequence[CanonicalPaper]) -> int:
        if not papers:
            return 0
        rows = [
            (
                p.paper_id,
                p.subject.value,
                p.unit.value,
                p.year,
                p.publisher,
                p.split_set.value,
                p.tenant_id,
                p.file_sha256,
                p.updated_at.isoformat(),
                p.model_dump_json(),
            )
            for p in papers
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO papers(paper_id, subject, unit, year, publisher, split_set, tenant_id, file_sha256, updated_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(paper_id) DO UPDATE SET
                    subject=excluded.subject, unit=excluded.unit, year=excluded.year,
                    publisher=excluded.publisher, split_set=excluded.split_set,
                    tenant_id=excluded.tenant_id, file_sha256=excluded.file_sha256,
                    updated_at=excluded.updated_at, payload_json=excluded.payload_json
                """,
                rows,
            )
            conn.commit()
        return len(rows)

    def upsert_questions(self, questions: Sequence[CanonicalQuestion]) -> int:
        if not questions:
            return 0
        # Last-write-wins deduplication within batch so FTS5 rowids stay unique
        questions = list({q.source_id: q for q in questions}.values())
        q_rows = [
            (
                q.source_id,
                q.provenance.paper_id,
                q.subject.value,
                q.unit.value,
                q.topic,
                q.question_type.value,
                q.marks,
                q.difficulty.value if q.difficulty else None,
                q.split_set.value,
                q.quality_tier.value,
                q.verification_status.value,
                q.provenance.tenant_id,
                q.content_hash,
                q.updated_at.isoformat(),
                q.model_dump_json(),
                q.input_type,
                q.usage_tier.value,
                int(q.retrievable),
                int(q.admitted_for_generation),
                q.verification_evidence.source_fidelity.status,
            )
            for q in questions
        ]
        eligible_fts_qs = [q for q in questions if self.is_fts_eligible(q)]
        fts_dev = [self._fts_fields(q) for q in eligible_fts_qs if q.split_set in (DatasetSplit.DEV, DatasetSplit.PRODUCTION)]
        fts_val = [self._fts_fields(q) for q in eligible_fts_qs if q.split_set == DatasetSplit.VAL]
        fts_bench = [self._fts_fields(q) for q in eligible_fts_qs if q.split_set == DatasetSplit.SYNTHETIC_BENCHMARK]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO questions(
                    source_id, paper_id, subject, unit, topic, question_type, marks, difficulty,
                    split_set, quality_tier, verification_status, tenant_id, content_hash, updated_at, payload_json,
                    input_type, usage_tier, retrievable, admitted_for_generation, source_fidelity_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    paper_id=excluded.paper_id, subject=excluded.subject, unit=excluded.unit,
                    topic=excluded.topic, question_type=excluded.question_type, marks=excluded.marks,
                    difficulty=excluded.difficulty, split_set=excluded.split_set,
                    quality_tier=excluded.quality_tier, verification_status=excluded.verification_status,
                    tenant_id=excluded.tenant_id, content_hash=excluded.content_hash,
                    updated_at=excluded.updated_at, payload_json=excluded.payload_json,
                    input_type=excluded.input_type, usage_tier=excluded.usage_tier,
                    retrievable=excluded.retrievable, admitted_for_generation=excluded.admitted_for_generation,
                    source_fidelity_status=excluded.source_fidelity_status
                """,
                q_rows,
            )
            # Always purge stale FTS5 rows across all physical split tables first (batched <= 800 params)
            sids = [q.source_id for q in questions]
            rowid_map: dict[str, int] = {}
            for i in range(0, len(sids), 800):
                chunk = sids[i : i + 800]
                placeholders = ",".join("?" for _ in chunk)
                for r in conn.execute(
                    f"SELECT source_id, rowid FROM questions WHERE source_id IN ({placeholders})",
                    chunk,
                ).fetchall():
                    rowid_map[str(r[0])] = int(r[1])
            del_rowids = [(rowid_map[q.source_id],) for q in questions if q.source_id in rowid_map]
            if del_rowids:
                conn.executemany("DELETE FROM questions_fts WHERE rowid = ?", del_rowids)
                conn.executemany("DELETE FROM questions_fts_val WHERE rowid = ?", del_rowids)
                conn.executemany("DELETE FROM questions_fts_bench WHERE rowid = ?", del_rowids)
            if fts_dev:
                conn.executemany(
                    "INSERT INTO questions_fts(rowid, source_id, topic, stem_body, skill, math_tags) VALUES (?, ?, ?, ?, ?, ?)",
                    [(rowid_map[sid], sid, t, sb, sk, mt) for sid, t, sb, sk, mt in fts_dev],
                )
            if fts_val:
                conn.executemany(
                    "INSERT INTO questions_fts_val(rowid, source_id, topic, stem_body, skill, math_tags) VALUES (?, ?, ?, ?, ?, ?)",
                    [(rowid_map[sid], sid, t, sb, sk, mt) for sid, t, sb, sk, mt in fts_val],
                )
            if fts_bench:
                conn.executemany(
                    "INSERT INTO questions_fts_bench(rowid, source_id, topic, stem_body, skill, math_tags) VALUES (?, ?, ?, ?, ?, ?)",
                    [(rowid_map[sid], sid, t, sb, sk, mt) for sid, t, sb, sk, mt in fts_bench],
                )
            conn.commit()
        return len(q_rows)

    def get_question(
        self,
        source_id: str,
        tenant_id: str = "shared_vcaa",
        *,
        allow_sealed: bool = False,
    ) -> CanonicalQuestion | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, split_set, tenant_id FROM questions WHERE source_id = ?",
                (source_id,),
            ).fetchone()
        if not row:
            return None
        if row["tenant_id"] not in ("shared_vcaa", tenant_id):
            return None
        split = DatasetSplit(row["split_set"])
        if split in SEALED_SPLITS and not allow_sealed:
            raise DatasetLeakageError(
                f"Access denied to sealed split '{split.value}' for question {source_id}"
            )
        return CanonicalQuestion.model_validate_json(row["payload_json"])

    def query_questions(
        self,
        *,
        tenant_id: str = "shared_vcaa",
        include_shared: bool = True,
        subject: Subject | None = None,
        topic: str | None = None,
        question_type: QuestionType | None = None,
        difficulty: str | None = None,
        min_marks: int | None = None,
        max_marks: int | None = None,
        quality_tiers: Sequence[QualityTier] | None = None,
        splits: Sequence[DatasetSplit] | None = None,
        allow_sealed: bool = False,
        only_retrievable: bool = False,
        only_admitted_generation: bool = False,
        vce_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[CanonicalQuestion]:
        if splits and any(s in SEALED_SPLITS for s in splits) and not allow_sealed:
            raise DatasetLeakageError("Sealed holdout/blind-test splits cannot be queried outside SealedEvaluationEngine")

        clauses = []
        params: list[Any] = []
        if include_shared and tenant_id != "shared_vcaa":
            clauses.append("tenant_id IN (?, 'shared_vcaa')")
            params.append(tenant_id)
        else:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)

        if not allow_sealed:
            sealed_vals = tuple(s.value for s in SEALED_SPLITS)
            clauses.append(f"split_set NOT IN ({','.join('?' for _ in sealed_vals)})")
            params.extend(sealed_vals)

        if splits:
            clauses.append(f"split_set IN ({','.join('?' for _ in splits)})")
            params.extend(s.value for s in splits)
        if subject:
            clauses.append("subject = ?")
            params.append(subject.value)
        if topic:
            clauses.append("topic = ?")
            params.append(topic)
        if question_type:
            clauses.append("question_type = ?")
            params.append(question_type.value)
        if difficulty:
            clauses.append("difficulty = ?")
            params.append(difficulty)
        if min_marks is not None:
            clauses.append("marks >= ?")
            params.append(min_marks)
        if max_marks is not None:
            clauses.append("marks <= ?")
            params.append(max_marks)
        if quality_tiers:
            clauses.append(f"quality_tier IN ({','.join('?' for _ in quality_tiers)})")
            params.extend(t.value for t in quality_tiers)
        if only_retrievable:
            clauses.append("retrievable = 1")
        if only_admitted_generation:
            clauses.append("admitted_for_generation = 1 AND split_set IN ('dev', 'production')")
        if vce_only:
            clauses.append("input_type = 'vce'")

        sql = (
            "SELECT payload_json FROM questions WHERE rowid IN ("
            f"SELECT rowid FROM questions WHERE {' AND '.join(clauses)} ORDER BY source_id LIMIT ? OFFSET ?"
            ") ORDER BY source_id"
        )
        params.extend([limit, offset])
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [CanonicalQuestion.model_validate_json(r["payload_json"]) for r in rows]

    def iter_indexable_questions(
        self,
        *,
        tenant_id: str = "shared_vcaa",
        include_shared: bool = True,
        allowed_splits: Sequence[DatasetSplit] = (DatasetSplit.DEV, DatasetSplit.PRODUCTION),
        batch_size: int = 5000,
    ) -> Iterator[list[CanonicalQuestion]]:
        """Keyset-paginated O(N) iteration over physically split-isolated non-sealed questions ordered by SQLite rowid."""
        safe_splits = [s for s in allowed_splits if s not in SEALED_SPLITS]
        if not safe_splits:
            return
        split_vals = tuple(s.value for s in safe_splits)
        clauses = [
            "rowid > ?",
            f"split_set IN ({','.join('?' for _ in split_vals)})",
        ]
        if include_shared and tenant_id != "shared_vcaa":
            clauses.append("tenant_id IN (?, 'shared_vcaa')")
            tenant_params: list[Any] = [tenant_id]
        else:
            clauses.append("tenant_id = ?")
            tenant_params = [tenant_id]

        sql = (
            f"SELECT rowid, payload_json FROM questions "
            f"WHERE {' AND '.join(clauses)} ORDER BY rowid ASC LIMIT ?"
        )
        last_rowid = 0
        with self._connect() as conn:
            while True:
                rows = conn.execute(
                    sql,
                    [last_rowid, *split_vals, *tenant_params, batch_size],
                ).fetchall()
                if not rows:
                    break
                yield [CanonicalQuestion.model_validate_json(r["payload_json"]) for r in rows]
                if len(rows) < batch_size:
                    break
                last_rowid = int(rows[-1]["rowid"])

    @staticmethod
    def _fts_tables_for_splits(allowed_splits: Sequence[DatasetSplit] | None) -> list[str]:
        splits = allowed_splits or (DatasetSplit.DEV, DatasetSplit.PRODUCTION)
        if any(s in SEALED_SPLITS for s in splits):
            raise DatasetLeakageError("Sealed holdout/blind-test splits cannot query FTS5")
        tables: list[str] = []
        if any(s in (DatasetSplit.DEV, DatasetSplit.PRODUCTION) for s in splits):
            tables.append("questions_fts")
        if any(s == DatasetSplit.VAL for s in splits):
            tables.append("questions_fts_val")
        if any(s == DatasetSplit.SYNTHETIC_BENCHMARK for s in splits):
            tables.append("questions_fts_bench")
        return tables

    def fts_search(
        self,
        fts_query: str,
        *,
        tenant_id: str = "shared_vcaa",
        subject: Subject | None = None,
        topic: str | None = None,
        allowed_splits: Sequence[DatasetSplit] | None = None,
        limit: int = 50,
    ) -> list[tuple[str, float, CanonicalQuestion]]:
        if not fts_query.strip():
            return []
        fts_tables = self._fts_tables_for_splits(allowed_splits)
        if not fts_tables:
            return []
        sealed_vals = tuple(s.value for s in SEALED_SPLITS)
        clauses = [
            f"q.split_set NOT IN ({','.join('?' for _ in sealed_vals)})",
            "q.retrievable = 1",
            "q.input_type = 'vce'",
            "q.quality_tier != 'rejected'",
        ]
        filter_params: list[Any] = [*sealed_vals]
        if allowed_splits:
            sp_vals = [s.value for s in allowed_splits]
            clauses.append(f"q.split_set IN ({','.join('?' for _ in sp_vals)})")
            filter_params.extend(sp_vals)
        if tenant_id != "shared_vcaa":
            clauses.append("q.tenant_id IN (?, 'shared_vcaa')")
            filter_params.append(tenant_id)
        else:
            clauses.append("q.tenant_id = ?")
            filter_params.append(tenant_id)
        if subject:
            clauses.append("q.subject = ?")
            filter_params.append(subject.value)
        if topic:
            clauses.append("q.topic = ?")
            filter_params.append(topic)

        candidate_limit = max(limit * 35, 3500) if (subject or topic) else max(limit * 10, 500)
        if len(fts_tables) == 1:
            tbl = fts_tables[0]
            cte_sql = f"""
            SELECT rowid, bm25({tbl}, 3.0, 1.0, 1.5, 2.0) AS rank_score
            FROM {tbl}
            WHERE {tbl} MATCH ?
            ORDER BY rank_score ASC
            LIMIT ?
            """
            fts_params: list[Any] = [fts_query, candidate_limit]
        else:
            unions = " UNION ALL ".join(
                f"SELECT rowid, bm25({t}, 3.0, 1.0, 1.5, 2.0) AS rank_score FROM {t} WHERE {t} MATCH ?"
                for t in fts_tables
            )
            cte_sql = f"""
            SELECT rowid, rank_score FROM ({unions})
            ORDER BY rank_score ASC
            LIMIT ?
            """
            fts_params = [fts_query] * len(fts_tables) + [candidate_limit]

        sql = f"""
        WITH top_fts AS MATERIALIZED (
            {cte_sql}
        )
        SELECT q.source_id, top_fts.rank_score, q.payload_json
        FROM top_fts
        CROSS JOIN questions q ON q.rowid = top_fts.rowid
        WHERE {' AND '.join(clauses)}
        ORDER BY top_fts.rank_score ASC
        LIMIT ?
        """
        params: list[Any] = [*fts_params, *filter_params, limit]
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            (r["source_id"], float(-r["rank_score"]), CanonicalQuestion.model_validate_json(r["payload_json"]))
            for r in rows
        ]

    def fts_search_ids(
        self,
        fts_query: str,
        *,
        tenant_id: str = "shared_vcaa",
        subject: Subject | None = None,
        topic: str | None = None,
        allowed_splits: Sequence[DatasetSplit] | None = None,
        limit: int = 60,
    ) -> list[tuple[str, float]]:
        """Fast lightweight split-isolated FTS5 ID search skipping payload_json reads & Pydantic validation."""
        if not fts_query.strip():
            return []
        fts_tables = self._fts_tables_for_splits(allowed_splits)
        if not fts_tables:
            return []
        sealed_vals = tuple(s.value for s in SEALED_SPLITS)
        clauses = [
            f"q.split_set NOT IN ({','.join('?' for _ in sealed_vals)})",
            "q.retrievable = 1",
            "q.input_type = 'vce'",
            "q.quality_tier != 'rejected'",
        ]
        filter_params: list[Any] = [*sealed_vals]
        if allowed_splits:
            sp_vals = [s.value for s in allowed_splits]
            clauses.append(f"q.split_set IN ({','.join('?' for _ in sp_vals)})")
            filter_params.extend(sp_vals)
        if tenant_id != "shared_vcaa":
            clauses.append("q.tenant_id IN (?, 'shared_vcaa')")
            filter_params.append(tenant_id)
        else:
            clauses.append("q.tenant_id = ?")
            filter_params.append(tenant_id)
        if subject:
            clauses.append("q.subject = ?")
            filter_params.append(subject.value)
        if topic:
            clauses.append("q.topic = ?")
            filter_params.append(topic)

        candidate_limit = max(limit * 12, 720) if (subject or topic) else max(limit * 4, 240)
        if len(fts_tables) == 1:
            tbl = fts_tables[0]
            cte_sql = f"""
            SELECT rowid, bm25({tbl}, 3.0, 1.0, 1.5, 2.0) AS rank_score
            FROM {tbl}
            WHERE {tbl} MATCH ?
            ORDER BY rank_score ASC
            LIMIT ?
            """
            fts_params: list[Any] = [fts_query, candidate_limit]
        else:
            unions = " UNION ALL ".join(
                f"SELECT rowid, bm25({t}, 3.0, 1.0, 1.5, 2.0) AS rank_score FROM {t} WHERE {t} MATCH ?"
                for t in fts_tables
            )
            cte_sql = f"""
            SELECT rowid, rank_score FROM ({unions})
            ORDER BY rank_score ASC
            LIMIT ?
            """
            fts_params = [fts_query] * len(fts_tables) + [candidate_limit]

        sql = f"""
        WITH top_fts AS MATERIALIZED (
            {cte_sql}
        )
        SELECT q.source_id, top_fts.rank_score
        FROM top_fts
        CROSS JOIN questions q ON q.rowid = top_fts.rowid
        WHERE {' AND '.join(clauses)}
        ORDER BY top_fts.rank_score ASC
        LIMIT ?
        """
        params: list[Any] = [*fts_params, *filter_params, limit]
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [(str(r["source_id"]), float(-r["rank_score"])) for r in rows]

    def count_questions(self, *, tenant_id: str = "shared_vcaa", include_sealed: bool = False) -> int:
        with self._connect() as conn:
            if include_sealed:
                row = conn.execute("SELECT COUNT(*) FROM questions WHERE tenant_id IN (?, 'shared_vcaa')", (tenant_id,)).fetchone()
            else:
                sealed_vals = tuple(s.value for s in SEALED_SPLITS)
                row = conn.execute(
                    f"SELECT COUNT(*) FROM questions WHERE tenant_id IN (?, 'shared_vcaa') AND split_set NOT IN ({','.join('?' for _ in sealed_vals)})",
                    (tenant_id, *sealed_vals),
                ).fetchone()
            return int(row[0])

    def upsert_ledger_entries(self, entries: Sequence[LedgerEntry]) -> int:
        if not entries:
            return 0
        rows = [
            (
                e.run_id,
                e.source_id,
                e.paper_id,
                e.split_set,
                e.input_type,
                e.content_version_hash,
                int(e.received),
                int(e.accepted),
                int(e.stored),
                int(e.exact_duplicate),
                int(e.linked_near_duplicate),
                e.canonical_representative_id,
                int(e.quarantined),
                int(e.rejected),
                int(e.failed),
                int(e.indexed),
                int(e.retrievable),
                int(e.admitted_for_generation),
                e.usage_tier,
                e.quality_tier,
                e.updated_at.isoformat(),
                e.model_dump_json(),
            )
            for e in entries
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO ingestion_ledger(
                    run_id, source_id, paper_id, split_set, input_type, content_version_hash,
                    received, accepted, stored, exact_duplicate, linked_near_duplicate,
                    canonical_representative_id, quarantined, rejected, failed, indexed,
                    retrievable, admitted_for_generation, usage_tier, quality_tier, updated_at, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, source_id) DO UPDATE SET
                    paper_id=excluded.paper_id, split_set=excluded.split_set, input_type=excluded.input_type,
                    content_version_hash=excluded.content_version_hash, received=excluded.received,
                    accepted=excluded.accepted, stored=excluded.stored, exact_duplicate=excluded.exact_duplicate,
                    linked_near_duplicate=excluded.linked_near_duplicate,
                    canonical_representative_id=excluded.canonical_representative_id,
                    quarantined=excluded.quarantined, rejected=excluded.rejected, failed=excluded.failed,
                    indexed=excluded.indexed, retrievable=excluded.retrievable,
                    admitted_for_generation=excluded.admitted_for_generation,
                    usage_tier=excluded.usage_tier, quality_tier=excluded.quality_tier,
                    updated_at=excluded.updated_at, payload_json=excluded.payload_json
                """,
                rows,
            )
            conn.commit()
        return len(rows)

    def upsert_relationships(self, edges: Sequence[RelationshipEdge]) -> int:
        if not edges:
            return 0
        rows = [
            (
                e.edge_id,
                e.source_id,
                e.target_id,
                e.relationship_type.value,
                e.status,
                e.confidence,
                e.match_method,
                e.algo_version,
                int(e.reversible),
                e.model_dump_json(),
            )
            for e in edges
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO question_relationships(
                    edge_id, source_id, target_id, relationship_type, status, confidence,
                    match_method, algo_version, reversible, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(edge_id) DO UPDATE SET
                    status=excluded.status, confidence=excluded.confidence,
                    match_method=excluded.match_method, algo_version=excluded.algo_version,
                    payload_json=excluded.payload_json
                """,
                rows,
            )
            conn.commit()
        return len(rows)

    def get_relationships(self, source_id: str | None = None, *, active_only: bool = True) -> list[RelationshipEdge]:
        clauses: list[str] = []
        params: list[Any] = []
        if active_only:
            clauses.append("revoked = 0")
        if source_id:
            clauses.append("(source_id = ? OR target_id = ?)")
            params.extend([source_id, source_id])
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(f"SELECT payload_json FROM question_relationships{where}", params).fetchall()
        return [RelationshipEdge.model_validate_json(r["payload_json"]) for r in rows]

    def revoke_relationship_edge(self, edge_id: str, reason: str = "manual_audit_revocation") -> bool:
        """Non-destructively revoke an erroneous relationship link while retaining both questions."""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE question_relationships SET revoked = 1, revoked_reason = ? WHERE edge_id = ?",
                (reason, edge_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def restore_relationship_edge(self, edge_id: str) -> bool:
        """Restore a previously revoked relationship edge."""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE question_relationships SET revoked = 0, revoked_reason = NULL WHERE edge_id = ?",
                (edge_id,),
            )
            conn.commit()
            return cur.rowcount > 0

    def upsert_formula_records(self, records: Sequence[FormulaEvidenceRecord]) -> int:
        if not records:
            return 0
        rows = [
            (
                r.formula_id,
                r.record_id,
                r.split_set.value,
                int(r.semantic_parse_ok),
                r.diagnostic_category,
                r.source_fidelity_status,
                r.model_dump_json(),
            )
            for r in records
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO formula_evidence_records(
                    formula_id, record_id, split_set, semantic_parse_ok,
                    diagnostic_category, source_fidelity_status, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(formula_id) DO UPDATE SET
                    semantic_parse_ok=excluded.semantic_parse_ok,
                    diagnostic_category=excluded.diagnostic_category,
                    source_fidelity_status=excluded.source_fidelity_status,
                    payload_json=excluded.payload_json
                """,
                rows,
            )
            conn.commit()
        return len(rows)

    def upsert_error_attributions(self, rows_in: Sequence[Any]) -> int:
        if not rows_in:
            return 0
        rows = [
            (
                r.formula_id,
                r.record_id,
                r.split_set.value,
                r.primary_category.value,
                r.responsible_engine.value,
                int(r.severity),
                r.model_dump_json(),
            )
            for r in rows_in
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO formula_error_attributions(
                    formula_id, record_id, split_set, primary_category,
                    responsible_engine, severity, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(formula_id) DO UPDATE SET
                    primary_category=excluded.primary_category,
                    responsible_engine=excluded.responsible_engine,
                    severity=excluded.severity,
                    payload_json=excluded.payload_json
                """,
                rows,
            )
            conn.commit()
        return len(rows)

    def reconcile_run(self, run_id: str, *, tenant_id: str = "shared_vcaa") -> ReconciliationReport:
        """Independently verify persisted SQLite rows, FTS index, provenance, and RAG gate consistency."""
        with self._connect() as conn:
            agg = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(received) AS rec_cnt,
                    SUM(accepted) AS acc_cnt,
                    SUM(stored) AS str_cnt,
                    SUM(exact_duplicate) AS exact_cnt,
                    SUM(linked_near_duplicate) AS near_cnt,
                    SUM(quarantined) AS quar_cnt,
                    SUM(rejected) AS rej_cnt,
                    SUM(failed) AS fail_cnt,
                    SUM(indexed) AS idx_cnt,
                    SUM(retrievable) AS ret_cnt,
                    SUM(admitted_for_generation) AS rag_cnt,
                    SUM(CASE WHEN usage_tier = 'archive_only' THEN 1 ELSE 0 END) AS arch_cnt
                FROM ingestion_ledger WHERE run_id = ?
                """,
                (run_id,),
            ).fetchone()
            db_q = int(conn.execute("SELECT COUNT(*) FROM questions WHERE tenant_id IN (?, 'shared_vcaa')", (tenant_id,)).fetchone()[0])
            db_vce = int(conn.execute("SELECT COUNT(*) FROM questions WHERE input_type = 'vce' AND tenant_id IN (?, 'shared_vcaa')", (tenant_id,)).fetchone()[0])
            db_arch = int(conn.execute("SELECT COUNT(*) FROM questions WHERE input_type != 'vce' OR usage_tier = 'archive_only'").fetchone()[0])
            db_fts = int(conn.execute("SELECT COUNT(*) FROM questions_fts").fetchone()[0])
            db_fts_val = int(conn.execute("SELECT COUNT(*) FROM questions_fts_val").fetchone()[0])
            db_rel = int(conn.execute("SELECT COUNT(*) FROM question_relationships WHERE revoked = 0").fetchone()[0])
            db_rag = int(conn.execute("SELECT COUNT(*) FROM questions WHERE admitted_for_generation = 1").fetchone()[0])
            db_prov = int(conn.execute("SELECT COUNT(*) FROM questions WHERE source_id != '' AND source_id IS NOT NULL").fetchone()[0])
            bad_rag = int(
                conn.execute(
                    "SELECT COUNT(*) FROM questions WHERE admitted_for_generation = 1 AND (input_type != 'vce' OR split_set NOT IN ('dev', 'production') OR quality_tier = 'raw_parsed')"
                ).fetchone()[0]
            )
            bad_fts = int(
                conn.execute(
                    "SELECT COUNT(*) FROM questions_fts f JOIN questions q ON q.source_id = f.source_id WHERE q.input_type != 'vce' OR q.retrievable = 0 OR q.quality_tier = 'rejected' OR q.split_set NOT IN ('dev', 'production')"
                ).fetchone()[0]
            )
            bad_fts_val = int(
                conn.execute(
                    "SELECT COUNT(*) FROM questions_fts_val f JOIN questions q ON q.source_id = f.source_id WHERE q.split_set != 'val' OR q.input_type != 'vce' OR q.retrievable = 0"
                ).fetchone()[0]
            )

        rec_c = int(agg["rec_cnt"] or 0)
        acc_c = int(agg["acc_cnt"] or 0)
        str_c = int(agg["str_cnt"] or 0)
        idx_c = int(agg["idx_cnt"] or 0)
        ret_c = int(agg["ret_cnt"] or 0)
        rag_c = int(agg["rag_cnt"] or 0)
        disc: list[str] = []
        if acc_c != rec_c or str_c != rec_c:
            disc.append(f"ledger_loss: received={rec_c} accepted={acc_c} stored={str_c}")
        if db_q < str_c:
            disc.append(f"db_missing_rows: db_questions={db_q} < ledger_stored={str_c}")
        if bad_rag > 0:
            disc.append(f"illegal_rag_admission_rows={bad_rag}")
        if bad_fts > 0 or bad_fts_val > 0:
            disc.append(f"illegal_fts_rows: dev={bad_fts} val={bad_fts_val}")
        return ReconciliationReport(
            run_id=run_id,
            received_count=rec_c,
            accepted_count=acc_c,
            stored_count=str_c,
            exact_duplicate_linked_count=int(agg["exact_cnt"] or 0),
            near_duplicate_linked_count=int(agg["near_cnt"] or 0),
            quarantined_count=int(agg["quar_cnt"] or 0),
            rejected_count=int(agg["rej_cnt"] or 0),
            failed_count=int(agg["fail_cnt"] or 0),
            indexed_count=idx_c,
            retrievable_count=ret_c,
            admitted_for_generation_count=rag_c,
            archive_only_count=int(agg["arch_cnt"] or 0),
            db_questions_count=db_q,
            db_vce_count=db_vce,
            db_archive_count=db_arch,
            db_fts_indexed_count=db_fts + db_fts_val,
            db_relationship_edges_count=db_rel,
            db_admitted_generation_count=db_rag,
            db_provenance_intact_count=db_prov,
            conservation_verified=not disc,
            discrepancies=disc,
        )

    def append_audit_log(
        self,
        *,
        actor_id: str,
        tenant_id: str,
        action: str,
        resource_id: str,
        details: dict[str, Any] | None = None,
    ) -> AuditLogEntry:
        ts = datetime.now(UTC).isoformat()
        details_json = json.dumps(details or {}, sort_keys=True, ensure_ascii=False)
        with self._connect() as conn:
            last = conn.execute("SELECT entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
            prev_hash = last["entry_hash"] if last else "GENESIS"
            payload = f"{ts}|{actor_id}|{tenant_id}|{action}|{resource_id}|{details_json}|{prev_hash}"
            entry_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            cur = conn.execute(
                """
                INSERT INTO audit_log(timestamp, actor_id, tenant_id, action, resource_id, details_json, prev_hash, entry_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts, actor_id, tenant_id, action, resource_id, details_json, prev_hash, entry_hash),
            )
            conn.commit()
            seq = int(cur.lastrowid or 0)
        return AuditLogEntry(
            seq=seq,
            timestamp=datetime.fromisoformat(ts),
            actor_id=actor_id,
            tenant_id=tenant_id,
            action=action,
            resource_id=resource_id,
            details=details or {},
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )

    def verify_audit_chain(self) -> tuple[bool, int]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM audit_log ORDER BY seq ASC").fetchall()
        expected_prev = "GENESIS"
        for r in rows:
            if r["prev_hash"] != expected_prev:
                return False, int(r["seq"])
            payload = f"{r['timestamp']}|{r['actor_id']}|{r['tenant_id']}|{r['action']}|{r['resource_id']}|{r['details_json']}|{r['prev_hash']}"
            actual_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            if r["entry_hash"] != actual_hash:
                return False, int(r["seq"])
            expected_prev = actual_hash
        return True, len(rows)

    def export_audit_checkpoint(self, anchor_path: str, *, hmac_key: str) -> dict[str, Any]:
        """Export HMAC-signed Merkle checkpoint outside SQLite to detect full-DB rewrites."""
        ok, _ = self.verify_audit_chain()
        if not ok:
            raise ValueError("Cannot export checkpoint from corrupted internal audit chain")
        with self._connect() as conn:
            rows = conn.execute("SELECT seq, entry_hash FROM audit_log ORDER BY seq ASC").fetchall()
        hashes = [str(r["entry_hash"]) for r in rows]
        max_seq = int(rows[-1]["seq"]) if rows else 0
        tip_hash = hashes[-1] if hashes else "GENESIS"
        merkle_root = compute_audit_merkle_root(hashes)
        created_at = datetime.now(UTC).isoformat()
        body = {
            "max_seq": max_seq,
            "count": len(hashes),
            "tip_hash": tip_hash,
            "merkle_root": merkle_root,
            "created_at": created_at,
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
        sig = hmac.new(hmac_key.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()
        record = {**body, "hmac_sha256": sig}
        parent = os.path.dirname(os.path.abspath(anchor_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(anchor_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def verify_audit_against_checkpoint(self, anchor_path: str, *, hmac_key: str) -> tuple[bool, str]:
        """Verify SQLite audit_log integrity against external HMAC-signed Merkle checkpoints."""
        ok_chain, bad_or_cnt = self.verify_audit_chain()
        if not ok_chain:
            return False, f"internal_chain_corrupted_at_seq_{bad_or_cnt}"
        if not os.path.exists(anchor_path):
            return False, "missing_external_checkpoint_file"
        with open(anchor_path, encoding="utf-8") as fh:
            lines = [ln.strip() for ln in fh if ln.strip()]
        if not lines:
            return False, "empty_external_checkpoint_file"

        checkpoints: list[dict[str, Any]] = []
        for idx, ln in enumerate(lines, 1):
            rec = json.loads(ln)
            sig = str(rec.get("hmac_sha256", ""))
            body = {k: rec[k] for k in ("max_seq", "count", "tip_hash", "merkle_root", "created_at")}
            canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
            expected_sig = hmac.new(hmac_key.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expected_sig):
                return False, f"checkpoint_{idx}_hmac_invalid"
            checkpoints.append(body)

        latest = checkpoints[-1]
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT seq, entry_hash FROM audit_log WHERE seq <= ? ORDER BY seq ASC",
                (int(latest["max_seq"]),),
            ).fetchall()
        hashes = [str(r["entry_hash"]) for r in rows]
        if len(hashes) != int(latest["count"]):
            return False, f"audit_truncation_or_gap: expected {latest['count']}, found {len(hashes)}"
        actual_tip = hashes[-1] if hashes else "GENESIS"
        if actual_tip != latest["tip_hash"]:
            return False, "audit_tip_hash_mismatch_against_checkpoint"
        if compute_audit_merkle_root(hashes) != latest["merkle_root"]:
            return False, "audit_merkle_root_mismatch_against_checkpoint"
        return True, f"verified_{len(checkpoints)}_checkpoints_up_to_seq_{latest['max_seq']}"

    def export_dev_snapshot_manifest(self, *, tenant_id: str = "shared_vcaa") -> dict[str, Any]:
        """Freeze deterministic DEV-only snapshot digest immune to subsequent production/val inserts."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT source_id, content_hash, usage_tier, admitted_for_generation
                FROM questions
                WHERE split_set = 'dev' AND tenant_id = ?
                ORDER BY source_id ASC
                """,
                (tenant_id,),
            ).fetchall()
        pairs = [(str(r["source_id"]), str(r["content_hash"] or "")) for r in rows]
        tier_counts: dict[str, int] = {}
        for r in rows:
            t = str(r["usage_tier"])
            tier_counts[t] = tier_counts.get(t, 0) + 1
        digest = hashlib.sha256(
            json.dumps(pairs, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return {
            "split": DatasetSplit.DEV.value,
            "tenant_id": tenant_id,
            "dev_count": len(rows),
            "dev_manifest_sha256": digest,
            "usage_tier_counts": tier_counts,
            "admitted_for_generation_count": sum(int(r["admitted_for_generation"]) for r in rows),
        }


def compute_audit_merkle_root(hashes: list[str]) -> str:
    """Compute SHA-256 binary Merkle root over audit log entry hashes."""
    if not hashes:
        return hashlib.sha256(b"EMPTY_AUDIT_LOG").hexdigest()
    level = list(hashes)
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        next_level: list[str] = []
        for i in range(0, len(level), 2):
            combined = f"{level[i]}:{level[i + 1]}".encode()
            next_level.append(hashlib.sha256(combined).hexdigest())
        level = next_level
    return level[0]

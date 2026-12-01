"""SQLite WAL repository with tenant isolation, split-leakage guard, FTS5, and tamper-evident audit log."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from mie.data.migration import MigrationRunner, SchemaMigration
from mie.data.schemas import (
    SEALED_SPLITS,
    AuditLogEntry,
    CanonicalPaper,
    CanonicalQuestion,
    DatasetLeakageError,
    DatasetSplit,
    QualityTier,
    QuestionType,
    Subject,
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
]


class SQLiteQuestionRepository:
    """Thread-safe SQLite WAL repository enforcing tenant isolation and blind-test sealing."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        MigrationRunner(db_path, CORE_MIGRATIONS).apply_all()
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    @staticmethod
    def _fts_fields(q: CanonicalQuestion) -> tuple[str, str, str, str, str]:
        stem_body = " ".join([q.stem, *(p.text for p in q.parts), *q.options])
        tags = " ".join(op for rec in q.math_expressions for op in rec.operator_signature)
        return q.source_id, q.topic, stem_body, q.skill, tags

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
            )
            for q in questions
        ]
        fts_rows = [self._fts_fields(q) for q in questions]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO questions(
                    source_id, paper_id, subject, unit, topic, question_type, marks, difficulty,
                    split_set, quality_tier, verification_status, tenant_id, content_hash, updated_at, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    paper_id=excluded.paper_id, subject=excluded.subject, unit=excluded.unit,
                    topic=excluded.topic, question_type=excluded.question_type, marks=excluded.marks,
                    difficulty=excluded.difficulty, split_set=excluded.split_set,
                    quality_tier=excluded.quality_tier, verification_status=excluded.verification_status,
                    tenant_id=excluded.tenant_id, content_hash=excluded.content_hash,
                    updated_at=excluded.updated_at, payload_json=excluded.payload_json
                """,
                q_rows,
            )
            # Lookup rowids in O(log N) via PRIMARY KEY index on source_id so FTS5 delete is O(log N), not O(N^2)!
            placeholders = ",".join("?" for _ in questions)
            rowid_map = {
                r[0]: r[1]
                for r in conn.execute(
                    f"SELECT source_id, rowid FROM questions WHERE source_id IN ({placeholders})",
                    [q.source_id for q in questions],
                ).fetchall()
            }
            del_rowids = [(rowid_map[q.source_id],) for q in questions if q.source_id in rowid_map]
            if del_rowids:
                conn.executemany("DELETE FROM questions_fts WHERE rowid = ?", del_rowids)
            conn.executemany(
                "INSERT INTO questions_fts(rowid, source_id, topic, stem_body, skill, math_tags) VALUES (?, ?, ?, ?, ?, ?)",
                [(rowid_map[sid], sid, t, sb, sk, mt) for sid, t, sb, sk, mt in fts_rows],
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
        batch_size: int = 5000,
    ) -> Iterator[list[CanonicalQuestion]]:
        """Keyset-paginated O(N) iteration over non-sealed questions ordered by SQLite rowid."""
        sealed_vals = tuple(s.value for s in SEALED_SPLITS)
        clauses = [
            "rowid > ?",
            f"split_set NOT IN ({','.join('?' for _ in sealed_vals)})",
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
                    [last_rowid, *sealed_vals, *tenant_params, batch_size],
                ).fetchall()
                if not rows:
                    break
                yield [CanonicalQuestion.model_validate_json(r["payload_json"]) for r in rows]
                if len(rows) < batch_size:
                    break
                last_rowid = int(rows[-1]["rowid"])

    def fts_search(
        self,
        fts_query: str,
        *,
        tenant_id: str = "shared_vcaa",
        subject: Subject | None = None,
        topic: str | None = None,
        limit: int = 50,
    ) -> list[tuple[str, float, CanonicalQuestion]]:
        if not fts_query.strip():
            return []
        sealed_vals = tuple(s.value for s in SEALED_SPLITS)
        clauses = [f"q.split_set NOT IN ({','.join('?' for _ in sealed_vals)})"]
        filter_params: list[Any] = [*sealed_vals]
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
        sql = f"""
        WITH top_fts AS (
            SELECT rowid, bm25(questions_fts, 3.0, 1.0, 1.5, 2.0) AS rank_score
            FROM questions_fts
            WHERE questions_fts MATCH ?
            ORDER BY rank_score ASC
            LIMIT ?
        )
        SELECT q.source_id, top_fts.rank_score, q.payload_json
        FROM top_fts
        JOIN questions q ON q.rowid = top_fts.rowid
        WHERE {' AND '.join(clauses)}
        ORDER BY top_fts.rank_score ASC
        LIMIT ?
        """
        params: list[Any] = [fts_query, candidate_limit, *filter_params, limit]
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            (r["source_id"], float(-r["rank_score"]), CanonicalQuestion.model_validate_json(r["payload_json"]))
            for r in rows
        ]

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

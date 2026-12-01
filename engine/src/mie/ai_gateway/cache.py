"""Persistent multi-factor request fingerprint cache & offline API replay archive."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from mie.data.schemas import StrictModel

_SECRET_PATTERNS = re.compile(r"(AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z]{20,}|Bearer\s+[0-9A-Za-z\.\-_]+)")


def _scrub(text: str) -> str:
    return _SECRET_PATTERNS.sub("[REDACTED_SECRET]", text)


class CachePolicy(StrEnum):
    REUSABLE = "reusable"
    FRESH_ORIGINAL_BYPASS = "fresh_original_bypass"


class RequestFingerprint(StrictModel):
    model_id: str
    model_version: str = "default"
    reasoning_config: dict[str, Any] = Field(default_factory=dict)
    prompt_spec_hash: str
    syllabus_version: str = "vcaa-2023-2027"
    rule_versions: list[str] = Field(default_factory=list)
    reference_ids: list[str] = Field(default_factory=list)
    output_schema_version: str = "v3"
    dataset_fingerprint: str = "dev_val_only"

    def digest(self) -> str:
        payload = self.model_dump(mode="json")
        payload["rule_versions"] = sorted(payload["rule_versions"])
        payload["reference_ids"] = sorted(payload["reference_ids"])
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class PersistentRequestCache:
    """SQLite WAL-backed request cache with secret redaction and replay archive."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._lock = threading.RLock()
        self.hits = 0
        self.misses = 0
        self.bypass_count = 0
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS response_cache (
                    cache_key TEXT PRIMARY KEY,
                    model_id TEXT NOT NULL,
                    fingerprint_json TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    hit_count INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_output_archive (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    cache_key TEXT NOT NULL,
                    policy TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    fingerprint_json TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def get(
        self,
        fp: RequestFingerprint,
        *,
        policy: CachePolicy = CachePolicy.REUSABLE,
    ) -> dict[str, Any] | None:
        if policy == CachePolicy.FRESH_ORIGINAL_BYPASS:
            with self._lock:
                self.bypass_count += 1
                self.misses += 1
            return None

        ckey = fp.digest()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM response_cache WHERE cache_key = ?",
                (ckey,),
            ).fetchone()
            if not row:
                self.misses += 1
                return None
            conn.execute(
                "UPDATE response_cache SET hit_count = hit_count + 1 WHERE cache_key = ?",
                (ckey,),
            )
            conn.commit()
            self.hits += 1
            return dict(json.loads(row["response_json"]))

    def put(
        self,
        fp: RequestFingerprint,
        response_payload: dict[str, Any],
        *,
        policy: CachePolicy = CachePolicy.REUSABLE,
    ) -> str:
        ckey = fp.digest()
        fp_json = _scrub(fp.model_dump_json())
        resp_json = _scrub(json.dumps(response_payload, sort_keys=True, ensure_ascii=False))
        now_iso = datetime.now(UTC).isoformat()

        with self._lock, self._connect() as conn:
            if policy == CachePolicy.REUSABLE:
                conn.execute(
                    """
                    INSERT INTO response_cache(cache_key, model_id, fingerprint_json, response_json, hit_count, created_at)
                    VALUES (?, ?, ?, ?, 0, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET response_json=excluded.response_json
                    """,
                    (ckey, fp.model_id, fp_json, resp_json, now_iso),
                )
            conn.execute(
                """
                INSERT INTO api_output_archive(cache_key, policy, model_id, fingerprint_json, response_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ckey, policy.value, fp.model_id, fp_json, resp_json, now_iso),
            )
            conn.commit()
        return ckey

    def export_offline_replay(self, *, limit: int = 1000) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT seq, cache_key, policy, model_id, fingerprint_json, response_json, created_at "
                "FROM api_output_archive ORDER BY seq ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "seq": int(r["seq"]),
                "cache_key": r["cache_key"],
                "policy": r["policy"],
                "model_id": r["model_id"],
                "fingerprint": json.loads(r["fingerprint_json"]),
                "response": json.loads(r["response_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def stats(self) -> dict[str, int]:
        with self._connect() as conn:
            c_cnt = int(conn.execute("SELECT COUNT(*) FROM response_cache").fetchone()[0])
            a_cnt = int(conn.execute("SELECT COUNT(*) FROM api_output_archive").fetchone()[0])
        return {
            "hits": self.hits,
            "misses": self.misses,
            "bypasses": self.bypass_count,
            "cached_entries": c_cnt,
            "archived_outputs": a_cnt,
        }

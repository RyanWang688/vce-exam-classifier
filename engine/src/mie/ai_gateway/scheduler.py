"""Local-First Quota-Aware Scheduler, Reservation Ledger, Pause Control, and Recoverable Queue."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from enum import IntEnum
from typing import Any

from pydantic import Field

from mie.ai_gateway.models import ProviderKind
from mie.data.schemas import StrictModel


class TaskPriority(IntEnum):
    P0_CRITICAL = 0
    P1_BENCHMARK = 1
    P2_REMEDIATION = 2
    P3_LOCAL_ONLY = 3


class LocalFirstViolationError(PermissionError):
    """Raised when a P3 local-only task attempts to consume external LLM quota."""


class QuotaExhaustedError(RuntimeError):
    """Raised when configurable daily request/token/concurrency quota is exhausted."""


class QuotaPausedError(RuntimeError):
    """Raised when a model is temporarily paused due to upstream 429 Retry-After."""


class QuotaPolicy(StrictModel):
    project_id: str
    model_id: str
    daily_request_limit: int = Field(..., ge=1)
    daily_token_limit: int = Field(..., ge=1)
    max_concurrency: int = Field(default=2, ge=1, le=64)
    reserve_ratio_p0: float = Field(default=0.20, ge=0.0, le=0.80)
    daily_budget_usd: float = Field(default=0.0, ge=0.0)


class QuotaReservation(StrictModel):
    reservation_id: str
    project_id: str
    model_id: str
    priority: TaskPriority
    estimated_tokens: int
    day_utc: str
    status: str = "reserved"


class QuotaAwareScheduler:
    """SQLite WAL-backed, race-free quota scheduler with zero hardcoded provider limits."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0, isolation_level=None)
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
                CREATE TABLE IF NOT EXISTS quota_policies (
                    project_id TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    daily_request_limit INTEGER NOT NULL,
                    daily_token_limit INTEGER NOT NULL,
                    max_concurrency INTEGER NOT NULL,
                    reserve_ratio_p0 REAL NOT NULL,
                    daily_budget_usd REAL NOT NULL,
                    PRIMARY KEY (project_id, model_id)
                );

                CREATE TABLE IF NOT EXISTS quota_reservations (
                    reservation_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    day_utc TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    estimated_tokens INTEGER NOT NULL,
                    actual_tokens INTEGER DEFAULT 0,
                    cost_usd REAL DEFAULT 0.0,
                    dedupe_key TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_res_lookup
                    ON quota_reservations(project_id, model_id, day_utc, status);

                CREATE TABLE IF NOT EXISTS model_pause_windows (
                    model_id TEXT PRIMARY KEY,
                    paused_until TEXT NOT NULL,
                    reason TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS task_queue (
                    task_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    estimated_value REAL NOT NULL,
                    dedupe_key TEXT,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_tq_ready
                    ON task_queue(project_id, status, priority, estimated_value DESC, created_at ASC);
                """
            )

    @staticmethod
    def enforce_local_first(priority: TaskPriority, provider_kind: ProviderKind) -> None:
        if priority == TaskPriority.P3_LOCAL_ONLY and provider_kind not in (
            ProviderKind.MOCK,
            ProviderKind.OLLAMA_LOCAL,
        ):
            raise LocalFirstViolationError(
                f"P3_LOCAL_ONLY tasks cannot call external API provider '{provider_kind.value}'"
            )

    def configure_policy(self, policy: QuotaPolicy) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO quota_policies(
                    project_id, model_id, daily_request_limit, daily_token_limit,
                    max_concurrency, reserve_ratio_p0, daily_budget_usd
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, model_id) DO UPDATE SET
                    daily_request_limit=excluded.daily_request_limit,
                    daily_token_limit=excluded.daily_token_limit,
                    max_concurrency=excluded.max_concurrency,
                    reserve_ratio_p0=excluded.reserve_ratio_p0,
                    daily_budget_usd=excluded.daily_budget_usd
                """,
                (
                    policy.project_id,
                    policy.model_id,
                    policy.daily_request_limit,
                    policy.daily_token_limit,
                    policy.max_concurrency,
                    policy.reserve_ratio_p0,
                    policy.daily_budget_usd,
                ),
            )
            conn.commit()

    def record_rate_limit_pause(
        self, model_id: str, *, retry_after_sec: float, reason: str = "429_rate_limit", now: datetime | None = None
    ) -> str:
        ts = (now or datetime.now(UTC)) + timedelta(seconds=max(0.0, retry_after_sec))
        until_iso = ts.isoformat()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO model_pause_windows(model_id, paused_until, reason)
                VALUES (?, ?, ?)
                ON CONFLICT(model_id) DO UPDATE SET paused_until=excluded.paused_until, reason=excluded.reason
                """,
                (model_id, until_iso, reason),
            )
            conn.commit()
        return until_iso

    def reserve_quota(
        self,
        *,
        project_id: str,
        model_id: str,
        priority: TaskPriority = TaskPriority.P1_BENCHMARK,
        estimated_tokens: int = 1024,
        dedupe_key: str | None = None,
        now: datetime | None = None,
    ) -> QuotaReservation:
        cur_dt = now or datetime.now(UTC)
        day_utc = cur_dt.strftime("%Y-%m-%d")

        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                pause = conn.execute(
                    "SELECT paused_until, reason FROM model_pause_windows WHERE model_id = ?",
                    (model_id,),
                ).fetchone()
                if pause and datetime.fromisoformat(pause["paused_until"]) > cur_dt:
                    raise QuotaPausedError(
                        f"Model '{model_id}' paused until {pause['paused_until']} ({pause['reason']})"
                    )

                pol = conn.execute(
                    "SELECT * FROM quota_policies WHERE project_id = ? AND model_id = ?",
                    (project_id, model_id),
                ).fetchone()
                if pol is None:
                    raise KeyError(f"No QuotaPolicy configured for project={project_id}, model={model_id}")

                if dedupe_key:
                    existing = conn.execute(
                        "SELECT reservation_id FROM quota_reservations WHERE project_id=? AND dedupe_key=? AND status='reserved'",
                        (project_id, dedupe_key),
                    ).fetchone()
                    if existing:
                        raise QuotaExhaustedError(f"Duplicate in-flight reservation for dedupe_key={dedupe_key}")

                agg = conn.execute(
                    """
                    SELECT
                        SUM(CASE WHEN status IN ('reserved', 'committed') THEN 1 ELSE 0 END) AS req_used,
                        SUM(CASE WHEN status = 'reserved' THEN 1 ELSE 0 END) AS in_flight,
                        SUM(CASE WHEN status = 'committed' THEN actual_tokens WHEN status = 'reserved' THEN estimated_tokens ELSE 0 END) AS tok_used,
                        SUM(CASE WHEN status = 'committed' THEN cost_usd ELSE 0.0 END) AS usd_used
                    FROM quota_reservations
                    WHERE project_id = ? AND model_id = ? AND day_utc = ?
                    """,
                    (project_id, model_id, day_utc),
                ).fetchone()

                req_used = int(agg["req_used"] or 0)
                in_flight = int(agg["in_flight"] or 0)
                tok_used = int(agg["tok_used"] or 0)
                usd_used = float(agg["usd_used"] or 0.0)

                if in_flight >= int(pol["max_concurrency"]):
                    raise QuotaExhaustedError(
                        f"Max concurrency reached ({in_flight}/{pol['max_concurrency']}) for {model_id}"
                    )

                reserve_ratio = float(pol["reserve_ratio_p0"])
                eff_req_cap = (
                    int(pol["daily_request_limit"])
                    if priority == TaskPriority.P0_CRITICAL
                    else max(0, int(pol["daily_request_limit"] * (1.0 - reserve_ratio)))
                )
                eff_tok_cap = (
                    int(pol["daily_token_limit"])
                    if priority == TaskPriority.P0_CRITICAL
                    else max(0, int(pol["daily_token_limit"] * (1.0 - reserve_ratio)))
                )

                if req_used + 1 > eff_req_cap:
                    raise QuotaExhaustedError(
                        f"Daily request cap reached ({req_used}/{eff_req_cap}) for {model_id} (priority={priority.name})"
                    )
                if tok_used + estimated_tokens > eff_tok_cap:
                    raise QuotaExhaustedError(
                        f"Daily token cap reached ({tok_used}+{estimated_tokens}>{eff_tok_cap}) for {model_id}"
                    )
                if float(pol["daily_budget_usd"]) > 0.0 and usd_used >= float(pol["daily_budget_usd"]):
                    raise QuotaExhaustedError(f"Daily USD cap exceeded (${usd_used:.4f}) for {model_id}")

                res_id = f"qres-{uuid.uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO quota_reservations(
                        reservation_id, project_id, model_id, day_utc, priority,
                        estimated_tokens, dedupe_key, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'reserved', ?)
                    """,
                    (res_id, project_id, model_id, day_utc, int(priority), estimated_tokens, dedupe_key, cur_dt.isoformat()),
                )
                conn.commit()
                return QuotaReservation(
                    reservation_id=res_id,
                    project_id=project_id,
                    model_id=model_id,
                    priority=priority,
                    estimated_tokens=estimated_tokens,
                    day_utc=day_utc,
                )
            except Exception:
                conn.rollback()
                raise

    def commit_usage(self, reservation_id: str, *, actual_tokens: int, cost_usd: float = 0.0) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE quota_reservations SET status='committed', actual_tokens=?, cost_usd=? WHERE reservation_id=?",
                (actual_tokens, cost_usd, reservation_id),
            )
            conn.commit()

    def release_reservation(self, reservation_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE quota_reservations SET status='released' WHERE reservation_id=? AND status='reserved'",
                (reservation_id,),
            )
            conn.commit()

    def get_quota_status(self, project_id: str, model_id: str, *, now: datetime | None = None) -> dict[str, Any]:
        cur_dt = now or datetime.now(UTC)
        day_utc = cur_dt.strftime("%Y-%m-%d")
        with self._connect() as conn:
            pol = conn.execute(
                "SELECT * FROM quota_policies WHERE project_id = ? AND model_id = ?",
                (project_id, model_id),
            ).fetchone()
            if pol is None:
                raise KeyError(f"No QuotaPolicy configured for project={project_id}, model={model_id}")
            agg = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN status IN ('reserved', 'committed') THEN 1 ELSE 0 END) AS req_used,
                    SUM(CASE WHEN status = 'reserved' THEN 1 ELSE 0 END) AS in_flight,
                    SUM(CASE WHEN status = 'committed' THEN actual_tokens WHEN status = 'reserved' THEN estimated_tokens ELSE 0 END) AS tok_used,
                    SUM(CASE WHEN status = 'committed' THEN cost_usd ELSE 0.0 END) AS usd_used
                FROM quota_reservations WHERE project_id = ? AND model_id = ? AND day_utc = ?
                """,
                (project_id, model_id, day_utc),
            ).fetchone()
            pause = conn.execute("SELECT paused_until, reason FROM model_pause_windows WHERE model_id=?", (model_id,)).fetchone()
        req_lim = int(pol["daily_request_limit"])
        tok_lim = int(pol["daily_token_limit"])
        req_used = int(agg["req_used"] or 0)
        tok_used = int(agg["tok_used"] or 0)
        is_paused = bool(pause and datetime.fromisoformat(pause["paused_until"]) > cur_dt)
        return {
            "project_id": project_id,
            "model_id": model_id,
            "day_utc": day_utc,
            "requests_used": req_used,
            "requests_remaining_total": max(0, req_lim - req_used),
            "requests_remaining_non_p0": max(0, int(req_lim * (1.0 - float(pol["reserve_ratio_p0"]))) - req_used),
            "tokens_used": tok_used,
            "tokens_remaining_total": max(0, tok_lim - tok_used),
            "in_flight": int(agg["in_flight"] or 0),
            "max_concurrency": int(pol["max_concurrency"]),
            "usd_spent_today": round(float(agg["usd_used"] or 0.0), 6),
            "paused": is_paused,
            "paused_until": pause["paused_until"] if is_paused and pause else None,
        }

    def enqueue_task(
        self,
        *,
        task_id: str,
        project_id: str,
        model_id: str,
        priority: TaskPriority,
        payload: dict[str, Any],
        estimated_value: float = 1.0,
        dedupe_key: str | None = None,
    ) -> bool:
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if dedupe_key:
                dup = conn.execute(
                    "SELECT 1 FROM task_queue WHERE project_id=? AND dedupe_key=? AND status IN ('queued', 'in_progress')",
                    (project_id, dedupe_key),
                ).fetchone()
                if dup:
                    conn.rollback()
                    return False
            conn.execute(
                """
                INSERT INTO task_queue(
                    task_id, project_id, model_id, priority, estimated_value,
                    dedupe_key, payload_json, status, attempts, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', 0, ?, ?)
                ON CONFLICT(task_id) DO NOTHING
                """,
                (
                    task_id,
                    project_id,
                    model_id,
                    int(priority),
                    estimated_value,
                    dedupe_key,
                    json.dumps(payload, sort_keys=True),
                    now_iso,
                    now_iso,
                ),
            )
            conn.commit()
            return True

    def dequeue_ready_tasks(self, *, project_id: str, limit: int = 10) -> list[dict[str, Any]]:
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """
                SELECT * FROM task_queue
                WHERE project_id = ? AND status = 'queued'
                ORDER BY priority ASC, estimated_value DESC, created_at ASC
                LIMIT ?
                """,
                (project_id, limit),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                conn.execute(
                    "UPDATE task_queue SET status='in_progress', attempts=attempts+1, updated_at=? WHERE task_id=?",
                    (now_iso, r["task_id"]),
                )
                out.append(
                    {
                        "task_id": r["task_id"],
                        "project_id": r["project_id"],
                        "model_id": r["model_id"],
                        "priority": TaskPriority(int(r["priority"])),
                        "estimated_value": float(r["estimated_value"]),
                        "dedupe_key": r["dedupe_key"],
                        "payload": json.loads(r["payload_json"]),
                        "attempts": int(r["attempts"]) + 1,
                    }
                )
            conn.commit()
            return out

    def complete_queued_task(self, task_id: str, *, status: str = "completed") -> None:
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE task_queue SET status=?, updated_at=? WHERE task_id=?", (status, now_iso, task_id))
            conn.commit()

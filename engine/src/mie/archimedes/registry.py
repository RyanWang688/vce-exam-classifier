"""SQLite-Persistent, Immutable, Token-Verified Answer Registry (PROJECT ARCHIMEDES).

Guarantees:
1. Only `ObligationProof` objects with `status == 'verified'` AND a valid kernel-minted
   `proof_token` can be registered (callers cannot forge `status='verified'`).
2. Immutable per `(question_id, content_version, part_id)`:
   - Re-registering the exact same `obligation_id` is idempotent (returns stored record).
   - Attempting to overwrite with a DIFFERENT `obligation_id` / answer raises `ValueError`.
3. Durable SQLite persistence (survives restarts) with concurrency-safe `BEGIN IMMEDIATE`.
4. Student grading reads reference answer & marks STRICTLY from SQLite.
"""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from typing import Any

import sympy as sp

from mie.archimedes.kernel import ObligationProof, verify_proof_token
from mie.service.safe_cas import UnsafeExpressionError, safe_parse_sympy

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_REGISTRY_DB = Path(
    os.environ.get(
        "ARCHIMEDES_REGISTRY_DB",
        str(ROOT / "docs" / "deliverables" / "studio_exports" / "archimedes_registry.sqlite"),
    )
)


class PersistentVerifiedRegistry:
    """Durable, immutable, token-authenticated registry of verified math obligations."""

    def __init__(self, db_path: Path | str = DEFAULT_REGISTRY_DB) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS verified_obligations (
                    question_id TEXT NOT NULL,
                    content_version INTEGER NOT NULL,
                    part_id TEXT NOT NULL,
                    obligation_id TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    verified_answer_expr TEXT NOT NULL,
                    verified_marks INTEGER NOT NULL,
                    backend TEXT NOT NULL,
                    evidence_level TEXT NOT NULL,
                    proof_token TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (question_id, content_version, part_id)
                )
                """
            )

    def register_proof(self, proof: ObligationProof) -> dict[str, Any]:
        """Register a kernel-minted verified proof (idempotent on exact match, rejects overwrites)."""
        if proof.status != "verified":
            raise ValueError(f"Cannot register non-verified proof (status={proof.status}).")
        if not verify_proof_token(proof):
            raise ValueError("Invalid proof_token: proof was not minted by the Archimedes kernel.")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM verified_obligations WHERE question_id = ? AND content_version = ? AND part_id = ?",
                (proof.question_id, proof.content_version, proof.part_id),
            ).fetchone()
            if row is not None:
                if row["obligation_id"] == proof.obligation_id:
                    return dict(row)  # Idempotent safe no-op
                raise ValueError(
                    f"Immutable version violation: ({proof.question_id}, v{proof.content_version}, {proof.part_id}) "
                    "already bound to a different obligation_id. Bump content_version."
                )
            conn.execute(
                """INSERT INTO verified_obligations
                   (question_id, content_version, part_id, obligation_id, content_hash,
                    verified_answer_expr, verified_marks, backend, evidence_level, proof_token, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    proof.question_id,
                    proof.content_version,
                    proof.part_id,
                    proof.obligation_id,
                    proof.content_hash,
                    proof.verified_answer_expr,
                    proof.marks,
                    proof.backend,
                    proof.evidence_level,
                    proof.proof_token,
                    time.time(),
                ),
            )
            conn.commit()
            return dict(
                conn.execute(
                    "SELECT * FROM verified_obligations WHERE question_id = ? AND content_version = ? AND part_id = ?",
                    (proof.question_id, proof.content_version, proof.part_id),
                ).fetchone()
            )

    def lookup(self, question_id: str, content_version: int, part_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM verified_obligations WHERE question_id = ? AND content_version = ? AND part_id = ?",
                (question_id, content_version, part_id),
            ).fetchone()
            return dict(row) if row else None

    def grade_submission(
        self,
        *,
        question_id: str,
        content_version: int,
        part_id: str,
        student_expr_raw: str,
    ) -> dict[str, Any]:
        """Grade a student response strictly against the immutable SQLite record."""
        rec = self.lookup(question_id, content_version, part_id)
        if rec is None:
            return {
                "status": "requires_human_review",
                "marks_awarded": 0,
                "marks_possible": 0,
                "feedback": "No verified immutable reference registered for this version.",
            }
        try:
            stud_expr = safe_parse_sympy(student_expr_raw)
            gold_expr = safe_parse_sympy(rec["verified_answer_expr"])
            diff = sp.simplify(stud_expr - gold_expr)
            ok = diff == 0 or (not diff.free_symbols and abs(complex(diff.evalf())) < 1e-7)
        except UnsafeExpressionError as exc:
            return {
                "status": "failed",
                "marks_awarded": 0,
                "marks_possible": rec["verified_marks"],
                "obligation_id": rec["obligation_id"],
                "feedback": f"Rejected unsafe expression: {exc}",
            }
        except Exception as exc:
            return {
                "status": "requires_human_review",
                "marks_awarded": 0,
                "marks_possible": rec["verified_marks"],
                "obligation_id": rec["obligation_id"],
                "feedback": f"Automatic grading inconclusive: {exc}",
            }
        return {
            "status": "verified" if ok else "failed",
            "marks_awarded": rec["verified_marks"] if ok else 0,
            "marks_possible": rec["verified_marks"],
            "obligation_id": rec["obligation_id"],
            "feedback": "Equivalent to immutable verified reference." if ok else "Not equivalent to verified reference.",
        }

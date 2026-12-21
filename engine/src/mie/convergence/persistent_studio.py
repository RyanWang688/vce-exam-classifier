"""SQLite-Persistent Store for the Unified Three-Engine Studio (Convergence Final Integration).

Replaces in-memory dictionaries with durable, auditable persistence across:
- `studio_sessions` (lifecycle state: generated -> verification_checked -> teacher_reviewed -> published)
- `studio_questions` (versioned per-question content, obligation_id, verification status & JSON)
- `review_events` (immutable audit trail of teacher edits, approvals, rejections)
- `submissions` (student attempt grading records via Math-Verify / SymPy)
- `published_artifacts` (paths, SHA-256 hashes, ATHENA final PDF audit status)
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_STUDIO_DB = Path(
    os.environ.get(
        "STUDIO_DB_PATH",
        str(ROOT / "docs" / "deliverables" / "studio_exports" / "studio_state.sqlite"),
    )
)


class PersistentStudioStore:
    """Durable SQLite backing store for teacher-assisted exam authoring workflows."""

    def __init__(self, db_path: Path | str = DEFAULT_STUDIO_DB) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS studio_sessions (
                    session_id TEXT PRIMARY KEY,
                    track_id TEXT NOT NULL,
                    exam_name TEXT NOT NULL,
                    seed INTEGER NOT NULL,
                    lifecycle_state TEXT NOT NULL,
                    total_marks INTEGER NOT NULL,
                    expected_questions INTEGER NOT NULL,
                    reviewed INTEGER NOT NULL DEFAULT 0,
                    require_all_verified INTEGER NOT NULL DEFAULT 0,
                    approved_ids_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS studio_questions (
                    session_id TEXT NOT NULL,
                    question_id TEXT NOT NULL,
                    content_version INTEGER NOT NULL DEFAULT 1,
                    verification_status TEXT NOT NULL,
                    context TEXT NOT NULL,
                    aos TEXT NOT NULL,
                    total_marks INTEGER NOT NULL,
                    parts_json TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    PRIMARY KEY (session_id, question_id)
                );
                CREATE TABLE IF NOT EXISTS review_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS submissions (
                    submission_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    question_id TEXT NOT NULL,
                    part_id TEXT NOT NULL,
                    student_answer TEXT NOT NULL,
                    grade_status TEXT NOT NULL,
                    feedback TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS published_artifacts (
                    session_id TEXT PRIMARY KEY,
                    student_pdf_path TEXT NOT NULL,
                    teacher_pdf_path TEXT NOT NULL,
                    student_sha256 TEXT NOT NULL,
                    teacher_sha256 TEXT NOT NULL,
                    exam_status TEXT NOT NULL,
                    complete_exam INTEGER NOT NULL,
                    athena_audit_json TEXT NOT NULL,
                    published_at REAL NOT NULL
                );
                """
            )

    def create_session(
        self,
        *,
        session_id: str,
        track_id: str,
        exam_name: str,
        seed: int,
        total_marks: int,
        questions: list[dict[str, Any]],
    ) -> None:
        now = time.time()
        all_verified = all(q["verification_status"] == "verified" for q in questions)
        lifecycle = "mathematically_verified" if all_verified else "generated"
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO studio_sessions
                   (session_id, track_id, exam_name, seed, lifecycle_state, total_marks,
                    expected_questions, reviewed, require_all_verified, approved_ids_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, '[]', ?, ?)""",
                (session_id, track_id, exam_name, seed, lifecycle, total_marks, len(questions), now, now),
            )
            for q in questions:
                conn.execute(
                    """INSERT INTO studio_questions
                       (session_id, question_id, content_version, verification_status, context, aos,
                        total_marks, parts_json, evidence_json)
                       VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?)""",
                    (
                        session_id,
                        q["question_id"],
                        q["verification_status"],
                        q["context"],
                        q["aos"],
                        q["total_marks"],
                        json.dumps(q["parts"], ensure_ascii=False),
                        json.dumps(q.get("evidence", {}), ensure_ascii=False),
                    ),
                )
            conn.execute(
                "INSERT INTO review_events (session_id, actor_role, action, detail_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, "system", "generated", json.dumps({"lifecycle_state": lifecycle, "questions": len(questions)}), now),
            )

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM studio_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not row:
                return None
            out = dict(row)
            out["reviewed"] = bool(out["reviewed"])
            out["require_all_verified"] = bool(out["require_all_verified"])
            out["approved_ids"] = json.loads(out["approved_ids_json"])
            return out

    def invalidate_question_after_edit(
        self,
        *,
        session_id: str,
        question_id: str,
        new_context: str,
        actor_role: str,
    ) -> dict[str, Any] | None:
        """Any edit to a question invalidates its old proof AND clears session teacher review."""
        now = time.time()
        with self._connect() as conn:
            qrow = conn.execute(
                "SELECT content_version FROM studio_questions WHERE session_id = ? AND question_id = ?",
                (session_id, question_id),
            ).fetchone()
            if not qrow:
                return None
            new_ver = int(qrow["content_version"]) + 1
            conn.execute(
                """UPDATE studio_questions
                   SET content_version = ?, context = ?, verification_status = 'unverified', evidence_json = '{}'
                   WHERE session_id = ? AND question_id = ?""",
                (new_ver, new_context, session_id, question_id),
            )
            conn.execute(
                """UPDATE studio_sessions
                   SET lifecycle_state = 'generated', reviewed = 0, approved_ids_json = '[]', updated_at = ?
                   WHERE session_id = ?""",
                (now, session_id),
            )
            conn.execute(
                "INSERT INTO review_events (session_id, actor_role, action, detail_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, actor_role, "edited_invalidated", json.dumps({"question_id": question_id, "new_version": new_ver}), now),
            )
            return {"question_id": question_id, "content_version": new_ver, "verification_status": "unverified", "reviewed": False}

    def record_review(
        self,
        *,
        session_id: str,
        actor_role: str,
        approved_ids: list[str],
        require_all_verified: bool,
        blocked_failed_ids: list[str],
        blocked_unverified_ids: list[str],
    ) -> None:
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """UPDATE studio_sessions
                   SET lifecycle_state = 'teacher_reviewed', reviewed = 1, require_all_verified = ?,
                       approved_ids_json = ?, updated_at = ?
                   WHERE session_id = ?""",
                (int(require_all_verified), json.dumps(sorted(approved_ids)), now, session_id),
            )
            conn.execute(
                "INSERT INTO review_events (session_id, actor_role, action, detail_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    session_id,
                    actor_role,
                    "reviewed",
                    json.dumps({
                        "approved_count": len(approved_ids),
                        "blocked_failed_ids": blocked_failed_ids,
                        "blocked_unverified_ids": blocked_unverified_ids,
                    }),
                    now,
                ),
            )

    def record_publication(
        self,
        *,
        session_id: str,
        student_pdf_path: Path,
        teacher_pdf_path: Path,
        exam_status: str,
        complete_exam: bool,
        athena_audit: dict[str, Any],
        actor_role: str = "teacher",
    ) -> dict[str, str]:
        now = time.time()
        s_sha = hashlib.sha256(student_pdf_path.read_bytes()).hexdigest()
        t_sha = hashlib.sha256(teacher_pdf_path.read_bytes()).hexdigest()
        with self._connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO published_artifacts
                   (session_id, student_pdf_path, teacher_pdf_path, student_sha256, teacher_sha256,
                    exam_status, complete_exam, athena_audit_json, published_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id, str(student_pdf_path), str(teacher_pdf_path),
                    s_sha, t_sha, exam_status, int(complete_exam),
                    json.dumps(athena_audit, ensure_ascii=False), now,
                ),
            )
            conn.execute(
                "UPDATE studio_sessions SET lifecycle_state = 'published', updated_at = ? WHERE session_id = ?",
                (now, session_id),
            )
            conn.execute(
                "INSERT INTO review_events (session_id, actor_role, action, detail_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, actor_role, "published", json.dumps({"exam_status": exam_status, "student_sha256": s_sha[:16]}), now),
            )
        return {"student_sha256": s_sha, "teacher_sha256": t_sha}

    def record_submission(
        self,
        *,
        session_id: str,
        question_id: str,
        part_id: str,
        student_answer: str,
        grade_status: str,
        feedback: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO submissions
                   (session_id, question_id, part_id, student_answer, grade_status, feedback, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (session_id, question_id, part_id, student_answer, grade_status, feedback, time.time()),
            )

    def get_audit_trail(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT actor_role, action, detail_json, created_at FROM review_events WHERE session_id = ? ORDER BY event_id",
                (session_id,),
            ).fetchall()
            return [
                {
                    "actor_role": r["actor_role"],
                    "action": r["action"],
                    "detail": json.loads(r["detail_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

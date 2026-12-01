"""Versioned, conflict-checked, human-governed Persistent Memory Store."""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from mie.data.schemas import QuestionType, Subject
from mie.memory.models import (
    CompiledGenerationContext,
    FailureCaseRecord,
    GovernanceViolationError,
    MemoryRule,
    RuleConflictError,
    RulePolarity,
    RuleScope,
    RuleStatus,
    TeacherPreferenceProfile,
    TeacherRevisionRecord,
    VerifiedStructurePattern,
)

DEFAULT_SEED_RULES: list[dict] = [
    {
        "rule_id": "vcaa-global-01",
        "scope": RuleScope.GLOBAL,
        "priority": 100,
        "polarity": RulePolarity.REQUIRE,
        "conflict_key": "vcaa_study_design",
        "statement": "Align strictly with VCAA Units 3 & 4 Study Design; use Pr(X=x), E(X), and exact/specified rounding.",
    },
    {
        "rule_id": "vcaa-global-02",
        "scope": RuleScope.GLOBAL,
        "priority": 95,
        "polarity": RulePolarity.REQUIRE,
        "conflict_key": "latex_delimiters",
        "statement": "Format inline math with \\( ... \\) and display math with \\[ ... \\]; avoid raw Markdown bullets.",
    },
    {
        "rule_id": "vcaa-mc-01",
        "scope": RuleScope.QUESTION_TYPE,
        "question_type": QuestionType.MULTIPLE_CHOICE,
        "priority": 90,
        "polarity": RulePolarity.REQUIRE,
        "conflict_key": "mc_options_unique",
        "statement": "Multiple-choice items are worth 1 mark, have 4-5 distinct options, and distractors model realistic errors.",
    },
    {
        "rule_id": "vcaa-er-01",
        "scope": RuleScope.QUESTION_TYPE,
        "question_type": QuestionType.EXTENDED_RESPONSE,
        "priority": 90,
        "polarity": RulePolarity.REQUIRE,
        "conflict_key": "marks_sum_consistency",
        "statement": "Every sub-part specifies integer marks; sub-part marks must sum exactly to total question marks.",
    },
    {
        "rule_id": "vcaa-mm-01",
        "scope": RuleScope.SUBJECT,
        "subject": Subject.MATHEMATICAL_METHODS,
        "priority": 85,
        "polarity": RulePolarity.FORBID,
        "conflict_key": "mm_no_complex",
        "statement": "Do not include complex numbers, Argand diagrams, or integration by parts in Mathematical Methods.",
    },
]


class PersistentMemoryEngine:
    """SQLite-backed versioned rule store, failure memory, model telemetry, and context compiler."""

    def __init__(self, db_path: str, *, seed_defaults: bool = True) -> None:
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._ctx_cache: dict[tuple, tuple[float, CompiledGenerationContext]] = {}
        self._cache_ttl_sec = 30.0
        self._init_db()
        if seed_defaults:
            self._seed_if_empty()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS memory_rules (
                    rule_id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,
                    subject TEXT,
                    topic TEXT,
                    question_type TEXT,
                    teacher_id TEXT,
                    priority INTEGER NOT NULL,
                    polarity TEXT NOT NULL,
                    conflict_key TEXT NOT NULL,
                    statement TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    source_origin TEXT NOT NULL,
                    reviewer_id TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rule_versions (
                    rule_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    saved_at TEXT NOT NULL,
                    PRIMARY KEY (rule_id, version)
                );
                CREATE TABLE IF NOT EXISTS failure_cases (
                    case_id TEXT PRIMARY KEY,
                    subject TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    question_type TEXT NOT NULL,
                    root_cause TEXT NOT NULL,
                    fix_strategy TEXT NOT NULL,
                    verified_fixed INTEGER NOT NULL,
                    model_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_telemetry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    model_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    cost_usd REAL NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS teacher_revisions (
                    revision_id TEXT PRIMARY KEY,
                    question_source_id TEXT NOT NULL,
                    teacher_id TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS verified_structures (
                    pattern_id TEXT PRIMARY KEY,
                    subject TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    question_type TEXT NOT NULL,
                    marks INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS teacher_preferences (
                    teacher_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.commit()

    def _seed_if_empty(self) -> None:
        with self._connect() as conn:
            cnt = int(conn.execute("SELECT COUNT(*) FROM memory_rules").fetchone()[0])
        if cnt > 0:
            return
        for raw in DEFAULT_SEED_RULES:
            rule = MemoryRule(
                **raw,
                version=1,
                status=RuleStatus.ACTIVE_APPROVED,
                source_origin="seed_vcaa",
                reviewer_id="system_seed",
            )
            self._save_rule_direct(rule)

    def _save_rule_direct(self, rule: MemoryRule) -> None:
        self._ctx_cache.clear()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memory_rules(
                    rule_id, scope, subject, topic, question_type, teacher_id,
                    priority, polarity, conflict_key, statement, version, status,
                    source_origin, reviewer_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rule_id) DO UPDATE SET
                    scope=excluded.scope, subject=excluded.subject, topic=excluded.topic,
                    question_type=excluded.question_type, teacher_id=excluded.teacher_id,
                    priority=excluded.priority, polarity=excluded.polarity, conflict_key=excluded.conflict_key,
                    statement=excluded.statement, version=excluded.version, status=excluded.status,
                    source_origin=excluded.source_origin, reviewer_id=excluded.reviewer_id,
                    created_at=excluded.created_at
                """,
                (
                    rule.rule_id,
                    rule.scope.value,
                    rule.subject.value if rule.subject else None,
                    rule.topic,
                    rule.question_type.value if rule.question_type else None,
                    rule.teacher_id,
                    rule.priority,
                    rule.polarity.value,
                    rule.conflict_key,
                    rule.statement,
                    rule.version,
                    rule.status.value,
                    rule.source_origin,
                    rule.reviewer_id,
                    rule.created_at.isoformat(),
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO rule_versions(rule_id, version, payload_json, saved_at) VALUES (?, ?, ?, ?)",
                (rule.rule_id, rule.version, rule.model_dump_json(), datetime.now(UTC).isoformat()),
            )
            conn.commit()

    def _row_to_rule(self, row: sqlite3.Row) -> MemoryRule:
        return MemoryRule(
            rule_id=row["rule_id"],
            scope=RuleScope(row["scope"]),
            subject=Subject(row["subject"]) if row["subject"] else None,
            topic=row["topic"],
            question_type=QuestionType(row["question_type"]) if row["question_type"] else None,
            teacher_id=row["teacher_id"],
            priority=int(row["priority"]),
            polarity=RulePolarity(row["polarity"]),
            conflict_key=row["conflict_key"],
            statement=row["statement"],
            version=int(row["version"]),
            status=RuleStatus(row["status"]),
            source_origin=row["source_origin"],
            reviewer_id=row["reviewer_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def list_rules(self, *, status: RuleStatus | None = None) -> list[MemoryRule]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM memory_rules WHERE status = ? ORDER BY priority DESC, rule_id ASC",
                    (status.value,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM memory_rules ORDER BY priority DESC, rule_id ASC").fetchall()
        return [self._row_to_rule(r) for r in rows]

    def detect_rule_conflicts(self, candidate: MemoryRule) -> list[MemoryRule]:
        conflicts: list[MemoryRule] = []
        for active in self.list_rules(status=RuleStatus.ACTIVE_APPROVED):
            if active.rule_id == candidate.rule_id:
                continue
            if active.conflict_key != candidate.conflict_key:
                continue
            # Overlap check on subject / topic / question_type / teacher
            subj_match = active.subject is None or candidate.subject is None or active.subject == candidate.subject
            topic_match = active.topic is None or candidate.topic is None or active.topic == candidate.topic
            qt_match = active.question_type is None or candidate.question_type is None or active.question_type == candidate.question_type
            if subj_match and topic_match and qt_match and active.polarity != candidate.polarity:
                conflicts.append(active)
        return conflicts

    def propose_rule(self, rule: MemoryRule) -> MemoryRule:
        """Create or update a rule strictly in DRAFT_PROPOSED status."""
        if rule.status == RuleStatus.ACTIVE_APPROVED and not rule.reviewer_id:
            raise GovernanceViolationError("AI or unreviewed rules cannot be active without human reviewer_id")
        draft = rule.model_copy(update={"status": RuleStatus.DRAFT_PROPOSED, "reviewer_id": None})
        self._save_rule_direct(draft)
        return draft

    def approve_rule(self, rule_id: str, reviewer_id: str, *, force_override_conflicts: bool = False) -> MemoryRule:
        if not reviewer_id or reviewer_id.lower() in ("ai", "llm", "system", "auto"):
            raise GovernanceViolationError("Rule activation requires a verified human teacher/admin reviewer_id")
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM memory_rules WHERE rule_id = ?", (rule_id,)).fetchone()
        if not row:
            raise KeyError(f"Rule not found: {rule_id}")
        cur = self._row_to_rule(row)
        conflicts = self.detect_rule_conflicts(cur)
        if conflicts and not force_override_conflicts:
            raise RuleConflictError(f"Rule {rule_id} conflicts with active rules: {[c.rule_id for c in conflicts]}")
        reg_ok, reg_issues = self.run_rule_regression_gate(cur)
        if not reg_ok and not force_override_conflicts:
            raise RuleConflictError(f"Rule {rule_id} failed VCAA regression gate: {reg_issues}")
        next_ver = cur.version + (1 if cur.status == RuleStatus.ACTIVE_APPROVED else 0)
        approved = cur.model_copy(
            update={
                "status": RuleStatus.ACTIVE_APPROVED,
                "reviewer_id": reviewer_id,
                "version": next_ver,
            }
        )
        self._save_rule_direct(approved)
        return approved

    def update_rule_statement(self, rule_id: str, new_statement: str, reviewer_id: str) -> MemoryRule:
        if not reviewer_id:
            raise GovernanceViolationError("Updating an active rule requires reviewer_id")
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM memory_rules WHERE rule_id = ?", (rule_id,)).fetchone()
        if not row:
            raise KeyError(f"Rule not found: {rule_id}")
        cur = self._row_to_rule(row)
        updated = cur.model_copy(
            update={
                "statement": new_statement,
                "version": cur.version + 1,
                "status": RuleStatus.ACTIVE_APPROVED,
                "reviewer_id": reviewer_id,
            }
        )
        self._save_rule_direct(updated)
        return updated

    def rollback_rule(self, rule_id: str, target_version: int, reviewer_id: str) -> MemoryRule:
        if not reviewer_id:
            raise GovernanceViolationError("Rollback requires reviewer_id")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM rule_versions WHERE rule_id = ? AND version = ?",
                (rule_id, target_version),
            ).fetchone()
        if not row:
            raise KeyError(f"Version {target_version} not found for rule {rule_id}")
        old = MemoryRule.model_validate_json(row["payload_json"])
        max_ver_row = None
        with self._connect() as conn:
            max_ver_row = conn.execute("SELECT MAX(version) FROM rule_versions WHERE rule_id = ?", (rule_id,)).fetchone()
        new_ver = int(max_ver_row[0]) + 1 if max_ver_row and max_ver_row[0] else old.version + 1
        restored = old.model_copy(update={"version": new_ver, "reviewer_id": reviewer_id, "status": RuleStatus.ACTIVE_APPROVED})
        self._save_rule_direct(restored)
        return restored

    def record_failure_case(self, case: FailureCaseRecord) -> None:
        self._ctx_cache.clear()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO failure_cases(
                    case_id, subject, topic, question_type, root_cause, fix_strategy, verified_fixed, model_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    case.case_id,
                    case.subject.value,
                    case.topic,
                    case.question_type.value,
                    case.root_cause,
                    case.fix_strategy,
                    1 if case.verified_fixed else 0,
                    case.model_id,
                    case.created_at.isoformat(),
                ),
            )
            conn.commit()

    def propose_rule_from_feedback(
        self,
        *,
        subject: Subject,
        topic: str | None,
        question_type: QuestionType | None,
        failures: list[FailureCaseRecord],
    ) -> MemoryRule | None:
        """Synthesize a DRAFT_PROPOSED rule only when >=2 recurring failures share a root cause."""
        if len(failures) < 2:
            return None
        from collections import Counter

        top_cause, count = Counter(f.root_cause for f in failures).most_common(1)[0]
        if count < 2:
            return None
        strategy = next((f.fix_strategy for f in failures if f.root_cause == top_cause), "Avoid recurring defect")
        slug = f"auto-{subject.name.lower()[:6]}-{abs(hash(top_cause)) % 10000}"
        draft = MemoryRule(
            rule_id=slug,
            scope=RuleScope.TOPIC if topic else RuleScope.SUBJECT,
            subject=subject,
            topic=topic,
            question_type=question_type,
            priority=75,
            polarity=RulePolarity.REQUIRE,
            conflict_key=f"feedback_{abs(hash(top_cause)) % 100000}",
            statement=f"Guard against recurring defect ({top_cause}): {strategy}",
            status=RuleStatus.DRAFT_PROPOSED,
            source_origin="feedback_cluster",
            reviewer_id=None,
        )
        return self.propose_rule(draft)

    def record_model_telemetry(self, *, model_id: str, stage: str, passed: bool, latency_ms: float, cost_usd: float) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO model_telemetry(model_id, stage, passed, latency_ms, cost_usd, recorded_at) VALUES (?, ?, ?, ?, ?, ?)",
                (model_id, stage, 1 if passed else 0, latency_ms, cost_usd, datetime.now(UTC).isoformat()),
            )
            conn.commit()

    def get_model_stats(self, model_id: str) -> dict[str, float]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n, AVG(passed) AS pass_rate, AVG(latency_ms) AS avg_ms, SUM(cost_usd) AS total_cost FROM model_telemetry WHERE model_id = ?",
                (model_id,),
            ).fetchone()
        if not row or not row["n"]:
            return {"runs": 0.0, "pass_rate": 0.5, "avg_latency_ms": 0.0, "total_cost_usd": 0.0}
        return {
            "runs": float(row["n"]),
            "pass_rate": float(row["pass_rate"] or 0.0),
            "avg_latency_ms": float(row["avg_ms"] or 0.0),
            "total_cost_usd": float(row["total_cost"] or 0.0),
        }

    def compile_generation_context(
        self,
        *,
        subject: Subject,
        topic: str,
        question_type: QuestionType,
        teacher_id: str | None = None,
        max_tokens: int = 1200,
    ) -> CompiledGenerationContext:
        cache_key = (subject.value, topic, question_type.value, teacher_id, max_tokens)
        now_t = time.monotonic()
        cached = self._ctx_cache.get(cache_key)
        if cached and (now_t - cached[0]) < self._cache_ttl_sec:
            return cached[1].model_copy(update={"cache_hit": True})

        active_rules = self.list_rules(status=RuleStatus.ACTIVE_APPROVED)
        matching: list[MemoryRule] = []
        for r in active_rules:
            if r.subject and r.subject != subject:
                continue
            if r.topic and r.topic != topic:
                continue
            if r.question_type and r.question_type != question_type:
                continue
            if r.teacher_id and r.teacher_id != teacher_id:
                continue
            matching.append(r)

        char_budget = max_tokens * 4
        rule_lines: list[str] = []
        versions: list[str] = []
        used_chars = 0
        for r in matching:
            line = f"- [{r.rule_id}@v{r.version}] ({r.polarity.value.upper()}) {r.statement}"
            if used_chars + len(line) > int(char_budget * 0.75):
                break
            rule_lines.append(line)
            versions.append(f"{r.rule_id}@v{r.version}")
            used_chars += len(line)

        with self._connect() as conn:
            f_rows = conn.execute(
                "SELECT root_cause, fix_strategy FROM failure_cases WHERE subject = ? AND topic = ? ORDER BY created_at DESC LIMIT 3",
                (subject.value, topic),
            ).fetchall()
        warn_lines = [f"- Avoid: {r['root_cause']} -> {r['fix_strategy']}" for r in f_rows]

        rules_text = "\n".join(rule_lines)
        warn_text = "\n".join(warn_lines)
        ctx = CompiledGenerationContext(
            rule_versions=versions,
            rules_text=rules_text,
            failure_warnings_text=warn_text,
            token_estimate=(len(rules_text) + len(warn_text)) // 4,
            cache_hit=False,
        )
        self._ctx_cache[cache_key] = (now_t, ctx)
        return ctx

    def export_v2_specs(self) -> list[dict]:
        """Export active rules into legacy v2 specs Markdown format for index.html compatibility."""
        active = self.list_rules(status=RuleStatus.ACTIVE_APPROVED)
        md = "\n".join(f"- {r.statement}" for r in active)
        max_ver = max((r.version for r in active), default=1)
        return [{"version": max_ver, "text": f"## 通用\n{md}", "created": datetime.now(UTC).isoformat()}]

    @staticmethod
    def run_rule_regression_gate(rule: MemoryRule) -> tuple[bool, list[str]]:
        """Prevent new memory rules from weakening VCAA Study Design or verification invariants."""
        issues: list[str] = []
        low = rule.statement.lower()
        if any(kw in low for kw in ("skip verification", "disable verification", "allow unverified")):
            issues.append("Rule attempts to weaken mandatory verification gate")
        if rule.subject == Subject.MATHEMATICAL_METHODS and rule.polarity != RulePolarity.FORBID:
            if any(kw in low for kw in ("allow complex numbers", "integration by parts", "argand")):
                issues.append("Rule introduces Specialist-only constructs into Mathematical Methods")
        if "exam 1" in low and rule.polarity != RulePolarity.FORBID and "allow approximate decimals" in low:
            issues.append("Rule violates Exam 1 Technology-Free exact-value convention")
        if rule.question_type == QuestionType.MULTIPLE_CHOICE and rule.polarity != RulePolarity.FORBID:
            if "allow duplicate options" in low:
                issues.append("Rule violates MC option distinctness invariant")
        return not issues, issues

    def record_teacher_revision(self, rev: TeacherRevisionRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO teacher_revisions(
                    revision_id, question_source_id, teacher_id, subject, topic, payload_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rev.revision_id,
                    rev.question_source_id,
                    rev.teacher_id,
                    rev.subject.value,
                    rev.topic,
                    rev.model_dump_json(),
                    rev.created_at.isoformat(),
                ),
            )
            conn.commit()

    def list_teacher_revisions(self, *, subject: Subject | None = None, limit: int = 50) -> list[TeacherRevisionRecord]:
        with self._connect() as conn:
            if subject is not None:
                rows = conn.execute(
                    "SELECT payload_json FROM teacher_revisions WHERE subject = ? ORDER BY created_at DESC LIMIT ?",
                    (subject.value, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM teacher_revisions ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [TeacherRevisionRecord.model_validate_json(r["payload_json"]) for r in rows]

    def save_verified_structure(self, pat: VerifiedStructurePattern) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO verified_structures(
                    pattern_id, subject, topic, question_type, marks, payload_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(pattern_id) DO UPDATE SET
                    payload_json=excluded.payload_json
                """,
                (
                    pat.pattern_id,
                    pat.subject.value,
                    pat.topic,
                    pat.question_type.value,
                    pat.marks,
                    pat.model_dump_json(),
                    pat.created_at.isoformat(),
                ),
            )
            conn.commit()

    def list_verified_structures(self, *, subject: Subject | None = None, topic: str | None = None) -> list[VerifiedStructurePattern]:
        clauses: list[str] = []
        params: list[str] = []
        if subject is not None:
            clauses.append("subject = ?")
            params.append(subject.value)
        if topic is not None:
            clauses.append("topic = ?")
            params.append(topic)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(f"SELECT payload_json FROM verified_structures {where} ORDER BY created_at DESC", params).fetchall()
        return [VerifiedStructurePattern.model_validate_json(r["payload_json"]) for r in rows]

    def upsert_teacher_preference(self, pref: TeacherPreferenceProfile) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO teacher_preferences(teacher_id, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(teacher_id) DO UPDATE SET payload_json=excluded.payload_json, updated_at=excluded.updated_at
                """,
                (pref.teacher_id, pref.model_dump_json(), pref.updated_at.isoformat()),
            )
            conn.commit()

    def get_teacher_preference(self, teacher_id: str) -> TeacherPreferenceProfile | None:
        with self._connect() as conn:
            row = conn.execute("SELECT payload_json FROM teacher_preferences WHERE teacher_id = ?", (teacher_id,)).fetchone()
        return TeacherPreferenceProfile.model_validate_json(row["payload_json"]) if row else None

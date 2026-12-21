"""Learner store: SQLite, versioned migrations, tenant/class isolation, append-only audit chain.

Rules enforced here (not left to callers):
- every read and write names an Actor; cross-school access is refused for every role;
- a student reads only their own records, never rubric/solution/verification fields, only
  PUBLISHED assessments and only RELEASED reports;
- a teacher reads students who share one of the teacher's classes;
- submissions and audit events can never be updated or deleted (SQLite triggers); no record is
  ever deleted, only retired by a status change;
- publishing needs a teacher, a prior review, and an explicit acknowledgement of every part that
  is not machine-verified; while production is HOLD, assessments and reports reach only students
  labelled virtual;
- external AI processing and model training need the student's recorded consent and only ever
  receive a keyed pseudonym, never the name.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from . import models as M

MIGRATIONS = [
    # 1: core tables
    """
    create table schools(id text primary key, name text not null);
    create table users(id text primary key, school_id text not null references schools(id),
        role text not null check(role in ('student','teacher','school_admin','system')),
        class_ids text not null default '[]', student_id text);
    create table records(kind text not null, id text not null, school_id text not null,
        student_id text, assessment_id text, status text, body text not null,
        created_at text not null, updated_at text not null, primary key(kind, id));
    create index records_student on records(school_id, kind, student_id);
    create index records_assessment on records(kind, assessment_id);
    create table assignments(assessment_id text not null, student_id text not null, school_id text not null,
        assigned_by text not null, assigned_at text not null, due text, primary key(assessment_id, student_id));
    create table events(seq integer primary key autoincrement, at text not null, actor text not null,
        role text not null, school_id text not null, action text not null, kind text, record_id text,
        payload_sha256 text not null, prev text not null, hash text not null);
    create table secrets(name text primary key, value text not null);
    create trigger events_no_update before update on events begin select raise(abort,'audit is append-only'); end;
    create trigger events_no_delete before delete on events begin select raise(abort,'audit is append-only'); end;
    create trigger records_no_delete before delete on records begin select raise(abort,'records are retired, never deleted'); end;
    create trigger submissions_immutable before update on records when old.kind='submission'
        begin select raise(abort,'submissions are immutable'); end;
    """,
    # 2: API tokens (hashed) and background jobs
    """
    create table tokens(sha256 text primary key, user_id text not null references users(id), issued_at text not null,
        revoked integer not null default 0);
    create table jobs(id text primary key, school_id text not null, kind text not null, status text not null,
        request text not null, result text, created_by text not null, created_at text not null, updated_at text not null);
    """,
]

# Marking material, and labels that would hint at the method (topic/operator path, skills, nodes).
def answer_format(kind: str, text: str) -> str:
    """How to type the final answer so the grader can read it (shown to students; reveals nothing about the key)."""
    if kind == "multiple_choice":
        return "Choose exactly one option letter (A to E). More than one option scores zero."
    tips = ["Final answer box: the value or expression only, e.g. 't = 3', '2/5' or '(1, 4]'.",
            "Put reasons, checks and other values in your working, one step per line."]
    if re.search(r"\b(?:and|each|both)\b", text or "", re.IGNORECASE):
        tips.append("If several things are asked, give each as name = value, separated by ';'.")
    if not re.search(r"decimal place|significant figure|nearest", text or "", re.IGNORECASE):
        tips.append("Give exact values (fractions, surds, pi, e, ln) unless the part asks for decimals.")
    return " ".join(tips)


STUDENT_HIDDEN_PART_FIELDS = ("rubric", "solution", "verification", "answer_keys", "curriculum_nodes", "skills")
STUDENT_HIDDEN_QUESTION_FIELDS = ("mc_key", "mc_key_status", "distractors", "curriculum_area", "difficulty_target", "origin")
PRODUCTION = "HOLD"


class AccessDenied(PermissionError):
    pass


class Rejected(ValueError):
    pass


@dataclass(frozen=True)
class Actor:
    user_id: str
    role: str
    school_id: str
    class_ids: tuple[str, ...] = ()
    student_id: str | None = None
    extra: dict = field(default_factory=dict, compare=False)


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


BUSY_S = 30.0


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with closing(self._db()) as db:
            self._migrate(db)

    # ---- plumbing -------------------------------------------------------------------------
    def _db(self):
        # many students submit at once: a writer waits up to BUSY_S for the lock instead of sqlite's default 5 s
        db = sqlite3.connect(self.path, isolation_level=None, timeout=BUSY_S)
        db.row_factory = sqlite3.Row
        db.execute("pragma foreign_keys=on")
        db.execute("pragma journal_mode=wal")
        return db

    def _migrate(self, db):
        db.execute("create table if not exists schema_version(version integer not null)")
        row = db.execute("select max(version) v from schema_version").fetchone()
        have = row["v"] or 0
        for n, sql in enumerate(MIGRATIONS, 1):
            if n > have:
                db.executescript("begin;" + sql + f"; insert into schema_version values({n}); commit;")
        if not db.execute("select 1 from secrets where name='pseudonym'").fetchone():
            db.execute("insert into secrets values('pseudonym', ?)", (secrets.token_hex(32),))

    def schema_version(self) -> int:
        with closing(self._db()) as db:
            return db.execute("select max(version) v from schema_version").fetchone()["v"]

    def _event(self, db, actor: Actor, action: str, kind: str | None, rid: str | None, payload) -> str:
        last = db.execute("select hash from events order by seq desc limit 1").fetchone()
        prev = last["hash"] if last else "0" * 64
        at = M.now()
        psha = hashlib.sha256(_canon(payload)).hexdigest()
        h = hashlib.sha256(_canon([prev, at, actor.user_id, actor.role, actor.school_id, action, kind, rid, psha])).hexdigest()
        db.execute(
            "insert into events(at,actor,role,school_id,action,kind,record_id,payload_sha256,prev,hash) values(?,?,?,?,?,?,?,?,?,?)",
            (at, actor.user_id, actor.role, actor.school_id, action, kind, rid, psha, prev, h),
        )
        return h

    def verify_audit(self) -> int:
        """Recompute the chain; returns the number of events, raises on any break."""
        with closing(self._db()) as db:
            prev = "0" * 64
            n = 0
            for e in db.execute("select * from events order by seq"):
                h = hashlib.sha256(_canon([prev, e["at"], e["actor"], e["role"], e["school_id"], e["action"],
                                           e["kind"], e["record_id"], e["payload_sha256"]])).hexdigest()
                if e["prev"] != prev or e["hash"] != h:
                    raise Rejected(f"audit chain broken at seq {e['seq']}")
                prev = h
                n += 1
            return n

    def audit(self, actor: Actor, limit: int = 200):
        self._need(actor, "school_admin", "system")
        with closing(self._db()) as db:
            rows = db.execute("select * from events where school_id=? order by seq desc limit ?", (actor.school_id, limit))
            return [dict(r) for r in rows]

    @staticmethod
    def _need(actor: Actor, *roles):
        if actor.role not in roles:
            raise AccessDenied(f"{actor.role} cannot do this")

    @staticmethod
    def _same_school(actor: Actor, school_id: str):
        if actor.school_id != school_id:
            raise AccessDenied("cross-school access")

    def _put(self, db, actor, kind, rec, *, student_id=None, assessment_id=None, status=None, action="create"):
        body = rec.model_dump(mode="json")
        ts = M.now()
        exists = db.execute("select 1 from records where kind=? and id=?", (kind, rec.id)).fetchone()
        if exists and action == "create":
            raise Rejected(f"{kind} {rec.id} already exists")
        if exists:
            db.execute("update records set body=?, status=?, updated_at=? where kind=? and id=?",
                       (json.dumps(body, ensure_ascii=False), status, ts, kind, rec.id))
        else:
            db.execute("insert into records values(?,?,?,?,?,?,?,?,?)",
                       (kind, rec.id, body.get("school_id", actor.school_id), student_id, assessment_id, status,
                        json.dumps(body, ensure_ascii=False), ts, ts))
        self._event(db, actor, action, kind, rec.id, body)

    def _get(self, db, kind, rid):
        row = db.execute("select * from records where kind=? and id=?", (kind, rid)).fetchone()
        if not row:
            raise KeyError(f"{kind} {rid}")
        return M.ENTITIES[kind].model_validate_json(row["body"]), row

    def _tx(self):
        db = self._db()
        db.execute("begin immediate")
        return db

    def _commit(self, db):
        db.execute("commit")
        db.close()

    # ---- identity ------------------------------------------------------------------------
    def add_school(self, actor: Actor, school_id: str, name: str):
        self._need(actor, "system")
        db = self._tx()
        try:
            db.execute("insert into schools values(?,?)", (school_id, name))
            self._event(db, actor, "add_school", "school", school_id, {"name": name})
            self._commit(db)
        except BaseException:
            db.execute("rollback")
            db.close()
            raise

    def add_user(self, actor: Actor, user_id: str, school_id: str, role: str, class_ids=(), student_id=None) -> Actor:
        self._need(actor, "system", "school_admin")
        self._same_school(actor, school_id) if actor.role != "system" else None
        if role in ("school_admin", "system") and actor.role != "system":
            raise AccessDenied("only system creates admins")
        with closing(self._db()) as db:
            db.execute("begin immediate")
            db.execute("insert into users values(?,?,?,?,?)", (user_id, school_id, role, json.dumps(list(class_ids)), student_id))
            self._event(db, actor, "add_user", "user", user_id, {"role": role, "class_ids": list(class_ids)})
            db.execute("commit")
        return Actor(user_id, role, school_id, tuple(class_ids), student_id)

    def actor(self, user_id: str) -> Actor:
        with closing(self._db()) as db:
            u = db.execute("select * from users where id=?", (user_id,)).fetchone()
        if not u:
            raise AccessDenied("unknown user")
        return Actor(u["id"], u["role"], u["school_id"], tuple(json.loads(u["class_ids"])), u["student_id"])

    def issue_token(self, actor: Actor, user_id: str) -> str:
        """Bearer token for a user; only its hash is stored. System or a school admin of the same school."""
        self._need(actor, "system", "school_admin")
        target = self.actor(user_id)
        if actor.role != "system":
            self._same_school(actor, target.school_id)
        tok = secrets.token_urlsafe(32)
        with closing(self._tx()) as db:
            db.execute("insert into tokens values(?,?,?,0)", (hashlib.sha256(tok.encode()).hexdigest(), user_id, M.now()))
            self._event(db, actor, "issue_token", "user", user_id, {})
            db.execute("commit")
        return tok

    def actor_for_token(self, token: str) -> Actor:
        with closing(self._db()) as db:
            row = db.execute("select user_id from tokens where sha256=? and revoked=0",
                             (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        if not row:
            raise AccessDenied("invalid token")
        return self.actor(row["user_id"])

    # ---- jobs ----------------------------------------------------------------------------
    def add_job(self, actor: Actor, job_id: str, kind: str, request: dict):
        with closing(self._tx()) as db:
            ts = M.now()
            db.execute("insert into jobs values(?,?,?,?,?,?,?,?,?)",
                       (job_id, actor.school_id, kind, "QUEUED", json.dumps(request), None, actor.user_id, ts, ts))
            self._event(db, actor, "job_queued", kind, job_id, request)
            db.execute("commit")

    def update_job(self, job_id: str, status: str, result: dict | None = None):
        with closing(self._tx()) as db:
            db.execute("update jobs set status=?, result=?, updated_at=? where id=?",
                       (status, json.dumps(result) if result is not None else None, M.now(), job_id))
            db.execute("commit")

    def job(self, actor: Actor, job_id: str) -> dict:
        with closing(self._db()) as db:
            row = db.execute("select * from jobs where id=?", (job_id,)).fetchone()
        if not row:
            raise KeyError(job_id)
        self._same_school(actor, row["school_id"])
        if actor.role == "student":
            raise AccessDenied("jobs are staff-only")
        d = dict(row)
        d["request"] = json.loads(d["request"])
        d["result"] = json.loads(d["result"]) if d["result"] else None
        return d

    # ---- students ------------------------------------------------------------------------
    def add_student(self, actor: Actor, student: M.StudentProfile):
        self._need(actor, "school_admin", "teacher", "system")
        self._same_school(actor, student.school_id)
        if student.consent != M.Consent():
            raise Rejected("consent starts at the private default; record changes with set_consent")
        if actor.role == "teacher" and not set(student.class_ids) & set(actor.class_ids):
            raise AccessDenied("teacher can only enrol into own classes")
        with closing(self._tx()) as db:
            self._put(db, actor, "student", student, student_id=student.id)
            db.execute("commit")

    def _can_see_student(self, actor: Actor, st: M.StudentProfile):
        self._same_school(actor, st.school_id)
        if actor.role == "student":
            if actor.student_id != st.id:
                raise AccessDenied("students see only themselves")
        elif actor.role == "teacher":
            if not set(st.class_ids) & set(actor.class_ids):
                raise AccessDenied("student is not in the teacher's classes")
        elif actor.role not in ("school_admin", "system"):
            raise AccessDenied("unknown role")

    def student(self, actor: Actor, student_id: str) -> M.StudentProfile:
        with closing(self._db()) as db:
            st, _ = self._get(db, "student", student_id)
        self._can_see_student(actor, st)
        return st

    def students(self, actor: Actor):
        with closing(self._db()) as db:
            rows = db.execute("select body from records where kind='student' and school_id=?", (actor.school_id,)).fetchall()
        out = []
        for r in rows:
            st = M.StudentProfile.model_validate_json(r["body"])
            try:
                self._can_see_student(actor, st)
                out.append(st)
            except AccessDenied:
                pass
        return out

    def set_consent(self, actor: Actor, student_id: str, *, external_model_processing: bool, external_training: bool, source: str):
        self._need(actor, "teacher", "school_admin")
        if not source.strip():
            raise Rejected("consent change needs a documented source")
        with closing(self._tx()) as db:
            st, _ = self._get(db, "student", student_id)
            self._can_see_student(actor, st)
            c = M.Consent(external_model_processing=external_model_processing, external_training=external_training,
                          recorded_by=actor.user_id, recorded_at=M.now(), source=source)
            self._put(db, actor, "student", st.model_copy(update={"consent": c}), student_id=st.id, action="consent")
            db.execute("commit")

    def pseudonym(self, student_id: str) -> str:
        with closing(self._db()) as db:
            key = db.execute("select value from secrets where name='pseudonym'").fetchone()["value"]
        return "anon-" + hmac.new(bytes.fromhex(key), student_id.encode(), "sha256").hexdigest()[:20]

    def external_payload(self, actor: Actor, student_id: str, purpose: str, payload: dict) -> dict:
        """The only way learner data may leave for an external AI provider or a training set."""
        st = self.student(actor, student_id)
        if purpose == "training" and not st.consent.external_training:
            raise AccessDenied("no recorded consent for model training")
        if purpose == "processing" and not st.consent.external_model_processing:
            raise AccessDenied("no recorded consent for external processing")
        if purpose not in ("training", "processing"):
            raise Rejected("purpose must be processing or training")
        text = _canon(payload).decode()
        if st.display_name and st.display_name.lower() in text.lower():
            raise Rejected("payload contains the student's name")
        with closing(self._tx()) as db:
            self._event(db, actor, f"external_{purpose}", "student", student_id, payload)
            db.execute("commit")
        return {"subject": self.pseudonym(student_id), "purpose": purpose, "payload": payload}

    # ---- curriculum ----------------------------------------------------------------------
    def upsert_curriculum(self, actor: Actor, nodes):
        self._need(actor, "system")
        n = 0
        with closing(self._tx()) as db:
            for node in nodes:
                ex = db.execute("select body from records where kind='curriculum_node' and id=?", (node.id,)).fetchone()
                if ex and json.loads(ex["body"]) == node.model_dump(mode="json"):
                    continue
                self._put(db, actor, "curriculum_node", node, action="update" if ex else "create")
                n += 1
            db.execute("commit")
        return n

    def curriculum(self, subject: str):
        with closing(self._db()) as db:
            rows = db.execute("select body from records where kind='curriculum_node'").fetchall()
        return [n for n in (M.CurriculumNode.model_validate_json(r["body"]) for r in rows) if n.subject == subject]

    # ---- assessments ---------------------------------------------------------------------
    def add_assessment(self, actor: Actor, a: M.Assessment, questions):
        self._need(actor, "teacher", "system")
        self._same_school(actor, a.school_id)
        if a.status != "DRAFT":
            raise Rejected("assessments enter as DRAFT")
        if sum(p.marks for q in questions for p in q.parts) != a.total_marks:
            raise Rejected("question marks do not add up to total_marks")
        with closing(self._tx()) as db:
            self._put(db, actor, "assessment", a, assessment_id=a.id, status=a.status)
            for q in questions:
                if q.assessment_id != a.id:
                    raise Rejected("question belongs to another assessment")
                self._put(db, actor, "question", q, assessment_id=a.id)
            db.execute("commit")

    def _set_status(self, db, actor, a: M.Assessment, status, payload):
        new = a.model_copy(update={"status": status})
        self._put(db, actor, "assessment", new, assessment_id=a.id, status=status, action=status.lower())
        self._event(db, actor, "decision", "assessment", a.id, payload)

    def review_assessment(self, actor: Actor, assessment_id: str, notes: str):
        self._need(actor, "teacher")
        with closing(self._tx()) as db:
            a, _ = self._get(db, "assessment", assessment_id)
            self._same_school(actor, a.school_id)
            if a.status != "DRAFT":
                raise Rejected("only a DRAFT can be reviewed")
            self._set_status(db, actor, a, "REVIEWED", {"notes": notes})
            db.execute("commit")

    def publish_assessment(self, actor: Actor, assessment_id: str, acknowledged_unverified=(), reason: str = ""):
        self._need(actor, "teacher")
        with closing(self._tx()) as db:
            a, _ = self._get(db, "assessment", assessment_id)
            self._same_school(actor, a.school_id)
            if a.status != "REVIEWED":
                raise Rejected("publish needs a teacher review first")
            unverified = sorted(p.id for q in self._questions(db, assessment_id) for p in q.parts if p.verification != "verified")
            missing = sorted(set(unverified) - set(acknowledged_unverified))
            if missing:
                raise Rejected(f"teacher must acknowledge unverified parts: {missing}")
            if unverified and not reason.strip():
                raise Rejected("publishing unverified parts needs a written reason")
            self._set_status(db, actor, a, "PUBLISHED", {"acknowledged_unverified": unverified, "reason": reason})
            db.execute("commit")

    def _questions(self, db, assessment_id):
        rows = db.execute("select body from records where kind='question' and assessment_id=? order by id", (assessment_id,)).fetchall()
        return [M.Question.model_validate_json(r["body"]) for r in rows]

    def assessment(self, actor: Actor, assessment_id: str):
        """Returns (Assessment, [question dicts]) with fields filtered for the actor's role."""
        with closing(self._db()) as db:
            a, _ = self._get(db, "assessment", assessment_id)
            self._same_school(actor, a.school_id)
            qs = self._questions(db, assessment_id)
            if actor.role == "student":
                ok = db.execute("select 1 from assignments where assessment_id=? and student_id=?",
                                (assessment_id, actor.student_id)).fetchone()
                if a.status != "PUBLISHED" or not ok:
                    raise AccessDenied("not published to this student")
        out = []
        for q in qs:
            d = q.model_dump(mode="json")
            if actor.role == "student":
                for k in STUDENT_HIDDEN_QUESTION_FIELDS:
                    d.pop(k, None)
                for p in d["parts"]:
                    for k in STUDENT_HIDDEN_PART_FIELDS:
                        p.pop(k, None)
                    p["answer_format"] = answer_format(q.kind, p.get("text", ""))
            out.append(d)
        return a, out

    def questions_internal(self, assessment_id: str):
        """Full questions for engine use (grading). Never hand the result to a student-facing view."""
        with closing(self._db()) as db:
            return self._questions(db, assessment_id)

    def assessments_internal(self, school_id: str, statuses=("REVIEWED", "PUBLISHED"), kinds=None):
        """Assessments of one school (engine use: item bank, scheduling)."""
        with closing(self._db()) as db:
            rows = db.execute("select body from records where kind='assessment' and school_id=?", (school_id,)).fetchall()
        out = [M.Assessment.model_validate_json(r["body"]) for r in rows]
        return [a for a in out if a.status in statuses and (kinds is None or a.kind in kinds)]

    # ---- schedules -----------------------------------------------------------------------
    def add_schedule(self, actor: Actor, entries):
        self._need(actor, "teacher")
        with closing(self._tx()) as db:
            for e in entries:
                self._same_school(actor, e.school_id)
                if e.teacher_id != actor.user_id:
                    raise AccessDenied("teachers schedule only for themselves")
                for sid in e.student_ids:
                    st, _ = self._get(db, "student", sid)
                    self._can_see_student(actor, st)
                self._put(db, actor, "schedule", e, status=e.status)
            db.execute("commit")

    def schedules(self, actor: Actor, status: str | None = None):
        with closing(self._db()) as db:
            rows = db.execute("select body from records where kind='schedule' and school_id=? order by id", (actor.school_id,)).fetchall()
        out = [M.ScheduleEntry.model_validate_json(r["body"]) for r in rows]
        if actor.role == "teacher":
            out = [e for e in out if e.teacher_id == actor.user_id]
        elif actor.role not in ("system", "school_admin"):
            raise AccessDenied("schedules are staff-only")
        return [e for e in out if status is None or e.status == status]

    def update_schedule(self, actor: Actor, entry):
        self._need(actor, "system", "teacher")
        with closing(self._tx()) as db:
            old, _ = self._get(db, "schedule", entry.id)
            self._same_school(actor, old.school_id)
            self._put(db, actor, "schedule", entry, status=entry.status, action="update")
            db.execute("commit")

    def submission_internal(self, submission_id: str) -> M.StudentSubmission:
        """For the grading engine only."""
        with closing(self._db()) as db:
            sub, _ = self._get(db, "submission", submission_id)
        return sub

    def assign(self, actor: Actor, assessment_id: str, student_ids, due: str | None = None):
        self._need(actor, "teacher")
        with closing(self._tx()) as db:
            a, _ = self._get(db, "assessment", assessment_id)
            self._same_school(actor, a.school_id)
            if a.status != "PUBLISHED":
                raise Rejected("only PUBLISHED assessments can be assigned")
            for sid in student_ids:
                st, _ = self._get(db, "student", sid)
                self._can_see_student(actor, st)
                if PRODUCTION == "HOLD" and st.labels.get("kind") != "virtual":
                    raise Rejected("production HOLD: only virtual students can be assigned")
                db.execute("insert or ignore into assignments values(?,?,?,?,?,?)",
                           (assessment_id, sid, a.school_id, actor.user_id, M.now(), due))
                self._event(db, actor, "assign", "assessment", assessment_id, {"student": sid, "due": due})
            db.execute("commit")

    def assignments(self, actor: Actor, student_id: str):
        self.student(actor, student_id)
        with closing(self._db()) as db:
            return [dict(r) for r in db.execute("select * from assignments where student_id=? order by assigned_at", (student_id,))]

    # ---- submissions and evidence --------------------------------------------------------
    def submit(self, actor: Actor, sub: M.StudentSubmission):
        st = self.student(actor, sub.student_id)
        if actor.role == "student" and actor.student_id != sub.student_id:
            raise AccessDenied("students submit only for themselves")
        if actor.role == "teacher" and sub.channel != "upload":
            raise AccessDenied("a teacher submits only scanned paper work (channel upload) for a student they teach")
        if actor.role not in ("student", "system", "teacher"):
            raise AccessDenied("only the student, the virtual-student system actor, or a teacher with paper scans submits")
        if actor.role == "system" and st.labels.get("kind") != "virtual":
            raise AccessDenied("system actor submits only for virtual students")
        with closing(self._tx()) as db:
            if not db.execute("select 1 from assignments where assessment_id=? and student_id=?",
                              (sub.assessment_id, sub.student_id)).fetchone():
                raise Rejected("assessment not assigned to this student")
            parts = {p.id for q in self._questions(db, sub.assessment_id) for p in q.parts}
            bad = [r.part_id for r in sub.responses if r.part_id not in parts]
            if bad:
                raise Rejected(f"unknown parts {bad}")
            if sub.supersedes:
                prev, _ = self._get(db, "submission", sub.supersedes)
                if prev.student_id != sub.student_id or prev.assessment_id != sub.assessment_id:
                    raise Rejected("supersedes another student's or assessment's submission")
            self._put(db, actor, "submission", sub, student_id=sub.student_id, assessment_id=sub.assessment_id)
            db.execute("commit")

    # ---- handwritten uploads ---------------------------------------------------------------
    def blob_dir(self) -> Path:
        d = Path(self.path).with_suffix(".blobs")
        d.mkdir(exist_ok=True)
        return d

    def put_blob(self, data: bytes) -> str:
        sha = hashlib.sha256(data).hexdigest()
        f = self.blob_dir() / sha
        if not f.exists():
            f.write_bytes(data)
        return sha

    def blob(self, actor: Actor, upload_id: str, page: int) -> tuple[bytes, str]:
        up = self.upload(actor, upload_id)
        pg = next((p for p in up.pages if p["page"] == page), None)
        if pg is None:
            raise KeyError(f"page {page}")
        return (self.blob_dir() / pg["sha256"]).read_bytes(), pg["media_type"]

    def add_upload(self, actor: Actor, up: M.HandwrittenUpload):
        st = self.student(actor, up.student_id)
        if actor.role == "student" and actor.student_id != up.student_id:
            raise AccessDenied("students upload only their own work")
        if actor.role == "system" and st.labels.get("kind") != "virtual":
            raise AccessDenied("system actor uploads only for virtual students")
        if actor.role not in ("student", "teacher", "system"):
            raise AccessDenied("uploads come from the student, their teacher or the virtual-student system")
        with closing(self._tx()) as db:
            if not db.execute("select 1 from assignments where assessment_id=? and student_id=?",
                              (up.assessment_id, up.student_id)).fetchone():
                raise Rejected("assessment not assigned to this student")
            self._put(db, actor, "upload", up, student_id=up.student_id, assessment_id=up.assessment_id, status=up.status)
            db.execute("commit")

    def update_upload(self, actor: Actor, up: M.HandwrittenUpload, note: str = ""):
        """Engine (system) or teacher updates; the previous transcription is kept in history."""
        self._need(actor, "system", "teacher")
        with closing(self._tx()) as db:
            old, row = self._get(db, "upload", up.id)
            st, _ = self._get(db, "student", row["student_id"])
            self._can_see_student(actor, st)
            if old.transcription and [t.model_dump() for t in old.transcription] != [t.model_dump() for t in up.transcription]:
                up = up.model_copy(update={"history": (*old.history, {"at": M.now(), "by": actor.user_id, "role": actor.role,
                                                                     "note": note, "transcription": [t.model_dump(mode="json") for t in old.transcription]})})
            self._put(db, actor, "upload", up, student_id=row["student_id"], status=up.status, action="update")
            db.execute("commit")
        return up

    def upload(self, actor: Actor, upload_id: str) -> M.HandwrittenUpload:
        with closing(self._db()) as db:
            up, row = self._get(db, "upload", upload_id)
            st, _ = self._get(db, "student", row["student_id"])
        self._same_school(actor, up.school_id)
        self._can_see_student(actor, st)
        if actor.role == "student" and actor.student_id != up.student_id:
            raise AccessDenied("not your upload")
        return up

    def add_records(self, actor: Actor, kind: str, recs):
        """Marking evidence, diagnoses, mastery estimates, interventions, reports (engine or teacher)."""
        self._need(actor, "system", "teacher")
        with closing(self._tx()) as db:
            for r in recs:
                self._same_school(actor, r.school_id)
                sid = getattr(r, "student_id", None)
                if sid is None:
                    sub, _ = self._get(db, "submission", r.submission_id)
                    sid = sub.student_id
                st, _ = self._get(db, "student", sid)
                self._can_see_student(actor, st)
                status = getattr(r, "status", None)
                self._put(db, actor, kind, r, student_id=sid, status=status)
            db.execute("commit")

    def records(self, actor: Actor, kind: str, student_id: str):
        st = self.student(actor, student_id)
        with closing(self._db()) as db:
            rows = db.execute("select body from records where kind=? and student_id=? and school_id=? order by created_at, id",
                              (kind, student_id, st.school_id)).fetchall()
        out = [M.ENTITIES[kind].model_validate_json(r["body"]) for r in rows]
        if actor.role == "student":
            if kind == "report":
                out = [r for r in out if r.status == "RELEASED"]
            elif kind in ("intervention",):
                out = [r for r in out if r.status in ("TEACHER_APPROVED", "ACTIVE", "DONE")]
            elif kind == "mastery":
                raise AccessDenied("students see mastery through teacher-released reports")
            elif kind in ("marking_evidence", "error_diagnosis"):
                out = [r for r in out if r.status != "PROVISIONAL" and r.status != "REJECTED"]
        return out

    def teacher_decide(self, actor: Actor, kind: str, record_id: str, status: str, note: str = "", update: dict | None = None):
        """Teacher confirms / overrides marking or diagnosis, approves interventions and reports."""
        self._need(actor, "teacher")
        allowed = {
            "marking_evidence": {"TEACHER_CONFIRMED", "TEACHER_OVERRIDDEN"},
            "error_diagnosis": {"TEACHER_CONFIRMED", "REJECTED"},
            "intervention": {"TEACHER_APPROVED", "ACTIVE", "DONE", "CANCELLED"},
            "report": {"TEACHER_APPROVED", "RELEASED"},
        }
        if status not in allowed.get(kind, ()):
            raise Rejected(f"{kind} cannot move to {status}")
        with closing(self._tx()) as db:
            rec, row = self._get(db, kind, record_id)
            st, _ = self._get(db, "student", row["student_id"])
            self._can_see_student(actor, st)
            if kind == "report" and status == "RELEASED":
                if rec.status != "TEACHER_APPROVED":
                    raise Rejected("a report is approved before release")
                if PRODUCTION == "HOLD" and st.labels.get("kind") != "virtual":
                    raise Rejected("production HOLD: reports are released only to virtual students")
            if kind == "marking_evidence" and status == "TEACHER_OVERRIDDEN":
                if not update or "awarded" not in update:
                    raise Rejected("override needs the awarded mark")
                if not 0 <= update["awarded"] <= rec.available:
                    raise Rejected("awarded mark out of range")
            new = rec.model_copy(update={"status": status, **(update or {})})
            self._put(db, actor, kind, new, student_id=row["student_id"], status=status, action="decide")
            self._event(db, actor, "decision_note", kind, record_id, {"status": status, "note": note})
            db.execute("commit")
        return new

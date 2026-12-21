"""Local review adapter to the existing Studio. No production transition in this release."""

import json
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from contextlib import closing

from audit import inspect
from engines import HERE, HOME, LIVE, LOCK, UNIFIED, canonical, digest, require
from exchange import migrate
from pipeline import code_id, open_batch, stage

sys.path.insert(0, str(HERE.parent / "tools"))
from http.server import ThreadingHTTPServer

from studio import Studio

AREA = HOME / ("studio-unified" if UNIFIED else "studio-qualified" if LIVE else "studio")
STATE = (
    "DRAFT",
    "GENERATED",
    "STRUCTURE_VALIDATED",
    "MATH_VERIFIED",
    "PARTIALLY_VERIFIED",
    "REQUIRES_HUMAN_REVIEW",
    "TEACHER_APPROVED",
    "PUBLISHED",
    "REJECTED",
    "SUPERSEDED",
)


class Store:
    def __init__(self, path):
        self.path = path
        path.mkdir(parents=True, exist_ok=True)
        with closing(self.db()) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, actor TEXT, request TEXT, status TEXT, attempt INTEGER, folder TEXT, report TEXT, error TEXT);
            CREATE TABLE IF NOT EXISTS reviews(id TEXT, actor TEXT, binding TEXT, decision TEXT, note TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS item_reviews(job TEXT,actor TEXT,binding TEXT,slot TEXT,fingerprint TEXT,decision TEXT,note TEXT,at REAL);
            CREATE TABLE IF NOT EXISTS submissions(actor TEXT,job TEXT,binding TEXT,slot TEXT,result TEXT,at REAL);
            CREATE TABLE IF NOT EXISTS accounts(token TEXT PRIMARY KEY,role TEXT,actor TEXT);
            """)

    def db(self):
        db = sqlite3.connect(self.path / "studio.db", timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    def account(self, actor, role):
        require(role in ("teacher", "student"), "role")
        token = secrets.token_urlsafe(32)
        with closing(self.db()) as db:
            db.execute(
                "insert into accounts values(?,?,?)", (digest(token), role, actor)
            )
        return token

    def call(self, token, op, args):
        with closing(self.db()) as db:
            user = db.execute(
                "select * from accounts where token=?", (digest(token),)
            ).fetchone()
            if not user:
                raise PermissionError
            actor = user["actor"]
            if user["role"] == "student":
                if op == "assignments":
                    return {"assignments": [], "hold": True}
                raise PermissionError
            if op == "list":
                return [
                    dict(x)
                    for x in db.execute(
                        "select id,status,attempt,error,request from jobs where actor=? order by rowid desc limit 30",
                        (actor,),
                    )
                ]
            if LIVE and op == "generate":
                from workbench import submit

                return submit(db, actor, args)
            if op == "generate":
                require(
                    set(args) == {"seed", "domain", "variant"}
                    and args["domain"] in ("rates", "proportions")
                    and all(
                        type(args[k]) is int and 0 <= args[k] <= 9999
                        for k in ("seed", "variant")
                    ),
                    "request",
                )
                uid = digest([LOCK, code_id(), actor, args])
                db.execute(
                    "insert or ignore into jobs values(?,?,?,'DRAFT',0,null,null,null)",
                    (uid, actor, canonical(args).decode()),
                )
                return {"id": uid}
            uid = args["id"]
            row = db.execute(
                "select * from jobs where actor=? and id=?", (actor, uid)
            ).fetchone()
            if not row:
                raise PermissionError
            if op == "retry" and row["status"] == "FAILED":
                db.execute(
                    "update jobs set status='DRAFT',error=null where id=? and status='FAILED'",
                    (uid,),
                )
                return {"id": uid}
            if op in ("approve", "publish", "assign"):
                raise PermissionError
            require(
                row["status"] in ("REQUIRES_HUMAN_REVIEW", "REJECTED"), "unavailable"
            )
            root = self.path / row["folder"] / "paper"
            edition, review = inspect(root, row["report"])
            if LIVE and op in ("bundle", "replace", "item_review", "grade"):
                from workbench import action

                return action(db, row, actor, op, args, root, edition, review)
            if op == "detail":
                return {
                    "binding": review["binding"],
                    "state": row["status"],
                    "questions": [
                        v["id"] for v in edition["questions"] + edition["mc"]
                    ],
                    "qualified": review.get("qualification"),
                    "item_history": [
                        dict(x)
                        for x in db.execute(
                            "select * from item_reviews where job=? and actor=? and binding=?",
                            (uid, actor, review["binding"]),
                        )
                    ],
                    "source": edition["knowledge"]["topics"],
                    "verified": review["verified_marks"],
                    "secondary": review.get("secondary", {}).get("verified_marks"),
                    "conformance": review.get("conformance"),
                    "written": sum(
                        p["marks"]
                        for p in review.get("written", [])
                        if p["status"] == "SUBCLAIMS_CHECKED"
                    ),
                    "parts": review["parts"],
                    "claims": sum(
                        q["status"] == "verified"
                        for q in review.get("archimedes", {}).get("proofs", [])
                    ),
                    "history": [
                        dict(x)
                        for x in db.execute("select * from reviews where id=?", (uid,))
                    ],
                }
            if op == "artifact":
                name = args["name"]
                require(name in edition["publications"], "publication")
                raw = (root / (name + ".pdf")).read_bytes()
                require(digest(raw) == edition["publications"][name]["pdf"], "stale")
                return raw
            if op == "exchange":
                require(args["paper"] in (1, 2), "paper")
                return migrate(edition, review, args["paper"]).model_dump()
            if op == "review":
                require(
                    set(args) == {"id", "binding", "decision", "note"}
                    and args["binding"] == review["binding"]
                    and args["decision"] in ("COMMENT", "REJECTED")
                    and type(args["note"]) is str
                    and 0 < len(args["note"].strip()) <= 800,
                    "review",
                )
                db.execute("begin immediate")
                db.execute(
                    "insert into reviews values(?,?,?,?,?,?)",
                    (
                        uid,
                        actor,
                        args["binding"],
                        args["decision"],
                        args["note"],
                        time.time(),
                    ),
                )
                if args["decision"] == "REJECTED":
                    db.execute("update jobs set status='REJECTED' where id=?", (uid,))
                db.commit()
                return {"recorded": True}
            raise PermissionError

    def recover(self):
        with closing(self.db()) as db:
            db.execute(
                "update jobs set status='FAILED',error='Interrupted. Retry as a distinct attempt.' where status='RUNNING'"
            )

    def work(self, once=False):
        while True:
            with closing(self.db()) as db:
                row = db.execute(
                    "select * from jobs where status='DRAFT' order by rowid limit 1"
                ).fetchone()
                if row:
                    uid = row["id"]
                    folder = uuid.uuid4().hex
                    if not db.execute(
                        "update jobs set status='RUNNING',attempt=attempt+1, folder=? where id=? and status='DRAFT'",
                        (folder, uid),
                    ).rowcount:
                        continue
                    try:
                        root = self.path / folder
                        info = open_batch(root, integrated=True, studio=True)
                        args = json.loads(row["request"])
                        if LIVE:
                            from workbench import request_options, seal

                            args = request_options(info, args)
                        result = stage(root / "paper", info, **args)
                        if LIVE:
                            seal(root / "paper", result["report"], info, db)
                        db.execute(
                            "update jobs set status='REQUIRES_HUMAN_REVIEW',report=? where id=?",
                            (result["report"], uid),
                        )
                    except (
                        ValueError,
                        RuntimeError,
                        KeyError,
                        TypeError,
                        ArithmeticError,
                        IndexError,
                        OSError,
                        AssertionError,
                        ImportError,
                        subprocess.SubprocessError,
                    ) as exc:
                        db.execute(
                            "update jobs set status='FAILED',error=? where id=?",
                            (type(exc).__name__, uid),
                        )
            if once:
                return
            time.sleep(0.5)


class ReviewStudio(Studio):
    def host(self):
        return "127.0.0.1:" + str(self.server.server_port)

    def do_GET(self):
        if (
            self.path not in ("/", "/methods", "/olympus")
            or self.headers.get("Host") != self.host()
        ):
            return self.send_error(404)
        if self.path == "/olympus":
            return self.reply(
                200, "text/html; charset=utf-8", (HERE / "review.html").read_bytes()
            )
        return super().do_GET()

    def do_POST(self):
        if (
            self.path != "/api/olympus/v2"
            or self.headers.get("Host") != self.host()
            or self.headers.get("Origin") != "http://" + self.host()
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            require(0 < size <= 8192, "size")
            data = json.loads(self.rfile.read(size))
            token = self.headers.get("Authorization", "")
            if not token.startswith("Bearer "):
                raise PermissionError
            result = self.server.store.call(token[7:], data["action"], data["args"])
            if isinstance(result, bytes):
                return self.reply(200, "application/pdf", result)
            return self.reply(200, "application/json", canonical(result))
        except PermissionError:
            return self.send_error(403)
        except (
            KeyError,
            TypeError,
            ValueError,
            OSError,
            sqlite3.Error,
            RecursionError,
            subprocess.SubprocessError,
        ):
            return self.send_error(422)


if __name__ == "__main__":
    store = Store(AREA)
    if len(sys.argv) > 1:
        print(store.account(sys.argv[2], sys.argv[1]))
    else:
        with ThreadingHTTPServer(("127.0.0.1", 8771), ReviewStudio) as server:
            server.store = store
            store.recover()
            threading.Thread(target=store.work, daemon=True).start()
            print("http://127.0.0.1:8771/olympus", flush=True)
            server.serve_forever()

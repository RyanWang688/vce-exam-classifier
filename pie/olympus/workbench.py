"""Teacher-only version actions. No student route or publication transition."""

import json
import re
import time

from audit import inspect, read
from bundle import build
from engines import HOME, LOCK, QUAL, canonical, digest, prepare, require, service
from pipeline import code_id
from press import put

TARGET = {"standard": None, "foundation": 0.61, "stretch": 0.36}
FOCUS = ("mixed", "sin", "cos", "power")


def submit(db, actor, args):
    require(
        set(args) == {"seed", "domain", "variant", "focus", "difficulty"}
        and args["focus"] in FOCUS
        and args["difficulty"] in TARGET
        and args["domain"] in ("rates", "proportions")
        and all(
            type(args[k]) is int and 0 <= args[k] <= 9999 for k in ("seed", "variant")
        ),
        "teacher request",
    )
    return enqueue(db, actor, args)


def enqueue(db, actor, args):
    uid = digest([LOCK, QUAL, code_id(), actor, args])
    db.execute(
        "insert or ignore into jobs values(?,?,?,'DRAFT',0,null,null,null)",
        (uid, actor, canonical(args).decode()),
    )
    return {"id": uid}


def request_options(meta, request):
    args = request.copy()
    target = TARGET[args.pop("difficulty")]
    meta["source"]["focus"] = args.pop("focus")
    if target is not None:
        meta["source"]["target"] = target
    if "parent" in args:
        meta["source"]["parent"] = args.pop("parent")
        if "replace" in args:
            meta["source"]["replace"] = args.pop("replace")
    return args


def seal(root, report_sha, meta, db):
    exam = build(root, report_sha, meta)
    data = read(root, "edition")
    if "parent" in data["knowledge"]:
        parent = data["knowledge"]["parent"]
        row = db.execute(
            "select folder,report from jobs where id=?", (parent["job"],)
        ).fetchone()
        prior, _ = inspect(root.parents[1] / row["folder"] / "paper", row["report"])
        require(digest(prior) == parent["binding"], "stale parent")
        changes = [
            new["id"]
            for old, new in zip(
                prior["questions"] + prior["mc"],
                data["questions"] + data["mc"],
                strict=True,
            )
            if old != new
        ]
        require(changes == [parent["slot"]], "unrelated changes or no-op")
    put(root / "bundle.json", exam.model_dump(mode="json"))
    return exam


def action(db, row, actor, op, args, root, edition, review):
    require(args["binding"] == review["binding"], "expired version")
    meta = read(root.parent, "inputs")
    exam = build(root, row["report"], meta)
    require(read(root, "bundle") == exam.model_dump(mode="json"), "bundle changed")
    if op == "bundle":
        return exam.model_dump(mode="json")
    slot = args["slot"]
    item = next(
        (i for i in edition["questions"] + edition["mc"] if i["id"] == slot), None
    )
    require(
        item is not None and row["status"] == "REQUIRES_HUMAN_REVIEW",
        "question unavailable",
    )
    if op == "replace":
        spec = json.loads(row["request"])
        require(
            "parent" not in spec
            and type(args["nonce"]) is int
            and 1 <= args["nonce"] <= 9999,
            "revision request",
        )
        spec["parent"] = {"job": row["id"], "binding": review["binding"], "slot": slot}
        if slot == "B4":
            spec["variant"] = args["nonce"]
        else:
            require(slot.startswith("A"), "unsupported revision")
            family = item["family"]
            if family.startswith("compose-"):
                family = "composition" if family.endswith("evaluate") else "slope"
            spec["replace"] = {"slot": slot, "nonce": args["nonce"], "family": family}
        return enqueue(db, actor, spec)
    if op == "item_review":
        require(
            args["decision"] in ("ACCEPT", "REVISE", "COMMENT")
            and isinstance(args["note"], str)
            and 0 < len(args["note"].strip()) <= 800,
            "item review",
        )
        db.execute(
            "insert into item_reviews values(?,?,?,?,?,?,?,?)",
            (
                row["id"],
                actor,
                review["binding"],
                slot,
                digest(item),
                args["decision"],
                args["note"],
                time.time(),
            ),
        )
        return {"recorded": True, "release": "HOLD"}
    if op == "grade":
        require(
            slot.startswith("A")
            and isinstance(args["value"], str)
            and re.fullmatch(r"[ABCDE]", args["value"]),
            "MC letter",
        )
        proof = next(
            x for x in review["archimedes"]["proofs"] if x["question_id"] == slot
        )
        require(proof["status"] == "verified", "untrusted answer")
        registry = review["archimedes"]["registry"]
        require(
            re.fullmatch("review-[0-9a-f]{32}.sqlite", registry)
            and (HOME / registry).is_file(),
            "registry",
        )
        prepare(QUAL["nexus"])
        response = item["choices"]["ABCDE".index(args["value"])]
        require(re.fullmatch(r"-?\d+(?:/\d+)?", response), "non-rational")
        grade = service(
            "grade",
            {
                "registry": registry,
                "submission": {
                    "question_id": slot,
                    "part_id": "a",
                    "content_version": 1,
                    "student_expr_raw": response,
                },
            },
        )
        require(
            grade.get("obligation_id") == proof["obligation_id"]
            and grade["marks_possible"] == 1
            and (grade["marks_awarded"] == 1) == (args["value"] == item["key"]),
            "grade binding",
        )
        result = {
            "binding": review["binding"],
            "slot": slot,
            "status": grade["status"],
            "credit": grade["marks_awarded"],
            "release": "HOLD",
        }
        db.execute(
            "insert into submissions values(?,?,?,?,?,?)",
            (
                actor,
                row["id"],
                review["binding"],
                slot,
                canonical(result).decode(),
                time.time(),
            ),
        )
        return result
    raise PermissionError


def intake(name):
    """Admit immutable internal runs to the local teacher queue, never to assignments."""
    import uuid
    from contextlib import closing

    from adapter import AREA, Store
    from engines import LIVE

    require(LIVE and re.fullmatch("[A-Za-z0-9_-]+", name), "run")
    batch = HOME / name
    meta = read(batch, "inputs")
    dbs = Store(AREA)
    installed = []
    with closing(dbs.db()) as db:
        for row in read(batch, "summary"):
            if row["arm"] != "C" or row.get("failed"):
                continue
            require(
                row["seed"] in QUAL["seeds"]
                and row["folder"] == str(row["seed"] + 10000 * row["attempt"]),
                "cohort identity",
            )
            root = batch / "C" / row["folder"]
            bundle = build(root, row["report"], meta)
            require(row["binding"] == bundle.edition, "cohort version")
            job = digest(["local", bundle.manifest])
            installed.append(job)
            if db.execute("select 1 from jobs where id=?", (job,)).fetchone():
                continue
            folder = uuid.uuid4().hex
            dest = AREA / folder / "paper"
            dest.mkdir(parents=True)
            put(dest.parent / "inputs.json", meta)
            for f in root.iterdir():
                if (
                    f.suffix in (".typ", ".pdf", ".json", ".jsonl")
                    and not f.is_symlink()
                ):
                    put(dest / f.name, f.read_bytes())
            seal(dest, row["report"], meta, db)
            edition = read(dest, "edition")
            request = {
                "seed": edition["seed"],
                "domain": edition["domain"],
                "variant": edition["variant"],
                "focus": "mixed",
                "difficulty": "standard",
            }
            db.execute(
                "insert into jobs values(?,?,?,'REQUIRES_HUMAN_REVIEW',1,?,?,null)",
                (job, "local", canonical(request).decode(), folder, row["report"]),
            )
    return installed


if __name__ == "__main__":
    import sys

    print(len(intake(sys.argv[1])))

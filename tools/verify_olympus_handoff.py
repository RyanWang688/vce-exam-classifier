"""Read-only transfer check for the frozen Methods Q1 package. Never run in a solver."""

import argparse
import hashlib
import io
import json
import platform
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "pie/olympus"
BASE = "b583aa62281159f53a6d14ed0853789689ec9e4b"
FREEZE = "c8452f2c23a9aae9dbc049a54842eddf0058a90a"
TEACHER = "6795ccf41d09a6a557d35d912f636258e66f251879017a86981fb48b2d18fc5d"
STUDENT = "1556e7cf60bed2359dac390cabf21aed9bec64edc7f0d23980e5455f0a40476d"
EDITION = "bee5b4aeb01a636579e7b19fb4807887b71e3fdf4f2a7d756ad80ac6cb622ba5"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def prerequisites(lock):
    author = json.loads((SOURCE / "acceptance.json").read_bytes())["ATHENA"]
    for ref in [
        BASE,
        FREEZE,
        author,
        *(lock[k] for k in ("baseline", "titan", "code", "nexus")),
    ]:
        git("cat-file", "-e", ref + "^{commit}")
    check(
        git("rev-parse", lock["nexus"] + ":engine/uv.lock") == lock["uv_blob"],
        "NEXUS lock",
    )
    check(not git("diff", "--name-only", BASE, "--", "pie"), "PIE differs from handoff")
    check(
        not git("ls-files", "--others", "--exclude-standard", "pie"),
        "untracked PIE files",
    )
    check(platform.python_version() == lock["python"], "Python version")
    pins = (SOURCE / "qualification-requirements.txt").read_text().splitlines()
    for pin in pins:
        name, expected = pin.split("==")
        check(version(name) == expected, pin)
    print(f"Git objects and {len(pins)} package versions match")


def verify(path, lock):
    data = path.read_bytes()
    check(sha(data) == TEACHER, "teacher archive mismatch")
    with ZipFile(io.BytesIO(data)) as z:
        items = json.loads(z.read("sha256.json"))
        check(sorted(z.namelist()) == sorted([*items, "sha256.json"]), "membership")
        for name, digest in items.items():
            check(sha(z.read(name)) == digest, name)
        check(json.loads(z.read("versions.json"))["checkout"] == FREEZE, "run commit")
        check(json.loads(z.read("5549/bundle.json"))["edition"] == EDITION, "edition")
        student = z.read("Independent.zip")
        check(sha(student) == STUDENT, "student archive")
        with ZipFile(io.BytesIO(student)) as s:
            names = [
                "exam1-student.pdf",
                "exam2-student.pdf",
                "reference.pdf",
                "response.pdf",
            ]
            check(sorted(s.namelist()) == names, "student membership")
            for name in names:
                check(
                    s.read(name)
                    == z.read("5549/" + name)
                    == z.read("Independent/" + name),
                    name,
                )
        total = 0
        for seed in lock["seeds"]:
            report = json.loads(z.read(f"{seed}/qualification.json"))
            rows = report["parts"]
            check(len({p["id"] for p in rows}) == len(rows), "duplicate part")
            check(all(0 <= p["credit"] <= p["marks"] for p in rows), "credit")
            marks = sum(p["marks"] for p in rows)
            credit = sum(p["credit"] for p in rows)
            check(
                marks == 120
                and credit == report["verified_marks"]
                and marks - credit == report["unverified_marks"],
                seed,
            )
            print(f"{seed}: {credit}/{marks} verified, {len(rows)} parts")
            total += credit
        print(
            f"{len(items)} hashes, 4 student PDFs identical, {total}/{120 * len(lock['seeds'])} verified. HOLD."
        )


def check_store(home, lock, archive):
    """Check a trusted, stopped copy. No service startup or account reads."""
    sys.path.insert(0, str(ROOT / "pie/src"))
    sys.path.insert(0, str(SOURCE))
    from audit import inspect

    def database(path):
        check(path.is_file() and not path.is_symlink(), "missing database")
        for suffix in ("-wal", "-journal"):
            check(
                not Path(str(path) + suffix).exists(),
                "require consistent offline snapshot",
            )
        return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)

    studio = home.resolve() / "studio-qualified"
    count = 0
    bindings = set()
    with closing(database(studio / "studio.db")) as db:
        check(
            db.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
            "studio integrity",
        )
        for folder, report in db.execute(
            "SELECT folder,report FROM jobs WHERE status IN ('REQUIRES_HUMAN_REVIEW','REJECTED')"
        ):
            check(re.fullmatch("[0-9a-f]{32}", folder), "folder")
            paper = studio / folder / "paper"
            check(paper.resolve().is_relative_to(studio), "paper path")
            _, review = inspect(paper, report)
            bindings.add(review["binding"])
            registry = review["archimedes"]["registry"]
            check(
                re.fullmatch(r"review-[0-9a-f]{32}\.sqlite", registry), "registry path"
            )
            with closing(database(studio.parent / registry)) as proofs:
                check(
                    proofs.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
                    "registry integrity",
                )
            count += 1
    with ZipFile(archive) as z:
        for seed in lock["seeds"]:
            check(
                json.loads(z.read(f"{seed}/bundle.json"))["edition"] in bindings,
                "missing intake",
            )
    print(
        f"{count} review records and referenced registries checked, all five editions present"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--runtime",
        action="store_true",
        help="also require original Git objects and installed pins",
    )
    parser.add_argument(
        "--store",
        type=Path,
        help="trusted offline ATHENA-Olympus directory, implies --runtime",
    )
    args = parser.parse_args()
    config = json.loads((SOURCE / "qualification.json").read_bytes())
    verify(args.archive, config)
    if args.runtime or args.store:
        prerequisites(config)
    if args.store:
        check_store(args.store, config, args.archive)

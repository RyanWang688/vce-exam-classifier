"""Local-only CC1 compact recovery. No writes during verification."""

import argparse
import json
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from access import SEAL, STUDENTS, VERSION, Corpus, checked
from preserve import DOC, digest, frozen, put, scan, sha, verify_inventory


def metadata(base):
    release = base / "releases" / VERSION
    seal = json.loads(checked(release / "seal.json", SEAL))
    for name, h in seal["files"].items():
        checked(release / name, h)
    checked(release / "student.sha256", STUDENTS)
    ledger = base / "ledger" / "v2" / seal["archive"]
    checked(ledger / "complete.json", seal["ledger"])
    rows = verify_inventory(ledger)
    if any(i["origin"] == "loose" for i in rows):
        raise ValueError("CC1 expects matched loose inputs")
    split = frozen(release / "split.json")
    extra = {h for h, r in split.items() if r["set"] == "dev"} - {
        r["sha"] for r in rows
    }
    allowed = {
        r["sha"]
        for r in rows
        if r["ext"] in DOC
        and r["role"] != "metadata"
        and r["match"] in ("outside", "dev")
    }
    if len(extra) != 104 or len(allowed) != 1176:
        raise ValueError("Unexpected object counts")
    archive = base / "archives" / (seal["archive"] + ".zip")
    if digest(archive) != seal["archive"]:
        raise ValueError("Cold archive mismatch")
    small = [
        base / ".deletion-frozen",
        release / "seal.json",
        release / "student.sha256",
        *(release / n for n in seal["files"]),
        ledger / "complete.json",
        ledger / "inventory.json",
        ledger / "loose.json",
    ]
    for h in extra:
        obj = base / "objects" / h[:2] / h
        checked(obj, h)
        small.append(obj)
    return archive, small, allowed


def exercise(archive, expected, target=None):
    recovered = set()
    for names, b in scan(archive, [30000, 4 * 1024**3]):
        h = sha(b)
        if h not in expected or h in recovered:
            continue
        if target:
            put(target / "objects" / h[:2] / h, b)
        recovered.add(h)
    if recovered != expected:
        raise ValueError("Recovery incomplete")
    print(
        "Reconstructed from archive",
        len(recovered),
        "plus 104 supplemental Dev objects",
    )


def transfer(source, target, restore=False):
    if (
        source.resolve() == target.resolve()
        or not target.is_dir()
        or any(target.iterdir())
        or target.resolve() != target.absolute()
    ):
        raise ValueError("Require separate, empty, protected local destination")
    archive, small, expected = metadata(source)
    for path in small:
        put(target / path.relative_to(source), path.read_bytes())
    dest = target / archive.relative_to(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with archive.open("rb") as reader, dest.open("xb") as writer:
        while chunk := reader.read(1024 * 1024):
            writer.write(chunk)
    dest.chmod(stat.S_IREAD)
    metadata(target)
    exercise(dest, expected, target if restore else None)
    if restore:
        for role in ("TITAN", "ATHENA", "NEXUS"):
            Corpus(role, target).verify()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("backup", "verify", "restore", "live"))
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path, nargs="?")
    a = parser.parse_args()
    if a.action in ("backup", "restore"):
        if not a.target:
            parser.error("Missing destination")
        transfer(a.source, a.target, a.action == "restore")
    else:
        archive, _, expected = metadata(a.source)
        if a.action == "live":
            for h in expected:
                checked(a.source / "objects" / h[:2] / h, h)
        else:
            exercise(archive, expected)
    print(a.action, "verified", VERSION)


if __name__ == "__main__":
    main()

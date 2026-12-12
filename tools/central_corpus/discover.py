"""Custodian-only input drift check. No publication or repartitioning."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from access import ROOT, SEAL, VERSION, checked
from preserve import digest, metadata, scan, sha, verify_inventory


def examine(folder):
    if not folder.is_dir():
        raise FileNotFoundError("Source not mounted")
    release = ROOT / "releases" / VERSION
    seal = json.loads(checked(release / "seal.json", SEAL))
    ledger = ROOT / "ledger" / "v2" / seal["archive"]
    checked(ledger / "complete.json", seal["ledger"])
    rows = verify_inventory(ledger)
    zipname = "Exam Training.zip"
    expected = {zipname: seal["archive"]}
    expected.update(
        {
            "Exam Training/" + i["path"]: i["sha"]
            for i in json.loads((ledger / "loose.json").read_bytes())
        }
    )
    known = {r["sha"] for r in rows} | {
        r["sha"]
        for r in json.loads(checked(release / "split.json", seal["split"]))["papers"]
    }
    changes = []
    present = set()
    for p in sorted(folder.rglob("*")):
        if p.is_symlink() or not p.resolve().is_relative_to(folder.resolve()):
            raise ValueError("Indirect source")
        if not p.is_file():
            continue
        name = p.relative_to(folder).as_posix()
        present.add(name)
        h = digest(p)
        if expected.get(name) == h:
            continue
        changes.append(
            {
                "name": name,
                "change": "changed" if name in expected else "added",
                "sha": h,
                "known": h in known or h == seal["archive"],
            }
        )
        if (
            p.suffix.lower() == ".zip"
            and h != seal["archive"]
            and h not in known
            and not metadata(name)
        ):
            members = [sha(data) for _, data in scan(p, [30000, 4 * 1024**3])]
            changes[-1]["new_member_hashes"] = sorted(set(members) - known)
            changes[-1]["missing_archive_hashes"] = (
                len({r["sha"] for r in rows} - set(members))
                if name == zipname
                else None
            )
    for name in sorted(set(expected) - present):
        changes.append({"name": name, "change": "missing"})
    return changes


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    args = ap.parse_args()
    changes = examine(args.folder)
    print("Source drift", len(changes), Counter(r["change"] for r in changes))
    if changes:
        sys.exit(2)

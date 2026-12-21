"""Read-only CC1 access for local research. Independent solvers receive bytes only."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path("D:/workshop/vce-central")
VERSION = "cc1-d7190edc0269-40731c7fc171"
SEAL = "5fd47c89e22211c7d663e2a36c9caf692a872fc3cb4228160b3e16465f74ea0e"
STUDENTS = "6bcea78530db43db230410965f1c2d5bf48c07037fbdf62597b1d12fb296763b"
ROLES = ("TITAN", "ATHENA", "NEXUS")


def checked(path, expected):
    if path.is_symlink() or path.resolve() != path.absolute():
        raise PermissionError("Indirect path")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Corpus integrity failure")
    return data


class Corpus:
    def __init__(self, role, root=ROOT):
        if role not in ROLES:
            raise PermissionError("Unknown role")
        if not (root / ".deletion-frozen").is_file():
            raise PermissionError("Missing freeze")
        release = root / "releases" / VERSION
        seal = json.loads(checked(release / "seal.json", SEAL))
        files = seal["files"]
        grants = json.loads(checked(release / "grants.json", files["grants.json"]))
        students = set(
            checked(release / "student.sha256", STUDENTS).decode("ascii").splitlines()
        )
        split = json.loads(checked(release / "split.json", seal["split"]))
        self.root = root
        self.role = role
        self._index = {}
        for r in split["papers"]:
            h = r["sha"]
            if role not in grants.get(h, []):
                continue
            if (
                r["set"] != "dev"
                or r["input_type"] != "vce"
                or not re.fullmatch("[0-9a-f]{64}", h)
            ):
                raise PermissionError("Unsafe grant")
            if role != "TITAN" and (
                r["publisher"] != "vcaa"
                or r["subject_hint"] != "Mathematical Methods"
                or r["format"] != "pdf"
                or r["exam"] not in ("1", "2")
            ):
                raise PermissionError("Scope mismatch")
            if role == "NEXUS" and h not in students:
                continue
            self._index[h] = {
                k: r[k]
                for k in ("sha", "format", "year", "publisher", "exam", "subject_hint")
            }
        if len(self._index) != {"TITAN": 487, "ATHENA": 36, "NEXUS": 32}[role]:
            raise ValueError("Release drift")

    def ids(self):
        return tuple(sorted(self._index))

    def _object(self, h):
        if h not in self._index:
            raise PermissionError("Not available for this role")
        return self.root / "objects" / h[:2] / h

    def read(self, h):
        return checked(self._object(h), h)

    def resolve(self, h):
        self.read(h)
        return self._object(h)

    def catalog(self):
        return [self._index[h].copy() for h in self.ids()]

    def verify(self):
        return sum(len(self.read(h)) for h in self.ids())


def project(role):
    """Refuse accidental role switches across checkouts. Not an OS identity boundary."""

    def git(*args):
        return subprocess.check_output(
            ["git", *args], stderr=subprocess.DEVNULL, text=True
        ).strip()

    origin = git("remote", "get-url", "origin").removesuffix(".git")
    branches = {
        "ATHENA": "feature/pedagogical-intelligence-engine",
        "TITAN": "main",
        "NEXUS": "feature/mathematical-intelligence-engine",
    }
    if (
        origin
        not in (
            "https://github.com/RyanWang688/vce-exam-classifier",
            "git@github.com:RyanWang688/vce-exam-classifier",
        )
        or git("branch", "--show-current") != branches[role]
    ):
        raise PermissionError(
            "Unexpected repository or role. Do not switch roles to bypass a refusal."
        )
    return Corpus(role)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("role", choices=ROLES)
    ap.add_argument("action", choices=["status", "catalog", "resolve", "verify"])
    ap.add_argument("sha", nargs="?")
    a = ap.parse_args()
    c = project(a.role)
    if a.action == "catalog":
        print(json.dumps(c.catalog(), indent=1))
    elif a.action == "resolve":
        print(c.resolve(a.sha))
    else:
        print(
            json.dumps(
                {
                    "version": VERSION,
                    "role": c.role,
                    "available": len(c.ids()),
                    "verified_bytes": c.verify() if a.action == "verify" else None,
                }
            )
        )


if __name__ == "__main__":
    main()

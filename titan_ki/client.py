"""Pinned titan-ki client for ATHENA / Olympus (standard library only).

Extracts titan_ki from a fixed TITAN commit with `git archive` into a cache folder (never a
working tree), runs the service in an isolated interpreter, and refuses to answer if the data
version differs from the one the caller pinned.

    from client import TitanKI
    titan = TitanKI(repo=".", commit="<sha>", data_version="tki-...")
    env = titan.call("get_exam_blueprint_priors", {"subject": "MM", "exam": "2"})

CLI:  python -I -B titan_ki/client.py --repo . --commit <sha> --data-version tki-... get_provenance '{}'
"""

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


class TitanKIError(RuntimeError):
    pass


class TitanKI:
    def __init__(self, repo, commit, data_version, cache=None, git="git", python=None, timeout=120):
        self.repo, self.commit, self.data_version = str(repo), commit, data_version
        self.git, self.python, self.timeout = git, python or sys.executable, timeout
        base = Path(cache or os.environ.get("TITAN_KI_CACHE") or Path(tempfile.gettempdir()) / "titan-ki-cache")
        self.home = base / commit
        if not (self.home / "titan_ki" / "service.py").exists():
            self._extract()
        prov = self.call("get_provenance", {}, check=False)
        if prov.get("data_version") != data_version:
            raise TitanKIError(f"data version mismatch: pinned {data_version}, commit has {prov.get('data_version')}")

    def _extract(self):
        if len(self.commit) != 40:
            raise TitanKIError("pin a full 40-character commit")
        tar = subprocess.run([self.git, "-C", self.repo, "archive", "--format=tar", self.commit, "titan_ki"],
                             capture_output=True, timeout=self.timeout)
        if tar.returncode:
            raise TitanKIError(tar.stderr.decode(errors="replace")[:300])
        tmp = self.home.with_name(self.home.name + ".part")
        tmp.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as t:
            for m in t.getmembers():
                if m.name.startswith("/") or ".." in Path(m.name).parts or not (m.isfile() or m.isdir()):
                    raise TitanKIError(f"unsafe archive member {m.name}")
            if sys.version_info >= (3, 12):
                t.extractall(tmp, filter="data")
            else:
                t.extractall(tmp)
        tmp.rename(self.home)

    def call(self, capability, request=None, check=True):
        r = subprocess.run([self.python, "-I", "-B", str(self.home / "titan_ki" / "service.py"), capability],
                           input=json.dumps(request or {}).encode(), capture_output=True, timeout=self.timeout,
                           cwd=str(self.home))
        try:
            env = json.loads(r.stdout)
        except ValueError:
            raise TitanKIError(r.stderr.decode(errors="replace")[:300]) from None
        if check:
            if r.returncode or env.get("status") != "ok":
                raise TitanKIError(json.dumps(env.get("error"))[:300])
            if env.get("data_version") != self.data_version:
                raise TitanKIError("data version changed during the session")
        return env


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--data-version", required=True)
    ap.add_argument("capability")
    ap.add_argument("request", nargs="?", default="{}")
    a = ap.parse_args()
    env = TitanKI(a.repo, a.commit, a.data_version).call(a.capability, json.loads(a.request))
    sys.stdout.write(json.dumps(env, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()

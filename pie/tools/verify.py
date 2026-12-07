"""Run the acceptance suite against a committed MIE tree and local runtime."""

import argparse
import io
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

MIE_COMMIT = "44367ad1d3711cd0e164f1b3ff8f007f0184808e"
PIE = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mie_git_repo", type=Path, help="Local Git database containing the pinned MIE commit")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Optional Python arguments in the sealed environment")
    args = parser.parse_args()
    archive = subprocess.check_output([
        "git", "-C", str(args.mie_git_repo.resolve()), "archive", "--format=zip",
        MIE_COMMIT, "engine/src/mie",
    ])
    with TemporaryDirectory(prefix="athena-mie-") as tmp:
        with ZipFile(io.BytesIO(archive)) as package:
            package.extractall(tmp)
        source = Path(tmp) / "engine/src"
        env = os.environ | {
            "PYTHONPATH": os.pathsep.join(map(str, (PIE / "src", source))),
            "ATHENA_STRICT_MIE": "1",
            "ATHENA_MIE_SOURCE": str(source / "mie"),
            "PYTHONUTF8": "1",
        }
        print(f"Frozen MIE {MIE_COMMIT}", file=sys.stderr, flush=True)
        command = args.command or ["-m", "unittest", "discover", "-s", str(PIE / "tests"), "-v"]
        return subprocess.call([sys.executable, "-B", *command], env=env, cwd=PIE)


if __name__ == "__main__":
    raise SystemExit(main())

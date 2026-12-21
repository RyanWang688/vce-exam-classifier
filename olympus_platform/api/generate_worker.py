"""Run one OLYMPUS paper generation under the unified profile (subprocess entry point).

usage: python -B generate_worker.py <out_dir> '<request json>'
Prints one JSON line: {"paper": <sealed paper dir>, "report": <review sha>}.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    out, req = Path(sys.argv[1]), json.loads(sys.argv[2])
    if os.environ.get("OLYMPUS_PROFILE") != "unified":
        raise SystemExit("generate_worker must run with OLYMPUS_PROFILE=unified")
    sys.path[:0] = [str(ROOT / "pie" / "olympus"), str(ROOT / "pie" / "src")]
    from pipeline import open_batch, stage
    from workbench import request_options, seal

    info = open_batch(out, integrated=True, studio=True)
    args = request_options(info, dict(req))
    result = stage(out / "paper", info, **args)
    seal(out / "paper", result["report"], info, None)
    print(json.dumps({"paper": str(out / "paper"), "report": result["report"]}))


if __name__ == "__main__":
    main()

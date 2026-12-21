"""Whole-set search with exclusions. Never use this run to change preregistered ABC results."""

import json
import re
import sys
import time

from audit import read
from engines import HERE, HOME, require
from pipeline import open_batch, stage
from press import put
from study_ki import result


def launch(name):
    require(re.fullmatch("[A-Za-z0-9_-]+", name), "folder")
    ext = json.loads((HERE / "extension.json").read_bytes())
    base = HOME / name
    meta = open_batch(base, integrated=True)
    previous = []
    patterns = set()
    rows = []
    for seed in ext["seeds"]:
        root = base / str(seed)
        start = time.monotonic()
        info = {
            **meta,
            "source": {**meta["source"], "avoid": previous.copy()},
            "shadow": True,
        }
        attempt = stage(root, info, seed)
        row = result(root, attempt, patterns)
        edition = read(root, "edition")
        new = [q["operator_path"] for q in edition["mc"] if "operator_path" in q]
        require(
            len(new) == 6 and not any(x in previous for x in new),
            "reused operation path",
        )
        previous.extend(new)
        row["operator_paths"] = new
        row["secondary"] = read(root, "v2-review")["verified_marks"]
        row["seconds"] = time.monotonic() - start
        put(root / "result.json", row)
        rows.append(row)
        print(
            seed,
            row["repeat"],
            row["papers"],
            row["written"],
            row["secondary"],
            flush=True,
        )
    put(base / "summary.json", rows)


if __name__ == "__main__":
    launch(sys.argv[1])

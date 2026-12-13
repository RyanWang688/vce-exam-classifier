"""Compare two separate, version-bound ID1 exports. Never match by logical title."""

import json
import sys
from pathlib import Path


def index(path, pin):
    data = {}
    for line in (path / "a.jsonl").read_bytes().splitlines():
        r = json.loads(line)
        if r["parser"]["commit"] != pin:
            raise ValueError("parser drift")
        key = r["document"]["sha256"], r["record_id"]
        if key in data:
            raise ValueError("duplicate occurrence")
        data[key] = r
    if len(data) != 33:
        raise ValueError("unexpected coverage")
    return data


def changes(old, new):
    a = index(old, "b1e98fe59432bd58dba5eeb45d33742c68f44d91")
    b = index(new, "686c526f12c13af8123de0dcdd4771548d603469")
    if a.keys() != b.keys():
        raise ValueError("review identity transition")
    report = {}
    for field in ("marks", "content", "question", "assets"):
        report[field] = [k[1] for k in a if a[k][field] != b[k][field]]

    def semantic_fields(record):
        return [(f["occurrence_id"], f["latex_normalized"]) for f in record["formulas"]]

    report["occurrence_or_latex"] = [
        k[1] for k in a if semantic_fields(a[k]) != semantic_fields(b[k])
    ]
    return report


if __name__ == "__main__":
    print(json.dumps(changes(*map(Path, sys.argv[1:]))))

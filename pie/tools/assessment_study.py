"""Internal evidence audit, no originals, no private data, no external services."""

import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from vce_pie.oracle.assessment import compare, letters, notes, pool, render
from vce_pie.oracle.assessment_read import read

ROOT = Path(__file__).resolve().parents[2] / "docs/pie/reports"


def evidence():
    # Separate confidence in extracted source fields from confidence in interpretation.
    rows = []
    files = {}
    for filename in (
        "ORACLE-III-first",
        "ORACLE-III-second",
        "ORACLE-IV",
        "ORACLE-IV-resumed",
    ):
        raw = (ROOT / (filename + "-field-review.json")).read_bytes()
        files[filename] = sha256(raw).hexdigest()
        for name, r in json.loads(raw).items():
            m = r["mechanism"]
            valid = [
                k
                for k, field in r["fidelity"].items()
                if field["value"] == "MATCH" and field["tier"] == "SOURCE_CHECK"
            ]
            rows.append(
                {
                    "id": name,
                    "checked": valid,
                    "multi": m["subpart_dependencies"] != "单题",
                    "units": len(re.split("[、，；]", m["scoring_evidence"])),
                    "shared": bool(
                        re.search(
                            "共享|共有|重用|复用|同一|同组", m["subpart_dependencies"]
                        )
                    ),
                }
            )

    def metrics(subset):
        return {
            k: {
                "n": len(group),
                "separable": sum(r["units"] > 1 for r in group),
                "shared": [r["id"] for r in group if r["shared"]],
            }
            for k, group in (
                ("single", [r for r in subset if not r["multi"]]),
                ("multi", [r for r in subset if r["multi"]]),
            )
        }

    clean = [
        r
        for r in rows
        if {"statement", "formula", "conditions", "parts", "marks"} <= set(r["checked"])
    ]
    return {
        "sources": files,
        "all": metrics(rows),
        "reliable_fields": metrics(clean),
        "rows": rows,
    }


def run():
    start = perf_counter()
    rows = []
    for q in pool(7):
        data = render(q)
        report = read(data)
        compare(q, report)
        notes(q, report)
        rows.append(
            {
                "domain": q.family,
                "pair": letters(q.pair),
                "status": q.status,
                "snapshot": sha256(data).hexdigest(),
                "sufficient": report["sufficient"],
                "structure": q.identity(),
                "answer": q.answer,
            }
        )
    return {
        "seed": 7,
        "elapsed": round(perf_counter() - start, 3),
        "sources": evidence(),
        "distribution": Counter(q.status for q in pool(7)),
        "decisions": len({q.identity() for q in pool(7)}),
        "guarantees": len({q.identity(False) for q in pool(7)}),
        "labels": len({q.labels for q in pool(7)}),
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

"""Controlled ablations and an export for a future independent solver."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from vce_pie.oracle.sampling_lab import design, grammar, invisible
from vce_pie.oracle.sampling_page import verify
from vce_pie.oracle.sampling_reader import bounded


def run(folder):
    folder.mkdir(exist_ok=True, parents=True)
    rows = []
    start = perf_counter()
    for goal in ("position", "velocity", "mean"):
        other = [g for g in ("position", "velocity", "mean") if g != goal]
        for extra in [[], other[:1], other[1:], other]:
            j = len(rows)
            row = {
                "goal": goal,
                "extra": extra,
                "seed": j,
                "first_harmonic": bool(invisible(goal, 1, extra)),
            }
            try:
                bounded(goal, extra)
                row["small_patch"] = True
            except ValueError:
                row["small_patch"] = False
            try:
                q = design(j, goal, extra)
                data, _, r = verify(q)
                name = f"{j + 1:02}.pdf"
                (folder / name).write_bytes(data)
                row.update(
                    status="local",
                    student_sha256=sha256(data).hexdigest(),
                    name=name,
                    invariant=str(q["h"]),
                    mode=str(q["mode"]),
                    proof=r,
                )
            except (ValueError, ArithmeticError) as exc:
                row.update(status="rejected", reason=str(exc))
            rows.append(row)
    return {
        "seconds": round(perf_counter() - start, 3),
        "grammar_size": len(grammar()),
        "counts": Counter(r["status"] for r in rows),
        "first": sum(r["first_harmonic"] for r in rows),
        "bounded": sum(r["small_patch"] for r in rows),
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(Path("output/pdf/eureka/student-only")), indent=2))

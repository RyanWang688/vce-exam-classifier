"""Replay the 34 successful designs only. No model fitting."""

import json
import re
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pymupdf
from vce_pie.oracle.genesis import design, issue
from vce_pie.oracle.inquiry import functional, solve
from vce_pie.oracle.probes import predictions, propose, reduce_evidence


def structure(d, ops, target, extra, last):
    # Quotient coordinates by translation, nonzero scale and reflection.
    # Preserve the stages, the endpoint incidence and the targets.
    points = [Fraction(x) for op in (*ops, target, extra, last) for x in op[1:]]
    lo, hi = min(points), max(points)

    def canonical(a, b):
        def normalize(op):
            return (op[0], *sorted((Fraction(v) - a) / (b - a or 1) for v in op[1:]))

        return (
            d,
            tuple(sorted(map(normalize, ops))),
            normalize(target),
            normalize(extra),
            normalize(last),
        )

    return min(canonical(lo, hi), canonical(hi, lo))


def intervention(d, facts, record, prior_goal):
    # Fix the probe. Compare new values obtained from p(x)+a+b*x.
    active = record["compatible"]

    def partition(table):
        return sorted(
            sorted(k for k in active if table[k] == v)
            for v in {table[k] for k in active}
        )

    initial = partition(record["selected"]["predictions"])
    cheap = partition(predictions(d, facts, prior_goal))

    def trial(a, b):
        changed = []
        for op, v in facts:
            w = functional(op, d)
            changed.append((op, str(Fraction(v) + (a + b) * w[0] + b * w[1])))
        table = predictions(d, changed, prior_goal)
        return {
            "shift": [a, b],
            "worst": max(map(len, partition(table))),
            "facts": changed,
            "predictions": {k: table[k] for k in active},
            "certificate": solve(d, changed, prior_goal),
        }

    best = min(
        (trial(a, b) for a in (0, 1, -1, 2) for b in (0, 1, -1)),
        key=lambda t: t["worst"],
    )
    return {"same_partition": initial == cheap, "goal": prior_goal, "best": best}


def study():
    jobs = json.loads(Path("docs/pie/reports/GENESIS-inverse.json").read_text())["jobs"]
    rows = []
    for i, j in enumerate(jobs):
        if j["inverse"]["state"] != "verified locally":
            continue
        d = j["degree"]
        q = design(d, tuple(j["target"]), j["channels"], j["seed"], inverse=True)
        pdf, _, proof = issue(q)
        if sha256(pdf).hexdigest() != j["inverse"]["sha256"]:
            raise ValueError("Different edition")
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            lines = doc[0].get_text().splitlines()
        facts = [tuple(line.split(" = ")) for line in lines[3:-4]]
        target = re.fullmatch(
            r"\(b\) Determine (.+) and prove that its value is unique\. \[3\]",
            lines[-3],
        )[1]
        record = propose(d, facts, target, proof["initial"]["base"]["target"])

        def transform(op):
            return (op[0], *sorted(7 - 3 * x for x in op[1:]))

        ops = q["ops"]
        t, e, last = q["target"], q["extra"], q["last"]
        sig = structure(d, ops, t, e, last)
        transformed = structure(
            d,
            tuple(map(transform, reversed(ops))),
            transform(t),
            transform(e),
            transform(last),
        )
        rows.append(
            {
                "id": i + 1,
                "affine": sig == transformed,
                "swap_detected": sig != structure(d, ops, last, e, t),
                "probe": record,
                "reduced": reduce_evidence(d, facts, record),
                "intervention": intervention(
                    d,
                    facts,
                    record,
                    re.fullmatch(
                        r"\(c\) Find (.+)\. Explain why the new fact matters\. \[3\]",
                        lines[-1],
                    )[1],
                ),
            }
        )
    return {
        "scope": "simulated policies only",
        "n": len(rows),
        "reduced": Counter(r["reduced"]["worst"] for r in rows),
        "same_partition": sum(r["intervention"]["same_partition"] for r in rows),
        "changed": Counter(r["intervention"]["best"]["worst"] for r in rows),
        "affine": sum(r["affine"] for r in rows),
        "swap_detected": sum(r["swap_detected"] for r in rows),
        "worst": {
            k: Counter(
                r["probe"][k] if k != "selected" else r["probe"][k]["worst"]
                for r in rows
            )
            for k in ("repeat", "first", "selected")
        },
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(study(), indent=2))

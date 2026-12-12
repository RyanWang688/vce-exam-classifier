"""Internal comparison, all inputs synthetic. Run from repository root."""

import json
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from vce_pie.oracle.genesis import design, issue, label
from vce_pie.oracle.inquiry import solve


def controls():
    # The odd part of (1+x)^2 gives slope 2. Even part integrates exactly.
    for h in (1, 2, 3):
        for d, nodes, extra in [
            (2, [-h, h], 0),
            (3, [-h, 0, h], 2 * h),
            (4, [-2 * h, -h, h, 2 * h], 0),
        ]:

            def at(x):
                return (f"f({x})", (1 + x) ** 2)

            facts = list(map(at, nodes))
            target = f"I({-h}, {h})" if d == 3 else "f'(0)"
            expected = str(2 * h + F(2 * h**3, 3)) if d == 3 else "2"
            for kind, obs, key in [
                ("minimal", facts, expected),
                ("redundant", facts[::-1] + facts[:1], expected),
                ("missing", facts[1:], "ambiguous"),
                ("complete", facts + [at(extra)], expected),
                ("inconsistent", facts + [(facts[0][0], facts[0][1] + 1)], "conflict"),
            ]:
                r = solve(d, obs, target)
                value = r.get("base", {}).get("target", "conflict")
                yield {
                    "d": d,
                    "h": h,
                    "kind": kind,
                    "key": key,
                    "full": "abstain" if r.get("rank", d + 1) < d + 1 else value,
                    "fill": value,
                    "dual": value if r["state"] == "unique" else r["state"],
                }


def experiment(out):
    out.mkdir(parents=True, exist_ok=True)
    rows = list(controls())
    scores = {
        k: Counter(
            "correct"
            if r[k] == r["key"]
            else "abstain"
            if r[k] == "abstain"
            else "unsafe"
            for r in rows
        )
        for k in ("full", "fill", "dual")
    }
    jobs = []
    for d in (2, 3, 4):
        for target in [("I", -2, 2), ("f'", 0), ("f", 0)]:
            for channels in [("f",), ("f'",), ("f", "f'"), ("I", "f"), ("I", "f'")]:
                job = {"degree": d, "target": target, "channels": channels, "seed": 10}
                for mode in ("unfiltered", "minimal", "inverse"):
                    start = perf_counter()
                    try:
                        q = design(
                            d,
                            target,
                            channels,
                            10,
                            minimal=mode != "unfiltered",
                            inverse=mode == "inverse",
                        )
                        if not all(q["weights"]):
                            result = {
                                "state": "redundant",
                                "weights": list(map(str, q["weights"])),
                            }
                        else:
                            student, teacher, proof = issue(q)
                            result = {
                                "state": "verified locally",
                                "ops": list(map(label, q["ops"])),
                                "trials": q["trials"],
                                "weights": list(map(str, q["weights"])),
                                "extra": label(q["extra"]),
                                "last": label(q["last"]),
                                "answers": q["answers"],
                                "drops": len(proof["deletions"]),
                                "sha256": sha256(student).hexdigest(),
                            }
                            if (
                                mode == "minimal"
                                and d == 3
                                and target[0] == "I"
                                and channels == ("f", "f'")
                            ):
                                for name, pdf in [
                                    ("student", student),
                                    ("teacher", teacher),
                                ]:
                                    (out / (name + ".pdf")).write_bytes(pdf)
                                result["student_only_evidence"] = proof
                    except ValueError as e:
                        result = {"state": "abstain", "reason": str(e)}
                    except ArithmeticError as e:
                        result = {"state": "failed", "reason": str(e)}
                    result["ms"] = round(1000 * (perf_counter() - start), 2)
                    job[mode] = result
                jobs.append(job)
    summary = {
        k: Counter(j[k]["state"] for j in jobs)
        for k in ("unfiltered", "minimal", "inverse")
    }
    return {
        "scope": "internal synthetic",
        "controls": rows,
        "scores": scores,
        "summary": summary,
        "jobs": jobs,
    }


if __name__ == "__main__":
    print(json.dumps(experiment(Path("output/pdf/genesis")), indent=2))

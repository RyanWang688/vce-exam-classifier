"""Run the internal development protocol. No external or historical admission implied."""

import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from vce_pie.oracle.choices import TOPICS, choice
from vce_pie.oracle.daedalus import issue, plan, verify

ROOT = Path(__file__).resolve().parents[2]


def batch(dest):
    dest.mkdir(parents=True, exist_ok=True)
    longs = [
        plan("B", topic, n, marks, visual, 120 + i, goal=goal)
        for i, (topic, n, marks, visual, goal) in enumerate(
            [
                ("piecewise", 5, 12, True, "capacity"),
                ("density", 4, 9, True, None),
                ("motion", 5, 12, True, None),
                ("optimisation", 6, 14, True, None),
                ("piecewise", 4, 9, True, "excess"),
                ("density", 6, 14, False, None),
                ("motion", 4, 9, False, None),
                ("optimisation", 5, 11, False, None),
                ("piecewise", 6, 14, True, "reserve"),
                ("density", 5, 12, True, None),
            ]
        )
    ]
    choices = [
        choice(t, 70 + 2 * i + j, j == 1 or t == "graph")
        for i, t in enumerate(TOPICS)
        for j in (0, 1)
    ]
    short = [
        plan("E1", topic, 3, 7, i % 2 == 0, 20 + i)
        for i, topic in enumerate(
            ["rational", "inverse", "periodic", "logarithm", "exponential", "tangent"]
        )
    ]
    for kind, items in [("E1", short), ("A", choices), ("B", longs)]:
        for role, raw in zip(("student", "teacher"), verify(items), strict=True):
            (dest / f"{kind}-{role}.pdf").write_bytes(raw)
    blind = dest / "student-only"
    blind.mkdir(exist_ok=True)
    for i, q in enumerate(longs):
        (blind / f"{i + 1:02}.pdf").write_bytes(issue(q)[0])


def challenge():
    raw = (ROOT / "docs/pie/reports/ORACLE-V-internal.json").read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != "a9f4c54406b2cd65bbf232518c3e1c4947421249587c39562e5f937827df55ef":
        raise ValueError("Changed challenge")
    results = []
    for n, req in enumerate(json.loads(raw), 1):
        entry = {
            "id": n,
            "form": req["form"],
            "generated": False,
            "local_math": "NOT RUN",
            "requirement": "NOT RUN",
            "originality": "BLOCKED",
            "pdf": "NOT RUN",
            "status": "ABSTAIN",
        }
        try:
            item = plan(**req)
            entry.update(generated=True, requirement="PLANNED")
            issue(item)
            entry.update(
                local_math="LOCAL MATCH", pdf="LOCAL MATCH", status="LOCAL MATCH"
            )
        except (
            ValueError,
            ArithmeticError,
            AssertionError,
            TypeError,
            IndexError,
            KeyError,
        ) as e:
            entry["reason"] = str(e)
            if entry["generated"]:
                entry.update(status="FAILED", pdf="FAILED")
        results.append(entry)
    counts = {
        form: Counter(r["status"] for r in results if r["form"] == form)
        for form in ("E1", "A", "B")
    }
    return {
        "protocol": "internal development",
        "digest": digest,
        "forms": counts,
        "external": "NOT RUN",
        "rows": results,
    }


if __name__ == "__main__":
    if sys.argv[1] == "challenge":
        print(json.dumps(challenge(), indent=2))
    else:
        batch(Path(sys.argv[1]))

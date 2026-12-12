"""Internal falsification study. Inputs contain rules but no target invariants."""

import json
from collections import Counter

from sympy import factor_list
from vce_pie.oracle.eureka import (
    action,
    companions,
    disprove,
    flow_from,
    invent,
    refine,
    residual,
    x,
    y,
)


def environments():
    yield ("flow", y, -x)
    yield ("flow", x, -2 * y)
    yield ("flow", x * (1 - y), y * (x - 1))
    yield ("flow", 1, 3 * x**2 - 4 * x + 1)
    yield ("flow", y - x**2, 2 * x * y - 2 * x**3 - 3 * x)
    yield ("flow", 2 * x * y + 1, -(y**2) - 2 * x)
    yield ("step", x + y, y)
    yield ("step", y, 2 * y - x)
    yield ("step", x + 1, y + x**2 - 1)
    yield ("step", y, x + y)
    yield ("step", x + 1, y + 2 * x + 1)
    yield ("step", 2 * x, y / 4)


def run():
    rows = []
    for rule in environments():
        laws = (rule,)
        samples = tuple((i, j) for i in (-1, 0, 1) for j in (-1, 0, 1))
        empirical = invent(laws, samples=samples)
        false = [
            (str(h), disprove(laws, h))
            for h in empirical
            if disprove(laws, h) is not None
        ]
        exact = invent(laws)
        if any(disprove(laws, h) for h in exact):
            raise ArithmeticError("Failed exact certificate")
        row = {
            "rule": list(map(str, rule)),
            "empirical": len(empirical),
            "rejected": false,
            "exact": list(map(str, exact)),
        }
        certified, points, path = refine(laws)
        if certified != exact:
            raise ArithmeticError("Kernel mismatch")
        row.update(queries=points, dimensions=path)
        if exact:
            h = exact[0]
            row["factors"] = [
                (str(f), int(k), action(rule, f)) for f, k in factor_list(h)[1]
            ]
            maps = list(companions(h))
            flow = flow_from(h)
            if residual(flow, h) != 0:
                raise ArithmeticError("No transfer")
            row["companions"] = [list(map(str, m)) for m in maps]
            row["joint"] = list(map(str, invent((flow, *maps[:1]))))
            step = ("step", x + flow[1], y + flow[2])
            row["euler_counterexample"] = disprove((step,), h)
        rows.append(row)
    return {
        "summary": Counter(
            total=len(rows),
            sampled=sum(r["empirical"] for r in rows),
            rejected=sum(len(r["rejected"]) for r in rows),
            exact=sum(bool(r["exact"]) for r in rows),
            reverse_maps=sum(bool(r.get("companions")) for r in rows),
            euler_invalid=sum(bool(r.get("euler_counterexample")) for r in rows),
        ),
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

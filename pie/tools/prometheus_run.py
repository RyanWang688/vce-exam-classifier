"""Internal factorial experiment. No protected inputs."""

import json
from collections import Counter
from itertools import product

from vce_pie.oracle.discovery import affine, audit, discover, draws


def study():
    outcomes = []
    for k, replace, n, goal in product((2, 3), (True, False), (8, 10, 12, 14), "SPR"):
        s = draws(n, k, replace)
        row = {"n": n, "k": k, "replace": replace, "goal": goal}
        for mode in ("minimal", "contrast", "inverse"):
            try:
                q = discover(s, 13, goal, mode != "minimal", mode == "inverse")
            except ValueError as exc:
                row[mode] = {"state": "abstain", "reason": str(exc)}
                continue
            a, b = q["facts"]
            t, e, u, i = (q[x] for x in ("target", "update", "last", "world"))
            shortcut = affine(s, (a, b), t) or affine(s, (a, b, e, t), u)
            collision = any(
                s.values[x][i] in (s.values[y][i], s.denominator - s.values[y][i])
                for x, ys in ((t, (a, b)), (u, (a, b, e, t)))
                for y in ys
            )
            drops = audit(s, q)
            if min(map(min, drops)) <= 1:
                raise ArithmeticError("Evidence not necessary")
            row[mode] = {
                "state": "collision"
                if collision
                else "affine"
                if shortcut
                else "survives",
                "affine": shortcut,
                "actions": [s.labels[j] for j in (a, b, t, e, u)],
                "values": [s.values[j][i] for j in (a, b, t, e, u)],
                "den": s.denominator,
                "models": [s.worlds[j] for j in q["initial"]],
                "drops": drops,
            }
        outcomes.append(row)
    return {
        "summary": {
            m: Counter(r[m]["state"] for r in outcomes)
            for m in ("minimal", "contrast", "inverse")
        },
        "rows": outcomes,
    }


if __name__ == "__main__":
    print(json.dumps(study(), indent=2))

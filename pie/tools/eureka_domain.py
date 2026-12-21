"""Deliberately revealed stress test for coordinate dependence."""

import json

import sympy as s
from vce_pie.oracle.cofactor import allowed, extend
from vce_pie.oracle.eureka import invent, x, y


def transform(u, v):
    jac = s.Matrix([u, v]).jacobian([x, y])
    a, b = jac.inv() * s.Matrix([u * (1 - v), v * (u - 1)])
    return ("flow", s.expand(a), s.expand(b))


def run():
    rows = []
    for u, v in [
        (x, y),
        (x + 1, y + 1),
        (x + y, x - y),
        (2 * x + y + 1, x + 2 * y + 1),
        (3 * x + y, x + 3 * y),
    ]:
        flow = transform(u, v)
        row = {
            "coordinates": [str(u), str(v)],
            "law": list(map(str, flow)),
            "polynomial": list(map(str, invent((flow,)))),
        }
        for radius in (0, 1, 2, "direction"):
            solution = next(extend(flow, radius), None)
            if solution is None:
                row[str(radius)] = {"state": "abstain"}
                continue
            h, guards = solution
            if not allowed(guards, (2, 0 if u.has(y) else 1)):
                raise ArithmeticError("No positive witness")
            row[str(radius)] = {
                "state": "conditional",
                "h": str(h),
                "strictly_positive": list(map(str, guards)),
                "origin_allowed": allowed(guards, (0, 0)),
            }
        rows.append(row)
    return rows


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

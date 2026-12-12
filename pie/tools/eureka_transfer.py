"""Counterfactual transfer from displacement to cumulative probability."""

import json
from fractions import Fraction as F
from time import perf_counter

from vce_pie.oracle.jets import density, synthesize


def run():
    start = perf_counter()
    rows = []
    for n in (1, 3, 5, 9, 33, 101):
        points = [F(j, n) for j in range(n + 1)]
        for moments in (1, 3, 5):
            width, p = synthesize(F(1, 2), points, moments=moments)
            scale, delta = density(p, width)
            rows.append(
                {
                    "n": n,
                    "points": n + 1,
                    "moments": moments,
                    "radius": str(width),
                    "coefficients": list(map(str, p)),
                    "density_scale": str(scale),
                    "cdf_change": str(delta),
                    "degree": len(p) - 1,
                    "global_degree_lower_bound": 2 * len(points),
                    "max_position_bound": str(sum(map(abs, p))),
                }
            )
    return {"rows": rows, "seconds": round(perf_counter() - start, 4)}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

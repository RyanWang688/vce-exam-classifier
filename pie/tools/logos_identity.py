"""Post hoc comparison. Run under -I with only the student sheet reader."""

import json
import runpy
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path


def angle(u, v):
    def dot(a, b):
        return sum(i * j for i, j in zip(a, b, strict=True))

    return Fraction(dot(u, v) ** 2, dot(u, u) * dot(v, v))


def run():
    base = Path(__file__).resolve().parents[1]
    solve = runpy.run_path(str(base / "src/vce_pie/oracle/logos_verify.py"))["solve"]
    counts = Counter()
    levels = Counter()
    for blob in sorted((base.parent / "output/pdf/logos/student-only").glob("*.pdf")):
        r = solve(blob.read_bytes())
        u, v = r["factors"]
        z = angle(u, v)
        if z != (r["offset"] / r["radius"]) ** 2:
            raise ArithmeticError("Inconsistent harmonic reduction")

        def twist(t):
            return (3 * t[0] - 4 * t[1], 4 * t[0] + 3 * t[1])

        if angle(twist(v), twist(u)) != z:
            raise ArithmeticError("Rotation or factor swap")
        counts[str(z)] += 1
        levels[str(r["radius"])] += 1
    if sum(counts.values()) != 4 or "cc1_reader" in sys.modules:
        raise RuntimeError("Unexpected student challenge")
    return {"angle_squared": counts, "amplitude": levels, "common_proof_skeleton": 1}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

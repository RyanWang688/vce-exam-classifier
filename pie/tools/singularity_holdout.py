"""Internal post-freeze test. No corpus, paper or teacher access."""

import argparse
import hashlib
import json
import secrets
import subprocess
from itertools import product
from pathlib import Path
from random import Random

from vce_pie.oracle.singularity import induce

ROOT = Path(__file__).resolve().parents[2]


def evaluate(seed):
    rng = Random(seed)
    rows = []
    for i in range(24):
        # Product increment at a hidden step, in a new local coordinate scale.
        h = rng.choice([-9, -7, -5, -3, 2, 3, 4, 6, 8])
        k = rng.choice([-5, -2, 2, 3])
        nonlinear = i % 6 == 0

        def oracle(u, v, a, b, h=h, k=k, nonlinear=nonlinear):
            y = ((u + h * a) * (v + h * b) - u * v) // h
            return k * y + (a * a * b if nonlinear else 0)

        def sample(domain, count):
            return [
                (*x, oracle(*x))
                for x in rng.sample(list(product(domain, repeat=4)), count)
            ]

        train = sample(range(-2, 3), 16)
        validation = sample(range(3, 7), 8)
        test = sample(range(7, 13), 32)
        try:
            law = induce(train, validation)
        except ValueError:
            law = None
        except Exception as exc:
            raise RuntimeError("unexpected failure") from exc

        def score(op, test=test):
            return sum(op(*r[:4]) == r[4] for r in test)

        rows.append(
            {
                "step": h,
                "scale": k,
                "outside": nonlinear,
                "train": train,
                "validation": validation,
                "test": test,
                "exact": score(law) if law else None,
                "weights": list(map(str, law.weights)) if law else [],
                "continuous": score(lambda u, v, a, b: u * b + v * a),
                "finite": score(lambda u, v, a, b: u * b + v * a + a * b),
            }
        )
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()

    def git(*cmd):
        return subprocess.check_output(["git", "-C", str(ROOT), *cmd]).decode().strip()

    paths = [
        "pie/src/vce_pie/oracle/singularity.py",
        "pie/tools/singularity_holdout.py",
    ]
    if git("status", "--porcelain", "--", *paths):
        raise ValueError("freeze experiment and learner first")
    seed = args.seed if args.seed is not None else secrets.randbits(48)
    data = evaluate(seed)
    record = {"commit": git("rev-parse", "HEAD"), "seed": seed, "rows": data}
    raw = json.dumps(record, sort_keys=True).encode()
    with args.out.open("xb") as f:
        f.write(raw)
    print(seed, hashlib.sha256(raw).hexdigest())
    print(
        {
            key: sum(row[key] == 32 for row in data)
            for key in ("continuous", "finite", "exact")
        }
    )
    print("abstentions", [i for i, row in enumerate(data) if row["exact"] is None])


if __name__ == "__main__":
    main()

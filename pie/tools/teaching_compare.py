"""Synthetic freeze test. No retrieval or answer files. Use verify.py for pinned MIE."""

import argparse
import json
import os
import secrets
from pathlib import Path
from random import Random

import sympy as sp
from mie.math_semantic import parse_to_canonical_ir
from vce_pie.oracle.contrast import teach
from vce_pie.oracle.factor_evidence import Register, complete


def audit(matrix, ids):
    n = len(matrix)
    horizontal = [matrix[i] for i in ids]
    vertical = [[r[j] for r in matrix] for j in ids]
    withheld = [i for i in range(n) if i not in ids]
    try:
        candidate = complete(horizontal, vertical, ids, ids)
        predicted = [[candidate.predict(i, j) for j in withheld] for i in withheld]
    except ValueError:
        candidate = None
        predicted = None
    # Strong competing control. Exact pseudoinverse on the same cross.
    core = sp.Matrix([[r[j] for j in ids] for r in horizontal])
    ref = sp.Matrix(vertical).T * core.pinv() * sp.Matrix(horizontal)
    expected = [[matrix[i][j] for j in withheld] for i in withheld]
    if candidate:
        try:
            Register().admit(matrix, candidate, "internal", purpose="research-author")
            state = "verified"
        except ValueError:
            state = "rejected"
    else:
        state = "abstained"
    return {
        "cross": predicted == expected,
        "reference": ref.extract(withheld, withheld).tolist() == expected,
        "state": state,
    }


def run(seed):
    rng = Random(seed)
    results = []
    for k in range(1, 9):
        for _ in range(3):

            def factor(k=k):
                return sp.Matrix(12, k, [rng.randint(-3, 3) for _ in range(12 * k)])

            matrix = (factor() * factor().T).tolist()
            matrix = [list(map(int, r)) for r in matrix]
            ids = rng.sample(range(12), 6)
            results.append([k, audit(matrix, ids)])
    # Previously unobserved response tables. Search and greedy use exactly the same allowed interventions.
    pedagogical = []
    for _ in range(30):
        table = [[1] * 5] + [[rng.randrange(3) for _ in range(5)] for j in range(5)]
        # Constrain all interventions to a single change relative to the origin.
        inputs = [[0] * 5] + [[int(i == j) for i in range(5)] for j in range(5)]
        try:
            lesson = teach(inputs, table, seed)
        except ValueError:
            pedagogical.append([table, "abstain"])
            continue
        pool = [
            j
            for j, r in enumerate(inputs)
            if sum(a != b for a, b in zip(r, inputs[lesson.indices[0]])) == 1
        ]

        def count(ids, table=table, lesson=lesson):
            return len({tuple(table[i][m] for i in ids) for m in lesson.methods})

        picked = []
        for _ in lesson.indices[1:]:
            picked.append(
                max(
                    (j for j in pool if j not in picked),
                    key=lambda i, picked=picked, count=count: count([*picked, i]),
                )
            )
        pedagogical.append([table, lesson.indices, len(lesson.methods), count(picked)])
    examples = [
        "u b + a v",
        "m n + p q",
        "3 x + 5",
        "2 x + 7",
        "u/(u+v)",
        "u/(u+a)",
        r"\Pr (f(g(X))\le 1|g(f(X))\le 2)",
    ]
    parsed = [parse_to_canonical_ir(t) for t in examples]
    return {
        "seed": seed,
        "rank": results,
        "transfer": pedagogical,
        "mie": [[t, r.parse_ok, r.structural_hash] for t, r in zip(examples, parsed)],
    }


if __name__ == "__main__":
    if os.environ.get("ATHENA_STRICT_MIE") != "1":
        raise RuntimeError("use verify.py")
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--student", type=Path)
    args = ap.parse_args()
    report = run(args.seed if args.seed is not None else secrets.randbits(48))
    if args.student:
        # The only paper input is the visible gradient sheet. No generation metadata.
        import re
        import unicodedata

        import pymupdf

        with pymupdf.open(stream=args.student.read_bytes(), filetype="pdf") as doc:
            printed = unicodedata.normalize(
                "NFKC", " ".join(page.get_text() for page in doc)
            )
        m = re.search(
            r"For each case let (f\(x\) = [^,]+), (g\(x\) = [^,]+) and (H\(x\) = [^.]+)\.",
            printed,
        )
        if not m:
            raise ValueError("unsupported visible layout")
        report["printed"] = []
        for expr in m.groups():
            r = parse_to_canonical_ir(expr)
            report["printed"].append([expr, r.parse_ok, r.structural_hash])
        print(report["printed"])
    with args.out.open("x") as out:
        json.dump(report, out, indent=2)
    print(report["seed"], report["mie"])
    from collections import Counter

    print(Counter((r["state"], r["cross"], r["reference"]) for k, r in report["rank"]))
    print(
        Counter(
            "abstain" if len(r) == 2 else "tie" if r[2] == r[3] else "search"
            for r in report["transfer"]
        )
    )

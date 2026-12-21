"""Inverse design of minimal evidence for a specified estimand, in shadow mode."""

from functools import lru_cache
from itertools import combinations
from random import Random

import pymupdf
import sympy as s

from .inquiry import challenge
from .probes import propose, reduce_evidence

X = s.Symbol("x")
POOL = [(kind, i) for kind in ("f", "f'") for i in range(-2, 3)] + [
    ("I", a, b) for a, b in combinations(range(-2, 3), 2)
]


def label(op):
    return op[0] + "(" + ", ".join(map(str, op[1:])) + ")"


@lru_cache(maxsize=128)
def row(d, op):
    def apply(p):
        if op[0] == "I":
            return s.integrate(p, (X, *op[1:]))
        return (p if op[0] == "f" else p.diff(X)).subs(X, op[1])

    return s.ImmutableMatrix([[apply(X**k) for k in range(d + 1)]])


def candidates(pool, d, t, target, channels, inverse):
    yield from combinations(pool, d)
    if not inverse:
        return
    # Solve the missing measurement location in the annihilator of the
    # other d-1 measurements and the target. Restrict print complexity.
    for fixed in combinations(pool, d - 1):
        kinds = {p[0] for p in fixed}
        for kind in ("f", "f'"):
            if kinds | {kind} != set(channels):
                continue
            basis = s.Matrix.vstack(t, *(row(d, p) for p in fixed)).nullspace()
            if len(basis) != 1:
                continue
            polynomial = sum(v * X**i for i, v in enumerate(basis[0]))
            if kind == "f'":
                polynomial = polynomial.diff(X)
            if not polynomial:
                continue
            for x in sorted(s.Poly(polynomial, X).ground_roots()):
                if x.q == 1 or x.q > 12 or abs(x) > 2 or (kind, x) == target:
                    continue
                yield (*fixed, (kind, x))


def design(d, target, channels, seed, *, minimal=True, inverse=False):
    if (
        d not in (2, 3, 4)
        or target not in POOL
        or not channels
        or not set(channels) <= {"f", "f'", "I"}
    ):
        raise ValueError("Outside search domain")
    rng = Random(seed)
    pool = [p for p in POOL if p != target and p[0] in channels]
    rng.shuffle(pool)
    t = row(d, target)
    if not any(row(d, p)[0] for p in pool) and t[0]:
        raise ValueError("Constant shifts leave every observation unchanged")
    for n, ops in enumerate(candidates(pool, d, t, target, channels, inverse), 1):
        if n > 900:
            raise ValueError("Search budget reached")
        if set(channels) != {p[0] for p in ops}:
            continue
        a = s.Matrix.vstack(*(row(d, p) for p in ops))
        if a.col_join(t).det() != 0 or a.rank() != d:
            continue
        weights = a.T.gauss_jordan_solve(t.T)[0]
        if minimal and not all(weights):
            continue
        null = a.nullspace()[0]
        new = [p for p in POOL if (row(d, p) * null)[0]]
        rng.shuffle(new)
        extra, last = new[:2]
        full = a.col_join(row(d, extra))
        coeff = s.Matrix([rng.choice((-2, -1, 1, 2)) for _ in range(d + 1)])
        direction = null * s.ilcm(*(v.q for v in null))
        return {
            "ops": ops,
            "target": target,
            "extra": extra,
            "last": last,
            "coeff": coeff,
            "direction": direction,
            "weights": weights,
            "values": full * coeff,
            "answers": [str((row(d, p) * coeff)[0]) for p in (target, last)],
            "trials": n,
            "degree": d,
        }
    raise ValueError(
        "No solution in bounded inverse search"
        if inverse
        else "No solution on this grid"
    )


def page(lines):
    with pymupdf.open() as doc:
        p = doc.new_page(width=595, height=842)
        y = 72
        for i, line in enumerate(lines):
            size = 19 if i == 0 else 11
            font = "hebo" if i == 0 else "helv"
            if s_len(line, font, size) > 498 or y > 800:
                raise ValueError("Page overflow")
            if line:
                p.insert_text((48, y), line, fontsize=size, fontname=font, color=(0,))
            y += 52 if i == 0 else 29 if line else 18
        return doc.tobytes(no_new_id=True)


def s_len(line, font, size):
    return pymupdf.get_text_length(line, fontname=font, fontsize=size)


def student(q):
    facts = [
        f"{label(p)} = {v}"
        for p, v in zip((*q["ops"], q["extra"]), q["values"], strict=True)
    ]
    return page(
        [
            "Methods   /   Investigation",
            f"Let f be a real polynomial of degree at most {q['degree']}.",
            "I(a, b) denotes the definite integral of f(x) from a to b.",
            "",
            *facts[:-1],
            "",
            "(a) Give two different possible polynomials. Show your checks. [3]",
            "",
            f"(b) Determine {label(q['target'])} and prove that its value is unique. [3]",
            "",
            f"Now suppose also that {facts[-1]}.",
            f"(c) Find {label(q['last'])}. Explain why the new fact matters. [3]",
        ]
    )


def followup(q):
    facts = [
        (label(op), str(v)) for op, v in zip(q["ops"], q["values"][:-1], strict=True)
    ]
    probe = propose(q["degree"], facts, label(q["target"]), q["answers"][0])
    if "selected" not in probe:
        return ["Ask for the working. No discriminating follow-up found."]
    reduced = reduce_evidence(q["degree"], facts, probe)
    omit = reduced["removed"]
    cert = reduced.get("certificate", probe["certificate"])
    if cert["state"] != "ambiguous":
        raise ArithmeticError("Missing counterexample")
    return [
        "Exploratory follow-up after a correct (b). Simulated strategies only.",
        "Use only the initial facts"
        + (f", dropping {omit[0]} = {omit[1]}." if omit else "."),
        f"Is {probe['selected']['goal']} determined? Ask for two examples before inferring a strategy.",
        "Counterexamples in ascending powers of (x - 1), starting with the constant:",
        *[
            ", ".join(cert[k]["shifted"]) + "     gives     " + cert[k]["target"]
            for k in ("base", "other")
        ],
    ]


def teacher(q):
    def poly(c):
        return (
            str(s.expand(sum(v * X**i for i, v in enumerate(c))))
            .replace("**", "^")
            .replace("*", "")
        )

    w = ", ".join(map(str, q["weights"]))
    delta = q["direction"]

    def step(p):
        return (row(q["degree"], p) * delta)[0]

    return page(
        [
            "Methods   /   Marking notes",
            "Research draft     /     9 marks     /     Difficulty uncalibrated",
            "",
            "(a) Substitute each candidate into all initial facts.",
            "One solution p(x) = " + poly(q["coeff"]) + "   [1]",
            "Another is p(x) + h(x), where h(x) = " + poly(delta) + "   [1]",
            "Check that h gives zero for each original measurement.   [1]",
            "",
            "(b) In the order printed, multiply the measurements by",
            "(" + w + ") and add.   [1]",
            f"Check the identity on each power from 1 through x^{q['degree']}. Linearity extends it to f.   [1]",
            f"This gives {label(q['target'])} = {q['answers'][0]}.   [1]",
            "Alternative: eliminate coefficients. The initial equations have independent rows",
            f"(rank {q['degree']}); all solutions are p + t h. The target changes by zero.",
            "",
            f"(c) Before the update {label(q['last'])} = {q['answers'][1]} + ({step(q['last'])})t, so it varies.   [1]",
            f"The new condition gives ({step(q['extra'])})t = 0, hence t = 0.   [1]",
            f"Therefore {label(q['last'])} = {q['answers'][1]}.   [1]",
            "",
            *followup(q),
        ]
    )


def issue(q):
    data = student(q)
    proof = challenge(data)
    if [proof[k]["base"]["target"] for k in ("initial", "updated")] != q["answers"]:
        raise ArithmeticError("Challenger disagrees")
    # A matching number alone cannot certify the teacher's argument.
    a = s.Matrix.vstack(*(row(q["degree"], p) for p in q["ops"]))
    full = a.col_join(row(q["degree"], q["extra"]))
    if (
        a.T * q["weights"] != row(q["degree"], q["target"]).T
        or full * q["coeff"] != q["values"]
        or any(a * q["direction"])
        or not (full * q["direction"])[-1]
        or not (row(q["degree"], q["last"]) * q["direction"])[0]
    ):
        raise ArithmeticError("Invalid proof")
    return data, teacher(q), proof

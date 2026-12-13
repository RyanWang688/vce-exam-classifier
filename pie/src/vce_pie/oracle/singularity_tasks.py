"""Translate computed inverse certificates into two assessment settings."""

from fractions import Fraction
from itertools import product
from random import Random

import sympy as sp

from .logos_design import apply
from .singularity import (
    Calculus,
    X,
    acquire_operation,
    c,
    discrete,
    normal,
    primitives,
    s,
)
from .virtuoso import Question, frac, p


def mathtext(z):
    z = sp.sympify(z)
    if z in {s, c, X, sp.pi}:
        return {s: "sin(x)", c: "cos(x)", X: "x", sp.pi: "pi"}[z]
    if z.is_Rational:
        return frac(Fraction(z))
    if z.is_Add:
        return "".join(
            (" - " if t.could_extract_minus_sign() else " + " if i else "")
            + mathtext(-t if t.could_extract_minus_sign() else t)
            for i, t in enumerate(z.as_ordered_terms())
        ).strip()
    if z.could_extract_minus_sign():
        return "-" + mathtext(-z)
    if z.is_Mul:
        return " ".join(
            ("(" + mathtext(t) + ")" if t.is_Add else mathtext(t))
            for t in z.as_ordered_factors()
        )
    if z.is_Pow:
        if z.exp == sp.Rational(1, 2):
            return "sqrt(" + mathtext(z.base) + ")"
        if z.base in (s, c):
            return ("sin" if z.base == s else "cos") + f"^{z.exp} (x)"
        return f"({mathtext(z.base)})^({mathtext(z.exp)})"
    raise ValueError("unprintable expression")


def density(rules, a, b):
    result = primitives(rules, a, b, 1)
    if not result or len(result[0]) < 2:
        raise ValueError("no multi-term primitive")
    basis, proof, primitive = result
    engine = Calculus(rules, acquire_operation(rules.combine))
    derivs = [
        normal(apply(engine, u, 1)).as_expr() if u != X else sp.S.One for u in basis
    ]

    def at(x):
        return primitive.subs({s: sp.sin(x), c: sp.cos(x), X: x})

    mass = sp.simplify(at(sp.pi / 2) - at(0))
    tail = sp.simplify((at(sp.pi / 2) - at(sp.pi / 4)) / mass)
    if not (mass > 0 and 0 < tail < 1):
        raise ArithmeticError("normalisation")
    # Alternative numeric quadrature does not depend on the candidate primitive.
    import math

    def quad(end):
        dx = end / 4096
        return (
            sum(
                math.sin((i + 0.5) * dx) ** a * math.cos((i + 0.5) * dx) ** b
                for i in range(4096)
            )
            * dx
        )

    if (
        abs(float(mass) - quad(math.pi / 2)) > 1e-7
        or abs(float(tail) - (1 - quad(math.pi / 4) / quad(math.pi / 2))) > 1e-7
    ):
        raise ArithmeticError("quadrature")
    names = "ABC"[: len(basis)]
    fn = mathtext(s**a * c**b)
    form = " + ".join(name + " " + mathtext(z) for name, z in zip(names, basis))
    constants = ", quad ".join(
        name + "=" + frac(z) for name, z in zip(names, proof.coefficients)
    )
    labels = ", quad ".join(f"u_{i} (x)={mathtext(z)}" for i, z in enumerate(basis, 1))
    criteria = [f"$u_{i}'(x)={mathtext(z)}$." for i, z in enumerate(derivs, 1)]
    stem = f"Define the following functions.\n\n$ {labels}. $\n\nLet $F(x)={form}$, where the coefficients are real constants."
    q = Question(
        stem,
        [
            p(
                "Differentiate each of the given functions, simplifying your answers.",
                *criteria,
            ),
            p(
                f"Find the coefficients such that $F'(x)={fn}$ for all real $x$.",
                "Equate coefficients after using $sin^2 (x)+cos^2 (x)=1$.",
                f"Obtain ${constants}$.",
            ),
            p(
                f"The density of a random variable $T$ is $lambda {fn}$ for $0 <= x <= pi/2$ and zero elsewhere. Determine $lambda$.",
                f"$F(pi/2)-F(0)={mathtext(mass)}$.",
                f"Normalisation gives $lambda={mathtext(sp.simplify(1 / mass))}$.",
            ),
            p(
                "Find $Pr(T > pi/4)$ exactly. Show your working.",
                "Evaluate $lambda (F(pi/2)-F(pi/4))$.",
                f"Probability ${mathtext(tail)}$.",
            ),
        ],
        2,
        "Use the function $F$ from the preceding page.",
    )
    return q, {
        "powers": [a, b],
        "support": list(map(str, basis)),
        "weights": list(map(str, proof.coefficients)),
        "tail": str(tail),
        "numeric": [float(1 / mass), float(tail)],
    }


def step(u, v, a, b):
    return (u + a) * (v + b) - u * v


def ledger(seed):
    # Draw increments first. No target constructed by applying a known potential.
    op = acquire_operation(step)
    rng = Random(seed)
    cycle = (1, 2, 3, 0)
    for attempt in range(1, 121):
        atoms = [tuple(rng.sample(range(4), 4)) for _ in range(2)]
        if atoms[0] == atoms[1]:
            continue
        gains = [rng.choice((-4, -3, -2, -1, 1, 2, 3, 4)) for _ in range(3)]
        gains.append(-sum(gains))
        if not 1 <= abs(gains[-1]) <= 6:
            continue
        z = discrete(cycle, atoms, gains, op, 2)
        if (
            not z
            or len(z[0].support) != 2
            or max(abs(v) for v in z[0].coefficients) > 4
            or any(v.denominator > 4 for v in z[0].coefficients)
        ):
            continue
        proof, values = z
        pairs = [(0, 0), (0, 1), (1, 1)]
        basis = [
            tuple(atoms[i][x] * atoms[j][x] for x in range(4))
            for i, j in (pairs[n] for n in proof.support)
        ]
        deltas = [tuple(r[j] - v for j, v in zip(cycle, r)) for r in basis]
        i, j = next(
            (i, j)
            for i, j in product(range(4), repeat=2)
            if i < j and deltas[0][i] * deltas[1][j] != deltas[0][j] * deltas[1][i]
        )
        terms = [("u^2", "u v", "v^2")[n] for n in proof.support]

        def cells(row):
            return ",".join(f"[${v}$]" for v in row)

        data = ",".join(
            cells([name, *row]) for name, row in zip(["u", "v", "r"], [*atoms, gains])
        )
        table = "#table(columns:5,inset:7pt,[State],[1],[2],[3],[4]," + data + ")"
        intro = f"A game moves through states $1 -> 2 -> 3 -> 4 -> 1$ repeatedly. A player receives $r$ points on leaving a state. The two indicators $u$ and $v$ depend on the state.\n\n{table}\n\nA score function $P=A {terms[0]} + B {terms[1]}$ is required to increase by $r$ on each move, where an increase can be negative."

        def row(items):
            return ", ".join(map(frac, items))

        q = Question(
            intro,
            [
                p(
                    "For each term multiplying $A$ and $B$, list the changes on the four moves, starting at state 1.",
                    *(
                        f"Changes of ${term}$ are ${row(vals)}$."
                        for term, vals in zip(terms, deltas)
                    ),
                    lines=2,
                ),
                p(
                    "Determine $A$ and $B$. Verify that your values work on every move.",
                    f"Use the independent equations from states {i + 1} and {j + 1}.",
                    f"$A={frac(proof.coefficients[0])}, quad B={frac(proof.coefficients[1])}$.",
                    f"Scores ${row(values)}$ give the four changes in the table.",
                    lines=3,
                ),
                p(
                    "Starting at state 1, the player makes 203 moves. Find the total points gained and justify your answer.",
                    "Each full cycle gives zero. After three further moves the player reaches state 4.",
                    f"$P_4-P_1={frac(values[3] - values[0])}$ points. Accept direct summation of the first three rewards.",
                    lines=2,
                ),
            ],
        )
        return q, {
            "attempt": attempt,
            "atoms": atoms,
            "gains": gains,
            "weights": list(map(str, proof.coefficients)),
        }
    raise ValueError("reward search exhausted")

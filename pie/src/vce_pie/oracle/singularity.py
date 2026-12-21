"""Induce a bilinear operation on local changes, then synthesise sparse inverse programs."""

from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations, product

import sympy as sp

from .logos_design import apply, c, s


def unique(rows, rhs):
    a = sp.Matrix(rows)
    if a.rank() != a.cols:
        return None
    x, params = a.gauss_jordan_solve(sp.Matrix(rhs))
    if params.rows:
        return None
    return tuple(F(v) for v in x)


def features(u, v, a, b):
    return u * v, u * b, a * v, a * b


@dataclass(frozen=True)
class Operation:
    weights: tuple

    def __call__(self, u, v, a, b):
        return sum(w * z for w, z in zip(self.weights, features(u, v, a, b)))


def induce(samples, check):
    """Identify a map on two (value, change) pairs. Fail on rank loss or conflict."""
    if (
        not check
        or not samples
        or any(
            len(row) != 5 or not all(type(x) is int for x in row)
            for row in [*samples, *check]
        )
    ):
        raise ValueError("integer demonstrations and separate checks required")
    if {tuple(r[:4]) for r in samples} & {tuple(r[:4]) for r in check}:
        raise ValueError("overlapping examples")
    w = unique([features(*r[:4]) for r in samples], [r[4] for r in samples])
    if w is None:
        raise ValueError("non-identifiable")
    op = Operation(w)
    if any(op(*r[:4]) != r[4] for r in check):
        raise ValueError("counterexample")
    return op


def acquire_operation(oracle):
    def data(points):
        return [(*t, oracle(*t)) for t in points]

    return induce(data(product((0, 1), repeat=4)), data(product((-2, 3), repeat=4)))


@dataclass(frozen=True)
class Calculus:
    base: object
    combine: Operation

    def atom(self, op, k):
        return self.base.atom(op, k)


@dataclass(frozen=True)
class Certificate:
    support: tuple
    coefficients: tuple
    attempts: int


def sparse(columns, target, limit):
    """Find shortest exact representation. A witness row invalidates an incorrect fit."""
    if not any(target) or not columns or any(len(v) != len(target) for v in columns):
        raise ValueError("invalid response space")
    attempts = 0
    for width in range(1, min(limit, len(columns)) + 1):
        for support in combinations(range(len(columns)), width):
            attempts += 1
            rows = list(zip(*(columns[i] for i in support)))
            independent = sp.Matrix(rows).T.rref()[1]
            if len(independent) < width:
                continue
            weights = unique(
                [rows[i] for i in independent], [target[i] for i in independent]
            )
            if not all(weights):
                continue
            if all(
                sum(x * y for x, y in zip(row, weights)) == z
                for row, z in zip(rows, target)
            ):
                return Certificate(support, weights, attempts)
    return None


def normal(expr):
    # Quotient by sin² + cos² = 1. Canonical, including at the endpoints.
    return sp.Poly(sp.rem(sp.expand(expr), s**2 + c**2 - 1, s), s, c)


X = sp.Symbol("x")


def primitives(base, a, b, k, limit=3, repair=True):
    if base is None or min(a, b) < 0 or not 1 <= a + b <= 6 or k not in (1, 2, 3):
        raise ValueError("no evidence or unsupported brief")
    op = acquire_operation(base.audit().combine)
    engine = Calculus(base, op)
    goal = s**a * c**b
    powers = [s**i * c ** (n - i) for n in range(1, a + b + 1) for i in (0, 1)]
    outputs = [normal(apply(engine, v, k)) for v in powers]
    target = normal(goal)
    coords = sorted(set().union(*(p.monoms() for p in [*outputs, target])))

    def vector(p):
        return tuple(int(p.coeff_monomial(m)) for m in coords)

    proof = sparse(list(map(vector, outputs)), vector(target), limit)
    # Try the least additional basis element whose derivative is a missing constant.
    # This extension is permitted only after the periodic search fails.
    if proof is None and repair and (0, 0) in coords:
        unit = tuple(int(m == (0, 0)) for m in coords)
        proof = sparse([*map(vector, outputs), unit], vector(target), limit)
        powers.append(X)
    if proof is None:
        return None
    basis = tuple(powers[i] for i in proof.support)
    primitive = sum(sp.Rational(w) * p for w, p in zip(proof.coefficients, basis))
    # Different validation path: formal chain rule with standard derivatives.
    residual = (
        sp.diff(primitive, X)
        + k * (c * sp.diff(primitive, s) - s * sp.diff(primitive, c))
        - goal
    )
    if not normal(residual).is_zero:
        raise ArithmeticError("false primitive")
    return basis, proof, primitive


def increments(table, values):
    return tuple(values[j] - v for j, v in zip(table, values))


def discrete(table, atoms, target, op, limit=3):
    """Recover a potential from edge increments using candidate products."""
    if (
        not atoms
        or any(len(a) != len(table) for a in atoms)
        or sorted(table) != list(range(len(table)))
    ):
        raise ValueError("permutation and complete observations required")
    pairs = [(i, j) for i in range(len(atoms)) for j in range(i, len(atoms))]
    cols = []
    for i, j in pairs:
        u, v = atoms[i], atoms[j]
        cols.append(
            tuple(op(*r) for r in zip(u, v, increments(table, u), increments(table, v)))
        )
    proof = sparse(cols, target, limit)
    if not proof:
        return None
    values = tuple(
        sum(
            w * atoms[pairs[t][0]][x] * atoms[pairs[t][1]][x]
            for t, w in zip(proof.support, proof.coefficients)
        )
        for x in range(len(table))
    )
    if increments(table, values) != tuple(target):
        raise ArithmeticError("edge mismatch")
    return proof, values

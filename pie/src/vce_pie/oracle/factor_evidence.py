"""Finite author-side learner. Candidates are rational factors, never code."""

from dataclasses import dataclass
from fractions import Fraction as F
from hashlib import sha256


@dataclass(frozen=True)
class Factors:
    columns: tuple
    rows: tuple
    size: tuple

    def predict(self, i, j):
        if not (
            type(i) is type(j) is int
            and 0 <= i < self.size[0]
            and 0 <= j < self.size[1]
        ):
            raise ValueError("outside certified table")
        return sum((u[i] * v[j] for u, v in zip(self.columns, self.rows)), F(0))


def checked(matrix):
    if (
        not 2 <= len(matrix) <= 64
        or not 2 <= len(matrix[0]) <= 64
        or any(len(row) != len(matrix[0]) for row in matrix)
    ):
        raise ValueError("unsupported table")
    if any(
        type(z) not in (int, F)
        or abs(F(z).numerator) > 10**8
        or F(z).denominator > 10**8
        for row in matrix
        for z in row
    ):
        raise ValueError("unbounded or inexact value")
    return tuple(tuple(map(F, row)) for row in matrix)


def infer(matrix, limit=6):
    """Full-pivot residual cross approximation, exact on the observed Cartesian domain."""
    if type(limit) is not int or not 1 <= limit <= 8:
        raise ValueError("rank budget")
    target = checked(matrix)
    m, n = len(target), len(target[0])
    return complete(
        target, tuple(zip(*target)), tuple(range(m)), tuple(range(n)), limit
    )


def complete(horizontal, vertical, row_ids, col_ids, limit=6):
    """Skeleton interpolation from horizontal and transposed vertical strips only."""
    h, v = checked(horizontal), checked(vertical)
    m, n = len(v[0]), len(h[0])
    if type(limit) is not int or not 1 <= limit <= 8:
        raise ValueError("rank budget")
    for ids, lines, size in ((row_ids, h, m), (col_ids, v, n)):
        if (
            len(set(ids)) != len(lines)
            or len(ids) != len(lines)
            or any(type(i) is not int or not 0 <= i < size for i in ids)
        ):
            raise ValueError("strip coordinates")
    if any(
        h[i][x] != v[j][y] for i, y in enumerate(row_ids) for j, x in enumerate(col_ids)
    ):
        raise ValueError("conflicting intersection")
    top, left = list(map(list, h)), list(map(list, v))
    cols, rows = [], []
    for _ in range(limit):
        value, i, j = max(
            (abs(r[x]), i, j) for i, r in enumerate(top) for j, x in enumerate(col_ids)
        )
        if not value:
            break
        u = tuple(left[j])
        v = tuple(x / u[row_ids[i]] for x in top[i])
        cols.append(u)
        rows.append(v)
        for a, line in zip(row_ids, top):
            for b in range(n):
                line[b] -= u[a] * v[b]
        for b, line in zip(col_ids, left):
            for a in range(m):
                line[a] -= u[a] * v[b]
    if any(any(line) for line in top + left):
        raise ValueError("rank budget exhausted")
    return Factors(tuple(cols), tuple(rows), (m, n))


class Register:
    """Local session scope. Only finite research authoring calls can read a live rule."""

    def __init__(self):
        self._live = {}
        self._withdrawn = set()

    def admit(self, target, candidate, source, *, purpose):
        if purpose != "research-author" or type(candidate) is not Factors or not source:
            raise ValueError("scope")
        table = checked(target)
        if (
            candidate.size != (len(table), len(table[0]))
            or len(candidate.columns) != len(candidate.rows)
            or len(candidate.rows) > 8
        ):
            raise ValueError("shape")
        for axes, size in (
            (candidate.columns, len(table)),
            (candidate.rows, len(table[0])),
        ):
            if type(axes) is not tuple or any(
                type(axis) is not tuple
                or len(axis) != size
                or any(type(z) is not F for z in axis)
                for axis in axes
            ):
                raise ValueError("invalid factors")
        for i, row in enumerate(table):
            for j, w in enumerate(row):
                if candidate.predict(i, j) != w:
                    raise ValueError("counterexample")
        token = sha256(repr((source, table, candidate)).encode()).hexdigest()
        if token in self._withdrawn:
            raise ValueError("revoked")
        self._live[token] = candidate
        return token

    def revoke(self, token):
        self._live.pop(token)
        self._withdrawn.add(token)

    def read(self, token, i, j):
        return self._live[token].predict(i, j)

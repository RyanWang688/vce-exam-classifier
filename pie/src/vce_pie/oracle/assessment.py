"""Design for the difference between local and universal sufficiency."""

from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from itertools import combinations, permutations
from random import Random

import sympy as s

from .discovery import draws
from .genesis import POOL, label, row


def sets(mask):
    return [j for j in range(3) if mask & (1 << j)]


def letters(mask):
    return "".join("ABC"[i] for i in sets(mask)) or "-"


def frontier(bits):
    return tuple(
        i
        for i, good in enumerate(bits)
        if good and not any(bits[j] and j & i == j for j in range(i))
    )


@dataclass(frozen=True)
class Case:
    family: str
    size: int
    labels: tuple
    pair: int
    data: tuple
    answer: str
    universal: tuple

    @property
    def status(self):
        return (
            "open"
            if self.answer == "?"
            else "law"
            if self.universal[self.pair]
            else "exception"
        )

    @property
    def minimal(self):
        return frontier(self.universal)

    def identity(self, pointed=True):
        return canonical(self.universal, self.pair if pointed else 0)


@lru_cache(maxsize=1024)
def canonical(universal, pair):
    # Canonicalise the entire sufficient-subset lattice, not observed answers.
    forms = []
    for p in permutations(range(3)):

        def reorder(mask, p=p):
            return sum(1 << p[j] for j in sets(mask))

        forms.append(
            (
                tuple(universal[reorder(i)] for i in range(8)),
                next(i for i in range(8) if reorder(i) == pair) if pair else 0,
            )
        )
    return min(forms)


def conflicts(columns):
    # Each pair of models with different targets needs at least one separator.
    target = columns[-1]
    masks = set()
    for i, j in combinations(range(len(target)), 2):
        if target[i] != target[j]:
            masks.add(sum(1 << k for k, c in enumerate(columns[:-1]) if c[i] != c[j]))
    return tuple(all(m & b for b in masks) for m in range(8))


def rank_profile(rows):
    def sufficient(m):
        basis = [rows[i] for i in sets(m)]
        if not basis:
            return False
        a = s.Matrix.vstack(*basis)
        return a.rank() == a.col_join(rows[3]).rank()

    return tuple(sufficient(i) for i in range(8))


@lru_cache(maxsize=8)
def pool(seed):
    rng = Random(seed)
    result = {}

    def keep(case):
        key = (case.family, case.status, case.identity(), case.pair)
        if key not in result:
            result[key] = case

    for n in (7, 8):
        world = draws(n, 2, True)
        # Suppress re-labelled copies of the very same event.
        reps = list(dict.fromkeys(world.values))
        rng.shuffle(reps)
        for _ in range(110):
            cols = tuple(rng.sample(reps, 4))
            labels = tuple(world.labels[world.values.index(c)] for c in cols)
            profile = conflicts(cols)
            if not profile[7] or profile[0]:
                continue
            for m in (3, 5, 6):
                groups = {}
                for i in range(len(cols[-1])):
                    values = tuple(str(F(cols[k][i], n * n)) for k in sets(m))
                    groups.setdefault(values, []).append(cols[-1][i])
                for values, answers in groups.items():
                    if not 2 <= len(answers) <= 5:
                        continue
                    answer = (
                        str(F(answers[0], n * n)) if len(set(answers)) == 1 else "?"
                    )
                    if answer in values:
                        continue
                    keep(Case("cards", n, labels, m, values, answer, profile))
    # Three generic readings of a quadratic. Search for nontrivial two-reading proofs.
    subset = [op for op in POOL if all(abs(v) <= 2 for v in op[1:])]
    for _ in range(52):
        ops = rng.sample(subset, 4)
        rows = [row(2, p) for p in ops]
        bits = rank_profile(rows)
        if not bits[7] or any(bits[i] for i in (1, 2, 4)):
            continue
        coeff = s.Matrix(rng.sample([-3, -2, -1, 1, 2, 3], 3))
        vals = tuple(str((r * coeff)[0]) for r in rows)
        for m in (3, 5, 6):
            keep(
                Case(
                    "curve",
                    2,
                    tuple(map(label, ops)),
                    m,
                    tuple(vals[j] for j in sets(m)),
                    vals[3] if bits[m] else "?",
                    bits,
                )
            )
    return tuple(result.values())


def compare(q, r):
    if (
        r["domain"] != q.family
        or r["labels"] != list(q.labels)
        or r["pair"] != letters(q.pair)
        or r["facts"] != list(q.data)
        or r["status"] != q.status
        or r["value"] != q.answer
        or set(r["sufficient"]) != {letters(i) for i in range(8) if q.universal[i]}
    ):
        raise ArithmeticError("Published decision differs from design")


def render(q):
    from .sampling_page import page

    doc, _, put = page("Measurement decisions")
    if q.family == "curve":
        lines = [
            "Let f be a real polynomial of degree at most two.",
            "I(a, b) is the definite integral of f from a to b.",
            "Each reading below is exact.",
        ]
        tests = q.labels
    else:
        lines = [
            f"A bag contains {q.size} cards labelled 1, 2 or 3, with every label present.",
            "Two cards are drawn independently and uniformly with replacement.",
            "S is their sum, P their product and R the absolute difference. Readings are probabilities.",
        ]
        tests = [f"Pr({v})" for v in q.labels]
    for j, line in enumerate(lines):
        put(89 + 19 * j, line)
    for j, (letter, law) in enumerate(zip("ABCT", tests, strict=True)):
        put(172 + 23 * j, f"{letter} = {law}", 12, True, 66)
    a, b = letters(q.pair)
    put(282, f"An observer reports {a} = {q.data[0]} and {b} = {q.data[1]}.")
    put(
        322,
        "(a) Do these two values determine T? If so, give its value and justify uniqueness.",
    )
    put(
        342,
        "Otherwise, exhibit two admissible examples with different values of T.   [3]",
        left=63,
    )
    put(
        517,
        "(b) Start again without the reported values. Choose readings before their values are known.",
    )
    put(
        537,
        "Find every minimal subset of A, B and C that always determines T.   [4]",
        left=63,
    )
    put(
        557,
        "A subset is minimal if removing any one of its readings destroys that guarantee.",
        left=63,
    )
    put(
        577,
        "Prove both sufficiency and minimality. You may use systematic enumeration.",
        left=63,
    )
    data = doc.tobytes(no_new_id=True)
    doc.close()
    return data


def notes(q, r):
    from .sampling_page import page

    doc, _, put = page("Measurement decisions   /   Marking notes")

    def show(example):
        v, t = example
        return "(" + ", ".join(map(str, v)) + ") gives " + t

    lines = ["(a)   The reported values     /     3 marks"]
    if q.family == "curve":
        lines += [
            "Write f(x) = a + b(x - 1) + c(x - 1)^2. Triples below are (a, b, c).",
            "Apply each reading to the three basis functions. Reduce the two equations in a, b, c.",
            "The first solution and a unit change in the free parameter give the two rows below.",
        ]
    else:
        lines += [
            f"Enumerate positive counts (a, b, {q.size}-a-b). Count all {q.size**2} ordered pairs of physical cards.",
            "Divide the event counts by the total. The following rows pass both reported tests.",
        ]
    lines += [show(e) for e in r["local"]]
    lines += [
        "T is not determined."
        if r["value"] == "?"
        else f"T is determined and equals {r['value']}.",
        "[1] Set up admissible models.   [1] Complete proof or contrasting pair.   [1] Correct conclusion.",
        "(b)   The guarantee     /     4 marks",
    ]
    if q.family == "cards":
        lines += [
            "Group ALL triples by the chosen readings. Check whether T varies within any group.",
            "For each minimal choice below, every group has exactly one target value.",
        ]
        lines += [f"{g}   /   {v} distinct groups" for g, v in r["minimal"].items()]
    else:
        lines += [
            "For each choice below, the weights in letter order combine the readings to give T.",
            "Check each identity on the three basis functions. Linearity then proves it for every f.",
        ]
        lines += [g + "   /   weights " + ", ".join(v) for g, v in r["minimal"].items()]
    lines += [
        "Maximal failing choices. Each pair agrees on the indicated readings but differs on T."
    ]
    for g, v in r["maximal"].items():
        lines.append(f"{g or 'Empty'}   /   {show(v[0])}    and    {show(v[1])}")
    lines += [
        "All subsets of a failing choice fail. All supersets of a sufficient choice suffice.",
        "[1] List all minimal choices.   [1] Prove sufficiency.   [1] Give counterexamples.",
        "[1] Explain completeness. Accept equivalent proofs and avoid double penalties.",
        "Follow-up: Which part of your argument still works when the reported numbers change?",
    ]
    for i, line in enumerate(lines):
        put(88 + i * 27, line, 10, line.startswith(("(", "[1]")) and "marks" in line)
    data = doc.tobytes(no_new_id=True)
    doc.close()
    return data

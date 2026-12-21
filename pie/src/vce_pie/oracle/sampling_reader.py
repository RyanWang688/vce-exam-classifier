"""Local student-only challenger. Raster lattice, forward differences, periodic splines.
No author imports, reference solutions, symbolic engine or private inputs.
"""

import re
from fractions import Fraction as F
from itertools import product

import pymupdf


def require(b):
    if not b:
        raise ValueError("Unsupported or inconsistent student page")


def lattice(p):
    pix = p.get_pixmap(colorspace=pymupdf.csGRAY)
    raw, w = pix.samples, pix.stride

    def ink(i, j):
        return raw[j * w + i] < 73

    words = p.get_text("words")
    ys = {
        int(v): round(y1 - 6)
        for x0, _, _, y1, v, *_ in words
        if 95 < x0 < 121 and re.fullmatch(r"-?\d", v)
    }
    xs = {
        int(v): round((x0 + x1) / 2)
        for x0, y0, x1, _, v, *_ in words
        if 375 < y0 < 390 and v in "012"
    }
    require(set(ys) == set(range(-5, 6)) and set(xs) == {0, 1, 2})
    require(
        {ys[i] - ys[i + 1] for i in range(-5, 5)} == {19}
        and xs[1] - xs[0] == xs[2] - xs[1] == 135
    )
    marks = []
    for j in range(3):
        x = xs[j]

        def count(y, x=x):
            return sum(
                ink(a, b)
                for a in range(x - 5, x + 6)
                for b in range(y - 5, y + 6)
                if abs(b - ys[0]) > 1
            )

        candidates = [i for i, y in ys.items() if count(y) > 28]
        require(len(candidates) == 1)
        marks.append(candidates[0])
    # Extra ink between nodes is not a mathematical sample.
    require(
        not any(
            ink(i, j)
            for i in range(126, 467)
            for j in range(169, 377)
            if abs(j - ys[0]) > 1
            and not any(
                abs(i - xs[k]) <= 6 and abs(j - ys[v]) <= 6 for k, v in enumerate(marks)
            )
        )
    )
    return marks


def position(values):
    a, b, c = values
    d = F(c - 2 * b + a, 6)
    e = F(b - a, 2) - 3 * d
    return (F(0), F(a) - d - e, e, d)


def evaluate(p, goal):
    if goal == "mean":
        return sum(v / (i + 1) for i, v in enumerate(p))
    if goal == "position":
        return sum(v / 2**i for i, v in enumerate(p))
    return sum(i * p[i] / 2 ** (i - 1) for i in range(1, len(p)))


def bounded(goal, extra):
    # On each unit interval use u^2(1-u)^2 times a quadratic.
    # Matching endpoint values and slopes makes the periodic extension C1.
    for a, b, c in product(range(-6, 7), repeat=3):
        p = list(map(F, [0, 0, a, b - 2 * a, c - 2 * b + a, b - 2 * c, c]))
        if all(evaluate(p, item) == 0 for item in extra) and evaluate(p, goal):
            return {"coefficients": list(map(str, p)), "change": str(evaluate(p, goal))}
    raise ValueError("No independent perturbation")


def spline(goal, extra):
    # Rows are the three independent functionals on a periodic C1 patch.
    # A cross product produces a null direction for the other two.
    basis = [
        [F(0)] * (2 + j) + [F(1), F(-2), F(1)] + [F(0)] * (2 - j) for j in range(3)
    ]
    rows = [
        [evaluate(p, g) for p in basis]
        for g in ("mean", "position", "velocity")
        if g != goal
    ]
    a, b = rows
    coefficients = [
        a[(i + 1) % 3] * b[(i + 2) % 3] - a[(i + 2) % 3] * b[(i + 1) % 3]
        for i in range(3)
    ]
    p = [
        sum(c * q[j] for c, q in zip(coefficients, basis, strict=True))
        for j in range(7)
    ]
    require(sum(p) == sum(i * v for i, v in enumerate(p)) == p[0] == p[1] == 0)
    require(all(not evaluate(p, g) for g in extra) and evaluate(p, goal))
    return {"coefficients": list(map(str, p)), "change": str(evaluate(p, goal))}


def solve(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        require(len(doc) == 1)
        p = doc[0]
        require(
            not p.get_images() and not p.first_annot and len(p.get_drawings()) == 17
        )
        require(
            all(
                span["type"] == 0
                and span["opacity"] == 1
                and not any(span["color"])
                and p.rect.contains(span["bbox"])
                for span in p.get_texttrace()
            )
        )
        lines = p.get_text().strip().splitlines()
        require(
            lines[:5]
            == [
                "Mathematical Methods   /   Motion",
                "A cart moves on a straight track. Its position s(t) metres is differentiable for 0 <= t <= 3,",
                "where t is time in seconds and s(0) = 0. Define D(t) = s(t + 1) - s(t) for 0 <= t <= 2.",
                "D is a polynomial of degree at most two. The plotted observations are exact.",
                "Displacement D(t) in metres",
            ]
        )
        require(lines[5:20] == list(map(str, range(-5, 6))) + ["0", "1", "2", "t (s)"])
        heights = lattice(p)
    require(
        lines[20:22]
        == [
            "(a) Find D(t) and show how the observations determine its coefficients.   [3]",
            "(b) Suppose s is a polynomial. Find it and explain why it is unique.   [4]",
        ]
    )
    goals = {
        "position at t = 1/2": "position",
        "velocity at t = 1/2": "velocity",
        "mean position over the first second": "mean",
    }
    require(26 <= len(lines) <= 28)
    matched = re.fullmatch(
        r"\(c\) Find the (.+) for this polynomial model\.   \[2\]", lines[22]
    )
    require(matched and matched[1] in goals)
    goal = goals[matched[1]]
    require(
        lines[23:25]
        == [
            "(d) Drop the polynomial assumption on s. Keep all the initial conditions, including D(t).",
            "The velocity at every integer time still agrees with the model in (b).",
        ]
    )
    extra = []
    for line in lines[25:-1]:
        clause = re.fullmatch(r"The (.+) also agrees with \(b\)\.", line)
        require(clause and clause[1] in goals)
        extra.append(goals[clause[1]])
    require(len(set(extra + [goal])) == 1 + len(extra))
    require(
        lines[-1]
        == "Must the answer to (c) stay the same? Prove it or construct a counterexample.   [4]"
    )
    p = position(heights)
    answer = evaluate(p, goal)
    alternatives = []
    for i in range(3):
        other = heights.copy()
        other[i] += 1 if heights[i] < 5 else -1
        value = evaluate(position(other), goal)
        require(value != answer)
        alternatives.append([other, str(value)])
    return {
        "heights": heights,
        "coeffs": list(map(str, p)),
        "goal": goal,
        "extra": extra,
        "answer": str(answer),
        "countermodel": spline(goal, extra),
        "deletions": alternatives,
    }

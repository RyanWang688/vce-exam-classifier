"""Render a continuous density investigation from a local moment certificate."""

from fractions import Fraction as F
from itertools import pairwise
from random import Random

from .density_read import challenge
from .jets import integral, jet, synthesize
from .sampling_page import page


def problem(seed, samples):
    sites = sorted({F(0), F(1), *samples})
    if sites[0] != 0 or sites[-1] != 1:
        raise ValueError("采样点必须在 [0,1] 内。")
    rng = Random(seed)
    gaps = list(pairwise(sites))
    rng.shuffle(gaps)
    a, b = max(gaps, key=lambda gap: gap[1] - gap[0])
    c = (a + b) / 2
    r, p = synthesize(c, sites, moments=3)
    if r < F(1, 10):
        raise ValueError("采样过密，现有图幅无法清楚表示曲线。")
    g = [v / r for v in p]
    return c, r, g, rng.choice((-1, 1))


def student(c, r, g, sign):
    doc, p, text = page("Mathematical Methods   /   Probability densities")
    polynomial = "u" + "".join(
        f" {'+' if v > 0 else '-'} {abs(int(v))}u^{i}"
        for i, v in enumerate(g)
        if v and i > 1
    )
    if g[0] or g[1] != 1 or any(v.denominator != 1 for v in g):
        raise ValueError("Non-integral profile")
    text(84, f"Let c = {c}, r = {r} and u = (x - c)/r. Define g(u) = {polynomial}.")
    text(
        103,
        "For 0 <= x <= 1, let f(x) = 1 + k g(u) if |u| <= 1, and f(x) = 1 otherwise.",
    )
    text(
        122,
        "Outside [0, 1], f(x) = 0. The constant k is either 1 or -1. The graph shows f on [0, 1].",
    )
    text(141, "You may assume that |g(u)| <= 1 on [-1, 1].")
    for j in range(5):
        y = 285 - 48 * (j - 2)
        text(y + 3, f"{0.8 + 0.1 * j:.1f}", 9, left=69)
        p.draw_line((97, y), (497, y), color=(0.67,), width=0.6)
        x = 97 + 100 * j
        text(402, str(F(j, 4)), 9, left=x - 4)
        p.draw_line((x, 189), (x, 381), color=(0.7,), width=0.55)
    text(175, "f(x)", 10, True, 69)
    text(403, "x", 10, True, 518)
    trace = []
    for i in range(801):
        u = (F(i, 800) - c) / r
        value = jet(g, u, 0) if abs(u) <= 1 else 0
        trace.append((97 + i / 2, 285 - 480 * float(sign * value)))
    p.draw_polyline(trace, color=(0,), width=1.6)
    text(
        444,
        "(a) Use the graph to find k. Justify your answer by the slope at x = c.   [2]",
    )
    text(511, "(b) Show that f is a probability density.   [2]")
    text(
        581,
        "(c) For X with density f, calculate E(X) and Var(X). Show your working.   [4]",
    )
    text(666, "(d) Find Pr(X <= c) exactly.   [2]")
    text(
        736,
        "(e) Could the other value of k give the same mean and variance but a different",
    )
    text(754, "      probability in (d)? Justify your conclusion.   [2]")
    data = doc.tobytes(no_new_id=True)
    doc.close()
    return data


def publish(seed, samples=()):
    c, r, g, k = problem(seed, samples)
    data = student(c, r, g, k)
    record = challenge(data)
    area = integral(g, -1, 0)
    if (
        record["k"] != k
        or record["cdf"] != str(c + k * r * area)
        or record["alternative"] != str(c - k * r * area)
    ):
        raise ArithmeticError("Visible probability differs")
    doc, _, text = page("Density   /   Worked solution and marking")
    terms = " ".join(f"{v / (i + 2)}" for i, v in enumerate(g) if v)
    lines = [
        "Development investigation     /     12 marks     /     Difficulty uncalibrated",
        f"(a) At x = c the curve is {'increasing' if k == 1 else 'decreasing'}.   [1]",
        f"Since g'(0) = 1, the slope there is k/r. Hence k = {k}.   [1]",
        "(b) The given bound makes f nonnegative everywhere.   [1]",
        "Substitute x = c + ru. The extra mass is kr times the integral of odd g from -1 to 1, zero.   [1]",
        "(c) Write J(n) for the integral of u^n g(u) from -1 to 1. Oddness gives J(0) = J(2) = 0.",
        f"Integrate u g(u) on [0,1]. Its term contributions are {terms}. Hence J(1) = 0.   [1]",
        "The change to the mean is kr[c J(0) + r J(1)] = 0. Hence E(X) = 1/2.   [1]",
        "The change to E(X^2) is kr[c^2 J(0) + 2cr J(1) + r^2 J(2)] = 0.   [1]",
        "Therefore Var(X) = 1/3 - (1/2)^2 = 1/12.   [1]",
        f"(d) The extra mass up to c is kr times the integral of g from -1 to 0, which is kr({area}).   [1]",
        f"Add the baseline area c to obtain {record['cdf']}.   [1]",
        "(e) Yes. The three zero integrals did not depend on k.   [1]",
        f"Changing the sign gives {record['alternative']} instead.   [1]",
        "Alternative: take the difference of the two densities first and compare its moments.",
        "Ask why matching two moments cannot determine every probability.",
    ]
    for j, line in enumerate(lines):
        text(94 + 39 * j, line, 10.15, j == 0)
    notes = doc.tobytes(no_new_id=True)
    doc.close()
    return data, notes, record

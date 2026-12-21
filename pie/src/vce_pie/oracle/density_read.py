"""Evaluate both signs from printed math and compare the raster to each."""

import re
from fractions import Fraction as F
from math import comb

import pymupdf


def require(condition):
    if not condition:
        raise ValueError("Unresolved density or plot")


def challenge(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        require(len(doc) == 1)
        p = doc[0]
        require(
            not p.first_annot and not p.get_images() and len(p.get_drawings()) == 11
        )
        require(
            all(
                t["type"] == 0
                and t["opacity"] == 1
                and not any(t["color"])
                and p.rect.contains(t["bbox"])
                for t in p.get_texttrace()
            )
        )
        lines = p.get_text().strip().splitlines()
        require(lines[0] == "Mathematical Methods   /   Probability densities")
        m = re.fullmatch(
            r"Let c = (\d+/\d+), r = (\d+/\d+) and u = \(x - c\)/r\. Define g\(u\) = u((?: [+-] \d+u\^\d)+)\.",
            lines[1],
        )
        require(m)
        c, r = F(m[1]), F(m[2])
        require(0 < r <= min(c, 1 - c))
        terms = [(1, 1)] + [
            (int(a), int(n))
            for a, n in re.findall(r"([+-]\d+)u\^(\d)", m[3].replace(" ", ""))
        ]
        require(
            lines[2:5]
            == [
                "For 0 <= x <= 1, let f(x) = 1 + k g(u) if |u| <= 1, and f(x) = 1 otherwise.",
                "Outside [0, 1], f(x) = 0. The constant k is either 1 or -1. The graph shows f on [0, 1].",
                "You may assume that |g(u)| <= 1 on [-1, 1].",
            ]
        )
        require(
            lines[5:17]
            == [
                "0.8",
                "0",
                "0.9",
                "1/4",
                "1.0",
                "1/2",
                "1.1",
                "3/4",
                "1.2",
                "1",
                "f(x)",
                "x",
            ]
        )
        require(
            lines[17:]
            == [
                "(a) Use the graph to find k. Justify your answer by the slope at x = c.   [2]",
                "(b) Show that f is a probability density.   [2]",
                "(c) For X with density f, calculate E(X) and Var(X). Show your working.   [4]",
                "(d) Find Pr(X <= c) exactly.   [2]",
                "(e) Could the other value of k give the same mean and variance but a different",
                "      probability in (d)? Justify your conclusion.   [2]",
            ]
        )
        words = p.get_text("words")
        for j in range(5):
            require(
                any(
                    z[4] == f"{0.8 + 0.1 * j:.1f}"
                    and abs(z[0] - 69) < 1
                    and abs(z[3] - 6 - (381 - 48 * j)) < 2
                    for z in words
                )
            )
            require(
                any(
                    z[4] == str(F(j, 4))
                    and abs(z[0] - (93 + 100 * j)) < 1
                    and abs(z[3] - 405) < 2
                    for z in words
                )
            )
        pix = p.get_pixmap(colorspace=pymupdf.csGRAY)
        data = pix.samples
        w = pix.stride

    def g(u):
        return sum(a * u**n for a, n in terms)

    # Certify the printed bound on all of [-1,1] by exact interval bounds.
    for i in range(-128, 128):
        lo, hi = F(i, 128), F(i + 1, 128)
        bounds = [sorted((a * lo**n, a * hi**n)) for a, n in terms]
        require(
            sum(pair[0] for pair in bounds) >= -1
            and sum(pair[1] for pair in bounds) <= 1
        )
    require(sum(a for a, n in terms if n == 1) == 1)

    # Evaluate in x coordinates rather than integrating the author's moment formula.
    def area(left, right, m):
        return sum(
            F(a * comb(n, j), m + j + 1)
            * (-c) ** (n - j)
            * (right ** (m + j + 1) - left ** (m + j + 1))
            / r**n
            for a, n in terms
            for j in range(n + 1)
        )

    require(all(area(c - r, c + r, j) == 0 for j in range(3)))
    delta = area(c - r, c, 0)
    require(delta)
    pixels = []
    for i in range(98, 496):
        col = [j for j in range(164, 392) if data[j * w + i] < 85]
        require(col)
        u = (F(2 * (i - 97) + 1, 800) - c) / r
        pixels.append(
            ((min(col) + max(col) + 1) / 2, float(g(u)) if abs(u) <= 1 else 0)
        )
    errors = {
        k: max(abs(obs - (285 - 480 * k * v)) for obs, v in pixels) for k in (-1, 1)
    }
    valid = [k for k, e in errors.items() if e <= 3]
    require(len(valid) == 1)
    k = valid[0]
    return {
        "k": k,
        "cdf": str(c + k * delta),
        "alternative": str(c - k * delta),
        "errors": errors,
    }

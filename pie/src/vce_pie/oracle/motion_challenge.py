"""Student-only challenger. Recover rendered points, integrate segments and exhibit certificates."""

import re
from fractions import Fraction as F
from itertools import pairwise, product

import pymupdf


def require(b):
    if not b:
        raise ValueError("Unsupported or inconsistent printed task")


def graph(p, ts):
    require(
        len(ts) in (9, 11)
        and ts[0] == 0
        and all(b - a in (1, 2) for a, b in pairwise(ts))
    )
    require(all(ts[i] + ts[i + 2] == 2 * ts[i + 1] for i in range(0, len(ts) - 2, 2)))
    pix = p.get_pixmap(colorspace=pymupdf.csGRAY)
    raw = pix.samples

    def dark(x, y):
        return raw[round(y) * pix.stride + round(x)] < 90

    # Derive the axes from printed tick positions and check their spacing.
    words = p.get_text("words")
    xs = {
        int(w[4]): (w[0] + w[2]) / 2
        for w in words
        if 308 < w[1] < 322 and w[4].isdigit()
    }
    ys = {
        int(w[4]): w[3] - 5.7
        for w in words
        if 58 < w[0] < 68 and w[4].lstrip("-").isdigit()
    }
    require(set(xs) == set(ts) and set(ys) == set(range(-5, 6)))
    require(all(abs(x - (86 + 430 * t / ts[-1])) < 1 for t, x in xs.items()))
    require(all(abs(y - (225 - 16 * v)) < 0.6 for v, y in ys.items()))
    drawings = p.get_drawings()
    require(len(drawings) == 12 + 2 * len(ts))
    traces = [d for d in drawings if len(d["items"]) == len(ts) - 1]
    require(len(traces) == 1 and traces[0]["stroke_opacity"] == 1)
    points = []
    for i, t in enumerate(ts):
        x = 86 + 430 * t / ts[-1]
        hits = [
            v
            for v in ys
            if sum(dark(x + j, ys[v] + k) for j, k in product(range(-2, 3), repeat=2))
            >= 16
        ]
        require(len(hits) == 1 and (hits[0] == 0) == (i % 2 == 0))
        points.append((x, 225 - 16 * hits[0], hits[0]))
    for item, (x, y, _), (u, v, _) in zip(
        traces[0]["items"], points[:-1], points[1:], strict=True
    ):
        require(
            item[0] == "l"
            and abs(item[1].x - x)
            + abs(item[1].y - y)
            + abs(item[2].x - u)
            + abs(item[2].y - v)
            < 0.05
        )
        for k in range(1, 10):
            a = x + (u - x) * k / 10
            b = y + (v - y) * k / 10
            require(any(dark(a + j, b + l) for j, l in product((-1, 0, 1), repeat=2)))
    half = [
        F((b - a) * (u[2] + v[2]), 2)
        for (a, b), (u, v) in zip(pairwise(ts), pairwise(points), strict=True)
    ]
    return [int(a + b) for a, b in zip(half[::2], half[1::2], strict=True)]


def certify(x, rows):
    signs = tuple(1 if a > 0 else -1 for a in x)
    for w in product(range(-3, 4), repeat=len(rows)):
        if all(
            sum(a * b for a, b in zip(w, col, strict=True)) == s
            for s, col in zip(signs, zip(*rows, strict=True), strict=True)
        ):
            return w, None
    for d in product((-1, 0, 1), repeat=len(x)):
        if not all(a * (a + b) > 0 for a, b in zip(x, d, strict=True)):
            continue
        if all(
            sum(a * b for a, b in zip(d, v, strict=True)) == 0 for v in rows
        ) and sum(abs(a + b) - abs(a) for a, b in zip(x, d, strict=True)):
            return None, d
    raise ValueError("No proof or refutation within budget")


def solve(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        require(len(doc) == 1)
        p = doc[0]
        require(not p.rotation and not p.get_images() and not p.first_annot)
        require(
            all(
                t["type"] == 0
                and not any(t["color"])
                and t["opacity"] == 1
                and p.rect.contains(t["bbox"])
                for t in p.get_texttrace()
            )
        )
        lines = p.get_text().strip().splitlines()
        require(
            lines[:3]
            == [
                "Mathematical Methods   /   Motion and measurement",
                "A cart moves on a straight track. The graph shows velocity v (m/s) against time t (s).",
                "Each straight segment joins the marked points. Give exact answers and show your reasoning.",
            ]
        )
        require(lines[3:16] == [*map(str, range(-5, 6)), "v", "t"])
        require(len(lines) in (39, 41))
        ticks = tuple(map(int, lines[16:-14]))
        x = graph(p, ticks)
    times = ticks[::2]
    a, b, c, *tail = lines[-14:]
    first = re.fullmatch(
        r"\(a\) Find the (average velocity|displacement) of the cart from t = (\d+) to t = (\d+)\.   \[([12])\]",
        a,
    )
    second = re.fullmatch(
        r"\(b\) Find the (average velocity|displacement) of the cart over the whole trip\.   \[([12])\]",
        b,
    )
    third = re.fullmatch(
        r"\(c\) Find the (mean speed of|total distance travelled by) the cart over the whole trip\.   \[([12])\]",
        c,
    )
    require(first and second and third)
    require(
        tail[:7]
        == [
            "A second run has the same vertex times, zero velocities and signs between stops.",
            "Its nonzero vertex heights may vary. The graph is still linear between consecutive vertices.",
            "Only the two results in (a) and (b) are known to be unchanged.",
            "(d) Must the total distance be unchanged? Prove your answer or give a counterexample.   [3]",
            "(e) One extra reading records the displacement over a chosen time interval.",
            "Which of these readings, taken individually, would always determine the total distance?",
            "Justify each decision. The extra reading need not equal its first-run value.   [3]",
        ]
    )
    require(tail[-1] == "Research draft     /     Use separate working paper")
    flags = (
        first[1] == "average velocity",
        second[1] == "average velocity",
        third[1] == "mean speed of",
    )
    marks = (int(first[4]), int(second[2]), int(third[2]))
    logged = int(first[2]), int(first[3])

    def row(u, v):
        require(u < v and u in times and v in times)
        return tuple(int(u <= t < v) for t in times[:-1])

    matrix = [row(0, times[-1]), row(*logged)]
    require(certify(x, matrix)[1])
    choices = []
    checks = []
    for k, line in zip("ABC", tail[7:10], strict=True):
        m = re.fullmatch(k + r"   \[(\d+), (\d+)\] seconds", line)
        require(m)
        extra = int(m[1]), int(m[2])
        choices.append(extra)
        checks.append(certify(x, [*matrix, row(*extra)]))
    require(len(set(choices)) == 3)
    valid = tuple(i for i, z in enumerate(checks) if z[0])
    require(0 < len(valid) < 3)
    vals = [
        sum(a * b for a, b in zip(matrix[1], x, strict=True)),
        sum(x),
        sum(map(abs, x)),
    ]
    answers = tuple(
        F(v, t if flag else 1)
        for v, t, flag in zip(
            vals, [logged[1] - logged[0], times[-1], times[-1]], flags, strict=True
        )
    )
    return {
        "times": times,
        "x": x,
        "log": logged,
        "flags": flags,
        "marks": marks,
        "answers": answers,
        "choices": tuple(choices),
        "checks": checks,
        "valid": valid,
    }

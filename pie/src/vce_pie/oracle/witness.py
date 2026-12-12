"""Student-page only. Enumerate physical cards, not symbolic multiplicities."""

import re
from collections import Counter
from fractions import Fraction as F
from functools import lru_cache
from itertools import permutations, product
from math import prod

import pymupdf


@lru_cache(maxsize=16)
def enumerate_bags(n, k, replace):
    result = {}
    for a in range(1, n - 1):
        for b in range(1, n - a):
            c = n - a - b
            cards = [1] * a + [2] * b + [3] * c
            sequences = product(cards, repeat=k) if replace else permutations(cards, k)
            count = Counter()
            total = 0
            for labels in sequences:
                total += 1
                count[f"S = {sum(labels)}"] += 1
                count[f"P = {prod(labels)}"] += 1
                count[f"R = {max(labels) - min(labels)}"] += 1
            result[a, b, c] = {key: F(v, total) for key, v in count.items()}
    return result


def larger_bag(n, k, facts, target, current):
    """A bounded search for a printable counterexample. Failure proves nothing."""
    paths = {}
    for word in product(range(3), repeat=k):
        for name, val in (
            ("S", sum(word) + k),
            ("P", prod(i + 1 for i in word)),
            ("R", max(word) - min(word)),
        ):
            paths.setdefault(f"{name} = {val}", []).append(word)

    def mass(w, event):
        return sum(prod(w[i] for i in word) for word in paths[event])

    for scale in (2, 3, 4):
        total = n * scale
        den = total**k
        for a in range(1, total - 1):
            for b in range(1, total - a):
                w = (a, b, total - a - b)
                if all(
                    mass(w, event) * v.denominator == den * v.numerator
                    for event, v in facts
                ):
                    v = F(mass(w, target), den)
                    if v != current:
                        return {"counts": w, "answer": str(v), "scale": scale}
    return None


def require(condition):
    if not condition:
        raise ValueError("Incomplete or inconsistent printed evidence")


def match(pattern, line):
    result = re.fullmatch(pattern, line)
    require(result)
    return result.groups()


def table(p, lines):
    a, b = match(
        r"The disc selects the row for Pr\(([SPR] = \d+)\) and the column for Pr\(([SPR] = \d+)\)\.",
        lines[4],
    )
    # Measure the actual raster. No stored drawing IDs, answer or generator layout.
    pix = p.get_pixmap(colorspace=pymupdf.csGRAY)

    pixels, stride = pix.samples, pix.stride

    def black(x, y):
        return pixels[y * stride + x] < 205

    vertical = [
        x
        for x in range(20, pix.width - 20)
        if sum(black(x, y) for y in range(215, 335)) > 85
    ]
    horizontal = [
        y
        for y in range(213, 341)
        if sum(black(x, y) for x in range(40, pix.width - 40)) > 240
    ]

    def collapse(values):
        return [x for j, x in enumerate(values) if j == 0 or x > values[j - 1] + 1]

    xs, ys = collapse(vertical), collapse(horizontal)
    require(len(xs) == len(ys) == 4)
    rows = {}
    cols = {}
    for x, y, x1, y1, word, *_ in p.get_text("words"):
        if ys[0] < y < ys[-1] and x1 < xs[0]:
            r = sum(v < (y + y1) / 2 for v in ys) - 1
            require(r not in rows)
            rows[r] = F(word)
        if xs[0] < x < xs[-1] and ys[0] - 30 < y < ys[0]:
            c = sum(v < (x + x1) / 2 for v in xs) - 1
            require(c not in cols)
            cols[c] = F(word)
    require(set(rows) == set(cols) == {0, 1, 2})
    require(all(0 <= axis[0] < axis[1] < axis[2] <= 1 for axis in (rows, cols)))
    marks = []
    for r, c in product(range(3), repeat=2):
        x, y = (xs[c] + xs[c + 1]) // 2, (ys[r] + ys[r + 1]) // 2
        ink = sum(
            black(i, j)
            for i in range(xs[c] + 3, xs[c + 1] - 2)
            for j in range(ys[r] + 3, ys[r + 1] - 2)
        )
        if ink:
            require(100 <= ink <= 165 and black(x, y))
            marks.append((r, c))
    require(len(marks) == 1)
    r, c = marks[0]
    return [(a, rows[r]), (b, cols[c])], list(product(rows.values(), cols.values()))


def read(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        require(len(doc) == 1)
        p = doc[0]
        require(not p.first_annot and not p.get_images() and not p.rotation)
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
            len(lines) >= 9 and lines[0] == "Mathematical Methods   /   Probability"
        )
        n = int(
            match(
                r"A bag contains ([7-9]|1[0-5]) cards labelled 1, 2 or 3\. Each label occurs at least once\.",
                lines[1],
            )[0]
        )
        k, rule = match(
            r"Draw ([23]) cards at random, one at a time, (with|without) replacement\. Each available card is equally likely\.",
            lines[2],
        )
        require(
            lines[3]
            == "Let S be the sum, P the product and R the largest minus the smallest label drawn."
        )
        require(
            lines[4]
            == "Write (a, b, c) for the numbers of cards labelled 1, 2 and 3 respectively."
        )
        visual = lines[5].startswith("The disc")
        if visual:
            facts, cells = table(p, lines[1:])
            require(len(p.get_drawings()) == 9)
            tasks = lines[12:]
        else:
            require(not p.get_drawings())
            facts = []
            for line in lines[5:7]:
                key, v = match(r"Pr\(([SPR] = \d+)\) = (\d+/\d+)", line)
                facts.append((key, F(v)))
            tasks = lines[7:]
    require(len(tasks) in (2, 3, 4))
    items = [
        match(r"\(" + chr(97 + j) + r"\) (.+)   \[3\]", line)[0]
        for j, line in enumerate(tasks)
    ]
    if len(items) > 2:
        require(
            items[0]
            == "List all possible triples (a, b, c). Prove that your list is complete."
        )
    t = match(
        r"Determine Pr\(([SPR] = \d+)\)\. Show why the value is forced\.",
        items[int(len(items) > 2)],
    )[0]
    e, v, u = match(
        r"Suppose also that Pr\(([SPR] = \d+)\) = (\d+/\d+)\. Find Pr\(([SPR] = \d+)\) and justify it\.",
        items[-1],
    )
    if len(items) == 4:
        require(
            items[2]
            == f"Is Pr({u}) determined so far? Justify your answer with examples."
        )
    updated = [*facts, (e, F(v))]
    universe = enumerate_bags(n, int(k), rule == "with")

    def possible(givens):
        return [
            w
            for w, row in universe.items()
            if all(row.get(key, 0) == value for key, value in givens)
        ]

    before = possible(facts)
    after = possible(updated)

    def values(worlds, key):
        return {universe[w].get(key, 0) for w in worlds}

    require(
        len(before) > 1
        and len(after) == 1
        and len(values(before, t)) == 1
        and len(values(before, u)) > 1
    )
    alternative_cell = None
    if visual:
        for x, y in cells:
            proposal = [(facts[0][0], x), (facts[1][0], y)]
            original = possible(proposal)
            later = possible(proposal + [updated[-1]])
            if (
                len(values(original, t)) == 1
                and values(original, t) != values(before, t)
                and len(values(later, u)) == 1
            ):
                alternative_cell = {
                    "row": str(x),
                    "column": str(y),
                    "world": later[0],
                    "value": str(universe[later[0]].get(t, 0)),
                }
                if len(values(original, u)) > 1:
                    break
        require(alternative_cell)
    proof = []
    for constraints, key in ((facts, t), (updated, u)):
        for i in range(len(constraints)):
            variants = possible(constraints[:i] + constraints[i + 1 :])
            alternative = next(
                (
                    w
                    for w in variants
                    if universe[w].get(key, 0) != universe[after[0]].get(key, 0)
                ),
                None,
            )
            require(alternative)
            proof.append(
                (
                    constraints[i][0],
                    key,
                    alternative,
                    str(universe[alternative].get(key, 0)),
                )
            )
    return {
        "other_cell": alternative_cell,
        "extension": larger_bag(n, int(k), facts, t, universe[after[0]][t])
        if rule == "with"
        else None,
        "initial": before,
        "updated": after[0],
        "answers": tuple(str(universe[after[0]].get(key, 0)) for key in (t, u)),
        "deletions": proof,
        "parts": len(tasks),
        "visual": visual,
        "events": [facts[0][0], facts[1][0], t, e, u],
    }

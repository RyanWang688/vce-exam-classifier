"""Restricted derivative-table compiler. No answer files, OCR service or CAS differentiation."""

import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from math import factorial

from .exam_learning import authorised


def require(value):
    if not value:
        raise ValueError("Unsupported formula or conflicting evidence")


def runs(flags):
    starts = [i for i, v in enumerate(flags) if v and (not i or not flags[i - 1])]
    ends = [
        i
        for i, v in enumerate(flags)
        if v and (i == len(flags) - 1 or not flags[i + 1])
    ]
    return list(zip(starts, ends, strict=True))


def ink(p, left, right, y):
    """Read strokes in a horizontal gap, ignoring the character codes."""
    import pymupdf as pdf

    pix = p.get_pixmap(
        clip=pdf.Rect(left, y - 8, right, y + 2),
        matrix=pdf.Matrix(5, 5),
        colorspace=pdf.csGRAY,
    )
    raw = pix.samples

    def dark(i, j):
        return raw[j * pix.stride + i] < 130

    symbols = []
    for a, b in runs(
        [any(dark(i, j) for j in range(pix.height)) for i in range(pix.width)]
    ):
        if b - a < 15:
            continue
        horizontal = [
            sum(dark(i, j) for i in range(a, b + 1)) > 0.75 * (b - a)
            for j in range(pix.height)
        ]
        vertical = [
            sum(dark(i, j) for j in range(pix.height)) > 15 for i in range(a, b + 1)
        ]
        bars = runs(horizontal)
        require(all(0 <= end - start <= 6 for start, end in bars))
        if len(bars) == 2 and not any(vertical):
            symbols.append("=")
        elif len(bars) == 1:
            symbols.append("+" if any(vertical) else "-")
        else:
            raise ValueError("Ambiguous operator")
    return "".join(symbols)


def read_table(p, visual=True):
    """Tokens nominate a grammar. Glyph locations and ink have veto power."""
    spans = sorted(
        (s["origin"][0], s["bbox"][2], s["origin"][1], s["text"].replace(" ", ""))
        for b in p.get_text("dict", flags=0)["blocks"]
        for l in b.get("lines", [])
        for s in l["spans"]
        if s["text"].strip() and s["origin"][0] < 290
    )

    def visible(z):
        import pymupdf as pdf

        a, b, y, t = z
        if visual:
            v = p.get_pixmap(
                clip=pdf.Rect(a, y - 7, b, y + 1),
                matrix=pdf.Matrix(3, 3),
                colorspace=pdf.csGRAY,
            )
            require(sum(x < 128 for x in v.samples) >= 10)
        return t

    def between(z, w, y):
        if visual:
            return ink(p, z[1], w[0], y)
        return "".join(
            t
            for a, b, v, t in spans
            if a >= z[1] - 0.1 and b <= w[0] + 0.1 and abs(v - y) < 3
        ).replace("−", "-")

    def fraction(row):
        upper = [z for z in row if z[3] == "d"]
        lower = [z for z in row if z[3] == "dx"]
        require(
            len(upper) == 1
            and lower
            and upper[0][2] + 10 < lower[0][2]
            and abs(upper[0][0] - lower[0][0]) < 5
        )
        visible(upper[0])
        for z in lower:
            visible(z)

    rules = {}
    for item in spans:
        x, _, y, t = item
        if x > 100 or not re.fullmatch(r"(sin|cos)\(", t):
            continue
        row = [z for z in spans if abs(z[2] - y) < 11 and z[0] < 195]
        fraction(row)
        funcs = [z for z in row if re.fullmatch(r"(sin|cos)\(", z[3])]
        require(len(funcs) == 2 and funcs[0] == item)
        parameters = [z for z in row if z[3] == "a"]
        args = [z for z in row if z[3] == "ax"]
        require(
            len(parameters) == 1
            and len(args) == 2
            and item[0] < args[0][0] < parameters[0][0] < funcs[1][0] < args[1][0]
        )
        for z in [*args, *parameters]:
            visible(z)
        bracket = next(z for z in row if z[0] > args[0][0] and z[3] == ")")
        gap = between(bracket, parameters[0], y).lstrip(")")
        require(gap in ("=", "=-", "=+"))
        rules[visible(item)[:3]] = (visible(funcs[1])[:3], -1 if gap == "=-" else 1)
    require(len(rules) == 2)
    (uv,) = [z for z in spans if z[3] == "uv"]
    y = uv[2]
    row = [z for z in spans if abs(z[2] - y) < 11]
    fraction(row)
    visible(uv)
    factors = [z for z in row if z[3] in ("u", "v")]
    nums = [z for z in row if z[3] in ("du", "dv")]
    den = [z for z in row if z[3] == "dx"]
    require(len(factors) == len(nums) == 2 and len(den) == 3)
    for a, b, c in zip(factors, nums, den[1:], strict=True):
        require(a[0] < b[0] and b[2] < y - 4 and c[2] > y + 4 and abs(b[0] - c[0]) < 4)
    require(between(uv, factors[0], y).lstrip(")") == "=")
    op = between(nums[0], factors[1], y)
    require(op in ("+", "-"))
    terms = tuple(
        (visible(a), visible(b)[1], sign)
        for a, b, sign in zip(factors, nums, (1, 1 if op == "+" else -1), strict=True)
    )
    return Rules(tuple(sorted(rules.items())), terms)


@dataclass(frozen=True)
class Rules:
    unary: tuple
    product: tuple

    def atom(self, op, k):
        target, sign = dict(self.unary)[op]
        return target, sign * k

    def combine(self, u, v, du, dv):
        vals = {"u": u, "v": v}
        slopes = {"u": du, "v": dv}
        if not self.product:
            raise ValueError("Missing product rule")
        return sum(s * vals[a] * slopes[b] for a, b, s in self.product)

    def audit(self):
        # Independent semantic gate: coefficients of the defining entire series.
        def coeff(name, j):
            parity = {"cos": 0, "sin": 1}[name]
            return F((-1) ** (j // 2), factorial(j)) if j % 2 == parity else 0

        for op in ("sin", "cos"):
            other, mult = self.atom(op, 1)
            require(other in ("sin", "cos") and abs(mult) == 1)
            # The two series alternate by parity and factorial recurrence.
            for j in range(6):
                require((j + 1) * coeff(op, j + 1) == mult * coeff(other, j))
        # Polarised basis checks determine a bilinear map on values and first-order parts.
        for i in (0, 1):
            for j in (0, 1):
                require(self.combine(int(i == 0), int(j == 0), i, j) == int(i + j == 1))
        return self


def learn(client):
    import pymupdf as pdf

    votes = Counter()
    stats = Counter()
    for meta in client.catalog():
        stats["papers"] += 1
        with pdf.open(stream=client.read(meta["sha"]), filetype="pdf") as d:
            pages = [p.number for p in d if p.search_for("product rule")]
            if len(pages) != 1:
                stats["unlocated"] += 1
                continue
            p = d[pages[0]]
            for visual in (False, True):
                label = "ink" if visual else "text"
                try:
                    rule = read_table(p, visual).audit()
                except (ValueError, KeyError, StopIteration):
                    stats[label + "_abstain"] += 1
                    continue
                stats[label + "_accepted"] += 1
                if visual:
                    votes[rule] += 1
    return votes, stats


@lru_cache(maxsize=1)
def _release():
    votes, stats = learn(authorised())
    require(len(votes) == 1 and stats["ink_accepted"] >= 2)
    return next(iter(votes))


def acquire():
    if _release.cache_info().currsize:
        authorised()
    return _release()

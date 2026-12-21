"""Internal print check. Student bytes only. Reject unrecognised diagrams and notation."""

import re
import unicodedata
from fractions import Fraction

import pymupdf

from .print_review import require


def recover(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = [p for p in doc if sum(r["type"]=="f" and 4<r["rect"].width<5 for r in p.get_drawings())==12]
        require(len(pages) == 1, "expected one paired diagram")
        page = pages[0]
        text = "".join(unicodedata.normalize("NFKC", page.get_text()).split())
        require(
            "S={1,2,3,4,5,6}" in text
            and "123456123456Oxf(x)123456123456Oxg(x)" in text,
            "labels",
        )
        paths = page.get_drawings()
        axes = sorted(
            [
                r["rect"]
                for r in paths
                if r["rect"].width < 0.1 and r["rect"].height > 80
            ],
            key=lambda v: v.x0,
        )
        dots = [
            r["rect"] for r in paths if r["type"] == "f" and 4 < r["rect"].width < 5
        ]
        require(len(axes) == 2 and len(dots) == 12, "paired axes")
        rows = []
        for axis in axes:
            lines = [
                r["rect"]
                for r in paths
                if abs(r["rect"].width - axis.height) < 0.1
                and r["rect"].height < 0.1
                and r["rect"].x0 < axis.x0 < r["rect"].x1
            ]
            require(len(lines) == 1, "horizontal axis")
            y = lines[0].y0
            ticks = sorted(
                r["rect"].x0 - axis.x0
                for r in paths
                if r["rect"].width < 0.1
                and 2 < r["rect"].height < 6
                and r["rect"].y0 < y < r["rect"].y1
                and axis.x0 < r["rect"].x0 < lines[0].x1
            )
            require(
                len(ticks) == 6
                and all(abs(t - i * ticks[0]) < 0.1 for i, t in enumerate(ticks, 1)),
                "tick spacing",
            )
            vertical = sorted(
                y - r["rect"].y0
                for r in paths
                if r["rect"].height < 0.1
                and 2 < r["rect"].width < 6
                and r["rect"].x0 < axis.x0 < r["rect"].x1
                and axis.y0 < r["rect"].y0 < y
            )
            require(
                len(vertical) == 6
                and all(abs(a - b) < 0.1 for a, b in zip(ticks, vertical)),
                "vertical ticks",
            )
            row = {}
            for dot in dots:
                if not lines[0].x0 < dot.x0 < lines[0].x1:
                    continue
                x = (dot.x0 + dot.x1) / 2
                z = (dot.y0 + dot.y1) / 2
                u, v = (x - axis.x0) / ticks[0], (y - z) / ticks[0]
                require(
                    all(
                        1 <= round(w) <= 6 and abs(w - round(w)) < 0.03 for w in (u, v)
                    ),
                    "off grid",
                )
                pix = page.get_pixmap(
                    clip=pymupdf.Rect(x - 1, z - 1, x + 1, z + 1),
                    colorspace=pymupdf.csGRAY,
                )
                require(min(pix.samples) < 50, "missing print dot")
                row[round(u)] = round(v)
            require(len(row) == 6, "missing point")
            rows.append(row)
        return rows, text


def solve(data):
    (f, g), text = recover(data)
    m = re.search(
        r"XisuniformonS,thenPr\(f\(g\(X\)\)≤([1-6])\|g\(f\(X\)\)≤([1-6])\)is", text
    )
    require(m, "conditional")
    a, b = map(int, m.groups())
    given = [x for x in f if g[f[x]] <= b]
    require(given, "empty condition")
    answer = Fraction(sum(f[g[x]] <= a for x in given), len(given))
    matches = re.findall(r"([A-E])\.([1-6])([1-6])", text[m.end() :])
    options = [Fraction(int(n), int(d)) for _, n, d in matches]
    require(
        "".join(l for l, _, _ in matches) == "ABCDE"
        and len(set(options)) == 5
        and answer in options,
        "ambiguous options",
    )
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        page = next(p for p in doc if "graphs show two functions" in p.get_text())
        bars = [
            r["rect"]
            for r in page.get_drawings()
            if r["rect"].height < 0.1 and 4 < r["rect"].width < 6 and r["rect"].x0 < 100
        ]
        require(len(bars) == 5, "fraction rules")
        digits = [(w[0], w[1], w[4]) for w in page.get_text("words") if w[4].isdigit()]
        for bar, (_, n, d) in zip(sorted(bars, key=lambda r: r.y0), matches):
            pair = sorted(
                (abs(y + 4 - bar.y0), y, s) for x, y, s in digits if abs(x - bar.x0) < 1
            )[:2]
            require(
                len(pair) == 2
                and [s for _, s in sorted((y, s) for _, y, s in pair)] == [n, d]
                and max(pair)[0] < 7,
                "fraction glyphs",
            )
    return answer, "ABCDE"[options.index(answer)]


def solve_table(data):
    """Re-enumerate from printed function rows and clauses without importing author code."""
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        require(len(doc) == 1, "single investigation")
        raw = unicodedata.normalize("NFKC", doc[0].get_text())
    text = "".join(raw.split())
    header = re.search(r"S=\{([1-9,]+)\}intoitself\.x([1-9]+)", text)
    require(header, "domain")
    domain = tuple(map(int, header[1].split(",")))
    require(
        tuple(map(int, header[2])) == domain == tuple(range(1, len(domain) + 1)),
        "domain labels",
    )
    body = text[header.end() :]
    table, rest = body.split("Anunknownx∈Ssatisfies")
    maps = {}
    while table:
        match = re.match(r"([fgh])\(x\)([1-9]+)", table)
        require(
            match and match[1] not in maps and len(match[2]) == len(domain),
            "function row",
        )
        require(set(map(int, match[2])) <= set(domain), "codomain")
        maps[match[1]] = dict(zip(domain, map(int, match[2])))
        table = table[match.end() :]
    clues, tail = rest.split(".a.Determine")
    goal = tail.split(",justifying")[0]

    def value(term, x):
        if term == "x":
            return x
        require(
            len(term) <= 10 and term[0] in maps and term[1] == "(" and term[-1] == ")",
            "composition",
        )
        return maps[term[0]][value(term[2:-1], x)]

    equations = [s.split("=") for s in clues.split(",")]
    feasible = {}
    for drop in [-1, *range(len(equations))]:
        feasible[drop] = {
            x: value(goal, x)
            for x in domain
            if all(
                i == drop or value(lhs, x) == int(rhs)
                for i, (lhs, rhs) in enumerate(equations)
            )
        }
    require(
        len(feasible[-1]) == 1
        and all(len(set(feasible[i].values())) > 1 for i in range(len(equations))),
        "redundant or inconsistent printed evidence",
    )
    return feasible

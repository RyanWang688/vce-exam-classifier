"""Student bytes only. Recover marked piecewise linear velocities and integrate with quadrature."""

from fractions import Fraction
from itertools import accumulate, pairwise

import pymupdf

from .print_review import preflight, require


def read_rates(data):
    preflight(data)
    results = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            if "straight line segments joining" not in " ".join(
                page.get_text().split()
            ):
                continue
            paths = page.get_drawings()
            strokes = [
                p["rect"] for p in paths if p["type"] == "s" and len(p["items"]) == 2
            ]
            x0 = max(strokes, key=lambda a: a.height).x0
            y0 = max(strokes, key=lambda a: a.width).y0
            ticks = sorted(
                r.x0
                for r in strokes
                if r.height > 2
                and r.height < 9
                and r.width < 0.1
                and r.y0 < y0 < r.y1
                and r.x0 > x0
            )
            require(len(ticks) >= 2, "axis missing")
            unit = ticks[0] - x0
            require(unit > 16, "scale")
            labels = page.get_text("words")
            for i, x in enumerate(ticks, 1):
                require(
                    abs(x - x0 - i * unit) < 0.1
                    and any(
                        a[4] == str(i) and abs(a[0] - x) < 9 and -20 < a[1] - y0 < 14
                        for a in labels
                    ),
                    "tick label",
                )
            ylabels = set()
            for r in strokes:
                if r.height < 0.1 and 2 < r.width < 9 and r.x0 < x0 < r.x1:
                    y = (y0 - r.y0) / unit
                    require(
                        abs(y - round(y)) < 0.01
                        and any(
                            a[4].replace("−", "-") == str(round(y))
                            and abs(a[1] - r.y0) < 10
                            and 0 < x0 - a[0] < 23
                            for a in labels
                        ),
                        "ordinate",
                    )
                    ylabels.add(round(y))
            dots = sorted(
                (r.x0 + r.width / 2, r.y0 + r.height / 2)
                for p in paths
                if p["type"] == "f" and len(p["items"]) == 4
                for r in [p["rect"]]
                if 4 < r.width < 5
            )
            require(len(dots) == len(ticks) + 1, "missing or extra vertex")
            vals = []
            for i, (x, y) in enumerate(dots):
                v = (y0 - y) / unit
                require(
                    abs(x - x0 - i * unit) < 0.2
                    and abs(v - round(v)) < 0.01
                    and (round(v) == 0 or round(v) in ylabels),
                    "unlabelled vertex",
                )
                vals.append(round(v))
            lines = [
                p
                for p in paths
                if p["type"] == "s" and len(p["items"]) == len(ticks) * 2
            ]
            require(len(lines) == 1, "broken polyline")
            pix = page.get_pixmap(
                matrix=pymupdf.Matrix(3, 3), colorspace=pymupdf.csGRAY
            )
            for i, (_, a, b) in enumerate(lines[0]["items"][: len(ticks)]):
                require(
                    abs(a - pymupdf.Point(dots[i])) < 0.1
                    and abs(b - pymupdf.Point(dots[i + 1])) < 0.1,
                    "vertex drift",
                )
                for j in range(25):
                    x, y = a + (b - a) * (j / 24)
                    require(
                        pix.pixel(round(x * 3), round(y * 3))[0] < 140, "absent stroke"
                    )
            require(
                not any(a * b < 0 or a == b == 0 for a, b in pairwise(vals)),
                "unresolved sign change",
            )
            # Integrate via exact midpoint values. Independently group by sign between stops.
            areas = []
            q = 0
            for a, b in pairwise(vals):
                q += Fraction(a + b, 2)
                if b == 0:
                    areas.append(q)
                    q = 0
            areas.append(q)
            results.append(
                (tuple(vals), tuple(accumulate(areas, initial=0)), sum(map(abs, areas)))
            )
    return results

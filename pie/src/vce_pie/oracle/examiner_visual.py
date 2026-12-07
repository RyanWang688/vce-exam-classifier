"""Read coordinates from the actual student PDF, including its visible vector ink."""

import re
from dataclasses import dataclass
from itertools import pairwise
from math import hypot

import sympy as s

from .modelling import require


@dataclass(frozen=True)
class Plot:
    """Author's mathematical scene in native axis units."""

    x_label: str
    y_label: str
    x_ticks: tuple[int, ...]
    y_ticks: tuple[int, ...]
    traces: tuple[tuple[tuple[int, int], ...], ...]
    kind: str = "curve"


@dataclass(frozen=True)
class Observation:
    x_label: str
    y_label: str
    traces: tuple[tuple[tuple[int, int], ...], ...]
    kind: str = "curve"

    @property
    def bounds(self):
        return tuple(self.traces[0][i][0] for i in (0, -1))

    def rule(self, x, which=0):
        require(
            self.kind == "curve" and 0 <= which < len(self.traces),
            "A named visible curve is missing.",
        )
        branches = []
        for (a, p), (b, q) in pairwise(self.traces[which]):
            branches.append((p + s.Rational(q - p, b - a) * (x - a), x <= b))
        return s.Piecewise(*branches[:-1], (branches[-1][0], True))


def stroke(page, points, width, dashes=None):
    shape = page.new_shape()
    shape.draw_polyline(points)
    shape.finish(width=width, color=(0, 0, 0), dashes=dashes, closePath=False)
    shape.commit()


def render_plot(page, plot, top, label, axes_only=False):
    import pymupdf as f

    left, right = 110, 482
    bottom = top + 158
    frame = f.Rect(left, top, right, bottom)
    xt, yt = plot.x_ticks, plot.y_ticks

    def x(n):
        return left + (n - xt[0]) * (right - left) / (xt[-1] - xt[0])

    def y(n):
        return bottom - (n - yt[0]) * (bottom - top) / (yt[-1] - yt[0])

    page.draw_rect(frame, color=(0, 0, 0), width=0.65)
    for v in xt:
        xx = x(v)
        page.draw_line((xx, top), (xx, bottom), color=(0.79, 0.79, 0.79), width=0.33)
        page.draw_line((xx, bottom), (xx, bottom + 5), color=(0, 0, 0), width=0.7)
        label(
            f.Rect(xx - 20, bottom + 8, xx + 20, bottom + 22), str(v), align=1, size=9
        )
    for v in yt:
        yy = y(v)
        page.draw_line((left, yy), (right, yy), color=(0.79, 0.79, 0.79), width=0.33)
        page.draw_line((left - 5, yy), (left, yy), color=(0, 0, 0), width=0.7)
        label(f.Rect(left - 49, yy - 7, left - 10, yy + 7), str(v), align=2, size=9)
    if yt[0] < 0 < yt[-1]:
        page.draw_line((left, y(0)), (right, y(0)), color=(0, 0, 0), width=0.7)
    label(f.Rect(left - 4, top - 23, left + 255, top - 8), plot.y_label, size=9)
    label(f.Rect(left, bottom + 25, right, bottom + 39), plot.x_label, align=1, size=9)
    if len(plot.traces) == 2:
        label(
            f.Rect(right - 163, top - 23, right, top - 8),
            "A: solid   B: dashed",
            align=2,
            size=9,
        )
    if not axes_only:
        if plot.kind == "observations":
            for a, b in plot.traces[0]:
                page.draw_circle((x(a), y(b)), 3.2, color=None, fill=(0, 0, 0))
            return bottom + 48
        for index, series in enumerate(plot.traces):
            stroke(
                page,
                [(x(a), y(b)) for a, b in series],
                1.6,
                "[6 3] 0" if index else None,
            )
    return bottom + 48


def extract_text(page, rect):
    return " ".join(page.get_text("text", clip=rect, sort=False).split()).replace(
        "‑", "-"
    )


def extract_plot(page, band):
    import pymupdf as f

    drawings = [d for d in page.get_drawings() if f.Rect(band).contains(d["rect"])]
    frames = [
        item[1]
        for d in drawings
        if d["type"] == "s" and d["color"] == (0.0, 0.0, 0.0)
        for item in d["items"]
        if item[0] == "re" and item[1].width > 130 and item[1].height > 90
    ]
    require(len(frames) == 1, "A unique visible plot frame was not recovered.")
    l, t, r, b = frames[0]
    black = [d for d in drawings if d["type"] == "s" and d["color"] == (0.0, 0.0, 0.0)]
    tick_x = []
    tick_y = []
    for path in black:
        for item in path["items"]:
            if item[0] != "l" or path["width"] >= 1:
                continue
            start, end = item[1:]
            if (
                abs(start.y - b) < 0.05
                and abs(end.y - b - 5) < 0.05
                and abs(start.x - end.x) < 0.05
            ):
                tick_x.append(start.x)
            if (
                abs(start.x - l + 5) < 0.05
                and abs(end.x - l) < 0.05
                and abs(start.y - end.y) < 0.05
            ):
                tick_y.append(start.y)

    def axis(positions, rect):
        pairs = []
        for value in sorted(set(positions)):
            label = extract_text(page, rect(value)).replace("−", "-")
            require(
                re.fullmatch(r"-?\d+", label),
                "A plotted tick has no unique integer label.",
            )
            pairs.append((value, int(label)))
        require(len(pairs) >= 3, "Too few visible axis ticks.")
        p, a = pairs[0]
        q, z = pairs[-1]
        require(
            a != z and q > p and len({v for _, v in pairs}) == len(pairs),
            "Visible axis labels are inconsistent.",
        )

        def convert(k):
            return a + (z - a) * (k - p) / (q - p)

        require(
            all(abs(convert(k) - v) < 0.015 for k, v in pairs),
            "Visible axis ticks are inconsistent.",
        )
        return convert

    x = axis(tick_x, lambda k: f.Rect(k - 19, b + 6, k + 19, b + 23))
    y = axis(tick_y, lambda k: f.Rect(l - 50, k - 8, l - 8, k + 8))
    y_label = extract_text(page, f.Rect(l - 5, t - 24, l + 196, t - 7))
    x_label = extract_text(page, f.Rect(l, b + 24, r, b + 40))
    grouped = {}
    for path in black:
        if path["width"] < 1.3:
            continue
        items = path["items"]
        require(
            all(item[0] == "l" for item in items),
            "The student plot is outside the visible linear-segment scope.",
        )
        which = 0 if path["dashes"] == "[] 0" else 1
        require(
            which not in grouped and items,
            "The strokes do not identify unique displayed series.",
        )
        chain = [items[0][1]]
        for _, a, c in items:
            require(
                hypot(a.x - chain[-1].x, a.y - chain[-1].y) < 0.02,
                "A visible plotted series is broken.",
            )
            chain.append(c)
        vertices = []
        for p in chain:
            a, c = x(p.x), y(p.y)
            require(
                l - 0.05 <= p.x <= r + 0.05
                and t - 0.05 <= p.y <= b + 0.05
                and abs(a - round(a)) < 0.015
                and abs(c - round(c)) < 0.015,
                "A visible corner cannot be recovered exactly.",
            )
            vertices.append((round(a), round(c)))
        require(
            all(a[0] < c[0] for a, c in pairwise(vertices)),
            "The plotted trace is not a function.",
        )
        grouped[which] = tuple(vertices)
    marks = [
        d["rect"] for d in drawings if d["type"] == "f" and d["fill"] == (0.0, 0.0, 0.0)
    ]
    if marks:
        require(
            not grouped and len(marks) >= 2 and x_label and y_label,
            "The visible calibration marks conflict with other plot geometry.",
        )
        readings = []
        for box in marks:
            require(
                6 <= box.width <= 6.6 and 6 <= box.height <= 6.6 and len(readings) < 21,
                "A visible calibration observation is ambiguous.",
            )
            a, c = x((box.x0 + box.x1) / 2), y((box.y0 + box.y1) / 2)
            require(
                abs(a - round(a)) < 0.015 and abs(c - round(c)) < 0.015,
                "A calibration mark does not coincide with a readable grid position.",
            )
            readings.append((round(a), round(c)))
        require(
            len({a for a, _ in readings}) == len(readings),
            "Conflicting calibration readings share a time.",
        )
        return Observation(x_label, y_label, (tuple(sorted(readings)),), "observations")
    require(
        0 in grouped and bool(x_label and y_label),
        "The curve or its axis meaning is missing.",
    )
    if 1 in grouped:
        legend = extract_text(page, f.Rect(r - 164, t - 24, r + 1, t - 6))
        require(
            legend == "A: solid B: dashed", "Two curves lack a usable visible legend."
        )
        require(
            tuple(p[0] for p in (grouped[0][0], grouped[0][-1]))
            == tuple(p[0] for p in (grouped[1][0], grouped[1][-1])),
            "The two curves do not share the displayed domain.",
        )
    return Observation(x_label, y_label, tuple(grouped[k] for k in sorted(grouped)))


def crosscheck_raster(page, observation, band):
    """Require thick curve ink to survive grayscale and enlarged print rendering."""
    import pymupdf as f

    drawings = [d for d in page.get_drawings() if f.Rect(band).contains(d["rect"])]
    if observation.kind == "observations":
        marks = [
            d["rect"]
            for d in drawings
            if d["type"] == "f" and d["fill"] == (0.0, 0.0, 0.0)
        ]
        require(
            len(marks) == len(observation.traces[0]),
            "Visible calibration marks were lost.",
        )
        for zoom in (1, 2):
            raster = page.get_pixmap(
                matrix=f.Matrix(zoom, zoom), colorspace=f.csGRAY, alpha=False
            )
            for box in marks:
                x = round(zoom * (box.x0 + box.x1) / 2)
                y = round(zoom * (box.y0 + box.y1) / 2)
                require(
                    raster.pixel(x, y)[0] < 80,
                    "Calibration mark does not survive printing.",
                )
        return True
    curves = [d for d in drawings if d["type"] == "s" and d["width"] >= 1.3]
    require(len(curves) == len(observation.traces), "Expected plot ink is missing.")
    for scale in (1, 2):
        raster = page.get_pixmap(
            matrix=f.Matrix(scale, scale), colorspace=f.csGRAY, alpha=False
        )
        data = raster.samples
        for d in curves:
            solid = d["dashes"] == "[] 0"
            hit = total = 0
            for _, a, b in d["items"]:
                for k in range(1, 19):
                    u = k / 19
                    x, y = (
                        round(scale * (a.x + u * (b.x - a.x))),
                        round(scale * (a.y + u * (b.y - a.y))),
                    )
                    if 1 <= x < raster.width - 1 and 1 <= y < raster.height - 1:
                        total += 1
                        hit += (
                            min(
                                data[(y + j) * raster.width + x + i]
                                for i in (-1, 0, 1)
                                for j in (-1, 0, 1)
                            )
                            < 100
                        )
            require(
                total and hit / total >= (0.92 if solid else 0.47),
                "The plotted stroke is not sufficiently visible in print.",
            )
    return True

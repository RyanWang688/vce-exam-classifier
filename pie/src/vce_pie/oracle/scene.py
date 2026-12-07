"""Deterministic student-visible plane and contingency-table scene protocol."""

import itertools
from dataclasses import dataclass
from fractions import Fraction
from io import BytesIO

# The public drawing convention (colors and typeface) is shared by printer and reader.
PAPER = (255, 255, 255)
FRAME = (36, 59, 79)
TICK = (75, 100, 119)
GRID = (218, 225, 233)
TEXT = (22, 43, 61)
UNITS = (90, 45, 115)
COLORS = ((12, 131, 142), (181, 88, 54))
POINTS = ((6, 80, 91), (127, 54, 25))
SHADING = (187, 226, 236)
RAIL = (114, 116, 181)
LABELS = (
    "MIN",
    "L/MIN",
    "L",
    "H",
    "M",
    "KM",
    "KG",
    "USD",
    "P",
    "X",
    "A",
    "B",
    "YES",
    "NO",
    "RATE",
    "LEVEL",
)
FONT_SIZE = 16


@dataclass(frozen=True)
class Series:
    mark: str
    points: tuple[tuple[int, int], ...]
    open_ends: tuple[bool, bool] = (False, False)


@dataclass(frozen=True)
class Plane:
    x_ticks: tuple[int, ...]
    y_ticks: tuple[int, ...]
    x_unit: str
    y_unit: str
    series: tuple[Series, ...]
    shade: tuple[int, int] | None = None


@dataclass(frozen=True)
class Table:
    row_labels: tuple[str, ...]
    column_labels: tuple[str, ...]
    cells: tuple[tuple[int, ...], ...]


MathematicalSceneGraph = Plane | Table


class InsufficientFigure(ValueError):
    """The visible picture lacks a required observation or is ambiguous."""


def face():
    from PIL import ImageFont

    return ImageFont.load_default(size=FONT_SIZE)


def walk(curve, a, b):
    """Return the vertices on a closed sub-interval, interpolating its boundaries."""
    return (
        (a, height(curve, a)),
        *(p for p in curve if a < p[0] < b),
        (b, height(curve, b)),
    )


def height(curve, x):
    for (a, p), (b, q) in itertools.pairwise(curve):
        if a <= x <= b:
            return Fraction(p) + Fraction(q - p) * Fraction(x - a) / Fraction(b - a)
    raise InsufficientFigure("The requested input is outside the observed interval.")


def _pack(image):
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def render_plane(scene):
    from PIL import Image, ImageDraw

    if not 1 <= len(scene.series) <= 2 or len({q.mark for q in scene.series}) != len(
        scene.series
    ):
        raise ValueError("A plane supports one or two distinct series.")
    image = Image.new("RGB", (680, 380), PAPER)
    draw = ImageDraw.Draw(image)
    font = face()
    left, top, right, bottom = 84, 54, 644, 294
    x = lambda n: round(
        left
        + Fraction(n - scene.x_ticks[0], scene.x_ticks[-1] - scene.x_ticks[0])
        * (right - left)
    )
    y = lambda n: round(
        bottom
        - Fraction(n - scene.y_ticks[0], scene.y_ticks[-1] - scene.y_ticks[0])
        * (bottom - top)
    )

    for value in scene.x_ticks:
        draw.line((x(value), top, x(value), bottom), fill=GRID)
    for value in scene.y_ticks:
        draw.line((left, y(value), right, y(value)), fill=GRID)
    if scene.shade is not None:
        a, b = scene.shade
        line = walk(scene.series[0].points, a, b)
        draw.polygon(
            [(x(a), y(0)), *((x(t), y(v)) for t, v in line), (x(b), y(0))], fill=SHADING
        )
    if scene.y_ticks[0] < 0 < scene.y_ticks[-1]:
        draw.line((left, y(0), right, y(0)), fill=TICK, width=1)
    draw.rectangle((left, top, right, bottom), outline=FRAME, width=2)
    for value in scene.x_ticks:
        draw.line((x(value), bottom + 1, x(value), bottom + 7), fill=TICK, width=1)
        draw.text(
            (x(value), bottom + 12), str(value), font=font, fill=TEXT, anchor="mt"
        )
    for value in scene.y_ticks:
        draw.line((left - 7, y(value), left - 1, y(value)), fill=TICK, width=1)
        draw.text((left - 12, y(value)), str(value), font=font, fill=TEXT, anchor="rm")
    draw.text((left, top - 19), scene.y_unit, font=font, fill=UNITS, anchor="lm")
    draw.text(
        ((left + right) // 2, bottom + 58),
        scene.x_unit,
        font=font,
        fill=UNITS,
        anchor="mm",
    )
    for j, series in enumerate(scene.series):
        swatch = right - 142 + j * 68
        draw.rectangle((swatch, top - 28, swatch + 17, top - 19), fill=COLORS[j])
        draw.text((swatch + 23, top - 30), series.mark, font=font, fill=TEXT)
        pts = [(x(a), y(b)) for a, b in series.points]
        draw.line(pts, fill=COLORS[j], width=3)
        for i, (px, py) in enumerate(pts):
            opened = (i == 0 and series.open_ends[0]) or (
                i == len(pts) - 1 and series.open_ends[1]
            )
            draw.ellipse(
                (px - 4, py - 4, px + 4, py + 4),
                fill=PAPER if opened else POINTS[j],
                outline=POINTS[j],
                width=2,
            )
    if scene.shade is not None:
        for edge in scene.shade:
            draw.line((x(edge), top + 5, x(edge), top + 17), fill=RAIL, width=3)
    return _pack(image)


def render_table(table):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (680, 380), PAPER)
    draw = ImageDraw.Draw(image)
    font = face()
    rows = (
        ("", *table.column_labels),
        *((h, *cells) for h, cells in zip(table.row_labels, table.cells, strict=True)),
    )
    width, height = 144, 63
    left, top = 90, 78
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            a, b = left + j * width, top + i * height
            draw.rectangle((a, b, a + width, b + height), outline=FRAME)
            draw.text(
                (a + width // 2, b + height // 2),
                str(value),
                font=font,
                fill=TEXT,
                anchor="mm",
            )
    return _pack(image)

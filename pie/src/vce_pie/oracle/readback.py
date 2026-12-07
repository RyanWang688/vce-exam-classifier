"""Recover visible coordinates and values from pixels, without original objects."""

from fractions import Fraction
from functools import lru_cache
from io import BytesIO
from itertools import pairwise

from .scene import (
    COLORS,
    FRAME,
    LABELS,
    POINTS,
    RAIL,
    SHADING,
    TEXT,
    TICK,
    UNITS,
    InsufficientFigure,
    Plane,
    Series,
    Table,
    face,
    height,
)


def raster(raw):
    from PIL import Image

    if not raw:
        raise InsufficientFigure(
            "Coordinates or counts are available only in the student figure."
        )
    try:
        img = Image.open(BytesIO(raw))
        if img.format != "PNG" or img.width > 1200 or img.height > 800:
            raise InsufficientFigure("A supported PNG student copy is required.")
        return img.convert("RGB")
    except OSError as exc:
        raise InsufficientFigure("The student image cannot be opened.") from exc


def colored(img, color, rect=None):
    a, b, c, d = rect or (0, 0, img.width, img.height)
    clip = img.crop((max(0, a), max(0, b), min(c, img.width), min(d, img.height)))
    return {
        (i % clip.width + max(0, a), i // clip.width + max(0, b))
        for i, p in enumerate(clip.get_flattened_data())
        if p == color
    }


def box(pts):
    if not pts:
        raise InsufficientFigure("Missing visible ink.")
    return tuple(
        fn(v)
        for fn, v in (
            (min, [p[0] for p in pts]),
            (min, [p[1] for p in pts]),
            (max, [p[0] for p in pts]),
            (max, [p[1] for p in pts]),
        )
    )


def signature(pts):
    a, b, _, _ = box(pts)
    return frozenset((x - a, y - b) for x, y in pts)


def label_ink(img, area=None):
    a, b, c, d = area or (0, 0, img.width, img.height)
    clip = img.crop((max(0, a), max(0, b), min(c, img.width), min(d, img.height)))
    return {
        (i % clip.width, i // clip.width)
        for i, p in enumerate(clip.get_flattened_data())
        if sum(p) < 440
    }


@lru_cache(maxsize=3)
def glyphs(color):
    from PIL import Image, ImageDraw

    out = {}
    for s in (*LABELS, *(str(i) for i in range(-25, 151))):
        img = Image.new("RGB", (135, 35), (255, 255, 255))
        ImageDraw.Draw(img).text((4, 4), s, font=face(), fill=color)
        out[signature(label_ink(img))] = s
    return out


def read_label(img, color, area):
    try:
        return glyphs(color)[signature(label_ink(img, area))]
    except KeyError as exc:
        raise InsufficientFigure(
            "A visible label is outside the local printed alphabet."
        ) from exc


def frame(img):
    border = colored(img, FRAME)
    a, b, c, d = box(border)
    if a < 15 or b < 21 or img.width - c < 7 or img.height - d < 6:
        raise InsufficientFigure("The student copy is clipped.")
    if (
        sum(
            (x, y) not in border
            for x, y in (
                *((x, b) for x in range(a, c + 1)),
                *((x, d) for x in range(a, c + 1)),
                *((a, y) for y in range(b, d + 1)),
                *((c, y) for y in range(b, d + 1)),
            )
        )
        > 36
    ):
        raise InsufficientFigure("The visible frame is incomplete.")
    return a, b, c, d, border


def check_scale(pairs):
    if len(pairs) < 3:
        raise InsufficientFigure("At least three visible ticks are required per axis.")
    pixel, unit = pairs[0]
    final, last = pairs[-1]
    scale = Fraction(last - unit, final - pixel)
    if not scale or any(
        abs(Fraction(p - pixel) * scale + unit - v) > abs(scale) for p, v in pairs
    ):
        raise InsufficientFigure("The visible tick scale is inconsistent.")
    if len({v for p, v in pairs}) != len(pairs):
        raise InsufficientFigure("An axis contains ambiguous duplicate labels.")

    def convert(p):
        v = Fraction(p - pixel) * scale + unit
        rounded = round(v)
        if abs(rounded - v) > abs(scale) * 2:
            raise InsufficientFigure("Observed marker misses the supported lattice.")
        return rounded

    return convert


def components(pts):
    remaining = set(pts)
    while remaining:
        pending = [remaining.pop()]
        found = []
        while pending:
            x, y = pending.pop()
            found.append((x, y))
            for node in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if node in remaining:
                    remaining.remove(node)
                    pending.append(node)
        yield found


def verify_stroke(stroke, centres):
    if not stroke:
        raise InsufficientFigure("The plotted line is invisible.")
    for (x, y), (xx, yy) in pairwise(centres):
        if xx <= x:
            raise InsufficientFigure("The plot does not define a single-valued series.")
        n = hit = 0
        for a in range(x + 6, xx - 5, 3):
            b = round(y + Fraction(yy - y, xx - x) * (a - x))
            n += 1
            hit += any((a, b + d) in stroke for d in range(-2, 3))
        if not n or hit < 0.88 * n:
            raise InsufficientFigure(
                "Visible stroke does not match the marked geometry."
            )


def read_plane(raw):
    img = raster(raw)
    a, b, c, d, _ = frame(img)
    px = img.load()
    xs = [x for x in range(a, c + 1) if px[x, d + 5] == TICK]
    ys = [y for y in range(b, d + 1) if px[a - 5, y] == TICK]
    try:
        xp = [
            (x, int(read_label(img, TEXT, (x - 19, d + 9, x + 20, d + 34)))) for x in xs
        ]
        yp = [(y, int(read_label(img, TEXT, (0, y - 11, a - 8, y + 12)))) for y in ys]
    except ValueError as exc:
        raise InsufficientFigure("The visible axis has an unreadable number.") from exc
    xvalue, yvalue = check_scale(xp), check_scale(yp)
    xunit = read_label(img, UNITS, (a, d + 39, c + 1, d + 72))
    yunit = read_label(img, UNITS, (a, b - 36, a + 170, b - 4))
    actual = []
    for j, marker in enumerate(POINTS):
        dots = list(components(colored(img, marker, (a - 5, b - 5, c + 6, d + 6))))
        palette = COLORS[j]
        stroke = colored(img, palette, (a, b, c + 1, d + 1))
        swatch = colored(img, palette, (a, b - 39, c + 1, b - 4))
        if not dots:
            if stroke or swatch:
                raise InsufficientFigure(
                    "The legend or trace has no readable visible markers."
                )
            continue
        _sx, sy, ex, ey = box(swatch)
        mark = read_label(img, TEXT, (ex + 3, sy - 9, min(ex + 40, img.width), ey + 12))
        if mark not in {"A", "B"}:
            raise InsufficientFigure(
                "The visible legend does not identify a supported series."
            )
        measured = []
        for points in dots:
            x, y, xx, yy = box(points)
            if (xx - x, yy - y) != (8, 8):
                raise InsufficientFigure("A point marker is clipped or hidden.")
            cx, cy = (x + xx) // 2, (y + yy) // 2
            measured.append((cx, cy, px[cx, cy] != marker))
        measured.sort()
        if len(measured) < 2 or any(row[2] for row in measured[1:-1]):
            raise InsufficientFigure("Open interior or incomplete point evidence.")
        verify_stroke(stroke, tuple((p, q) for p, q, _ in measured))
        actual.append(
            Series(
                mark,
                tuple((xvalue(p), yvalue(q)) for p, q, _ in measured),
                (measured[0][2], measured[-1][2]),
            )
        )
    if not actual or len({s.mark for s in actual}) != len(actual):
        raise InsufficientFigure("Missing or duplicate plotted series.")
    rails = [x for x in range(a, c + 1) if px[x, b + 11] == RAIL]
    shade = None
    observed = colored(img, SHADING, (a, b, c + 1, d + 1))
    if rails or observed:
        groups = list(components({(x, 0) for x in rails}))
        if len(groups) != 2 or not observed:
            raise InsufficientFigure("The visible shaded interval is incomplete.")
        edges = sorted(round(sum(x for x, _ in g) / len(g)) for g in groups)
        lo, hi = map(xvalue, edges)
        if lo >= hi or not (
            actual[0].points[0][0] <= lo < hi <= actual[0].points[-1][0]
        ):
            raise InsufficientFigure("The visible shade has invalid bounds.")
        # Compare the visible area to the calibrated curve and zero line, allowing strokes.
        count = hit = 0
        for x in range(edges[0] + 4, edges[1] - 3, 4):
            t = (
                Fraction(x - xp[0][0])
                * Fraction(xp[-1][1] - xp[0][1], xp[-1][0] - xp[0][0])
                + xp[0][1]
            )
            n = height(actual[0].points, t) / 2
            yy = round(
                yp[0][0]
                + (n - yp[0][1]) * Fraction(yp[-1][0] - yp[0][0], yp[-1][1] - yp[0][1])
            )
            if abs(n) > Fraction(1, 4):
                count += 1
                hit += (x, yy) in observed
        if (
            not count
            or hit < 0.82 * count
            or any(x < edges[0] - 2 or x > edges[1] + 2 for x, _ in observed)
        ):
            raise InsufficientFigure(
                "The visible shading contradicts the calibrated curve or rails."
            )
        shade = (lo, hi)
    return Plane(
        tuple(v for _, v in xp),
        tuple(v for _, v in reversed(yp)),
        xunit,
        yunit,
        tuple(actual),
        shade,
    )


def read_table(raw):
    img = raster(raw)
    a, b, c, d, border = frame(img)
    xs = [x for x in range(a, c + 1) if all((x, y) in border for y in range(b, d + 1))]
    ys = [y for y in range(b, d + 1) if all((x, y) in border for x in range(a, c + 1))]
    if len(xs) < 3 or len(ys) < 3 or (len(xs), len(ys)) not in {(4, 4), (4, 5), (3, 4)}:
        raise InsufficientFigure(
            "The visible table grid is outside the supported shape."
        )
    cells = []
    for yy, zz in pairwise(ys):
        row = []
        for x, xx in pairwise(xs):
            if not cells and not row:
                row.append("")
                continue
            row.append(read_label(img, TEXT, (x + 2, yy + 2, xx - 1, zz - 1)))
        cells.append(row)
    headers = tuple(cells[0][1:])
    rownames = tuple(r[0] for r in cells[1:])
    try:
        numbers = tuple(tuple(map(int, r[1:])) for r in cells[1:])
    except ValueError as exc:
        raise InsufficientFigure("Expected numerical cells.") from exc
    if (
        len(set(headers)) != len(headers)
        or len(set(rownames)) != len(rownames)
        or any(n < 0 for r in numbers for n in r)
    ):
        raise InsufficientFigure("The observed table labels or counts are invalid.")
    return Table(rownames, headers, numbers)

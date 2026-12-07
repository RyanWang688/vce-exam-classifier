"""Read mathematical geometry from a restricted, visible SVG edition."""

import itertools
import re
from dataclasses import dataclass
from xml.etree import ElementTree as xml

import sympy as s

from .modelling import Unresolved, require

NS = "http://www.w3.org/2000/svg"
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
INTEGER = re.compile(r"-?\d{1,6}")
PATH = re.compile(r"([MC]) ((?:-?\d{1,6} -?\d{1,6})(?: -?\d{1,6} -?\d{1,6})*)")
SAMPLE = re.compile(r"([AB]) \((-?\d+(?:/\d+)?), (-?\d+(?:/\d+)?)\)")
KNOTS = re.compile(r"([AB]) knots: (-?\d+(?:,-?\d+)+)")
PALETTES = (("#194577", "#9d4028"), ("#653e8a", "#235340"))
ATTRIBUTES = {
    "rect": {"x", "y", "width", "height", "fill"},
    "line": {"x1", "y1", "x2", "y2", "stroke", "stroke-width"},
    "text": {"x", "y", "fill", "font-family", "font-size", "text-anchor"},
    "path": {"d", "fill", "stroke", "stroke-width"},
    "circle": {"cx", "cy", "r", "fill", "stroke", "stroke-width"},
}


@dataclass(frozen=True)
class Trace:
    label: str
    # Each increasing x interval has four exact y coordinates of a cubic Bezier.
    spans: tuple
    open_start: bool = False
    open_end: bool = False


@dataclass(frozen=True)
class Graph:
    x_extent: tuple
    y_extent: tuple
    units: tuple[str, str]
    traces: tuple[Trace, ...]


@dataclass(frozen=True)
class Edition:
    origin: tuple[int, int] = (93, 57)
    width: int = 540
    height: int = 300
    font: str = "sans-serif"
    size: int = 17
    palette: int = 0


def node(parent, tag, **attrs):
    return xml.SubElement(
        parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()}
    )


def label(root, x, y, value, edition, anchor="middle"):
    node(
        root,
        "text",
        x=x,
        y=y,
        fill="#202835",
        font_family=edition.font,
        font_size=edition.size,
        text_anchor=anchor,
    ).text = str(value)


def line(root, x, y, a, b):
    node(root, "line", x1=x, y1=y, x2=a, y2=b, stroke="#202835", stroke_width=2)


def canvas(width, height):
    root = xml.Element(
        "svg",
        xmlns=NS,
        viewBox=f"0 0 {width} {height}",
        width=str(width),
        height=str(height),
    )
    node(root, "rect", x=0, y=0, width=width, height=height, fill="#ffffff")
    return root


def projection(value, lo, hi, start, finish):
    pixel = start + (finish - start) * s.Rational(value - lo, hi - lo)
    require(pixel.is_Integer, "The edition lattice would round a visible condition.")
    return int(pixel)


def bernstein(values, u):
    a, b, c, d = values
    return (
        a * (1 - u) ** 3 + 3 * b * u * (1 - u) ** 2 + 3 * c * u**2 * (1 - u) + d * u**3
    )


def render_graph(graph, edition=Edition()):
    l, t = edition.origin
    r, b = l + edition.width, t + edition.height
    root = canvas(r + 90, b + 218)
    x0, x1 = graph.x_extent
    y0, y1 = graph.y_extent

    def x(v):
        return projection(v, x0, x1, l, r)

    def y(v):
        return projection(v, y0, y1, b, t)

    for a in (x0, x1):
        line(root, x(a), b - 5, x(a), b + 7)
        label(root, x(a), b + 26, a, edition)
    for a in (y0, y1):
        line(root, l - 7, y(a), l + 5, y(a))
        label(root, l - 15, y(a) + 4, a, edition, "end")
    line(root, l, b, r, b)
    line(root, l, t, l, b)
    label(root, (l + r) // 2, b + 50, graph.units[0], edition)
    label(root, l, t - 18, graph.units[1], edition, "start")
    require(1 <= len(graph.traces) <= 2, "A graph must display one or two traces.")
    for j, trace in enumerate(graph.traces):
        require(bool(trace.spans), "A plotted trace has no visible segment.")
        colour = PALETTES[edition.palette][j]
        cmds = []
        samples = {}
        prior = None
        for a, bb, values in trace.spans:
            xa, xb = x(a), x(bb)
            pitch = s.Rational(xb - xa, 3)
            require(
                pitch.is_Integer,
                "The cubic x controls are outside the edition lattice.",
            )
            p, q, u, v = map(y, values)
            if not cmds:
                cmds.append(f"M {xa} {p}")
            else:
                require((xa, p) == prior, "Adjacent plotted segments must meet.")
            cmds.append(f"C {xa + pitch} {q} {xb - pitch} {u} {xb} {v}")
            prior = (xb, v)
            for k in range(4):
                fraction = s.Rational(k, 3)
                value = bernstein(values, fraction)
                samples[a + (bb - a) * fraction] = (
                    int(xa + k * pitch),
                    round(bernstein((p, q, u, v), fraction)),
                    value,
                )
        px, py = x(trace.spans[0][0]), y(trace.spans[0][2][0])
        qx, qy = prior
        node(root, "path", d=" ".join(cmds), stroke=colour, fill="none", stroke_width=2)
        for ex, ey, opened in ((px, py, trace.open_start), (qx, qy, trace.open_end)):
            node(
                root,
                "circle",
                cx=ex,
                cy=ey,
                r=4,
                stroke=colour,
                fill="#ffffff" if opened else colour,
                stroke_width=2,
            )
        ox, oy = r - 160 + j * 80, t - 26
        node(
            root,
            "path",
            d=f"M {ox} {oy} C {ox + 6} {oy} {ox + 12} {oy} {ox + 18} {oy}",
            stroke=colour,
            fill="none",
            stroke_width=2,
        )
        label(root, ox + 35, oy + 6, trace.label, edition)
        knots = (trace.spans[0][0], *(span[1] for span in trace.spans))
        label(
            root,
            l + 10,
            b + 165 + j * 25,
            f"{trace.label} knots: " + ",".join(map(str, knots)),
            edition,
            "start",
        )
        for x_value, (xp, _yp, y_value) in samples.items():
            label(
                root,
                xp,
                b + 80 + j * 25,
                f"{trace.label} ({x_value}, {y_value})",
                edition,
            )
    label(root, l + 10, b + 134, "Cubic or lower between knots", edition, "start")
    return xml.tostring(root, encoding="utf-8")


def integer(raw):
    require(
        isinstance(raw, str) and INTEGER.fullmatch(raw),
        "An exact integer page coordinate is needed.",
    )
    return int(raw)


def pos(element, *keys):
    return tuple(integer(element.attrib.get(key)) for key in keys)


def content(raw):
    require(
        isinstance(raw, bytes) and len(raw) <= 40_000 and b"<!" not in raw,
        "Unsupported visible SVG edition.",
    )
    try:
        tree = xml.fromstring(raw)
    except xml.ParseError as exc:
        raise Unresolved("The visual edition cannot be read.") from exc
    require(
        tree.tag == f"{{{NS}}}svg"
        and set(tree.attrib) == {"width", "height", "viewBox"},
        "The visible SVG surface is unsupported.",
    )
    width, height = pos(tree, "width", "height")
    require(
        350 <= width <= 1600
        and 260 <= height <= 1000
        and tree.attrib["viewBox"] == f"0 0 {width} {height}",
        "Page size and coordinate system disagree.",
    )
    require(
        1 <= len(tree) <= 130 and not (tree.text or "").strip(),
        "The visual edition is invalid.",
    )
    groups = {k: [] for k in ATTRIBUTES}
    for child in tree:
        tag = child.tag.removeprefix(f"{{{NS}}}")
        require(
            tag in ATTRIBUTES
            and child.tag == f"{{{NS}}}{tag}"
            and not len(child)
            and set(child.attrib) == ATTRIBUTES[tag]
            and not (child.tail or "").strip(),
            "The edition has unrecognised visible or hidden elements.",
        )
        if tag == "text":
            x, y = pos(child, "x", "y")
            require(
                child.text
                and len(child.text) <= 40
                and 0 < x < width
                and 0 < y < height
                and child.attrib["font-family"] in {"serif", "sans-serif", "monospace"}
                and 12 <= integer(child.attrib["font-size"]) <= 24
                and child.attrib["text-anchor"] in {"start", "end", "middle"},
                "A visible label has unreadable styling or placement.",
            )
        else:
            require(
                not (child.text or "").strip(),
                "Unexpected content inside a graphic element.",
            )
        for key in {"fill", "stroke"} & child.attrib.keys():
            value = child.attrib[key]
            if tag == "path" and key == "fill" and value == "none":
                continue
            require(COLOUR.fullmatch(value), "Unexpected visible colour.")
            if key == "stroke" or tag == "text":
                ink = sum(int(value[i : i + 2], 16) for i in (1, 3, 5))
                require(ink <= 520, "Visible ink has insufficient contrast.")
        if "stroke-width" in child.attrib:
            require(
                1 <= integer(child.attrib["stroke-width"]) <= 4,
                "A stroke is not readable.",
            )
        groups[tag].append(child)
    rectangles = groups["rect"]
    require(
        len(rectangles) == 1
        and next(iter(tree)) is rectangles[0]
        and pos(rectangles[0], "x", "y", "width", "height") == (0, 0, width, height)
        and rectangles[0].attrib["fill"] == "#ffffff",
        "The background could hide mathematical ink.",
    )
    return groups


def path_points(path):
    require(
        path.attrib["fill"] == "none",
        "An unexpected path fill can hide mathematical ink.",
    )
    commands = PATH.findall(path.attrib["d"])
    require(
        " ".join(f"{k} {v}" for k, v in commands) == path.attrib["d"]
        and 2 <= len(commands) <= 17
        and commands[0][0] == "M"
        and all(k == "C" for k, _ in commands[1:]),
        "Unrecognised visible path commands.",
    )
    numbers = tuple(tuple(map(int, v.split())) for _, v in commands)
    require(
        len(numbers[0]) == 2 and all(len(v) == 6 for v in numbers[1:]),
        "Incomplete curve controls.",
    )
    return numbers


def one(values, reason):
    values = tuple(values)
    require(len(values) == 1, reason)
    return values[0]


def calibrate(lines, texts, units):
    axes = [p for p in lines if max(abs(p[2] - p[0]), abs(p[3] - p[1])) >= 100]
    horizontal = one(
        (p for p in axes if p[1] == p[3]), "A unique horizontal axis is required."
    )
    vertical = one(
        (p for p in axes if p[0] == p[2]), "A unique vertical axis is required."
    )
    l, b, r, _ = horizontal
    _, t, a, d = vertical
    require(
        (l, b) == (a, d) and l < r and t < b and len(axes) == 2,
        "Axes do not form a supported frame.",
    )
    wanted = {
        (l, b - 5, l, b + 7),
        (r, b - 5, r, b + 7),
        (l - 7, t, l + 5, t),
        (l - 7, b, l + 5, b),
    }
    require(
        len(lines) == 6 and set(lines) - set(axes) == wanted,
        "Visible axis tick marks are incomplete or in conflict.",
    )
    used = set()

    def at(x, y, anchor):
        i, el = one(
            (
                (i, el)
                for i, el in enumerate(texts)
                if pos(el, "x", "y") == (x, y) and el.attrib["text-anchor"] == anchor
            ),
            "A grid label is absent or ambiguous.",
        )
        used.add(i)
        return el.text

    first, last = integer(at(l, b + 26, "middle")), integer(at(r, b + 26, "middle"))
    low, high = integer(at(l - 15, b + 4, "end")), integer(at(l - 15, t + 4, "end"))
    require(first < last and low < high, "The axis scale must increase.")
    require(
        (at((l + r) // 2, b + 50, "middle"), at(l, t - 18, "start")) == units,
        "Visible units conflict with the written figure description.",
    )
    return first, last, low, high, l, r, t, b, used


def visible_polynomials(texts, name, variable, convx, bottom, used):
    knots_found = []
    values = {}
    for idx, element in enumerate(texts):
        knot = KNOTS.fullmatch(element.text)
        sample = SAMPLE.fullmatch(element.text)
        if knot and knot[1] == name:
            knots_found.append(tuple(map(s.Integer, knot[2].split(","))))
            used.add(idx)
        elif sample and sample[1] == name:
            x, y = map(s.Rational, sample.groups()[1:])
            px, py = pos(element, "x", "y")
            require(
                x not in values
                and convx(px) == x
                and py == bottom + (105 if name == "B" else 80),
                "A printed point conflicts with its position.",
            )
            values[x] = y
            used.add(idx)
    knots = one(
        knots_found, "A visible interpolation knot list is missing or conflicting."
    )
    require(
        all(a < b for a, b in itertools.pairwise(knots)),
        "Visible knots must be strictly increasing.",
    )
    rules = []
    needed = set()
    for a, b in itertools.pairwise(knots):
        xs = tuple(a + s.Rational(k, 3) * (b - a) for k in range(4))
        needed.update(xs)
        require(
            all(x in values for x in xs),
            "There are too few labelled points for an exact cubic.",
        )
        rules.append((a, b, s.interpolate([(x, values[x]) for x in xs], variable)))
    require(
        needed == values.keys(),
        "An extra labelled point conflicts with the interpolation contract.",
    )
    return rules


def graph_observations(raw, variable, domain, units):
    g = content(raw)
    texts = g["text"]
    x0, x1, y0, y1, l, r, t, b, used = calibrate(
        [pos(e, "x1", "y1", "x2", "y2") for e in g["line"]], texts, units
    )

    def convx(q):
        return x0 + s.Rational((q - l) * (x1 - x0), r - l)

    def convy(q):
        return y0 + s.Rational((b - q) * (y1 - y0), b - t)

    caption = one(
        (i for i, e in enumerate(texts) if e.text == "Cubic or lower between knots"),
        "An exact curve requires a visible interpolation assumption.",
    )
    used.add(caption)
    paths = [(el, path_points(el)) for el in g["path"]]
    curves = [(el, points) for el, points in paths if points[0][1] >= t]
    keys = [(el, points) for el, points in paths if points[0][1] < t]
    require(
        1 <= len(curves) <= 2
        and len(keys) == len(curves)
        and len(g["circle"]) == 2 * len(curves),
        "Series, endpoints or legend entries are missing or in conflict.",
    )
    require(
        len({el.attrib["stroke"] for el, _ in curves}) == len(curves),
        "Series strokes are indistinguishable.",
    )
    outputs = {}
    for el, commands in curves:
        colour = el.attrib["stroke"]
        _, swatch = one(
            ((e, p) for e, p in keys if e.attrib["stroke"] == colour),
            "A series lacks a unique legend swatch.",
        )
        key_x, key_y = swatch[0]
        require(
            len(swatch) == 2
            and swatch[1] == (key_x + 6, key_y, key_x + 12, key_y, key_x + 18, key_y)
            and key_y == t - 26,
            "The legend key is not a visible line swatch.",
        )
        idx, legend = one(
            (
                (i, el)
                for i, el in enumerate(texts)
                if pos(el, "x", "y") == (key_x + 35, key_y + 6)
            ),
            "The legend text is unresolved.",
        )
        used.add(idx)
        require(
            legend.text in {"A", "B"} and ("Trace" + legend.text) not in outputs,
            "Invalid series legend.",
        )
        endpoints = (commands[0], commands[-1][-2:])
        opened = []
        for end in endpoints:
            marker = one(
                (
                    p
                    for p in g["circle"]
                    if pos(p, "cx", "cy") == end and p.attrib["stroke"] == colour
                ),
                "The domain boundary marker is absent or ambiguous.",
            )
            require(
                marker.attrib["fill"] in {"#ffffff", colour}
                and integer(marker.attrib["r"]) in (3, 4, 5),
                "A boundary marker is unreadable.",
            )
            opened.append(marker.attrib["fill"] == "#ffffff")
        require(
            domain
            == s.Interval(convx(endpoints[0][0]), convx(endpoints[1][0]), *opened),
            "The written domain conflicts with the visible endpoints.",
        )
        xx, yy = commands[0]
        rules = visible_polynomials(texts, legend.text, variable, convx, b, used)
        branches = []
        require(
            len(rules) == len(commands) - 1,
            "Visible knots and drawn curve segments disagree.",
        )
        for (cx, p, dx, q, nx, v), (a, bb, observed) in zip(
            commands[1:], rules, strict=True
        ):
            require(
                l <= xx < cx < dx < nx <= r
                and nx - xx == 3 * (cx - xx)
                and nx - xx == 3 * (nx - dx)
                and all(t <= u <= b for u in (yy, p, q, v)),
                "Curve geometry is clipped or not single-valued.",
            )
            lo, hi = convx(xx), convx(nx)
            u = (variable - lo) / (hi - lo)
            drawn = bernstein(tuple(map(convy, (yy, p, q, v))), u)
            require(
                (lo, hi) == (a, bb) and s.expand(drawn - observed) == 0,
                "The drawn curve contradicts the visible sample labels.",
            )
            branches.append((observed, variable <= hi))
            xx, yy = nx, v
        outputs["Trace" + legend.text] = s.Piecewise(
            *branches[:-1], (branches[-1][0], True)
        )
    require(
        len(used) == len(texts) and "TraceA" in outputs,
        "Unexpected visible labels or missing primary series.",
    )
    return outputs


def observations(raw, problem):
    kind, *data = problem.figure or ("",)
    if kind == "table":
        return table_observations(raw)
    if kind == "graph":
        name, *units = data
        variable = s.Symbol(name, real=True)
        require(
            variable in problem.variables, "A trace requires a visible declared domain."
        )
        return graph_observations(
            raw, variable, problem.variables[variable], tuple(units)
        )
    raise Unresolved("The picture has no matching visible figure declaration.")


def render_table(values, edition=Edition()):
    require(
        2 <= len(values) <= 5
        and 2 <= len(values[0]) <= 5
        and all(len(row) == len(values[0]) for row in values),
        "Use a rectangular table of 2–5 rows and columns.",
    )
    x, y = edition.origin
    rows, cols = len(values), len(values[0])
    w, h = edition.width // (cols + 1), edition.height // (rows + 1)
    right, bottom = x + w * (cols + 1), y + h * (rows + 1)
    svg = canvas(right + 80, bottom + 64)
    for j in range(cols + 2):
        line(svg, x + j * w, y, x + j * w, bottom)
    for i in range(rows + 2):
        line(svg, x, y + i * h, right, y + i * h)
    complete = (
        (None, *range(1, cols + 1)),
        *((i, *row) for i, row in enumerate(values, 1)),
    )
    for i, row in enumerate(complete):
        for j, value in enumerate(row):
            if value is not None:
                label(svg, x + j * w + w // 2, y + i * h + h // 2, value, edition)
    return xml.tostring(svg, encoding="utf-8")


def table_observations(raw):
    g = content(raw)
    require(not (g["path"] or g["circle"]), "Unexpected geometry in the table.")
    lines = [pos(e, "x1", "y1", "x2", "y2") for e in g["line"]]
    xs = sorted(p[0] for p in lines if p[0] == p[2])
    ys = sorted(p[1] for p in lines if p[1] == p[3])
    require(
        4 <= len(xs) <= 7
        and 4 <= len(ys) <= 7
        and len(lines) == len(xs) + len(ys)
        and set(lines)
        == {*((x, ys[0], x, ys[-1]) for x in xs), *((xs[0], y, xs[-1], y) for y in ys)},
        "Visible table lines do not define a rectangular grid.",
    )
    require(
        all(b - a >= 36 for a, b in itertools.pairwise(xs))
        and all(b - a >= 28 for a, b in itertools.pairwise(ys)),
        "Visible table cells are too small.",
    )
    centres = {
        ((a + b) // 2, (c + d) // 2): (i, j)
        for i, (c, d) in enumerate(itertools.pairwise(ys))
        for j, (a, b) in enumerate(itertools.pairwise(xs))
        if i or j
    }
    out = {}
    for el in g["text"]:
        address = pos(el, "x", "y")
        require(
            address in centres and el.attrib["text-anchor"] == "middle",
            "A visible cell has conflicting data.",
        )
        i, j = centres.pop(address)
        value = s.Integer(integer(el.text))
        if i and j:
            out[i, j] = value
        else:
            require(
                value == i + j,
                "Visible row or column labels disagree with cell indexing.",
            )
    require(not centres, "A visible table cell is missing.")
    return out

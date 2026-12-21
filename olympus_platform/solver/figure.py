"""Read OLYMPUS figures (typst drawing code, exactly what is rendered for the student) into mathematical objects.

A student reads a graph by its axes, tick labels, curves, marked points and shading. This module does the same
from the drawing commands: it calibrates each axis from tick marks paired with their numeric labels (or, for
tick-less dot plots, from the labels themselves), then maps curves, dots and shaded regions into graph
coordinates. Fitting a rule to a curve accepts only a small exact family named by the text and rejects any fit
that does not pass through every drawn point. Nothing here sees answer keys.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

import sympy as sp

from olympus_platform.solver.exact import exact

POLY = re.compile(r"#place\(top\+left,polygon\(stroke:([^,]+),fill:([^,]+?),((?:\(-?[\d.]+pt,-?[\d.]+pt\),?)+)\)\)")
PT = re.compile(r"\((-?[\d.]+)pt,(-?[\d.]+)pt\)")
TEXT = re.compile(r"#label\((-?[\d.e]+)pt,\s*(-?[\d.e]+)pt,\s*text\(size:[\d.]+pt\)\[\$(.+?)\$\]\)")
DOT = re.compile(r"#label\((-?[\d.e]+)pt,\s*(-?[\d.e]+)pt,\s*circle\(radius:([\d.]+)pt")
LABEL_ANCHOR = 6.0  # renderer convention: a tick label is anchored 6pt before its tick (measured on figures with ticks)


@dataclass
class Panel:
    y_name: str = ""
    curves: list = field(default_factory=list)  # list of [(x, y)] in graph units
    dots: list = field(default_factory=list)
    shaded: list = field(default_factory=list)
    calibration: str = ""


def _num(s: str):
    try:
        return Fraction(s.replace(" ", ""))
    except (ValueError, ZeroDivisionError):
        return None


def _linear(pairs):
    """Least-squares px -> value; None unless every pair lies on it (exact reading)."""
    if len({p for p, _ in pairs}) < 2:
        return None
    n = len(pairs)
    mx = sum(p for p, _ in pairs) / n
    my = sum(float(v) for _, v in pairs) / n
    sxx = sum((p - mx) ** 2 for p, _ in pairs)
    a = sum((p - mx) * (float(v) - my) for p, v in pairs) / sxx
    b = my - a * mx
    spread = max(float(v) for _, v in pairs) - min(float(v) for _, v in pairs) or 1
    if any(abs(a * p + b - float(v)) > 0.01 * spread for p, v in pairs):
        return None
    return lambda p: a * p + b


def _panels(text: str) -> list[str]:
    chunks = re.split(r"#align\(center,\s*block\(", text or "")
    return [c for c in chunks[1:] if "#label(" in c or "polygon(" in c]


def read_panel(code: str) -> Panel | None:
    polys = []
    for stroke, fill, pts in POLY.findall(code):
        polys.append((stroke, fill.strip(), [(float(a), float(b)) for a, b in PT.findall(pts)]))
    labels = [(float(x), float(y), t.strip()) for x, y, t in TEXT.findall(code)]
    dots = [(float(x) + float(r), float(y) + float(r)) for x, y, r in DOT.findall(code)]
    numeric = [(x, y, _num(t)) for x, y, t in labels if _num(t) is not None]
    lines = [p for s, f, p in polys if f == "none" and len(p) == 2 and s != "none"]
    horiz = [p for p in lines if abs(p[0][1] - p[1][1]) < 1e-6]
    vert = [p for p in lines if abs(p[0][0] - p[1][0]) < 1e-6]
    xaxis = max(horiz, key=lambda p: abs(p[0][0] - p[1][0]), default=None)
    yaxis = max(vert, key=lambda p: abs(p[0][1] - p[1][1]), default=None)
    xmap = ymap = None
    how = []
    if xaxis and yaxis:
        y0, x0 = xaxis[0][1], yaxis[0][0]
        xt = [p[0][0] for p in vert if abs(p[0][1] - p[1][1]) < 8 and min(p[0][1], p[1][1]) - 1 <= y0 <= max(p[0][1], p[1][1]) + 1]
        yt = [p[0][1] for p in horiz if abs(p[0][0] - p[1][0]) < 8 and min(p[0][0], p[1][0]) - 1 <= x0 <= max(p[0][0], p[1][0]) + 1]
        xp = [(t, v) for t in xt for (lx, ly, v) in numeric if ly > y0 and abs(lx + LABEL_ANCHOR - t) < 2]
        yp = [(t, v) for t in yt for (lx, ly, v) in numeric if lx < x0 and abs(ly + LABEL_ANCHOR - t) < 2]
        xmap, ymap = _linear(xp), _linear(yp)
        how.append(f"ticks x{len(xp)} y{len(yp)}")
    if (xmap is None or ymap is None) and numeric:  # tick-less dot plot: labels along the bottom row and left column
        bottom = max(y for _, y, _ in numeric)
        left = min(x for x, _, _ in numeric)
        xs = [(x + LABEL_ANCHOR, v) for x, y, v in numeric if abs(y - bottom) < 1 and x > left + 1]
        ys = [(y + LABEL_ANCHOR, v) for x, y, v in numeric if abs(x - left) < 1]
        xmap, ymap = xmap or _linear(xs), ymap or _linear(ys)
        how.append("labels")
    if xmap is None or ymap is None:
        return None
    pan = Panel(calibration=", ".join(how))
    names = [t for x, y, t in labels if re.fullmatch(r"[A-Za-z](\([a-z]\))?", t) and t not in ("O", "x")]
    pan.y_name = names[-1] if names else ""
    for s, f, p in polys:
        mapped = [(xmap(a), ymap(b)) for a, b in p]
        if f != "none":
            pan.shaded.append(mapped)
        elif len(p) >= 3 and s not in ("none", "0.7pt"):
            pan.curves.append(mapped)
    pan.dots = [(xmap(a), ymap(b)) for a, b in dots]
    return pan


def read_figures(text: str) -> list[Panel]:
    return [p for p in (read_panel(c) for c in _panels(text)) if p is not None]


def strip_figures(text: str) -> str:
    """The prose and math of a stem without the drawing commands."""
    return re.sub(r"#(?:v|grid|align)\(.*", "", text or "", flags=re.DOTALL)


def _exact(v: float, den: int = 64):
    f = Fraction(v).limit_denominator(den)
    return sp.Rational(f.numerator, f.denominator)


def fit_curve(points, family: str, var):
    """family: 'affine' | 'even_quadratic' | 'quadratic'. Returns an exact rule through every drawn point, or None."""
    basis = {"affine": [1, var], "even_quadratic": [1, var**2], "quadratic": [1, var, var**2]}[family]
    pts = points if len(points) <= 60 else points[:: max(1, len(points) // 60)] + [points[-1]]
    m = sp.Matrix([[float(b.subs(var, x)) if isinstance(b, sp.Basic) else 1.0 for b in basis] for x, _ in pts])
    y = sp.Matrix([float(v) for _, v in pts])
    try:
        coef = (m.T * m).LUsolve(m.T * y)
    except (ValueError, ZeroDivisionError):
        return None
    expr = sum(_exact(float(c)) * b for c, b in zip(coef, basis, strict=True))
    ys = [v for _, v in points]
    spread = (max(ys) - min(ys)) or 1
    if any(abs(float(expr.subs(var, x)) - v) > 0.01 * spread for x, v in points):
        return None
    return exact(expr)


def snap(v: float, tol: float = 0.15):
    r = round(v)
    return r if abs(v - r) <= tol else None

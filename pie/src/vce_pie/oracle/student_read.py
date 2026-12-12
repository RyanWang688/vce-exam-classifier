"""Local second method. Input boundary: student PDF bytes only. No author imports."""

import re
from fractions import Fraction as F

import pymupdf as pdf
import sympy as s


def need(ok):
    if not ok:
        raise ValueError("Missing or inconsistent visible evidence")


def number(pattern, text):
    found = re.search(pattern, text)
    need(found)
    return F(found[1])


def solve_long(page, text, paths):
    traces = [p for p in paths if len(p) > 10]
    need(len(traces) == 1)
    points = [traces[0][0][1]] + [line[2] for line in traces[0]]
    scale = list(
        map(int, re.findall(r"\b\d+\b", text.split("Inflow rate ")[1].split("(a)")[0]))
    )
    h, top, *ticks = scale
    T = ticks[-1]
    need(top == 2 * h and ticks == list(range(1, T + 1)))
    x0, base = next(
        (
            p[0][1]
            for p in paths
            if len(p) == 1 and p[0][1].x == points[0].x and p[0][2].x > points[-1].x
        ),
        (None, None),
    )
    need(base is not None)
    labels = [(w[4], w[0], w[3]) for w in page.get_text("words")]
    need(
        any(
            t == str(T) and abs(x - points[-1].x) < 5 and 10 < y - base < 25
            for t, x, y in labels
        )
    )
    need(
        any(
            t == str(h) and 0 < x0 - x < 45 and abs(y - points[-1].y) < 9
            for t, x, y in labels
        )
    )
    p = int(number(r"\(t/T\)\^(\d+)", text))
    q = int(number(r"k u\^(\d+)", text))
    L = number(r"next (\d+)", text)
    total = number(r"admits ([\d/]+)", text)
    pump = number(r"removes ([\d/]+)", text)
    t, k = s.symbols("t k", real=True)
    law = h * (t / T) ** p
    if "H[2 -" in text:
        law = 2 * h - law
    need(base > points[-1].y)
    for pt in points:
        arg = (pt.x - x0) * T / (points[-1].x - x0)
        need(
            abs(float(law.subs(t, arg)) - h * (base - pt.y) / (base - points[-1].y))
            < 0.01
        )
    first = s.integrate(law, (t, 0, T))
    rate = h + k * t**q
    (coeff,) = s.solve(first + s.integrate(rate, (t, 0, L)) - total, k)
    net = rate.subs(k, coeff) - pump
    (root,) = [z for z in s.solve(net, t) if z.is_real and 0 < z < L]
    change = s.integrate(net, t)
    values = [change.subs(t, z) for z in (0, root, L)]
    need(min(net.subs(t, 0), net.subs(t, L)) + pump >= 0)
    if "shortfall" in text:
        answer = -min(values)
    elif "spills" in text:
        need(number(r"holds ([\d/]+)", text) == first and net.subs(t, 0) > 0)
        answer = max(values)
        need(first + values[-1] >= answer)
    else:
        need("capacity" in text and first + min(values) >= 0)
        answer = first + max(values)
    results = [f"{T}, {h}", str(first), str(coeff)]
    if "net rate in stage two" in text:
        results.append(f"{net.subs(t, 0)} + ({coeff})u^{q}")
    if "elapsed time" in text:
        results.append(str(T + root))
    results.append(str(answer))
    marks = list(map(int, re.findall(r"\[(\d+)\]", text)))
    need(len(results) == len(marks) and sum(marks) == number(r"(\d+) marks", text))
    return results


def solve_choice(page, raw, paths):
    head, *opts = re.split(r"\n[A-E]\n", raw.split("ATHENA")[0])
    need(len(opts) == 5)
    stem = " ".join(head.split())
    opts = [o.strip() for o in opts]
    if "positive zero" in stem:
        lines = [p[0] for p in paths if len(p) == 1 and p[0][1].x != p[0][2].x]
        _, start, end = next(l for l in lines if l[1].y != l[2].y)
        (base,) = [l[1].y for l in lines if l[1].x == start.x and l[1].y == l[2].y]
        zero = start.x + (base - start.y) * (end.x - start.x) / (end.y - start.y)
        (label,) = [
            w[4]
            for w in page.get_text("words")
            if abs(w[0] - zero) < 6 and 0 < w[3] - base < 24
        ]
        stem = re.sub(r"\ba\b", label, stem)

    def n(pattern):
        return int(number(pattern, stem))

    if "pupil counts" in stem:
        rings = sorted(
            [
                v["rect"]
                for v in page.get_drawings()
                if len(v["items"]) == 4 and v["items"][0][0] == "c"
            ],
            key=lambda r: r.x0,
        )
        need(len(rings) == 2)
        counts = {}
        for x, y, u, v, t, *_ in page.get_text("words"):
            if t.isdigit() and rings[0].y0 < y < rings[0].y1:
                mask = tuple(
                    ((x + u - r.x0 - r.x1) ** 2 + (y + v - r.y0 - r.y1) ** 2)
                    < r.width**2
                    for r in rings
                )
                counts[mask] = int(t)
        both = counts[True, True]
        answer = F(both, both + counts[True, False])
        opts = list(map(F, opts))
    elif "spinner" in stem:
        (sector,) = [
            v for v in page.get_drawings() if v["fill"] and len(v["items"]) > 10
        ]
        import math

        origin = sector["items"][0][1]
        end = sector["items"][-1][2]
        if end == origin:
            end = sector["items"][-2][2]
        angle = n(r"(\d+) deg")
        need(
            abs(math.degrees(math.atan2(origin.y - end.y, end.x - origin.x)) - angle)
            < 0.01
        )
        answer = F(n(r"In (\d+) independent") * angle, 360)
        opts = list(map(F, opts))
    elif "Which graph" in stem:
        answer = (n(r"x - (\d+)"), -n(r"\| - (\d+)"))
        opts = [tuple(map(int, o.split()[2:])) for o in opts]
        graphs = [p for p in paths if len(p) == 2]
        axes = [
            p[0]
            for p in paths
            if len(p) == 1
            and p[0][1].y == p[0][2].y
            and 180 < p[0][2].x - p[0][1].x < 250
        ]
        for g, line, (x, y) in zip(graphs, axes, opts, strict=True):
            v = g[0][2]
            (origin,) = [
                l[0][1].x
                for l in paths
                if len(l) == 1
                and l[0][1].x == l[0][2].x
                and l[0][1].y > line[1].y > l[0][2].y
            ]
            need(
                g[0][1].y < v.y
                and g[1][2].y < v.y
                and abs(v.x - origin - 8 * x) < 0.1
                and abs(line[1].y - v.y - 6 * y) < 0.1
            )
    elif "derivative" in stem:
        if "linear function" in stem:
            a = n(r"\(1, (\d+)\)") - n(r"\(0, (\d+)\)")
            (diag,) = [
                l[0]
                for l in paths
                if len(l) == 1 and l[0][1].x != l[0][2].x and l[0][1].y != l[0][2].y
            ]
            (base,) = [
                l[0][1].y
                for l in paths
                if len(l) == 1 and l[0][1].x == diag[1].x and l[0][2].x > diag[2].x
            ]
            need(abs(diag[1].y - diag[2].y - a * (base - diag[1].y)) < 0.01)
        else:
            a = n(r"\((\d+) x")
        b = n(r"\)\^(\d+)")
        x = s.Symbol("x")
        answer = s.expand(s.diff((a * x + 1) ** b, x))

        def expression(o):
            c, d, e = map(int, re.fullmatch(r"(\d+)\((\d+)x \+ 1\)\^(\d+)", o).groups())
            return s.expand(c * (d * x + 1) ** e)

        opts = list(map(expression, opts))
    elif "period" in stem:
        if "sinusoidal" in stem:
            (trace,) = [p for p in paths if len(p) > 100]
            need(
                trace[0][1].y < trace[128][1].y
                and abs(trace[0][1].y - trace[256][1].y) < 0.01
            )
            need(n(r"pi/(\d+)") == n(r"2pi/(\d+)"))
            answer = F(2, n(r"pi/(\d+)"))
        else:
            answer = F(2, n(r"sin\((\d+) x"))
        opts = [
            F(o.replace("pi", "") if not o.startswith("pi") else "1" + o[2:])
            for o in opts
        ]
    elif "maximises" in stem:
        vertex = n(r"n - (\d+)") + F(7, 10)
        answer = max(range(21), key=lambda z: 100 - (z - vertex) ** 2)
        opts = list(map(F, opts))
    elif "pupils" in stem or "trials" in stem:
        answer = (
            F(n(r"(\d+) study both"), n(r"(\d+) study art"))
            if "pupils" in stem
            else F(n(r"(\d+) independent"), 3)
        )
        opts = list(map(F, opts))
    else:
        if "domain" in stem:
            a = n(r"sqrt\(x - (\d+)")
            fn = lambda z: z > a
        elif "range" in stem:
            a = n(r"\^2 - (\d+)")
            fn = lambda z: z >= -a
        elif "strictly positive" in stem:
            a = n(r"k - (\d+)")
            fn = lambda z: z - a > 0
        else:
            a = n(r"x\^2 > (\d+)")
            fn = lambda z: z * z > a * a

        # One representative per open interval and every included boundary.
        def test(o, z):
            var, op, b = o.split()
            v = abs(z) if var == "|x|" else z
            return {
                ">": v > int(b),
                ">=": v >= int(b),
                "<": v < int(b),
                "<=": v <= int(b),
            }[op]

        need(all(abs(int(o.split()[-1])) == a for o in opts))
        probes = (-a - 1, -a, 0, a, a + 1)
        answer = tuple(map(fn, probes))
        opts = [tuple(test(o, z) for z in probes) for o in opts]
    need(len(set(opts)) == 5 and opts.count(answer) == 1)
    return opts.index(answer)


def solve_contact(text, paths):
    x = s.Symbol("x", real=True)
    if "linear function" in text:
        (a, b), (c, d) = [
            tuple(map(int, pair)) for pair in re.findall(r"\((\d+), (-?\d+)\)", text)
        ]
        g = s.Rational(d - b, c - a) * (x - a) + b
        (line,) = [
            p[0]
            for p in paths
            if len(p) == 1 and p[0][1].x != p[0][2].x and p[0][1].y != p[0][2].y
        ]
        (axis,) = [
            p[0][1].y
            for p in paths
            if len(p) == 1 and p[0][1].x == line[1].x and p[0][2].x > line[2].x
        ]
        need(abs((axis - line[1].y) * (d - b) - b * (line[1].y - line[2].y)) < 0.1)
    else:
        m, c = re.search(r"g\(x\) = (\d+)x ([+-]\d+)", text).groups()
        g = int(m) * x + int(c)
    rule = text.split("f(x) = ")[1].split(",")[0]
    sine = rule == "sin(pi g(x))"
    if rule.startswith("g(x)^"):
        f = g ** int(rule[-1])
    else:
        f = {
            "1/g(x)": 1 / g,
            "ln(g(x))": s.log(g),
            "exp(g(x))": s.exp(g),
            "sin(pi g(x))": s.sin(s.pi * g),
        }[rule]
    if sine:
        need("-1/2 < g(x) < 1/2" in text)
        (a,) = s.solve(g, x)
        first = s.periodicity(f, x)
    else:
        target = number(r"which f\(x\) = ([\d/]+)", text)
        need("g(x) > 0" in text or rule == "exp(g(x))")
        (a,) = [
            r for r in s.solve(f - target, x) if rule == "exp(g(x))" or g.subs(x, r) > 0
        ]
        first = a
    slope = s.diff(f, x).subs(x, a)
    results = [str(first), str(slope).replace("*", "")]
    if "inverse function" in text:
        results.append(str(1 / slope).replace("*", ""))
    elif "intercept" in text:
        results.append(str(f.subs(x, a) - slope * a))
    if len(results) == 3 and "(c)" not in text:
        results[1] += ", " + results.pop()
    marks = re.findall(r"\[(\d+)\]", text)
    need(
        len(results) == len(marks)
        and sum(map(int, marks)) == number(r"(\d+) marks", text)
    )
    return results


def read(data):
    with pdf.open(stream=data, filetype="pdf") as doc:
        out = []
        for page in doc:
            raw = page.get_text()
            need("STUDENT" in raw and "TEACHER" not in raw)
            need(
                all(
                    25 < w[0] < w[2] < 564 and 18 < w[1] < w[3] < 834
                    for w in page.get_text("words")
                )
            )
            pix = page.get_pixmap(colorspace=pdf.csGRAY)
            need(min(pix.samples) < 40)
            paths = [v["items"] for v in page.get_drawings()]
            out.append(
                solve_contact(" ".join(raw.split()), paths)
                if "EXAM 1" in raw
                else solve_long(page, " ".join(raw.split()), paths)
                if "SECTION B" in raw
                else solve_choice(page, raw, paths)
            )
        return out

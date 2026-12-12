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


def read_rate_axes(page, text, paths):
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
    need(base > points[-1].y)
    return h, T, points, base, x0


def solve_light(text, paths):
    x = s.Symbol("x", nonnegative=True)
    if "marked point" in text:
        T, H = map(int, re.search(r"\((\d+), (\d+)\)", text).groups())
        (trace,) = [v for v in paths if len(v) > 100]
    else:
        T, H = (int(number(k + r" = (\d+)", text)) for k in ("T", "H"))
        trace = []
    if "sin(" in text:
        f = H * s.sin(s.pi * x / (2 * T))
        first = s.periodicity(f, x)
    else:
        power = (
            s.Rational(1, 2) if "sqrt" in text else int(number(r"\(x/T\)\^(\d+)", text))
        )
        f = H * (x / T) ** power
        first = s.diff(f, x).subs(x, T)
    if trace:
        start, end = trace[0][1], trace[-1][2]
        need(end.x > start.x and end.y < start.y)
        import math

        measure = s.lambdify(x, f, "math")
        for _, _, pt in trace:
            z = T * (pt.x - start.x) / (end.x - start.x)
            need(
                math.isclose(
                    measure(z), H * (start.y - pt.y) / (start.y - end.y), abs_tol=0.004
                )
            )
    results = [first]
    if "mean rate" in text:
        results.append((f.subs(x, T) - f.subs(x, 0)) / T)
    minimum = s.Rational(number(r"at least ([\d/]+) lumens", text))
    (threshold,) = [r for r in s.solve(f - minimum, x) if r.is_real and 0 <= r <= T]
    results.append(threshold)
    controller = x**2 / T if "n^2/T" in text else x
    if "order of composition" in text:
        setting = number(r"and n = (\d+)", text)
        results.append(f.subs(x, controller.subs(x, setting)))
    low, high = map(
        s.Rational, re.search(r"anywhere in \[([\d/]+), ([\d/]+)\]", text).groups()
    )
    (bound,) = s.solve(controller * low - threshold, x)
    if bound.is_rational:
        results.append(bound)
    else:
        need(bound**2 == s.Rational(2 * T * T, 3))
        results.append(f"{T} sqrt(2/3)")
    (ceiling,) = s.solve(controller * high - T, x)
    results.append(
        ", ".join(map(str, range(s.ceiling(bound), s.floor(ceiling) + 1))) or "None"
    )
    marks = list(map(int, re.findall(r"\[(\d+)\]", text)))
    need(len(results) == len(marks) and sum(marks) == number(r"(\d+) marks", text))
    return list(map(str, results))


def solve_long(page, text, paths):
    if "dimmer" in text:
        return solve_light(text, paths)
    if "Delivery time" in text or "trolley" in text or "rectangular nursery" in text:
        return solve_applied(text, paths)
    if "halfway through" in text:
        h, T = (int(number(k + r" = (\d+)", text)) for k in ("H", "T"))
        points = []
    else:
        h, T, points, base, x0 = read_rate_axes(page, text, paths)
    p = int(number(r"\(t/T\)\^(\d+)", text))
    q = 1 if "k u, where" in text else int(number(r"k u\^(\d+)", text))
    L = number(r"next (\d+)", text)
    total = number(r"admits ([\d/]+)", text)
    pump = number(r"removes ([\d/]+)", text)
    units = re.findall(r"(kilolitres|litres) per (minute|hour|second)", text)
    need(
        len(units) == 2
        and units[0] == units[1]
        and f"Time t is in {units[0][1]}s" in text
    )
    need(f"next {L} {units[0][1]}s" in text and f"admits {total} {units[0][0]}" in text)
    t, k = s.symbols("t k", real=True)
    law = h * (t / T) ** p
    if "H[2 -" in text:
        law = 2 * h - law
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
    results = [
        f"{T}, {h}" if points else str(law.subs(t, s.Rational(T, 2))),
        str(first),
        str(coeff),
    ]
    if "net rate in stage two" in text:
        results.append(f"{net.subs(t, 0)} + ({coeff})u^{q}")
    if "elapsed time" in text:
        results.append(str(T + root))
    results.append(str(answer))
    marks = list(map(int, re.findall(r"\[(\d+)\]", text)))
    need(len(results) == len(marks) and sum(marks) == number(r"(\d+) marks", text))
    return results


def solve_applied(text, paths):
    x = s.Symbol("x", real=True)
    results = []
    if "Delivery time" in text:
        if "boundary" in text:
            b = number(r"f\(x\) 0 (\d+) x", text)
            (trace,) = [v for v in paths if len(v) > 100]
            need(trace[0][1].y > trace[-1][2].y)
        else:
            b = number(r"Here b = (\d+)", text)
        k = 1 / s.integrate(x**2, (x, 0, b))
        cutoff = number(r"X > ([\d/]+)", text)
        tail = s.integrate(k * x**2, (x, cutoff, b))
        results.extend([k, tail])
        if "mean delivery" in text:
            results.append(s.integrate(k * x**3, (x, 0, b)))
        w = s.Rational(number(r"probability ([\d/]+)", text))
        left = w * tail
        right = (1 - w) * (b - cutoff) / b
        results.append(left + right)
        if "Given a late" in text:
            results.append(left / (left + right))
        results.append(2 * left * right / (left + right) ** 2)
    elif "trolley" in text:
        if "graph" in text:
            h, T = map(int, re.search(r"motion\. -(\d+) (\d+) t v", text).groups())
            (line,) = [
                v[0]
                for v in paths
                if len(v) == 1 and v[0][1].x != v[0][2].x and v[0][1].y != v[0][2].y
            ]
            need(
                line[1].y > line[2].y
                and any(
                    len(v) == 1 and v[0][1].y == line[2].y == v[0][2].y for v in paths
                )
            )
        else:
            h, T = (
                int(number(r"v\(0\) = -(\d+)", text)),
                int(number(r"T = (\d+)", text)),
            )
        end = number(r"t <= (\d+)", text)
        slope = s.Rational(h, T)
        velocity = slope * (x - T)
        position = s.integrate(velocity, x)
        results.extend([slope, -position.subs(x, T)])
        if "total distance" in text:
            results.append(s.integrate(abs(velocity), (x, 0, end)))
        finish = position.subs(x, end)
        results.append(finish)
        if "reversal time" in text:
            results.append(s.solve(velocity + number(r"when d = ([\d/]+)", text), x)[0])
        lower, upper = map(
            int, re.search(r"between (-\d+) and (\d+) metres", text).groups()
        )
        limit = (upper - finish) / end
        need(0 <= limit <= h and position.subs(x, T) >= lower)
        results.append(limit)
    else:
        if "diagram" in text:
            width = int(number(r"length = (\d+)", text))
            need(any(len(v) == 3 for v in paths))
        else:
            width = int(number(r"are (\d+) metres", text))
        area = x * (width - 2 * x)
        top = s.solve(s.diff(area, x), x)[0]
        results.extend([f"x({width} - 2x), 0 < x < {width // 2}", top])
        if "area fall" in text:
            results.append(area.subs(x, top) - area.subs(x, top + 1))
        margin = number(r"path of width ([\d/]+)", text)
        revised = (x - margin) * (width - 2 * x)
        opt = s.solve(s.diff(revised, x), x)[0]
        results.append(opt)
        if "that maximum" in text:
            results.append(revised.subs(x, opt))
        bound = number(r"at least ([\d/]+)", text)
        results.append(
            ", ".join(
                str(j) for j in range(1, width // 2) if revised.subs(x, j) >= bound
            )
        )
    marks = list(map(int, re.findall(r"\[(\d+)\]", text)))
    need(len(results) == len(marks) and sum(marks) == number(r"(\d+) marks", text))
    return list(map(str, results))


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
        vertex = n(r"n - (\d+)") + number(r" - (0\.\d+)\)", stem)
        lower, upper = map(int, re.search(r"from (\d+) to (\d+)", stem).groups())
        need(0 <= lower < upper <= 100)
        objective = {z: -((z - vertex) ** 2) for z in range(lower, upper + 1)}
        (answer,) = [z for z, v in objective.items() if v == max(objective.values())]
        opts = list(map(F, opts))
    elif "pupils" in stem or "trials" in stem:
        answer = (
            F(n(r"(\d+) study both"), n(r"(\d+) study art"))
            if "pupils" in stem
            else n(r"(\d+) independent") * number(r"success probability ([\d/]+)", stem)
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


def solve_retry(text, paths):
    from math import comb

    n = int(number(r"contains (\d+) messages", text))
    need(3 <= n <= 8)
    if "bars" in text:
        a, b = map(int, re.search(r"Relative mass (\d+) 0 (\d+) 1 X", text).groups())
        bars = [v[0][1] for v in paths if len(v) == 1 and v[0][0] == "re"]
        need(len(bars) == 2 and abs(bars[0].height * b - bars[1].height * a) < 0.1)
    else:
        a, b = map(int, re.search(r"is (\d+) : (\d+)", text).groups())
    x = s.Symbol("x")
    (p,) = [
        r
        for r in s.solve(a * n * x * (1 - x) ** (n - 1) - b * (1 - x) ** n, x)
        if 0 < r < 1
    ]
    masses = [comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(n + 1)]
    results = [p]
    if "at least one" in text:
        results.append(sum(masses[1:]))
    if "expected value" in text:
        results.append(sum(i * v for i, v in enumerate(masses)))
    if "Given X" in text:
        results.append(masses[1] / sum(masses[1:]))
    if "retries" in text:
        results.append(sum((i + (n - i) * p) * v for i, v in enumerate(masses)))
        if "Under this policy" in text:
            results.append(sum(v * p ** (n - i) for i, v in enumerate(masses)))
        limit = s.Rational(number(r"probability at least ([\d/]+)", text))
        k = s.ceiling(s.log(1 - limit ** (s.S.One / n)) / s.log(1 - p))
        need((1 - (1 - p) ** (k - 1)) ** n < limit <= (1 - (1 - p) ** k) ** n)
        results.append(k)
    marks = list(map(int, re.findall(r"\[(\d+)\]", text)))
    need(len(results) == len(marks) and sum(marks) == number(r"(\d+) marks", text))
    return list(map(str, results))


def read(data):
    with pdf.open(stream=data, filetype="pdf") as doc:
        out = []
        for page in doc:
            raw = (
                page.get_text()
                .replace("\xa0", " ")
                .replace("‑", "-")
                .replace("≥", ">=")
                .replace("≤", "<=")
                .replace("π", "pi")
                .replace("√(", "sqrt(")
            )
            for i, symbol in enumerate("¹²³⁴⁵", 1):
                raw = raw.replace(symbol, "^" + str(i))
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
                solve_retry(" ".join(raw.split()), paths)
                if "batch contains" in raw
                else solve_contact(" ".join(raw.split()), paths)
                if "EXAM 1" in raw
                else solve_long(page, " ".join(raw.split()), paths)
                if "SECTION B" in raw
                else solve_choice(page, raw, paths)
            )
        return out

"""Generate integer and exact rational distractors by applying competing procedures."""

import functools
import operator
from fractions import Fraction as F

from engines import require
from vce_pie.oracle.virtuoso import frac


def node(v):
    z = F(v)
    return z.numerator if z.denominator == 1 else ["div", z.numerator, z.denominator]


def candidate(kind, r):
    a, b, t, d = r.randint(2, 6), r.randint(1, 6), r.randint(2, 5), r.randint(2, 4)
    poly = ["add", ["mul", a, ["pow", "x", d]], b]
    f = a * t**d + b
    grad = d * a * t ** (d - 1)
    if kind == "composition":
        return (
            f"For $f(x)={a}x+{b}$ and $g(x)=x^{d}$, the value of $f(g({t}))$ is",
            [f, (a * t + b) ** d, a * t**d, (a * t) ** d + b, (a * t + b) * d],
            [
                "Apply the power before the affine map.",
                "Reverse the maps",
                "Drop the intercept",
                "Raise the scale factor to the power",
                "Multiply instead of exponentiating",
            ],
            "evaluate",
            poly,
            {"at": t},
        )
    if kind == "slope":
        return (
            f"The local rate of change of $y={a}x^{d}+{b}$ at $x={t}$ is",
            [grad, f, grad // d, grad + b, grad * t],
            [
                f"Use $y'={a * d}x^({d - 1})$.",
                "Use the height",
                "Omit the power factor",
                "Keep the constant",
                "Keep the exponent",
            ],
            "tangent_gradient",
            poly,
            {"at": t},
        )
    if kind == "secant":
        m = a * t ** (d - 1)
        return (
            f"For $f(x)={a}x^{d}+{b}$, the gradient of the chord joining the points at $x=0$ and $x={t}$ is",
            [m, grad, F(f, t), f - b, f],
            [
                "Divide the change in height by the run.",
                "Use the final tangent",
                "Ignore the intercept",
                "Omit division",
                "Use the final height",
            ],
            "evaluate",
            ["mul", a, ["pow", "x", d - 1]],
            {"at": t},
        )
    if kind in ("integral", "average"):
        avg = F(a * t**d, d + 1) + b
        area = t * avg
        isavg = kind == "average"
        ask = "mean value" if isavg else "area under the graph"
        return (
            f"The {ask} of $f(x)={a}x^{d}+{b}$ on $[0,{t}]$ is",
            [
                avg if isavg else area,
                area if isavg else avg,
                (avg - b) * (1 if isavg else t),
                F(f + b, 2) * (1 if isavg else t),
                f * (1 if isavg else t),
            ],
            [
                f"The antiderivative is ${a}/({d + 1}) x^({d + 1})+{b}x$. "
                + (
                    "Divide the change by interval length."
                    if isavg
                    else "Subtract the endpoint values."
                ),
                "Confuse total and mean",
                "Omit constant",
                "Use trapezoid",
                "Use right rectangle",
            ],
            "average_value" if isavg else "definite_integral",
            poly,
            {"lo": 0, "hi": t},
        )
    if kind == "binomial":
        n = t + 2
        p = F(1, d + 1)
        z = p * (1 - p) ** (n - 1)
        return (
            f"A batch contains ${n}$ independent trials with success probability ${frac(p)}$. The probability of exactly one success is",
            [n * z, z, (1 - p) ** n, 1 - (1 - p) ** n, p**n],
            [
                f"There are ${n}$ possible positions, each with probability ${frac(z)}$.",
                "Count one arrangement",
                "Count zero",
                "Count at least one",
                "Count all",
            ],
            "binomial_prob",
            0,
            {"n": n, "k": 1, "p": node(p)},
        )
    if kind == "independent":
        p = F(a, a + b + 2)
        return (
            f"Two independent switches each close with probability ${frac(p)}$. A circuit operates only when both close, and always then. Its operating probability is",
            [p * p, p, 1 - (1 - p) ** 2, (1 - p) ** 2, 2 * p * (1 - p)],
            [
                "Multiply the two independent probabilities.",
                "Assume perfect dependence",
                "Use parallel circuit",
                "Count neither",
                "Count exactly one",
            ],
            "indep_square_prob",
            0,
            {"prob": node(p)},
        )
    if kind == "inverse":
        return (
            f"For $f(x)={a}x+{b}$, the preimage of ${t}$ is",
            [F(t - b, a), F(t + b, a), a * t + b, F(1, a * t + b), F(t, a) - b],
            [
                "Subtract the intercept before dividing by the slope.",
                "Wrong sign",
                "Forward map",
                "Take reciprocal",
                "Divide too early",
            ],
            "evaluate",
            ["div", ["add", "x", -b], a],
            {"at": t},
        )
    if kind == "parameter":
        return (
            f"The quadratic $x^2-{2 * a}x+k$ has a repeated real zero. The value of $k$ is",
            [a * a, a, 4 * a * a, -a * a, 2 * a],
            [
                "Set the discriminant equal to zero, so $4k$ equals the square of the linear coefficient.",
                "Use the root",
                "Omit division by four",
                "Wrong sign",
                "Copy linear coefficient",
            ],
            "evaluate",
            ["pow", "x", 2],
            {"at": a},
        )
    if kind == "sample":
        n = 10 * t
        k = a + b
        return (
            f"A random sample of ${n}$ items contains ${k}$ defects. A second sample of ${n * 2}$ items contains ${b}$ defects. The combined sample proportion of defects is",
            [
                F(k + b, 3 * n),
                F(2 * k + b, 4 * n),
                F(k, n),
                F(b, 2 * n),
                F(k + b, 2 * n),
            ],
            [
                "Divide total defects by the combined sample size.",
                "Average proportions",
                "Use first sample",
                "Use second sample",
                "Use larger denominator only",
            ],
            "evaluate",
            ["div", "x", 3 * n],
            {"at": k + b},
        )
    if kind == "normal":
        return (
            f"A normal variable has mean ${a}$ and standard deviation ${b}$. Its standardised value at ${a + t}$ is",
            [F(t, b), F(t, b * b), F(a + t, b), -F(t, b), t * b],
            [
                "Subtract the mean and divide by the standard deviation.",
                "Use variance",
                "Omit centring",
                "Reverse subtraction",
                "Multiply by spread",
            ],
            "evaluate",
            ["div", ["add", "x", -a], b],
            {"at": a + t},
        )
    if kind == "period":
        return (
            f"The period of $y={a} cos({d} pi x)+{b}$ is",
            [F(2, d), F(1, d), 2 * d, a, F(2, a)],
            [
                "Divide a full turn by the angular frequency.",
                "Use half a turn",
                "Multiply by frequency",
                "Use amplitude",
                "Use amplitude as frequency",
            ],
            "evaluate",
            ["div", 2, d],
            {"at": 0},
        )
    if kind == "log":
        return (
            f"The solution of $ln(x-{b})={d} ln {a}$ is",
            [a**d + b, a * d + b, a**d - b, a**d, (a + b) ** d],
            [
                "Exponentiate to obtain the positive argument, then add the shift.",
                "Replace power by product",
                "Reverse shift",
                "Ignore shift",
                "Shift before power",
            ],
            "evaluate",
            ["add", ["pow", "x", d], b],
            {"at": a},
        )
    if kind == "normal line":
        return (
            f"The slope of the normal to $y={a}x^{d}+{b}$ at $x={t}$ is",
            [F(-1, grad), grad, -grad, F(1, grad), F(-1, f)],
            [
                f"The tangent gradient is ${grad}$. Take its negative reciprocal.",
                "Use tangent",
                "Negate only",
                "Omit negative",
                "Use height",
            ],
            "evaluate",
            ["div", -1, grad],
            {"at": t},
        )
    if kind == "vertex":
        return (
            f"The minimum value of $x^2-{2 * a}x+{b}$ is",
            [b - a * a, a, -a, b + a * a, b],
            [
                "Complete the square and substitute its centre.",
                "Use minimiser",
                "Reverse sign of centre",
                "Add instead of subtract",
                "Take intercept",
            ],
            "evaluate",
            ["add", ["pow", "x", 2], ["add", ["mul", -2 * a, "x"], b]],
            {"at": a},
        )
    if kind == "variance":
        return (
            f"If $X$ has variance ${t}$ then the variance of ${a} X+{b}$ is",
            [a * a * t, a * t, a * a * t + b, a * a * t + b * b, t],
            [
                "Square the scale factor. Translation leaves variance unchanged.",
                "Use linear scale",
                "Add shift",
                "Add squared shift",
                "Ignore scale",
            ],
            "evaluate",
            ["mul", t, ["pow", "x", 2]],
            {"at": a},
        )
    if kind == "density":
        return (
            f"A variable has density $2x/{t * t}$ for $0<=x<={t}$ and zero elsewhere. Its mean is",
            [F(2 * t, 3), F(t, 2), 1, F(t * t, 2), F(2, t)],
            [
                "Integrate $x$ times the density.",
                "Assume uniformity",
                "Integrate density alone",
                "Use second moment",
                "Use peak density",
            ],
            "definite_integral",
            ["div", ["mul", 2, ["pow", "x", 2]], t * t],
            {"lo": 0, "hi": t},
        )
    if kind == "iteration":
        v = a * t + b
        return (
            f"A sequence starts with $u_0={t}$ and satisfies $u_(n+1)={a}u_n+{b}$. Find $u_2$.",
            [a * v + b, v, a * a * t + b, a * a * t + 2 * b, 2 * a * t + b],
            [
                "Apply the recurrence twice, including both offsets.",
                "Stop early",
                "Drop initial offset",
                "Do not scale first offset",
                "Double multiplier",
            ],
            "evaluate",
            ["add", ["mul", a, ["add", ["mul", a, "x"], b]], b],
            {"at": t},
        )
    if kind == "conditional":
        n = 2 * a + 3 * b
        return (
            f"A bag holds ${a}$ blue and ${n - a}$ green beads. Two are drawn without replacement. Given that the first is blue, the probability that the second is blue is",
            [F(a - 1, n - 1), F(a, n), F(a, n - 1), F(a - 1, n), F(n - a, n - 1)],
            [
                "Reduce both counts by one.",
                "Use replacement",
                "Keep numerator",
                "Keep denominator",
                "Count green",
            ],
            "evaluate",
            ["div", ["add", "x", -1], n - 1],
            {"at": a},
        )
    if kind == "shift":
        return (
            f"The graph $y=x^{d}$ is translated ${a}$ units right and ${b}$ units up. Its new height at $x={t}$ is",
            [
                (t - a) ** d + b,
                (t + a) ** d + b,
                (t - a) ** d - b,
                t**d + b,
                t**d + a + b,
            ],
            [
                "Subtract the horizontal shift before applying the power, then add the vertical shift.",
                "Reverse horizontal shift",
                "Reverse vertical shift",
                "Omit horizontal shift",
                "Add both shifts vertically",
            ],
            "evaluate",
            ["add", ["pow", "x", d], b],
            {"at": t - a},
        )
    raise ValueError(kind)


def build(r, topics):
    families = {
        "Functions": ["composition", "inverse", "period", "log"],
        "Calculus": ["integral", "average", "secant", "slope"],
        "Probability": ["binomial", "independent", "normal"],
        "Statistics": ["sample"],
        "Algebra": ["parameter"],
    }
    weights = {
        k: sum(n for name, n in topics.items() if name.startswith(k)) for k in families
    }
    require(min(weights.values()) > 0, "incomplete curriculum")
    # Every assessed operation occurs once.
    for group, extra in zip(
        families,
        [
            ["shift"],
            ["normal line"],
            ["conditional", "density"],
            ["variance"],
            ["vertex", "iteration"],
        ],
        strict=True,
    ):
        families[group] += extra
    schedule = functools.reduce(operator.iadd, families.values(), [])
    r.shuffle(schedule)
    schedule.sort(
        key=lambda k: (
            -(next(weights[group] for group in families if k in families[group]) ** 0.5)
            * r.random()
        )
    )
    rows = []
    for i, kind in enumerate(schedule, 1):
        for _ in range(100):
            stem, values, notes, op, expr, params = candidate(kind, r)
            if len(set(values)) == 5 and all(q["stem"] != stem for q in rows):
                break
        else:
            raise ValueError(kind)
        order = r.sample(range(5), 5)
        key = "ABCDE"[order.index(0)]
        rows.append(
            {
                "id": f"A{i}",
                "stem": stem,
                "family": kind,
                "choices": [frac(values[j]) for j in order],
                "notes": [notes[j] for j in order],
                "key": key,
                "task": {
                    "id": f"A{i}",
                    "expr": expr,
                    "op": op,
                    "params": params,
                    "answer": node(values[0]),
                    "options": [node(values[j]) for j in order],
                    "key": key,
                },
            }
        )
    return rows

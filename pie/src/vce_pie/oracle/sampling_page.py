"""Publication path for investigations into identifiability from displacement data."""

import pymupdf
import sympy as s

from .harmonics import check_mode
from .sampling_lab import design, measure, x
from .sampling_reader import solve

LABELS = {
    "velocity": "velocity at t = 1/2",
    "position": "position at t = 1/2",
    "mean": "mean position over the first second",
}


def page(title):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)

    def text(y, line, size=11, bold=False, left=44):
        font = "hebo" if bold else "helv"
        if (
            left + pymupdf.get_text_length(line, fontname=font, fontsize=size) > 561
            or y > 808
        ):
            raise ValueError("Page overflow")
        p.insert_text((left, y), line, fontname=font, fontsize=size, color=(0,))

    text(51, title, 18, True)
    return doc, p, text


def student(q):
    doc, p, text = page("Mathematical Methods   /   Motion")
    text(
        85,
        "A cart moves on a straight track. Its position s(t) metres is differentiable for 0 <= t <= 3,",
    )
    text(
        103,
        "where t is time in seconds and s(0) = 0. Define D(t) = s(t + 1) - s(t) for 0 <= t <= 2.",
    )
    text(
        121,
        "D is a polynomial of degree at most two. The plotted observations are exact.",
    )
    text(152, "Displacement D(t) in metres", 10, True, 92)
    for i in range(-5, 6):
        yy = 273 - i * 19
        text(yy + 3, str(i), 9, left=104)
        p.draw_line(
            (125, yy), (467, yy), color=(0.64 if i else 0,), width=0.55 if i else 1
        )
    for j, h in enumerate(q["heights"]):
        xx = 160 + 135 * j
        p.draw_line((xx, 171), (xx, 375), color=(0.55,), width=0.6)
        text(390, str(j), 10, left=xx - 3)
        p.draw_circle((xx, 273 - 19 * h), 4.5, fill=(0,), color=(0,))
    text(389, "t (s)", 10, left=473)
    text(
        425,
        "(a) Find D(t) and show how the observations determine its coefficients.   [3]",
    )
    text(
        494,
        "(b) Suppose s is a polynomial. Find it and explain why it is unique.   [4]",
    )
    text(583, f"(c) Find the {LABELS[q['goal']]} for this polynomial model.   [2]")
    text(
        651,
        "(d) Drop the polynomial assumption on s. Keep all the initial conditions, including D(t).",
    )
    text(669, "The velocity at every integer time still agrees with the model in (b).")
    for j, goal in enumerate(q["extra"]):
        text(687 + 18 * j, f"The {LABELS[goal]} also agrees with (b).")
    text(
        687 + 18 * len(q["extra"]),
        "Must the answer to (c) stay the same? Prove it or construct a counterexample.   [4]",
    )
    data = doc.tobytes(no_new_id=True)
    doc.close()
    return data


def fmt(expr):
    return str(expr).replace("**", "^").replace("x", "t").replace("*", " ")


def teacher(q):
    doc, _, text = page("Motion   /   Worked solution and marking")
    g, p, h = q["g"], q["p"], q["mode"]
    a, b, c = q["heights"]
    unit = "m/s" if q["goal"] == "velocity" else "m"
    lines = [
        "Development investigation     /     13 marks     /     Difficulty uncalibrated",
        f"(a) Read D(0), D(1), D(2) as {a}, {b}, {c}.   [1]",
        f"The first difference is {b - a} and the second is {c - 2 * b + a}.   [1]",
        f"Interpolate to get D(t) = {fmt(g)}.   [1]",
        "(b) A polynomial of positive degree n has first difference of degree n - 1. Use a cubic.   [1]",
        "For p(t) = A t^3 + B t^2 + C t, compare 3A, 3A + 2B and A + B + C with D.   [1]",
        f"Using p(0) = 0 gives p(t) = {fmt(p)}.   [1]",
        "Two solutions differ by a periodic polynomial, necessarily constant and zero at 0.   [1]",
        "Alternative: interpolate positions at times 0, 1, 2, 3 and check the difference identity.",
        "(c) "
        + {
            "velocity": "Differentiate p, then substitute 1/2.",
            "position": "Evaluate p at 1/2.",
            "mean": "Integrate p over [0, 1] and divide by the duration.",
        }[q["goal"]]
        + "   [1]",
        f"The {LABELS[q['goal']]} is {q['answer']} {unit}.   [1]",
        "(d) No. Use the alternative position p(t) + h(t), where",
        f"h(t) = {fmt(h)}.   [1]",
        "This is differentiable and one-periodic with h(0) = 0, so D is unchanged.   [1]",
        f"h'(t) = {fmt(h.diff(x))}. At integer times it vanishes.   [1]",
        *[f"The perturbation of the {LABELS[o]} is zero." for o in q["extra"]],
        f"The answer changes by {fmt(q['change'])} {unit}, which is nonzero.   [1]",
        "Accept any valid counterexample. Check all observations as well as the changed result.",
        "Ask which assumption excludes a nonconstant periodic term. Do not infer intent from a number.",
    ]
    for j, line in enumerate(lines):
        text(93 + j * 34, line, 10.25, j in (0, 11))
    data = doc.tobytes(no_new_id=True)
    doc.close()
    return data


def verify(q):
    data = student(q)
    report = solve(data)
    if (
        tuple(report["heights"]) != q["heights"]
        or report["goal"] != q["goal"]
        or tuple(report["extra"]) != q["extra"]
        or str(q["answer"]) != report["answer"]
        or report["coeffs"] != [str(q["p"].coeff(x, j)) for j in range(4)]
    ):
        raise ArithmeticError("Different printed model")
    h, p = q["mode"], q["p"]
    if (
        s.expand(p.subs(x, x + 1) - p - q["g"]) != 0
        or p.subs(x, 0) != 0
        or any(q["g"].subs(x, j) != v for j, v in enumerate(q["heights"]))
        or not h.is_polynomial(
            s.sin(2 * s.pi * x),
            s.sin(4 * s.pi * x),
            s.sin(6 * s.pi * x),
            s.cos(2 * s.pi * x),
            s.cos(4 * s.pi * x),
            s.cos(6 * s.pi * x),
        )
        or h.subs(x, 0) != 0
        or s.simplify(h.subs(x, x + 1) - h) != 0
        or h.diff(x).subs(x, 0) != 0
        or any(measure(h, g) != 0 for g in q["extra"])
        or measure(h, q["goal"]) != q["change"]
        or q["change"] == 0
    ):
        raise ArithmeticError("Counterexample or proof rejected")
    check = check_mode(str(h).replace("x", "t"), q["goal"], q["extra"])
    if check != ("witness", str(q["change"])):
        raise ArithmeticError("Frequency-space counterexample rejection")
    return data, teacher(q), report


def publish(seed, goal, extra=()):
    return verify(design(seed, goal, extra))

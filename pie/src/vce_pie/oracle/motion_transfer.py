"""Synthesize a loss of information, then design a measurement that repairs it."""

import re
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import accumulate, combinations, pairwise, product
from math import log
from random import Random

import sympy as sp

from .exam_learning import Task, tokens, trained
from .sampling_page import page


@dataclass(frozen=True)
class Design:
    times: tuple
    heights: tuple
    log: tuple
    choices: tuple
    works: tuple
    changes: tuple


def invent(seed, n=4):
    if n not in (4, 5):
        raise ValueError("Only four or five stages")
    rng = Random(seed)
    times = tuple(accumulate([2 * rng.randint(1, 2) for _ in range(n)], initial=0))
    ranges = list(combinations(range(n + 1), 2))

    def vector(i, j):
        return sp.Matrix([[int(i <= k < j) for k in range(n)]])

    def stamp(r):
        return tuple(times[k] for k in r)

    signs = list(product((1, -1), repeat=n))
    rng.shuffle(signs)
    rng.shuffle(ranges)
    total = vector(0, n)
    for s in signs:
        if sum(a != b for a, b in pairwise(s)) < 2:
            continue
        target = sp.Matrix([s])
        for u in ranges:
            if u == (0, n):
                continue
            m = total.col_join(vector(*u))
            if m.col_join(target).rank() == m.rank():
                continue
            witness = next(d for d in m.nullspace() if (target * d)[0])
            if max(map(abs, witness)) > 1:
                continue
            options = {True: [], False: []}
            for v in ranges:
                extra = m.col_join(vector(*v))
                if extra.rank() != 3:
                    continue
                options[extra.col_join(target).rank() == 3].append(v)
            if not options[True] or len(options[False]) < 2:
                continue
            for _ in range(24):
                heights = tuple(b * rng.randint(2, 5) for b in s)
                x = sp.Matrix(
                    [a * (v - u0) // 2 for a, u0, v in zip(heights, times, times[1:])]
                )
                if 0 in m * x or abs((m * x)[0]) == abs((m * x)[1]):
                    continue
                good = rng.sample(options[True], min(len(options[True]), 1 + seed % 2))
                picks = good + rng.sample(options[False], 3 - len(good))
                rng.shuffle(picks)
                return Design(
                    times,
                    heights,
                    stamp(u),
                    tuple(map(stamp, picks)),
                    tuple(i for i, v in enumerate(picks) if v in good),
                    tuple(map(int, witness)),
                )
    raise ValueError("No separating experiment")


def parse(text):
    m = re.fullmatch(
        r"让学生判断哪些观测足以确定总路程(?:，([45])段运动)?(?:，(10|11|12)分)?。?",
        text.strip(),
    )
    if not m:
        raise ValueError("可指定 4 或 5 段运动，10 至 12 分。无法识别的限制未接受。")
    return int(m[1] or 4), int(m[2] or 11)


def wording(q, flags):
    a, b = q.log
    first, second = ["average velocity" if avg else "displacement" for avg in flags[:2]]
    third = "mean speed of" if flags[2] else "total distance travelled by"
    return (
        f"Find the {first} of the cart from t = {a} to t = {b}.",
        f"Find the {second} of the cart over the whole trip.",
        f"Find the {third} the cart over the whole trip.",
    )


def choose(q, budget, model):
    # A rate needs both an accumulated quantity and a duration. Never drop that step.
    candidates = []
    for flags in product((False, True), repeat=3):
        prompts = wording(q, flags)
        probs = [
            model.predict(Task("2", i == 0, tokens(w), 0, "", 0)) if model else 0.5
            for i, w in enumerate(prompts)
        ]
        for marks in product((1, 2), repeat=3):
            if sum(marks) + 6 != budget or any(
                avg and m < 2 for avg, m in zip(flags, marks, strict=True)
            ):
                continue
            if marks[1] == marks[2] == 1:
                continue
            score = sum(
                log(p if m == 2 else 1 - p) for m, p in zip(marks, probs, strict=True)
            )
            candidates.append((score, marks, flags))
    if not candidates:
        raise ValueError("No defensible mark allocation")
    return max(candidates, key=lambda t: t[0])[1:]


def values(q, flags):
    x = [a * (b - c) // 2 for a, b, c in zip(q.heights, q.times[1:], q.times)]
    a, b = q.log
    trip = q.times[-1]
    amounts = (sum(x[q.times.index(a) : q.times.index(b)]), sum(x), sum(map(abs, x)))
    results = tuple(
        F(v, length if avg else 1)
        for v, length, avg in zip(amounts, (b - a, trip, trip), flags, strict=True)
    )
    return x, amounts, results


def student(q, marks, flags):
    doc, p, put = page("Mathematical Methods   /   Motion and measurement")
    put(
        84,
        "A cart moves on a straight track. The graph shows velocity v (m/s) against time t (s).",
    )
    put(
        103,
        "Each straight segment joins the marked points. Give exact answers and show your reasoning.",
    )
    T = q.times[-1]

    def X(t):
        return 86 + 430 * t / T

    def Y(v):
        return 225 - 16 * v

    for v in range(-5, 6):
        p.draw_line(
            (X(0), Y(v)), (X(T), Y(v)), width=0.55, color=(0.68,) if v else (0.3,)
        )
        put(Y(v) + 3, str(v), 9, left=62)
    put(133, "v", 10, True, 83)
    put(326, "t", 10, True, 536)
    points = [(0, 0)]
    for a, b, v in zip(q.times, q.times[1:], q.heights):
        points.extend([((a + b) // 2, v), (b, 0)])
    for t, v in points:
        p.draw_line((X(t), Y(-5)), (X(t), Y(5)), width=0.45, color=(0.72,))
        put(325, str(t), 9, left=X(t) - (5 if t > 9 else 2.5))
    p.draw_polyline([(X(t), Y(v)) for t, v in points], width=1.65, color=(0,))
    for t, v in points:
        p.draw_circle((X(t), Y(v)), 2.3, color=(0,), fill=(0,))
    for i, (text, m) in enumerate(zip(wording(q, flags), marks, strict=True)):
        put(363 + 39 * i, f"({'abc'[i]}) {text}   [{m}]")
    put(
        488,
        "A second run has the same vertex times, zero velocities and signs between stops.",
    )
    put(
        507,
        "Its nonzero vertex heights may vary. The graph is still linear between consecutive vertices.",
    )
    put(526, "Only the two results in (a) and (b) are known to be unchanged.")
    put(
        567,
        "(d) Must the total distance be unchanged? Prove your answer or give a counterexample.   [3]",
        10.6,
    )
    put(
        636,
        "(e) One extra reading records the displacement over a chosen time interval.",
    )
    put(
        655,
        "Which of these readings, taken individually, would always determine the total distance?",
        left=62,
    )
    put(
        674,
        "Justify each decision. The extra reading need not equal its first-run value.   [3]",
        left=62,
    )
    for i, (a, b) in enumerate(q.choices):
        put(716, f"{'ABC'[i]}   [{a}, {b}] seconds", 11, True, 65 + 162 * i)
    put(781, "Research draft     /     Use separate working paper", 9)
    data = doc.tobytes(no_new_id=True)
    doc.close()
    return data


def teacher(q, marks, flags, proof):
    x, amounts, results = values(q, flags)
    doc, _, put = page("Motion and measurement   /   Marking guide")
    lines = [
        "Let x list the signed areas in metres, one per triangle, in time order.",
        "Each entry is half the base times the signed height. The first run gives x = "
        + str(tuple(x))
        + ".",
    ]
    for i, (m, avg, v) in enumerate(zip(marks, flags, results, strict=True)):
        action = (
            "Sum the signed areas in the interval",
            "Sum all signed areas",
            "Sum the absolute areas",
        )[i]
        unit = "m/s" if avg else "m"
        if m == 2:
            lines.append(f"({'abc'[i]}) {action} (method mark).   [1]")
        lead = "Divide by the interval duration. " if avg else ""
        lines.append(
            ("" if m == 2 else f"({'abc'[i]}) ")
            + lead
            + f"Correct result with units and working: {v} {unit}.   [1]"
        )
    lines.append(
        f"Interval displacement = {amounts[0]} m. Net = {amounts[1]} m. Distance = {amounts[2]} m."
    )
    alt = tuple(a + d for a, d in zip(x, q.changes, strict=True))
    lines += [
        "(d)   The two readings fix the whole signed area and the interval signed area.   [1]",
        f"Use x = {alt}. Set each height to twice its entry divided by its base.   [1]",
        f"Signs and both sums agree, but the distance changes from {amounts[2]} to {sum(map(abs, alt))} m.   [1]",
        "(e)   Let S be the whole displacement, L the displacement in (a) and E the extra one.",
        "For each valid reading, the weights below give distance as aS + bL + cE.",
        "For a failed reading, add the listed change to x. It preserves S, L, E and all signs.",
    ]
    for k, (weights, change) in enumerate(proof["checks"]):
        note = f"yes, (a,b,c) = {weights}" if weights else f"no, change x by {change}"
        lines.append(f"{'ABC'[k]}   {note}.   [1]")
    lines += [
        "Alternative: group triangles by direction and solve for the two directional totals.",
        "Accept any valid witness or proof. Do not penalise carried errors twice.",
        "Follow-up: can two journeys have the same endpoints but different lengths?",
        "If a student adds signed areas, ask for the two directional totals before inferring why.",
        "Local PDF check only. Time, marks and originality await external review. HOLD.",
    ]
    for i, line in enumerate(lines):
        put(91 + 30 * i, line, 10.3)
    data = doc.tobytes(no_new_id=True)
    doc.close()
    return data


def publish(seed, n, budget):
    from .motion_challenge import solve

    model, _ = trained()
    q = invent(seed, n)
    marks, flags = choose(q, budget, model)
    data = student(q, marks, flags)
    r = solve(data)
    x, _, answers = values(q, flags)
    if (
        r["x"] != x
        or r["answers"] != answers
        or r["valid"] != q.works
        or r["marks"] != marks
        or r["choices"] != q.choices
        or r["times"] != q.times
        or r["log"] != q.log
        or r["flags"] != flags
    ):
        raise ArithmeticError("Publication mismatch")
    return data, teacher(q, marks, flags, r), r

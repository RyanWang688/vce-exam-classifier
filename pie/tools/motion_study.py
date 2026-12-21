"""Transfer and adversarial controls, publishing only generated material and aggregates."""

import json
from collections import Counter
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from time import perf_counter

import pymupdf
from vce_pie.oracle.exam_learning import authorised, dataset, fit, shuffled
from vce_pie.oracle.motion_challenge import solve
from vce_pie.oracle.motion_transfer import choose, invent, student, teacher, values


def contour(points):
    if len(points) not in (9, 11):
        return None
    xx, yy = zip(*points, strict=True)
    if xx[-1] == xx[0]:
        return None
    dx = xx[-1] - xx[0]
    dy = max(abs(y - yy[0]) for y in yy)
    if not dy:
        return None
    x = [(a - xx[0]) / dx for a in xx]
    y = [(b - yy[0]) / dy for b in yy]
    if (
        not all(a < b for a, b in pairwise(x))
        or any(abs(v) > 0.001 for v in y[::2])
        or any(abs(v) < 0.001 for v in y[1::2])
    ):
        return None
    if any(
        abs(x[i] - 2 * x[i + 1] + x[i + 2]) > 0.001 for i in range(0, len(x) - 2, 2)
    ):
        return None

    def key(xs, ys):
        return tuple(
            (round(a, 3), round(abs(b), 3), int(b * ys[1] > 0) if abs(b) > 0.001 else 0)
            for a, b in zip(xs, ys, strict=True)
        )

    return min(key(x, y), key([1 - a for a in reversed(x)], y[::-1]))


def inspect(data):
    shapes = set()
    counts = Counter()
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for p in doc:
            counts["pages"] += 1
            drawings = p.get_drawings()
            counts["pages_with_paths"] += bool(drawings)
            counts["pages_with_raster"] += bool(p.get_images())
            for d in drawings:
                lines = d["items"]
                if len(lines) not in (8, 10) or not all(it[0] == "l" for it in lines):
                    continue
                if any(abs(a[2] - b[1]) > 0.1 for a, b in pairwise(lines)):
                    continue
                counts["continuous_8_or_10"] += 1
                profile = contour([lines[0][1], *(it[2] for it in lines)])
                if profile:
                    shapes.add(profile)
    return shapes, counts


def study(folder):
    start = perf_counter()
    c = authorised()
    training, _ = dataset(c, False)
    models = {
        "full": fit(training),
        "position": fit(training, "position"),
        "no_learning": None,
        "shuffled": fit(shuffled(training)),
    }
    history = set()
    screen = Counter()
    for h in c.ids():
        shapes, counts = inspect(c.read(h))
        screen.update(counts)
        history.update(shapes)
    screen["historical_profiles"] = len(history)
    records = []
    for seed, n, budget in [(7, 4, 10), (19, 5, 11), (105, 5, 12), (791, 5, 11)]:
        q = invent(seed, n)
        plans = {name: choose(q, budget, m) for name, m in models.items()}
        marks, flags = plans["full"]
        data = student(q, marks, flags)
        r = solve(data)
        key = teacher(q, marks, flags, r)
        if r["valid"] != q.works or r["answers"] != values(q, flags)[2]:
            raise ArithmeticError("Student check")
        shapes, _ = inspect(data)
        if len(shapes) != 1:
            raise ArithmeticError("Failed positive control")
        h = q.heights[0]
        other = replace(
            q,
            heights=((1 if h > 0 else -1) * (2 if abs(h) == 3 else 3), *q.heights[1:]),
        )
        alternative = student(other, marks, flags)
        changed = solve(alternative)
        if r["answers"] == changed["answers"]:
            raise ArithmeticError("Graph unnecessary")
        with (
            pymupdf.open(stream=data, filetype="pdf") as d,
            pymupdf.open(stream=alternative, filetype="pdf") as a,
        ):
            if d[0].get_text() != a[0].get_text():
                raise ArithmeticError("Different wording")
            d[0].draw_rect((75, 140, 525, 315), fill=(1,), overlay=True)
            try:
                solve(d.tobytes())
            except ValueError:
                pass
            else:
                raise ArithmeticError("Missed graph occlusion")
        with pymupdf.open(stream=key, filetype="pdf") as t:
            if t[0].get_text().count("[1]") != budget:
                raise ArithmeticError("Mark total")
        for name, blob in (
            ("student", data),
            ("teacher", key),
            ("contrast", alternative),
        ):
            (folder / f"{seed}-{name}.pdf").write_bytes(blob)
        records.append(
            {
                "seed": seed,
                "stages": n,
                "budget": budget,
                "plans": plans,
                "answer_change": [list(map(str, i["answers"])) for i in (r, changed)],
                "sufficient": len(r["valid"]),
                "historical_contour_matches": len(shapes & history),
            }
        )
    return {
        "screen": screen,
        "records": records,
        "elapsed": round(perf_counter() - start, 3),
    }


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[2] / "output/pdf/omniscience"
    folder.mkdir(exist_ok=True, parents=True)
    print(json.dumps(study(folder), indent=2))

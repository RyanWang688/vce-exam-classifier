"""Assemble a practice edition from retained coverage and new synthesised tasks."""

import hashlib
import json
from pathlib import Path

from .architect import POLICY, Brief, fmt, options, search, stem, written
from .architect_visible import read_rates
from .mixture_design import exercise, infer
from .print_review import check_book, preflight, require
from .virtuoso import assemble, frac, render


def full(target, year):
    if target not in ("level", "offset"):
        raise ValueError("unknown endpoint")
    # Optimise over the three replacement slots, preserving the global mark budget.
    # Avoid reusing the same reversal count. Keep the most complex visual task in B.
    pool = []
    for n in (2, 3):
        final, _ = search(Brief("B", (target,), 12, 5, True, n, year))
        for m in (1, 2):
            if m >= n or not final:
                continue
            for goal in ("balance", "return"):
                if goal in final.path:
                    continue
                short, _ = search(Brief("1", (goal,), 6, 3, False, m, year))
                mc, _ = search(Brief("A", ("distance",), 1, 1, True, 6 - m - n, year))
                if not short or not mc:
                    continue
                variety = len(set(final.path + short.path))
                score = (
                    variety
                    + 0.2 * short.score
                    + 0.2 * final.score
                    + 0.1 * mc.score
                    - 0.25 * len(short.w.factors)
                )
                pool.append((score, short, mc, final))
    if not pool:
        raise ValueError("global constraints infeasible")
    _, short, mc, final = max(pool, key=lambda x: x[0])
    # Conditional probability block complements the final goal with a different demand.
    z = infer(("reverse", "variable") if target == "level" else ("tie", "parallel"))

    def revise(a, b):
        a[4] = written(short)
        b[1] = exercise(z)
        b[2] = written(final)
        w = mc.w
        d = w.up + w.down
        opts = [d] + [v for v, _ in options(w) if v != d]
        row = (
            stem(w) + "\n\nThe total distance travelled, in metres, is",
            "|".join(map(frac, opts)),
            f"The signed changes are ${fmt(w.changes)}$. Add their magnitudes to obtain ${frac(d)}$ m.",
        )
        return a, b, row

    sources = assemble(revision=revise)
    sources["exam-2"] = sources["exam-2"].replace(
        "Use approved technology and one bound reference.",
        POLICY[year] + (" One bound reference is permitted." if year == 2027 else ""),
    )
    for k in ("exam-1", "exam-2"):
        sources[k] = sources[k].replace(
            "PRACTICE EXAMINATION", str(year) + "   PRACTICE EXAMINATION"
        )
    books = {}
    for key, src in sources.items():
        data = render(src)
        pages = preflight(data)
        check_book(key, data)
        if key == "exam-2":
            require(
                [c for page in pages for c in page["curves"]] == [[-0.25, 0, 4]],
                "area diagram",
            )
        require(
            len(pages)
            == {
                "exam-1": 9,
                "exam-2": 18,
                "marking-1": 4,
                "marking-2": 7,
                "reference": 1,
                "response": 1,
            }[key],
            "pagination " + key,
        )
        if key == "exam-2":
            require(
                read_rates(data)
                == [(w.knots, w.levels, w.up + w.down) for w in (mc.w, final.w)],
                "graph disagreement",
            )
        books[key] = (src, data, pages)
    return books, (short, mc, final), z


def save(folder, books):
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=False)
    report = {}
    for key, (src, data, checks) in books.items():
        group = "teacher" if key.startswith(("teacher", "marking")) else "student"
        for sub, suffix, content in [
            (group, ".pdf", data),
            ("editable", ".typ", src.encode()),
        ]:
            path = root / sub / (key + suffix)
            path.parent.mkdir(exist_ok=True)
            with path.open("xb") as out:
                out.write(content)
            require(path.read_bytes() == content, "storage failure")
        report[key] = {
            "pdf": hashlib.sha256(data).hexdigest(),
            "source": hashlib.sha256(src.encode()).hexdigest(),
            "review": checks,
        }
    with (root / "review.json").open("x") as out:
        json.dump(report, out, indent=2)

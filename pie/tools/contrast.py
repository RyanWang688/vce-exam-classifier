"""Frozen internal contrast study. Labels by hand from elementary identities.
Only PDF bytes cross the solver boundary. No generator keys or private corpus.
"""

import json
from collections import Counter
from time import perf_counter

from vce_pie.oracle.booklet import render
from vce_pie.oracle.choices import Choice
from vce_pie.oracle.student_read import read


def cases():
    # The numerator does not restore the point excluded by a printed denominator.
    for law, key in [
        ("1/sqrt(x - 4)", 0),
        ("sqrt(x - 4)", 1),
        ("sqrt(4 - x)", 2),
        ("1/sqrt(4 - x)", 3),
        ("sqrt(x - 4)/sqrt(x - 4)", 0),
        ("sqrt(x - 4) + 1", 1),
    ]:
        yield (
            "domain",
            f"What is the real domain of f(x) = {law}?",
            ("x > 4", "x >= 4", "x <= 4", "x < 4", "x > -4"),
            key,
        )
    # Completing the square bounds the image, including its endpoint.
    for law, key in [
        ("(x + 2)^2 - 4", 0),
        ("-(x + 2)^2 - 4", 1),
        ("x^2 + 4x", 0),
        ("4 - (x + 2)^2", 3),
        ("(2x - 1)^2 + 4", 2),
        ("x^2 - 4", 0),
    ]:
        yield (
            "range",
            f"Find the range of f(x) = {law} on the real line.",
            ("y >= -4", "y <= -4", "y >= 4", "y <= 4", "y > -4"),
            key,
        )
    # The minimum over x is the affine remainder after removing the square.
    for law, key in [
        ("(x - 2)^2 + k - 4", 0),
        ("(x - 2)^2 - k - 4", 1),
        ("(x - 2)^2 + k + 4", 2),
        ("(x - 2)^2 - k + 4", 3),
        ("x^2 - 4x + k", 0),
        ("2(x - 5)^2 + 3k - 12", 0),
    ]:
        yield (
            "parameter",
            f"For which k is {law} strictly positive for every real x?",
            ("k > 4", "k < -4", "k > -4", "k < 4", "k >= 4"),
            key,
        )
    # Distribution before differentiation gives 18x + 6c.
    for law, key in [
        ("(3 x + 1)^2", 0),
        ("(3 x + 2)^2", 1),
        ("(3 x - 1)^2", 2),
        ("9x^2 + 6x", 0),
        ("(3 x + 1)^2 + 6x", 1),
        ("3x^2 + 2x", 3),
    ]:
        yield (
            "derivative",
            f"Find the derivative of {law}.",
            ("6(3x + 1)^1", "6(3x + 2)^1", "6(3x - 1)^1", "2(3x + 1)^1", "3(3x + 1)^2"),
            key,
        )
    for op, key in [(">", 0), ("<", 1), (">=", 2), ("<=", 3)]:
        yield (
            "logic",
            f"For real x, which condition is necessary and sufficient for x^2 {op} 4^2?",
            ("|x| > 4", "|x| < 4", "|x| >= 4", "|x| <= 4", "x > 4"),
            key,
        )
    # No listed answer, ambiguous alternatives, stray symbol, or malformed scope.
    for law, opts in [
        ("sqrt(x - 4)", ("x > 4", "x < 4", "x <= 4", "x > -4", "x < -4")),
        ("1/sqrt(x - 4)", ("x > 4", "x > 4", "x <= 4", "x > -4", "x < -4")),
        ("1/sqrt(x - 4)", ("y > 4", "x >= 4", "x <= 4", "x > -4", "x < -4")),
        ("1/sqrt(x - 4) + u", ("x > 4", "x >= 4", "x <= 4", "x > -4", "x < -4")),
    ]:
        yield "invalid", f"What is the real domain of f(x) = {law}?", opts, None


def run():
    frozen = list(cases())
    blob = render(
        [Choice(stem, opts, (), -1, "", None, "none") for _, stem, opts, _ in frozen]
    )
    import pymupdf

    rows = []
    with pymupdf.open(stream=blob, filetype="pdf") as book:
        for i, (group, _, _, expected) in enumerate(frozen):
            with pymupdf.open() as single:
                single.insert_pdf(book, from_page=i, to_page=i)
                data = single.tobytes()
            start = perf_counter()
            try:
                (result,) = read(data)
                status = "correct" if result == expected else "wrong"
            except (
                ValueError,
                IndexError,
                KeyError,
                TypeError,
                AttributeError,
                StopIteration,
            ) as e:
                result = None
                status = "rejected" if expected is None else "abstain"
                if not isinstance(e, ValueError):
                    status = "error"
            rows.append(
                {
                    "id": i + 1,
                    "family": group,
                    "reference": expected,
                    "observed": result,
                    "status": status,
                    "ms": round(1000 * (perf_counter() - start), 2),
                }
            )
    return {"cases": rows, "totals": Counter(r["status"] for r in rows)}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

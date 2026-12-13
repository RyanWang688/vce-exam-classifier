"""Restricted post-print replay. Student bytes only, no retrieval or author modules."""

import math
import re
import unicodedata
from fractions import Fraction
from itertools import combinations

import pymupdf


def visible(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = [
            unicodedata.normalize("NFKC", p.get_text()).replace("−", "-") for p in doc
        ]
    result = {}
    for page in pages:
        text = "".join(page.split())
        if "Ascorefunction" in text:
            rows = re.search(
                r"State1234u([0-3]{4})v([0-3]{4})r((?:-?[1-6]){4})AscorefunctionP=A(uv|u2|v2)\+B(uv|u2|v2)",
                text,
            )
            if not rows or "1→2→3→4→1" not in text or "203moves" not in text:
                raise ValueError("unreadable rewards")
            u, v = [list(map(int, r)) for r in rows.groups()[:2]]
            rewards = list(map(int, re.findall("-?[1-6]", rows[3])))

            def column(word, u=u, v=v):
                scores = [
                    {"uv": a * b, "u2": a * a, "v2": b * b}[word] for a, b in zip(u, v)
                ]
                return [scores[(i + 1) % 4] - scores[i] for i in range(4)]

            x, y = column(rows[4]), column(rows[5])
            answers = set()
            for i, j in combinations(range(4), 2):
                det = x[i] * y[j] - x[j] * y[i]
                if det:
                    answers.add(
                        (
                            Fraction(rewards[i] * y[j] - rewards[j] * y[i], det),
                            Fraction(x[i] * rewards[j] - x[j] * rewards[i], det),
                        )
                    )
            if len(answers) != 1:
                raise ValueError("inconsistent or rank deficient")
            a, b = answers.pop()
            if [a * i + b * j for i, j in zip(x, y)] != rewards:
                raise ValueError("residual")
            result["game"] = [str(a), str(b), sum(rewards[i % 4] for i in range(203))]
        if "densityofarandomvariableT" in text:
            m = re.search(
                r"Tisλ(?:cos([2-5]?)\(x\))?(?:sin([2-5]?)\(x\))?for0≤x≤π2", text
            )
            if not m or "Pr(T>π4)" not in text:
                raise ValueError("unreadable density")
            a, b = [0 if z is None else int(z or 1) for z in m.groups()]

            # Adaptive purpose limited to this layout. Check numeric mass by composite Simpson.
            def integrate(end, a=a, b=b):
                dx = end / 1024
                return (
                    dx
                    / 3
                    * sum(
                        (1 if i in (0, 1024) else 2 if i % 2 == 0 else 4)
                        * math.cos(i * dx) ** a
                        * math.sin(i * dx) ** b
                        for i in range(1025)
                    )
                )

            total = integrate(math.pi / 2)
            result["density"] = [1 / total, 1 - integrate(math.pi / 4) / total]
    if "density" not in result:
        raise ValueError("missing density")
    return result

"""Short written construction from a verified affine map, power and substitution."""

import random
from fractions import Fraction as F

from engines import require, service
from vce_pie.oracle.virtuoso import Question, frac, p


def build(pool, seed, source):
    r = random.Random(seed + 743)
    b, m, n, _, _ = r.choice([v for v in pool if v[2] in (2, 3)])
    focus = source.get("focus", "mixed")
    basis = r.choice(["sin", "cos", "power"]) if focus == "mixed" else focus
    change, end = {
        "sin": ("sin(x)", "pi/2"),
        "cos": ("cos(x)", "pi/2"),
        "power": ("x^2", "1"),
    }[basis]
    left, right = (1, 0) if basis == "cos" else (0, 1)
    first, last = (b + m * left) ** n, (b + m * right) ** n
    val = F(last - first, n * m)
    direct = r.choice([True, False])
    if source["arm"] == "C":
        predicted = service(
            "difficulty",
            [
                {
                    "question_type": "exam1_written",
                    "dependency_in_degree": 1,
                    "n_steps": j,
                }
                for j in [2, 3]
            ],
        )
        require(
            all(i["estimated_facility"] is not None for i in predicted),
            "planning difficulty missing",
        )
        direct = abs(predicted[0]["estimated_facility"] - source["target"]) <= abs(
            predicted[1]["estimated_facility"] - source["target"]
        )
    var = f"({b}{m:+d}u(x))"
    kernel = f"{var}^{n - 1} u'(x)" if n > 2 else f"{var} u'(x)"
    stem = f"Let $u(x)={change}$ and $F(x)={var}^{n}$."
    a = p("Find $F'(x)$ in terms of $u(x)$ and $u'(x)$.", f"$F'(x)={n * m} {kernel}$.")
    integral = f"integral_0^({end}) {kernel} dif x"
    if direct:
        c = p(
            f"Using part a, evaluate ${integral}$.",
            f"Use $(F({end})-F(0))/({n * m})$.",
            f"The result is $({last}-{first})/({n * m})={frac(val)}$.",
        )
    else:
        c = p(
            f"Using part a, find the real constant $k$ such that $k {integral}=1$.",
            f"By part a the integral is $({last}-{first})/({n * m})={frac(val)}$.",
            f"It is non-zero, so $k={frac(1 / val)}$.",
        )
    return Question(stem, [a, c]), {
        "b": b,
        "m": m,
        "n": n,
        "basis": basis,
        "direct": direct,
        "value": str(val if direct else 1 / val),
    }

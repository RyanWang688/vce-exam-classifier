"""Budget-directed Methods practice edition. No corpus or solver access."""

from fractions import Fraction as F
from random import Random

from .architect import POLICY, Brief, search
from .architect import written as motion
from .architect_visible import read_rates
from .mixture_design import exercise, infer
from .olympus import (
    SUPPORT,
    K,
    choices,
    continuous,
    discrete,
    expression,
    frac,
    power,
    written,
)
from .print_review import check_book, preflight, require
from .virtuoso import assemble, block, book, render


def rank(plan, learn, balanced=True):
    terms, k, obs, t, _ = plan
    evidence = SUPPORT[tuple(sorted(r.tag for r in obs))] if learn else 0
    if balanced:
        # Cap the effect of weak evidence. Q4 and Q9 of A already require derivatives.
        evidence = evidence / 50 - (0.3 if t.tag == "slope" else 0)
    return evidence - len(terms) - abs(k) - sum(len(r.proof) for r in (*obs, t)) / 10


def select(seed, goal="auto", learn=True):
    # Reserve motion for B, conditional composition for late A.
    # Choose the remaining early A demand only after settling the transfer in Exam 1.
    candidates = [v for v in continuous(seed) if goal in ("auto", v[3].tag)]
    if not candidates:
        raise ValueError("unsupported or infeasible transfer")
    best = max(candidates, key=lambda v: rank(v, learn))
    # Marginal cost in this book. A4 & A9 use gradients, A14 integrates.
    load = {"integral": 1, "slope": 2}
    if best[3].tag in load:
        load[best[3].tag] += 1
    action = min(load, key=load.get)
    return best, diagnostic(seed, action, max(a for a, b, c in best[0]))


def diagnostic(seed, action, exclude_degree):
    # A different degree, a different endpoint objective. Distractors are wrong functionals.
    rng = Random(seed)
    for _ in range(100):
        n = 5 - exclude_degree
        co = [rng.randint(-2, 2) for _ in range(n + 1)]
        if not co[-1] or sum(map(bool, co)) < 2:
            continue
        text = expression([(co[i], power("x", i)) for i in reversed(range(n + 1))])

        def f(x, co=co):
            return sum(c * x**j for j, c in enumerate(co))

        def slope(x, co=co):
            return sum(c * j * x ** (j - 1) for j, c in enumerate(co) if j)

        h = rng.choice((2, 4))
        area = sum(F(c * h ** (j + 1), j + 1) for j, c in enumerate(co))
        if action == "integral":
            opts = [area / h, area, f(h // 2), F(f(0) + f(h), 2), F(f(h) - f(0), h)]
            ask = f"its average value on $[0,{h}]$"
            why = f"Divide the integral ${frac(area)}$ by ${h}$."
        else:
            opts = [slope(h), f(h), slope(0), F(f(h) - f(0), h), slope(h) + co[0]]
            ask = f"the gradient of its graph at $x={h}$"
            why = f"Differentiate before substituting $x={h}$. The gradient is ${frac(opts[0])}$."
        if len(set(opts)) == 5:
            return (
                (f"For $f(x)={text}$, {ask} is", "|".join(map(frac, opts)), why),
                action,
                co,
                h,
                opts,
            )
    raise ValueError("no distinct error models")


def crosscheck(plan):
    # Independent numerical route, exact for cubics. No monomial derivative or primitive.
    terms, k, obs, t, sets = plan
    for pos, m in enumerate(K):

        def f(x, m=m):
            return sum(c * m**b * x**a for a, b, c in terms)

        for r in (*obs, t):
            if r.tag == "integral":
                u = -1 if "(-1)" in r.text else 0
                z = F(1 - u, 6) * (f(u) + 4 * f(F(u + 1, 2)) + f(1))
            else:
                x = int(r.text.split("(")[1][:-1])
                z = (
                    f(x)
                    if r.tag == "value"
                    else F(8 * (f(x + 1) - f(x - 1)) - f(x + 2) + f(x - 2), 12)
                )
            require(z == r.values[pos], "functional mismatch")
    for r, s in zip(obs, sets):
        require(
            tuple(m for m, v in zip(K, r.values) if v == r.values[K.index(k)]) == s
            and len(s) == 2,
            "roots",
        )
        other = next(m for m in s if m != k)
        require(t.values[K.index(other)] != t.values[K.index(k)], "redundant condition")


def edition(seed, goal, year, depth=3):
    if year not in POLICY:
        raise ValueError("unsupported year")
    plan, early = select(seed, goal)
    crosscheck(plan)
    late, proof = next(choices(seed), (None, None))
    if not late:
        raise ValueError("no visual contrast")
    final, _ = search(Brief("B", ("level",), 12, 5, True, 3, year))
    if not final:
        raise ValueError("motion budget")
    z = infer(("reverse", "variable"))

    def revise(a, b):
        a[4] = written(plan)
        b[1] = exercise(z)
        b[2] = motion(final)
        return a, b, late

    sources = assemble(revision=revise, replacements={7: early[0]})
    sources["exam-2"] = sources["exam-2"].replace(
        "Use approved technology and one bound reference.",
        POLICY[year] + (" One bound reference is permitted." if year == 2027 else ""),
    )
    for key in ("exam-1", "exam-2"):
        sources[key] = sources[key].replace(
            "PRACTICE EXAMINATION", f"{year}   PRACTICE EXAMINATION"
        )
    q, d = discrete(seed, depth)
    for teacher in (False, True):
        sources["teacher-transfer" if teacher else "transfer"] = book(
            "Supplement   ·   Finite functions", [block(q, 1, teacher)]
        )
    books = {}
    for key, source in sources.items():
        data = render(source)
        pages = preflight(data)
        check_book(key, data)
        expected = {"exam-1": 9, "exam-2": 18, "marking-1": 4, "marking-2": 7}.get(
            key, 1
        )
        require(len(pages) == expected, f"{key} pages {len(pages)}")
        if key == "exam-2":
            w = final.w
            require(
                read_rates(data) == [(w.knots, w.levels, w.up + w.down)], "velocity"
            )
            require(
                [c for page in pages for c in page["curves"]] == [[-0.25, 0, 4]], "area"
            )
        books[key] = source, data, pages
    from .olympus_visible import recover, solve

    answer, key = solve(books["exam-2"][1])
    require(
        answer == proof[4][0] and f"*20   {key}*" in books["marking-2"][0], "MC key"
    )
    rows, _ = recover(books["transfer"][1])
    require(
        tuple(tuple(r[x] for x in range(1, 7)) for r in rows) == d[:2],
        "transfer graphs",
    )
    return books, (plan, early, proof, d, final.identity)

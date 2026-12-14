"""Blank written paper. No access to old books, answer keys or solver outputs."""

from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from random import Random

import pymupdf

from .architect import Brief, search, written
from .evidence_policy import contrast, derive
from .olympus import discrete
from .olympus import written as parameters
from .olympus_books import crosscheck, select
from .olympus_visible import recover
from .print_review import preflight, require
from .singularity_tasks import density, ledger
from .virtuoso import Question, block, book, frac, p, render


def outline(domain):
    # Reserve five marks for the claim. Select demands before creating any numbers.
    feasible = []
    for graph, change, model, prob, parameter, trig, game in product(
        (4, 5), (0, 6, 7), (4, 6), (4, 5), (0, 6), (8, 9), (0, 7)
    ):
        totals = (graph, change, model, prob, parameter, trig, game)
        if sum(totals) != 35 or not (parameter or change):
            continue
        score = (
            3 * bool(parameter)
            + 2 * bool(change)
            + 2 * (trig == 8)
            + int(model == 6)
            + int(prob == 5 and domain == "rates")
            - int(graph == 5)
        )
        feasible.append((score, totals))
    return sorted(feasible, reverse=True)


def exponential(seed, marks):
    rng = Random(seed)
    a, b, k = rng.randint(2, 5), rng.randint(1, 5), rng.randint(2, 4)
    sign = rng.choice((1, -1))
    exponent = str(sign * k)
    parts = [
        p(
            "State the range of $f$ and the equation of its horizontal asymptote.",
            f"$({b},infinity)$.",
            f"$y={b}$.",
        ),
        p(
            "Find a rule for the inverse function and state its domain.",
            f"Rearrange to get $f^(-1)(x)={frac(F(sign, k))} ln((x-{b})/{a})$.",
            f"$x>{b}$.",
        ),
    ]
    if marks == 6:
        parts.append(
            p(
                "Find the gradient of the inverse function at the point where its graph crosses the horizontal axis.",
                f"The crossing is at $x={a + b}$, since $f(0)={a + b}$.",
                f"The gradient is ${frac(F(sign, k * a))}$. Accept the reciprocal of $f'(0)$.",
            )
        )
    return Question(f"For $x in RR$, define $f(x)={a} e^({exponent}x)+{b}$.", parts)


def counts(seed, marks):
    rng = Random(seed)
    n = rng.choice((3, 4, 5))
    d = rng.choice((2, 3))
    prob = F(1, d)
    zero = (1 - prob) ** n
    one = n * prob * (1 - prob) ** (n - 1)
    parts = [
        p(
            "Calculate $Pr(X=1)$.",
            f"Allow all ${n}$ possible positions of the success.",
            f"$Pr(X=1)={frac(one)}$.",
        ),
        p(
            "Given that there is at least one success, find the probability of exactly one success.",
            f"$Pr(X>=1)=1-{frac(zero)}={frac(1 - zero)}$.",
            f"Divide to obtain ${frac(one / (1 - zero))}$.",
        ),
    ]
    if marks == 5:
        parts.insert(
            0, p("State the expected number of successes.", f"$E(X)={frac(n * prob)}$.")
        )
    return Question(
        f"A trial has probability ${frac(prob)}$ of success. Let $X$ be the number of successes in ${n}$ independent repetitions.",
        parts,
    )


def construct(seed, domain, rules, policy, plan):
    graph, change, model, prob, parameter, trig, game = plan
    paired, visual = discrete(seed, graph - 2)
    claim, trace = contrast(seed, domain, policy)
    trace["maps"] = visual[:2]
    items = [
        ("inverse", exponential(seed, model)),
        ("distribution", counts(seed, prob)),
        ("graphs", paired),
        ("claim", claim),
    ]
    if parameter:
        algebra, _ = select(seed, "slope")
        crosscheck(algebra)
        items.append(("parameter", parameters(algebra)))
    if change:
        brief = Brief("1", ("return",), change, 3, False, 2)
        skipped = ()
        worlds = set()
        chosen = None
        for _ in range(8):
            chosen, _ = search(brief, exclude=skipped)
            if not chosen:
                break
            worlds.add(chosen.w)
            if len(worlds) > (seed // 8) % 3:
                break
            skipped += ((chosen.w.shape, chosen.path),)
        if not chosen:
            raise ValueError("motion budget")
        items.append(("motion", written(chosen)))
    if game:
        items.append(("state", ledger(seed)[0]))
    targets = (
        [(3, 0), (0, 3), (2, 1), (3, 1)] if trig == 8 else [(2, 2), (4, 0), (0, 4)]
    )
    Random(seed).shuffle(targets)
    for a, b in targets:
        item, proof = density(rules, a, b)
        if item.total == trig:
            items.append(("density", item))
            break
    else:
        raise ValueError("density marks")
    items.sort(key=lambda t: (t[1].total, t[0]))
    return items, trace, proof


def publish(items, trace, proof):
    require(sum(q.total for _, q in items) == 40, "budget drift")
    student = [
        f"""#v(12mm)
#text(size:29pt,weight:"bold")[Mathematical Methods]

#text(size:17pt)[Written practice examination 1]
#v(10pt)
#line(length:100%,stroke:1pt)
#v(12pt)
*Reading time*   15 minutes #h(1fr) *Writing time*   60 minutes

Answer all {len(items)} questions. The questions are worth 40 marks in total.

Use exact values and radians. Show the reasoning needed for each answer. Do not use calculators, software or notes.

#v(1fr)
Name #h(8pt) #line(length:80%)
#v(18pt)
Independent practice material"""
    ]
    teacher = []
    spans = []
    page = 2
    for i, (name, q) in enumerate(items, 1):
        if q.split:
            # Supply the actual local context, not generic continuation instructions.
            q.continuation = q.stem
        student.append(block(q, i))
        teacher.append(block(q, i, True))
        spans.append((name, page, q.total))
        page += 1 + bool(q.split)
    out = {}
    for role, pages, expected in [
        ("student", student, page - 1),
        ("teacher", teacher, len(items)),
    ]:
        src = book(
            "Practice examination 1"
            if role == "student"
            else "Marking guide   ·   Examination 1",
            pages,
        )
        data = render(src)
        review = preflight(data)
        require(len(review) == expected, f"{role} overflow")
        out[role] = src, data, review
    check(out, spans, trace, proof)
    return out, spans


def check_context(first, second):
    prefix = "Define the following functions."
    require(
        prefix in first and prefix in second and "continued" in second, "context lost"
    )
    start = first.split(prefix)[1].split("\na.\n")[0]
    end = second.split(prefix)[1].split("\nc.\n")[0]
    require("real constants" in start and start == end, "changed definition")


def check(out, spans, trace, proof):
    from .singularity_visible import visible

    data = out["student"][1]
    maps, _ = recover(data)
    require(
        tuple(tuple(row[i] for i in range(1, 7)) for row in maps) == trace["maps"],
        "wrong plotted function",
    )
    result = visible(data)
    require(
        all(abs(a - b) < 1e-8 for a, b in zip(result["density"], proof["numeric"])),
        "density",
    )
    with pymupdf.open(stream=out["teacher"][1], filetype="pdf") as d:
        require(sum(p.get_text().count("\n1 mark\n") for p in d) == 40, "rubric")
    with pymupdf.open(stream=data, filetype="pdf") as d:
        for i, (tag, page, total) in enumerate(spans, 1):
            body = d[page - 1].get_text()
            require(
                f"Question {i}\n" in body and f"{total} marks" in body, "page header"
            )
            if tag == "density":
                check_context(body, d[page].get_text())
            if tag == "claim":
                require("averages" in body and "weights" in body, "claim absent")
                require(
                    visible_values(body) == trace["answers"],
                    "printed evidence mismatch",
                )


def visible_values(text):
    import re

    text = " ".join(text.split())
    if "A pump" in text:
        vals = re.findall(r"(\d+) litres per minute", text)
        durations = re.findall(r"(?:for|lasts) (one|\d+) minute", text)
        require(
            len(vals) == len(durations) == 2 and "same length of time" in text,
            "missing rate",
        )
        a, b = map(int, vals)
        n, m = (int(x.replace("one", "1")) for x in durations)
        require(1 <= n <= 5 and 1 <= m <= 5, "duration")
        initial = [a] * n + [b] * n
        changed = [a] * n + [b] * m
    else:
        n, m = map(int, re.findall(r"(\d+) students", text))
        a, b = map(int, re.findall(r"(\d+)%", text))

        def class_list(total, percent):
            require(
                0 < total <= 50 and total * percent % 100 == 0, "fractional student"
            )
            return [int(i < total * percent // 100) for i in range(total)]

        initial = class_list(n, a) + class_list(n, b)
        changed = class_list(n, a) + class_list(m, b)
    return [str(F(sum(row), len(row))) for row in (initial, changed)]


def written_exam(rules, seed, domain, answer, decision):
    policy = derive(answer, decision)
    attempts = []
    for _, plan in outline(domain):
        try:
            items, trace, proof = construct(seed, domain, rules, policy, plan)
            books, spans = publish(items, trace, proof)
            return books, {
                "provenance": [(k, "research", q.total) for k, q in items],
                "stems": {
                    k: sha256(" ".join(q.stem.split()).encode()).hexdigest()
                    for k, q in items
                },
                "pages": spans,
                "plan": plan,
                "claim": trace,
                "density": proof,
                "failures": attempts,
            }
        except ValueError as e:
            attempts.append((plan, str(e)))
    raise ValueError(f"no paper passed {attempts[:3]}")

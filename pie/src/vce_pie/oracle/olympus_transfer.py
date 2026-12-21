"""Transfer experiment. Accept new extensional definitions, not code or author-supplied answers."""

from itertools import product

from .olympus import Probe, inverse, show
from .print_review import preflight, require
from .virtuoso import Question, block, book, p, render


def closure(rows, limit):
    n = len(rows[0])
    domain = tuple(range(1, n + 1))
    known = {domain}
    front = [Probe("", "x", domain)]
    for _ in range(limit):
        fresh = []
        for before, (name, row) in product(front, zip("fgh", rows)):
            values = tuple(row[j - 1] for j in before.values)
            if values in known:
                continue
            known.add(values)
            new = Probe(before.tag + name, name + "(" + before.text + ")", values)
            fresh.append(new)
            yield new
        front = fresh


def discover(rows, depth=2, fanout=None, limit=3):
    if (
        not isinstance(rows, list)
        or not 2 <= len(rows) <= 3
        or not all(isinstance(r, list) for r in rows)
        or not 4 <= len(rows[0]) <= 9
        or depth not in (2, 3)
        or limit not in (1, 2, 3)
        or fanout not in (None, 2, 3, 4)
    ):
        raise ValueError("bounded finite definitions required")
    domain = tuple(range(1, len(rows[0]) + 1))
    if any(
        len(r) != len(domain) or any(type(x) != int or x not in domain for x in r)
        for r in rows
    ):
        raise ValueError("not total self maps")
    probes = list(closure(rows, limit))
    for k, obs, t, sets in inverse(domain, probes, depth):
        if fanout and any(len(s) != fanout for s in sets):
            continue
        if len(t.tag) < 2 or len(set(t.tag)) < 2:
            continue
        if set("".join(r.tag for r in (*obs, t))) != set("fgh"[: len(rows)]):
            continue
        return k, obs, t, sets
    raise ValueError("no proof within the specified composition depth")


def publish(rows, depth, fanout, limit):
    k, obs, t, sets = discover(rows, depth, fanout, limit)
    n = len(rows[0])
    cells = ",".join(
        f"[${s}$]"
        for name, row in zip(["x", "f(x)", "g(x)", "h(x)"], [range(1, n + 1), *rows])
        for s in [name, *row]
    )
    table = f"#table(columns:{n + 1},align:center,inset:7pt,{cells})"
    clues = ", quad ".join(r.text + "=" + str(r.values[k - 1]) for r in obs)
    prompt = (
        f"The functions below map $S={show(range(1, n + 1))}$ into itself.\n\n"
        + table
        + "\n\n"
        + f"An unknown $x in S$ satisfies\n\n$ {clues}. $"
    )
    proof = [
        f"The equation ${r.text}={r.values[k - 1]}$ permits ${show(s)}$."
        for r, s in zip(obs, sets)
    ]
    parts = [
        p(
            f"Determine ${t.text}$, justifying your answer.",
            *proof,
            f"Only $x={k}$ survives, so ${t.text}={t.values[k - 1]}$.",
        )
    ]
    witnesses = []
    for i in range(depth):
        j = next(
            z
            for z in range(1, n + 1)
            if all(z in s for h, s in enumerate(sets) if h != i)
            and t.values[z - 1] != t.values[k - 1]
        )
        witnesses.append(
            f"Without equation {i + 1}, $x={j}$ also works and gives ${t.values[j - 1]}$."
        )
    parts.append(
        p(
            "Can any one of the equations be omitted without changing the certainty of your answer? Give evidence for each equation.",
            *witnesses,
        )
    )
    q = Question(prompt, parts)
    out = {}
    for teacher in (False, True):
        src = book(
            "Function investigation" + ("   ·   Marking guide" if teacher else ""),
            [block(q, 1, teacher)],
        )
        data = render(src)
        pages = preflight(data)
        require(len(pages) == 1, "investigation pagination")
        out["teacher" if teacher else "student"] = src, data, pages
    from .olympus_visible import solve_table

    replay = solve_table(out["student"][1])
    require(replay[-1] == {k: t.values[k - 1]}, "printed solution mismatch")
    return out

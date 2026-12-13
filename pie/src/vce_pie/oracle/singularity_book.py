"""Build a topic assessment from a blank mark budget. No inherited book or question bank."""

from dataclasses import asdict, dataclass
from itertools import product
from random import Random

from .architect import Brief, rank, representatives
from .architect import written as motion
from .architect_visible import read_rates
from .mixture_design import exercise, infer
from .olympus import choices, written
from .olympus_books import crosscheck, diagnostic, select
from .olympus_visible import solve
from .print_review import preflight, require
from .singularity_tasks import density, ledger
from .virtuoso import block, book, render


@dataclass(frozen=True)
class Budget:
    marks: int = 40
    visuals: int = 2
    seed: int = 1
    allow_frame: bool = True
    focus: str = "balanced"
    excluded_curves: tuple = ()


def curve_key(knots):
    """Order of heights, including zero, modulo reflection and time reversal."""

    def code(values):
        levels = sorted(set(values) | {0})
        return (levels.index(0), *(levels.index(x) for x in values))

    return min(
        code(tuple(sign * z for z in row))
        for row in (knots, knots[::-1])
        for sign in (-1, 1)
    )


def designs(b, reserved=0):
    if (
        b.focus not in ("balanced", "calculus", "probability")
        or b.visuals not in (1, 2)
        or not 20 <= b.marks <= 40
    ):
        raise ValueError("unsupported assessment budget")
    pool = []
    for early, paired, poly, points, mixture, n, game in product(
        (0, 1), (0, 1), (0, 6), (0, 6, 7, 8, 9, 10, 11, 12), (0, 13), (8, 9), (7, 0)
    ):
        if (
            reserved + early + paired + poly + points + mixture + n + game != b.marks
            or mixture
            and not b.allow_frame
        ):
            continue
        if paired + bool(points) != b.visuals or not early + paired:
            continue
        # Reserve a short entry point and two representations of change.
        load = [m for m in (poly, n, points, mixture, game) if m]
        demand = abs(sum(m >= 10 for m in load) - 1)
        coverage = (
            1 + 2 * bool(game) + bool(poly) + bool(mixture) + bool(points) + paired
        )
        focus = (
            bool(poly)
            if b.focus == "calculus"
            else bool(mixture)
            if b.focus == "probability"
            else 0
        )
        score = (
            4 * focus
            + coverage
            - demand
            - 0.25 * abs(points - 9)
            - 0.5 * (early and poly)
            - 0.5 * (mixture and paired)
        )
        pool.append((score, (early, paired, poly, points, mixture, n, game)))
    return sorted(pool, reverse=True)


def build(b, rules, *, additions=()):
    # Only trusted internal renderers may supply blocks. Never accept raw client markup.
    if len(additions) > 3 or len({name for name, _, _ in additions}) != len(additions):
        raise ValueError("invalid contribution")
    reserved = sum(q.total for _, _, q in additions)
    if not rules:
        raise ValueError("no authorised derivative evidence")
    attempts = []
    exhausted = False
    for score, plan in designs(b, reserved):
        if exhausted and plan[-1]:
            attempts.append((plan, "same exhausted reward pool"))
            continue
        try:
            books, log = realise(b, plan, rules, additions)
            return books, dict(
                request=asdict(b), plan=plan, score=score, rejected=attempts, **log
            )
        except ValueError as e:
            exhausted |= str(e) == "reward search exhausted"
            attempts.append((plan, str(e)))
    raise ValueError(f"abstain {attempts}")


def realise(b, plan, rules, additions=()):
    early, paired, poly, points, mixture, n, game = plan
    rng = Random(b.seed)
    evidence = {}
    items = list(additions)
    mc = []
    if early:
        mc.append(("diagnostic", diagnostic(b.seed, "slope", 3)[0]))
    if paired:
        pair = next(choices(b.seed), None)
        if not pair:
            raise ValueError("no paired diagram")
        mc.append(("conditional", pair[0]))
    if poly:
        algebra, _ = select(b.seed, "value" if early else "slope")
        crosscheck(algebra)
        items.append(("polynomial", "previous", written(algebra)))
    if game:
        exercise_game, evidence["rewards"] = ledger(b.seed)
        items.append(("game", "new", exercise_game))
    # Solve the mark budget before choosing a mathematical target.
    exps = [(a, d - a) for d in (3, 4, 5) for a in range(d + 1)]
    rng.shuffle(exps)
    failures = []
    for power in exps:
        try:
            task, pf = density(rules, *power)
            if task.total == n:
                evidence["primitive"] = pf
                break
            failures.append((power, "mark budget"))
        except ValueError as e:
            failures.append((power, str(e)))
    else:
        raise ValueError("no density")
    evidence["discarded"] = failures
    items.append(("density", "new", task))
    if points:
        goal = "level" if points >= 7 else "peak"
        request = Brief(
            "B",
            (goal,),
            points,
            3 if points <= 8 else 4 if points <= 10 else 5,
            True,
            2 + b.seed % 2,
        )
        # Block prior topologies even if a route merely permutes two tasks.
        prior = {
            ("linear segments", shape, ())
            for shape in ((0, 1, 2, 1, 2), (1, 2, 0, 2, 0), (1, 2, 0, 2, 1))
        }
        counts, pool = representatives(True, request.turns, "B", (), False)
        fresh = {
            key: w
            for key, w in pool.items()
            if w.shape not in prior
            and (not b.excluded_curves or curve_key(w.knots) not in b.excluded_curves)
        }
        evidence["excluded_graphs"] = len(pool) - len(fresh)
        selected, _ = rank(request, True, False, (), counts.copy(), fresh)
        if not selected:
            raise ValueError("no feasible graph path")
        evidence["route"] = selected.identity
        items.append(("movement", "previous", motion(selected)))
    if mixture:
        # Previous published combinations were reversal/variable and tie/parallel.
        profile = ("reverse", "parallel") if b.seed % 2 else ("tie", "variable")
        evidence["pooling"] = profile
        items.append(("pooling", "frame", exercise(infer(profile))))
    items.sort(key=lambda z: z[2].total)
    provenance = [(name, "previous", 1) for name, _ in mc] + [
        (name, kind, q.total) for name, kind, q in items
    ]
    require(sum(t[2] for t in provenance) == b.marks, "marks")
    front = f"""#v(10mm)
#text(size:28pt,weight:"bold")[Mathematical Methods]

#text(size:17pt)[Change, functions and probability]

#v(10pt)
#line(length:100%,stroke:1pt)

#v(12pt)
*Topic assessment* #h(1fr) *{b.marks} marks*

Allow {round(b.marks * 1.5)} minutes. A CAS calculator is permitted. Use radians and give exact answers unless instructed otherwise.

Answer all {len(provenance)} questions. Circle one option for each multiple-choice question. Show your reasoning for written responses. Use the space provided.

#v(1fr)
Name #h(8pt) #line(length:80%)
#v(20pt)
Independent classroom research edition"""
    student = [front]
    teacher = [
        "*Marking guidance*\n\nAward each mark for the indicated mathematical evidence. Accept equivalent reasoning and consistent follow-through.\n"
    ]
    letter = None
    for i, (name, (stem, opts, why)) in enumerate(mc, 1):
        options = opts.split("|")
        require(len(set(options)) == 5, "options")
        order = list(range(5))
        rng.shuffle(order)
        cells = ",".join(
            f"[*{chr(65 + j)}.*],[${options[k]}$]" for j, k in enumerate(order)
        )
        prompt = f"#heading[Question {i}][1 mark]\n{stem}\n\n"
        if name == "diagnostic":
            row = ",".join(
                f"[*{chr(65 + j)}.*  ${options[k]}$]" for j, k in enumerate(order)
            )
            student.append(prompt + f"#grid(columns:(1fr,)*5,{row})")
        else:
            prompt += f"#grid(columns:(22pt,1fr),row-gutter:11pt,{cells})"
            if early:
                student[-1] += "\n\n#v(34pt)\n" + prompt
            else:
                student.append(prompt)
        key = chr(65 + order.index(0))
        teacher[0] += f"\n\n*Question {i}   ·   {key}   ·   1 mark*\n\n{why}"
        if name == "conditional":
            letter = key
    for i, (_, _, q) in enumerate(items, len(mc) + 1):
        student.append(block(q, i))
        teacher.append(block(q, i, True))
    if items[0][2].total <= 7:
        teacher[0] += "\n\n#v(24pt)\n" + teacher.pop(1)
    out = {}
    for role, pages, extra in [
        ("student", student, sum(bool(q.split) for _, _, q in items)),
        ("teacher", teacher, 0),
    ]:
        src = book("Topic assessment" if role == "student" else "Marking guide", pages)
        pdf = render(src)
        review = preflight(pdf)
        require(len(review) == len(pages) + extra, role + " overflow")
        out[role] = (src, pdf, review)
    pdf = out["student"][1]
    if paired:
        ans, key = solve(pdf)
        require(key == letter and ans == pair[1][4][0], "conditional")
    if points:
        w = selected.w
        require(read_rates(pdf) == [(w.knots, w.levels, w.up + w.down)], "rate")
    from .singularity_visible import visible

    replay = visible(pdf)
    require(
        all(
            abs(a - b) < 1e-8
            for a, b in zip(replay["density"], evidence["primitive"]["numeric"])
        ),
        "density replay",
    )
    if game:
        pf = evidence["rewards"]
        require(
            replay["game"] == pf["weights"] + [sum(pf["gains"][:3])], "reward replay"
        )
    return out, {"provenance": provenance, "evidence": evidence, "replay": replay}

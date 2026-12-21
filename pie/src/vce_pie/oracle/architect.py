"""Bounded inverse design from signed changes. No question bank or runtime corpus."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from itertools import (
    accumulate,
    combinations,
    combinations_with_replacement,
    pairwise,
    product,
)
from math import log

from .print_review import preflight, require
from .virtuoso import Question, block, book, frac, p, plot, render

# Adjacent intent transitions from 36 authorised student papers (train through 2021).
PRIOR = {
    "1 compute compute": 54,
    "1 compute link": 3,
    "1 compute read": 7,
    "1 compute reason": 4,
    "1 read compute": 9,
    "1 read link": 1,
    "1 read read": 4,
    "1 read reason": 1,
    "1 reason compute": 8,
    "1 reason link": 1,
    "1 reason read": 1,
    "2 compute compute": 132,
    "2 compute link": 7,
    "2 compute read": 9,
    "2 compute reason": 8,
    "2 link compute": 4,
    "2 read compute": 16,
    "2 read read": 5,
    "2 read reason": 2,
    "2 reason compute": 13,
    "2 reason read": 1,
    "2 reason reason": 1,
}
POLICY = {
    2026: "Approved CAS and one bound reference may be used.",
    2027: "Use an approved CAS in the required restricted mode. No custom functions are needed.",
}


@dataclass(frozen=True)
class Brief:
    form: str
    goals: tuple
    marks: int
    parts: int
    graph: bool
    turns: int
    year: int = 2027
    # Conditions on the mathematical behaviour, not a constructor selector.
    conditions: tuple = ()


@dataclass(frozen=True)
class World:
    end: int
    roots: tuple
    changes: tuple
    knots: tuple
    factors: tuple
    sign: int

    @property
    def times(self):
        return (0, *self.roots, self.end)

    @property
    def levels(self):
        return tuple(accumulate(self.changes, initial=F(0)))

    @property
    def up(self):
        return sum(max(0, v) for v in self.changes)

    @property
    def down(self):
        return self.up - self.levels[-1]

    @property
    def turns(self):
        return tuple(
            t
            for t, a, b in zip(self.roots, self.changes, self.changes[1:])
            if a * b < 0
        )

    def hits(self, h):
        return self.levels.count(h) + sum(
            min(a, b) < h < max(a, b) for a, b in zip(self.levels, self.levels[1:])
        )

    @property
    def features(self):
        l = self.levels
        return {
            "closed": l[-1] == 0,
            "touch": len(self.turns) < len(self.roots),
            "repeat_peak": l.count(max(l)) > 1,
            "negative_net": l[-1] < 0,
            "positive_net": l[-1] > 0,
            "return": self.hits(0) > 1,
            "interior_high": max(l) > max(l[0], l[-1]),
            "both_sides": min(l) < 0 < max(l),
        }

    @property
    def shape(self):
        # Collapse scaling, translation, unit changes and sign reflection.
        z = tuple(v * (1 if self.changes[0] > 0 else -1) for v in self.levels)
        order = sorted(set(z))
        return (
            "linear segments" if self.knots else "product",
            tuple(order.index(v) for v in z),
            tuple(self.factors.count(r) for r in self.roots) if self.factors else (),
        )


def linear(values):
    n = len(values) - 1
    zeros = tuple(i for i, x in enumerate(values) if not x)
    edges = (0, *zeros, n)
    changes = tuple(
        sum(F(values[i] + values[i + 1], 2) for i in range(a, b))
        for a, b in pairwise(edges)
    )
    return World(n, zeros, changes, tuple(values), (), 1)


def polynomial(n, roots, s):
    # Integrate a product by expanding coefficients in ascending degree.
    c = [s]
    for r in roots:
        c = [a - r * b for a, b in zip([0] + c, c + [0])]

    def primitive(t):
        return sum(F(k * t ** (i + 1), i + 1) for i, k in enumerate(c))

    z = tuple(sorted(set(roots)))
    edges = (0, *z, n)
    return World(
        n,
        z,
        tuple(primitive(b) - primitive(a) for a, b in pairwise(edges)),
        (),
        roots,
        s,
    )


@lru_cache(maxsize=2)
def worlds(graph):
    out = []
    if graph:
        # Every vertex is visible. Retain exact zero events and avoid hidden crossings.
        for n in (4, 5, 6):
            for count in range(1, 4):
                for zeros in combinations(range(1, n), count):
                    if any(b - a == 1 for a, b in pairwise(zeros)):
                        continue
                    for signs in product((-1, 1), repeat=count + 1):
                        if len(set(signs)) < 2:
                            continue
                        for mods in product((1, 2, 3), repeat=n + 1 - count):
                            it = iter(mods)
                            y = [
                                0
                                if i in zeros
                                else signs[sum(z < i for z in zeros)] * next(it)
                                for i in range(n + 1)
                            ]
                            if any(
                                a + c == 2 * b and b != 0
                                for a, b, c in zip(y, y[1:], y[2:])
                            ):
                                continue
                            out.append(linear(y))
    else:
        for n in (3, 4, 5, 6):
            for d in (1, 2, 3):
                for roots in combinations_with_replacement(range(1, n), d):
                    for s in (-1, 1):
                        w = polynomial(n, roots, s)
                        if w.turns and max(map(abs, w.changes)) <= 12:
                            out.append(w)
    return out


@dataclass(frozen=True)
class Task:
    name: str
    needs: tuple
    intent: str
    part: object


def fmt(xs):
    return ", ".join(map(frac, xs))


def antiderivative(w):
    coeff = [w.sign]
    for r in w.factors:
        coeff = [a - r * b for a, b in zip([0] + coeff, coeff + [0])]
    terms = []
    for i, c in reversed(list(enumerate(coeff, 1))):
        if not c:
            continue
        sign = "-" if c < 0 else ("+" if terms else "")
        mag = abs(F(c, i))
        terms.append(
            sign + ("" if mag == 1 else frac(mag) + " ") + ("t" if i == 1 else f"t^{i}")
        )
    return "".join(terms)


def timing(w):
    # Compute the measure of an event in time, rather than the area under the velocity.
    positive = sum(b - a for a, b, v in zip(w.times, w.times[1:], w.changes) if v > 0)
    stops = [
        (
            t,
            sum(
                b - a
                for a, b, v in zip(w.times, w.times[1:], w.changes)
                if v > 0 and b <= t
            ),
        )
        for t in w.roots
    ]
    viable = [
        (t, k)
        for t, k in stops
        if 0 < k < positive
        and F(k, positive) != F(t, w.end)
        and F(k, positive)
        != sum(v for b, v in zip(w.times[1:], w.changes) if b <= t and v > 0) / w.up
    ]
    if not viable:
        return None
    t, k = max(viable, key=lambda pair: abs(F(pair[1], positive) - F(pair[0], w.end)))
    return t, k, positive


def tasks(w):
    # Independent operators. Each disjunction is a set of alternate derivations.
    v = w.changes
    l = w.levels
    high, low = max(l), min(l)
    distance = w.up + w.down
    z = fmt(w.roots)
    t = fmt(w.turns)
    stationary = f"The velocity is zero at $t={z}$."
    ts = f"The velocity changes sign at $t={t}$."
    areas = f"The successive signed displacements, in metres, are ${fmt(v)}$."
    positions = (
        f"At $t={fmt(w.times)}$ the positions are ${fmt(l)}$ metres, respectively."
    )
    if w.knots:
        detail = (
            "Use signed areas between successive integer times. These are $"
            + fmt(F(a + b, 2) for a, b in zip(w.knots, w.knots[1:]))
            + "$ metres, in order."
        )
    else:
        detail = (
            f"Evaluate the change in $S(t)={antiderivative(w)}$ over each interval."
        )
    out = []

    def add(name, needs, intent, prompt, *rubric):
        out.append(
            Task(
                name,
                tuple(frozenset(dep.split()) for dep in needs.split("|")),
                intent,
                p(prompt, *rubric),
            )
        )

    add("zeros", "", "read", "At what times is the particle at rest?", stationary)
    add(
        "turns",
        "zeros|",
        "reason",
        "At what times does the particle reverse direction? Explain how you decided.",
        ts,
        (
            stationary + " At the remaining zeros the sign stays the same."
            if w.features["touch"]
            else "Check the velocity on both sides of each zero. A zero alone is insufficient."
        ),
    )
    add(
        "areas",
        "zeros|turns|",
        "compute",
        "Divide the journey at every instant of rest. Find the signed displacement over each resulting interval.",
        detail,
        areas,
    )
    add(
        "net",
        "areas",
        "link",
        "Hence find the displacement over the whole journey.",
        f"Sum the signed changes to get ${frac(l[-1])}$ m.",
    )
    add(
        "distance",
        "areas",
        "compute",
        "Find the total distance travelled.",
        "Add the magnitudes of the displacements, including all intervals of negative velocity.",
        f"The total distance is ${frac(distance)}$ m.",
    )
    add(
        "range",
        "areas",
        "compute",
        "Find the range of positions occupied by the particle.",
        positions,
        f"Compare endpoints and stationary values to obtain $[{frac(low)},{frac(high)}]$ m.",
    )
    if w.features["return"]:
        k = w.hits(0) - 1
        add(
            "return",
            "areas|range",
            "reason",
            "How many times after it starts does the particle reach its starting position? Justify your answer.",
            positions,
            "Count zero endpoints once and one crossing per strict sign change in position. The position is monotone between stops.",
            f"Exclude the start to obtain ${k}$ subsequent "
            + ("visit." if k == 1 else "visits."),
        )
    if w.up != w.down:
        ratio = frac(w.down / w.up)
        add(
            "balance",
            "areas|distance net",
            "link",
            "On a second run each positive velocity is multiplied by a constant $k>0$. All other velocities are unchanged. Find $k$ so that the particle finishes where it started.",
            f"Forward travel was ${frac(w.up)}$ m and backward travel was ${frac(w.down)}$ m.",
            f"Require ${frac(w.up)} k={frac(w.down)}$, giving $k={ratio}$.",
        )
    if high > 0 and low < 0:
        width = high - low + 1
        add(
            "offset",
            "range",
            "reason",
            f"The same motion is repeated from position $b$ metres. For which values of $b$ does the particle stay in the interval $[0,{frac(width)}]$ throughout?",
            f"The smallest position must satisfy $b>={frac(-low)}$.",
            f"The greatest position requires $b<={frac(width - high)}$.",
            f"Both are necessary and sufficient, so ${frac(-low)}<=b<={frac(width - high)}$.",
        )
    if high > 0:
        peak = [a for a, b in zip(w.times, l) if b == high]
        add(
            "peak",
            "areas|range",
            "link",
            "When is the particle furthest to the right? Give all such times and justify your answer.",
            positions,
            f"The largest position is ${frac(high)}$ m at $t={fmt(peak)}$. Between consecutive stops the motion is in one direction.",
        )
    sample = timing(w)
    if sample:
        time, k, positive = sample
        add(
            "sample",
            "turns|areas|zeros",
            "reason",
            f"A camera takes one photograph at a time chosen uniformly at random over the journey. Given that the particle is moving to the right in the photograph, find the probability that the photograph was taken before $t={time}$.",
            f"Positive velocity lasts for a total of ${positive}$ seconds.",
            f"The duration before $t={time}$ with positive velocity is ${k}$ s.",
            f"The conditional probability is ${frac(F(k, positive))}$. Use lengths of time, not areas under the velocity graph.",
        )
    # Invert the level-count function by sweeping actual critical heights.
    cuts = sorted(set(l))
    bins = [(a, b, w.hits((a + b) / 2)) for a, b in pairwise(cuts)]
    for a, b, count in bins:
        if (
            count >= 2
            and sum(c == count for _, _, c in bins) == 1
            and all(w.hits(h) != count for h in cuts)
        ):
            add(
                "level",
                "areas|range",
                "reason",
                f"A sensor at position $h$ metres records an event each time the particle is there, including either endpoint of the journey. Determine all $h$ giving exactly {count} events.",
                positions,
                "Count one event on each monotone segment spanning the chosen height, counting a shared endpoint only once.",
                f"At the distinct critical heights ${fmt(cuts)}$ the counts are ${fmt(map(w.hits, cuts))}$ respectively. Between them the counts in order are ${fmt(c for _, _, c in bins)}$. Outside the range there are none.",
                f"The required interval is ${frac(a)} < h < {frac(b)}$.",
            )
    return out


def ordering(prev, nxt, form):
    key = "1" if form == "1" else "2"
    prefix = key + " " + prev + " "
    denom = 4 + sum(n for k, n in PRIOR.items() if k.startswith(prefix))
    return log((1 + PRIOR.get(prefix + nxt, 0)) / denom)


@lru_cache(maxsize=512)
def routes(spec, b):
    valid = []

    def walk(path, seen, marks):
        if len(path) == b.parts:
            if marks == b.marks and set(b.goals) <= seen and path[-1] in b.goals:
                valid.append(path)
            return
        if len(set(b.goals) - seen) > b.parts - len(path):
            return
        for name, needs, m in spec:
            if name in seen or marks + m > b.marks:
                continue
            if not any(dep <= seen and (bool(dep) == bool(path)) for dep in needs):
                continue
            if name == "sample" and "sample" not in b.goals:
                continue
            if "balance" in seen or "offset" in seen or "level" in seen:
                continue
            if name == "net" and "range" in seen:
                continue
            walk(path + (name,), seen | {name}, marks + m)

    walk((), frozenset(), 0)
    return valid


def options(w):
    # Each rival is a different incorrect operation on the same signed areas.
    d = w.up + w.down
    rivals = [
        (d + min(map(abs, w.changes)), "counting the shortest leg twice"),
        (abs(w.up - w.down), "magnitude of the net displacement"),
        (w.up, "forward travel only"),
        (2 * max(w.up, w.down), "assuming equal travel in both directions"),
        (max(w.levels) - min(w.levels), "span of positions"),
        (d - min(map(abs, w.changes)), "omitting the shortest leg"),
        (abs(w.up - w.down) + min(w.up, w.down), "adding the smaller total only once"),
    ]
    seen = {d}
    accepted = [(d, "sum of all absolute changes")]
    for val, why in rivals:
        if val > 0 and val not in seen:
            seen.add(val)
            accepted.append((val, why))
    return sorted(accepted[:5]) if len(accepted) >= 5 else []


@dataclass(frozen=True)
class Plan:
    request: Brief
    w: World
    path: tuple
    score: float

    @property
    def identity(self):
        return self.w.shape, self.path


def cost(w):
    return (
        len(w.roots),
        sum(v.denominator > 2 for v in w.changes),
        sum(abs(x) for x in w.knots),
        w.end,
        tuple(w.changes),
    )


@lru_cache(maxsize=192)
def search(b, learn=True, first=False, exclude=()):
    if b.year not in POLICY or b.form not in ("1", "A", "B"):
        raise ValueError("unsupported profile")
    if b.form == "A" and (b.goals != ("distance",) or (b.parts, b.marks) != (1, 1)):
        raise ValueError("unsupported choice target")
    raw_counts, pool = representatives(
        b.graph, b.turns, b.form, b.conditions, "sample" in b.goals
    )
    counts = raw_counts.copy()
    return rank(b, learn, first, exclude, counts, pool)


@lru_cache(maxsize=40)
def representatives(graph, turns, form, conditions, sample):
    counts = Counter()
    pool = {}
    for w in worlds(graph):
        if len(w.turns) != turns:
            counts["turns"] += 1
            continue
        if not all(w.features.get(k, False) for k in conditions):
            counts["condition"] += 1
            continue
        if form == "1" and any(v.denominator > 6 for v in w.changes):
            counts["load"] += 1
            continue
        if form == "A" and not options(w):
            counts["collision"] += 1
            continue
        # Retain the least costly representative of each qualitative behaviour.
        key = (
            w.shape,
            w.sign if not w.knots else w.knots[0] > 0,
            bool(timing(w)) if sample else False,
        )
        if key not in pool or cost(w) < cost(pool[key]):
            pool[key] = w
    return counts, pool


def rank(b, learn, first, exclude, counts, pool):
    best = None
    for w in pool.values():
        by = {a.name: a for a in tasks(w)}
        if b.form == "A":
            if not options(w):
                counts["collision"] += 1
                continue
            paths = [("distance",)]
        else:
            paths = routes(
                tuple((a.name, a.needs, len(a.part.criteria)) for a in by.values()), b
            )
        if not paths:
            counts["no_path"] += 1
        for path in paths:
            if (w.shape, path) in exclude:
                counts["repeat"] += 1
                continue
            fit = (
                sum(
                    ordering(by[a].intent, by[c].intent, b.form)
                    for a, c in pairwise(path)
                )
                if learn
                else 0
            )
            score = (
                fit
                + 0.3 * len({by[t].intent for t in path})
                - 0.18 * cost(w)[1]
                - 0.05 * w.end
            )
            if "turns" in path and w.features["touch"]:
                score += 1
            if "peak" in path and w.features["repeat_peak"]:
                score += 1
            if b.form == "A":
                score += len(set(map(abs, w.changes))) + int(w.features["return"])
            candidate = Plan(b, w, path, score)
            counts["feasible"] += 1
            if first:
                return candidate, counts
            if not best or score > best.score:
                best = candidate
    return best, counts


def rule(w):
    if w.knots:
        raise ValueError("visual input only")
    return ("-" if w.sign < 0 else "") + " ".join(
        f"(t-{r})" + (f"^{w.factors.count(r)}" if w.factors.count(r) > 1 else "")
        for r in w.roots
    )


def stem(w):
    intro = "A particle moves along a straight line. Its position at time $t=0$ is zero. Time $t$ is measured in seconds and velocity $v$ in metres per second."
    if w.knots:
        return (
            intro
            + "\n\nThe velocity graph consists of straight line segments joining the marked points. Each marked point has integer coordinates.\n\n"
            + plot(
                None,
                -1,
                w.end + 0.8,
                min(w.knots) - 0.8,
                max(w.knots) + 0.8,
                range(1, w.end + 1),
                [y for y in range(min(w.knots), max(w.knots) + 1) if y],
                points=[None, *[(i, y, "") for i, y in enumerate(w.knots)]],
                x="t",
                y="v",
                unit=31,
                vertices=list(enumerate(w.knots)),
            )
        )
    return intro + f"\n\n$ v(t)={rule(w)}, quad 0<=t<={w.end}. $"


def written(plan):
    w = plan.w
    by = {t.name: t.part for t in tasks(w)}
    parts = [by[k] for k in plan.path]
    split = 0
    if (
        plan.request.parts > 3
        or plan.request.marks > 7
        or plan.request.graph
        and plan.request.parts > 2
    ):
        split = 2 if plan.request.graph else len(parts) // 2
    seen = set()
    for j, task in enumerate(parts):
        if task.criteria[0] in seen:
            evidence = {
                "return": "Identify the intervals on which the position crosses zero and check stops at the origin separately.",
                "level": "Partition the possible sensor positions at all distinct endpoint and stationary positions.",
                "peak": "Identify every time associated with the greatest recorded position.",
                "range": "Use the positions at rest and at the boundaries to locate both extreme values.",
            }
            parts[j] = p(
                task.prompt,
                evidence[plan.path[j]],
                *task.criteria[1:],
                lines=task.lines,
            )
        seen.update(task.criteria)
    q = Question(
        stem(w),
        parts,
        split,
        "Use the same motion unless a change is specified.",
        "Credit equivalent calculations. A sign error carried forward can earn subsequent method marks if the interpretation is consistent.",
    )
    require(q.total == plan.request.marks, "mark total")
    return q


def pages(plan, i=1):
    w = plan.w
    if plan.request.form == "A":
        opts = options(w)
        choice = "\n\n".join(
            f"*{chr(65 + j)}.*  ${frac(v)}$ m" for j, (v, _) in enumerate(opts)
        )
        label = next(chr(65 + j) for j, (v, _) in enumerate(opts) if v == w.up + w.down)
        why = "\n\n".join(
            f"*{chr(65 + j)}.*  {reason.capitalize()}."
            for j, (_, reason) in enumerate(opts)
        )
        return (
            [
                f"#heading[Question {i}][1 mark]\n\n"
                + stem(w)
                + "\n\nWhat is the total distance travelled over the whole journey?\n\n"
                + choice
            ],
            f"#heading[Question {i}][1 mark]\n\n*Answer {label}* \n\nThe signed displacements in metres are ${fmt(w.changes)}$. The sum of their magnitudes is ${frac(w.up + w.down)}$ m.\n\n"
            + why,
        )
    q = written(plan)
    return block(q, i).split("#pagebreak()"), block(q, i, True)


def edition(plan):
    b = plan.request
    student, guide = pages(plan)
    policy = "No technology or notes." if b.form == "1" else POLICY[b.year]
    header = f"Examination {b.form if b.form == '1' else '2   ·   Section ' + b.form}   ·   {b.year}"
    student[0] = policy + " Give exact answers.\n\n" + student[0]
    books = {}
    for role, src, expected in [
        ("student", book(header, student), len(student)),
        ("teacher", book("Marking guide   ·   " + header, [guide]), 1),
    ]:
        data = render(src)
        checks = preflight(data)
        require(len(checks) == expected, "unexpected page break")
        if role == "student" and b.graph:
            from .architect_visible import read_rates

            require(
                read_rates(data)
                == [(plan.w.knots, plan.w.levels, plan.w.up + plan.w.down)],
                "visible mismatch",
            )
        books[role] = (src, data, checks)
    return books

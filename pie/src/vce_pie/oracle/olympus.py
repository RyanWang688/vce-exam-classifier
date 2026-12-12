"""Author-side inverse design. A measurement partitions possible hidden states."""

from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations, product
from random import Random

from .virtuoso import Question, frac, p, plot

# Intra-part co-occurrences up to 2021. Later material excluded from ranking.
SUPPORT = {("slope", "value"): 18, ("integral", "value"): 19, ("integral", "slope"): 1}
S = tuple(range(1, 7))
K = tuple(range(-3, 4))


@dataclass(frozen=True)
class Probe:
    tag: str
    text: str
    values: tuple
    proof: str = ""


def inverse(states, probes, depth=2):
    """Find minimal identifying conjunctions with a consequential transfer.
    Every one-clause deletion must admit a different *target*, not just a different state.
    """
    if (
        len(set(states)) != len(states)
        or depth < 1
        or any(len(r.values) != len(states) for r in probes)
    ):
        raise ValueError("invalid measurement domain")
    all_ids = set(range(len(states)))
    for i, state in enumerate(states):
        cells = {
            r: frozenset(j for j, v in enumerate(r.values) if v == r.values[i])
            for r in probes
        }
        eligible = [r for r, c in cells.items() if depth <= len(c) < len(states)]
        for obs in combinations(eligible, depth):
            if all_ids.intersection(*(cells[r] for r in obs)) != {i}:
                continue
            drops = [
                all_ids.intersection(*(cells[t] for t in obs if t != r)) for r in obs
            ]
            for target in probes:
                if target in obs or any(d <= cells[target] for d in drops):
                    continue
                yield (
                    state,
                    obs,
                    target,
                    tuple(tuple(states[j] for j in sorted(cells[r])) for r in obs),
                )


def expression(terms):
    out = ""
    for coeff, name in terms:
        if coeff:
            out += (
                ("-" if coeff < 0 else "+" if out else "")
                + ("" if abs(coeff) == 1 and name else frac(abs(coeff)))
                + name
            )
    return out or "0"


def power(x, n):
    return "" if not n else x if n == 1 else f"{x}^{n}"


def measurements(terms):
    # Integrate / differentiate each monomial in x, leaving the unknown k symbolic.
    for tag, u, v in (
        [("value", i, i) for i in (-1, 0, 1)]
        + [("slope", i, i) for i in (-1, 0, 1)]
        + [("integral", 0, 1), ("integral", -1, 1)]
    ):
        coeff = [F(0)] * 3
        for a, b, c in terms:
            if tag == "integral":
                t = F(v ** (a + 1) - u ** (a + 1), a + 1)
            elif tag == "slope":
                t = a * u ** max(0, a - 1)
            else:
                t = u**a
            coeff[b] += c * t
        text = {
            "slope": f"f'({u})",
            "value": f"f({u})",
            "integral": f"integral_({u})^{v} f(x) dif x",
        }[tag]
        proof = expression([(coeff[j], power("k", j)) for j in (2, 1, 0)])
        yield Probe(
            tag,
            text,
            tuple(sum(t * k**j for j, t in enumerate(coeff)) for k in K),
            proof,
        )


def continuous(seed, limit=96):
    rng = Random(seed)
    basis = list(product(range(4), range(3)))
    for _ in range(limit):
        terms = sorted(
            [
                (a, b, rng.choice((-2, -1, 1, 2)))
                for a, b in rng.sample(basis, rng.choice((3, 4)))
            ],
            reverse=True,
        )
        if not any(a >= 2 for a, b, c in terms):
            continue
        probes = list(measurements(terms))
        for k, obs, t, sets in inverse(K, probes):
            if (
                k == 0
                or len({r.tag for r in (*obs, t)}) != 3
                or any(len(s) != 2 for s in sets)
            ):
                continue
            # Two roots of a nonconstant quadratic exhaust the real line.
            if any(r.values[K.index(k)].denominator != 1 for r in obs):
                continue
            if t.values[K.index(k)] == 0 or len(set(t.values)) < 4:
                continue
            yield tuple(terms), k, obs, t, sets


def written(plan):
    terms, k, obs, t, sets = plan
    fn = expression(
        [
            (c, " ".join(filter(None, (power("k", b), power("x", a)))))
            for a, b, c in terms
        ]
    )
    i = K.index(k)
    a, b = obs
    return Question(
        f"Let $f:RR -> RR$, where $f(x)={fn}$ and $k$ is a real constant.",
        [
            p(
                f"Given that ${a.text}={frac(a.values[i])}$, find all possible values of $k$.",
                f"Set ${a.proof}={frac(a.values[i])}$.",
                f"Solve the quadratic to obtain $k in {show(sets[0])}$.",
            ),
            p(
                f"It is now known that ${b.text}={frac(b.values[i])}$. Determine $k$, showing why this additional information alone would be insufficient.",
                f"${b.proof}={frac(b.values[i])}$ gives $k in {show(sets[1])}$.",
                f"Only $k={k}$ satisfies both conditions.",
            ),
            p(
                f"Using both conditions, evaluate ${t.text}$. Show your working.",
                f"Obtain ${t.text}={t.proof}$ or substitute first.",
                f"The value is ${frac(t.values[i])}$.",
            ),
        ],
    )


def show(values):
    return "{" + ", ".join(map(str, sorted(values))) + "}"


def maps(seed):
    rng = Random(seed)
    for _ in range(64):
        f, g = tuple(rng.choices(S, k=len(S))), tuple(rng.choices(S, k=len(S)))
        if min(len(set(f)), len(set(g))) < 3:
            continue
        probes = []
        for n in (1, 2, 3):
            for word in product("fg", repeat=n):
                values = S
                text = "x"
                for op in word:
                    row = f if op == "f" else g
                    values = tuple(row[x - 1] for x in values)
                    text = op + "(" + text + ")"
                if values not in [p.values for p in probes]:
                    probes.append(Probe("".join(word), text, values))
        yield f, g, probes


def panels(f, g):
    def draw(name, ys):
        return plot(
            None,
            -1,
            7,
            -1,
            7,
            S,
            S,
            unit=18,
            y=name + "(x)",
            points=[None] + [(x, y, "") for x, y in zip(S, ys)],
        )

    return (
        "The graphs show two functions from $S="
        + show(S)
        + "$ to $S$.\n\n#v(12pt)\n#grid(columns:(1fr,1fr),["
        + draw("f", f)
        + "],["
        + draw("g", g)
        + "])"
    )


def discrete(seed, depth=2):
    for f, g, probes in maps(seed):
        for k, obs, t, sets in inverse(S, probes, depth):
            if (
                len(t.tag) < 2
                or set(t.tag) != {"f", "g"}
                or not all(len(o.tag) <= 2 for o in obs)
            ):
                continue
            parts = [
                p(
                    "Find all $x in S$ for which $"
                    + r.text
                    + "="
                    + str(r.values[k - 1])
                    + "$.",
                    "$x in " + show(s) + "$.",
                    lines=1,
                )
                for r, s in zip(obs, sets)
            ]
            parts.append(
                p(
                    f"A single input $x$ satisfies all the preceding equations. Find ${t.text}$ for this input.",
                    f"Intersect the solution sets to get $x={k}$.",
                    f"Compose from inside out to get ${t.values[k - 1]}$.",
                )
            )
            return Question(panels(f, g), parts), (f, g, k, obs, t, sets)
    raise ValueError("no identifying system")


def conditional(f, g, a, b):
    left = {x for x in S if f[g[x - 1] - 1] <= a}
    right = {x for x in S if g[f[x - 1] - 1] <= b}
    return left, right


def choices(seed):
    for f, g, _ in maps(seed):
        for a, b in product(S[:-1], repeat=2):
            l, r = conditional(f, g, a, b)
            n = len(l & r)
            if not n or not l - r or not r - l or not set(S) - (l | r):
                continue
            opts = [F(n, len(r)), F(n, len(l)), F(n, 6), F(len(l), 6), 1 - F(n, len(r))]
            if len(set(opts)) != 5:
                continue
            # A single moved point in either graph must change the answer.
            mutations = []
            for side in range(2):
                for x, y in product(S, S):
                    pair = [list(f), list(g)]
                    pair[side][x - 1] = y
                    u, v = conditional(*pair, a, b)
                    if v and F(len(u & v), len(v)) != opts[0]:
                        mutations.append((side, x, y, F(len(u & v), len(v))))
                        break
            if len(mutations) == 2:
                stem = (
                    panels(f, g)
                    + f"\n\nIf $X$ is uniform on $S$, then $Pr(f(g(X)) <= {a} | g(f(X)) <= {b})$ is"
                )
                row = (
                    stem,
                    "|".join(map(frac, opts)),
                    f"Restrict to ${show(r)}$. The favourable inputs are ${show(l & r)}$, giving ${frac(opts[0])}$.",
                )
                yield row, (f, g, a, b, opts, mutations)

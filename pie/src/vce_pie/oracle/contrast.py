"""Plan separating follow-ups from response tables. No student performance assumptions."""

from dataclasses import dataclass
from fractions import Fraction as F
from hashlib import sha256
from itertools import combinations, product
from random import Random

from .factor_evidence import Register, complete
from .virtuoso import Question, frac, p


@dataclass(frozen=True)
class Lesson:
    indices: tuple
    methods: tuple
    signatures: tuple
    identity: str
    anchors: int


def signature(rows):
    # Canonical equality partitions up to case permutations, response recoding
    # and renaming distractors. Keep the normative method distinguished.
    def encode(order):
        result = []
        for row in rows:
            ids = {}
            result.append(tuple(ids.setdefault(row[j], len(ids)) for j in order))
        return tuple(sorted(result))

    from itertools import permutations

    if not 2 <= len(rows) <= 5 or not 2 <= len(rows[0]) <= 7:
        raise ValueError("signature budget")
    return min(encode((0, *order)) for order in permutations(range(1, len(rows[0]))))


def teach(inputs, responses, seed, *, places=None):
    if (
        not 2 <= len(inputs) <= 1296
        or len(inputs) != len(responses)
        or not 3 <= len(responses[0]) <= 7
        or any(len(row) != len(responses[0]) for row in responses)
    ):
        raise ValueError("response budget")
    if places not in (None, 1, 2, 3, 4):
        raise ValueError("unsupported precision")
    observed = (
        responses
        if places is None
        else [tuple(round(x, places) for x in r) for r in responses]
    )
    candidates = []
    for i, r in enumerate(observed):
        # Collapse complete-domain observational duplicates. Do not penalise an alternative method.
        active = tuple(j for j, x in enumerate(r) if x == r[0])
        if len(active) >= 3 and r[0] != 0:
            candidates.append((i, active))
    Random(seed).shuffle(candidates)
    columns = [tuple(x) for x in zip(*observed)]
    for i, active in candidates[:64]:
        methods = tuple({columns[j]: None for j in active})
        active = tuple(columns.index(col) for col in methods)
        if len(active) < 3:
            continue
        tests = [
            j
            for j, x in enumerate(inputs)
            if sum(a != b for a, b in zip(x, inputs[i])) == 1
        ]
        if len(tests) > 32:
            raise ValueError("too many single-variable interventions")

        def labels(j, active=active):
            return tuple(observed[j][m] for m in active)

        for count in (1, 2, 3):
            for selected in combinations(tests, count):
                vectors = tuple(labels(t) for t in (i, *selected))
                if len(set(zip(*vectors))) == len(active):
                    return Lesson(
                        (i, *selected),
                        active,
                        vectors,
                        sha256(repr(signature(vectors)).encode()).hexdigest(),
                        len(candidates),
                    )
    raise ValueError("no separating lesson")


def cases(topic, rules):
    if topic == "gradient":
        if not rules:
            raise ValueError("missing evidence")
        op = rules.audit().combine

        def outcomes(u, a, v, b):
            return (op(u, v, a, b), a * v, u * b, a * b, a + b, u * v, v * a + b * u)

        return (
            range(-2, 4),
            outcomes,
            ("product rule", "a v", "u b", "a b", "a+b", "u v", "reverse order"),
            ("u", "a", "v", "b"),
        )
    if topic == "conditional":

        def outcomes(u, a, v, b):
            n = u + a + v + b
            return (
                F(u, u + v),
                F(u, u + a),
                F(u + a, n),
                F(u, n),
                F(u + v, n),
                F(a, a + b),
                F(u, n) / F(u + v, n),
            )

        return (
            range(1, 7),
            outcomes,
            (
                "conditional rule",
                "u/(u+a)",
                "(u+a)/(u+a+v+b)",
                "u/(u+a+v+b)",
                "(u+v)/(u+a+v+b)",
                "a/(a+b)",
                "ratio rule",
            ),
            ("u", "a", "v", "b"),
        )
    raise ValueError("unknown subject")


def make(topic, rules, seed, places=None):
    domain, fn, names, symbols = cases(topic, rules)
    pairs = list(product(domain, repeat=2))
    inputs = list(product(domain, repeat=4))
    raw = [tuple(map(F, fn(*t))) for t in inputs]
    n = len(pairs)
    target = [tuple(row[0] for row in raw[i : i + n]) for i in range(0, len(raw), n)]
    # One strip per distinct first coordinate, rotating the second coordinate.
    ids = tuple(i * len(domain) + (i + 1) % len(domain) for i in range(len(domain)))
    model = complete(
        [target[i] for i in ids], [[row[j] for row in target] for j in ids], ids, ids
    )
    registry = Register()
    token = registry.admit(target, model, topic, purpose="research-author")
    responses = [
        (registry.read(token, *divmod(i, n)), *row[1:]) for i, row in enumerate(raw)
    ]
    if any(row[0] != row[-1] for row in responses):
        raise ValueError("alternative disagrees")
    lesson = teach(inputs, responses, seed, places=places)
    idx = lesson.indices
    rows = [inputs[i] for i in idx]
    outputs = [responses[i][0] for i in idx]
    rivals = lesson.methods[1:]
    witnesses = [
        next(i for i, row in enumerate(lesson.signatures) if row[0] != row[m])
        for m in range(1, len(lesson.methods))
    ]
    labels = "ABCD"
    tab = ["[*Case*]"] + ["[$" + s + "$]" for s in symbols]
    for j, row in enumerate(rows):
        tab.append("[" + labels[j] + "]")
        tab.extend("[$" + str(z) + "$]" for z in row)
    table = (
        "#table(columns:(60pt,55pt,55pt,55pt,55pt),align:center,inset:6pt,"
        + ",".join(tab)
        + ")"
    )
    if topic == "gradient":
        intro = "For each case let $f(x)=u+a x$, $g(x)=v+b x$ and $H(x)=f(x) g(x)$."
        ask = "the gradient of the graph of $H$ at $x=0$"
        why = "The product rule gives $a v+u b$. Equivalently, expand and read off the coefficient of $x$."
    else:
        intro = "A club has $u$ junior runners, $a$ junior swimmers, $v$ senior runners and $b$ senior swimmers. Each member belongs to just one group. A member is chosen uniformly at random. Each row describes a different club."
        ask = "the probability that the member is a junior given that the member is a runner"
        why = "There are $u+v$ runners. Of these, $u$ are juniors. Accept the equivalent ratio of probabilities."
    stem = intro + "\n\n" + table
    first = p(
        f"For case A, find {ask}. Show your reasoning.",
        why,
        f"Case A gives ${frac(outputs[0])}$.",
    )
    more = p(
        "Repeat the calculation for "
        + ("case B." if len(rows) == 2 else "each remaining case."),
        *(f"Case {labels[i]} gives ${frac(x)}$." for i, x in enumerate(outputs) if i),
    )
    proposals = ", quad ".join(names[m] for m in rivals)
    claims = [
        f"For ${names[m]}$, case {labels[w]} gives ${frac(responses[idx[w]][m])}$ instead of ${frac(outputs[w])}$."
        for m, w in zip(rivals, witnesses)
    ]
    end = p(
        f"The following expressions have been proposed as general rules.\n\n$ {proposals} $\n\nExplain why case A alone could be misleading. For each rule give a counterexample from the table.",
        f"Every proposed calculation also gives ${frac(outputs[0])}$ in A. One agreement does not establish a rule.",
        *claims,
        lines=len(claims) + 1,
    )
    if any(outputs[0] != responses[idx[0]][m] for m in rivals):
        raise ValueError("rounded collision only")
    question = Question(
        stem,
        [first, more, end],
        split=2 if len(rivals) > 2 else 0,
        continuation="Refer to the cases on the preceding page.",
        note="Award the reasoning mark for a valid method. A matching number alone does not demonstrate that method. Do not infer a particular error from a single response.",
    )
    trace = {
        "rank": len(model.rows),
        "token": token,
        "topic": topic,
        "signature": lesson.identity,
        "methods": [names[j] for j in lesson.methods],
        "cases": rows,
        "answers": list(map(str, outputs)),
        "rivals": [names[m] for m in rivals],
        "visible": [list(map(str, row)) for row in lesson.signatures],
    }
    registry.revoke(token)
    return question, trace

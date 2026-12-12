"""Student-only solver. Does not import the assembly code or its constructors."""

import re
from fractions import Fraction as F
from itertools import combinations

import pymupdf

from . import inquiry, witness


def require(b):
    if not b:
        raise ValueError("Unrecognised evidence or invalid assessment")


def respond(domain, n, tests, target, given):
    outcomes = {}
    failed = {}

    def curve(data):
        r = inquiry.solve(2, [(tests[k], v) for k, v in data.items()], target)
        require(r["state"] != "conflict")
        return [
            (tuple(v["shifted"]), v["target"])
            for k, v in r.items()
            if k in ("base", "other")
        ]

    if domain == "cards":
        bags = witness.enumerate_bags(n, 2, True)
        require(
            all(
                any(key in r for r in bags.values())
                for key in [*tests.values(), target]
            )
        )

        def observations(data):
            return [
                (w, str(r.get(target, 0)))
                for w, r in bags.items()
                if all(r.get(tests[k], 0) == F(v) for k, v in data.items())
            ]

        local = observations(given)
    else:
        local = curve(given)
    require(local)
    for length in range(4):
        for group in combinations("ABC", length):
            name = "".join(group)
            if domain == "cards":
                seen = {}
                for w, r in bags.items():
                    index = tuple(r.get(tests[k], 0) for k in group)
                    answer = str(r.get(target, 0))
                    if index in seen and seen[index][1] != answer:
                        failed[name] = (seen[index], (w, answer))
                        break
                    seen[index] = (w, answer)
                else:
                    outcomes[name] = len(seen)
            else:
                choices = curve(dict.fromkeys(group, 0))
                if len({a for _, a in choices}) > 1:
                    failed[name] = choices
                else:
                    outcomes[name] = None
    minimal = [g for g in outcomes if not any(set(h) < set(g) for h in outcomes)]
    maximal = [g for g in failed if not any(set(h) > set(g) for h in failed)]
    require(minimal and "" not in minimal)
    if domain == "curve":
        for g in minimal:
            outcomes[g] = [curve({j: int(j == k) for j in g})[0][1] for k in g]
    pair = "".join(sorted(given))
    answers = {a for _, a in local}
    return {
        "domain": domain,
        "pair": pair,
        "labels": [*tests.values(), target],
        "facts": list(given.values()),
        "local": local,
        "value": next(iter(answers)) if len(answers) == 1 else "?",
        "status": "law"
        if pair in outcomes
        else "exception"
        if len(answers) == 1
        else "open",
        "sufficient": list(outcomes),
        "minimal": {g: outcomes[g] for g in minimal},
        "maximal": {g: failed[g] for g in maximal},
    }


def read(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        require(len(doc) == 1)
        p = doc[0]
        require(
            not p.get_images()
            and not p.get_drawings()
            and not p.first_annot
            and not p.rotation
        )
        require(
            all(
                t["type"] == 0
                and not any(t["color"])
                and t["opacity"] == 1
                and p.rect.contains(t["bbox"])
                for t in p.get_texttrace()
            )
        )
        lines = p.get_text().strip().splitlines()
    require(len(lines) == 15 and lines[0] == "Measurement decisions")
    if lines[1] == "Let f be a real polynomial of degree at most two.":
        domain, n = "curve", 2
        require(
            lines[2:4]
            == [
                "I(a, b) is the definite integral of f from a to b.",
                "Each reading below is exact.",
            ]
        )
    else:
        m = re.fullmatch(
            r"A bag contains ([78]) cards labelled 1, 2 or 3, with every label present\.",
            lines[1],
        )
        require(
            m
            and lines[2:4]
            == [
                "Two cards are drawn independently and uniformly with replacement.",
                "S is their sum, P their product and R the absolute difference. Readings are probabilities.",
            ]
        )
        domain, n = "cards", int(m[1])
    tests = {}
    for i, k in enumerate("ABCT", 4):
        require(lines[i].startswith(k + " = "))
        name = lines[i][4:]
        if domain == "cards":
            m = re.fullmatch(r"Pr\(([SPR] = \d+)\)", name)
            require(m)
            name = m[1]
        tests[k] = name
    target = tests.pop("T")
    require(len({*tests.values(), target}) == 4)
    m = re.fullmatch(
        r"An observer reports ([ABC]) = (-?\d+(?:/\d+)?) and ([ABC]) = (-?\d+(?:/\d+)?)\.",
        lines[8],
    )
    require(m and m[1] < m[3])
    require(
        lines[9:]
        == [
            "(a) Do these two values determine T? If so, give its value and justify uniqueness.",
            "Otherwise, exhibit two admissible examples with different values of T.   [3]",
            "(b) Start again without the reported values. Choose readings before their values are known.",
            "Find every minimal subset of A, B and C that always determines T.   [4]",
            "A subset is minimal if removing any one of its readings destroys that guarantee.",
            "Prove both sufficiency and minimality. You may use systematic enumeration.",
        ]
    )
    return respond(domain, n, tests, target, {m[1]: m[2], m[3]: m[4]})

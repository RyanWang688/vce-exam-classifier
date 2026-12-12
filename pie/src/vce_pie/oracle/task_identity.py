"""Bounded equivalence certificates from visible probability tasks alone."""

from fractions import Fraction
from itertools import permutations

from .assessment_read import read
from .witness import enumerate_bags


def signature(data):
    r = read(data)
    if r["domain"] != "cards":
        raise ValueError("No enumerated domain certificate")
    n = sum(r["local"][0][0])
    worlds = enumerate_bags(n, 2, True)
    observations = dict(zip(r["pair"], map(Fraction, r["facts"]), strict=True))
    forms = []
    # Same permutation across all admissible worlds and every observable.
    # Never sort each column independently: this would destroy dependence.
    for p in permutations(range(3)):
        ordered = [worlds[tuple(w[j] for j in p)] for w in sorted(worlds)]

        def column(k, ordered=ordered):
            return tuple(w.get(k, Fraction(0)) for w in ordered)

        target = column(r["labels"][3])
        tests = sorted(
            (k in observations, column(name), observations.get(k))
            for k, name in zip("ABC", r["labels"][:3], strict=True)
        )
        forms.append((target, tuple(tests)))
    design = min(
        (target, tuple((known, c) for known, c, v in tests)) for target, tests in forms
    )
    return {"size": n, "design": design, "instance": min(forms), "status": r["status"]}


def relation(a, b):
    if a["size"] != b["size"]:
        return "domain_changed"
    if a["instance"] == b["instance"]:
        return "same_table_and_facts"
    if a["design"] == b["design"]:
        return "data_flip" if a["status"] != b["status"] else "data_variant"
    return "no_table_match"

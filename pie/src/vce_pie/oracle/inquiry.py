"""Local challenger. Input is exclusively a single printed student page.
Solve in powers of (x-1) using rational row reduction. No author imports.
"""

import re
from fractions import Fraction as F

import pymupdf


def functional(label, d):
    match = re.fullmatch(r"(f'?|I)\((-?\d+(?:/\d+)?)(?:, (-?\d+))?\)", label)
    if not match:
        raise ValueError(label)
    kind, x, y = match.groups()
    x = F(x) - 1
    if kind == "I" and y is not None and int(y) - 1 > x:
        return [F((int(y) - 1) ** k - x**k, k) for k in range(1, d + 2)]
    if kind == "f" and y is None:
        return [F(x**k) for k in range(d + 1)]
    if kind == "f'" and y is None:
        return [F(0)] + [F(k * x ** (k - 1)) for k in range(1, d + 1)]
    raise ValueError(label)


def solve(d, facts, target):
    m = [functional(k, d) + [F(v)] for k, v in facts]
    t = functional(target, d)
    pivots = []
    for j in range(d + 1):
        r = len(pivots)
        i = next((i for i in range(r, len(m)) if m[i][j]), None)
        if i is None:
            continue
        m[r], m[i] = m[i], m[r]
        m[r] = [v / m[r][j] for v in m[r]]
        for i, row in enumerate(m):
            if i != r and row[j]:
                m[i] = [a - row[j] * b for a, b in zip(row, m[r], strict=True)]
        pivots.append(j)
    if any(row[-1] for row in m[len(pivots) :]):
        return {"state": "conflict"}

    def example(free):
        c = [F(int(i == free)) for i in range(d + 1)]
        for j, row in zip(pivots, m[: len(pivots)], strict=True):
            c[j] = row[-1] - (row[free] if free is not None else 0)
        return {
            "shifted": list(map(str, c)),
            "target": str(sum(a * b for a, b in zip(c, t, strict=True))),
        }

    base = example(None)
    result = {"rank": len(pivots), "base": base, "state": "unique"}
    for j in set(range(d + 1)) - set(pivots):
        other = example(j)
        result["other"] = other
        if other["target"] != base["target"]:
            result["state"] = "ambiguous"
            break
    return result


def challenge(pdf):
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        if len(doc) != 1:
            raise ValueError("Page count")
        p = doc[0]
        if (
            p.get_images()
            or p.get_drawings()
            or p.first_annot
            or any(
                span["type"] != 0
                or span["opacity"] != 1
                or any(span["color"])
                or not p.rect.contains(span["bbox"])
                for span in p.get_texttrace()
            )
        ):
            raise ValueError("Unsupported student page")
        lines = p.get_text().strip().splitlines()
    if (
        len(lines) < 9
        or lines[0] != "Methods   /   Investigation"
        or lines[2] != "I(a, b) denotes the definite integral of f(x) from a to b."
    ):
        raise ValueError("Unsupported problem")
    degree = re.fullmatch(
        r"Let f be a real polynomial of degree at most ([234])\.", lines[1]
    )
    if (
        not degree
        or lines[-4]
        != "(a) Give two different possible polynomials. Show your checks. [3]"
    ):
        raise ValueError("Unsupported premise")
    d = int(degree[1])

    def fact(line):
        key, value = line.split(" = ")
        return key, F(value)

    facts = list(map(fact, lines[3:-4]))
    b = re.fullmatch(
        r"\(b\) Determine (.+) and prove that its value is unique\. \[3\]", lines[-3]
    )
    extra = re.fullmatch(r"Now suppose also that (.+)\.", lines[-2])
    c = re.fullmatch(
        r"\(c\) Find (.+)\. Explain why the new fact matters\. \[3\]", lines[-1]
    )
    if not b or not extra or not c:
        raise ValueError("Unsupported task")
    first = solve(d, facts, b[1])
    before = solve(d, facts, c[1])
    after = solve(d, facts + [fact(extra[1])], c[1])
    drops = [solve(d, facts[:i] + facts[i + 1 :], b[1]) for i in range(len(facts))]
    if (
        first["state"] != "unique"
        or "other" not in first
        or before["state"] != "ambiguous"
        or after["state"] != "unique"
        or any(r["state"] != "ambiguous" for r in drops)
    ):
        raise ValueError("Underdetermined, inconsistent, redundant or trivial update")
    return {"initial": first, "prior": before, "updated": after, "deletions": drops}

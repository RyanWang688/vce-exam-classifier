"""Student and marking pages for finite inverse problems."""

from fractions import Fraction as F

import pymupdf

from .discovery import discover, draws
from .witness import read


def start(title):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)

    def put(x, y, line, size=11, bold=False):
        font = "hebo" if bold else "helv"
        if (
            x + pymupdf.get_text_length(line, fontname=font, fontsize=size) > 565
            or y > 805
        ):
            raise ValueError("Printed margin")
        page.insert_text((x, y), line, fontname=font, fontsize=size, color=(0,))

    put(44, 52, title, 18, True)
    return doc, page, put


def publish(n, k, replace, goal, seed, parts=4, visual=True):
    if parts not in (2, 3, 4) or goal not in ("S", "R", "P", None):
        raise ValueError("Unsupported investigation")
    s = draws(n, k, replace)
    q = discover(s, seed, goal, avoid_affine=True)
    i = q["world"]
    a, b = q["facts"]
    e, t, u = q["update"], q["target"], q["last"]

    def prob(f, j=i):
        return str(F(s.values[f][j], s.denominator))

    def ev(f):
        return f"Pr({s.labels[f]})"

    doc, page, put = start("Mathematical Methods   /   Probability")
    put(
        44,
        88,
        f"A bag contains {n} cards labelled 1, 2 or 3. Each label occurs at least once.",
    )
    put(
        44,
        107,
        f"Draw {k} cards at random, one at a time, {'with' if replace else 'without'} replacement. Each available card is equally likely.",
    )
    put(
        44,
        126,
        "Let S be the sum, P the product and R the largest minus the smallest label drawn.",
    )
    put(
        44,
        145,
        "Write (a, b, c) for the numbers of cards labelled 1, 2 and 3 respectively.",
    )
    if visual:
        put(
            44, 178, f"The disc selects the row for {ev(a)} and the column for {ev(b)}."
        )

        # A second cell must change the first answer even after the later evidence.
        choices = []
        for j in range(len(s.worlds)):
            if s.values[t][j] == s.values[t][i] or s.values[e][j] != s.values[e][i]:
                continue
            group = [
                h
                for h in range(len(s.worlds))
                if all(s.values[f][j] == s.values[f][h] for f in (a, b))
            ]
            if len({s.values[t][h] for h in group}) != 1:
                continue
            if (
                len({s.values[u][h] for h in group if s.values[e][h] == s.values[e][j]})
                != 1
            ):
                continue
            choices.append((len({s.values[u][h] for h in group}) > 1, j))
        if not choices:
            raise ValueError("No visual countermodel")
        _, other = max(choices)

        def axis(f):
            values = sorted(set(s.values[f]))
            if len(values) < 3:
                raise ValueError("Sparse axis")
            selected = {s.values[f][i], s.values[f][other]}
            while len(selected) < 3:
                selected.add(
                    max(values, key=lambda x: min(abs(x - y) for y in selected))
                )
            return [str(F(z, s.denominator)) for z in sorted(selected)]

        rows, cols = axis(a), axis(b)
        for h in range(4):
            page.draw_line(
                (191 + 96 * h, 220), (191 + 96 * h, 328), width=0.6, color=(0,)
            )
            page.draw_line(
                (191, 220 + 36 * h), (479, 220 + 36 * h), width=0.6, color=(0,)
            )
        for j, (r, c) in enumerate(zip(rows, cols, strict=True)):
            put(125, 242 + 36 * j, r)
            put(219 + 96 * j, 210, c)
        page.draw_circle(
            (239 + 96 * cols.index(prob(b)), 238 + 36 * rows.index(prob(a))),
            6,
            fill=(0,),
            color=(0,),
        )
    else:
        for j, f in enumerate((a, b)):
            put(64, 193 + 25 * j, f"{ev(f)} = {prob(f)}")
    prompts = []
    if parts >= 3:
        prompts.append(
            "List all possible triples (a, b, c). Prove that your list is complete."
        )
    prompts.append(f"Determine {ev(t)}. Show why the value is forced.")
    if parts == 4:
        prompts.append(
            f"Is {ev(u)} determined so far? Justify your answer with examples."
        )
    prompts.append(
        f"Suppose also that {ev(e)} = {prob(e)}. Find {ev(u)} and justify it."
    )
    for j, line in enumerate(prompts):
        put(44, 375 + 103 * j, f"({chr(97 + j)}) {line}   [3]")
    data = doc.tobytes(no_new_id=True)
    doc.close()
    evidence = read(data)
    if (
        evidence["answers"] != q["answer"]
        or evidence["initial"] != [s.worlds[j] for j in q["initial"]]
        or evidence["updated"] != s.worlds[i]
        or evidence["parts"] != parts
        or evidence["visual"] != visual
        or evidence["events"] != [s.labels[f] for f in (a, b, t, e, u)]
    ):
        raise ArithmeticError("Printed task disagrees")
    notes, _, put = start("Probability   /   Marking notes")
    lines = [
        f"Development investigation     /     {3 * parts} marks     /     Uncalibrated",
        f"Use the observations {ev(a)} = {prob(a)} and {ev(b)} = {prob(b)}.",
        f"Consider a from 1 to {n - 2} and b from 1 to {n}-a-1. Set c = {n}-a-b.",
        f"For each triple, count all {s.denominator} equally likely ordered draws of individual cards.",
        "Keep a triple exactly when both event counts divided by the total match the observations.",
        "The exhaustive list below also shows the two targets and the later observation.",
        f"Counts (a, b, c)      /      {ev(t)}      /      {ev(u)}      /      {ev(e)}",
    ]
    lines.extend(
        f"{s.worlds[j]}                  {prob(t, j)}                  {prob(u, j)}                  {prob(e, j)}"
        for j in q["initial"]
    )
    lines.append("Accept equivalent exact arguments. Each bracket awards one mark.")
    if parts >= 3:
        lines.append(
            "List   [1] finite bounds   [1] apply both tests   [1] all and only the triples above."
        )
    lines.append(
        f"Invariant   [1] model the event   [1] show agreement across all possibilities   [1] {prob(t)}."
    )
    if parts == 4:
        lines.append(
            "Uniqueness   [1] two feasible triples   [1] different event values   [1] therefore not unique."
        )
    lines.extend(
        [
            f"Update   [1] test {ev(e)} = {prob(e)}   [1] only {s.worlds[i]} remains   [1] {prob(u)}.",
            "Alternative counting method: group the ordered draws by label sequence.",
            "Multiply successive available label counts, then sum the products for the event.",
            "Do not infer a misconception solely from a correct or incorrect final number.",
        ]
    )
    if extension := evidence["extension"]:
        scale = extension["scale"]
        enlarged = tuple(scale * z for z in s.worlds[i])
        lines.extend(
            [
                f"Follow-up   /   Keep only the first two observations. Change the bag size to {n * scale}.",
                f"Is {ev(t)} still forced? Compare {enlarged} with {extension['counts']}.",
                f"Both fit, yet the respective probabilities are {prob(t)} and {extension['answer']}.",
            ]
        )
    for j, line in enumerate(lines):
        put(44, 94 + 31 * j, line, 10.5, j in (0, 6))
    teacher = notes.tobytes(no_new_id=True)
    notes.close()
    return data, teacher, evidence

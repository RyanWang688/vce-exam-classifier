"""Original student copies, reference calculations and counterexample pairs."""

from dataclasses import dataclass
from fractions import Fraction as Q
from pathlib import Path

from .scene import (
    MathematicalSceneGraph,
    Plane,
    Series,
    Table,
    render_plane,
    render_table,
)
from .scene_tasks import TASKS, ContextualModellingGraph, solve_student


@dataclass(frozen=True)
class Example:
    code: str
    task: str
    scene: MathematicalSceneGraph
    expected: object
    derivation: str
    objective: str
    alternate: MathematicalSceneGraph
    alternate_expected: object


def plane(key, points, shade=None, ends=(False, False), second=()):
    units = TASKS[key].units
    series = (Series("A", points, ends),)
    if second:
        series += (Series("B", second),)
    return Plane(tuple(range(9)), tuple(range(-6, 13, 2)), *units, series, shade)


def table(a, b, c, d):
    return Table(("A", "B"), ("YES", "NO"), ((a, b), (c, d)))


def chart(
    code,
    key,
    p,
    q,
    answer,
    changed,
    proof,
    objective,
    *,
    shade=None,
    alternate_shade=None,
    ends=(False, False),
    alternate_ends=None,
    second=(),
    alternate_second=(),
):
    return Example(
        code,
        key,
        plane(key, p, shade, ends, second),
        answer,
        proof,
        objective,
        plane(
            key,
            q,
            alternate_shade or shade,
            alternate_ends or ends,
            alternate_second or second,
        ),
        changed,
    )


def data(code, key, counts, other, answer, changed, proof, objective):
    return Example(
        code, key, table(*counts), answer, proof, objective, table(*other), changed
    )


FLOW = ((0, 2), (2, 6), (4, -2), (6, -4), (8, 2))
PUSH = ((0, 2), (2, 4), (4, 8), (6, -4), (8, 2))
SPEED = ((0, 2), (2, 8), (5, 6), (8, 10))
SLOW = ((0, 4), (2, 6), (5, 8), (8, 10))
DENSITY = ((0, 0), (2, 6), (8, 0))
LATE = ((0, 0), (6, 6), (8, 0))
OPEN = ((0, -4), (2, 2), (5, 8), (8, 4))
TRACK_A = ((0, 2), (4, 10), (8, 2))
TRACK_B = ((0, 4), (2, 4), (8, 4))
OTHER_WALK = ((0, 6), (2, 6), (8, 6))
COUNTS = (12, 8, 6, 14)
OTHER = (5, 15, 15, 5)

SLICE = (
    chart(
        "01",
        "balance",
        FLOW,
        PUSH,
        Q(4),
        Q(20),
        "8 + 4 - 6 - 2 = 4 litres.",
        "Compose signed segment areas and identify net gain.",
    ),
    chart(
        "02",
        "peak",
        FLOW,
        PUSH,
        (Q(7, 2),),
        (Q(16, 3),),
        "Rate zeros are 7/2 and 22/3. Compare accumulated volume at both zeros and the endpoints.",
        "Distinguish peak stock from peak flow.",
    ),
    chart(
        "03",
        "negative",
        FLOW,
        PUSH,
        Q(23, 6),
        Q(2),
        "Derivative changes sign from positive to negative at 7/2 and back at 22/3. Their difference is 23/6.",
        "Infer a function's behaviour from its derivative.",
    ),
    chart(
        "04",
        "slope",
        SPEED,
        SLOW,
        Q(3),
        Q(1),
        "(8 - 2)/(2 - 0) = 3 km/h.",
        "Convert a position graph to a signed rate.",
    ),
    chart(
        "05",
        "meeting",
        TRACK_A,
        TRACK_A,
        (Q(1), Q(7)),
        (Q(2), Q(6)),
        "A starts at 2, climbs with slope 2 and descends with slope -2. Solve A = 4 on both pieces.",
        "Work across breakpoints from two series.",
        second=TRACK_B,
        alternate_second=OTHER_WALK,
    ),
    chart(
        "06",
        "range",
        OPEN,
        OPEN,
        (-4, False, 8, True),
        (-4, True, 8, True),
        "The initial height -4 is approached but excluded. The interior vertex at height 8 is included.",
        "Read bound attainment from the visible endpoint marker.",
        ends=(True, False),
        alternate_ends=(False, False),
    ),
    chart(
        "07",
        "area",
        FLOW,
        FLOW,
        Q(11),
        Q(13),
        "In [2,6], the unsigned areas are 9/2, 1/2 and 6, totalling 11.",
        "Find geometric rather than signed area.",
        shade=(2, 6),
        alternate_shade=(0, 4),
    ),
    chart(
        "08",
        "density",
        DENSITY,
        LATE,
        Q(13, 16),
        Q(25, 48),
        "Full triangle area is 24. Remove the final triangle from t=5 to t=8, area 9/2, leaving 39/2.",
        "Normalise a relative density using the probability mass.",
        shade=(0, 5),
    ),
    chart(
        "09",
        "tail",
        DENSITY,
        LATE,
        Q(8, 11),
        Q(0),
        "Within [0,6], the area before t=2 is 6 and the area after t=2 is 16; divide the latter by 22.",
        "Intersect an event with a graph-defined conditioning interval.",
        shade=(0, 6),
    ),
    data(
        "10",
        "row",
        COUNTS,
        OTHER,
        Q(3, 5),
        Q(1, 4),
        "12/(12+8) = 3/5.",
        "Select the correct population for conditioning.",
    ),
    data(
        "11",
        "column",
        COUNTS,
        OTHER,
        Q(2, 3),
        Q(1, 4),
        "12/(12+6) = 2/3.",
        "Reverse the conditioning direction.",
    ),
    data(
        "12",
        "independence",
        COUNTS,
        (9, 11, 9, 11),
        False,
        True,
        "The source A pass rate 12/20 differs from the pooled rate 18/40.",
        "Distinguish a probabilistic relationship from raw counts.",
    ),
)


FOLLOW_UP = (
    data(
        "13",
        "cost",
        COUNTS,
        OTHER,
        Q(1, 4),
        Q(1, 2),
        "(3×18 - 2×22)/40 = 1/4 dollar per item.",
        "Translate empirical risk into a weighted economic outcome.",
    ),
    chart(
        "14",
        "first-half",
        FLOW,
        PUSH,
        Q(25, 2),
        Q(70, 3),
        "The first root is 7/2. Area 8 + 9/2 gives 25/2 litres.",
        "Use an internally determined stopping point in integration.",
    ),
    chart(
        "15",
        "point-count",
        FLOW,
        PUSH,
        3,
        4,
        "Read heights 2, 6, -2, -4, 2. Three observations are strictly positive.",
        "Distinguish recorded points from the connecting line.",
    ),
    chart(
        "16",
        "slope",
        ((0, 8), (2, 2), (8, 4)),
        SPEED,
        Q(-3),
        Q(3),
        "The position falls six kilometres in two hours.",
        "Interpret negative velocity in the chosen reference direction.",
    ),
    chart(
        "17",
        "range",
        ((0, -4), (2, -4), (5, 8), (8, 8)),
        OPEN,
        (-4, True, 8, True),
        (-4, False, 8, True),
        "Both extrema occur at points interior to horizontal pieces even with open endpoints.",
        "Use attainment along segments with endpoint constraints.",
        ends=(True, True),
    ),
    data(
        "18",
        "column",
        (21, 9, 7, 13),
        COUNTS,
        Q(3, 4),
        Q(2, 3),
        "Of 28 passes, 21 were from source A.",
        "Pool across unequal group sizes before reversing conditioning.",
    ),
    data(
        "19",
        "independence",
        (9, 11, 9, 11),
        COUNTS,
        True,
        False,
        "9/20 = 18/40.",
        "Identify an equal-conditional-rate case.",
    ),
    chart(
        "20",
        "negative",
        ((0, -2), (2, 2), (4, 6), (6, 2), (8, -2)),
        FLOW,
        Q(2),
        Q(23, 6),
        "The derivative is negative on the initial length-1 interval and the final length-1 interval.",
        "Accumulate disconnected parts of a sign partition.",
    ),
)


CONTEXT = {
    **dict.fromkeys(
        ("balance", "peak", "first-half"),
        ContextualModellingGraph(
            "Signed tank inflow minus outflow",
            "minutes",
            "litres/minute",
            "Linear interpolation between observations",
            "Use the observed interval; peak case assumes no run dry",
            "Integration gives volume change from the initial stock",
        ),
    ),
    **dict.fromkeys(
        ("slope", "meeting"),
        ContextualModellingGraph(
            "Position along a straight track relative to a common origin",
            "hours",
            "kilometres",
            "Straight graph pieces represent constant velocity",
            "Use the shared observed time domain",
            "Gradient is signed velocity; zero difference means equal position",
        ),
    ),
    **dict.fromkeys(
        ("density", "tail"),
        ContextualModellingGraph(
            "Relative waiting-time density",
            "minutes",
            "relative density",
            "The curve is proportional to density on its support",
            "Nonnegative curve, no mass outside support",
            "Area ratios estimate waiting-time probabilities",
        ),
    ),
    **dict.fromkeys(
        ("row", "column", "independence", "cost"),
        ContextualModellingGraph(
            "Trial counts by source and pass outcome",
            "recorded units",
            "empirical probability",
            "Uniform selection from the trial; empirical distribution",
            "Condition on the named trial population",
            "The answer applies to the trial; the cost question weights outcomes in dollars",
        ),
    ),
}


def draw(scene):
    return render_plane(scene) if isinstance(scene, Plane) else render_table(scene)


def readable(value):
    if isinstance(value, tuple):
        return "(" + ", ".join(map(readable, value)) + ")"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def export(folder, examples):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    student = ["# ORACLE II — student research examples"]
    teacher = ["# ORACLE II — teacher and verification notes"]
    for example in examples:
        task = TASKS[example.task]
        image = draw(example.scene)
        filename = f"example-{example.code}.png"
        (folder / filename).write_bytes(image)
        student += [
            f"## {example.code}",
            task.question,
            f"![Student figure]({filename})",
        ]
        steps = solve_student(task.question, image)
        teacher += [
            f"## {example.code}",
            f"Objective. {example.objective}",
            f"Result. {readable(steps[-1].value)}.",
            f"Reference calculation. {example.derivation}",
            f"Common error. {task.error}",
            f"Counterfactual result. {readable(example.alternate_expected)}.",
            "Award one mark per item below when the corresponding mathematical evidence is shown.",
            *[f"- {step.argument} Evidence: {readable(step.value)}." for step in steps],
        ]
        if context := CONTEXT.get(example.task):
            teacher.append(
                f"Context. {context.measured} ({context.input_unit}; {context.output_unit}). "
                f"{context.assumption}. {context.constraint}. {context.interpretation}."
            )
    for name, content in (("student", student), ("teacher", teacher)):
        (folder / f"{name}.md").write_text(
            "\n\n".join(content) + "\n", encoding="utf-8"
        )

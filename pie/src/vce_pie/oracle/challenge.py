"""Compare development cases against reviewed, coarse historical structure."""

import ast
from collections import Counter
from dataclasses import dataclass

from .modelling import compile_copy, solve_copy
from .modelling_examples import PROTOTYPES

DIMENSIONS = ("relationship", "operations", "context", "visual", "subpart_design")
REQUIRED = {"visual": 20, "modelling": 20, "data": 10, "synthesis": 10}


@dataclass(frozen=True)
class Profile:
    relationship: tuple[str, ...]
    operations: tuple[str, ...]
    context: tuple[str, ...]
    visual: tuple[str, ...]
    subpart_design: tuple[str, ...]


# Source-located research judgments in the P1 history. Broad shared curriculum
# mechanisms are screening evidence. These labels do not contain historical formulas.
HISTORICAL = {
    "S1": Profile(
        ("trigonometric", "intersection"),
        ("iteration", "root"),
        (),
        ("auxiliary curve",),
        ("selected response",),
    ),
    "S2": Profile(
        ("polynomial", "periodic"),
        ("rate", "peak", "parameters"),
        ("measured time series",),
        ("data and curve",),
        ("linked responses",),
    ),
    "S3": Profile(
        ("rational", "composition"),
        ("domain", "compose"),
        (),
        ("response axes",),
        ("linked responses",),
    ),
    "S4": Profile(
        ("polynomial", "inverse"),
        ("domain", "integral", "compose"),
        (),
        ("auxiliary curve",),
        ("linked responses",),
    ),
    "S5": Profile(
        ("trigonometric", "composition"),
        ("period", "peak", "integral"),
        ("motion",),
        ("geometry diagram",),
        ("linked responses",),
    ),
    "S6": Profile(
        ("composition",), ("compose",), (), ("required curve",), ("selected response",)
    ),
    "G01": Profile(
        ("trigonometric", "density"),
        ("integral", "mass"),
        (),
        ("auxiliary curve",),
        ("parallel responses",),
    ),
    "G02": Profile(
        ("logarithmic", "inverse"),
        ("domain", "zeros"),
        (),
        ("response axes",),
        ("linked responses",),
    ),
    "G03": Profile(
        ("trigonometric",),
        ("value", "zeros", "peak"),
        (),
        ("response axes",),
        ("parallel responses",),
    ),
    "G04": Profile(
        ("composition",), ("compose",), (), ("required curve",), ("selected response",)
    ),
    "G05": Profile(
        ("composition",),
        ("rate", "value"),
        (),
        ("required table",),
        ("selected response",),
    ),
    "G06": Profile(
        ("probability", "polynomial"),
        ("peak", "parameters"),
        (),
        ("required table",),
        ("selected response",),
    ),
    "G07": Profile(
        ("probability", "density"),
        ("probability", "integral", "parameters"),
        ("risk",),
        ("required table",),
        ("linked responses",),
    ),
    "G08": Profile(
        ("polynomial", "tangent"),
        ("rate", "integral", "zeros", "parameters"),
        (),
        ("auxiliary curve",),
        ("linked responses",),
    ),
    "G09": Profile(
        ("polynomial", "geometry"),
        ("integral", "rate", "zeros", "geometry"),
        (),
        ("curve and geometry",),
        ("linked responses",),
    ),
}

AUTHORED = (
    ("visual", ("polynomial",), ("flow",)),
    ("visual", ("polynomial", "intersection"), ("motion",)),
    ("modelling", ("trigonometric", "inverse"), ("periodic process",)),
    ("modelling", ("exponential", "inverse"), ("decay",)),
    ("modelling", ("polynomial",), ("cost",)),
    ("modelling", ("polynomial", "geometry"), ("spatial constraint",)),
    ("data", ("polynomial", "density"), ("waiting-time risk",)),
    ("data", ("probability",), ("risk",)),
    ("modelling", ("linear system",), ("mixture",)),
    ("visual", ("polynomial", "composition"), ("measured time series",)),
    ("modelling", ("polynomial", "inverse"), ("parameter estimation",)),
    ("visual", ("piecewise",), ("flow",)),
)


def authored_profiles():
    for case_number, (prototype, labels) in enumerate(
        zip(PROTOTYPES, AUTHORED, strict=True), 1
    ):
        group, relationship, context = labels
        ir = compile_copy(prototype.student())
        calls = tuple(
            sorted(
                {
                    n.func.id
                    for d in ir.declarations
                    for n in ast.walk(d.expression)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                }
            )
        )
        visual = (
            ("required curve",)
            if prototype.graph
            else ("required table",)
            if prototype.table
            else ()
        )
        graph = ir.graph
        scored = {i for i, d in enumerate(ir.declarations) if d.marks}
        inherited = set()
        for i, part in enumerate(graph.parts):
            if any(p in scored or p in inherited for p in part.uses):
                inherited.add(i)
        linked = bool(scored & inherited)
        yield (
            f"M{case_number:02}",
            group,
            Profile(
                relationship,
                calls,
                context,
                visual,
                ("linked responses",) if linked else ("parallel responses",),
            ),
        )


def compare(a, b):
    # No evidence is attributed if both records lack a dimension.
    available = {}
    for dimension in DIMENSIONS:
        left, right = (set(getattr(p, dimension)) for p in (a, b))
        if left or right:
            available[dimension] = len(left & right) / len(left | right)
    return available


def audit():
    staged = []
    groups = Counter()
    for code, group, profile in authored_profiles():
        groups[group] += 1
        options = [(src, compare(profile, p)) for src, p in HISTORICAL.items()]

        def similarity(row):
            return sum(row[1].values()) / len(row[1])

        source, dimensions = max(options, key=similarity)
        staged.append(
            {
                "id": code,
                "unique_development_group": group,
                "nearest_reviewed_abstract_profile": source,
                "dimension_matches": dimensions,
                "historical_exact_graph_and_topology": "UNKNOWN",
                "challenge_admission": "PENDING",
            }
        )
    return {
        "historical_reviewed_abstract_profiles": len(HISTORICAL),
        "coarse_comparisons": len(staged) * len(HISTORICAL),
        "independent_eval_cases": 0,
        "development_groups": dict(groups),
        "frozen_quotas": REQUIRED,
        "admitted": dict.fromkeys(REQUIRED, 0),
        "development_cases": staged,
    }


# Each alternate expression embodies an explicit error model in the same visible conditions.
MISCONCEPTIONS = {
    "M02": (
        "Find place",
        (
            ("Stop at the time instead of evaluating position", "meet"),
            (
                "Ignore the first robot's nonzero starting position",
                "value(TraceA, t, meet)-value(TraceA, t, 0)",
            ),
            ("Use the second starting position", "value(TraceB, t, 0)"),
            ("Subtract the positions at the meeting", "value(TraceA-TraceB, t, meet)"),
        ),
    ),
    "M07": (
        "Find chance",
        (
            (
                "Replace the full density with a triangle under its peak",
                "integral(TraceA,t,0,2)/(3*value(TraceA,t,3))",
            ),
            ("Use interval length instead of mass", "2/6"),
            ("Take the complement", "1-factor*integral(TraceA,t,0,2)"),
            ("Report the normalising constant itself", "factor"),
        ),
    ),
    "M08": (
        "Find risk",
        (
            (
                "Divide by the overall population",
                "cell(2,2)/(cell(1,1)+cell(1,2)+cell(2,1)+cell(2,2))",
            ),
            (
                "Condition on failure instead of workload",
                "cell(2,2)/(cell(1,2)+cell(2,2))",
            ),
            (
                "Find the complementary conditional outcome",
                "cell(2,1)/(cell(2,1)+cell(2,2))",
            ),
            ("Swap the workload groups", "cell(1,2)/(cell(1,1)+cell(1,2))"),
        ),
    ),
}


def options(code, student, figure):
    target, errors = MISCONCEPTIONS[code]
    target_index = next(
        i
        for i, line in enumerate(student.splitlines())
        if line.startswith(target + " = ")
    )
    # Later subparts are excluded so each choice has only the information offered so far.
    lines = student.splitlines()[: target_index + 1]
    correct = solve_copy("\n".join(lines), figure)[1][-1].value
    choices = []
    for diagnosis, wrong in errors:
        copy_with_error = "\n".join(
            [*lines[:-1], f"Find alternative = {wrong} [1 mark]"]
        )
        result = solve_copy(copy_with_error, figure)[1][-1].value
        choices.append((diagnosis, result))
    if len({correct, *(v for _, v in choices)}) != 5:
        raise ValueError(
            "An incorrect reasoning path collided with the right answer or another choice."
        )
    return correct, tuple(choices)

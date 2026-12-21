"""Exact inference from the printed question and a recovered student figure."""

from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import pairwise

from ..prometheus.model import Part, ReasoningGraph
from ..prometheus.solve import Inference
from .readback import read_plane, read_table
from .scene import InsufficientFigure, height, walk


@dataclass(frozen=True)
class ContextualModellingGraph:
    measured: str
    input_unit: str
    output_unit: str
    assumption: str
    constraint: str
    interpretation: str


@dataclass(frozen=True)
class Task:
    question: str
    operations: tuple[str, ...]
    explanation: tuple[str, ...]
    error: str
    units: tuple[str, str] | None = None

    @property
    def graph(self):
        return ReasoningGraph(
            tuple(
                Part(op, (i - 1,) if i else ()) for i, op in enumerate(self.operations)
            )
        )


FLOW = ("MIN", "L/MIN")
TASKS = {
    "balance": Task(
        "A records the net flow rate of a tank. From the first to the last recorded time, find the net change in water volume in litres.",
        ("segments", "signed areas", "sum"),
        (
            "Read the vertices in time order.",
            "Integrate each linear segment as a signed trapezium.",
            "Add the signed volumes and interpret the change.",
        ),
        "Treating outflow as a positive contribution.",
        FLOW,
    ),
    "peak": Task(
        "A records the net flow rate of a tank. Assuming it never runs dry, at what recorded-interval time is the tank volume greatest? Give the time in minutes.",
        ("critical times", "accumulated changes", "maximiser"),
        (
            "List the endpoints and the times the rate is zero.",
            "Compare cumulative signed volumes from the first time.",
            "Choose the time of the greatest cumulative volume.",
        ),
        "Choosing the greatest instantaneous rate.",
        FLOW,
    ),
    "negative": Task(
        "The curve A represents the derivative of a function. For how many units of the displayed interval is the original function decreasing?",
        ("zero partition", "negative widths", "sum"),
        (
            "Partition the displayed domain at the derivative zeros.",
            "Select intervals with negative derivative.",
            "Add their widths.",
        ),
        "Reading decreasing sections of the derivative instead of its sign.",
        ("X", "RATE"),
    ),
    "slope": Task(
        "A shows distance along a straight track from a reference point. Over the first plotted segment, find the signed velocity in kilometres per hour.",
        ("first segment", "gradient"),
        (
            "Read the first two marked coordinates.",
            "Divide the change in position by the change in time.",
        ),
        "Dividing position by elapsed time without subtracting initial position.",
        ("H", "KM"),
    ),
    "meeting": Task(
        "A and B show two walkers' positions along a track, measured from the same origin. Give all times in hours when their positions coincide.",
        ("difference curve", "intersection times"),
        (
            "Use every breakpoint from both trajectories and form their difference.",
            "Find all the zeros of the linear pieces.",
        ),
        "Compare only at marked times and miss crossings.",
        ("H", "KM"),
    ),
    "range": Task(
        "Find the range of A over its displayed domain. State whether each bound belongs to the range.",
        ("marked heights", "range with attainment"),
        (
            "Read the vertex heights and the endpoint symbols.",
            "State the bounds and whether the curve attains each of them.",
        ),
        "Including the height of an open boundary regardless of attainment elsewhere.",
        ("X", "LEVEL"),
    ),
    "area": Task(
        "Find the total geometric area shaded between A and the horizontal axis.",
        ("shaded partition", "absolute areas", "sum"),
        (
            "Read the two shaded limits and split at axis crossings.",
            "Find the unsigned area of each portion.",
            "Add the areas.",
        ),
        "Using signed area across the axis.",
        ("X", "LEVEL"),
    ),
    "density": Task(
        "A gives a nonnegative relative density proportional to the waiting-time probability density, with zero density outside the displayed interval. Find the probability that a wait falls in the shaded interval.",
        ("normalising mass", "shaded mass", "ratio"),
        (
            "Integrate the relative density over its support.",
            "Integrate between the visible shade limits.",
            "Divide the shaded mass by the total mass.",
        ),
        "Treating the unnormalised area as a probability.",
        ("MIN", "P"),
    ),
    "tail": Task(
        "A gives a nonnegative relative density for a waiting time, zero outside the displayed interval. Conditional on the wait being inside the shaded interval, find the chance it exceeds the first interior marked time.",
        ("conditioning interval", "tail mass", "conditional ratio"),
        (
            "Read the shade bounds and the first interior marked time.",
            "Intersect the upper tail with the shaded interval and integrate.",
            "Divide by the mass of the full conditioning interval.",
        ),
        "Using total support mass as denominator.",
        ("MIN", "P"),
    ),
    "row": Task(
        "A trial records product source A or B and whether each unit passed inspection (YES). Select one recorded unit uniformly. Given source A, find the probability of passing.",
        ("source margin", "ratio"),
        ("Find the total from source A.", "Divide its passing count by that total."),
        "Using the total number that passed as denominator.",
    ),
    "column": Task(
        "A trial records product source A or B and whether each unit passed inspection (YES). Select one recorded unit uniformly. Given that it passed, find the probability it came from source A.",
        ("pass margin", "ratio"),
        (
            "Find the total passing across both sources.",
            "Divide the source A passing count by that total.",
        ),
        "Using the total from source A as denominator.",
    ),
    "independence": Task(
        "A trial records product source A or B and whether each unit passed inspection (YES). For a uniform selection from the recorded units, are source A and passing independent? Justify with probabilities.",
        ("pass-rate comparison", "independence decision"),
        (
            "Compare the conditional passing rate for A with the overall passing rate.",
            "Conclude independence exactly when the two rates agree.",
        ),
        "Comparing raw passing counts.",
    ),
    "cost": Task(
        "An inspection trial records product source A or B and whether each unit passed (YES). Each pass earns $3 net and each failure costs $2 net. For a uniformly selected recorded unit, find the expected net amount in dollars.",
        ("outcome totals", "weighted return"),
        (
            "Sum the outcome counts across sources.",
            "Weight the two net amounts by their empirical probabilities.",
        ),
        "Using a positive contribution for a loss.",
    ),
    "first-half": Task(
        "A records the net flow rate of a tank. Find the signed change in litres from the first recorded time to the first later time at which the flow rate is zero.",
        ("critical times", "first zero", "signed area"),
        (
            "Find zero times by interpolation.",
            "Select the first zero after the initial time.",
            "Integrate only up to that zero.",
        ),
        "Integrating through the first period of outflow.",
        FLOW,
    ),
    "point-count": Task(
        "An experiment reports separate recorded points A. Count the recorded points with positive level. Use the marked points as observations and the line as a visual guide.",
        ("sampled heights", "positive count"),
        (
            "Read the ordinate of each marked observation.",
            "Count strictly positive ordinates.",
        ),
        "Counting an entire interpolated segment as multiple observations.",
        ("X", "LEVEL"),
    ),
}


def zeros(points):
    hits = set()
    for (a, p), (b, q) in pairwise(points):
        if p == q == 0:
            raise InsufficientFigure("A whole interval satisfies the level condition.")
        if p * q < 0 or p == 0 or q == 0:
            hits.add(Q(a) - Q(p) * Q(b - a) / Q(q - p))
    return tuple(sorted(hits))


def areas(points):
    return tuple(Q(b - a) * Q(p + q) / 2 for (a, p), (b, q) in pairwise(points))


def total(points, lo, hi):
    return sum(areas(walk(points, lo, hi)), Q(0)) if lo < hi else Q(0)


def pieces(points, lo, hi):
    edges = (lo, *(x for x in zeros(points) if lo < x < hi), hi)
    return tuple((a, b, total(points, a, b)) for a, b in pairwise(edges))


def curve_values(key, scene):
    by_mark = {row.mark: row for row in scene.series}
    if set(by_mark) != ({"A", "B"} if key == "meeting" else {"A"}):
        raise InsufficientFigure(
            "The question's named series do not match the visible legend."
        )
    a = by_mark["A"]
    p = a.points
    lo, hi = p[0][0], p[-1][0]
    if key == "balance":
        parts = areas(p)
        return p, parts, sum(parts, Q(0))
    if key in {"peak", "first-half"}:
        times = zeros(p)
        if key == "first-half":
            later = tuple(t for t in times if t > lo)
            if not later:
                raise InsufficientFigure(
                    "There is no later zero in the visible interval."
                )
            return times, later[0], total(p, lo, later[0])
        choices = tuple((t, total(p, lo, t)) for t in sorted({lo, *times, hi}))
        best = max(v for t, v in choices)
        return (
            tuple(t for t, _ in choices),
            choices,
            tuple(t for t, v in choices if v == best),
        )
    if key == "negative":
        signed = pieces(p, lo, hi)
        widths = tuple(b - a for a, b, area in signed if area < 0)
        return tuple((a, b) for a, b, _ in signed), widths, sum(widths, Q(0))
    if key == "slope":
        (x, y), (u, v) = p[:2]
        return p[:2], Q(v - y, u - x)
    if key == "meeting":
        b = by_mark["B"]
        lo, hi = max(lo, b.points[0][0]), min(hi, b.points[-1][0])
        if lo >= hi:
            raise InsufficientFigure("The trajectories have no shared interval.")
        knots = sorted({x for x, _ in (*p, *b.points) if lo <= x <= hi})
        diff = tuple((x, height(p, x) - height(b.points, x)) for x in knots)
        excluded = {
            s.points[i][0]
            for s in (a, b)
            for i, is_open in zip((0, -1), s.open_ends)
            if is_open
        }
        return diff, tuple(x for x in zeros(diff) if x not in excluded)
    if key == "point-count":
        return tuple(y for _, y in p), sum(y > 0 for _, y in p)
    if key == "range":
        ys = tuple(y for _, y in p)
        interior = set(ys[1:-1])
        interior.update(y for y, v in pairwise(ys) if y == v)
        interior.update(
            y for y, opened in zip((ys[0], ys[-1]), a.open_ends) if not opened
        )
        low, high = min(ys), max(ys)
        return ys, (low, low in interior, high, high in interior)
    if scene.shade is None:
        raise InsufficientFigure("The question requires visibly shaded bounds.")
    first, last = scene.shade
    if key == "area":
        partitions = pieces(p, first, last)
        unsigned = tuple(abs(amount) for _, _, amount in partitions)
        return tuple((a, b) for a, b, _ in partitions), unsigned, sum(unsigned, Q(0))
    if any(y < 0 for _, y in p):
        raise InsufficientFigure("A relative density must be nonnegative.")
    shaded = total(p, first, last)
    norm = total(p, lo, hi)
    if norm <= 0 or shaded <= 0:
        raise InsufficientFigure("The density or conditioning mass is zero.")
    if key == "density":
        return norm, shaded, shaded / norm
    if len(p) < 3:
        raise InsufficientFigure("The first interior observation is absent.")
    wanted = total(p, max(first, p[1][0]), last)
    return (first, last, p[1][0]), wanted, wanted / shaded


def table_values(key, table):
    if set(table.row_labels) != {"A", "B"} or set(table.column_labels) != {"YES", "NO"}:
        raise InsufficientFigure("The table headers differ from the named events.")
    selected = table.cells[table.row_labels.index("A")]
    passed = table.column_labels.index("YES")
    group = sum(selected)
    successes = sum(row[passed] for row in table.cells)
    count = sum(map(sum, table.cells))
    if (
        not count
        or (key in {"row", "independence"} and not group)
        or (key == "column" and not successes)
    ):
        raise InsufficientFigure("A conditioning population is empty.")
    both = selected[passed]
    if key == "row":
        return group, Q(both, group)
    if key == "column":
        return successes, Q(both, successes)
    if key == "cost":
        return (successes, count - successes), Q(
            3 * successes - 2 * (count - successes), count
        )
    rates = Q(both, group), Q(successes, count)
    return rates, rates[0] == rates[1]


def solve_student(question, image):
    """Infer quantities without a construction, expected result or private context."""
    for key, task in TASKS.items():
        if question == task.question:
            break
    else:
        raise InsufficientFigure(
            "The printed task is outside this prototype's prose grammar."
        )
    if task.units is None:
        values = table_values(key, read_table(image))
    else:
        scene = read_plane(image)
        if (scene.x_unit, scene.y_unit) != task.units:
            raise InsufficientFigure(
                "The printed axis labels conflict with the question."
            )
        values = curve_values(key, scene)
    return tuple(
        Inference(
            part.operation,
            part.uses,
            value,
            why,
            "Student PNG and exact rational inference",
        )
        for part, value, why in zip(
            task.graph.parts, values, task.explanation, strict=True
        )
    )

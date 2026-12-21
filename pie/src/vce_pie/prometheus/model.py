"""Neutral mathematical objects and a dependency graph for visible operations."""

from dataclasses import dataclass


class OutsideScope(ValueError):
    """Unsupported or ambiguous mathematical request."""


DEPENDENCIES = {
    "compose": (),
    "logarithm": (),
    "trigonometry": (),
    "piecewise": (),
    "exponential": (),
    "density": (),
    "domain": (),
    "roots": ("domain",),
    "sign": ("roots",),
    "derivative": (),
    "tangent": ("derivative", "domain"),
    "stationary": ("derivative", "domain"),
    "extrema": ("stationary",),
    "range": ("extrema",),
    "parameter": ("range",),
    "integral": ("domain",),
    "partition": ("sign",),
    "area": ("partition", "integral"),
    "balance": ("integral",),
    "weights": (),
    "probability": ("weights",),
    "conditional": ("probability",),
    "variance": ("weights",),
    "conditional-variance": ("conditional",),
    "threshold": ("weights",),
}
PROBABILITY = frozenset({"density", "weights", "probability", "conditional", "variance", "conditional-variance", "threshold"})


@dataclass(frozen=True)
class Request:
    goals: tuple[str, ...]
    seed: int
    min_steps: int = 1
    alternatives: int = 0


@dataclass(frozen=True)
class Part:
    operation: str
    uses: tuple[int, ...]


@dataclass(frozen=True)
class ReasoningGraph:
    parts: tuple[Part, ...]

    @property
    def depth(self):
        lengths = []
        for part in self.parts:
            lengths.append(1 + max((lengths[i] for i in part.uses), default=0))
        return max(lengths, default=0)

    @property
    def operations(self):
        return tuple(part.operation for part in self.parts)


@dataclass(frozen=True)
class Rule:
    expression: object
    bounds: tuple[object, object]


@dataclass(frozen=True)
class Trial:
    count: int
    chance: object
    event: int
    given: int


@dataclass(frozen=True)
class Density:
    upper: object
    event: object
    given: object


@dataclass(frozen=True)
class Model:
    outer: Rule | None = None
    inner: Rule | None = None
    trial: Trial | None = None
    tangent_at: object | None = None
    density: Density | None = None
    logarithmic: bool = False
    form: str = "polynomial"
    right_branch: Rule | None = None


@dataclass(frozen=True)
class Problem:
    model: Model
    graph: ReasoningGraph


def requirements(operation, composed, logarithmic=False, continuous=False):
    deps = DEPENDENCIES[operation]
    if logarithmic and operation == "domain":
        return ("logarithm",)
    if logarithmic and operation == "derivative":
        return ("domain",)
    if continuous and operation in {"probability", "variance"}:
        return ("density",)
    if composed and operation == "derivative":
        return ("compose",)
    if composed and operation in {"roots", "integral"}:
        return (*deps, "compose")
    return deps


def validate_graph(graph, composed, probability, logarithmic=False, continuous=False):
    seen = {}
    for i, part in enumerate(graph.parts):
        if part.operation in seen or part.operation not in DEPENDENCIES:
            raise OutsideScope("Unsupported or repeated operation.")
        if (part.operation in PROBABILITY) != probability or (part.operation == "compose" and not composed):
            raise OutsideScope("Task and displayed model are incompatible.")
        expected = requirements(part.operation, composed, logarithmic, continuous)
        if any(dep not in seen for dep in expected):
            raise OutsideScope("A required earlier step is missing.")
        if part.uses != tuple(sorted(seen[dep] for dep in expected)):
            raise OutsideScope("The text cites the wrong prior parts.")
        seen[part.operation] = i

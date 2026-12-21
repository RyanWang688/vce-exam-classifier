"""Provisional demand estimates based on observed mathematical work."""

from dataclasses import dataclass

from .student_solver import ReasoningStep, StudentSolution


@dataclass(frozen=True)
class SolutionNode:
    id: str
    evidence: ReasoningStep
    requires: tuple[str, ...]


@dataclass(frozen=True)
class SolutionGraph:
    nodes: tuple[SolutionNode, ...]

    @classmethod
    def from_solution(cls, solution):
        nodes = []
        for step in solution.steps:
            # These dependencies describe the verified path. A different valid path
            # may satisfy the same rubric criterion with different evidence.
            prior = (nodes[-1].id,) if nodes else ()
            nodes.append(SolutionNode(step.operation, step, prior))
        return cls(tuple(nodes))


@dataclass(frozen=True)
class CognitiveDemand:
    level: int
    procedural: int
    conceptual: int
    reasoning_depth: int
    representation: int
    prerequisite_burden: int
    knowledge_combination: int
    strategy_choice: int
    abstraction: int
    nonstandard_structure: int
    modelling: int
    estimated_minutes: tuple[int, int]
    uncertainty: str = "PROVISIONAL; task analysis only, no teacher or student calibration"


class CognitiveDemandEvaluator:
    def evaluate(self, solution: StudentSolution) -> CognitiveDemand:
        graph = SolutionGraph.from_solution(solution)
        c = solution.evidence.conditions
        operations = {node.id for node in graph.nodes}
        depth = len(graph.nodes)
        has_domain_choice = c.domain.startswith("[") and bool(operations & {
            "restrict", "partition", "endpoints", "stationary",
        })
        has_event_model = "distribution" in operations
        has_representations = bool(operations & {
            "transform", "symmetric-samples", "tangent-intercept", "symmetry",
        })
        abstract = bool(operations & {"initial-condition", "discriminant-boundary"}) or c.task == "binomial-conditional"
        strategy = int(has_domain_choice) + int(bool(operations & {"partition", "sign-intervals", "eliminate"}))
        modelling = int(bool(c.units)) + int(has_event_model)
        representation = 1 + int(has_representations) + int(bool(c.units))
        cross_skill = 1 + int(depth >= 2) + int(has_domain_choice or has_representations or abstract)
        prerequisites = cross_skill + int(has_event_model or modelling > 0)
        procedural = min(10, 1 + depth + int(has_event_model) + int("antiderivative" in operations))
        conceptual = min(10, 1 + strategy + int(abstract) * 2 + representation - 1 + modelling)
        nonstandard = int(c.task in {"parameter", "central-difference", "binomial-conditional",
                                     "tangent-parts", "area"})
        level = min(10, max(1, depth + strategy + int(abstract) + nonstandard + modelling))
        return CognitiveDemand(
            level, procedural, conceptual, depth, representation, prerequisites, cross_skill,
            strategy, int(abstract), nonstandard, modelling,
            (max(1, depth-1), depth+2+strategy+nonstandard),
        )


# Each progression preserves a broad learning outcome and adds a mathematical decision.
# These task anchors are proposed for paired teacher ranking.
PROGRESSIONS = (
    ("Locate and interpret zeros", ("factor", "roots", "intersection", "positive", "parameter")),
    ("Translate function representations", ("evaluate", "axis", "translate", "compose", "inverse", "range")),
    ("Use and interpret instantaneous change", ("derivative", "rate", "tangent", "central-difference", "tangent-parts")),
    ("Control accumulation and sign", ("integral", "average", "area")),
    ("Interpret a binomial event", ("binomial-point", "binomial-tail", "binomial-window", "binomial-conditional")),
    ("Relate derivative evidence to function behaviour", ("rate", "tangent", "stationary", "maximum", "initial")),
)

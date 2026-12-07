"""Constraint-based assembly for a technology-free Methods research paper."""

from collections import Counter
from dataclasses import dataclass
from itertools import combinations, product

from .cognitive import CognitiveDemand, CognitiveDemandEvaluator
from .construction import ConstructionIR, research_cohort
from .curriculum import research_graph
from .marking import RUBRICS
from .quality import Review, review_student_copy

AREAS = ("F", "A", "C", "P")
AREA_NAMES = {"F": "Functions and graphs", "A": "Algebra", "C": "Calculus", "P": "Probability and statistics"}


@dataclass(frozen=True)
class ExaminationBlueprint:
    area_marks: tuple[int, int, int, int] = (6, 8, 17, 9)
    writing_minutes: int = 60
    reading_minutes: int = 15
    minimum_extended: int = 1
    minimum_levels: int = 3
    technology: str = "technology-free"

    def __post_init__(self):
        if len(self.area_marks) != len(AREAS) or any(m < 1 for m in self.area_marks):
            raise ValueError("Four positive mark quotas are required.")
        if self.writing_minutes < 1 or self.reading_minutes < 0:
            raise ValueError("Invalid examination times.")
        if self.minimum_extended < 1 or self.minimum_levels < 1 or self.technology != "technology-free":
            raise ValueError("Unsupported research examination policy.")

    @property
    def total(self):
        return sum(self.area_marks)


@dataclass(frozen=True)
class ExamQuestion:
    question: ConstructionIR
    review: Review
    demand: CognitiveDemand
    area: str
    criteria: tuple[str, ...]
    structure: str

    @property
    def marks(self):
        return len(self.criteria)

    @property
    def extended(self):
        return self.question.family.task == "tangent-parts"


@dataclass(frozen=True)
class ResearchExamination:
    blueprint: ExaminationBlueprint
    items: tuple[ExamQuestion, ...]
    checks: tuple[tuple[str, bool], ...]
    planned_minutes: tuple[int, ...]
    status: str = "BLOCKED"


def structure_family(task: str) -> str:
    """Conservatively group variants with the same core mathematical demand."""
    aliases = {
        "binomial-tail": "binomial-event-mass",
        "binomial-point": "binomial-event-mass",
        "binomial-window": "binomial-event-mass",
        "tangent-parts": "tangent",
        "unit-rate": "rate",
        "maximum": "closed-range",
        "range": "closed-range",
    }
    return aliases.get(task, task)


def exercise_criteria(review):
    from .student_solver import StudentSolution

    solution: StudentSolution = review.solution
    task = solution.evidence.conditions.task
    if task in RUBRICS:
        statements = {
            "method": "Show a valid differentiation method.",
            "derivative": "Give the correct derivative.",
            "antiderivative": "Find a valid antiderivative.",
            "partition": "Split at all interior zeros.",
            "area": "Add the magnitudes to obtain the geometric area.",
            "slope": "Give the correct gradient.",
            "intercept": "Compute the intercept from the point and gradient. Follow-through applies.",
            "model": "Identify the binomial parameters from the model.",
            "counts": "Include every count that meets the event.",
            "probability": "Give the correct exact probability.",
        }
        return tuple(f"{row.category} · {statements[row.id]}" for row in RUBRICS[task].criteria)
    steps = solution.steps
    method = steps[:-1] if len(steps) >= 2 else ()
    return (*(f"M · {s.explanation}" for s in method), "A · Give the complete correct result.")


def _checked_candidates():
    graph = research_graph()
    evaluator = CognitiveDemandEvaluator()
    used = set()
    for question in research_cohort():
        family = question.family
        if family.id in used:
            continue
        review = review_student_copy(question, question.student_text)
        if review.state != "MATH_VERIFIED":
            continue
        used.add(family.id)
        area = graph.skills[family.objective].source.split(".")[1]
        yield ExamQuestion(question, review, evaluator.evaluate(review.solution), area,
                           exercise_criteria(review), structure_family(family.task))


def time_allocation(items, allowance):
    minutes = [q.demand.estimated_minutes[0] for q in items]
    remaining = allowance - sum(minutes)
    if remaining < 0:
        return ()
    if allowance > sum(q.demand.estimated_minutes[1] for q in items):
        return ()
    total_marks = sum(item.marks for item in items)
    for _ in range(remaining):
        slots = (i for i, q in enumerate(items) if minutes[i] < q.demand.estimated_minutes[1])
        most_under_budget = max(slots, key=lambda i: allowance*items[i].marks-total_marks*minutes[i])
        minutes[most_under_budget] += 1
    return tuple(minutes)


def examination_checks(blueprint, items):
    actual = Counter()
    for item in items:
        actual[item.area] += item.marks
    return (
        ("marks by curriculum area", tuple(actual[a] for a in AREAS) == blueprint.area_marks),
        ("total marks", sum(actual.values()) == blueprint.total),
        ("technology policy", blueprint.technology == "technology-free"),
        ("distinct mathematical structures", len({q.structure for q in items}) == len(items)),
        ("distinct frozen student copies", len({q.question.digest for q in items}) == len(items)),
        ("minimum extended responses", sum(q.extended for q in items) >= blueprint.minimum_extended),
        ("minimum provisional difficulty levels", len({q.demand.level for q in items}) >= blueprint.minimum_levels),
        ("writing time allocated within estimated bands", bool(time_allocation(items, blueprint.writing_minutes))),
        ("local controlled student-copy verification", all(q.review.state == "MATH_VERIFIED" for q in items)),
    )


def assemble(blueprint: ExaminationBlueprint = ExaminationBlueprint()) -> ResearchExamination:
    candidates = tuple(_checked_candidates())
    groups = []
    for area, quota in zip(AREAS, blueprint.area_marks):
        pool = [item for item in candidates if item.area == area]
        options = []
        for size in range(1, min(quota, len(pool)) + 1):
            options.extend(
                option for option in combinations(pool, size)
                if sum(q.marks for q in option) == quota
                and len({q.structure for q in option}) == len(option)
            )
        if not options:
            raise ValueError(f"BLOCKED: no {area} combination reaches {quota} marks.")
        groups.append(options)
    for selection in product(*groups):
        items = tuple(item for group in selection for item in group)
        checks = examination_checks(blueprint, items)
        if all(passed for _, passed in checks):
            return ResearchExamination(blueprint, items, checks, time_allocation(items, blueprint.writing_minutes))
    raise ValueError("BLOCKED: no verified combination satisfies the complete blueprint.")

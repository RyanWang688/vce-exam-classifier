"""Layers of a research question before the independent PDF verification boundary."""

from dataclasses import dataclass

from ..prometheus.model import Part, ReasoningGraph
from .examiner_visual import Plot


@dataclass(frozen=True)
class Intent:
    category: str
    content: tuple[str, ...]
    cognitive_demand: str
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class Condition:
    statement: str
    evidence: str


@dataclass(frozen=True)
class MathematicalModel:
    conditions: tuple[Condition, ...]
    figure: Plot | None = None


@dataclass(frozen=True)
class Prompt:
    text: str
    marks: int
    target: str
    uses: tuple[int, ...] = ()


@dataclass(frozen=True)
class Mark:
    answer: object
    working: str
    scheme: tuple[str, ...]
    alternative: str
    misconception: str


@dataclass(frozen=True)
class Assessment:
    parts: tuple[Prompt, ...]
    teacher: tuple[Mark, ...]
    options: tuple[str, ...] = ()
    key: str | None = None

    @property
    def graph(self):
        return ReasoningGraph(tuple(Part(p.target, p.uses) for p in self.parts))


@dataclass(frozen=True)
class Question:
    intent: Intent
    context: str
    model: MathematicalModel
    assessment: Assessment

    @property
    def marks(self):
        return sum(p.marks for p in self.assessment.parts)


@dataclass(frozen=True)
class Edition:
    name: str
    reading_minutes: int
    writing_minutes: int
    instructions: tuple[str, ...]
    sections: tuple[tuple[str, tuple[Question, ...]], ...]

    @property
    def marks(self):
        return sum(q.marks for _, section in self.sections for q in section)

    def items(self):
        return tuple(q for _, section in self.sections for q in section)


def validate_design(question):
    if not question.assessment.parts or len(question.assessment.parts) != len(
        question.assessment.teacher
    ):
        raise ValueError("Each prompt needs an independent teacher reference.")
    for i, (part, key) in enumerate(
        zip(question.assessment.parts, question.assessment.teacher, strict=True)
    ):
        if (
            part.marks <= 0
            or len(key.scheme) != part.marks
            or not key.alternative
            or not key.misconception
            or not all(0 <= p < i for p in part.uses)
        ):
            raise ValueError("Invalid marks, alternatives or part dependency.")
    if question.assessment.options and (
        len(question.assessment.options) != 5
        or question.assessment.key not in tuple("ABCDE")
        or question.marks != 1
    ):
        raise ValueError("A single-mark choice needs five alternatives and one key.")
    if any(not c.statement or not c.evidence for c in question.model.conditions):
        raise ValueError("A mathematical condition has no visible evidence.")

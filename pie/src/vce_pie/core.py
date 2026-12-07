"""Versioned curriculum graph and subject-independent teaching intent."""

import json
from dataclasses import dataclass
from importlib.resources import files


@dataclass(frozen=True)
class Skill:
    id: str
    unit: int
    area: str
    topic: str
    subtopic: str
    micro_skill: str
    prerequisites: tuple[str, ...]
    objective: str
    operation: str
    misconception: str
    assessment_form: str
    cognitive_demand: str
    technology_policy: str
    source_section: str


@dataclass(frozen=True)
class Curriculum:
    contract_version: str
    subject: str
    version: str
    source: str
    skills: tuple[Skill, ...]

    def __post_init__(self):
        skills = {skill.id: skill for skill in self.skills}
        if len(skills) != len(self.skills):
            raise ValueError("Duplicate skill IDs")
        if any(set(skill.prerequisites) - skills.keys() for skill in self.skills):
            raise ValueError("Unknown prerequisite")
        for skill_id in skills:
            self.learning_path(skill_id)

    def skill(self, skill_id: str) -> Skill:
        for skill in self.skills:
            if skill.id == skill_id:
                return skill
        raise ValueError(f"Unknown skill: {skill_id}")

    def learning_path(self, skill_id: str) -> tuple[str, ...]:
        ordered = {}
        active = set()

        def visit(current):
            if current in active:
                raise ValueError("Cyclic prerequisite")
            if current in ordered:
                return
            active.add(current)
            for parent in self.skill(current).prerequisites:
                visit(parent)
            active.remove(current)
            ordered[current] = None

        visit(skill_id)
        return tuple(ordered)


def methods() -> Curriculum:
    content = json.loads(files("vce_pie").joinpath("methods.json").read_text(encoding="utf-8"))
    skills = tuple(
        Skill(**(row | {"prerequisites": tuple(row["prerequisites"])}))
        for row in content.pop("skills")
    )
    return Curriculum(skills=skills, **content)


@dataclass(frozen=True)
class Difficulty:
    level: int
    procedural: int
    conceptual: int
    representation: int
    reasoning_steps: int
    rationale: str
    calibration: str = "PROVISIONAL"

    def __post_init__(self):
        if any(not 1 <= score <= 10 for score in (
            self.level, self.procedural, self.conceptual, self.representation
        )):
            raise ValueError("Difficulty scores must be between 1 and 10")
        if self.reasoning_steps < 1 or not self.rationale.strip():
            raise ValueError("A difficulty estimate needs steps and a rationale")


@dataclass(frozen=True)
class MarkStep:
    instruction: str
    marks: int = 1

    def __post_init__(self):
        if self.marks < 1 or not self.instruction.strip():
            raise ValueError("A marking step needs a criterion and positive marks")


@dataclass(frozen=True)
class PedagogicalIR:
    contract_version: str
    subject: str
    curriculum_version: str
    target_skill: str
    prerequisite_skills: tuple[str, ...]
    objective: str
    misconception: str
    assessment_intent: str
    technology_policy: str
    difficulty: Difficulty
    rubric: tuple[MarkStep, ...]
    source_url: str
    source_section: str
    secondary_skills: tuple[str, ...] = ()
    alternative_methods: tuple[str, ...] = ()

    @property
    def marks(self) -> int:
        return sum(step.marks for step in self.rubric)

    @classmethod
    def create(cls, curriculum, target, difficulty, rubric, assessment_intent, **details):
        skill = curriculum.skill(target)
        for secondary in details.get("secondary_skills", ()):
            curriculum.skill(secondary)
        if not rubric or not assessment_intent.strip():
            raise ValueError("Assessment intent and marking rubric are required")
        return cls(
            curriculum.contract_version, curriculum.subject, curriculum.version, target,
            curriculum.learning_path(target)[:-1], skill.objective, skill.misconception,
            assessment_intent, skill.technology_policy, difficulty, tuple(rubric),
            curriculum.source, skill.source_section, **details,
        )

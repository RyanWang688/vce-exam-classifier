"""Source locators and the Methods research graph. Legacy methods() is unchanged."""

from dataclasses import dataclass
from importlib.resources import files
import json


@dataclass(frozen=True)
class LearningSkill:
    id: str
    objective: str
    source: str
    prerequisites: tuple[str, ...]
    operation: str
    misconception: str
    assessment: str = "short or extended response"
    technology: str = "technology-free research practice"


@dataclass(frozen=True)
class LearningGraph:
    skills: dict[str, LearningSkill]
    relationships: tuple[tuple[str, str, str], ...]
    source_index: dict

    def requirements(self, skill_id: str) -> tuple[str, ...]:
        ordered = {}

        def visit(current, active):
            if current in active:
                raise ValueError(f"Prerequisite cycle at {current}")
            if current in ordered:
                return
            for parent in self.skills[current].prerequisites:
                visit(parent, active | {current})
            ordered[current] = None

        visit(skill_id, set())
        return tuple(ordered)[:-1]


def research_graph() -> LearningGraph:
    directory = files("vce_pie")
    index = json.loads(directory.joinpath("study-index.json").read_text(encoding="utf-8"))
    catalog = directory.joinpath("research-skills.txt").read_text(encoding="utf-8")
    skills = {}
    links = []
    for line in catalog.splitlines():
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            source, relation, target = line[1:].split("|")
            links.append((source, relation, target))
            continue
        key, objective, ref, parents, operation, misconception = line.split("|")
        group, number = ref.rsplit(".", 1)
        if key in skills or not 1 <= int(number) <= len(index["groups"][group]):
            raise ValueError(f"Invalid or duplicate skill {key}: {ref}")
        prerequisites = tuple(parents.split()) if parents else ()
        skills[key] = LearningSkill(key, objective, ref, prerequisites, operation, misconception)
        links.extend((parent, "prerequisite", key) for parent in prerequisites)
    if len(set(links)) != len(links):
        raise ValueError("Duplicate curriculum relationship")
    if any(a not in skills or b not in skills or a == b for a, _, b in links):
        raise ValueError("Invalid curriculum relationship")
    graph = LearningGraph(skills, tuple(links), index)
    for key in skills:
        graph.requirements(key)
    return graph

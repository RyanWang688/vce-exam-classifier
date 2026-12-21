"""Typed contract for review and research. The solver receives only its native student request."""

from typing import Literal

from engines import LOCK, digest
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class MathematicalExpression(Record):
    op: Literal[
        "integer",
        "symbol",
        "parameter",
        "pi",
        "e",
        "i",
        "infinity",
        "add",
        "mul",
        "div",
        "pow",
        "root",
        "sin",
        "cos",
        "exp",
        "log",
        "piecewise",
        "case",
        "lt",
        "le",
        "eq",
        "set",
        "union",
        "vector",
        "interval",
        "distribution",
        "differentiate",
        "integrate",
        "function",
    ]
    value: int | str | None = None
    args: list["MathematicalExpression"] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def arity(self):
        import re

        n = len(self.args)
        if self.op == "integer":
            if type(self.value) != int or n:
                raise ValueError("integer")
        elif self.op in ("symbol", "parameter", "function", "distribution"):
            if not isinstance(self.value, str) or not re.fullmatch(
                "[A-Za-z][A-Za-z0-9_]{0,30}", self.value
            ):
                raise ValueError("identifier")
            if (self.op in ("symbol", "parameter")) != (n == 0):
                raise ValueError("argument list")
        elif self.op == "interval":
            if n != 2 or self.value not in ("[]", "[)", "(]", "()"):
                raise ValueError("endpoints")
        elif self.value is not None:
            raise ValueError("unexpected literal")
        elif self.op == "piecewise":
            if not n or any(t.op != "case" for t in self.args):
                raise ValueError("branches")
        elif self.op in ("set", "union", "vector"):
            pass
        else:
            expected = (
                0
                if self.op in ("pi", "e", "i", "infinity")
                else 1
                if self.op in ("cos", "sin", "exp", "log")
                else 4
                if self.op == "integrate"
                else 2
            )
            if n != expected:
                raise ValueError("arity")
            if (
                self.op == "div"
                and self.args[1].op == "integer"
                and self.args[1].value == 0
            ):
                raise ValueError("zero denominator")
        return self


class CurriculumNode(Record):
    subject: Literal["Methods 3/4"]
    area: str


class ExamBlueprint(Record):
    minutes: int
    technology: bool
    marks: int


class Domain(Record):
    field: Literal["real", "complex"]
    restriction: MathematicalExpression | None = None


class Constraint(Record):
    relation: MathematicalExpression


class MathematicalObject(Record):
    id: str
    domain: Domain
    expression: MathematicalExpression
    constraints: list[Constraint]
    units: str
    precision: str


class GraphSpec(Record):
    object_id: str
    ranges: list[list[float]]
    labels: list[str]


class FigureSpec(Record):
    role: Literal["workspace", "essential", "supporting"]
    graph: GraphSpec | None
    artifact: str


class DataTable(Record):
    headers: list[str]
    cells: list[list[str]]


class QuestionContext(Record):
    text: str
    tables: list[DataTable]
    figures: list[FigureSpec]


class MCQOption(Record):
    label: Literal["A", "B", "C", "D", "E"]
    expression: MathematicalExpression


class MarkingCriterion(Record):
    description: str
    marks: int = Field(gt=0)


class SolutionStep(Record):
    working: str


class ProofObligation(Record):
    part: str
    target: str


class QuestionPart(Record):
    id: str
    text: str
    marks: int
    solution: list[SolutionStep]
    rubric: list[MarkingCriterion]
    obligations: list[ProofObligation]


class DependencyGraph(Record):
    prerequisites: dict[str, list[str]]


class DifficultyEvidence(Record):
    target: str
    predicted: str | None
    observed_facility: float | None = None
    teacher_rating: int | None = None
    discrimination: float | None = None


class QuestionSpec(Record):
    id: str
    curriculum: CurriculumNode
    context: QuestionContext
    objects: list[MathematicalObject]
    parts: list[QuestionPart]
    dependencies: DependencyGraph
    options: list[MCQOption]
    difficulty: DifficultyEvidence

    @model_validator(mode="after")
    def check(self):
        seen = set()
        for p in self.parts:
            if (
                p.id in seen
                or p.marks != sum(m.marks for m in p.rubric)
                or not p.obligations
            ):
                raise ValueError("rubric")
            if not set(self.dependencies.prerequisites.get(p.id, [])) <= seen:
                raise ValueError("forward dependency")
            seen.add(p.id)
        if not seen or not self.dependencies.prerequisites.keys() <= seen:
            raise ValueError("part ids")
        if self.options and (
            [o.label for o in self.options] != list("ABCDE")
            or len({digest(o.expression.model_dump()) for o in self.options}) != 5
        ):
            raise ValueError("options")
        return self


class SourceProvenance(Record):
    engines: dict[str, str]
    source_version: str
    aggregate_sha256: str


class PublicationArtifact(Record):
    name: str
    sha256: str


class VerificationEvidence(Record):
    binding: str
    backend: str
    status: Literal["PARTIALLY_VERIFIED", "REQUIRES_HUMAN_REVIEW", "MATH_VERIFIED"]
    result_sha256: str


class TeacherReviewRecord(Record):
    binding: str
    actor: str
    decision: str
    reason: str


class Exam(Record):
    protocol: Literal["olympus/2.0-rc1"]
    paper_id: str
    version: int
    seed: int
    blueprint: ExamBlueprint
    provenance: SourceProvenance
    questions: list[QuestionSpec]
    artifacts: list[PublicationArtifact]

    @model_validator(mode="after")
    def budget(self):
        if sum(
            p.marks for q in self.questions for p in q.parts
        ) != self.blueprint.marks or len({q.id for q in self.questions}) != len(
            self.questions
        ):
            raise ValueError("paper")
        return self


class Envelope(Record):
    exam: Exam
    binding: str
    evidence: list[VerificationEvidence]
    reviews: list[TeacherReviewRecord]

    @model_validator(mode="after")
    def bound(self):
        if digest(self.exam.model_dump()) != self.binding or any(
            r.binding != self.binding for r in self.evidence + self.reviews
        ):
            raise ValueError("stale")
        return self


def tree(v):
    if isinstance(v, int):
        return {"op": "integer", "value": v}
    if v == "x":
        return {"op": "symbol", "value": v}
    return {"op": v[0], "args": [tree(i) for i in v[1:]]}


def structured_tasks(envelope, data):
    """Lower the audited rational subset to NEXUS. Unsupported ASTs fail closed."""
    packet = Envelope.model_validate(envelope.model_dump())
    if digest(data) != packet.exam.artifacts[0].sha256:
        raise ValueError("edition mismatch")

    def lower(expr):
        if expr.op == "integer":
            return expr.value
        if expr.op == "symbol" and expr.value == "x":
            return "x"
        if expr.op in ("add", "div", "pow", "mul"):
            return [expr.op, *map(lower, expr.args)]
        raise ValueError("unsupported")

    rows = []
    choices = [q for q in packet.exam.questions if q.options]
    for q, m in zip(choices, data["mc"], strict=True):
        t = m["task"]
        opts = [lower(o.expression) for o in q.options]
        if (
            q.id != t["id"]
            or t["key"] != m["key"]
            or opts != t["options"]
            or opts["ABCDE".index(t["key"])] != t["answer"]
            or q.context.text != m["stem"]
            or lower(q.objects[0].expression) != t["expr"]
        ):
            raise ValueError("task drift")
        rows.append({**t, "expr": lower(q.objects[0].expression), "options": opts})
    return rows


def migrate(data, report, n):
    out = []

    def add(row, area, parts, text, options, objects, figures):
        # Only mathematical reuse. Mere presentation order is not an edge.
        links = {
            "B1": [[], [0], [1], [1, 2]],
            "B2": [[], [], [], [1]],
            "B3": [[], [0], [1], [1], [0, 3]],
            "B4": [[], [0], [0], [0, 2], [0, 2]],
            "B5": [[], [0], [], [2], [0]],
        }
        edges = links.get(row["id"])
        if row["family"] == "calibration":
            edges = [[], [0], [1], [1, 2], [1, 2]]
        if row["family"] == "substitution":
            edges = [[], [0]]
        if row["family"] == "graphs":
            edges = [[] for _ in parts[:-1]] + [list(range(len(parts) - 1))]
        if row["family"] == "claim":
            edges = [[], [], [0, 1]]
        if row["family"] == "parameter" and len(parts) == 3:
            edges = [[], [0], [1]]
        if row["family"] == "density" and len(parts) == 4:
            edges = [[], [0], [1], [2]]
        if row["family"] == "distribution":
            edges = [[] for _ in parts[:-1]] + [[len(parts) - 2]]
        if row["family"] == "inverse":
            edges = [[], [0], [1]][: len(parts)]
        deps = (
            {}
            if not edges
            else {
                p["id"]: [parts[j]["id"] for j in prior]
                for p, prior in zip(parts, edges, strict=True)
            }
        )
        target = (
            "short"
            if row["id"].startswith("A")
            else "extended"
            if row["id"].startswith("B")
            else "written"
        )
        out.append(
            {
                "id": row["id"],
                "curriculum": {"subject": "Methods 3/4", "area": area},
                "context": {"text": text, "tables": [], "figures": figures},
                "objects": objects,
                "parts": parts,
                "options": options,
                "dependencies": {"prerequisites": deps},
                "difficulty": {"target": target, "predicted": None},
            }
        )

    def part(i, text, criteria):
        return {
            "id": i,
            "text": text,
            "marks": len(criteria),
            "solution": [{"working": t} for t in criteria],
            "rubric": [{"description": t, "marks": 1} for t in criteria],
            "obligations": [
                {
                    "part": i,
                    "target": "student-visible solution with sufficient justification",
                }
            ],
        }

    def obj(i, expr, units=""):
        return {
            "id": i,
            "domain": {"field": "real"},
            "expression": tree(expr),
            "constraints": [],
            "units": units,
            "precision": "exact",
        }

    if n == 2:
        for m in data["mc"]:
            task = m["task"]
            key = m["key"]
            opts = [
                {"label": k, "expression": tree(v)}
                for k, v in zip("ABCDE", task["options"], strict=True)
            ]
            add(
                m,
                m["family"],
                [
                    part(
                        m["id"] + ".a",
                        m["stem"],
                        [key + ". " + m["notes"][ord(key) - 65]],
                    )
                ],
                m["stem"],
                opts,
                [obj(m["id"], task["expr"])],
                [],
            )
    for q in data["questions"]:
        if q["id"].startswith("I") != (n == 1):
            continue
        objects = []
        figures = []
        if q["id"] == "B1":
            f = data["figures"]["B1"]
            objects = [obj("boundary", f["expression"], "cm")]
            figures = [
                {
                    "role": "essential",
                    "graph": {
                        "object_id": "boundary",
                        "ranges": f["ranges"],
                        "labels": ["x", "y"],
                    },
                    "artifact": "B1",
                }
            ]
        if q["family"] == "calibration":
            g = data["figures"]["B1"]["program"]["graph"]
            objects = [obj("calibration", g["expression"], g["units"])]
            if g["role"] == "essential":
                figures = [
                    {
                        "role": g["role"],
                        "graph": {
                            "object_id": "calibration",
                            "ranges": g["ranges"],
                            "labels": ["x", "y"],
                        },
                        "artifact": "B5",
                    }
                ]
        if q["family"] == "graphs":
            figures = [{"role": "essential", "graph": None, "artifact": "finite"}]
        add(
            q,
            q["family"],
            [part(p["id"], p["prompt"], p["criteria"]) for p in q["parts"]],
            q["context"],
            [],
            objects,
            figures,
        )
    exam = Exam(
        protocol=LOCK["protocol"],
        paper_id=f"MM-{n}-{data['seed']}",
        version=data["variant"] + 1,
        seed=data["seed"],
        questions=out,
        blueprint=ExamBlueprint(minutes=60 * n, technology=n == 2, marks=40 * n),
        provenance=SourceProvenance(
            engines={k: data["engines"][k] for k in ("TITAN", "NEXUS", "ATHENA")},
            source_version=data["knowledge"]
            .get("ki", {})
            .get("version", "cc1-d7190edc0269-40731c7fc171"),
            aggregate_sha256=digest(data["knowledge"]),
        ),
        artifacts=[PublicationArtifact(name="edition", sha256=digest(data))]
        + [
            PublicationArtifact(name=k, sha256=v["pdf"])
            for k, v in data["publications"].items()
        ],
    )
    sha = digest(exam.model_dump())
    return Envelope(
        exam=exam,
        binding=sha,
        reviews=[],
        evidence=[
            VerificationEvidence(
                binding=sha,
                backend=data["engines"]["NEXUS"],
                status="REQUIRES_HUMAN_REVIEW",
                result_sha256=digest(report),
            )
        ],
    )

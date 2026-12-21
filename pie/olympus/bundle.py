"""Immutable qualification envelope. Author and student documents travel separately."""

from typing import Literal

from audit import inspect, read
from engines import QUAL, canonical, digest, require
from exchange import Envelope, QuestionSpec, Record, migrate
from exchange import ExamBlueprint as Existing
from exchange import VerificationEvidence as Proof
from pydantic import Field, model_validator


class ExamBlueprint(Existing):
    reading_minutes: Literal[15]
    area_marks: dict[str, int]
    historical_task_range: tuple[int, int]
    written_facility_reference: tuple[float, float]
    observed_task_types: int
    target_facility: float
    cognitive_share: dict[str, float]


class AuthorQuestion(Record):
    question: QuestionSpec
    edition: str
    fingerprint: str

    @model_validator(mode="after")
    def validate_content(self):
        require(
            self.fingerprint == digest([self.edition, self.question.model_dump()]),
            "stale question",
        )
        return self


class VerificationEvidence(Proof):
    independent_credit: int = Field(ge=0, le=120)
    total_marks: Literal[120]
    prediction_hash: str
    assessment_hash: str


class ExamBundle(Record):
    protocol: Literal["olympus-qualification/1", "olympus-unified/1"]
    production: Literal["HOLD"]
    edition: str
    papers: tuple[Envelope, Envelope]
    blueprint: tuple[ExamBlueprint, ExamBlueprint]
    evidence: VerificationEvidence
    manifest: str

    @model_validator(mode="after")
    def verify(self):
        require(
            self.manifest == digest(self.model_dump(exclude={"manifest"}, mode="json")),
            "manifest drift",
        )
        require(
            self.edition == self.evidence.binding
            and self.evidence.backend == QUAL["nexus"],
            "stale evidence",
        )
        for i, (p, b) in enumerate(zip(self.papers, self.blueprint, strict=True), 1):
            require(
                p.exam.blueprint.marks
                == b.marks
                == 40 * i
                == sum(b.area_marks.values())
                and b.minutes == 60 * i
                and b.technology == (i == 2)
                and p.exam.artifacts[0].sha256 == self.edition,
                "blueprint drift",
            )
        return self


def build(root, report_sha, meta):
    edition, report = inspect(root, report_sha)
    proof = report["qualification"]
    assessment = read(root, "assessment")
    frozen = read(root, "native2-first")
    require(
        digest(frozen) == proof["raw"] == report["secondary"]["response"]
        and digest(assessment) == proof["assessment"]
        and proof == read(root, "qualification"),
        "evidence drift",
    )
    require(
        meta["lock"] == QUAL
        and edition["engines"]["NEXUS"] == QUAL["nexus"]
        and edition["engines"]["TITAN"] == QUAL["titan"],
        "release drift",
    )
    marks = sum(i["credit"] for i in proof["parts"])
    require(
        marks == proof["verified_marks"]
        and sum(i["marks"] for i in proof["parts"]) == 120,
        "credit drift",
    )
    outlines = []
    papers = []
    for n in ("1", "2"):
        env = migrate(edition, report, int(n))
        papers.append(env.model_dump(mode="json"))
        ref = meta["references"][n]
        areas = {}
        for q in read(root, "structure-" + n)["items"]:
            for p in q["parts"] or [q]:
                key = p["area_of_study"]
                areas[key] = areas.get(key, 0) + p["marks"]
        tasks = ref["envelope"]["distinct_tasks"]
        metrics = assessment["conformance"][n]["metrics"]
        outlines.append(
            dict(
                **env.exam.blueprint.model_dump(),
                reading_minutes=15,
                area_marks=areas,
                historical_task_range=[tasks["min"], tasks["max"]],
                written_facility_reference=ref["support"],
                observed_task_types=metrics["distinct_tasks"],
                target_facility=edition["knowledge"]["target"],
                cognitive_share=metrics["cognitive_mark_share"],
            )
        )
    data = {
        "protocol": QUAL["version"],
        "production": "HOLD",
        "edition": report["binding"],
        "papers": papers,
        "blueprint": outlines,
        "evidence": {
            "binding": report["binding"],
            "backend": QUAL["nexus"],
            "status": "REQUIRES_HUMAN_REVIEW",
            "result_sha256": report_sha,
            "total_marks": 120,
            "independent_credit": marks,
            "prediction_hash": proof["raw"],
            "assessment_hash": proof["assessment"],
        },
    }
    return ExamBundle.model_validate_json(
        canonical(dict(**data, manifest=digest(data)))
    )


def schemas(identity):
    student = identity["student"]["schema"]
    for part in [student, *student["$defs"].values()]:
        part["additionalProperties"] = False
    student["properties"]["contract_version"]["const"] = QUAL["student"]
    return {
        **{
            m.__name__: m.model_json_schema()
            for m in (ExamBlueprint, AuthorQuestion, VerificationEvidence, ExamBundle)
        },
        "StudentProblem": student,
    }

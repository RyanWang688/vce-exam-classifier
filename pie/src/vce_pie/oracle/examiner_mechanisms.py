"""Planner-facing graph of source-reviewed examination mechanisms."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Mechanism:
    code: str
    form: str
    design: str
    families: tuple[str, ...]
    channels: tuple[str, ...]
    chain: tuple[str, ...]
    delay: str


# Anonymised Dev review observations. No source text or unpublished locator is stored.
INDEX = (
    Mechanism(
        "J01",
        "Exam 1",
        "current",
        ("binomial", "discrete"),
        ("prose", "table"),
        ("classify", "weight", "sample"),
        "A new sample model follows the single-observation questions.",
    ),
    Mechanism(
        "J02",
        "Exam 1",
        "current",
        ("binomial", "discrete", "parameters"),
        ("prose", "table"),
        ("normalise", "threshold", "expectation"),
        "The follow-up fixes a branch explicitly.",
    ),
    Mechanism(
        "J03",
        "Exam 1",
        "current",
        ("polynomial",),
        ("equation", "answer graphic"),
        ("value", "factor", "shape", "threshold"),
        "Change expression form before reusing the root multiplicity.",
    ),
    Mechanism(
        "J04",
        "Exam 2 / A",
        "current",
        ("binomial", "discrete"),
        ("figure",),
        ("read data", "expectation", "compare"),
        "Evidence is dispersed across the candidate displays.",
    ),
    Mechanism(
        "J05",
        "Exam 2 / A",
        "current",
        ("periodic",),
        ("equation", "choices"),
        ("shape", "transform", "compare"),
        "Options vary the translation and centre coordinates.",
    ),
    Mechanism(
        "J06",
        "Exam 2 / B",
        "current",
        ("polynomial", "composition"),
        ("figure", "equation"),
        ("shape", "classify", "inverse", "domain", "gradient"),
        "The exact inner function is introduced after studying the outer graph.",
    ),
    Mechanism(
        "J07",
        "Exam 2 / B",
        "current",
        ("exponential",),
        ("equation", "answer table"),
        ("value", "gradient", "threshold", "iterate", "justify"),
        "A derivative result is reused both in a tangent construction and a contraindication.",
    ),
    Mechanism(
        "J08",
        "Exam 2 / B",
        "current",
        ("binomial", "density"),
        ("prose", "equation", "table"),
        ("accumulation", "expectation", "condition", "sample", "compare"),
        "A later numerical replacement is given to limit the propagation of earlier errors.",
    ),
    Mechanism(
        "H03",
        "Exam 1",
        "previous",
        ("periodic", "polynomial"),
        ("figure", "equation"),
        ("shape", "accumulation", "transform"),
        "Separate the graphic argument from the analytic proof.",
    ),
    Mechanism(
        "H09",
        "Exam 2 / B",
        "previous",
        ("polynomial", "composition"),
        ("equation",),
        ("factor", "transform", "gradient", "threshold", "shape"),
        "Vary the relationship imposed on the same base objects.",
    ),
)


def query(form, family, priority, figure=None, design="current"):
    """Rank source-reviewed mechanisms by a requested concept and channel."""
    relevant = [
        row
        for row in INDEX
        if row.form == form and row.design == design and family in row.families
    ]
    required = bool(figure)
    return tuple(
        sorted(
            relevant,
            key=lambda m: (
                priority not in m.chain,
                required and "figure" not in m.channels,
                m.code,
            ),
        )
    )

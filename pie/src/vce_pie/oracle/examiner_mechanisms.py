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
        "L03",
        "Exam 1",
        "current",
        ("composition", "logarithm"),
        ("equation",),
        ("domain", "range"),
        "Check image inclusion before using an open boundary.",
    ),
    Mechanism(
        "L04",
        "Exam 2 / A",
        "current",
        ("periodic",),
        ("equation", "choices"),
        ("scale", "period"),
        "Test the half-cycle error independently of phase.",
    ),
    Mechanism(
        "L08",
        "Exam 2 / B",
        "current",
        ("piecewise",),
        ("figure", "equation"),
        ("calibration", "accumulation", "reset"),
        "Identify the elapsed interval before changing the operating regime.",
    ),
    Mechanism(
        "K01",
        "Exam 1",
        "current",
        ("periodic",),
        ("equation", "answer graphic"),
        ("shape", "threshold", "domain"),
        "A narrower drawing interval is given after the equation task.",
    ),
    Mechanism(
        "K04",
        "Exam 2 / B",
        "current",
        ("periodic", "polynomial"),
        ("equation", "figure", "answer graphic"),
        ("value", "threshold", "gradient", "iterate", "accumulation"),
        "Fixed contact conditions precede matched-value and matched-rate constraints.",
    ),
    Mechanism(
        "K05",
        "Exam 2 / B",
        "current",
        ("exponential", "composition"),
        ("equation", "figure"),
        ("transform", "inverse", "threshold", "accumulation"),
        "Separate inverse branches are defined before the area task.",
    ),
    Mechanism(
        "K07",
        "Exam 2 / A",
        "current",
        ("optimisation", "discrete"),
        ("equation", "prose", "choices"),
        ("gradient", "domain", "compare"),
        "Continuous candidates must be converted to feasible integer decisions.",
    ),
    Mechanism(
        "K08",
        "Exam 2 / A",
        "previous",
        ("periodic",),
        ("equation", "choices"),
        ("read scale", "period"),
        "The input dilation determines the repeat interval.",
    ),
    Mechanism(
        "K09",
        "Exam 2 / A",
        "current",
        ("polynomial", "parameters"),
        ("equation", "choices"),
        ("shape", "domain", "threshold"),
        "Strict global positivity excludes an attainable zero at a parameter boundary.",
    ),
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

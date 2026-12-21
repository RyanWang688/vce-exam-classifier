"""Official VCAA VCE Mathematics 2023-2027 Study Design taxonomy and syllabus guards."""

from __future__ import annotations

import re

from mie.data.schemas import Subject, Unit

VCE_TAXONOMY: dict[Subject, dict[Unit, list[str]]] = {
    Subject.FOUNDATION_MATHEMATICS: {
        Unit.UNIT_3_4: [
            "Algebra, number and structure",
            "Data analysis, probability and statistics",
            "Financial and consumer mathematics",
            "Space and measurement",
        ],
        Unit.UNIT_1_2: [
            "Algebra, number and structure",
            "Data analysis, probability and statistics",
            "Financial and consumer mathematics",
            "Space and measurement",
        ],
    },
    Subject.MATHEMATICAL_METHODS: {
        Unit.UNIT_3_4: [
            "Functions, relations and graphs",
            "Algebra, number and structure",
            "Calculus: differentiation",
            "Calculus: anti-differentiation and integration",
            "Probability: discrete random variables",
            "Probability: continuous random variables",
            "Statistics: sample proportions and confidence intervals",
        ],
        Unit.UNIT_1_2: [
            "Functions, relations and graphs",
            "Algebra, number and structure",
            "Calculus",
            "Data analysis, probability and statistics",
        ],
    },
    Subject.SPECIALIST_MATHEMATICS: {
        Unit.UNIT_3_4: [
            "Logic and proof",
            "Functions, relations and graphs",
            "Complex numbers",
            "Differential calculus and integral calculus",
            "Differential equations",
            "Kinematics: rectilinear motion",
            "Vectors",
            "Vector and Cartesian equations",
            "Vector calculus",
            "Distribution of linear combinations of random variables",
            "Distribution of the sample mean",
            "Confidence intervals for the population mean",
            "Hypothesis testing for a population mean",
        ],
        Unit.UNIT_1_2: [
            "Proof and number",
            "Graph theory",
            "Logic and algorithms",
            "Sequences and series",
            "Combinatorics",
            "Matrices",
            "Simulation, sampling and sampling distributions",
            "Trigonometry",
            "Transformations",
            "Vectors in the plane",
            "Complex numbers",
            "Functions, relations and graphs",
        ],
    },
    Subject.GENERAL_MATHEMATICS: {
        Unit.UNIT_3_4: [
            "Investigating data distributions",
            "Investigating association between two variables",
            "Investigating and modelling linear associations",
            "Investigating and modelling time series data",
            "Depreciation of assets",
            "Compound interest investments and loans",
            "Reducing balance loans",
            "Annuities and perpetuities",
            "Compound interest investment with periodic and equal additions to the principal",
            "Matrices and their applications",
            "Transition matrices",
            "Graphs and networks",
            "Exploring and travelling problems",
            "Trees and minimum connector problems",
            "Flow problems",
            "Shortest path problems",
            "Matching problems",
            "Scheduling problems and critical path analysis",
        ],
        Unit.UNIT_1_2: [
            "Investigating and comparing data distributions",
            "Arithmetic and geometric sequences, first-order linear recurrence relations and financial mathematics",
            "Linear functions, graphs, equations and models",
            "Matrices",
            "Investigating relationships between two numerical variables",
            "Graphs and networks",
            "Variation",
            "Space, measurement and applications of trigonometry",
        ],
    },
}
VCE_TAXONOMY[Subject.FURTHER_MATHEMATICS] = VCE_TAXONOMY[Subject.GENERAL_MATHEMATICS]

LEGACY_TOPIC_ALIASES: dict[str, str] = {
    "hypothesis testing for a population mean from a sample": "Hypothesis testing for a population mean",
    "hypothesis testing": "Hypothesis testing for a population mean",
    "calculus": "Calculus: differentiation",
    "differentiation": "Calculus: differentiation",
    "integration": "Calculus: anti-differentiation and integration",
    "anti-differentiation": "Calculus: anti-differentiation and integration",
}

# Out-of-syllabus guard patterns per subject (Units 3 & 4)
SYLLABUS_FORBIDDEN_PATTERNS: dict[Subject, list[tuple[str, str]]] = {
    Subject.MATHEMATICAL_METHODS: [
        (r"\\arg\b|argand|de moivre|\bcis\b|\bcomplex plane\b", "Complex numbers belong to Specialist Mathematics, not Methods"),
        (r"\\dot\{\\?[a-z]\}|integration by parts|partial fractions|implicit differentiation", "Specialist-only calculus technique in Methods question"),
        (r"\bnull hypothesis\b|\bp-?value\b|\bt-?distribution\b", "Hypothesis testing / t-distribution belongs to Specialist Mathematics"),
    ],
    Subject.GENERAL_MATHEMATICS: [
        (r"\\int\b|\\frac\{d\}\{dx\}|derivative|antiderivative|differentiate", "Calculus is outside General/Further Mathematics syllabus"),
        (r"\bcomplex number\b|argand|\bcis\b", "Complex numbers are outside General Mathematics syllabus"),
    ],
    Subject.FOUNDATION_MATHEMATICS: [
        (r"\\int\b|\\frac\{d\}\{dx\}|derivative|integral|eigenvalue", "Calculus and linear algebra are outside Foundation Mathematics"),
    ],
}


def normalize_subject(raw: str | None) -> Subject:
    low = (raw or "").strip().lower()
    if "specialist" in low:
        return Subject.SPECIALIST_MATHEMATICS
    if "method" in low:
        return Subject.MATHEMATICAL_METHODS
    if "foundation" in low:
        return Subject.FOUNDATION_MATHEMATICS
    if "further" in low:
        return Subject.FURTHER_MATHEMATICS
    if "general" in low:
        return Subject.GENERAL_MATHEMATICS
    if "chem" in low:
        return Subject.CHEMISTRY
    if "phys" in low:
        return Subject.PHYSICS
    if "bio" in low:
        return Subject.BIOLOGY
    return Subject.OTHER


def normalize_unit(raw: str | None) -> Unit:
    low = (raw or "").lower()
    if "1" in low and "2" in low and "3" not in low:
        return Unit.UNIT_1_2
    return Unit.UNIT_3_4


def canonicalize_topic(topic: str) -> str:
    cleaned = re.sub(r"\s+", " ", (topic or "").strip())
    return LEGACY_TOPIC_ALIASES.get(cleaned.lower(), cleaned)


def is_valid_topic(subject: Subject, unit: Unit, topic: str) -> bool:
    topics = VCE_TAXONOMY.get(subject, {}).get(unit)
    if not topics:
        return bool(topic.strip())
    return canonicalize_topic(topic) in topics


def syllabus_violations(subject: Subject, text: str) -> list[str]:
    low = (text or "").lower()
    violations: list[str] = []
    for pattern, reason in SYLLABUS_FORBIDDEN_PATTERNS.get(subject, []):
        if re.search(pattern, low):
            violations.append(reason)
    return violations

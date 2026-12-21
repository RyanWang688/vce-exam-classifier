"""Structured, source-attributed VCAA VCE Mathematics Study Design (2023-2027) Knowledge Layer."""

from __future__ import annotations

import re
from enum import StrEnum

import sympy as sp
from pydantic import Field

from mie.data.schemas import QuestionType, StrictModel, Subject, SubPart, Unit, VerificationEpistemicStatus
from mie.math_engine import MathVerificationEngine, parse_math_expression


class AssessmentObjective(StrEnum):
    AO1 = "AO1_routine_procedures_and_recall"
    AO2 = "AO2_application_and_problem_solving"
    AO3 = "AO3_technology_and_analytical_proof"


class ExamMode(StrEnum):
    EXAM_1_TECH_FREE = "Exam 1 (Technology-Free)"
    EXAM_2_CAS_ACTIVE = "Exam 2 (CAS & Bound Reference)"
    GENERAL_EXAM_1_MC = "Exam 1 (Multiple Choice, CAS)"
    GENERAL_EXAM_2_WRITTEN = "Exam 2 (Written Short Answer, CAS)"
    FOUNDATION_WRITTEN = "Written Examination (Technology Permitted)"


class CurriculumSourceAttribution(StrictModel):
    document: str
    section: str
    study_design_period: str = "2023-2027"
    verification_note: str


class MisconceptionSpec(StrictModel):
    code: str
    description: str
    examiner_report_note: str
    distractor_transform: str


class TopicIntelligenceSpec(StrictModel):
    subject: Subject
    unit: Unit
    topic: str
    area_of_study: str
    assessment_objectives: list[AssessmentObjective]
    key_knowledge: list[str]
    key_skills: list[str]
    exam_modes_allowed: list[ExamMode]
    cas_dependency_note: str
    cross_topic_links: list[str] = Field(default_factory=list)
    common_misconceptions: list[MisconceptionSpec] = Field(default_factory=list)
    historical_notes: str = ""
    source: CurriculumSourceAttribution


class ExamFormatProfile(StrictModel):
    subject: Subject
    exam_mode: ExamMode
    duration_minutes: int
    reading_minutes: int
    total_marks: int
    cas_permitted: bool
    exact_values_required: bool
    allowed_question_types: list[QuestionType]
    mc_count: int = 0
    mc_marks: int = 0
    written_marks: int = 0
    source: CurriculumSourceAttribution


class WorkloadEstimate(StrictModel):
    estimated_steps: int
    cognitive_load: str  # "low" | "moderate" | "high"
    expected_minutes: float
    suggested_mark_range: tuple[int, int]
    method_marks_ratio: float
    workload_aligned: bool
    notes: list[str] = Field(default_factory=list)


class DistractorCandidate(StrictModel):
    value_latex: str
    misconception_code: str
    rationale: str


_VCAA_2023_SOURCE = CurriculumSourceAttribution(
    document="VCAA VCE Mathematics Study Design",
    section="Units 3 and 4 Area of Study & Examination Specifications",
    study_design_period="2023-2027",
    verification_note="Structured offline reference derived from published VCAA Study Design 2023-2027 & Examination Specifications.",
)

EXAM_FORMAT_PROFILES: dict[tuple[Subject, ExamMode], ExamFormatProfile] = {
    (Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE): ExamFormatProfile(
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        duration_minutes=60,
        reading_minutes=15,
        total_marks=40,
        cas_permitted=False,
        exact_values_required=True,
        allowed_question_types=[QuestionType.SHORT_ANSWER, QuestionType.EXTENDED_RESPONSE],
        written_marks=40,
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_2_CAS_ACTIVE): ExamFormatProfile(
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        duration_minutes=120,
        reading_minutes=15,
        total_marks=80,
        cas_permitted=True,
        exact_values_required=False,
        allowed_question_types=[QuestionType.MULTIPLE_CHOICE, QuestionType.EXTENDED_RESPONSE],
        mc_count=20,
        mc_marks=20,
        written_marks=60,
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE): ExamFormatProfile(
        subject=Subject.SPECIALIST_MATHEMATICS,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        duration_minutes=60,
        reading_minutes=15,
        total_marks=40,
        cas_permitted=False,
        exact_values_required=True,
        allowed_question_types=[QuestionType.SHORT_ANSWER, QuestionType.EXTENDED_RESPONSE],
        written_marks=40,
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE): ExamFormatProfile(
        subject=Subject.SPECIALIST_MATHEMATICS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        duration_minutes=120,
        reading_minutes=15,
        total_marks=80,
        cas_permitted=True,
        exact_values_required=False,
        allowed_question_types=[QuestionType.MULTIPLE_CHOICE, QuestionType.EXTENDED_RESPONSE],
        mc_count=20,
        mc_marks=20,
        written_marks=60,
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.GENERAL_MATHEMATICS, ExamMode.GENERAL_EXAM_1_MC): ExamFormatProfile(
        subject=Subject.GENERAL_MATHEMATICS,
        exam_mode=ExamMode.GENERAL_EXAM_1_MC,
        duration_minutes=90,
        reading_minutes=15,
        total_marks=40,
        cas_permitted=True,
        exact_values_required=False,
        allowed_question_types=[QuestionType.MULTIPLE_CHOICE],
        mc_count=40,
        mc_marks=40,
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.GENERAL_MATHEMATICS, ExamMode.GENERAL_EXAM_2_WRITTEN): ExamFormatProfile(
        subject=Subject.GENERAL_MATHEMATICS,
        exam_mode=ExamMode.GENERAL_EXAM_2_WRITTEN,
        duration_minutes=90,
        reading_minutes=15,
        total_marks=60,
        cas_permitted=True,
        exact_values_required=False,
        allowed_question_types=[QuestionType.SHORT_ANSWER, QuestionType.EXTENDED_RESPONSE],
        written_marks=60,
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.FOUNDATION_MATHEMATICS, ExamMode.FOUNDATION_WRITTEN): ExamFormatProfile(
        subject=Subject.FOUNDATION_MATHEMATICS,
        exam_mode=ExamMode.FOUNDATION_WRITTEN,
        duration_minutes=120,
        reading_minutes=15,
        total_marks=60,
        cas_permitted=True,
        exact_values_required=False,
        allowed_question_types=[QuestionType.MULTIPLE_CHOICE, QuestionType.SHORT_ANSWER, QuestionType.EXTENDED_RESPONSE],
        mc_count=10,
        mc_marks=10,
        written_marks=50,
        source=_VCAA_2023_SOURCE,
    ),
}

VCAA_TOPIC_INTELLIGENCE: dict[tuple[Subject, str], TopicIntelligenceSpec] = {
    (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs"): TopicIntelligenceSpec(
        subject=Subject.MATHEMATICAL_METHODS,
        unit=Unit.UNIT_3_4,
        topic="Functions, relations and graphs",
        area_of_study="AoS 1: Functions, relations and graphs",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2],
        key_knowledge=["Maximal domain & range", "Inverse functions f^{-1}", "Composite functions f(g(x))", "Transformations"],
        key_skills=["Determine maximal real domain", "Restrict domain so inverse exists", "Sketch asymptotes and axial intercepts"],
        exam_modes_allowed=[ExamMode.EXAM_1_TECH_FREE, ExamMode.EXAM_2_CAS_ACTIVE],
        cas_dependency_note="Exam 1 focuses on tractable polynomials, hyperbolas, square roots, logs, and trig; Exam 2 covers parameter families.",
        cross_topic_links=["Algebra, number and structure", "Calculus: differentiation"],
        common_misconceptions=[
            MisconceptionSpec(
                code="DOMAIN_LOSS",
                description="Forgetting domain intersection or ran(g) subset dom(f) for composites",
                examiner_report_note="Frequent Examiner Report deduction when swapping brackets on open/closed interval endpoints.",
                distractor_transform="endpoint_open_close_swap",
            ),
            MisconceptionSpec(
                code="TRANSFORMATION_ORDER",
                description="Applying horizontal translation before horizontal dilation wrongly",
                examiner_report_note="Students transpose x -> a*x - h instead of a*(x - h/a).",
                distractor_transform="sign_flip_constant",
            ),
        ],
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.MATHEMATICAL_METHODS, "Algebra, number and structure"): TopicIntelligenceSpec(
        subject=Subject.MATHEMATICAL_METHODS,
        unit=Unit.UNIT_3_4,
        topic="Algebra, number and structure",
        area_of_study="AoS 2: Algebra, number and structure",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2],
        key_knowledge=["Systems of linear equations (no/unique/infinite solutions)", "Logarithmic and exponential equations", "Circular function general/restricted solutions"],
        key_skills=["Apply determinant condition for infinite/no solution", "Verify extraneous roots in log equations"],
        exam_modes_allowed=[ExamMode.EXAM_1_TECH_FREE, ExamMode.EXAM_2_CAS_ACTIVE],
        cas_dependency_note="Exam 1 tests determinant conditions and exact log/trig roots without decimals.",
        cross_topic_links=["Functions, relations and graphs"],
        common_misconceptions=[
            MisconceptionSpec(
                code="LOG_DOMAIN_TRAP",
                description="Retaining negative root after solving ln(x^2) = 2 ln(x)",
                examiner_report_note="Failing to check x > 0 for log domain.",
                distractor_transform="retain_extraneous_root",
            ),
        ],
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation"): TopicIntelligenceSpec(
        subject=Subject.MATHEMATICAL_METHODS,
        unit=Unit.UNIT_3_4,
        topic="Calculus: differentiation",
        area_of_study="AoS 3: Calculus",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2, AssessmentObjective.AO3],
        key_knowledge=["Product, quotient, and chain rules", "Tangents, normals, and stationary points", "Strict increase/decrease"],
        key_skills=["Differentiate exponential/log/trig composites analytically", "Classify stationary points and global extrema"],
        exam_modes_allowed=[ExamMode.EXAM_1_TECH_FREE, ExamMode.EXAM_2_CAS_ACTIVE],
        cas_dependency_note="Exam 1 uses exact clean coefficients; Exam 2 embeds calculus in optimization contexts.",
        cross_topic_links=["Functions, relations and graphs", "Calculus: anti-differentiation and integration"],
        common_misconceptions=[
            MisconceptionSpec(
                code="MISSING_CHAIN_FACTOR",
                description="Omitting inner derivative factor g'(x) in f(g(x))",
                examiner_report_note="Top recurring Exam 1 error on e^{kx} and sin(kx).",
                distractor_transform="drop_inner_factor",
            ),
            MisconceptionSpec(
                code="COS_SIGN_ERROR",
                description="Sign error differentiating cos(kx) -> +k sin(kx)",
                examiner_report_note="Common sign inversion.",
                distractor_transform="negate_expression",
            ),
        ],
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration"): TopicIntelligenceSpec(
        subject=Subject.MATHEMATICAL_METHODS,
        unit=Unit.UNIT_3_4,
        topic="Calculus: anti-differentiation and integration",
        area_of_study="AoS 3: Calculus",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2, AssessmentObjective.AO3],
        key_knowledge=["Antiderivatives without integration by parts", "FTC definite integrals & signed area", "Integration by recognition"],
        key_skills=["Recognize d/dx[g(x)] patterns from Exam 1 part (a) into part (b)", "Split integrals at x-intercepts for total area"],
        exam_modes_allowed=[ExamMode.EXAM_1_TECH_FREE, ExamMode.EXAM_2_CAS_ACTIVE],
        cas_dependency_note="Note: integration by parts is Specialist only; Methods uses integration by recognition via d/dx(x f(x)).",
        cross_topic_links=["Calculus: differentiation", "Probability: continuous random variables"],
        common_misconceptions=[
            MisconceptionSpec(
                code="RECIPROCAL_INTEGRAL_DOMAIN",
                description="Omitting absolute value log(|x|) when integrating 1/x on negative intervals",
                examiner_report_note="Students lose marks on signs when limits/domain include x < 0.",
                distractor_transform="sign_flip_constant",
            ),
        ],
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables"): TopicIntelligenceSpec(
        subject=Subject.MATHEMATICAL_METHODS,
        unit=Unit.UNIT_3_4,
        topic="Probability: discrete random variables",
        area_of_study="AoS 4: Data analysis, probability and statistics",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2],
        key_knowledge=["Discrete PMF axioms", "E(X), Var(X), SD(X)", "Binomial distribution Bi(n, p)", "Conditional probability"],
        key_skills=["Compute exact conditional probability Pr(A|B) = Pr(A and B)/Pr(B)", "Solve exact Bi(n, p) expressions"],
        exam_modes_allowed=[ExamMode.EXAM_1_TECH_FREE, ExamMode.EXAM_2_CAS_ACTIVE],
        cas_dependency_note="Exam 1 uses small n <= 5 exact fractions or symbolic expressions; Exam 2 uses CAS binomCdf.",
        cross_topic_links=["Probability: continuous random variables"],
        common_misconceptions=[
            MisconceptionSpec(
                code="CONDITIONAL_DENOM_OMIT",
                description="Returning Pr(X >= 2) instead of Pr(X >= 2 | X >= 1) = Pr(X >= 2)/Pr(X >= 1)",
                examiner_report_note="Conditioning denominator omitted.",
                distractor_transform="scale_by_two",
            ),
        ],
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.MATHEMATICAL_METHODS, "Probability: continuous random variables"): TopicIntelligenceSpec(
        subject=Subject.MATHEMATICAL_METHODS,
        unit=Unit.UNIT_3_4,
        topic="Probability: continuous random variables",
        area_of_study="AoS 4: Data analysis, probability and statistics",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2, AssessmentObjective.AO3],
        key_knowledge=["Continuous PDF f(x) >= 0 and integral == 1", "Median, quartiles, E(X), Var(X)", "Normal N(mu, sigma^2) standardization"],
        key_skills=["Solve normalization constant k", "Use Z = (X - mu)/sigma symmetry in Exam 1"],
        exam_modes_allowed=[ExamMode.EXAM_1_TECH_FREE, ExamMode.EXAM_2_CAS_ACTIVE],
        cas_dependency_note="Exam 1 tests Z-symmetry & exact integration; Exam 2 uses CAS normCdf/invNorm.",
        cross_topic_links=["Calculus: anti-differentiation and integration", "Probability: discrete random variables"],
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.SPECIALIST_MATHEMATICS, "Complex numbers"): TopicIntelligenceSpec(
        subject=Subject.SPECIALIST_MATHEMATICS,
        unit=Unit.UNIT_3_4,
        topic="Complex numbers",
        area_of_study="AoS 2: Algebra, number and structure",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2, AssessmentObjective.AO3],
        key_knowledge=["Polar form r cis(theta)", "De Moivre's theorem", "Complex roots of polynomials", "Argand loci"],
        key_skills=["Solve z^n = w and plot equally spaced roots", "Convert Cartesian locus |z - a| = |z - b|"],
        exam_modes_allowed=[ExamMode.EXAM_1_TECH_FREE, ExamMode.EXAM_2_CAS_ACTIVE],
        cas_dependency_note="Exam 1 focuses on Principal Argument Arg(z) in (-pi, pi] and exact De Moivre manipulations.",
        common_misconceptions=[
            MisconceptionSpec(
                code="PRINCIPAL_ARG_RANGE",
                description="Leaving Arg(z) outside (-pi, pi] or picking wrong quadrant angle",
                examiner_report_note="Common error in quadrants II and III when using arctan(y/x).",
                distractor_transform="negate_expression",
            ),
        ],
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.SPECIALIST_MATHEMATICS, "Differential equations"): TopicIntelligenceSpec(
        subject=Subject.SPECIALIST_MATHEMATICS,
        unit=Unit.UNIT_3_4,
        topic="Differential equations",
        area_of_study="AoS 3: Calculus",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2, AssessmentObjective.AO3],
        key_knowledge=["Separable ODEs & logistic growth", "Integration by parts / partial fractions", "Euler's numerical method", "Second-order linear constant-coefficient ODEs"],
        key_skills=["Apply initial condition before rearranging", "Step Euler's method y_{n+1} = y_n + h f(x_n, y_n)"],
        exam_modes_allowed=[ExamMode.EXAM_1_TECH_FREE, ExamMode.EXAM_2_CAS_ACTIVE],
        cas_dependency_note="Second-order ODEs and logistic ODEs are core 2023-2027 additions in Specialist Units 3/4.",
        historical_notes="2023-2027 Study Design added second-order linear ODEs and removed Statics/Dynamics mechanics units.",
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.GENERAL_MATHEMATICS, "Transition matrices"): TopicIntelligenceSpec(
        subject=Subject.GENERAL_MATHEMATICS,
        unit=Unit.UNIT_3_4,
        topic="Transition matrices",
        area_of_study="AoS 4: Matrices",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2, AssessmentObjective.AO3],
        key_knowledge=["Column-stochastic transition matrix (columns sum to 1)", "S_{n+1} = T S_n + B", "Long-run steady state"],
        key_skills=["Interpret column sums == 1", "Compute S_n with non-zero immigration matrix B"],
        exam_modes_allowed=[ExamMode.GENERAL_EXAM_1_MC, ExamMode.GENERAL_EXAM_2_WRITTEN],
        cas_dependency_note="CAS always permitted; tests interpretation and high-power matrix states.",
        historical_notes="Further Mathematics (pre-2023) was replaced by General Mathematics Units 3 & 4 in 2023; Matrices became mandatory core.",
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.GENERAL_MATHEMATICS, "Compound interest investments and loans"): TopicIntelligenceSpec(
        subject=Subject.GENERAL_MATHEMATICS,
        unit=Unit.UNIT_3_4,
        topic="Compound interest investments and loans",
        area_of_study="AoS 2: Recursion and financial modelling",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2, AssessmentObjective.AO3],
        key_knowledge=["First-order recurrence V_0, V_{n+1} = R V_n +/- D", "Effective vs nominal interest rate", "Annuities & perpetuities"],
        key_skills=["Distinguish compounding frequency from payment frequency in TVM solver"],
        exam_modes_allowed=[ExamMode.GENERAL_EXAM_1_MC, ExamMode.GENERAL_EXAM_2_WRITTEN],
        cas_dependency_note="CAS TVM solver expected for multi-period payments; recurrence formulation tested step-by-step.",
        source=_VCAA_2023_SOURCE,
    ),
    (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics"): TopicIntelligenceSpec(
        subject=Subject.FOUNDATION_MATHEMATICS,
        unit=Unit.UNIT_3_4,
        topic="Financial and consumer mathematics",
        area_of_study="AoS 2: Consumer and financial mathematics",
        assessment_objectives=[AssessmentObjective.AO1, AssessmentObjective.AO2],
        key_knowledge=["GST 10% forward and reverse calculation (/1.1)", "Tax brackets, superannuation & simple/compound borrowing"],
        key_skills=["Calculate pre-GST price as P_inc / 1.1 instead of P_inc * 0.9"],
        exam_modes_allowed=[ExamMode.FOUNDATION_WRITTEN],
        cas_dependency_note="Technology permitted; practical real-world consumer context.",
        source=_VCAA_2023_SOURCE,
    ),
}


def get_topic_intelligence(subject: Subject, topic: str) -> TopicIntelligenceSpec | None:
    return VCAA_TOPIC_INTELLIGENCE.get((subject, topic))


def get_exam_profile(subject: Subject, exam_mode: ExamMode) -> ExamFormatProfile | None:
    return EXAM_FORMAT_PROFILES.get((subject, exam_mode))


def estimate_cognitive_workload(
    stem: str,
    parts: list[SubPart],
    marks: int,
    exam_mode: ExamMode = ExamMode.EXAM_1_TECH_FREE,
) -> WorkloadEstimate:
    """Estimate reasoning steps, cognitive load, and mark alignment from VCE structure."""
    op_hits = len(re.findall(r"(\\frac|\\int|\\ln|\\log|\\sin|\\cos|\\tan|e\^|\\sqrt|matrix|cases)", stem))
    steps = max(1, len(parts) + op_hits // 2 + (1 if len(stem) > 160 else 0))
    if marks == 1 and len(parts) == 0:
        steps = max(1, min(steps, 3))
    expected_minutes = round(1.5 * marks, 1)
    if marks <= 2:
        load = "low"
    elif marks <= 4:
        load = "moderate"
    else:
        load = "high"

    min_sugg = max(1, min(20, (steps + len(parts)) // 2))
    max_sugg = max(min_sugg, min(20, steps + max(1, len(parts)) + (1 if exam_mode == ExamMode.EXAM_2_CAS_ACTIVE else 2)))
    aligned = True
    notes: list[str] = []
    if parts and sum(p.marks for p in parts) != marks:
        aligned = False
        notes.append("Sub-part marks do not equal question total marks")
    if marks >= 5 and not parts:
        aligned = False
        notes.append("High-mark (>=5) VCE questions normally require structured sub-parts")
    return WorkloadEstimate(
        estimated_steps=steps,
        cognitive_load=load,
        expected_minutes=expected_minutes,
        suggested_mark_range=(min_sugg, max_sugg),
        method_marks_ratio=0.5 if marks >= 2 else 0.0,
        workload_aligned=aligned,
        notes=notes,
    )


def generate_diagnostic_distractors(
    correct_expr_raw: str,
    *,
    var_name: str = "x",
    count: int = 3,
) -> list[DistractorCandidate]:
    """Deterministically construct misconception-driven MC distractors proved non-equivalent to answer."""
    p = parse_math_expression(correct_expr_raw)
    if not p.parse_ok or p.sympy_obj is None:
        return []
    expr = p.sympy_obj
    if not isinstance(expr, sp.Expr):
        return []

    verifier = MathVerificationEngine()
    x = sp.Symbol(var_name, real=True)
    transforms: list[tuple[str, str, sp.Expr]] = [
        ("SIGN_ERROR", "Flipped overall sign", -expr),
        ("FACTOR_BY_2", "Off by multiplicative factor of 2", 2 * expr),
        ("HALVED_COEFFICIENT", "Divided expression by 2 (missing chain/product term)", expr / 2),
        ("CONSTANT_OFFSET_1", "Constant term shift by +1", expr + 1),
        ("CONSTANT_OFFSET_NEG1", "Constant term shift by -1", expr - 1),
        ("POWER_SLIP", "Evaluated with linear shift in variable", expr.subs(x, x + 1) if x in expr.free_symbols else expr + 3),
    ]

    chosen: list[DistractorCandidate] = []
    seen_exprs: list[str] = [correct_expr_raw]
    for code, rationale, cand_sym in transforms:
        cand_str = sp.latex(sp.simplify(cand_sym))
        # Must not equal the true answer OR any already chosen distractor!
        eq_true = verifier.verify_equivalence(correct_expr_raw, cand_str, var_name=var_name)
        if eq_true.status != VerificationEpistemicStatus.PROVED_INCORRECT:
            continue
        dup = False
        for prev in seen_exprs[1:]:
            if verifier.verify_equivalence(prev, cand_str, var_name=var_name).status == VerificationEpistemicStatus.PROVED_CORRECT:
                dup = True
                break
        if dup:
            continue
        seen_exprs.append(cand_str)
        chosen.append(DistractorCandidate(value_latex=cand_str, misconception_code=code, rationale=rationale))
        if len(chosen) >= count:
            break
    return chosen


def check_historical_applicability(
    subject: Subject,
    text_or_topic: str,
    year: int | None = None,
) -> list[str]:
    """Flag curriculum shifts between pre-2023 historical exams and 2023-2027 VCE Study Design."""
    warnings: list[str] = []
    low = (text_or_topic or "").lower()
    if subject == Subject.FURTHER_MATHEMATICS or (year is not None and year < 2023 and subject == Subject.GENERAL_MATHEMATICS):
        if any(kw in low for kw in ("geometry and measurement", "spherical geometry", "great circle", "sine rule 3d")):
            warnings.append("Pre-2023 Further Mathematics Geometry module removed from 2023-2027 General Mathematics Study Design.")
    if subject == Subject.SPECIALIST_MATHEMATICS:
        if any(kw in low for kw in ("statics", "equilibrium of rigid bodies", "lami", "pulley", "tension in string")):
            warnings.append("Mechanics/Statics topic removed in 2023-2027 Specialist Mathematics Study Design.")
    if year is not None and year < 2016 and subject == Subject.MATHEMATICAL_METHODS:
        warnings.append("Pre-2016 Mathematical Methods CAS exam may reflect earlier Study Design wording.")
    return warnings

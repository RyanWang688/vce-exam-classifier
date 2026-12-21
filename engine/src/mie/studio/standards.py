"""Phase XI: Empirical VCAA & Australian K-12 Exam Standards, Blueprints & Anti-Inflation Rules."""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from mie.data.schemas import QuestionType, StrictModel, Subject
from mie.frontier.pedagogy_evaluator import InstructionalContextTier
from mie.vcaa.intelligence import ExamMode

_STUDIO_DIR = Path(__file__).resolve().parent
DEFAULT_VCAA_STANDARDS_PATH = _STUDIO_DIR / "vcaa_standards_v1.json"


class ItemSlotSpec(StrictModel):
    """Single slot inside an exam blueprint specifying topic, marks, format, visual & difficulty band."""

    slot_id: str
    topic_area: str
    aos_label: str
    question_type: QuestionType = QuestionType.SHORT_ANSWER
    marks: int = Field(..., ge=1, le=20)
    target_tier: InstructionalContextTier
    target_difficulty: Literal["easy", "medium", "hard"] = "medium"
    visual_kind: Literal["none", "function_plot", "shaded_area", "argand_circle", "right_triangle", "normal_curve", "data_table"] = "none"
    scaffolding_note: str = ""
    athena_family_hint: str | None = None


class ExamBlueprintSpec(StrictModel):
    """Full VCE or K-12 assessment blueprint grounded in VCAA historical facility & timing norms."""

    track_id: str
    title: str
    subtitle: str
    grade_level: str
    subject: Subject
    exam_mode: ExamMode | None = ExamMode.EXAM_1_TECH_FREE
    target_total_marks: int
    target_duration_minutes: int
    min_diagram_or_table_count: int = 2
    min_high_discrimination_count: int = 1
    target_easy_share: float = 0.35
    target_medium_share: float = 0.45
    target_hard_share: float = 0.20
    slots: list[ItemSlotSpec]


def compute_vcaa_standards_from_dev_bank(apex3_dev_dir: Path, save_path: Path | None = None) -> dict[str, Any]:
    """Compute empirical VCAA facility, E/M/H split, figure & marks norms from authorized Dev items."""
    by_subj: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if apex3_dev_dir.exists():
        for pf in sorted(apex3_dev_dir.glob("*.bank.json")):
            obj = json.loads(pf.read_text(encoding="utf-8"))
            pb = obj.get("paper") or {}
            subj = str(pb.get("subject") or "")
            for q in obj.get("questions") or []:
                if not isinstance(q, dict) or q.get("facility") is None:
                    continue
                ds = (q.get("dataset") or {}).get("set") or q.get("split") or ""
                if ds and str(ds).lower() != "dev":
                    continue
                by_subj[subj].append(q)

    profiles: dict[str, Any] = {}
    for subj, qs in sorted(by_subj.items()):
        facs = [float(q["facility"]) for q in qs]
        n = max(1, len(qs))
        easy = sum(1 for f in facs if f >= 0.65)
        med = sum(1 for f in facs if 0.45 <= f < 0.65)
        hard = sum(1 for f in facs if f < 0.45)
        n_fig = sum(1 for q in qs if q.get("has_figure") or q.get("figures") or q.get("images"))
        profiles[subj] = {
            "dev_count": len(qs),
            "facility_mean": round(statistics.mean(facs), 4),
            "facility_median": round(statistics.median(facs), 4),
            "facility_min": round(min(facs), 4),
            "facility_max": round(max(facs), 4),
            "easy_share": round(easy / n, 4),
            "medium_share": round(med / n, 4),
            "hard_share": round(hard / n, 4),
            "figure_rate": round(n_fig / n, 4),
            "high_discrimination_lt_0_35_count": sum(1 for f in facs if f < 0.35),
        }

    out = {"source": "authorized_vcaa_dev_only", "subjects": profiles}
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def _mm_exam1_spec() -> ExamBlueprintSpec:
    slots = [
        ItemSlotSpec(slot_id="MM1-Q1", topic_area="Differentiation: Product & Chain Rule", aos_label="AOS 3: Calculus", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="easy", scaffolding_note="(a) basic derivative; (b) tangent/evaluation", athena_family_hint="different-polynomial-factors/product-derivative"),
        ItemSlotSpec(slot_id="MM1-Q2", topic_area="Logarithmic & Exponential Equations", aos_label="AOS 1: Functions, relations and graphs", question_type=QuestionType.SHORT_ANSWER, marks=3, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="easy", scaffolding_note="Exact solution with domain restriction check", athena_family_hint="shifted-square/intersection"),
        ItemSlotSpec(slot_id="MM1-Q3", topic_area="Integration & Definite Area under Curve", aos_label="AOS 3: Calculus", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium", visual_kind="shaded_area", scaffolding_note="(a) antiderivative; (b) signed shaded area"),
        ItemSlotSpec(slot_id="MM1-Q4", topic_area="Discrete Binomial Probability", aos_label="AOS 4: Probability & Statistics", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="medium", scaffolding_note="(a) exact binomial probability; (b) conditional expectation", athena_family_hint="repeated-trials/binomial-conditional"),
        ItemSlotSpec(slot_id="MM1-Q5", topic_area="Inverse Functions & Restricted Domain", aos_label="AOS 1: Functions, relations and graphs", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="medium", visual_kind="function_plot", scaffolding_note="(a) maximal domain & inverse rule; (b) range & intersection", athena_family_hint="restricted-square/inverse"),
        ItemSlotSpec(slot_id="MM1-Q6", topic_area="Circular Functions & Trig Equations", aos_label="AOS 1: Functions, relations and graphs", question_type=QuestionType.SHORT_ANSWER, marks=3, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="medium", scaffolding_note="Exact values on restricted interval"),
        ItemSlotSpec(slot_id="MM1-Q7", topic_area="Continuous Probability Density Function", aos_label="AOS 4: Probability & Statistics", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="medium", scaffolding_note="(a) show normalisation constant k on bounded interval; (b) E(X) & conditional Pr"),
        ItemSlotSpec(slot_id="MM1-Q8", topic_area="Stationary Points & Curve Optimisation", aos_label="AOS 3: Calculus", question_type=QuestionType.EXTENDED_RESPONSE, marks=6, target_tier=InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE, target_difficulty="hard", visual_kind="function_plot", scaffolding_note="(a) model rule; (b) stationary point & justification; (c) global extremum", athena_family_hint="concave-square/maximum"),
        ItemSlotSpec(slot_id="MM1-Q9", topic_area="Composite Function Domain & Parameter Cases", aos_label="AOS 2: Algebra, number and structure", question_type=QuestionType.EXTENDED_RESPONSE, marks=7, target_tier=InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE, target_difficulty="hard", scaffolding_note="(a) composition & domain condition; (b) parameter tangent & unique intersection", athena_family_hint="affine-into-square/compose"),
    ]
    return ExamBlueprintSpec(
        track_id="vce_mm_exam1",
        title="VCE Mathematical Methods — Sample Examination 1",
        subtitle="Technology-Free · Reading time 15 minutes · Writing time 60 minutes · 40 Marks",
        grade_level="VCE Year 12 Mathematical Methods",
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        target_total_marks=40,
        target_duration_minutes=60,
        min_diagram_or_table_count=2,
        min_high_discrimination_count=2,
        target_easy_share=0.31,
        target_medium_share=0.45,
        target_hard_share=0.24,
        slots=slots,
    )


def _mm_exam2_spec() -> ExamBlueprintSpec:
    mc_topics = [
        ("Domain & Range of Logarithmic Function", "AOS 1: Functions, relations and graphs", "easy", "none", "shifted-square/range"),
        ("Transformations & Graph Translation", "AOS 1: Functions, relations and graphs", "easy", "none", "shifted-square/translate"),
        ("Linear Simultaneous Equations Parameter", "AOS 2: Algebra, number and structure", "medium", "none", "two-lines/line-system"),
        ("Polynomial Factors & Roots", "AOS 2: Algebra, number and structure", "easy", "none", "factor-product/roots"),
        ("Period & Amplitude of Circular Function", "AOS 1: Functions, relations and graphs", "easy", "function_plot", None),
        ("Average Rate of Change", "AOS 3: Calculus", "easy", "none", "volume-polynomial/unit-rate"),
        ("Tangent Line at a Point", "AOS 3: Calculus", "easy", "none", "shifted-square/tangent"),
        ("Chain Rule with Exponential", "AOS 3: Calculus", "medium", "none", "shifted-cube/derivative"),
        ("Maximum/Minimum Turning Points", "AOS 3: Calculus", "medium", "none", "two-stationary-cubic/stationary"),
        ("Definite Integral & Signed Area", "AOS 3: Calculus", "medium", "shaded_area", "affine-sign-crossing/area"),
        ("Antiderivative with Initial Condition", "AOS 3: Calculus", "easy", "none", "affine/initial"),
        ("Average Value of a Function", "AOS 3: Calculus", "medium", "none", "affine-sign-crossing/average"),
        ("Inverse Function Domain", "AOS 1: Functions, relations and graphs", "medium", "none", "restricted-square/inverse"),
        ("Matrix / System Solution Multiplicity", "AOS 2: Algebra, number and structure", "hard", "none", "shifted-square/parameter"),
        ("Binomial Distribution Mean & Variance", "AOS 4: Probability & Statistics", "easy", "none", "repeated-trials/binomial-mean"),
        ("Normal Distribution Probability", "AOS 4: Probability & Statistics", "medium", "normal_curve", None),
        ("Sample Proportion Confidence Interval", "AOS 4: Probability & Statistics", "medium", "data_table", None),
        ("Conditional Probability Table / Tree", "AOS 4: Probability & Statistics", "medium", "none", "repeated-trials/binomial-conditional"),
        ("Continuous PDF Median Equation", "AOS 4: Probability & Statistics", "hard", "none", None),
        ("Composite Function Inequality & Parameter", "AOS 2: Algebra, number and structure", "hard", "none", "affine-into-square/compose"),
    ]
    slots: list[ItemSlotSpec] = []
    for idx, (top, aos, diff, vis, hint) in enumerate(mc_topics, start=1):
        slots.append(
            ItemSlotSpec(
                slot_id=f"MM2-A{idx}",
                topic_area=top,
                aos_label=aos,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                target_tier=InstructionalContextTier.VCE_FORMAL_EXAM,
                target_difficulty=diff,  # type: ignore[arg-type]
                visual_kind=vis,  # type: ignore[arg-type]
                scaffolding_note="5 options (A-E) with misconception-based distractors",
                athena_family_hint=hint,
            )
        )

    sec_b = [
        ("MM2-B1", "Sinusoidal Context Modelling & Calculus", "AOS 1 & AOS 3: Functions & Calculus", 15, InstructionalContextTier.INTEGRATED_APPLICATION, "medium", "function_plot", "4-5 progressive parts from basic height/period to CAS solver rate & interval"),
        ("MM2-B2", "Parametric Exponential Family & Tangents", "AOS 2 & AOS 3: Algebra & Calculus", 15, InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE, "hard", "none", "4-5 parts connecting derivative, tangent intercept, inverse domain & parameter boundary"),
        ("MM2-B3", "Tidal/Reservoir Piecewise Volume & Enclosed Area", "AOS 3: Calculus", 15, InstructionalContextTier.VCE_FORMAL_EXAM, "medium", "shaded_area", "4-5 parts from definite integral rate to area between curve and secant"),
        ("MM2-B4", "Normal, Binomial & Confidence Interval Statistical Study", "AOS 4: Probability & Statistics", 15, InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE, "hard", "normal_curve", "4-5 parts combining normal quantile, binomial conditional Pr, CI sample size & decision"),
    ]
    for sid, top, aos, m, tier, diff, vis, scf in sec_b:
        slots.append(
            ItemSlotSpec(
                slot_id=sid,
                topic_area=top,
                aos_label=aos,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=m,
                target_tier=tier,
                target_difficulty=diff,  # type: ignore[arg-type]
                visual_kind=vis,  # type: ignore[arg-type]
                scaffolding_note=scf,
            )
        )
    return ExamBlueprintSpec(
        track_id="vce_mm_exam2",
        title="VCE Mathematical Methods — Sample Examination 2",
        subtitle="CAS Technology & Bound Reference Permitted · Writing time 120 minutes · 80 Marks (Sec A 20 + Sec B 60)",
        grade_level="VCE Year 12 Mathematical Methods",
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        target_total_marks=80,
        target_duration_minutes=120,
        min_diagram_or_table_count=4,
        min_high_discrimination_count=2,
        target_easy_share=0.31,
        target_medium_share=0.45,
        target_hard_share=0.24,
        slots=slots,
    )


def _sm_comprehensive_spec() -> ExamBlueprintSpec:
    slots = [
        ItemSlotSpec(slot_id="SM-Q1", topic_area="Complex Numbers & Polar/Argand Geometry", aos_label="AOS 1: Discrete/Complex Numbers", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="easy", visual_kind="argand_circle", scaffolding_note="(a) polar/Argand locus; (b) geometric max/min distance"),
        ItemSlotSpec(slot_id="SM-Q2", topic_area="de Moivre's Theorem & Polynomial Roots over C", aos_label="AOS 1: Complex Numbers", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="medium", scaffolding_note="(a) nth roots in polar form; (b) conjugate pairs & factorisation"),
        ItemSlotSpec(slot_id="SM-Q3", topic_area="3D Vectors, Dot Product & Vector Resolute", aos_label="AOS 4: Vectors", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="easy", scaffolding_note="(a) scalar/vector resolute; (b) perpendicularity parameter & triangle area"),
        ItemSlotSpec(slot_id="SM-Q4", topic_area="Integration by Substitution / Partial Fractions", aos_label="AOS 3: Calculus", question_type=QuestionType.SHORT_ANSWER, marks=4, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="medium", visual_kind="shaded_area", scaffolding_note="Exact definite integral using u-substitution or partial fractions"),
        ItemSlotSpec(slot_id="SM-Q5", topic_area="First-Order Differential Equations & Separation", aos_label="AOS 3: Calculus & Differential Equations", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="medium", scaffolding_note="(a) separate & solve implicitly; (b) apply IVP and long-term asymptote"),
        ItemSlotSpec(slot_id="SM-Q6", topic_area="Kinematics & Rectilinear Differential Modelling", aos_label="AOS 3: Kinematics & Calculus", question_type=QuestionType.EXTENDED_RESPONSE, marks=6, target_tier=InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE, target_difficulty="hard", visual_kind="function_plot", scaffolding_note="(a) express a = v dv/dx; (b) terminal/limiting speed proof & displacement"),
        ItemSlotSpec(slot_id="SM-Q7", topic_area="Normal Hypothesis Testing & Type I/II Error", aos_label="AOS 5: Data Analysis & Inference", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.VCE_FORMAL_EXAM, target_difficulty="medium", visual_kind="normal_curve", scaffolding_note="(a) p-value / rejection region; (b) conclusion in context"),
        ItemSlotSpec(slot_id="SM-Q8", topic_area="Proof by Mathematical Induction / Vectors Proof", aos_label="AOS 2: Logic & Proof", question_type=QuestionType.EXTENDED_RESPONSE, marks=6, target_tier=InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE, target_difficulty="hard", scaffolding_note="(a) base & inductive hypothesis; (b) rigorous proof step or geometric extension"),
    ]
    return ExamBlueprintSpec(
        track_id="vce_sm_comprehensive",
        title="VCE Specialist Mathematics — Comprehensive Sample Examination",
        subtitle="CAS & Bound Reference Permitted · Reading time 10 minutes · Writing time 60 minutes · 40 Marks",
        grade_level="VCE Year 12 Specialist Mathematics",
        subject=Subject.SPECIALIST_MATHEMATICS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        target_total_marks=40,
        target_duration_minutes=60,
        min_diagram_or_table_count=3,
        min_high_discrimination_count=2,
        target_easy_share=0.42,
        target_medium_share=0.47,
        target_hard_share=0.11,
        slots=slots,
    )


def _k12_year7_spec() -> ExamBlueprintSpec:
    slots = [
        ItemSlotSpec(slot_id="Y7-Q1", topic_area="Equivalent Fractions & Mixed Number Operations", aos_label="Number & Algebra", question_type=QuestionType.SHORT_ANSWER, marks=2, target_tier=InstructionalContextTier.FOUNDATIONAL_PRACTICE, target_difficulty="easy"),
        ItemSlotSpec(slot_id="Y7-Q2", topic_area="Percentages & Discounts Context", aos_label="Number & Algebra", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, target_tier=InstructionalContextTier.FOUNDATIONAL_PRACTICE, target_difficulty="easy"),
        ItemSlotSpec(slot_id="Y7-Q3", topic_area="Simplifying Ratios & Proportional Sharing", aos_label="Number & Algebra", question_type=QuestionType.SHORT_ANSWER, marks=3, target_tier=InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION, target_difficulty="medium"),
        ItemSlotSpec(slot_id="Y7-Q4", topic_area="One-Step & Two-Step Linear Equations", aos_label="Number & Algebra", question_type=QuestionType.SHORT_ANSWER, marks=2, target_tier=InstructionalContextTier.FOUNDATIONAL_PRACTICE, target_difficulty="easy"),
        ItemSlotSpec(slot_id="Y7-Q5", topic_area="Perimeter & Area of Triangles & Composite Shapes", aos_label="Measurement & Geometry", question_type=QuestionType.EXTENDED_RESPONSE, marks=3, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium", visual_kind="right_triangle"),
        ItemSlotSpec(slot_id="Y7-Q6", topic_area="Angles on Parallel Lines & Straight Lines", aos_label="Measurement & Geometry", question_type=QuestionType.SHORT_ANSWER, marks=3, target_tier=InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION, target_difficulty="medium"),
        ItemSlotSpec(slot_id="Y7-Q7", topic_area="Summary Statistics (Mean, Median, Mode) from Table", aos_label="Statistics & Probability", question_type=QuestionType.EXTENDED_RESPONSE, marks=3, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium", visual_kind="data_table"),
        ItemSlotSpec(slot_id="Y7-Q8", topic_area="Multi-Step School Canteen Budgeting Investigation", aos_label="Number & Problem Solving", question_type=QuestionType.EXTENDED_RESPONSE, marks=3, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="hard"),
    ]
    return ExamBlueprintSpec(
        track_id="k12_year7",
        title="Year 7 Mathematics — Core Skills & Problem-Solving Practice Paper",
        subtitle="Australian Curriculum / Victorian Curriculum Year 7 · 30 Minutes · 20 Marks",
        grade_level="Year 7",
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        target_total_marks=20,
        target_duration_minutes=30,
        min_diagram_or_table_count=2,
        min_high_discrimination_count=0,
        target_easy_share=0.50,
        target_medium_share=0.38,
        target_hard_share=0.12,
        slots=slots,
    )


def _k12_year9_spec() -> ExamBlueprintSpec:
    slots = [
        ItemSlotSpec(slot_id="Y9-Q1", topic_area="Linear Equations & Algebraic Fractions", aos_label="Number & Algebra", question_type=QuestionType.SHORT_ANSWER, marks=3, target_tier=InstructionalContextTier.FOUNDATIONAL_PRACTICE, target_difficulty="easy"),
        ItemSlotSpec(slot_id="Y9-Q2", topic_area="Gradient, Midpoint & Equation of Line", aos_label="Linear & Coordinate Geometry", question_type=QuestionType.EXTENDED_RESPONSE, marks=3, target_tier=InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION, target_difficulty="medium", visual_kind="function_plot"),
        ItemSlotSpec(slot_id="Y9-Q3", topic_area="Index Laws & Scientific Notation", aos_label="Number & Algebra", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, target_tier=InstructionalContextTier.FOUNDATIONAL_PRACTICE, target_difficulty="easy"),
        ItemSlotSpec(slot_id="Y9-Q4", topic_area="Expanding Binomials & Monic Quadratic Factorisation", aos_label="Number & Algebra", question_type=QuestionType.SHORT_ANSWER, marks=3, target_tier=InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION, target_difficulty="medium"),
        ItemSlotSpec(slot_id="Y9-Q5", topic_area="Pythagoras Theorem & Right-Triangle Trigonometry", aos_label="Measurement & Geometry", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium", visual_kind="right_triangle"),
        ItemSlotSpec(slot_id="Y9-Q6", topic_area="Surface Area & Volume of Prisms / Cylinders", aos_label="Measurement & Geometry", question_type=QuestionType.SHORT_ANSWER, marks=4, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium"),
        ItemSlotSpec(slot_id="Y9-Q7", topic_area="Two-Way Table Conditional Probability", aos_label="Statistics & Probability", question_type=QuestionType.EXTENDED_RESPONSE, marks=3, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium", visual_kind="data_table"),
        ItemSlotSpec(slot_id="Y9-Q8", topic_area="Financial & Geometric Extension Challenge", aos_label="Problem Solving", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE, target_difficulty="hard"),
    ]
    return ExamBlueprintSpec(
        track_id="k12_year9",
        title="Year 9 Mathematics — Algebraic Fluency & Geometric Applications Paper",
        subtitle="Victorian Curriculum Year 9 · Scientific Calculator Permitted · 35 Minutes · 25 Marks",
        grade_level="Year 9",
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        target_total_marks=25,
        target_duration_minutes=35,
        min_diagram_or_table_count=3,
        min_high_discrimination_count=1,
        target_easy_share=0.38,
        target_medium_share=0.50,
        target_hard_share=0.12,
        slots=slots,
    )


def _k12_year10_spec() -> ExamBlueprintSpec:
    slots = [
        ItemSlotSpec(slot_id="Y10-Q1", topic_area="Surds & Rationalising Denominators", aos_label="Number & Algebra", question_type=QuestionType.SHORT_ANSWER, marks=3, target_tier=InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION, target_difficulty="easy"),
        ItemSlotSpec(slot_id="Y10-Q2", topic_area="Simultaneous Linear Systems & Applications", aos_label="Number & Algebra", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium"),
        ItemSlotSpec(slot_id="Y10-Q3", topic_area="Quadratic Formula & Discriminant Criterion", aos_label="Number & Algebra", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, target_tier=InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION, target_difficulty="easy"),
        ItemSlotSpec(slot_id="Y10-Q4", topic_area="Parabola Vertex, Intercepts & Graph Features", aos_label="Functions & Graphs", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium", visual_kind="function_plot"),
        ItemSlotSpec(slot_id="Y10-Q5", topic_area="Exponential Growth & Compound Interest Modelling", aos_label="Number & Algebra", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium"),
        ItemSlotSpec(slot_id="Y10-Q6", topic_area="Angle of Elevation & Bearings Trigonometry", aos_label="Measurement & Geometry", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium", visual_kind="right_triangle"),
        ItemSlotSpec(slot_id="Y10-Q7", topic_area="Grouped Data Table, Median & IQR / Probability", aos_label="Statistics & Probability", question_type=QuestionType.EXTENDED_RESPONSE, marks=4, target_tier=InstructionalContextTier.INTEGRATED_APPLICATION, target_difficulty="medium", visual_kind="data_table"),
        ItemSlotSpec(slot_id="Y10-Q8", topic_area="Non-Monic Quadratic & Area Extension Problem", aos_label="Functions & Extension", question_type=QuestionType.EXTENDED_RESPONSE, marks=5, target_tier=InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE, target_difficulty="hard"),
    ]
    return ExamBlueprintSpec(
        track_id="k12_year10",
        title="Year 10 Mathematics (Pre-Methods Pathway) — Comprehensive Practice Examination",
        subtitle="Victorian Curriculum Year 10 · 45 Minutes · 30 Marks",
        grade_level="Year 10",
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        target_total_marks=30,
        target_duration_minutes=45,
        min_diagram_or_table_count=3,
        min_high_discrimination_count=1,
        target_easy_share=0.25,
        target_medium_share=0.62,
        target_hard_share=0.13,
        slots=slots,
    )


EXAM_STUDIO_SPECS: dict[str, ExamBlueprintSpec] = {
    "vce_mm_exam1": _mm_exam1_spec(),
    "vce_mm_exam2": _mm_exam2_spec(),
    "vce_sm_comprehensive": _sm_comprehensive_spec(),
    "k12_year7": _k12_year7_spec(),
    "k12_year9": _k12_year9_spec(),
    "k12_year10": _k12_year10_spec(),
}

"""Source-Attributed Official VCAA 2023-2027 Versioned Exam Specifications for All 4 VCE Mathematics Subjects."""

from __future__ import annotations

from enum import StrEnum

from mie.data.schemas import StrictModel, Subject
from mie.vcaa import ExamMode


class AssemblyPurpose(StrEnum):
    FULL_EXAM_1 = "full_exam_1"
    FULL_EXAM_2 = "full_exam_2"
    TOPIC_SPECIALIST = "topic_specialist"
    COMPREHENSIVE_DIAGNOSTIC = "comprehensive_diagnostic"
    STAGE_DIFFICULTY_PRACTICE = "stage_difficulty_practice"


class OfficialVCAAExamSpec(StrictModel):
    subject: Subject
    exam_mode: ExamMode
    study_design_period: str = "2023-2027"
    spec_version: str = "VCAA-SD-2023-2027"
    source_ref: str
    reading_minutes: int = 15
    writing_minutes: int
    total_marks: int
    cas_permitted: bool
    formula_sheet_provided: bool = True
    section_a_mc_count: int = 0
    section_a_mc_marks: int = 0
    section_b_written_marks: int = 0
    default_topic_sequence: list[tuple[str, int]]


OFFICIAL_VCAA_EXAM_SPECS: dict[tuple[Subject, ExamMode], OfficialVCAAExamSpec] = {
    (Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE): OfficialVCAAExamSpec(
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        source_ref="VCAA Mathematical Methods Study Design 2023-2027, Examination 1 (Tech-Free, 40m / 60+15min)",
        writing_minutes=60,
        total_marks=40,
        cas_permitted=False,
        section_a_mc_count=0,
        section_a_mc_marks=0,
        section_b_written_marks=40,
        default_topic_sequence=[
            ("Functions, relations and graphs", 3),
            ("Algebra, number and structure", 3),
            ("Calculus: differentiation", 4),
            ("Calculus: anti-differentiation and integration", 4),
            ("Probability: discrete random variables", 4),
            ("Calculus: differentiation", 5),
            ("Calculus: anti-differentiation and integration", 5),
            ("Functions, relations and graphs", 6),
            ("Probability: continuous random variables", 6),
        ],
    ),
    (Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_2_CAS_ACTIVE): OfficialVCAAExamSpec(
        subject=Subject.MATHEMATICAL_METHODS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        source_ref="VCAA Mathematical Methods Study Design 2023-2027, Examination 2 (CAS Active, 80m / 120+15min)",
        writing_minutes=120,
        total_marks=80,
        cas_permitted=True,
        section_a_mc_count=20,
        section_a_mc_marks=20,
        section_b_written_marks=60,
        default_topic_sequence=[
            ("Functions, relations and graphs", 12),
            ("Algebra, number and structure", 8),
            ("Calculus: differentiation", 14),
            ("Calculus: anti-differentiation and integration", 14),
            ("Probability: continuous random variables", 12),
        ],
    ),
    (Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE): OfficialVCAAExamSpec(
        subject=Subject.SPECIALIST_MATHEMATICS,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        source_ref="VCAA Specialist Mathematics Study Design 2023-2027, Examination 1 (Tech-Free, 40m / 60+15min)",
        writing_minutes=60,
        total_marks=40,
        cas_permitted=False,
        section_a_mc_count=0,
        section_a_mc_marks=0,
        section_b_written_marks=40,
        default_topic_sequence=[
            ("Complex numbers", 4),
            ("Vectors", 4),
            ("Differential equations", 5),
            ("Differential calculus and integral calculus", 5),
            ("Complex numbers", 5),
            ("Differential equations", 6),
            ("Kinematics: rectilinear motion", 5),
            ("Vectors", 6),
        ],
    ),
    (Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE): OfficialVCAAExamSpec(
        subject=Subject.SPECIALIST_MATHEMATICS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        source_ref="VCAA Specialist Mathematics Study Design 2023-2027, Examination 2 (CAS Active, 80m / 120+15min)",
        writing_minutes=120,
        total_marks=80,
        cas_permitted=True,
        section_a_mc_count=20,
        section_a_mc_marks=20,
        section_b_written_marks=60,
        default_topic_sequence=[
            ("Complex numbers", 14),
            ("Vectors", 14),
            ("Differential equations", 16),
            ("Differential calculus and integral calculus", 16),
        ],
    ),
    (Subject.GENERAL_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE): OfficialVCAAExamSpec(
        subject=Subject.GENERAL_MATHEMATICS,
        exam_mode=ExamMode.EXAM_1_TECH_FREE,
        source_ref="VCAA General Mathematics Study Design 2023-2027, Examination 1 (40 MC / 90+15min, CAS Active)",
        writing_minutes=90,
        total_marks=40,
        cas_permitted=True,
        section_a_mc_count=40,
        section_a_mc_marks=40,
        section_b_written_marks=0,
        default_topic_sequence=[
            ("Transition matrices", 10),
            ("Reducing balance loans", 10),
            ("Investigating association between two variables", 10),
            ("Graphs and networks", 10),
        ],
    ),
    (Subject.GENERAL_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE): OfficialVCAAExamSpec(
        subject=Subject.GENERAL_MATHEMATICS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        source_ref="VCAA General Mathematics Study Design 2023-2027, Examination 2 (60m Written / 90+15min, CAS Active)",
        writing_minutes=90,
        total_marks=60,
        cas_permitted=True,
        section_a_mc_count=0,
        section_a_mc_marks=0,
        section_b_written_marks=60,
        default_topic_sequence=[
            ("Transition matrices", 15),
            ("Reducing balance loans", 15),
            ("Investigating association between two variables", 15),
            ("Graphs and networks", 15),
        ],
    ),
    (Subject.FOUNDATION_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE): OfficialVCAAExamSpec(
        subject=Subject.FOUNDATION_MATHEMATICS,
        exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
        source_ref="VCAA Foundation Mathematics Study Design 2023-2027, Written Examination (80m / 120+15min, Calculator)",
        writing_minutes=120,
        total_marks=80,
        cas_permitted=True,
        section_a_mc_count=20,
        section_a_mc_marks=20,
        section_b_written_marks=60,
        default_topic_sequence=[
            ("Financial and consumer mathematics", 20),
            ("Space and measurement", 20),
            ("Data analysis, probability and statistics", 20),
        ],
    ),
}


def get_official_vcaa_spec(subject: Subject, exam_mode: ExamMode) -> OfficialVCAAExamSpec:
    spec = OFFICIAL_VCAA_EXAM_SPECS.get((subject, exam_mode))
    if spec is not None:
        return spec
    if subject == Subject.FOUNDATION_MATHEMATICS:
        return OFFICIAL_VCAA_EXAM_SPECS[(Subject.FOUNDATION_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE)]
    return OFFICIAL_VCAA_EXAM_SPECS[(Subject.MATHEMATICAL_METHODS, exam_mode)]

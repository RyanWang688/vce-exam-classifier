"""Phase X PEDAGOGY FRONTIER: Teacher-Grade 10-Dimension Pedagogical & Instructional Tier Evaluator."""

from __future__ import annotations

import re
import time
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from mie.data.schemas import QuestionType, StrictModel, Subject
from mie.prometheus.runtime import LocalFoundationClient
from mie.prometheus.solver import _extract_json_payload
from mie.sapience.world_model import AnonymousStudentProblem
from mie.sophia.exam_evaluator import CasSolvabilityCheckResult, CasSolvabilityPrecheck
from mie.vcaa.intelligence import ExamMode


class InstructionalContextTier(StrEnum):
    """Five real-world Australian K-12 & VCE instructional contexts."""

    FOUNDATIONAL_PRACTICE = "foundational_practice"
    SINGLE_CONCEPT_CONSOLIDATION = "single_concept_consolidation"
    INTEGRATED_APPLICATION = "integrated_application"
    VCE_FORMAL_EXAM = "vce_formal_exam"
    HIGH_DISCRIMINATION_CHALLENGE = "high_discrimination_challenge"


class TenDimScores(StrictModel):
    """Ten explicit teacher-grade pedagogical quality dimensions (0.0 .. 5.0 each)."""

    curriculum_alignment: float = Field(default=3.5, ge=0.0, le=5.0)
    mathematical_validity: float = Field(default=4.0, ge=0.0, le=5.0)
    cognitive_demand: float = Field(default=3.0, ge=0.0, le=5.0)
    educational_value: float = Field(default=3.0, ge=0.0, le=5.0)
    distractor_quality: float = Field(default=3.5, ge=0.0, le=5.0)
    question_discrimination: float = Field(default=3.0, ge=0.0, le=5.0)
    mark_allocation: float = Field(default=3.5, ge=0.0, le=5.0)
    scaffolding_quality: float = Field(default=3.5, ge=0.0, le=5.0)
    exam_authenticity: float = Field(default=3.0, ge=0.0, le=5.0)
    age_appropriateness: float = Field(default=4.0, ge=0.0, le=5.0)

    def overall_mean(self) -> float:
        vals = [
            self.curriculum_alignment,
            self.mathematical_validity,
            self.cognitive_demand,
            self.educational_value,
            self.distractor_quality,
            self.question_discrimination,
            self.mark_allocation,
            self.scaffolding_quality,
            self.exam_authenticity,
            self.age_appropriateness,
        ]
        return round(sum(vals) / len(vals), 3)


class TenDimPedagogicalReport(StrictModel):
    """Teacher-grade assessment separating mathematical validity from pedagogical publishability."""

    problem_id: str
    target_grade_or_level: str
    intended_tier: InstructionalContextTier
    predicted_tier: InstructionalContextTier
    mathematically_valid: bool
    pedagogically_acceptable: bool
    verdict: Literal[
        "publishable",
        "revision_required",
        "rejected_pedagogical_defect",
        "rejected_math_defect",
    ]
    scores: TenDimScores
    overall_score: float = Field(..., ge=0.0, le=5.0)
    cas_check: CasSolvabilityCheckResult
    pedagogical_defects: list[str] = Field(default_factory=list)
    revision_suggestions: list[str] = Field(default_factory=list)
    teacher_rationale: str = ""
    model_used: str = "deterministic-pedagogy-hybrid"
    latency_ms: float = 0.0


def _check_year_level_bounds(text: str, grade_level: str) -> tuple[bool, str | None]:
    """Detect K-12 age/syllabus mismatches (e.g., calculus/conjugate surds in Year 7)."""
    low_g = grade_level.lower()
    low_t = text.lower()
    m = re.search(r"year\s*(\d+)", low_g)
    if not m:
        return False, None
    yr = int(m.group(1))
    if yr <= 8 and re.search(r"(differentiate|derivative|gradient\s+of|tangent|rate\s+of\s+change|\\int|integral|logarithm|\\ln\b|\\log|e\^|\\exp|\\sin|\\cos|\\tan|binomial\s+distribution|normal\s+distribution|complex\s+number|argand|matrix\s+inverse)", low_t):
        return True, f"Age-inappropriate senior mathematics concept (calculus/exp/log/trig/matrices) appears in {grade_level} item."
    if yr <= 9 and re.search(r"(differentiate|derivative|gradient\s+of|\\int|integral|e\^|\\ln\b|\\log|argand|de\s+moivre|chain\s+rule|normal\s+distribution)", low_t):
        return True, f"Senior calculus/exponential/log topic appears prematurely in {grade_level}."
    if yr <= 10 and re.search(r"(argand|de\s+moivre|differential\s+equation|euler'?s\s+method|continuous\s+random\s+variable)", low_t):
        return True, f"Senior VCE Year 11-12 content exceeds {grade_level} syllabus expectations."
    return False, None


def _check_mc_distractor_traps(problem: AnonymousStudentProblem) -> tuple[list[str], float]:
    """Audit multiple-choice distractors for triviality, duplicates, or unit mismatches."""
    defects: list[str] = []
    penalty = 0.0
    if problem.question_type != QuestionType.MULTIPLE_CHOICE or not problem.options:
        return defects, penalty
    texts = [re.sub(r"^[a-e][.)]\s*", "", str(o or "").strip().lower()) for o in problem.options]
    if len(texts) < 4:
        defects.append(f"Insufficient MC options ({len(texts)} found; standard format expects 4-5).")
        penalty += 1.5
    normed = [re.sub(r"\s+|\$", "", t) for t in texts if t]
    if len(set(normed)) < len(normed):
        defects.append("Duplicate or mathematically identical MC distractors detected.")
        penalty += 2.2
    if any(t in ("none of the above", "all of the above", "cannot be determined", "banana", "apple", "invalid") for t in texts):
        defects.append("Low-quality filler distractor ('none/all of the above' or non-mathematical option) lacks diagnostic misconception value.")
        penalty += 1.6
    # Detect absurd sign/unit/format outliers: e.g., numeric option 1000x larger or obvious sign mismatch with positive area/length
    nums: list[float] = []
    for t in normed:
        if re.fullmatch(r"-?\d+(?:\.\d+)?", t):
            nums.append(float(t))
    if len(nums) >= 3:
        pos = [abs(x) for x in nums if x != 0]
        if pos and max(pos) / max(1e-6, min(pos)) >= 100.0:
            defects.append("Implausible distractor magnitude spread (>=100x outlier) makes eliminating wrong choices trivial.")
            penalty += 1.4
    if ("area" in (problem.stem or "").lower() or "probability" in (problem.stem or "").lower()) and any(x < 0 for x in nums):
        defects.append("Implausible negative distractor for an inherently non-negative quantity (area/probability) weakens discrimination.")
        penalty += 1.5
    return defects, penalty


def _check_mark_and_scaffolding_traps(problem: AnonymousStudentProblem, grade_level: str) -> tuple[list[str], float, float]:
    """Detect disproportionate mark allocation, show-that traps, and missing scaffolding."""
    defects: list[str] = []
    mark_pen = 0.0
    scaff_pen = 0.0
    full = (problem.stem or "") + "\n" + "\n".join(p.text for p in problem.parts)
    low = full.lower()
    marks = max(1, problem.marks)
    n_parts = len(problem.parts)

    # Trivial 1-step arithmetic carrying >= 4 marks (classic mark bloat)
    is_trivial = (
        marks >= 4
        and n_parts <= 1
        and len(full) < 160
        and not re.search(r"(\\int|\\frac\{d|differentiate|sketch|prove|show|normal|binomial|matrix|complex|vector|system|parameter)", low)
    )
    if is_trivial:
        defects.append(f"Disproportionate mark allocation: {marks} marks assigned to a single-step routine calculation.")
        mark_pen += 2.6

    # Under-marked heavy multi-part synthesis
    if n_parts >= 4 and marks < n_parts:
        defects.append(f"Under-allocated marks: {marks} total marks across {n_parts} parts (< 1 mark/part).")
        mark_pen += 2.0

    # Unscaffolded huge jump without intermediate steps in extended response or K-12
    if marks >= 8 and n_parts <= 1 and ("extended" in problem.question_type.value.lower() or "year" in grade_level.lower()):
        defects.append(f"Missing instructional scaffolding: {marks}-mark multi-stage problem offers zero intermediate sub-parts.")
        scaff_pen += 2.0

    # Circular / leaky "Show that X = answer; hence find X" flaw or trivial plug-in show-that
    if re.search(r"show\s+that.*hence\s+find\s+the\s+same", low):
        defects.append("Circular 'Show that ... hence find' prompt leaves the target quantity redundant.")
        scaff_pen += 2.0

    # Tedious high-precision rounding in VCE Tech-Free / early Year level
    if ("year 7" in grade_level.lower() or "year 8" in grade_level.lower()) and re.search(r"\b(5|6)\s+decimal\s+places|e\^\{?[0-9.]+\}?.*correct\s+to\s+[4-9]\s+decimal", low):
        defects.append("Pedagogically unauthentic manual computation burden (excessive decimal precision without technology).")
        scaff_pen += 1.6

    # Zero-variation pure drill disguised as formal/application (>= 12 marks repeating same trivial form or sterile drill)
    if "differentiate x^" in low and marks >= 5 and n_parts <= 1:
        defects.append("Trivial power-rule drill over-weighted with exam-level marks.")
        mark_pen += 2.2

    return defects, mark_pen, scaff_pen


def _deterministic_tier_classify(problem: AnonymousStudentProblem, grade_level: str) -> InstructionalContextTier:
    full = (problem.stem or "") + "\n" + "\n".join(p.text for p in problem.parts)
    low = full.lower()
    if any(w in grade_level.lower() for w in ("year 7", "year 8", "year 9")) and problem.marks <= 3:
        if len(problem.parts) <= 1 and not re.search(r"(application|modelling|word|rate|graph|bearings)", low):
            return InstructionalContextTier.FOUNDATIONAL_PRACTICE
        return InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION
    if re.search(r"(prove\s+that|show\s+that.*for\s+all|general\s+case|parameter|no\s+solution|unique\s+solution)", low) and problem.marks >= 4:
        if "specialist" in problem.subject.value.lower() or problem.marks >= 6:
            return InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE
    if ("vce" in grade_level.lower() or "year 12" in grade_level.lower()) and (problem.marks >= 3 or problem.question_type != QuestionType.SHORT_ANSWER or len(problem.parts) >= 2):
        if len(problem.parts) >= 2 or problem.question_type == QuestionType.MULTIPLE_CHOICE:
            return InstructionalContextTier.VCE_FORMAL_EXAM
    if re.search(r"(area|tangent|rate|distance|bearing|height|cost|population|tank|pendulum|depth)", low):
        return InstructionalContextTier.INTEGRATED_APPLICATION
    if len(problem.parts) <= 1 and problem.marks <= 2:
        return InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION
    return InstructionalContextTier.VCE_FORMAL_EXAM


class TeacherGradePedagogyEvaluator:
    """10-Dimension professional teacher evaluation proving `math_valid != pedagogically_acceptable`."""

    def __init__(
        self,
        client: LocalFoundationClient | None = None,
        *,
        precheck: CasSolvabilityPrecheck | None = None,
    ) -> None:
        self.client = client
        self.precheck = precheck or CasSolvabilityPrecheck()

    def evaluate(
        self,
        problem: AnonymousStudentProblem,
        *,
        grade_level: str = "VCE Year 12 Mathematical Methods",
        intended_tier: InstructionalContextTier = InstructionalContextTier.VCE_FORMAL_EXAM,
        exam_mode: ExamMode | None = ExamMode.EXAM_1_TECH_FREE,
        image_paths: list[Path] | None = None,
    ) -> TenDimPedagogicalReport:
        """Score all 10 educational dimensions, classify instructional tier, and guard publishability."""
        t0 = time.perf_counter()
        full = (problem.stem or "") + "\n" + "\n".join(p.text for p in problem.parts)

        # 1. Deterministic Mathematical & Syllabus Guards (SymPy + VCAA/K-12)
        cas = self.precheck.check(problem, exam_mode=exam_mode)
        # Skip VCE MM out-of-syllabus guard if specifically targeting Specialist Math or K-12 non-MM
        if problem.subject == Subject.SPECIALIST_MATHEMATICS and cas.out_of_syllabus_detected:
            filtered_notes = [n for n in cas.notes if "Mathematical Methods Study Design" not in n]
            has_other_block = cas.improper_pdf_divergent or cas.empty_domain_detected
            cas = CasSolvabilityCheckResult(
                solvable_status="blocking_defect" if has_other_block else ("minor_warning" if cas.tech_free_decimal_conflict else "solvable"),
                improper_pdf_divergent=cas.improper_pdf_divergent,
                empty_domain_detected=cas.empty_domain_detected,
                tech_free_decimal_conflict=cas.tech_free_decimal_conflict,
                out_of_syllabus_detected=False,
                notes=filtered_notes,
            )

        math_valid = cas.solvable_status != "blocking_defect" or (cas.out_of_syllabus_detected and not cas.improper_pdf_divergent and not cas.empty_domain_detected)
        if cas.improper_pdf_divergent or cas.empty_domain_detected:
            math_valid = False

        ped_defects: list[str] = list(cas.notes)
        yr_bad, yr_msg = _check_year_level_bounds(full, grade_level)
        if yr_bad and yr_msg:
            ped_defects.append(yr_msg)

        mc_defects, mc_pen = _check_mc_distractor_traps(problem)
        ped_defects.extend(mc_defects)

        ms_defects, mark_pen, scaff_pen = _check_mark_and_scaffolding_traps(problem, grade_level)
        ped_defects.extend(ms_defects)

        # 2. Local Teacher/Psychometric LLM Assessment across all 10 dimensions + 5 tiers
        llm_data: dict[str, Any] = {}
        if self.client is not None:
            parts_s = "\n".join(f"- ({p.label}) [{p.marks}m]: {p.text}" for p in problem.parts)
            opts_s = "\n".join(f"  {o}" for o in problem.options)
            tier_list = ", ".join(t.value for t in InstructionalContextTier)
            prompt = (
                "You are an experienced Australian Chief Examiner & Head of Mathematics evaluating whether a question is "
                "genuinely fit for classroom teaching or formal VCAA assessment.\n"
                "CRITICAL: Do NOT equate mathematically correct calculations with high pedagogical quality. Catch mark inflation, "
                "trivial/duplicate MC distractors, missing scaffolding, tedious non-CAS decimals, unauthentic word problems, and grade mismatches.\n\n"
                f"Target Level: {grade_level}\n"
                f"Subject: {problem.subject.value} | Format: {problem.question_type.value} | Marks: {problem.marks}\n"
                f"Stem: {problem.stem.strip()}\n"
                f"{parts_s}\n{opts_s}\n\n"
                f"Score all 10 dimensions on 0.0..5.0 and classify instructional_tier into EXACTLY ONE of: [{tier_list}].\n"
                + (
                    "Note: This is NOT multiple-choice; do NOT cite missing distractors as a defect and score distractor_quality >= 4.2.\n"
                    if problem.question_type != QuestionType.MULTIPLE_CHOICE
                    else ""
                )
                + "Output ONLY strict JSON:\n"
                "{\n"
                '  "curriculum_alignment": 0..5,\n'
                '  "mathematical_validity": 0..5,\n'
                '  "cognitive_demand": 0..5,\n'
                '  "educational_value": 0..5,\n'
                '  "distractor_quality": 0..5,\n'
                '  "question_discrimination": 0..5,\n'
                '  "mark_allocation": 0..5,\n'
                '  "scaffolding_quality": 0..5,\n'
                '  "exam_authenticity": 0..5,\n'
                '  "age_appropriateness": 0..5,\n'
                '  "instructional_tier": "<tier>",\n'
                '  "pedagogically_acceptable": true|false,\n'
                '  "defects": ["..."],\n'
                '  "revisions": ["..."],\n'
                '  "rationale": "<concise teacher evaluation>"\n'
                "}"
            )
            res = self.client.chat(
                prompt,
                system_prompt="You are a rigorous K-12 & VCE Mathematics Head of Department. Return ONLY strict valid JSON.",
                image_paths=image_paths,
                enable_thinking=False if self.client.spec.supports_thinking else None,
                temperature=0.0,
                max_tokens=520,
            )
            llm_data = _extract_json_payload(res.content) or {}

        def _s(k: str, default: float) -> float:
            try:
                return round(min(5.0, max(0.0, float(llm_data.get(k, default)))), 2)
            except Exception:
                return default

        has_llm = bool(llm_data)
        sc = TenDimScores(
            curriculum_alignment=max(0.5 if cas.out_of_syllabus_detected or yr_bad else 0.0, min(1.5 if (cas.out_of_syllabus_detected or yr_bad) else 5.0, _s("curriculum_alignment", 4.1))),
            mathematical_validity=0.5 if not math_valid else _s("mathematical_validity", 4.5),
            cognitive_demand=_s("cognitive_demand", 3.4 if problem.marks >= 3 else 2.6),
            educational_value=min(2.0 if (mark_pen >= 2.0 or mc_pen >= 2.0 or scaff_pen >= 2.0) else 5.0, _s("educational_value", 3.8)),
            distractor_quality=(
                4.5
                if problem.question_type != QuestionType.MULTIPLE_CHOICE
                else max(0.0, min(5.0 - mc_pen, _s("distractor_quality", 4.2)))
            ),
            question_discrimination=max(0.0, min(2.0 if mc_pen >= 1.5 or mark_pen >= 2.0 else 5.0, _s("question_discrimination", 3.6))),
            mark_allocation=max(0.0, min(5.0 - mark_pen, _s("mark_allocation", 4.1))),
            scaffolding_quality=max(0.0, min(5.0 - scaff_pen, _s("scaffolding_quality", 4.0))),
            exam_authenticity=min(1.5 if cas.tech_free_decimal_conflict else 5.0, _s("exam_authenticity", 3.9)),
            age_appropriateness=1.0 if yr_bad else _s("age_appropriateness", 4.4),
        )

        for d_txt in llm_data.get("defects") or []:
            ds = str(d_txt).strip()
            if not ds:
                continue
            if problem.question_type != QuestionType.MULTIPLE_CHOICE and "distractor" in ds.lower():
                continue
            if ds not in ped_defects:
                ped_defects.append(ds)
        revisions = [str(x).strip() for x in (llm_data.get("revisions") or []) if str(x).strip()][:5]

        det_tier = _deterministic_tier_classify(problem, grade_level)
        raw_tier = str(llm_data.get("instructional_tier") or "").strip().lower()
        pred_tier = det_tier
        for t in InstructionalContextTier:
            if raw_tier == t.value:
                pred_tier = t
                break

        # Enforce hard pedagogical defect rejection even if LLM scores kindly
        hard_ped_fail = (
            yr_bad
            or cas.out_of_syllabus_detected
            or mc_pen >= 1.5
            or mark_pen >= 2.0
            or scaff_pen >= 2.0
            or sc.curriculum_alignment < 2.2
            or sc.age_appropriateness < 2.2
            or sc.mark_allocation < 2.2
            or sc.distractor_quality < 2.2
        )
        llm_accept = bool(llm_data.get("pedagogically_acceptable", True)) if has_llm else True
        ped_ok = math_valid and (not hard_ped_fail) and llm_accept and sc.overall_mean() >= 3.2

        verdict: Literal["publishable", "revision_required", "rejected_pedagogical_defect", "rejected_math_defect"]
        if not math_valid:
            verdict = "rejected_math_defect"
        elif hard_ped_fail or (not llm_accept and sc.overall_mean() < 3.0):
            verdict = "rejected_pedagogical_defect"
        elif not ped_ok or cas.tech_free_decimal_conflict or sc.overall_mean() < 3.6:
            verdict = "revision_required"
        else:
            verdict = "publishable"

        if not revisions and verdict != "publishable":
            revisions = ["Revise mark allocation, distractor diagnostics, or scaffolding per noted pedagogical defects and re-submit for NEXUS audit."]

        rationale = str(llm_data.get("rationale") or "").strip()
        if not rationale:
            rationale = (
                f"Verdict={verdict} (overall={sc.overall_mean():.2f}/5.0, math_valid={math_valid}, "
                f"tier={pred_tier.value}); defects={len(ped_defects)}."
            )

        return TenDimPedagogicalReport(
            problem_id=problem.problem_id,
            target_grade_or_level=grade_level,
            intended_tier=intended_tier,
            predicted_tier=pred_tier,
            mathematically_valid=math_valid,
            pedagogically_acceptable=ped_ok,
            verdict=verdict,
            scores=sc,
            overall_score=sc.overall_mean(),
            cas_check=cas,
            pedagogical_defects=ped_defects[:6],
            revision_suggestions=revisions,
            teacher_rationale=rationale[:360],
            model_used=f"{self.client.spec.model_key}+cas-guards" if self.client else "deterministic-pedagogy-hybrid",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

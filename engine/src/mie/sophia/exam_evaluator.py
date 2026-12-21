"""SOPHIA Phase IX: CAS-Coupled Item Quality Vetting & Whole-Exam Blueprint Intelligence."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Literal

import sympy as sp
from pydantic import Field
from scipy.stats import spearmanr

from mie.data.schemas import StrictModel, Subject
from mie.math_engine.latex_parser import parse_math_expression
from mie.prometheus.educator import (
    CurriculumAlignmentReport,
    PedagogicalQualityReport,
    VceEducationalIntelligence,
)
from mie.prometheus.runtime import LocalFoundationClient
from mie.sapience.world_model import AnonymousStudentProblem
from mie.sophia.psychometrics import SophiaDifficultyEngine, vcaa_tier_to_3class
from mie.vcaa.intelligence import EXAM_FORMAT_PROFILES, ExamMode, check_historical_applicability

_PDF_DENSITY_RE = re.compile(
    r"(?:probability\s+density\s+function|pdf).*?(?:f\s*\(\s*[a-z]\s*\)\s*=\s*)?([^,\n;]+?)\s*(?:for|on|where)\s+([a-z])\s*(?:>=|\\ge|>|\\in\s*\[\s*0)",
    re.I | re.S,
)
_INF_SUPPORT_RE = re.compile(r"(\[[-\d.\w]+,\s*(?:\\infty|oo|infinity)\)|(?:for|on|where)\s+\$?\s*[a-z]\s*(?:>=|\\ge|>)\s*-?\d+(?!\s*(?:<=|\\le|<)))", re.I)
_BOUNDED_SUPPORT_RE = re.compile(r"(-?\d+\s*(?:<=|\\le|<)\s*[a-z]\s*(?:<=|\\le|<)\s*-?\d+|\[\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\])", re.I)
_DECIMAL_REQ_RE = re.compile(r"(correct\s+to\s+\d+\s+decimal|\d+\s+d\.?p\.?|nearest\s+(?:tenth|hundredth|percent))", re.I)
_OUT_OF_MM_RE = re.compile(
    r"(\beigenvalue|\beigenvector|\bcomplex\s+plane|\bargand|\bde\s+moivre|\bspherical\s+geometry|\bsecond[-\s]order\s+differential|\bhypothesis\s+test|\bt-distribution|\bchi[-\s]square|\beuler'?s\s+method)",
    re.I,
)


class CasSolvabilityCheckResult(StrictModel):
    """Deterministic symbolic pre-check catching improper PDFs, empty domains & syllabus/exam-mode violations."""

    solvable_status: Literal["solvable", "blocking_defect", "minor_warning"] = "solvable"
    improper_pdf_divergent: bool = False
    empty_domain_detected: bool = False
    tech_free_decimal_conflict: bool = False
    out_of_syllabus_detected: bool = False
    notes: list[str] = Field(default_factory=list)


class ItemVettingReport(StrictModel):
    """Combined deterministic CAS solvability + educational pedagogical review."""

    problem_id: str
    cas_check: CasSolvabilityCheckResult
    pedagogical_quality: PedagogicalQualityReport
    final_ambiguity_or_solvability_risk: Literal["none", "minor", "blocking"]
    blocking_reasons: list[str] = Field(default_factory=list)


class ExamBlueprintEvaluationReport(StrictModel):
    """Whole-exam pedagogical, curriculum, psychometric gradient & timing audit for ATHENA."""

    exam_id: str
    exam_mode: str
    question_count: int
    total_marks: int
    target_marks: int
    expected_minutes: float
    target_minutes: int
    marks_aligned: bool
    aos_mark_distribution: dict[str, int]
    aos_share_pct: dict[str, float]
    difficulty_3class_distribution: dict[str, int]
    mean_predicted_facility: float
    min_predicted_facility: float
    max_predicted_facility: float
    difficulty_gradient_spearman: float | None = None
    gradient_aligned: bool
    exam_mode_conflicts: list[str] = Field(default_factory=list)
    out_of_syllabus_items: list[str] = Field(default_factory=list)
    blocking_solvability_items: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    overall_quality_verdict: Literal["approved_for_review", "revision_recommended", "blocked"] = "approved_for_review"


class CasSolvabilityPrecheck:
    """Runs fast SymPy & curriculum checks that catch unsolvable/mis-specified math items reliably."""

    def check(
        self,
        problem: AnonymousStudentProblem,
        *,
        exam_mode: ExamMode | None = None,
    ) -> CasSolvabilityCheckResult:
        full_text = (problem.stem or "") + "\n" + "\n".join(p.text for p in problem.parts)
        low = full_text.lower()
        notes: list[str] = []
        blocking = False
        minor = False
        improper_pdf = False
        empty_dom = False
        tech_conflict = False
        out_of_syl = False

        # 1. Improper PDF normalization check (e.g. f(x) = k*x^2 for x >= 0 -> \int_0^\infty k*x^2 dx = oo)
        if ("probability density" in low or "pdf" in low) and _INF_SUPPORT_RE.search(full_text) and not _BOUNDED_SUPPORT_RE.search(full_text):
            m_pdf = re.search(
                r"f\s*\(\s*([a-zA-Z])\s*\)\s*=\s*([^\n,;.$]+?)(?=\s+(?:for|on|where)\b|[\n,;.$]|$)",
                full_text,
                re.I,
            )
            if not m_pdf:
                m_pdf = _PDF_DENSITY_RE.search(full_text)
            if m_pdf:
                var_s = m_pdf.group(1) if len(m_pdf.groups()) >= 1 and len(m_pdf.group(1)) == 1 else "x"
                expr_raw = m_pdf.group(2) if len(m_pdf.groups()) >= 2 else m_pdf.group(1)
                expr_clean = expr_raw.strip().strip("$")
                try:
                    pm = parse_math_expression(expr_clean)
                except Exception:
                    pm = None
                if pm is not None and pm.parse_ok and isinstance(pm.sympy_obj, sp.Expr):
                    x_sym = sp.Symbol(var_s, real=True)
                    if x_sym in pm.sympy_obj.free_symbols:
                        # Isolate expression without scaling constants by substituting free non-var symbols -> 1
                        test_expr = pm.sympy_obj
                        for fs in list(test_expr.free_symbols - {x_sym}):
                            test_expr = test_expr.subs(fs, 1)
                        try:
                            integral_val = sp.integrate(test_expr, (x_sym, 0, sp.oo))
                            if integral_val.has(sp.oo, -sp.oo, sp.zoo, sp.nan) or isinstance(integral_val, sp.Integral):
                                improper_pdf = True
                                blocking = True
                                notes.append(
                                    f"Blocking PDF normalization defect: integral of `{expr_clean}` over unbounded support diverges ({integral_val}); no finite k normalizes total probability to 1."
                                )
                        except Exception:
                            pass

        # 2. Obvious empty log/sqrt domain check (e.g. \ln(x-5) with x < 2 or \sqrt{-x^2 - 1})
        if re.search(r"\\?(?:sqrt)\s*\{\s*-\s*x\^2\s*-\s*[1-9]|log(?:_e)?\(\s*-\s*[1-9]", full_text):
            empty_dom = True
            blocking = True
            notes.append("Blocking real-domain defect: expression has strictly negative radicand or logarithm argument over R.")
        m_log_arg = re.search(r"\\?(?:ln|log(?:_e)?)\(\s*x\s*-\s*(\d+)\s*\)", low)
        m_dom_ub = re.search(r"(?:domain|for)\s+[^.]*?\bx\s*(?:<|<=|\\le)\s*(-?\d+)", low)
        if m_log_arg and m_dom_ub and int(m_dom_ub.group(1)) <= int(m_log_arg.group(1)):
            empty_dom = True
            blocking = True
            notes.append(f"Blocking domain contradiction: log(x-{m_log_arg.group(1)}) requires x > {m_log_arg.group(1)}, contradicting x <= {m_dom_ub.group(1)}.")

        # 3. Tech-Free Exam 1 decimal / CAS conflict
        if exam_mode == ExamMode.EXAM_1_TECH_FREE and _DECIMAL_REQ_RE.search(full_text):
            tech_conflict = True
            minor = True
            notes.append("Exam 1 (Technology-Free) should require exact values rather than multi-decimal approximations.")

        # 4. Out-of-syllabus topic detection for VCE Mathematical Methods
        hist = check_historical_applicability(problem.subject, full_text)
        if hist or (problem.subject == Subject.MATHEMATICAL_METHODS and _OUT_OF_MM_RE.search(full_text)):
            out_of_syl = True
            blocking = True
            notes.append("Out-of-syllabus content detected relative to VCAA 2023-2027 VCE Mathematical Methods Study Design.")

        status: Literal["solvable", "blocking_defect", "minor_warning"] = (
            "blocking_defect" if blocking else ("minor_warning" if minor else "solvable")
        )
        return CasSolvabilityCheckResult(
            solvable_status=status,
            improper_pdf_divergent=improper_pdf,
            empty_domain_detected=empty_dom,
            tech_free_decimal_conflict=tech_conflict,
            out_of_syllabus_detected=out_of_syl,
            notes=notes,
        )


class ItemPedagogicalVetter:
    """Combines deterministic SymPy/VCAA solvability checks with local educational model vetting."""

    def __init__(
        self,
        client: LocalFoundationClient | None = None,
        *,
        educator: VceEducationalIntelligence | None = None,
        precheck: CasSolvabilityPrecheck | None = None,
    ) -> None:
        self.client = client
        self.educator = educator or VceEducationalIntelligence(client=client)
        self.precheck = precheck or CasSolvabilityPrecheck()

    def vet_item(
        self,
        problem: AnonymousStudentProblem,
        *,
        proposed_solution: str | None = None,
        exam_mode: ExamMode | None = None,
        image_paths: list | None = None,
    ) -> ItemVettingReport:
        cas = self.precheck.check(problem, exam_mode=exam_mode)
        ped = self.educator.review_pedagogical_quality(
            problem,
            proposed_solution=proposed_solution,
            image_paths=image_paths,
        )
        notes = list(ped.review_notes)
        for n in cas.notes:
            if n not in notes:
                notes.append(n)
        blocking_reasons = [n for n in cas.notes if cas.solvable_status == "blocking_defect"]

        final_risk = ped.ambiguity_or_solvability_risk
        if cas.solvable_status == "blocking_defect":
            final_risk = "blocking"
            ped = ped.model_copy(
                update={
                    "vcaa_aligned": False if cas.out_of_syllabus_detected else ped.vcaa_aligned,
                    "ambiguity_or_solvability_risk": "blocking",
                    "educational_value_score": min(ped.educational_value_score, 1),
                    "review_notes": notes,
                }
            )
        elif cas.solvable_status == "minor_warning" and final_risk == "none":
            final_risk = "minor"
            ped = ped.model_copy(update={"ambiguity_or_solvability_risk": "minor", "review_notes": notes})

        return ItemVettingReport(
            problem_id=problem.problem_id,
            cas_check=cas,
            pedagogical_quality=ped,
            final_ambiguity_or_solvability_risk=final_risk,
            blocking_reasons=blocking_reasons,
        )


def _deterministic_aos_bucket(problem: AnonymousStudentProblem) -> str:
    """Fast deterministic fallback AOS bucket matching VCAA Mathematical Methods Study Design."""
    txt = ((problem.stem or "") + " " + " ".join(p.text for p in problem.parts)).lower()
    if any(w in txt for w in ("probability", "binomial", "normal", "random variable", "pdf", "\\pr", "mean", "proportion", "confidence")):
        return "AOS 4: Data analysis, probability and statistics"
    if any(w in txt for w in ("derivative", "differentiate", "integral", "\\int", "antiderivative", "tangent", "rate of change", "stationary")):
        return "AOS 3: Calculus"
    if any(w in txt for w in ("polynomial", "factor", "simultaneous", "solve for", "discriminant", "matrix")):
        return "AOS 2: Algebra, number and structure"
    return "AOS 1: Functions, relations and graphs"


class WholeExamEducationalEvaluator:
    """Evaluates an entire VCE exam paper (AOS balance, timing, IRT difficulty trajectory & vetting)."""

    def __init__(
        self,
        client: LocalFoundationClient | None = None,
        *,
        difficulty_engine: SophiaDifficultyEngine | None = None,
        vetter: ItemPedagogicalVetter | None = None,
        educator: VceEducationalIntelligence | None = None,
    ) -> None:
        self.client = client
        self.difficulty_engine = difficulty_engine or SophiaDifficultyEngine(client=client)
        self.educator = educator or VceEducationalIntelligence(client=client)
        self.vetter = vetter or ItemPedagogicalVetter(client=client, educator=self.educator)

    def evaluate_exam(
        self,
        exam_id: str,
        questions: list[AnonymousStudentProblem],
        *,
        exam_mode: ExamMode = ExamMode.EXAM_1_TECH_FREE,
        use_llm_for_per_item_aos: bool = False,
        use_pairwise_difficulty: bool = False,
    ) -> ExamBlueprintEvaluationReport:
        """Audit full-paper balance, VCAA time allocation, AOS spread, difficulty progression & blocking defects."""
        prof = EXAM_FORMAT_PROFILES.get((Subject.MATHEMATICAL_METHODS, exam_mode))
        target_marks = prof.total_marks if prof else 40
        target_mins = prof.duration_minutes if prof else 60

        total_marks = sum(max(1, q.marks) for q in questions)
        expected_mins = round(1.5 * total_marks, 1)
        marks_aligned = abs(total_marks - target_marks) <= max(2, int(0.05 * target_marks))

        aos_marks: Counter[str] = Counter()
        diff_3class: Counter[str] = Counter({"easy": 0, "medium": 0, "hard": 0})
        facs: list[float] = []
        mode_conflicts: list[str] = []
        out_of_syl: list[str] = []
        blocking_items: list[str] = []

        n = max(1, len(questions))
        for idx, q in enumerate(questions):
            pos_f = (idx + 0.5) / n
            d_rep = self.difficulty_engine.assess_difficulty(
                q,
                position_fraction=pos_f,
                use_pairwise=use_pairwise_difficulty,
            )
            facs.append(d_rep.predicted_facility)
            diff_3class[vcaa_tier_to_3class(d_rep.predicted_facility)] += 1

            if use_llm_for_per_item_aos and self.client is not None:
                cur: CurriculumAlignmentReport = self.educator.analyze_curriculum_alignment(q)
                aos_name = cur.area_of_study
            else:
                aos_name = _deterministic_aos_bucket(q)
            aos_marks[aos_name] += max(1, q.marks)

            vet = self.vetter.vet_item(q, exam_mode=exam_mode)
            if vet.cas_check.tech_free_decimal_conflict:
                mode_conflicts.append(q.problem_id)
            if vet.cas_check.out_of_syllabus_detected:
                out_of_syl.append(q.problem_id)
            if vet.final_ambiguity_or_solvability_risk == "blocking":
                blocking_items.append(q.problem_id)

        aos_share = {
            k: round((v / max(1, total_marks)) * 100.0, 1)
            for k, v in sorted(aos_marks.items())
        }
        mean_fac = round(sum(facs) / max(1, len(facs)), 4)
        min_fac = round(min(facs), 4) if facs else 0.0
        max_fac = round(max(facs), 4) if facs else 0.0

        # Difficulty should progress generally from easier (higher facility) to harder (lower facility)
        # i.e. negative correlation between question index and facility, or positive correlation with difficulty logit
        grad_rho: float | None = None
        if len(facs) >= 3 and len(set(round(f, 4) for f in facs)) >= 2:
            r_res = spearmanr(list(range(len(facs))), [-f for f in facs])
            val = float(r_res.statistic)
            if math.isfinite(val):
                grad_rho = round(val, 4)
        gradient_aligned = (grad_rho is not None and grad_rho >= 0.10) or len(questions) < 3

        warnings: list[str] = []
        if not marks_aligned:
            warnings.append(f"Total marks ({total_marks}) differs from VCAA {exam_mode.value} target ({target_marks}).")
        if expected_mins > target_mins + 5:
            warnings.append(f"Expected working time ({expected_mins} min) exceeds {exam_mode.value} limit ({target_mins} min).")
        if len(aos_marks) <= 1 and len(questions) >= 4:
            warnings.append("Poor curriculum balance: all items concentrate in a single Area of Study.")
        elif any(pct > 65.0 for pct in aos_share.values()) and len(questions) >= 4:
            warnings.append(f"Heavy AOS skew detected: {aos_share}.")
        if grad_rho is not None and grad_rho < 0.0:
            warnings.append(f"Inverted difficulty gradient (Spearman rho={grad_rho:+.2f}); early questions appear harder than late questions.")
        if mode_conflicts:
            warnings.append(f"Tech-Free/CAS mode conflicts on items: {mode_conflicts}.")
        if out_of_syl:
            warnings.append(f"Out-of-syllabus items flagged: {out_of_syl}.")
        if blocking_items:
            warnings.append(f"Blocking mathematical solvability/ambiguity defects: {blocking_items}.")

        verdict: Literal["approved_for_review", "revision_recommended", "blocked"] = "approved_for_review"
        if blocking_items or out_of_syl:
            verdict = "blocked"
        elif warnings:
            verdict = "revision_recommended"

        return ExamBlueprintEvaluationReport(
            exam_id=exam_id,
            exam_mode=exam_mode.value,
            question_count=len(questions),
            total_marks=total_marks,
            target_marks=target_marks,
            expected_minutes=expected_mins,
            target_minutes=target_mins,
            marks_aligned=marks_aligned,
            aos_mark_distribution=dict(aos_marks),
            aos_share_pct=aos_share,
            difficulty_3class_distribution=dict(diff_3class),
            mean_predicted_facility=mean_fac,
            min_predicted_facility=min_fac,
            max_predicted_facility=max_fac,
            difficulty_gradient_spearman=grad_rho,
            gradient_aligned=gradient_aligned,
            exam_mode_conflicts=mode_conflicts,
            out_of_syllabus_items=out_of_syl,
            blocking_solvability_items=blocking_items,
            warnings=warnings,
            overall_quality_verdict=verdict,
        )

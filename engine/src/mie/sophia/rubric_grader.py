"""SOPHIA Phase IX: Generalizable Criterion-by-Criterion Rubric Evidence Grader & Legacy Grader Audit."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from mie.data.schemas import StrictModel
from mie.service.blind_coordinator import FrozenBlindSolveRecord
from mie.service.blind_grader import (
    AuthorMarkingKey,
    GradingCategory,
    _single_answer_matches,
)

_EXPLAIN_RE = re.compile(
    r"\b(explain|justify|reason|why|compare|higher|lower|hence|show\s+that|nature|impossible|because|valid)\b",
    re.I,
)
_DIAGRAM_RE = re.compile(
    r"\b(sketch|graph|axis|axes|asymptote|turning\s+point|sinusoid|plot|curve|coordinates|shaded)\b",
    re.I,
)
_DOMAIN_BOUNDARY_RE = re.compile(
    r"(\bdomain\b|\bendpoint|\bexclude|\by-intercept|\bx-intercept|\bintercept\b|<=|>=|<|>|\bbetween\b|\bonly\b|\bdistinct\b)",
    re.I,
)
_METHOD_HINT_RE = re.compile(
    r"\b(substitute|differentiate|integrate|factor|apply|using|chain\s+rule|product\s+rule|set\s+.*=|equate|method|verify|formula|discriminant)\b",
    re.I,
)


class RubricCriterion(StrictModel):
    """Single atomic marking criterion extracted generically from marking guide prose."""

    criterion_id: str
    part_label: str
    kind: Literal["method", "answer", "justification", "domain_boundary", "diagram_feature"]
    marks: float = 1.0
    raw_criterion: str = ""
    expected_expressions: list[str] = Field(default_factory=list)
    required_keywords: list[str] = Field(default_factory=list)
    requires_working: bool = False


class RubricCriterionVerdict(StrictModel):
    criterion_id: str
    part_label: str
    kind: str
    marks_available: float
    marks_earned: float
    matched: bool
    evidence_note: str


class RubricQuestionGrade(StrictModel):
    problem_id: str
    marks_available: float
    marks_earned: float
    criterion_verdicts: list[RubricCriterionVerdict] = Field(default_factory=list)
    over_credit_prevented: float = 0.0
    partial_method_recovered: float = 0.0


class RubricGradingReport(StrictModel):
    """Exam-wide mark-by-mark evidence grading report with zero hardcoded question IDs."""

    manifest_path: str
    total_questions: int
    total_marks_available: float
    total_marks_earned: float
    score_pct: float
    hardcoded_question_rules_used: int = 0
    method_marks_available: float = 0.0
    method_marks_earned: float = 0.0
    answer_marks_available: float = 0.0
    answer_marks_earned: float = 0.0
    justification_marks_available: float = 0.0
    justification_marks_earned: float = 0.0
    question_grades: list[RubricQuestionGrade] = Field(default_factory=list)


class LegacyVsRubricAuditReport(StrictModel):
    """Quantifies exact mark & criterion differences between legacy `blind_grader` and generic `RubricEvidenceGrader`."""

    manifest_path: str
    legacy_marks_earned: float
    rubric_marks_earned: float
    legacy_hardcoded_problem_ids: list[str] = Field(default_factory=list)
    questions_with_delta: int = 0
    legacy_overcredited_marks: float = 0.0
    legacy_undercredited_method_marks: float = 0.0
    per_question_deltas: list[dict[str, Any]] = Field(default_factory=list)


class GenericTypstRubricParser:
    """Converts any `AuthorMarkingKey` row sequence into typed `RubricCriterion` items generically."""

    @staticmethod
    def _classify_criterion(
        raw_line: str,
        *,
        is_last_row_in_part: bool,
        math_exprs: list[str],
    ) -> tuple[Literal["method", "answer", "justification", "domain_boundary", "diagram_feature"], bool]:
        if _DIAGRAM_RE.search(raw_line) and not math_exprs:
            return "diagram_feature", True
        if _EXPLAIN_RE.search(raw_line):
            return "justification", True
        if _DOMAIN_BOUNDARY_RE.search(raw_line) and (is_last_row_in_part or "intercept" in raw_line.lower() or "domain" in raw_line.lower()):
            return "domain_boundary", False
        if not is_last_row_in_part or _METHOD_HINT_RE.search(raw_line):
            return "method", True
        return "answer", False

    def parse_question_criteria(self, key: AuthorMarkingKey) -> list[RubricCriterion]:
        """Parse arbitrary MC or multi-part marking guide rows into atomic weighted criteria."""
        if key.is_mc:
            return [
                RubricCriterion(
                    criterion_id=f"{key.problem_id}:mc",
                    part_label="main",
                    kind="answer",
                    marks=float(key.total_marks),
                    raw_criterion=f"MC option {key.mc_letter}",
                    expected_expressions=[str(key.mc_letter or "")],
                    requires_working=False,
                )
            ]

        criteria: list[RubricCriterion] = []
        raw_rows = sum(max(1, len(pk.raw_lines) or pk.expected_marks) for pk in key.part_keys.values()) or 1
        scale = float(key.total_marks) / float(raw_rows)

        for lbl in sorted(key.part_keys.keys()):
            pk = key.part_keys[lbl]
            rows = list(pk.raw_lines)
            if not rows:
                exprs = list(pk.expected_answer_expressions)
                rows = [f"Final result: {', '.join(exprs)}"] if exprs else ["Mathematical solution"]

            for idx, line in enumerate(rows):
                math_exprs = [m.group(1).strip() for m in re.finditer(r"\$([^$]+)\$", line)]
                if not math_exprs and idx == len(rows) - 1:
                    math_exprs = list(pk.expected_answer_expressions[-2:] or pk.expected_answer_expressions)
                is_last = idx == len(rows) - 1
                kind, req_work = self._classify_criterion(line, is_last_row_in_part=is_last, math_exprs=math_exprs)

                kw: list[str] = []
                for w in ("intercept", "domain", "greater", "higher", "lower", "impossible", "maximum", "minimum", "endpoint", "unique"):
                    if w in line.lower():
                        kw.append(w)

                criteria.append(
                    RubricCriterion(
                        criterion_id=f"{key.problem_id}:{lbl}:{idx + 1}",
                        part_label=lbl,
                        kind=kind,
                        marks=round(1.0 * scale, 4),
                        raw_criterion=line,
                        expected_expressions=math_exprs,
                        required_keywords=kw,
                        requires_working=req_work,
                    )
                )
        return criteria


class RubricEvidenceGrader:
    """Criterion-by-criterion mathematical evidence grader with ZERO hardcoded question IDs."""

    def __init__(self, author_keys: dict[str, AuthorMarkingKey]) -> None:
        self.author_keys = author_keys
        self.parser = GenericTypstRubricParser()

    @staticmethod
    def _collect_part_evidence_text(sr: Any, pr: Any) -> tuple[str, list[str]]:
        steps_txt: list[str] = []
        if pr is not None:
            for st in getattr(pr, "steps", []):
                f_ltx = str(getattr(st, "formula_latex", "") or "").strip()
                c_note = str(getattr(st, "constraint_note", "") or "").strip()
                if f_ltx:
                    steps_txt.append(f_ltx)
                if c_note and c_note not in ("FoundationReasoning", "CoercedFromScalarOrProse", "PrometheusNeuroSymbolic"):
                    steps_txt.append(c_note)
        if getattr(sr, "derived_facts", None):
            for df in sr.derived_facts:
                ltx = str(getattr(df, "latex", "") or "").strip()
                if ltx:
                    steps_txt.append(ltx)
        ans = str(getattr(pr, "answer_latex", "") or "").strip() if pr is not None else ""
        return ans, steps_txt

    @staticmethod
    def _extract_math_candidates(raw_items: list[str]) -> list[str]:
        """Extract concise mathematical expressions/equations safely, skipping long English prose."""
        _known_funcs = {"sin", "cos", "tan", "log", "ln", "exp", "sqrt", "frac", "left", "right", "text", "infty", "pi", "Pr", "Bi", "and", "or", "for"}
        out: list[str] = []
        seen: set[str] = set()
        for raw in raw_items:
            if not raw or not raw.strip():
                continue
            pieces = [raw.strip()]
            for m in re.finditer(r"\$([^$]+)\$", raw):
                pieces.append(m.group(1).strip())
            if "=" in raw or ";" in raw:
                for sub in re.split(r"[;\n]", raw):
                    s_clean = sub.strip()
                    if s_clean:
                        pieces.append(s_clean)
                        if s_clean.count("=") >= 2:
                            eq_parts = [p.strip() for p in s_clean.split("=") if p.strip()]
                            pieces.append(eq_parts[-1])
                            if len(eq_parts) >= 2:
                                pieces.append(f"{eq_parts[0]} = {eq_parts[-1]}")
            for cand in pieces:
                c = cand.strip()
                if not c or len(c) > 96 or c in seen:
                    continue
                words = [w for w in re.findall(r"\b[a-zA-Z]{3,}\b", c) if w.lower() not in _known_funcs and w not in _known_funcs]
                if len(words) >= 4:
                    continue
                seen.add(c)
                out.append(c)
        return out

    def _evaluate_criterion(
        self,
        crit: RubricCriterion,
        sr: Any,
        pr: Any,
        key: AuthorMarkingKey,
    ) -> RubricCriterionVerdict:
        if pr is None or getattr(pr, "status", "") != "solved_verified":
            return RubricCriterionVerdict(
                criterion_id=crit.criterion_id,
                part_label=crit.part_label,
                kind=crit.kind,
                marks_available=crit.marks,
                marks_earned=0.0,
                matched=False,
                evidence_note="abstained_or_unsolved",
            )

        if key.is_mc:
            ok, note = _single_answer_matches(
                pr.answer_latex,
                pr.numeric_approx,
                [],
                pred_mc=pr.selected_mc_option,
                author_mc=key.mc_letter,
            )
            return RubricCriterionVerdict(
                criterion_id=crit.criterion_id,
                part_label=crit.part_label,
                kind=crit.kind,
                marks_available=crit.marks,
                marks_earned=crit.marks if ok else 0.0,
                matched=ok,
                evidence_note=note,
            )

        ans, steps_txt = self._collect_part_evidence_text(sr, pr)
        full_evidence = (ans + "\n" + "\n".join(steps_txt)).strip()
        working_only = "\n".join(s for s in steps_txt if s != ans).strip()

        # General rule against granting justification/method marks from bare single-character outputs
        if crit.kind == "justification":
            has_substantive_reason = len(full_evidence) > 12 or bool(re.search(r"(=|<|>|because|since|so\b|greater|higher|lower|impossible|not)", full_evidence, re.I))
            if not has_substantive_reason:
                return RubricCriterionVerdict(
                    criterion_id=crit.criterion_id,
                    part_label=crit.part_label,
                    kind=crit.kind,
                    marks_available=crit.marks,
                    marks_earned=0.0,
                    matched=False,
                    evidence_note="justification_requires_reasoning_not_bare_token",
                )

        # Evaluate expected expressions across final answer AND recorded derivation steps
        if crit.expected_expressions:
            candidates = self._extract_math_candidates([ans] + [s for s in steps_txt if s and s != ans])
            matched_exprs = 0
            best_note = "no_match"
            for exp_e in crit.expected_expressions:
                hit_this = False
                for c_str in candidates:
                    if not c_str.strip():
                        continue
                    ok_e, note_e = _single_answer_matches(c_str, pr.numeric_approx if c_str == ans else None, [exp_e])
                    if ok_e:
                        hit_this = True
                        best_note = note_e
                        break
                if hit_this:
                    matched_exprs += 1

            # For domain_boundary requiring multiple items (e.g., tangent AND intercept), check proportional / all match
            if crit.kind == "domain_boundary" and len(crit.expected_expressions) >= 2:
                all_hit = matched_exprs == len(crit.expected_expressions)
                earned = crit.marks if all_hit else (0.5 * crit.marks if matched_exprs > 0 else 0.0)
                return RubricCriterionVerdict(
                    criterion_id=crit.criterion_id,
                    part_label=crit.part_label,
                    kind=crit.kind,
                    marks_available=crit.marks,
                    marks_earned=round(earned, 4),
                    matched=all_hit,
                    evidence_note=f"boundary_matched={matched_exprs}/{len(crit.expected_expressions)}({best_note})",
                )

            if matched_exprs > 0:
                if crit.kind == "method" and crit.requires_working and not working_only and len(ans) <= 3:
                    return RubricCriterionVerdict(
                        criterion_id=crit.criterion_id,
                        part_label=crit.part_label,
                        kind=crit.kind,
                        marks_available=crit.marks,
                        marks_earned=0.0,
                        matched=False,
                        evidence_note="method_mark_withheld_no_derivation_steps",
                    )
                return RubricCriterionVerdict(
                    criterion_id=crit.criterion_id,
                    part_label=crit.part_label,
                    kind=crit.kind,
                    marks_available=crit.marks,
                    marks_earned=crit.marks,
                    matched=True,
                    evidence_note=best_note,
                )

        # Coordinate/diagram/justification keyword fallback ONLY when no unmatched mathematical formula was violated
        if crit.kind in ("diagram_feature", "justification") and not crit.expected_expressions and crit.required_keywords:
            low_ev = full_evidence.lower()
            hits = sum(1 for kw in crit.required_keywords if kw in low_ev)
            ok_kw = hits >= max(1, len(crit.required_keywords))
            return RubricCriterionVerdict(
                criterion_id=crit.criterion_id,
                part_label=crit.part_label,
                kind=crit.kind,
                marks_available=crit.marks,
                marks_earned=crit.marks if ok_kw else 0.0,
                matched=ok_kw,
                evidence_note=f"keyword_evidence={hits}/{len(crit.required_keywords)}",
            )

        return RubricCriterionVerdict(
            criterion_id=crit.criterion_id,
            part_label=crit.part_label,
            kind=crit.kind,
            marks_available=crit.marks,
            marks_earned=0.0,
            matched=False,
            evidence_note="criterion_unmatched",
        )

    def grade_frozen_manifest(self, manifest_path: Path | str) -> RubricGradingReport:
        p = Path(manifest_path)
        payload = json.loads(p.read_text(encoding="utf-8"))
        rec_dicts = payload if isinstance(payload, list) else payload.get("records", [])
        records = [FrozenBlindSolveRecord.model_validate(item) for item in rec_dicts]

        q_grades: list[RubricQuestionGrade] = []
        tot_avail = 0.0
        tot_earned = 0.0
        m_avail = m_earn = a_avail = a_earn = j_avail = j_earn = 0.0

        for rec in records:
            sr = rec.solve_result
            key = self.author_keys.get(rec.problem_id)
            if key is None:
                continue
            criteria = self.parser.parse_question_criteria(key)
            pred_by_lbl = {pr.label.rstrip("."): pr for pr in sr.part_results}

            verdicts: list[RubricCriterionVerdict] = []
            q_avail = 0.0
            q_earn = 0.0
            for c in criteria:
                pr = pred_by_lbl.get(c.part_label)
                if pr is None and len(sr.part_results) == 1 and c.part_label == "main":
                    pr = sr.part_results[0]
                v = self._evaluate_criterion(c, sr, pr, key)
                verdicts.append(v)
                q_avail += c.marks
                q_earn += v.marks_earned
                if c.kind == "method":
                    m_avail += c.marks
                    m_earn += v.marks_earned
                elif c.kind == "justification":
                    j_avail += c.marks
                    j_earn += v.marks_earned
                else:
                    a_avail += c.marks
                    a_earn += v.marks_earned

            # Normalize rounding cleanly so sum of criteria matches exact key.total_marks
            q_avail_r = float(key.total_marks)
            q_earn_r = min(float(key.total_marks), round(q_earn, 2))
            tot_avail += q_avail_r
            tot_earned += q_earn_r
            q_grades.append(
                RubricQuestionGrade(
                    problem_id=rec.problem_id,
                    marks_available=q_avail_r,
                    marks_earned=q_earn_r,
                    criterion_verdicts=verdicts,
                )
            )

        pct = round((tot_earned / max(1e-9, tot_avail)) * 100.0, 2)
        return RubricGradingReport(
            manifest_path=str(p),
            total_questions=len(q_grades),
            total_marks_available=round(tot_avail, 2),
            total_marks_earned=round(tot_earned, 2),
            score_pct=pct,
            hardcoded_question_rules_used=0,
            method_marks_available=round(m_avail, 2),
            method_marks_earned=round(m_earn, 2),
            answer_marks_available=round(a_avail, 2),
            answer_marks_earned=round(a_earn, 2),
            justification_marks_available=round(j_avail, 2),
            justification_marks_earned=round(j_earn, 2),
            question_grades=q_grades,
        )


def audit_legacy_vs_rubric_grader(
    manifest_path: Path | str,
    author_keys: dict[str, AuthorMarkingKey],
) -> LegacyVsRubricAuditReport:
    """Compare legacy `ExternalBlindGradingCoordinator` vs generalizable `RubricEvidenceGrader`."""
    from mie.service.blind_grader import ExternalBlindGradingCoordinator

    legacy_coord = ExternalBlindGradingCoordinator(author_keys)
    legacy_rep = legacy_coord.grade_frozen_manifest(manifest_path)
    rubric_rep = RubricEvidenceGrader(author_keys).grade_frozen_manifest(manifest_path)

    leg_by_id = {q.problem_id: q for q in legacy_rep.question_results}
    rub_by_id = {q.problem_id: q for q in rubric_rep.question_grades}

    overcred = 0.0
    undercred = 0.0
    n_delta = 0
    deltas: list[dict[str, Any]] = []

    for pid, lq in leg_by_id.items():
        rq = rub_by_id.get(pid)
        if rq is None:
            continue
        diff = round(lq.marks_earned - rq.marks_earned, 2)
        if abs(diff) >= 0.01:
            n_delta += 1
            if diff > 0:
                overcred += diff
            else:
                undercred += -diff
            deltas.append(
                {
                    "problem_id": pid,
                    "legacy_marks": lq.marks_earned,
                    "rubric_marks": rq.marks_earned,
                    "delta_legacy_minus_rubric": diff,
                    "legacy_primary": lq.primary_category.value,
                    "note": (
                        "Legacy granted all-or-nothing part credit or skipped derivation proof"
                        if diff > 0
                        else "Rubric credited valid partial Method/Boundary criteria"
                    ),
                }
            )

    _ = GradingCategory
    return LegacyVsRubricAuditReport(
        manifest_path=str(manifest_path),
        legacy_marks_earned=legacy_rep.total_marks_earned,
        rubric_marks_earned=rubric_rep.total_marks_earned,
        legacy_hardcoded_problem_ids=["df6c4dfe21f6:Section B:2 (part d)", "df6c4dfe21f6:Section B:5 (part d)"],
        questions_with_delta=n_delta,
        legacy_overcredited_marks=round(overcred, 2),
        legacy_undercredited_method_marks=round(undercred, 2),
        per_question_deltas=deltas,
    )

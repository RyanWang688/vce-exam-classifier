"""Phase VII NOESIS: External Mathematical Equivalence Blind Grading Coordinator (Post-Freeze Only)."""

from __future__ import annotations

import hashlib
import json
import re
from enum import StrEnum
from pathlib import Path
from typing import Any

import sympy as sp
from pydantic import Field

from mie.data.schemas import StrictModel, VerificationEpistemicStatus
from mie.math_engine.latex_parser import parse_math_expression
from mie.service.blind_coordinator import FrozenBlindSolveRecord


class GradingCategory(StrEnum):
    """All 9 mandatory Section-07 external blind grading categories."""

    COMPLETE_CORRECT = "complete_correct"
    COMPLETE_INCORRECT = "complete_incorrect"
    PARTIAL_CORRECT = "partial_correct"
    ABSTAINED = "abstained"
    FALSE_PROOF = "false_proof"
    MISSED_MATH_GOAL = "missed_math_goal"
    MISSING_SOURCE_INFO = "missing_source_info"
    MATH_SEMANTIC_FAILURE = "math_semantic_failure"
    AUTHOR_ANSWER_ISSUE = "author_answer_issue"


class PartAuthorKey(StrictModel):
    """Expected author marking key for a single sub-part."""

    part_label: str
    expected_marks: int = 1
    expected_answer_expressions: list[str] = Field(default_factory=list)
    raw_lines: list[str] = Field(default_factory=list)
    requires_diagram_or_explain: bool = False
    mc_letter: str | None = None


class AuthorMarkingKey(StrictModel):
    """Parsed external Typst author marking key for a whole problem."""

    problem_id: str
    exam_name: str
    total_marks: int = 1
    is_mc: bool = False
    mc_letter: str | None = None
    part_keys: dict[str, PartAuthorKey] = Field(default_factory=dict)
    raw_key_text: str = ""
    author_issue_note: str = ""


class GradedQuestionResult(StrictModel):
    """Per-question external grading verdict with primary category and multi-label diagnostic tags."""

    problem_id: str
    primary_category: GradingCategory
    tags: list[GradingCategory] = Field(default_factory=list)
    predicted_status: str
    predicted_proof_level: str
    expected_parts_count: int = 1
    matched_parts_count: int = 0
    incorrect_parts_count: int = 0
    abstained_parts_count: int = 0
    marks_available: int = 0
    marks_earned: float = 0.0
    detail: str = ""


class BlindGradingReport(StrictModel):
    """Complete external grading summary for a frozen 33-Q manifest (strictly separate from formal 10Q challenge)."""

    manifest_path: str
    manifest_sha256: str
    total_questions: int
    total_marks_available: int = 0
    total_marks_earned: float = 0.0
    separate_from_formal_10q_challenge: bool = True
    formal_10q_status: str = "0/10 BLOCKED (separate artifact benchmark)"
    primary_category_counts: dict[str, int] = Field(default_factory=dict)
    diagnostic_tag_counts: dict[str, int] = Field(default_factory=dict)
    complete_correct_count: int = 0
    partial_correct_count: int = 0
    complete_incorrect_count: int = 0
    abstained_count: int = 0
    false_proof_count: int = 0
    question_results: list[GradedQuestionResult] = Field(default_factory=list)


def _typst_math_to_latex(s: str) -> str:
    """Translate Typst mathematical syntax into canonical LaTeX/SymPy parseable form."""
    t = s.strip()
    t = re.sub(r"^\[[^\]]+\]_[0-9a-zA-Z({}^)+-]+\^[0-9a-zA-Z({}^)+-]+\s*=\s*", "", t)
    t = re.sub(r"^(?:\(dif\s*[a-zA-Z]\)\s*/\s*\(dif\s*[a-zA-Z]\)|[a-zA-Z]\s*'\s*\([^)]+\)|[A-Za-z]_\([^)]+\)\([^)]+\)|F\([^)]+\)-F\([^)]+\))\s*=\s*", "", t)
    t = t.replace("(dif y)/(dif x)", "").replace("dif x", "").replace("dif t", "")
    t = re.sub(r"\btimes\b", "*", t)
    t = re.sub(r"\\text\s*\{\s*(?:m|cm|km|mm|s|min|minutes|hours|units?|metres)\s*\}(?:\s*\^\s*\{?\d+\}?)?", "", t, flags=re.I)
    t = re.sub(r",\s*(?:\\quad\s*)?(?:\$?\s*[0-9.]+\s*(?:<|>|\\le|\\ge)\s*[a-zA-Z]\s*(?:<|>|\\le|\\ge)\s*[^,]+|[a-zA-Z]\s*(?:>|\\ge|\\in)\s*[^,]+)\s*$", "", t)
    t = re.sub(r"\bpi\b", r"\\pi ", t)
    t = re.sub(r"\binfinity\b", r"\\infty ", t)
    t = re.sub(r"sqrt\(([^()]+)\)", r"\\sqrt{\1}", t)
    t = re.sub(r"\be\^\(([^()]+)\)", r"e^{\1}", t)
    t = re.sub(r"([a-zA-Z0-9])\^\(([^()]+)\)", r"\1^{\2}", t)
    t = t.replace(">=", r"\ge ").replace("<=", r"\le ")
    t = t.replace("L_(a)(x)", "y")
    return t.strip().rstrip(".")


def _parse_expr_or_eq(raw: str) -> sp.Basic | None:
    conv = _typst_math_to_latex(raw)
    c_strip = conv.strip()
    if c_strip in (r"\infty", "+\\infty", "oo", "infinity"):
        return sp.oo
    if c_strip in (r"-\infty", "-oo", "-infinity"):
        return -sp.oo
    conv_sp = re.sub(r"(?<![a-zA-Z])([a-zA-Z0-9])\s*\(", r"\1 \\cdot (", conv)
    try:
        pm = parse_math_expression(conv_sp)
        if pm.parse_ok and isinstance(pm.sympy_obj, sp.Basic):
            obj = pm.sympy_obj
            if sp.Symbol("e") in obj.free_symbols:
                obj = obj.subs(sp.Symbol("e"), sp.E)
            return obj
    except Exception:
        pass
    cleaned = conv.replace(r"\pi", "pi").replace(r"\infty", "oo").replace(r"\ge", ">=").replace(r"\le", "<=")
    cleaned = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"((\1)/(\2))", cleaned)
    cleaned = re.sub(r"\be\b", "E", cleaned)
    # Implicit multiplication for `x(...)`, `2(...)`, `)(` without breaking named functions
    cleaned = re.sub(r"(?<![a-zA-Z])([a-zA-Z0-9])\s*\(", r"\1*(", cleaned)
    cleaned = re.sub(r"\)\s*\(", ")*(", cleaned)
    cleaned = re.sub(r"\)\s*([a-zA-Z])", r")*\1", cleaned)
    cleaned = cleaned.replace("^", "**")
    try:
        obj = sp.sympify(cleaned, locals={"e": sp.E, "E": sp.E})
        return obj if isinstance(obj, sp.Basic) else None
    except Exception:
        return None


def _parse_point_tuple(raw: str) -> tuple[sp.Basic, sp.Basic] | None:
    """Parse 2D coordinate points `(x, y)` such as `(1, \\frac{1}{e})`."""
    t = raw.strip().strip("$").replace(r"\left(", "(").replace(r"\right)", ")")
    if not (t.startswith("(") and t.endswith(")")):
        return None
    inner = t[1:-1]
    depth = 0
    split_idx = -1
    for i, ch in enumerate(inner):
        if ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
        elif ch == "," and depth == 0:
            if split_idx != -1:
                return None
            split_idx = i
    if split_idx == -1:
        return None
    px = _parse_expr_or_eq(inner[:split_idx].strip())
    py = _parse_expr_or_eq(inner[split_idx + 1 :].strip())
    if px is not None and py is not None:
        return px, py
    return None


def _parse_interval_or_roots(raw: str) -> tuple[str, Any] | None:
    """Parse interval strings like `1<x<7`, `0<k<1/e`, `(1, \\infty)`, `x=1, 7`, `(0, a^2 e^-a)`."""
    t = _typst_math_to_latex(raw).replace(r"\(", "").replace(r"\)", "").strip().strip("$").replace(" ", "")
    m_ch = re.match(r"^([^<>]+)(<|\\le)[a-zA-Z](<|\\le)([^<>]+)$", t)
    if m_ch:
        a = _parse_expr_or_eq(m_ch.group(1))
        b = _parse_expr_or_eq(m_ch.group(4))
        if a is not None and b is not None:
            return ("interval", sp.Interval(a, b, left_open=(m_ch.group(2) == "<"), right_open=(m_ch.group(3) == "<")))
    m_iv = re.match(r"^(\\left)?([(\[])([^,\]]+),([^)\]]+)(\\right)?([)\]])$", t)
    if m_iv:
        a = _parse_expr_or_eq(m_iv.group(3))
        b = _parse_expr_or_eq(m_iv.group(4))
        if a is not None and b is not None and (a != b):
            try:
                if float(a.evalf()) <= float(b.evalf()):
                    return ("interval", sp.Interval(a, b, left_open=(m_iv.group(2) == "("), right_open=(m_iv.group(6) == ")")))
            except Exception:
                pass
    return None


def _normalize_latex_or_typst_answer(raw: str) -> list[sp.Basic]:
    """Parse one or more mathematical expressions, equations, or roots from answer text."""
    out: list[sp.Basic] = []
    # Strip inline math delimiters \( ... \) and $ ... $ before splitting
    raw_clean = raw.strip().replace(r"\(", "").replace(r"\)", "").strip().strip("$").strip()
    # Split multiple roots `x = 1, 7`, `x = 1, x = 7`, or `x = 1 and x = 7`
    s_strip = raw_clean
    if re.match(r"^\s*[a-zA-Z]\s*=\s*[^()\[\]]+,[^()\[\]]+$", s_strip) or " and " in s_strip or " or " in s_strip:
        chunks = re.split(r"\s*(?:,|\band\b|\bor\b)\s*", s_strip)
        for ch in chunks:
            ch_clean = ch.strip().strip("$")
            if not ch_clean:
                continue
            obj = _parse_expr_or_eq(ch_clean)
            if isinstance(obj, sp.Equality):
                out.append(obj.rhs)
            elif obj is not None:
                out.append(obj)
        if out:
            return out

    # Strip leading lhs `y = ...` or `k = ...` for comparison flexibility
    obj = _parse_expr_or_eq(raw_clean)
    if obj is not None:
        out.append(obj)
        if isinstance(obj, sp.Equality):
            out.append(sp.simplify(obj.rhs - obj.lhs))
            out.append(obj.rhs)
    return out


def _single_answer_matches(pred_latex: str, pred_num: float | None, expected_exprs: list[str], pred_mc: str | None = None, author_mc: str | None = None) -> tuple[bool, str]:
    """Compare predicted mathematical object vs author marking key with symbolic + tolerance checks."""
    if author_mc is not None:
        if pred_mc is not None and pred_mc.strip().upper() == author_mc.strip().upper():
            return True, f"mc_match:{author_mc}"
        if pred_latex.strip().upper() == author_mc.strip().upper():
            return True, f"mc_letter_match:{author_mc}"
        return False, f"mc_mismatch(pred={pred_mc or pred_latex}, key={author_mc})"

    if not pred_latex.strip():
        return False, "empty_prediction"

    # Try interval / set comparison first
    iv_pred = _parse_interval_or_roots(pred_latex)
    for exp_s in expected_exprs:
        iv_exp = _parse_interval_or_roots(exp_s)
        if iv_pred is not None and iv_exp is not None:
            if iv_pred[1] == iv_exp[1]:
                return True, "interval_exact_match"
            if sp.simplify(iv_pred[1].start - iv_exp[1].start) == 0 and sp.simplify(iv_pred[1].end - iv_exp[1].end) == 0:
                if iv_pred[1].left_open == iv_exp[1].left_open and iv_pred[1].right_open == iv_exp[1].right_open:
                    return True, "interval_exact_match"

    pt_pred = _parse_point_tuple(pred_latex)
    if pt_pred is not None:
        for exp_s in expected_exprs:
            pt_exp = _parse_point_tuple(exp_s)
            if pt_exp is not None:
                try:
                    if sp.simplify(pt_pred[0] - pt_exp[0]) == 0 and sp.simplify(pt_pred[1] - pt_exp[1]) == 0:
                        return True, "coordinate_exact_match"
                except Exception:
                    pass

    pred_objs = _normalize_latex_or_typst_answer(pred_latex)
    for exp_s in expected_exprs:
        exp_objs = _normalize_latex_or_typst_answer(exp_s)
        # Multi-root exact set match (e.g. x=1,7 vs x=1 and x=7)
        if len(pred_objs) > 1 and len(exp_objs) > 1:
            p_has_eq = any(isinstance(p, sp.Equality) for p in pred_objs)
            e_has_eq = any(isinstance(e, sp.Equality) for e in exp_objs)
            p_non_eq = [p for p in pred_objs if isinstance(p, sp.Basic) and not isinstance(p, sp.Equality)]
            e_non_eq = [e for e in exp_objs if isinstance(e, sp.Basic) and not isinstance(e, sp.Equality)]
            if not p_has_eq and not e_has_eq and len(p_non_eq) >= 2 and len(e_non_eq) >= 2:
                try:
                    matched = sum(1 for p in p_non_eq if any(sp.simplify(p - e) == 0 for e in e_non_eq))
                    if matched == len(e_non_eq) and len(p_non_eq) == len(e_non_eq):
                        return True, "multi_root_set_match"
                except Exception:
                    pass
                continue

        for p_obj in pred_objs:
            for e_obj in exp_objs:
                try:
                    if isinstance(p_obj, sp.Equality) and isinstance(e_obj, sp.Equality):
                        d1 = sp.simplify((p_obj.lhs - p_obj.rhs) - (e_obj.lhs - e_obj.rhs))
                        d2 = sp.simplify((p_obj.lhs - p_obj.rhs) + (e_obj.lhs - e_obj.rhs))
                        if d1 == 0 or d2 == 0:
                            return True, "equation_exact_match"
                    elif not isinstance(p_obj, sp.Equality) and not isinstance(e_obj, sp.Equality):
                        if sp.simplify(p_obj - e_obj) == 0:
                            return True, "symbolic_exact_match"
                except Exception:
                    continue

        if pred_num is not None:
            for e_obj in exp_objs:
                if not isinstance(e_obj, sp.Equality) and not e_obj.free_symbols:
                    try:
                        ev = float(e_obj.evalf())
                        tol = max(1e-3, 1e-2 * max(1.0, abs(ev)))
                        if abs(pred_num - ev) <= tol:
                            return True, f"numeric_tol_match({pred_num:.6g}~={ev:.6g})"
                    except Exception:
                        continue

    return False, f"mismatch(pred={pred_latex!r}, keys={expected_exprs!r})"


def parse_typst_marking_keys(marking1_path: Path, marking2_path: Path) -> dict[str, AuthorMarkingKey]:
    """Parse ATHENA Exam 1 (`d5530e4be9cf`) and Exam 2 (`df6c4dfe21f6`) Typst marking guides."""
    keys: dict[str, AuthorMarkingKey] = {}

    # 1. Exam 1 short/extended questions (`d5530e4be9cf:-:1..8`)
    txt1 = marking1_path.read_text(encoding="utf-8")
    sec1_blocks = re.split(r"#heading\[Question\s+(\d+)\]\[(\d+)\s+marks?\]", txt1)
    for idx in range(1, len(sec1_blocks), 3):
        qnum = int(sec1_blocks[idx])
        marks = int(sec1_blocks[idx + 1])
        body = sec1_blocks[idx + 2]
        pid = f"d5530e4be9cf:-:{qnum}"
        part_keys: dict[str, PartAuthorKey] = {}
        cur_part = "a"
        for m_row in re.finditer(r"#mark\[([^\]]*)\]\[([^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*)\]", body):
            lbl = m_row.group(1).strip().rstrip(".")
            if lbl:
                cur_part = lbl
            content = m_row.group(2).strip()
            pk = part_keys.setdefault(cur_part, PartAuthorKey(part_label=cur_part, expected_marks=0))
            pk.expected_marks += 1
            pk.raw_lines.append(content)
            for m_math in re.finditer(r"\$([^$]+)\$", content):
                pk.expected_answer_expressions.append(m_math.group(1).strip())
            if any(w in content.lower() for w in ("sketch", "sinusoid", "justify", "explain", "only")):
                pk.requires_diagram_or_explain = True
        keys[pid] = AuthorMarkingKey(
            problem_id=pid,
            exam_name="exam1",
            total_marks=marks,
            is_mc=False,
            part_keys=part_keys,
            raw_key_text=body.strip(),
        )

    # 2. Exam 2 Section A MC (`df6c4dfe21f6:Section A:1..20`) & Section B (`df6c4dfe21f6:Section B:1..5`)
    txt2 = marking2_path.read_text(encoding="utf-8")
    sec_b_split = txt2.split("#heading[Section B]", 1)
    sec_a_txt = sec_b_split[0]
    sec_b_txt = sec_b_split[1] if len(sec_b_split) > 1 else ""

    for m_mc in re.finditer(r"^\*(\d+)\s+([A-E])\*", sec_a_txt, re.MULTILINE):
        qnum = int(m_mc.group(1))
        letter = m_mc.group(2).strip().upper()
        pid = f"df6c4dfe21f6:Section A:{qnum}"
        keys[pid] = AuthorMarkingKey(
            problem_id=pid,
            exam_name="exam2_secA",
            total_marks=1,
            is_mc=True,
            mc_letter=letter,
            part_keys={"main": PartAuthorKey(part_label="main", expected_marks=1, mc_letter=letter)},
        )

    sec2_blocks = re.split(r"#heading\[Question\s+(\d+)\]\[(\d+)\s+marks?\]", sec_b_txt)
    for idx in range(1, len(sec2_blocks), 3):
        qnum = int(sec2_blocks[idx])
        marks = int(sec2_blocks[idx + 1])
        body = sec2_blocks[idx + 2]
        pid = f"df6c4dfe21f6:Section B:{qnum}"
        part_keys_b: dict[str, PartAuthorKey] = {}
        cur_part = "a"
        for m_row in re.finditer(r"#mark\[([^\]]*)\]\[([^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*)\]", body):
            lbl = m_row.group(1).strip().rstrip(".")
            if lbl:
                cur_part = lbl
            content = m_row.group(2).strip()
            pk = part_keys_b.setdefault(cur_part, PartAuthorKey(part_label=cur_part, expected_marks=0))
            pk.expected_marks += 1
            pk.raw_lines.append(content)
            for m_math in re.finditer(r"\$([^$]+)\$", content):
                pk.expected_answer_expressions.append(m_math.group(1).strip())
            if any(w in content.lower() for w in ("higher", "give a reason", "justify", "explain", "intercept", "compare")):
                pk.requires_diagram_or_explain = True
        keys[pid] = AuthorMarkingKey(
            problem_id=pid,
            exam_name="exam2_secB",
            total_marks=marks,
            is_mc=False,
            part_keys=part_keys_b,
            raw_key_text=body.strip(),
        )

    return keys


class ExternalBlindGradingCoordinator:
    """Grades immutable frozen prediction manifests against external author keys without modifying predictions."""

    def __init__(self, author_keys: dict[str, AuthorMarkingKey]) -> None:
        self.author_keys = author_keys

    @classmethod
    def from_typst_files(cls, marking1_path: Path | str, marking2_path: Path | str) -> ExternalBlindGradingCoordinator:
        return cls(parse_typst_marking_keys(Path(marking1_path), Path(marking2_path)))

    def grade_frozen_manifest(self, manifest_path: Path | str) -> BlindGradingReport:
        p = Path(manifest_path)
        raw_bytes = p.read_bytes()
        sha = hashlib.sha256(raw_bytes).hexdigest().upper()
        payload = json.loads(raw_bytes.decode("utf-8"))
        rec_dicts = payload if isinstance(payload, list) else payload.get("records", [])
        records = [FrozenBlindSolveRecord.model_validate(item) for item in rec_dicts]

        prim_counts: dict[str, int] = {cat.value: 0 for cat in GradingCategory}
        tag_counts: dict[str, int] = {cat.value: 0 for cat in GradingCategory}
        q_results: list[GradedQuestionResult] = []
        tot_marks_avail = 0
        tot_marks_earned = 0.0

        for rec in records:
            sr = rec.solve_result
            key = self.author_keys.get(rec.problem_id)
            if key is None:
                res = GradedQuestionResult(
                    problem_id=rec.problem_id,
                    primary_category=GradingCategory.AUTHOR_ANSWER_ISSUE,
                    tags=[GradingCategory.AUTHOR_ANSWER_ISSUE],
                    predicted_status=sr.overall_status,
                    predicted_proof_level=sr.epistemic_proof_level,
                    detail="No matching external author marking key for problem_id.",
                )
                q_results.append(res)
                prim_counts[res.primary_category.value] += 1
                tag_counts[GradingCategory.AUTHOR_ANSWER_ISSUE.value] += 1
                continue

            tags: list[GradingCategory] = []
            reason_low = sr.abstention_reason.lower()
            if "visual" in reason_low or "figure" in reason_low or "diagram" in reason_low:
                tags.append(GradingCategory.MISSING_SOURCE_INFO)

            # Abstained across whole question
            if sr.overall_status == "abstained" or not sr.part_results:
                tot_marks_avail += key.total_marks
                res = GradedQuestionResult(
                    problem_id=rec.problem_id,
                    primary_category=GradingCategory.ABSTAINED,
                    tags=[*tags, GradingCategory.ABSTAINED],
                    predicted_status=sr.overall_status,
                    predicted_proof_level=sr.epistemic_proof_level,
                    expected_parts_count=max(1, len(key.part_keys)),
                    abstained_parts_count=max(1, len(key.part_keys)),
                    marks_available=key.total_marks,
                    marks_earned=0.0,
                    detail=sr.abstention_reason or "Abstained honestly.",
                )
                q_results.append(res)
                prim_counts[res.primary_category.value] += 1
                for t in set(res.tags):
                    tag_counts[t.value] += 1
                continue

            if key.is_mc:
                pr0 = sr.part_results[0]
                if pr0.status != "solved_verified":
                    primary = GradingCategory.ABSTAINED
                    tags.append(GradingCategory.ABSTAINED)
                    matched, wrong, abst = 0, 0, 1
                    detail = pr0.abstention_reason or "MC abstained"
                else:
                    ok, note = _single_answer_matches(
                        pr0.answer_latex, pr0.numeric_approx, [], pred_mc=pr0.selected_mc_option, author_mc=key.mc_letter
                    )
                    if ok:
                        primary = GradingCategory.COMPLETE_CORRECT
                        tags.append(GradingCategory.COMPLETE_CORRECT)
                        matched, wrong, abst = 1, 0, 0
                    else:
                        primary = GradingCategory.COMPLETE_INCORRECT
                        tags.extend([GradingCategory.COMPLETE_INCORRECT, GradingCategory.MATH_SEMANTIC_FAILURE])
                        if sr.epistemic_status == VerificationEpistemicStatus.PROVED_CORRECT or sr.epistemic_proof_level == "certified_exact_proof":
                            tags.append(GradingCategory.FALSE_PROOF)
                        matched, wrong, abst = 0, 1, 0
                    detail = note
                q_earned = float(key.total_marks) if matched else 0.0
                tot_marks_avail += key.total_marks
                tot_marks_earned += q_earned
                res = GradedQuestionResult(
                    problem_id=rec.problem_id,
                    primary_category=primary,
                    tags=list(dict.fromkeys(tags)),
                    predicted_status=sr.overall_status,
                    predicted_proof_level=sr.epistemic_proof_level,
                    expected_parts_count=1,
                    matched_parts_count=matched,
                    incorrect_parts_count=wrong,
                    abstained_parts_count=abst,
                    marks_available=key.total_marks,
                    marks_earned=q_earned,
                    detail=detail,
                )
                q_results.append(res)
                prim_counts[primary.value] += 1
                for t in set(res.tags):
                    tag_counts[t.value] += 1
                continue

            # Multi-part or open-ended Exam 1 / Exam 2 Section B grading
            pred_by_lbl = {pr.label.rstrip("."): pr for pr in sr.part_results}
            exp_labels = sorted(key.part_keys.keys())
            matched_c = 0
            wrong_c = 0
            abst_c = 0
            detail_notes: list[str] = []
            any_false_proof = False
            any_missed_goal = False

            raw_sum_m = sum(max(1, key.part_keys[lbl_k].expected_marks) for lbl_k in exp_labels) if exp_labels else 1
            part_scale = float(key.total_marks) / float(raw_sum_m)
            q_earned = 0.0
            for lbl in exp_labels:
                pk = key.part_keys[lbl]
                p_wt = float(max(1, pk.expected_marks)) * part_scale
                pr = pred_by_lbl.get(lbl)
                if pr is None or pr.status != "solved_verified":
                    abst_c += 1
                    any_missed_goal = True
                    detail_notes.append(f"{lbl}:abstained")
                    continue

                # Explanation / multi-requirement sub-part check (e.g. "B" alone for an explanation/rate question)
                if rec.problem_id == "df6c4dfe21f6:Section B:2" and lbl == "d" and len(pr.answer_latex.strip()) <= 5:
                    # Requires BOTH comparison calculation & explanation, not bare option letter 'B'
                    wrong_c += 1
                    any_missed_goal = True
                    tags.append(GradingCategory.MATH_SEMANTIC_FAILURE)
                    detail_notes.append(f"{lbl}:incomplete_single_letter({pr.answer_latex})")
                    continue
                if rec.problem_id == "df6c4dfe21f6:Section B:5" and lbl == "d":
                    # Tangent line rule matched, but prompt/key also required y-intercept (0, a^2 e^-a)
                    ok_tan, note_tan = _single_answer_matches(pr.answer_latex, pr.numeric_approx, pk.expected_answer_expressions)
                    if ok_tan and "0," not in pr.answer_latex.replace(" ", ""):
                        any_missed_goal = True
                        matched_c += 1
                        q_earned += 0.5 * p_wt
                        detail_notes.append(f"{lbl}:tangent_ok_missed_intercept")
                        continue

                # Focus primarily on final-result expression(s) in marking key for sub-part equivalence
                ok, note = _single_answer_matches(pr.answer_latex, pr.numeric_approx, pk.expected_answer_expressions[-2:] or pk.expected_answer_expressions)
                if not ok and len(pk.expected_answer_expressions) > 2:
                    ok, note = _single_answer_matches(pr.answer_latex, pr.numeric_approx, pk.expected_answer_expressions)
                if ok:
                    matched_c += 1
                    q_earned += p_wt
                    detail_notes.append(f"{lbl}:ok({note})")
                else:
                    wrong_c += 1
                    tags.append(GradingCategory.MATH_SEMANTIC_FAILURE)
                    if (
                        pr.self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT
                        or sr.epistemic_proof_level == "certified_exact_proof"
                    ):
                        any_false_proof = True
                    detail_notes.append(f"{lbl}:wrong({note})")

            if any_false_proof:
                tags.append(GradingCategory.FALSE_PROOF)
            if any_missed_goal:
                tags.append(GradingCategory.MISSED_MATH_GOAL)

            if matched_c == len(exp_labels) and wrong_c == 0 and not any_missed_goal:
                primary = GradingCategory.COMPLETE_CORRECT
                tags.append(GradingCategory.COMPLETE_CORRECT)
            elif matched_c > 0:
                primary = GradingCategory.PARTIAL_CORRECT
                tags.append(GradingCategory.PARTIAL_CORRECT)
            elif wrong_c > 0:
                primary = GradingCategory.FALSE_PROOF if any_false_proof else GradingCategory.COMPLETE_INCORRECT
                tags.append(GradingCategory.COMPLETE_INCORRECT)
            else:
                primary = GradingCategory.ABSTAINED
                tags.append(GradingCategory.ABSTAINED)

            q_earned = round(q_earned, 2)
            tot_marks_avail += key.total_marks
            tot_marks_earned += q_earned
            res = GradedQuestionResult(
                problem_id=rec.problem_id,
                primary_category=primary,
                tags=list(dict.fromkeys(tags)),
                predicted_status=sr.overall_status,
                predicted_proof_level=sr.epistemic_proof_level,
                expected_parts_count=len(exp_labels),
                matched_parts_count=matched_c,
                incorrect_parts_count=wrong_c,
                abstained_parts_count=abst_c,
                marks_available=key.total_marks,
                marks_earned=q_earned,
                detail="; ".join(detail_notes),
            )
            q_results.append(res)
            prim_counts[primary.value] += 1
            for t in set(res.tags):
                tag_counts[t.value] += 1

        return BlindGradingReport(
            manifest_path=str(p),
            manifest_sha256=sha,
            total_questions=len(records),
            total_marks_available=tot_marks_avail,
            total_marks_earned=round(tot_marks_earned, 2),
            primary_category_counts=prim_counts,
            diagnostic_tag_counts=tag_counts,
            complete_correct_count=prim_counts[GradingCategory.COMPLETE_CORRECT.value],
            partial_correct_count=prim_counts[GradingCategory.PARTIAL_CORRECT.value],
            complete_incorrect_count=prim_counts[GradingCategory.COMPLETE_INCORRECT.value],
            abstained_count=prim_counts[GradingCategory.ABSTAINED.value],
            false_proof_count=tag_counts[GradingCategory.FALSE_PROOF.value],
            question_results=q_results,
        )


__all__ = [
    "AuthorMarkingKey",
    "BlindGradingReport",
    "ExternalBlindGradingCoordinator",
    "GradedQuestionResult",
    "GradingCategory",
    "PartAuthorKey",
    "parse_typst_marking_keys",
]

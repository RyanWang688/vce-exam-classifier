"""Independent Candidate Solver verifying generated VCE questions strictly from public question text (no blueprint leakage)."""

from __future__ import annotations

import re

import sympy as sp

from mie.data.schemas import (
    CanonicalQuestion,
    QuestionType,
    StrictModel,
    VerificationEpistemicStatus,
)
from mie.math_engine import MathVerificationEngine, extract_latex_blocks, parse_math_expression
from mie.math_semantic import extract_multipart_dependencies


class IndependentSolveReport(StrictModel):
    source_id: str
    passed: bool
    status: VerificationEpistemicStatus
    marks_consistent: bool
    options_distinct: bool
    multipart_coherent: bool
    answers_parseable: bool
    recomputed_checks: list[str]
    defects: list[str]


class IndependentCandidateSolver:
    """Solves and audits CanonicalQuestion strictly from observable stem/parts/options/answers without generator state."""

    def __init__(self, verifier: MathVerificationEngine | None = None) -> None:
        self.verifier = verifier or MathVerificationEngine()

    def verify_question(self, q: CanonicalQuestion) -> IndependentSolveReport:
        defects: list[str] = []
        checks: list[str] = []

        # 1. Mark & SubPart consistency
        marks_ok = q.marks > 0 and (not q.parts or sum(p.marks for p in q.parts) == q.marks)
        if not marks_ok:
            defects.append("Sub-part marks sum does not equal question total marks")

        # 2. MC option uniqueness & answer mapping
        opts_ok = True
        if q.question_type == QuestionType.MULTIPLE_CHOICE:
            if len(q.options) < 4:
                opts_ok = False
                defects.append("Multiple choice question has < 4 options")
            else:
                for i in range(len(q.options)):
                    for j in range(i + 1, len(q.options)):
                        if q.options[i].strip() == q.options[j].strip():
                            opts_ok = False
                            defects.append(f"Duplicate MC options {i} and {j}")
                        else:
                            eq = self.verifier.verify_equivalence(q.options[i], q.options[j])
                            if eq.status == VerificationEpistemicStatus.PROVED_CORRECT:
                                opts_ok = False
                                defects.append(f"Mathematically equivalent MC options {i} and {j}")

        # 3. Parseable answers & multipart dependencies
        ans_ok = bool(q.answers)
        for ans in q.answers:
            if ans.label.upper() == "MC":
                if ans.value_latex.strip().upper() not in ("A", "B", "C", "D", "E"):
                    ans_ok = False
                    defects.append(f"Invalid MC answer letter: {ans.value_latex}")
            else:
                pm = parse_math_expression(ans.value_latex)
                if not pm.parse_ok:
                    ans_ok = False
                    defects.append(f"Unparseable structured answer {ans.label}: {ans.value_latex}")

        mp_ok = True
        if q.parts:
            mp_ir = extract_multipart_dependencies(q)
            ans_labels = {a.label for a in q.answers}
            if not {p.label for p in q.parts}.issubset(ans_labels):
                mp_ok = False
                defects.append("Missing structured answer for one or more sub-parts")
            checks.append(f"multipart_deps={len(mp_ir.metadata.get('part_dependencies', []))}")

        # 4. Blind stem recomputation check (independent of blueprint or solution text)
        recomp_ok = True
        stem_blocks = extract_latex_blocks(q.stem)
        ans_by_label = {a.label: a for a in q.answers}
        tagged_blocks: list[tuple[str, str]] = [(blk, q.answers[-1].value_latex if q.answers else "") for blk in stem_blocks]
        for idx_p, p in enumerate(q.parts):
            p_ans = ans_by_label.get(p.label) or (q.answers[idx_p] if idx_p < len(q.answers) else None)
            target_val = p_ans.value_latex if p_ans is not None else (q.answers[-1].value_latex if q.answers else "")
            for blk in extract_latex_blocks(p.text):
                tagged_blocks.append((blk, target_val))

        # Check explicit definite integral block matched against its corresponding part/MC answer
        for blk, target_val in tagged_blocks:
            m_int = re.search(r"\\int_\{?([^}]+)\}?\^\{?([^}]+)\}?\s*(.+?)\s*(?:\\,?d|d)x\b", blk)
            if m_int and q.answers:
                lo, hi, integrand = m_int.groups()
                cand_val = (
                    q.options[ord(q.answers[-1].value_latex.upper()) - 65]
                    if q.question_type == QuestionType.MULTIPLE_CHOICE and len(q.options) >= 4
                    else target_val
                )
                vr = self.verifier.verify_definite_integral(integrand, lo, hi, cand_val)
                checks.append(f"independent_def_int={vr.status.value}")
                if vr.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                    recomp_ok = False
                    defects.append(f"Independent definite integral disagreed with {cand_val}")
                break

        # Check explicit f(x) = ... and f'(x) differentiation request
        m_fx = re.search(r"f\s*\(\s*x\s*\)\s*=\s*(.+)$", stem_blocks[0] if stem_blocks else "")
        if m_fx and q.answers:
            fx_raw = m_fx.group(1).rstrip(r"\)").strip()
            p_fx = parse_math_expression(fx_raw)
            if p_fx.parse_ok and p_fx.sympy_obj is not None and any("f'(x)" in t or "derivative" in t.lower() or "gradient" in t.lower() for t in [q.stem] + [pt.text for pt in q.parts]):
                # Locate first derivative answer if MC or part a
                cand_df = q.options[ord(q.answers[0].value_latex.upper()) - 65] if q.question_type == QuestionType.MULTIPLE_CHOICE and len(q.options) >= 4 else q.answers[0].value_latex
                p_df = parse_math_expression(cand_df)
                if p_df.parse_ok and p_df.sympy_obj is not None and not isinstance(p_df.sympy_obj, (sp.Number, sp.Integer)):
                    vr = self.verifier.verify_derivative(fx_raw, cand_df)
                    checks.append(f"independent_deriv={vr.status.value}")
                    if vr.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                        recomp_ok = False
                        defects.append(f"Independent derivative of f(x)={fx_raw} disagreed with {cand_df}")

        passed = marks_ok and opts_ok and mp_ok and ans_ok and recomp_ok and not defects
        status = VerificationEpistemicStatus.PROVED_CORRECT if passed else (
            VerificationEpistemicStatus.PROVED_INCORRECT if (not marks_ok or not opts_ok or not recomp_ok) else VerificationEpistemicStatus.UNVERIFIABLE
        )
        return IndependentSolveReport(
            source_id=q.source_id,
            passed=passed,
            status=status,
            marks_consistent=marks_ok,
            options_distinct=opts_ok,
            multipart_coherent=mp_ok,
            answers_parseable=ans_ok,
            recomputed_checks=checks,
            defects=defects,
        )

"""Phase VI SAPIENCE: Universal Mathematical World Model & Problem State Representation."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Literal

from pydantic import ConfigDict, Field

from mie.data.schemas import QuestionType, StrictModel, Subject, VerificationEpistemicStatus
from mie.math_engine.latex_parser import extract_latex_blocks, parse_math_expression
from mie.reasoning.extractor import QuestionStructureExtractor, split_inline_mc_options
from mie.reasoning.ir import (
    QuestionReasoningIR,
    SolvedPartResult,
    SolverInputPart,
    SolverInputQuestion,
)


class VisualMathEvidence(StrictModel):
    """Structured visual/diagram mathematical evidence supplied upstream (never fabricated)."""

    points: list[tuple[str, str]] = Field(default_factory=list)
    x_intercepts: list[str] = Field(default_factory=list)
    y_intercept: str | None = None
    vertical_asymptotes: list[str] = Field(default_factory=list)
    horizontal_asymptotes: list[str] = Field(default_factory=list)
    shaded_intervals: list[tuple[str, str]] = Field(default_factory=list)
    discrete_table: list[tuple[str, str]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    source_verified: bool = False
    asset_refs: list[str] = Field(default_factory=list)
    extraction_method: str = "unverified"
    uncertainty_notes: list[str] = Field(default_factory=list)


class AnonymousStudentProblem(StrictModel):
    """Answer-isolated student-visible mathematical problem consumed by SAPIENCE."""

    model_config = ConfigDict(extra="forbid")

    problem_id: str
    subject: Subject = Subject.MATHEMATICAL_METHODS
    question_type: QuestionType = QuestionType.SHORT_ANSWER
    marks: int = Field(default=1, ge=0)
    stem: str
    parts: list[SolverInputPart] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)
    visual_evidence: VisualMathEvidence | None = None
    has_figure: bool = False
    formula_evidence_clean: bool = True
    formula_evidence_verified: bool = False
    uncertainty_flags: list[str] = Field(default_factory=list)

    @classmethod
    def from_solver_input(
        cls,
        q: SolverInputQuestion,
        *,
        visual_evidence: VisualMathEvidence | None = None,
    ) -> AnonymousStudentProblem:
        return cls(
            problem_id=q.source_id,
            subject=q.subject,
            question_type=q.question_type,
            marks=q.marks,
            stem=q.stem,
            parts=list(q.parts),
            options=list(q.options),
            visual_evidence=visual_evidence,
            has_figure=q.has_figure,
            formula_evidence_clean=q.formula_evidence_clean,
            uncertainty_flags=list(q.uncertainty_flags),
        )

    def to_solver_input(self) -> SolverInputQuestion:
        return SolverInputQuestion(
            source_id=self.problem_id,
            subject=self.subject,
            question_type=self.question_type,
            marks=self.marks,
            stem=self.stem,
            parts=list(self.parts),
            options=list(self.options),
            has_figure=self.has_figure,
            formula_evidence_clean=self.formula_evidence_clean,
            uncertainty_flags=list(self.uncertainty_flags),
        )


class DerivedFact(StrictModel):
    """Single verifiable mathematical derivation step in the SAPIENCE proof state."""

    fact_id: str
    theorem_id: str
    part_label: str = ""
    kind: Literal["expression", "equation", "domain", "parameter", "solution_set", "mc_choice", "constraint"]
    latex: str
    target_symbol: str = ""
    numeric_approx: float | None = None
    domain_condition: str = ""
    units: str = ""
    assumptions: list[str] = Field(default_factory=list)
    verified: bool = False
    verification_note: str = ""
    derived_bindings: dict[str, str] = Field(default_factory=dict)


class ProblemTarget(StrictModel):
    """Decomposed mathematical target for a whole question or sub-part."""

    part_label: str = ""
    prompt_text: str
    target_symbols: list[str] = Field(default_factory=list)
    domain_hints: list[str] = Field(default_factory=list)
    intent_tags: list[str] = Field(default_factory=list)
    mc_options: list[str] = Field(default_factory=list)
    legacy_goal_kind: str = ""


class MathProblemState(StrictModel):
    """Mutable working world state operated on by composable mathematical theorems."""

    problem: AnonymousStudentProblem
    reasoning_ir: QuestionReasoningIR
    raw_equations: list[str] = Field(default_factory=list)
    raw_expressions: list[str] = Field(default_factory=list)
    inequalities: list[str] = Field(default_factory=list)
    bindings: dict[str, str] = Field(default_factory=dict)
    derived_facts: list[DerivedFact] = Field(default_factory=list)
    theorems_attempted: list[str] = Field(default_factory=list)
    theorems_succeeded: list[str] = Field(default_factory=list)
    alternative_paths_checked: list[str] = Field(default_factory=list)


class SapienceSolveResult(StrictModel):
    """Complete verified mathematical cognitive output returned by SapienceReasoner/NOESIS."""

    problem_id: str
    overall_status: Literal["solved_verified", "partial_solved", "abstained", "failed_verification"]
    supported: bool
    all_parts_solved: bool
    part_results: list[SolvedPartResult] = Field(default_factory=list)
    reasoning_ir: QuestionReasoningIR
    theorems_used: list[str] = Field(default_factory=list)
    derived_facts: list[DerivedFact] = Field(default_factory=list)
    alternative_paths_checked: list[str] = Field(default_factory=list)
    verification_certificate: list[str] = Field(default_factory=list)
    constraint_fidelity_verified: bool = False
    obligations_total: int = 0
    obligations_verified: int = 0
    epistemic_proof_level: Literal[
        "certified_exact_proof",
        "derived_single_path_unverified",
        "refuted_conflict",
        "abstained_honest",
    ] = "abstained_honest"
    abstention_reason: str = ""
    epistemic_status: VerificationEpistemicStatus = VerificationEpistemicStatus.UNVERIFIABLE
    engine_version: str = "mie-sapience-v6.0"
    latency_ms: float = 0.0


TheoremApplyFn = Callable[[MathProblemState, ProblemTarget], list[DerivedFact]]


class ProblemStateBuilder:
    """Constructs a structured MathProblemState directly from an AnonymousStudentProblem."""

    def __init__(self, extractor: QuestionStructureExtractor | None = None) -> None:
        self.extractor = extractor or QuestionStructureExtractor()

    def build(self, problem: AnonymousStudentProblem) -> tuple[MathProblemState, list[ProblemTarget]]:
        solver_q = problem.to_solver_input()
        prompt_stem = solver_q.stem or ""
        opts = list(solver_q.options)
        if solver_q.question_type == QuestionType.MULTIPLE_CHOICE and len(opts) < 4:
            split_prompt, split_opts = split_inline_mc_options(prompt_stem)
            if len(split_opts) >= 4:
                prompt_stem = split_prompt
                opts = split_opts

        ir = self.extractor.extract(solver_q)
        raw_eqs: list[str] = []
        raw_exprs: list[str] = []
        ineqs: list[str] = []

        all_texts = [prompt_stem, *(p.text for p in solver_q.parts)]
        for txt in all_texts:
            for blk in extract_latex_blocks(txt):
                clean = blk.strip()
                for dl, dr in ((r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")):
                    if clean.startswith(dl) and clean.endswith(dr):
                        clean = clean[len(dl) : len(clean) - len(dr)].strip()
                        break
                if any(op in clean for op in ("<", ">", r"\le", r"\ge", r"\leq", r"\geq")):
                    if clean not in ineqs:
                        ineqs.append(clean)
                elif "=" in clean and clean not in raw_eqs:
                    raw_eqs.append(clean)
                elif clean not in raw_exprs:
                    pm = parse_math_expression(clean)
                    if pm.parse_ok:
                        raw_exprs.append(clean)

        targets: list[ProblemTarget] = []
        for g in ir.goals:
            t_txt = g.raw_prompt
            t_low = t_txt.lower()
            intent: list[str] = [g.goal_kind.value]
            if "factor" in t_low or "factor" in prompt_stem.lower():
                intent.append("factor_theorem")
            if (
                "in terms of" in t_low
                or "in terms of" in prompt_stem.lower()
                or ("make " in prompt_stem.lower() and "subject" in prompt_stem.lower())
            ):
                intent.append("express_in_terms_of")
            if "inverse" in t_low or "f^{-1}" in t_txt or "f^-1" in t_txt:
                intent.append("inverse_analysis")
            if "infinitely many" in t_low or "no solution" in t_low or "unique solution" in t_low:
                intent.append("parametric_linear_regime")
            if "f(f(" in prompt_stem.replace(" ", "") or "g(f(" in prompt_stem.replace(" ", "") or "f(g(" in prompt_stem.replace(" ", ""):
                intent.append("function_composition")
            if "domain" in t_low or "domain" in prompt_stem.lower():
                intent.append("maximal_domain")
            if "shaded" in t_low or "shaded" in prompt_stem.lower() or problem.visual_evidence is not None:
                intent.append("visual_reasoning")

            target_syms: list[str] = []
            if g.target_symbol:
                target_syms.append(g.target_symbol)
            m_terms = re.search(r"express\s+[\\(\$\s]*([a-zA-Z])\s*[\\)\$\s]*in\s+terms\s+of", t_low)
            if m_terms and m_terms.group(1) not in target_syms:
                target_syms.insert(0, m_terms.group(1))
            m_val = re.search(r"(?:value|values)\s+of\s+[\\(\$\s]*([a-zA-Z])\b", t_low)
            if m_val and m_val.group(1) not in target_syms:
                target_syms.append(m_val.group(1))

            targets.append(
                ProblemTarget(
                    part_label=g.part_label,
                    prompt_text=t_txt,
                    target_symbols=target_syms,
                    domain_hints=list(ir.domain_constraints),
                    intent_tags=list(dict.fromkeys(intent)),
                    mc_options=opts if not g.part_label or solver_q.question_type == QuestionType.MULTIPLE_CHOICE else [],
                    legacy_goal_kind=g.goal_kind.value,
                )
            )

        state = MathProblemState(
            problem=problem,
            reasoning_ir=ir,
            raw_equations=raw_eqs,
            raw_expressions=raw_exprs,
            inequalities=ineqs,
        )
        return state, targets

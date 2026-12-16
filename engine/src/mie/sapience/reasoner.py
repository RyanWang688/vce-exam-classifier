"""Phase VI SAPIENCE: Universal Composable Theorem Search & Self-Verification Engine."""

from __future__ import annotations

import time
from typing import Any

import sympy as sp
from sympy.core.function import AppliedUndef

from mie.data.schemas import QuestionType, VerificationEpistemicStatus
from mie.math_engine.latex_parser import parse_math_expression
from mie.math_engine.verifier import MathVerificationEngine
from mie.reasoning.ir import GoalKind, ReasoningStep, SolvedPartResult, SolverInputQuestion
from mie.sapience.knowledge import TheoremLibrary
from mie.sapience.world_model import (
    AnonymousStudentProblem,
    DerivedFact,
    MathProblemState,
    ProblemStateBuilder,
    SapienceSolveResult,
    VisualMathEvidence,
)


def _has_unevaluated_cas_noun(expr_latex: str) -> bool:
    """Reject unevaluated Integral/Derivative/Limit/Sum/cases nouns masquerading as closed answers."""
    if not expr_latex:
        return False
    if any(tok in expr_latex for tok in (r"\int", r"\lim", r"\sum", r"\begin{cases}")):
        return True
    pm = parse_math_expression(expr_latex)
    if pm.parse_ok and isinstance(pm.sympy_obj, sp.Basic):
        if pm.sympy_obj.has(sp.Integral, sp.Derivative, sp.Limit, sp.Sum, sp.Piecewise):
            return True
    return False


def _to_goal_kind(tag: str) -> GoalKind:
    try:
        return GoalKind(tag)
    except ValueError:
        return GoalKind.EVAL_EXPRESSION


class SapienceReasoner:
    """Goal-directed, knowledge-driven mathematical reasoner with strict verification & honest abstention."""

    def __init__(
        self,
        *,
        verifier: MathVerificationEngine | None = None,
        library: TheoremLibrary | None = None,
        disabled_theorems: set[str] | None = None,
    ) -> None:
        self.verifier = verifier or MathVerificationEngine()
        self.library = library or TheoremLibrary(verifier=self.verifier, disabled_theorems=disabled_theorems)
        self.builder = ProblemStateBuilder(extractor=self.library.orchestrator.extractor)

    def _abstain_result(
        self,
        problem: AnonymousStudentProblem,
        state: MathProblemState,
        reason: str,
        t0: float,
    ) -> SapienceSolveResult:
        return SapienceSolveResult(
            problem_id=problem.problem_id,
            overall_status="abstained",
            supported=False,
            all_parts_solved=False,
            part_results=[],
            reasoning_ir=state.reasoning_ir,
            theorems_used=[],
            derived_facts=[],
            alternative_paths_checked=list(state.alternative_paths_checked),
            verification_certificate=[],
            constraint_fidelity_verified=False,
            obligations_total=len(state.reasoning_ir.goals),
            obligations_verified=0,
            epistemic_proof_level="abstained_honest",
            abstention_reason=reason,
            epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    def solve(
        self,
        question: AnonymousStudentProblem | SolverInputQuestion,
        *,
        visual_evidence: VisualMathEvidence | None = None,
    ) -> SapienceSolveResult:
        t0 = time.perf_counter()
        if isinstance(question, AnonymousStudentProblem):
            problem = (
                question.model_copy(update={"visual_evidence": visual_evidence})
                if visual_evidence is not None
                else question
            )
        else:
            problem = AnonymousStudentProblem.from_solver_input(question, visual_evidence=visual_evidence)
        state, targets = self.builder.build(problem)
        ir = state.reasoning_ir

        raw_all = "\n".join([problem.stem, *(p.text for p in problem.parts)])
        if (
            ir.has_unusable_evidence
            or not problem.formula_evidence_clean
            or "upstream_source_uncertainty" in ir.abstention_triggers
            or "\ufffd" in raw_all
        ):
            return self._abstain_result(problem, state, "Abstention: unusable or corrupted upstream formula evidence.", t0)

        # Strict visual boundary: only proceed on visual problems when verified VisualMathEvidence is provided
        if ir.requires_visual_context and (problem.visual_evidence is None or not problem.visual_evidence.source_verified):
            return self._abstain_result(
                problem,
                state,
                "Abstention: question requires visual/diagram evidence not supplied in VisualMathEvidence.",
                t0,
            )

        if not targets:
            return self._abstain_result(problem, state, "No explicit mathematical targets extracted.", t0)

        active_theorems = self.library.active_theorems()
        part_results: list[SolvedPartResult] = []
        certificates: list[str] = []
        all_theorems_used: list[str] = []
        any_failed_verif = False

        for target in targets:
            # Skip unsolvable open proof/sketch prompts unless verified visual evidence resolves them
            if (
                target.legacy_goal_kind == GoalKind.UNSUPPORTED.value
                and "visual_reasoning" not in target.intent_tags
                and "factor_theorem" not in target.intent_tags
                and "parametric_linear_regime" not in target.intent_tags
                and "express_in_terms_of" not in target.intent_tags
                and "function_composition" not in target.intent_tags
                and "maximal_domain" not in target.intent_tags
            ):
                part_results.append(
                    SolvedPartResult(
                        label=target.part_label,
                        goal_kind=GoalKind.UNSUPPORTED,
                        status="abstained",
                        abstention_reason="Unsupported open-ended proof or graphical sketch prompt.",
                    )
                )
                continue

            cands: list[DerivedFact] = []
            for thm in active_theorems:
                state.theorems_attempted.append(thm.theorem_id)
                try:
                    produced = thm.apply(state, target)
                except Exception:
                    produced = []
                verified_facts = [
                    f for f in produced if f.verified and not _has_unevaluated_cas_noun(f.latex)
                ]
                if verified_facts:
                    cands.extend(verified_facts)
                    if thm.theorem_id not in state.theorems_succeeded:
                        state.theorems_succeeded.append(thm.theorem_id)
                    # Collect at most 2 independent theorem paths per part for cross-check, then stop
                    if len(cands) >= 2:
                        break

            if not cands:
                part_results.append(
                    SolvedPartResult(
                        label=target.part_label,
                        goal_kind=_to_goal_kind(target.legacy_goal_kind),
                        status="abstained",
                        abstention_reason=f"No active SAPIENCE theorem closed target cleanly (`{target.legacy_goal_kind}`).",
                    )
                )
                continue

            # Resolve MC choice vs open-ended answer and cross-check alternative derivations when present
            primary = cands[0]
            mc_letter: str | None = None
            if problem.question_type == QuestionType.MULTIPLE_CHOICE and target.mc_options:
                for cf in cands:
                    mc_letter = self.library.match_fact_to_mc(cf, target.mc_options)
                    if mc_letter is not None:
                        primary = cf
                        break
                if mc_letter is None:
                    part_results.append(
                        SolvedPartResult(
                            label=target.part_label,
                            goal_kind=_to_goal_kind(target.legacy_goal_kind),
                            status="abstained",
                            answer_latex=primary.latex,
                            abstention_reason="Derived mathematical expression did not uniquely match one MC option A..E.",
                        )
                    )
                    continue

            # Cross-check if a second independent theorem derived a distinct non-MC expression
            if len(cands) >= 2 and cands[0].theorem_id != cands[1].theorem_id and cands[0].kind != "mc_choice" and cands[1].kind != "mc_choice":
                c0, c1 = cands[0], cands[1]
                alt_tag = f"{c0.theorem_id} vs {c1.theorem_id}"
                state.alternative_paths_checked.append(alt_tag)
                l0, l1 = c0.latex, c1.latex
                pm0, pm1 = parse_math_expression(l0), parse_math_expression(l1)
                if pm0.parse_ok and pm1.parse_ok:
                    o0, o1 = pm0.sympy_obj, pm1.sympy_obj
                    if isinstance(o0, sp.Equality) and not isinstance(o1, sp.Equality) and isinstance(o0.lhs, (sp.Symbol, AppliedUndef)):
                        l0 = sp.latex(o0.rhs)
                    elif isinstance(o1, sp.Equality) and not isinstance(o0, sp.Equality) and isinstance(o1.lhs, (sp.Symbol, AppliedUndef)):
                        l1 = sp.latex(o1.rhs)
                eq_chk = self.verifier.verify_equivalence(l0, l1)
                if eq_chk.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                    # Honest disagreement detected: abstain rather than emit uncertified conflict!
                    any_failed_verif = True
                    part_results.append(
                        SolvedPartResult(
                            label=target.part_label,
                            goal_kind=_to_goal_kind(target.legacy_goal_kind),
                            status="failed_verification",
                            abstention_reason=f"Self-check conflict between {c0.theorem_id} and {c1.theorem_id}.",
                        )
                    )
                    continue
                if eq_chk.status == VerificationEpistemicStatus.PROVED_CORRECT:
                    certificates.append(f"{alt_tag}: agreed")
                elif eq_chk.status != VerificationEpistemicStatus.PROVED_INCORRECT:
                    part_results.append(
                        SolvedPartResult(
                            label=target.part_label,
                            goal_kind=_to_goal_kind(target.legacy_goal_kind),
                            status="abstained",
                            abstention_reason=f"Cross-check between {c0.theorem_id} and {c1.theorem_id} was inconclusive.",
                        )
                    )
                    continue

            state.derived_facts.append(primary)
            for bk, bv in primary.derived_bindings.items():
                state.bindings[bk] = bv
            if primary.theorem_id not in all_theorems_used:
                all_theorems_used.append(primary.theorem_id)
            certificates.append(f"{primary.theorem_id}:{primary.verification_note}")

            steps = [
                ReasoningStep(
                    step_num=1,
                    operation=primary.theorem_id.lower(),
                    formula_latex=primary.latex,
                    constraint_note=primary.verification_note,
                )
            ]
            part_results.append(
                SolvedPartResult(
                    label=target.part_label,
                    goal_kind=_to_goal_kind(target.legacy_goal_kind),
                    status="solved_verified",
                    answer_latex=mc_letter if mc_letter is not None else primary.latex,
                    exact_latex=primary.latex,
                    numeric_approx=primary.numeric_approx,
                    selected_mc_option=mc_letter,
                    domain_condition=primary.domain_condition,
                    units=primary.units,
                    steps=steps,
                    self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                    derived_bindings=dict(primary.derived_bindings),
                )
            )

        solved_cnt = sum(1 for pr in part_results if pr.status == "solved_verified")
        failed_cnt = sum(1 for pr in part_results if pr.status == "failed_verification")
        expected_labels = [p.label for p in problem.parts if p.label]
        solved_labels = {pr.label for pr in part_results if pr.status == "solved_verified"}
        all_expected_parts_ok = (not expected_labels or set(expected_labels).issubset(solved_labels)) and (
            len(part_results) >= max(1, len(problem.parts))
        )
        all_parts_ok = solved_cnt == len(part_results) and solved_cnt > 0 and all_expected_parts_ok

        if failed_cnt > 0 or any_failed_verif:
            overall: Any = "failed_verification"
            ep_status = VerificationEpistemicStatus.PROVED_INCORRECT
            proof_lvl: Any = "refuted_conflict"
        elif all_parts_ok:
            overall = "solved_verified"
            ep_status = VerificationEpistemicStatus.PROVED_CORRECT
            proof_lvl = "certified_exact_proof" if certificates else "derived_single_path_unverified"
        elif solved_cnt > 0:
            overall = "partial_solved"
            ep_status = VerificationEpistemicStatus.UNVERIFIABLE
            proof_lvl = "abstained_honest"
        else:
            overall = "abstained"
            ep_status = VerificationEpistemicStatus.UNVERIFIABLE
            proof_lvl = "abstained_honest"

        abstain_notes = "; ".join(pr.abstention_reason for pr in part_results if pr.abstention_reason)[:400]
        return SapienceSolveResult(
            problem_id=problem.problem_id,
            overall_status=overall,
            supported=solved_cnt > 0 and failed_cnt == 0,
            all_parts_solved=all_parts_ok,
            part_results=part_results,
            reasoning_ir=ir,
            theorems_used=all_theorems_used,
            derived_facts=list(state.derived_facts),
            alternative_paths_checked=list(state.alternative_paths_checked),
            verification_certificate=certificates,
            constraint_fidelity_verified=(failed_cnt == 0 and all_parts_ok and bool(certificates)),
            obligations_total=max(len(part_results), len(problem.parts)),
            obligations_verified=solved_cnt,
            epistemic_proof_level=proof_lvl,
            abstention_reason=abstain_notes,
            epistemic_status=ep_status,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

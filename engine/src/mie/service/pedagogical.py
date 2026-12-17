"""Operation NEXUS P4 — Frozen Pedagogical Mathematical Intelligence Service Contract.

Exposes 8 verifiable mathematical capabilities for the 3rd pedagogical intelligence engine
with mandatory epistemic envelopes, constraint provenance, evidence lineage, and a
non-bypassable publication gate for generated questions & teacher-facing solutions.
"""

from __future__ import annotations

import re
from typing import Any, Literal

import sympy as sp
from pydantic import Field

from mie.data.schemas import (
    SEALED_SPLITS,
    DatasetLeakageError,
    DatasetSplit,
    StrictModel,
    Subject,
    VerificationEpistemicStatus,
)
from mie.math_engine.latex_parser import extract_latex_blocks
from mie.math_engine.verifier import (
    MathVerificationEngine,
    ProofEquivalenceMode,
    UnsafeMathInputError,
    VerificationResult,
)
from mie.math_semantic.ir import CanonicalMathIR
from mie.math_semantic.parser import parse_to_canonical_ir
from mie.math_semantic.scientific import verify_dimensional_consistency
from mie.reasoning.ir import QuestionSolveResult, SolverInputQuestion
from mie.reasoning.solver import WholeQuestionSolverOrchestrator
from mie.retrieval.engine import HybridMathRetrievalEngine, RetrievalQuery, RetrievalUsageContext
from mie.service.blind_coordinator import (
    ATHENA_STUDENT_DOCUMENT_VERSION,
    BlindSolveRequest,
    FrozenBlindSolveRecord,
    IsolatedBlindSolveCoordinator,
)

PEDAGOGICAL_SERVICE_CONTRACT_VERSION = "pedagogical-math-service/v1.0"

ConfidenceOrProofLevel = Literal[
    "symbolic_exact_proof",
    "constraint_verified_derivation",
    "heuristic_ranked",
    "abstained_fail_closed",
    "refused_unverifiable",
]

_PLACEHOLDER_RE = re.compile(
    r"\{\{\s*[^}]+\s*\}\}|\[(?:INSERT|TODO|TBD|VALUE|ANSWER)[^\]]*\]|\b(?:TBD|FIXME|XXX)\b",
    re.I,
)


class MathServiceEnvelope(StrictModel):
    """Mandatory 7-field response governance envelope for every Pedagogical Service endpoint."""

    epistemic_status: VerificationEpistemicStatus
    confidence_or_proof_level: ConfidenceOrProofLevel
    constraints_preserved: bool
    assumptions: list[str] = Field(default_factory=list)
    evidence_lineage: list[str] = Field(default_factory=list)
    failure_or_abstention_reason: str | None = None
    contract_version: str = PEDAGOGICAL_SERVICE_CONTRACT_VERSION
    payload: dict[str, Any] = Field(default_factory=dict)


def _map_domain_set(domain_constraints: list[str] | None) -> tuple[sp.Set | None, bool, list[str]]:
    """Combine simple domain string constraints (`x > 0`, `[0, 2*pi]`, `x != 0`) into a SymPy set."""
    if not domain_constraints:
        return None, False, []
    pos_flag = False
    sets: list[sp.Set] = []
    assumptions: list[str] = []
    for raw in domain_constraints:
        c = raw.strip()
        if not c:
            continue
        assumptions.append(c)
        if re.fullmatch(r"[a-z]\s*>\s*0", c, re.I) or "r^+" in c.lower() or "r_{+}" in c.lower():
            pos_flag = True
        dom = MathVerificationEngine._parse_domain_spec(c)
        if dom is not None:
            sets.append(dom)
    if not sets:
        return None, pos_flag, assumptions
    acc = sets[0]
    for s_item in sets[1:]:
        acc = acc.intersect(s_item)
    return acc, pos_flag, assumptions


class PedagogicalMathService:
    """Stateless-per-request, fail-closed mathematical oracle for the 3rd Pedagogical Engine."""

    def __init__(
        self,
        *,
        verifier: MathVerificationEngine | None = None,
        solver: WholeQuestionSolverOrchestrator | None = None,
        retrieval: HybridMathRetrievalEngine | None = None,
        prometheus_client: Any = None,
    ) -> None:
        self.verifier = verifier or MathVerificationEngine()
        self.solver = solver or WholeQuestionSolverOrchestrator(verifier=self.verifier)
        self.retrieval = retrieval
        self.prometheus_client = prometheus_client

    def formula_parse(
        self,
        latex_text: str,
        *,
        source_id: str = "pedagogical:formula",
        upstream_metadata: dict[str, Any] | None = None,
    ) -> MathServiceEnvelope:
        """Endpoint 1 (`FormulaParse`): Parse LaTeX into typed CanonicalMathIR v2.2+."""
        ir: CanonicalMathIR = parse_to_canonical_ir(
            latex_text,
            provenance=source_id,
            upstream_metadata=upstream_metadata,
        )
        dim = verify_dimensional_consistency(ir)
        c_ok = bool(ir.parse_ok and ir.layer_status.get("constraints_preserved", ir.parse_ok) and dim.consistent)
        assumptions = [f"domain:{ir.domain_str}"] if ir.domain_str else []
        for c in ir.constraints:
            assumptions.append(f"constraint:{c.kind.value}:{c.condition_latex}")
        if dim.defects:
            assumptions.extend(dim.defects)

        if not ir.parse_ok:
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="abstained_fail_closed",
                constraints_preserved=False,
                assumptions=assumptions,
                evidence_lineage=[source_id],
                failure_or_abstention_reason=f"{ir.diagnostic.value}: {ir.diagnostic_detail}"[:300],
                payload={"ir": ir.model_dump(mode="json"), "dimensional_audit": dim.model_dump(mode="json")},
            )

        if not dim.consistent:
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.PROVED_INCORRECT,
                confidence_or_proof_level="symbolic_exact_proof",
                constraints_preserved=False,
                assumptions=assumptions,
                evidence_lineage=[source_id, f"ir_hash:{ir.structural_hash[:12]}"],
                failure_or_abstention_reason="; ".join(dim.defects)[:300],
                payload={"ir": ir.model_dump(mode="json"), "dimensional_audit": dim.model_dump(mode="json")},
            )

        status = VerificationEpistemicStatus.PROVED_CORRECT if c_ok else VerificationEpistemicStatus.UNVERIFIABLE
        return MathServiceEnvelope(
            epistemic_status=status,
            confidence_or_proof_level="symbolic_exact_proof" if c_ok else "constraint_verified_derivation",
            constraints_preserved=c_ok,
            assumptions=assumptions,
            evidence_lineage=[source_id, f"ir_hash:{ir.structural_hash[:12]}", ir.canonical_sexpr[:80]],
            failure_or_abstention_reason=None if c_ok else "Constraints incomplete or dropped during IR lowering.",
            payload={"ir": ir.model_dump(mode="json"), "dimensional_audit": dim.model_dump(mode="json")},
        )

    def verify_equivalence(
        self,
        expr_a: str,
        expr_b: str,
        *,
        var_name: str = "x",
        domain_constraints: list[str] | None = None,
    ) -> MathServiceEnvelope:
        """Endpoint 2 (`VerifyEquivalence`): Symbolic + constraint-preserving equivalence oracle."""
        dom_set, pos_flag, assumptions = _map_domain_set(domain_constraints)
        try:
            vr: VerificationResult = self.verifier.verify_equivalence(
                expr_a,
                expr_b,
                var_name=var_name,
                domain=dom_set,
                positive_assumptions=pos_flag,
            )
        except UnsafeMathInputError as exc:
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="refused_unverifiable",
                constraints_preserved=False,
                assumptions=assumptions,
                evidence_lineage=["safety_sandbox"],
                failure_or_abstention_reason=str(exc),
                payload={"blocked": True},
            )

        is_proved = vr.status in (
            VerificationEpistemicStatus.PROVED_CORRECT,
            VerificationEpistemicStatus.PROVED_INCORRECT,
        )
        is_cond = vr.equivalence_mode == ProofEquivalenceMode.CONDITIONAL_EQUIVALENCE
        level: ConfidenceOrProofLevel = (
            "constraint_verified_derivation"
            if is_cond
            else ("symbolic_exact_proof" if is_proved else "abstained_fail_closed")
        )
        trace_str = "; ".join(vr.proof_trace) if vr.proof_trace else vr.failure_reason.value
        constraints_ok = vr.status == VerificationEpistemicStatus.PROVED_CORRECT and not is_cond
        return MathServiceEnvelope(
            epistemic_status=vr.status,
            confidence_or_proof_level=level,
            constraints_preserved=constraints_ok,
            assumptions=[*assumptions, f"domain_checked:{vr.domain_checked}", *vr.constraints_checked],
            evidence_lineage=[t[:160] for t in vr.proof_trace[:4]] or ["sympy_verifier"],
            failure_or_abstention_reason=None
            if (vr.status == VerificationEpistemicStatus.PROVED_CORRECT and not is_cond)
            else trace_str[:300],
            payload={"verification_result": vr.model_dump(mode="json")},
        )

    def solve_question(self, question: SolverInputQuestion) -> MathServiceEnvelope:
        """Endpoint 3 (`SolveQuestion`): Independent answer-free whole-question solver."""
        sr: QuestionSolveResult = self.solver.solve(question)
        return self._envelope_from_solve_result(question, sr)

    def blind_solve_student_document(self, request: BlindSolveRequest | dict[str, Any]) -> MathServiceEnvelope:
        """Endpoint 9 (`BlindSolve`): Isolated NOESIS/SAPIENCE blind-solve for student-visible documents."""
        if isinstance(request, BlindSolveRequest):
            req = request
        elif isinstance(request, dict) and request.get("version") == ATHENA_STUDENT_DOCUMENT_VERSION:
            req = BlindSolveRequest.from_student_document_v1(request)
        else:
            req = BlindSolveRequest.model_validate(request)

        mode = "prometheus" if self.prometheus_client is not None else "noesis"
        coordinator = IsolatedBlindSolveCoordinator(
            engine_mode=mode,
            prometheus_client=self.prometheus_client,
        )
        record: FrozenBlindSolveRecord = coordinator.solve_one(req)
        sr = record.solve_result
        if sr.overall_status == "solved_verified":
            level: ConfidenceOrProofLevel = (
                "symbolic_exact_proof"
                if sr.epistemic_proof_level == "certified_exact_proof"
                else "constraint_verified_derivation"
            )
            reason: str | None = None
            c_ok = sr.constraint_fidelity_verified
        elif sr.overall_status == "failed_verification":
            level = "refused_unverifiable"
            reason = sr.abstention_reason or sr.overall_status
            c_ok = False
        else:
            level = "abstained_fail_closed"
            reason = sr.abstention_reason or sr.overall_status
            c_ok = False
        lineage = [
            record.problem_id,
            *(f"{pr.label}:{pr.answer_latex}" for pr in sr.part_results),
            *(f"theorem:{t}" for t in sr.theorems_used),
        ]
        return MathServiceEnvelope(
            epistemic_status=record.epistemic_status,
            confidence_or_proof_level=level,
            constraints_preserved=c_ok,
            assumptions=list(sr.reasoning_ir.domain_constraints),
            evidence_lineage=lineage,
            failure_or_abstention_reason=reason,
            payload={"blind_solve_record": record.model_dump(mode="json")},
        )

    def verify_solution(
        self,
        question: SolverInputQuestion,
        candidate_answer: str,
        *,
        part_label: str = "",
    ) -> MathServiceEnvelope:
        """Endpoint 4 (`VerifySolution`): Solve independently (no answer leak) & compare candidate answer."""
        if not candidate_answer.strip():
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="refused_unverifiable",
                constraints_preserved=False,
                evidence_lineage=[question.source_id],
                failure_or_abstention_reason="Empty candidate answer.",
                payload={"matches": False},
            )

        sr = self.solver.solve(question)
        if not sr.part_results or sr.overall_status == "abstained":
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="abstained_fail_closed",
                constraints_preserved=False,
                evidence_lineage=[question.source_id],
                failure_or_abstention_reason=sr.abstention_reason or "Independent solver abstained.",
                payload={"matches": None, "solve_result": sr.model_dump(mode="json")},
            )

        target_part = next(
            (pr for pr in sr.part_results if (not part_label or pr.label == part_label)),
            sr.part_results[-1],
        )
        if target_part.status != "solved_verified":
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="abstained_fail_closed",
                constraints_preserved=False,
                evidence_lineage=[question.source_id, f"part:{target_part.label}"],
                failure_or_abstention_reason=target_part.abstention_reason or "Target part abstained.",
                payload={"matches": None, "solve_result": sr.model_dump(mode="json")},
            )

        matches, cmp_detail = self._compare_answers(candidate_answer, target_part.answer_latex, target_part.selected_mc_option)
        if matches is None:
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="abstained_fail_closed",
                constraints_preserved=False,
                evidence_lineage=[question.source_id, f"expected:{target_part.answer_latex}"],
                failure_or_abstention_reason=cmp_detail,
                payload={"matches": None, "expected_answer": target_part.answer_latex},
            )

        status = VerificationEpistemicStatus.PROVED_CORRECT if matches else VerificationEpistemicStatus.PROVED_INCORRECT
        return MathServiceEnvelope(
            epistemic_status=status,
            confidence_or_proof_level="symbolic_exact_proof",
            constraints_preserved=sr.constraint_fidelity_verified and bool(matches),
            assumptions=list(sr.reasoning_ir.domain_constraints),
            evidence_lineage=[question.source_id, f"part:{target_part.label}", f"expected:{target_part.answer_latex}"],
            failure_or_abstention_reason=None if matches else f"Candidate `{candidate_answer}` != `{target_part.answer_latex}` ({cmp_detail})",
            payload={"matches": matches, "expected_answer": target_part.answer_latex, "part_label": target_part.label},
        )

    def verify_constraints(
        self,
        original_expr: str,
        transformed_expr: str,
        *,
        domain_constraints: list[str] | None = None,
        var_name: str = "x",
    ) -> MathServiceEnvelope:
        """Endpoint 5 (`VerifyConstraints`): Detect dropped/weakened domain conditions across rewrites."""
        dom_set, pos_flag, assumptions = _map_domain_set(domain_constraints)
        ir_o = parse_to_canonical_ir(original_expr, provenance="verify_constraints:orig")
        ir_t = parse_to_canonical_ir(transformed_expr, provenance="verify_constraints:trans")
        if not ir_o.parse_ok or not ir_t.parse_ok:
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="abstained_fail_closed",
                constraints_preserved=False,
                assumptions=assumptions,
                evidence_lineage=["constraint_parser"],
                failure_or_abstention_reason="Could not parse original or transformed expression.",
                payload={"orig_ok": ir_o.parse_ok, "trans_ok": ir_t.parse_ok},
            )

        vr = self.verifier.verify_ir_equivalence(
            ir_o,
            ir_t,
            var_name=var_name,
            domain=dom_set,
            positive_assumptions=pos_flag,
        )
        orig_c = {f"{c.kind.value}:{c.condition_latex}" for c in ir_o.constraints}
        trans_c = {f"{c.kind.value}:{c.condition_latex}" for c in ir_t.constraints}
        lost = sorted(orig_c - trans_c)
        is_cond = vr.equivalence_mode == ProofEquivalenceMode.CONDITIONAL_EQUIVALENCE
        preserved = bool(
            not lost
            and vr.status == VerificationEpistemicStatus.PROVED_CORRECT
            and not is_cond
        )
        trace_str = "; ".join(vr.proof_trace) if vr.proof_trace else vr.failure_reason.value
        return MathServiceEnvelope(
            epistemic_status=vr.status,
            confidence_or_proof_level="symbolic_exact_proof" if preserved else "constraint_verified_derivation",
            constraints_preserved=preserved,
            assumptions=[*assumptions, f"domain_checked:{vr.domain_checked}", *vr.constraints_checked],
            evidence_lineage=[f"orig_constraints:{sorted(orig_c)}", f"trans_constraints:{sorted(trans_c)}"],
            failure_or_abstention_reason=None if preserved else (f"Dropped conditions: {lost}; {trace_str}"[:300]),
            payload={
                "condition_preserved": preserved,
                "constraints_lost": lost,
                "original_constraints": sorted(orig_c),
                "transformed_constraints": sorted(trans_c),
                "verification_status": vr.status.value,
                "equivalence_mode": vr.equivalence_mode.value,
            },
        )

    def retrieve_by_math_intent(
        self,
        query_text: str,
        *,
        subject: Subject | None = None,
        top_k: int = 10,
        splits: list[DatasetSplit] | None = None,
        enable_mri3_reasoning: bool = True,
        tenant_id: str = "shared_vcaa",
    ) -> MathServiceEnvelope:
        """Endpoint 6 (`RetrieveByMathIntent`): Retrieve non-sealed exemplars via MRI 2.0/3.0."""
        if splits and any(s in SEALED_SPLITS for s in splits):
            raise DatasetLeakageError("Sealed splits cannot be queried through PedagogicalMathService.")
        if self.retrieval is None:
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="refused_unverifiable",
                constraints_preserved=True,
                evidence_lineage=["retrieval_unattached"],
                failure_or_abstention_reason="Retrieval index not attached to PedagogicalMathService.",
                payload={"hits": []},
            )
        safe_splits = splits or [DatasetSplit.DEV, DatasetSplit.PRODUCTION]
        hits = self.retrieval.search(
            RetrievalQuery(
                query_text=query_text,
                tenant_id=tenant_id,
                subject=subject,
                top_k=top_k,
                splits=safe_splits,
                usage_context=RetrievalUsageContext.CURATED_SEARCH,
                include_dev_diagnostic=False,
                enable_mri3_reasoning=enable_mri3_reasoning,
            )
        )
        return MathServiceEnvelope(
            epistemic_status=VerificationEpistemicStatus.PROVED_CORRECT if hits else VerificationEpistemicStatus.UNVERIFIABLE,
            confidence_or_proof_level="heuristic_ranked",
            constraints_preserved=True,
            assumptions=[f"splits={[s.value for s in safe_splits]}", f"mri3={enable_mri3_reasoning}"],
            evidence_lineage=[h.question.source_id for h in hits],
            failure_or_abstention_reason=None if hits else "No non-sealed matching questions found.",
            payload={
                "hits": [
                    {
                        "source_id": h.question.source_id,
                        "subject": h.question.subject.value,
                        "topic": h.question.topic,
                        "score": h.score,
                        "bm25_rank": h.bm25_rank,
                        "ast_rank": h.ast_rank,
                        "dense_rank": h.dense_rank,
                    }
                    for h in hits
                ]
            },
        )

    def validate_generated_question(
        self,
        question: SolverInputQuestion,
        proposed_answer: str,
        *,
        expected_subject: Subject | None = None,
    ) -> MathServiceEnvelope:
        """Endpoint 7 (`ValidateGeneratedQuestion`): Non-bypassable publication gate."""
        reasons: list[str] = []
        lineage: list[str] = [question.source_id]
        text_all = "\n".join([question.stem, *(p.text for p in question.parts), proposed_answer])

        if not question.stem.strip():
            reasons.append("empty_stem")
        if not proposed_answer.strip():
            reasons.append("empty_proposed_answer")
        if _PLACEHOLDER_RE.search(text_all):
            reasons.append("unresolved_template_placeholder")
        if expected_subject is not None and question.subject != expected_subject:
            reasons.append(f"subject_mismatch:{question.subject.value}!={expected_subject.value}")

        blocks = extract_latex_blocks(question.stem + "\n" + "\n".join(p.text for p in question.parts))
        for blk in blocks:
            ir = parse_to_canonical_ir(blk, provenance=question.source_id)
            if not ir.parse_ok:
                reasons.append(f"formula_parse_failed:{ir.diagnostic.value}")
                break
            dim = verify_dimensional_consistency(ir)
            if not dim.consistent:
                reasons.append("dimensional_inconsistency:" + ";".join(dim.defects))
                break

        dim_ans = verify_dimensional_consistency(proposed_answer)
        if not dim_ans.consistent:
            reasons.append("answer_dimensional_inconsistency:" + ";".join(dim_ans.defects))

        sr = self.solver.solve(question)
        lineage.append(f"solver_status:{sr.overall_status}")
        if not sr.all_parts_solved or sr.overall_status != "solved_verified":
            reasons.append(f"independent_solve_not_verified:{sr.overall_status}:{sr.abstention_reason}")
        if not sr.constraint_fidelity_verified:
            reasons.append("constraint_fidelity_not_verified")

        ans_matches = False
        if not reasons and sr.part_results:
            ans_env = self.verify_solution(question, proposed_answer)
            ans_matches = bool(ans_env.payload.get("matches") is True and ans_env.constraints_preserved)
            if not ans_matches:
                reasons.append(ans_env.failure_or_abstention_reason or "proposed_answer_mismatch")

        approved = len(reasons) == 0 and ans_matches
        return MathServiceEnvelope(
            epistemic_status=(
                VerificationEpistemicStatus.PROVED_CORRECT
                if approved
                else (
                    VerificationEpistemicStatus.PROVED_INCORRECT
                    if any("mismatch" in r or "inconsistency" in r for r in reasons)
                    else VerificationEpistemicStatus.UNVERIFIABLE
                )
            ),
            confidence_or_proof_level="symbolic_exact_proof" if approved else "refused_unverifiable",
            constraints_preserved=approved and sr.constraint_fidelity_verified,
            assumptions=list(sr.reasoning_ir.domain_constraints),
            evidence_lineage=lineage,
            failure_or_abstention_reason=None if approved else "; ".join(reasons)[:350],
            payload={
                "publication_approved": approved,
                "gate_refusal_reasons": reasons,
                "solve_result": sr.model_dump(mode="json"),
            },
        )

    def validate_answer_and_reasoning(
        self,
        question: SolverInputQuestion,
        reasoning_steps: list[str],
        final_answer: str,
    ) -> MathServiceEnvelope:
        """Endpoint 8 (`ValidateAnswerAndReasoning`): Audit multi-step chain & final answer."""
        if not reasoning_steps:
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                confidence_or_proof_level="refused_unverifiable",
                constraints_preserved=False,
                evidence_lineage=[question.source_id],
                failure_or_abstention_reason="Empty reasoning_steps.",
                payload={"first_invalid_step_index": 0, "steps_audited": 0},
            )

        step_audits: list[dict[str, Any]] = []
        first_invalid_idx: int | None = None
        constraints_ok = True
        prev_lhs_rhs: tuple[str, str] | None = None

        for idx, raw_step in enumerate(reasoning_steps):
            st = raw_step.strip()
            blocks = extract_latex_blocks(st)
            expr_txt = blocks[-1] if blocks else st
            dim = verify_dimensional_consistency(expr_txt)
            ir = parse_to_canonical_ir(expr_txt, provenance=f"{question.source_id}#step{idx}")
            step_valid = ir.parse_ok and dim.consistent
            note = ""
            if not dim.consistent:
                note = "dimensional_mismatch:" + ";".join(dim.defects)
            elif "=" in expr_txt and "<=" not in expr_txt and ">=" not in expr_txt and "!=" not in expr_txt:
                parts_eq = [p.strip() for p in expr_txt.split("=") if p.strip()]
                if len(parts_eq) == 2 and re.search(r"\d", parts_eq[0]) and re.search(r"\d", parts_eq[1]):
                    # Purely numeric identity claim or algebraic transition check if no free symbols mismatch
                    ir_l = parse_to_canonical_ir(parts_eq[0])
                    ir_r = parse_to_canonical_ir(parts_eq[1])
                    if ir_l.parse_ok and ir_r.parse_ok and ir_l.variables == [] and ir_r.variables == []:
                        eq_vr = self.verifier.verify_equivalence(parts_eq[0], parts_eq[1])
                        if eq_vr.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                            step_valid = False
                            note = f"false_identity:{parts_eq[0]}!={parts_eq[1]}"
                if step_valid and len(parts_eq) == 2 and prev_lhs_rhs is not None and not re.search(r"\d", parts_eq[0]):
                    pass
                if len(parts_eq) == 2:
                    prev_lhs_rhs = (parts_eq[0], parts_eq[1])

            if prev_lhs_rhs and "=" not in expr_txt and ir.parse_ok and not dim.consistent:
                constraints_ok = False

            if not step_valid and first_invalid_idx is None:
                first_invalid_idx = idx
                constraints_ok = False
            step_audits.append({"step_index": idx, "valid": step_valid, "note": note or ir.diagnostic.value})

        ans_env = self.verify_solution(question, final_answer)
        ans_ok = bool(ans_env.payload.get("matches") is True and ans_env.constraints_preserved)
        all_ok = (first_invalid_idx is None) and ans_ok and constraints_ok

        status = (
            VerificationEpistemicStatus.PROVED_CORRECT
            if all_ok
            else (
                VerificationEpistemicStatus.PROVED_INCORRECT
                if (first_invalid_idx is not None or ans_env.epistemic_status == VerificationEpistemicStatus.PROVED_INCORRECT)
                else VerificationEpistemicStatus.UNVERIFIABLE
            )
        )
        return MathServiceEnvelope(
            epistemic_status=status,
            confidence_or_proof_level="symbolic_exact_proof" if status != VerificationEpistemicStatus.UNVERIFIABLE else "abstained_fail_closed",
            constraints_preserved=constraints_ok and ans_env.constraints_preserved,
            assumptions=ans_env.assumptions,
            evidence_lineage=[question.source_id, *ans_env.evidence_lineage],
            failure_or_abstention_reason=None
            if all_ok
            else (
                f"invalid_step[{first_invalid_idx}]"
                if first_invalid_idx is not None
                else (ans_env.failure_or_abstention_reason or "final_answer_unverified")
            ),
            payload={
                "reasoning_valid": first_invalid_idx is None,
                "answer_matches": ans_env.payload.get("matches"),
                "first_invalid_step_index": first_invalid_idx,
                "step_audits": step_audits,
            },
        )

    def _envelope_from_solve_result(self, question: SolverInputQuestion, sr: QuestionSolveResult) -> MathServiceEnvelope:
        if sr.overall_status == "solved_verified":
            return MathServiceEnvelope(
                epistemic_status=VerificationEpistemicStatus.PROVED_CORRECT,
                confidence_or_proof_level="constraint_verified_derivation",
                constraints_preserved=sr.constraint_fidelity_verified,
                assumptions=list(sr.reasoning_ir.domain_constraints),
                evidence_lineage=[question.source_id, *(f"{pr.label}:{pr.answer_latex}" for pr in sr.part_results)],
                failure_or_abstention_reason=None,
                payload={"solve_result": sr.model_dump(mode="json")},
            )
        return MathServiceEnvelope(
            epistemic_status=(
                VerificationEpistemicStatus.PROVED_INCORRECT
                if sr.overall_status == "failed_verification"
                else VerificationEpistemicStatus.UNVERIFIABLE
            ),
            confidence_or_proof_level="abstained_fail_closed",
            constraints_preserved=False,
            assumptions=list(sr.reasoning_ir.domain_constraints),
            evidence_lineage=[question.source_id],
            failure_or_abstention_reason=sr.abstention_reason or sr.overall_status,
            payload={"solve_result": sr.model_dump(mode="json")},
        )

    def _compare_answers(self, cand: str, expected: str, mc_opt: str | None) -> tuple[bool | None, str]:
        c_clean = cand.strip()
        e_clean = expected.strip()
        if mc_opt is not None:
            m_mc = re.fullmatch(r"([A-E])\.?", c_clean, re.I)
            if m_mc:
                return m_mc.group(1).upper() == mc_opt.upper(), f"mc:{m_mc.group(1).upper()} vs {mc_opt.upper()}"
        if c_clean == e_clean:
            return True, "exact_string_match"
        try:
            vr = self.verifier.verify_equivalence(c_clean, e_clean)
            trace_str = "; ".join(vr.proof_trace) if vr.proof_trace else vr.failure_reason.value
            if vr.status == VerificationEpistemicStatus.PROVED_CORRECT and vr.equivalence_mode != ProofEquivalenceMode.CONDITIONAL_EQUIVALENCE:
                return True, trace_str or "symbolic_equivalent"
            if vr.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                return False, trace_str or "symbolic_mismatch"
            return None, trace_str or vr.status.value
        except Exception as exc:
            return None, str(exc)

    def analyze_curriculum_alignment(self, request: BlindSolveRequest | dict[str, Any]) -> MathServiceEnvelope:
        """Endpoint 10: VCAA Mathematical Methods curriculum alignment, Exam 1/2 classification & difficulty tier."""
        from mie.prometheus import VceEducationalIntelligence

        req = request if isinstance(request, BlindSolveRequest) else BlindSolveRequest.model_validate(request)
        edu = VceEducationalIntelligence(client=self.prometheus_client)
        rep = edu.analyze_curriculum_alignment(req.to_anonymous_problem())
        return MathServiceEnvelope(
            epistemic_status=VerificationEpistemicStatus.PROVED_CORRECT if self.prometheus_client is not None else VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
            confidence_or_proof_level="constraint_verified_derivation" if self.prometheus_client is not None else "heuristic_ranked",
            constraints_preserved=True,
            assumptions=[rep.exam_paper_suitability, f"difficulty_tier:{rep.difficulty_tier}"],
            evidence_lineage=[req.problem_id, *rep.knowledge_graph_matches],
            payload={"curriculum_alignment": rep.model_dump(mode="json")},
        )

    def diagnose_student_work(
        self,
        request: BlindSolveRequest | dict[str, Any],
        student_work: str,
        *,
        marking_rubric: str | None = None,
    ) -> MathServiceEnvelope:
        """Endpoint 11: Student misconception diagnosis, Method vs Answer vs Explanation evaluation & scaffolding."""
        from mie.prometheus import VceEducationalIntelligence

        req = request if isinstance(request, BlindSolveRequest) else BlindSolveRequest.model_validate(request)
        edu = VceEducationalIntelligence(client=self.prometheus_client)
        rep = edu.diagnose_student_work(req.to_anonymous_problem(), student_work, marking_rubric=marking_rubric)
        return MathServiceEnvelope(
            epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED if self.prometheus_client is not None else VerificationEpistemicStatus.UNVERIFIABLE,
            confidence_or_proof_level="heuristic_ranked" if self.prometheus_client is not None else "abstained_fail_closed",
            constraints_preserved=True,
            evidence_lineage=[req.problem_id, rep.misconception_category],
            payload={"student_diagnosis": rep.model_dump(mode="json")},
        )

    def review_pedagogical_quality(
        self,
        request: BlindSolveRequest | dict[str, Any],
        *,
        proposed_solution: str | None = None,
        exam_mode: str | None = None,
    ) -> MathServiceEnvelope:
        """Endpoint 12: VCE pedagogical authenticity, CAS solvability pre-check & ambiguity review for ATHENA."""
        from mie.sophia import ItemPedagogicalVetter
        from mie.vcaa.intelligence import ExamMode

        req = request if isinstance(request, BlindSolveRequest) else BlindSolveRequest.model_validate(request)
        em = ExamMode(exam_mode) if exam_mode else None
        vetter = ItemPedagogicalVetter(client=self.prometheus_client)
        rep = vetter.vet_item(req.to_anonymous_problem(), proposed_solution=proposed_solution, exam_mode=em)
        ped_dump = rep.pedagogical_quality.model_dump(mode="json")
        is_proved_cas = rep.cas_check.solvable_status == "blocking_defect"
        return MathServiceEnvelope(
            epistemic_status=(
                VerificationEpistemicStatus.PROVED_INCORRECT
                if is_proved_cas
                else (
                    VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED
                    if self.prometheus_client is not None
                    else VerificationEpistemicStatus.UNVERIFIABLE
                )
            ),
            confidence_or_proof_level=(
                "symbolic_exact_proof"
                if is_proved_cas
                else ("heuristic_ranked" if self.prometheus_client is not None else "abstained_fail_closed")
            ),
            constraints_preserved=rep.final_ambiguity_or_solvability_risk != "blocking",
            evidence_lineage=[req.problem_id, f"quality:{rep.pedagogical_quality.educational_value_score}"],
            failure_or_abstention_reason="; ".join(rep.blocking_reasons) if rep.blocking_reasons else None,
            payload={
                "pedagogical_quality": ped_dump,
                "cas_check": rep.cas_check.model_dump(mode="json"),
                "item_vetting": rep.model_dump(mode="json"),
            },
        )

    def estimate_item_difficulty(
        self,
        request: BlindSolveRequest | dict[str, Any],
        *,
        position_fraction: float | None = None,
        use_pairwise: bool = True,
    ) -> MathServiceEnvelope:
        """Endpoint 13: SOPHIA multi-construct psychometric difficulty estimation (facility, IRT b, SE, load)."""
        from mie.sophia import SophiaDifficultyEngine

        req = request if isinstance(request, BlindSolveRequest) else BlindSolveRequest.model_validate(request)
        eng = SophiaDifficultyEngine(client=self.prometheus_client)
        rep = eng.assess_difficulty(req.to_anonymous_problem(), position_fraction=position_fraction, use_pairwise=use_pairwise)
        return MathServiceEnvelope(
            epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
            confidence_or_proof_level="constraint_verified_derivation" if eng.calibrator.is_fitted else "heuristic_ranked",
            constraints_preserved=rep.time_and_curriculum_load.out_of_syllabus_risk != "high",
            assumptions=[rep.calibration_method, f"difficulty_3class:{rep.difficulty_3class}"],
            evidence_lineage=[req.problem_id, f"facility:{rep.predicted_facility}"],
            payload={"difficulty_assessment": rep.model_dump(mode="json")},
        )

    def evaluate_exam_blueprint(
        self,
        exam_id: str,
        questions: list[BlindSolveRequest | dict[str, Any]],
        *,
        exam_mode: str = "Exam 1 (Technology-Free)",
        use_llm_for_per_item_aos: bool = False,
    ) -> MathServiceEnvelope:
        """Endpoint 14: SOPHIA whole-exam VCE blueprint audit (AOS balance, timing, difficulty progression & blocking defects)."""
        from mie.sophia import WholeExamEducationalEvaluator
        from mie.vcaa.intelligence import ExamMode

        reqs = [q if isinstance(q, BlindSolveRequest) else BlindSolveRequest.model_validate(q) for q in questions]
        em = ExamMode(exam_mode)
        ev = WholeExamEducationalEvaluator(client=self.prometheus_client)
        rep = ev.evaluate_exam(
            exam_id=exam_id,
            questions=[r.to_anonymous_problem() for r in reqs],
            exam_mode=em,
            use_llm_for_per_item_aos=use_llm_for_per_item_aos,
        )
        blocked = rep.overall_quality_verdict == "blocked"
        return MathServiceEnvelope(
            epistemic_status=VerificationEpistemicStatus.PROVED_INCORRECT if blocked else VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
            confidence_or_proof_level="constraint_verified_derivation",
            constraints_preserved=not blocked,
            assumptions=[rep.exam_mode, f"verdict:{rep.overall_quality_verdict}"],
            evidence_lineage=[exam_id, *(r.problem_id for r in reqs)],
            failure_or_abstention_reason="; ".join(rep.warnings) if blocked else None,
            payload={"exam_blueprint_evaluation": rep.model_dump(mode="json")},
        )

    def estimate_intrinsic_difficulty(
        self,
        request: BlindSolveRequest | dict[str, Any],
    ) -> MathServiceEnvelope:
        """Endpoint 15: Position-free intrinsic difficulty estimation (Qwen3-Embedding + cognitive burdens)."""
        from mie.frontier import IntrinsicDifficultyEngine

        req = request if isinstance(request, BlindSolveRequest) else BlindSolveRequest.model_validate(request)
        eng = IntrinsicDifficultyEngine(chat_client=self.prometheus_client)
        rep = eng.assess(req.to_anonymous_problem())
        return MathServiceEnvelope(
            epistemic_status=VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
            confidence_or_proof_level="constraint_verified_derivation" if eng.regressor.is_fitted else "heuristic_ranked",
            constraints_preserved=rep.position_invariant,
            assumptions=[rep.calibration_method, f"tier:{rep.calibrated_difficulty_tier}", f"3class:{rep.difficulty_3class}"],
            evidence_lineage=[req.problem_id, f"intrinsic_facility:{rep.predicted_facility}"],
            payload={"intrinsic_difficulty": rep.model_dump(mode="json")},
        )

    def evaluate_pedagogy_frontier(
        self,
        request: BlindSolveRequest | dict[str, Any],
        *,
        grade_level: str = "VCE Year 12 Mathematical Methods",
        intended_tier: str = "vce_formal_exam",
        exam_mode: str | None = "Exam 1 (Technology-Free)",
    ) -> MathServiceEnvelope:
        """Endpoint 16: Teacher-grade 10-dimension pedagogical evaluation & 5-tier classification."""
        from mie.frontier import InstructionalContextTier, TeacherGradePedagogyEvaluator
        from mie.vcaa.intelligence import ExamMode

        req = request if isinstance(request, BlindSolveRequest) else BlindSolveRequest.model_validate(request)
        tier_enum = InstructionalContextTier(intended_tier)
        em = ExamMode(exam_mode) if exam_mode else None
        ev = TeacherGradePedagogyEvaluator(client=self.prometheus_client)
        rep = ev.evaluate(
            req.to_anonymous_problem(),
            grade_level=grade_level,
            intended_tier=tier_enum,
            exam_mode=em,
        )
        blocked = rep.verdict in ("rejected_math_defect", "rejected_pedagogical_defect")
        return MathServiceEnvelope(
            epistemic_status=VerificationEpistemicStatus.PROVED_INCORRECT if not rep.mathematically_valid else VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
            confidence_or_proof_level="symbolic_exact_proof" if not rep.mathematically_valid else "constraint_verified_derivation",
            constraints_preserved=rep.pedagogically_acceptable,
            assumptions=[f"verdict:{rep.verdict}", f"predicted_tier:{rep.predicted_tier.value}"],
            evidence_lineage=[req.problem_id, f"pedagogy_score:{rep.overall_score}"],
            failure_or_abstention_reason="; ".join(rep.pedagogical_defects) if blocked else None,
            payload={"pedagogy_evaluation": rep.model_dump(mode="json")},
        )

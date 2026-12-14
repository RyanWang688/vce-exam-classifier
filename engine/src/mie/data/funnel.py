"""5-Stage Production Bank Admission Funnel (Operation NEXUS P6).

Strictly separates non-interchangeable corpus readiness counts under fail-closed rules:
  Stage 1: Total Formulas Seen -> Safely Parsed Formulas (`semantic_parse_ok`, zero revocation/staleness/conflict)
  Stage 2: Strictly Verifiable Formulas (complete non-continuation IR + constraints preserved)
  Stage 3: Safely Admitted Questions (`retrievable=True`, VCE-supported, zero unusable formula evidence)
  Stage 4: Independently Solvable Questions (solved & self-verified by WholeQuestionSolverOrchestrator without answers)
  Stage 5: Generation-Eligible Questions (`admitted_for_generation=True`, verified source fidelity & semantics)
"""

from __future__ import annotations

import collections
from collections.abc import Callable, Sequence
from typing import Any

from pydantic import Field

from mie.data.schemas import (
    CanonicalQuestion,
    StrictModel,
    UsagePermissionTier,
)
from mie.math_semantic.parser import parse_to_canonical_ir


class CorpusAdmissionFunnelReport(StrictModel):
    """Auditable 5-stage non-interchangeable production readiness funnel."""

    split_scope: str = "dev"
    total_formulas_seen: int = 0
    safely_parsed_formulas_count: int = 0
    strictly_verifiable_formulas_count: int = 0
    total_questions_seen: int = 0
    vce_questions_seen: int = 0
    unsupported_or_report_questions_seen: int = 0
    safely_admitted_questions_count: int = 0
    independently_solvable_questions_count: int = 0
    independently_solved_evaluated_count: int = 0
    generation_eligible_questions_count: int = 0
    revoked_or_stale_formulas_blocked: int = 0
    conflicting_formulas_blocked: int = 0
    formula_diagnostic_counts: dict[str, int] = Field(default_factory=dict)
    question_block_reasons: dict[str, int] = Field(default_factory=dict)


def compute_corpus_admission_funnel(
    questions: Sequence[CanonicalQuestion],
    *,
    split_scope: str = "dev",
    solve_evaluator: Callable[[CanonicalQuestion], bool] | None = None,
    reparse_missing_ir: bool = False,
) -> CorpusAdmissionFunnelReport:
    """Compute exact 5-stage fail-closed admission funnel over CanonicalQuestions."""
    tot_f = 0
    safe_parsed_f = 0
    strict_ver_f = 0
    rev_stale_f = 0
    conf_f = 0
    diag_cnt: collections.Counter[str] = collections.Counter()

    tot_q = len(questions)
    vce_q = 0
    unsup_q = 0
    admitted_q = 0
    solvable_q = 0
    solvable_eval_n = 0
    gen_eligible_q = 0
    q_blocks: collections.Counter[str] = collections.Counter()

    for q in questions:
        is_vce = q.input_type == "vce"
        if is_vce:
            vce_q += 1
        else:
            unsup_q += 1

        q_has_unusable_formula = False
        for frec in q.formula_records:
            tot_f += 1
            if frec.revoked or frec.evidence_stale:
                rev_stale_f += 1
                q_has_unusable_formula = True
                diag_cnt["revoked_or_stale"] += 1
                continue
            if frec.candidate_conflict:
                conf_f += 1
                q_has_unusable_formula = True
                diag_cnt["candidate_conflict"] += 1
                continue

            parse_ok = frec.semantic_parse_ok
            is_cont = False
            constraints_ok = bool(frec.semantic_parse_ok)
            diag_val = frec.diagnostic_category or ("valid_parsed" if parse_ok else "unassessed")

            if reparse_missing_ir or (not frec.math_ast_sexpr and frec.latex_normalized):
                ltx = frec.latex_normalized or frec.latex_extracted
                if ltx.strip():
                    ir = parse_to_canonical_ir(ltx, provenance=f"{q.source_id}:{frec.formula_id}")
                    parse_ok = ir.parse_ok
                    diag_val = ir.diagnostic.value
                    is_cont = bool(ir.metadata.get("continuation_fragment"))
                    constraints_ok = bool(ir.layer_status.get("constraints_preserved", ir.parse_ok))
            elif "= " in (frec.latex_normalized or "").strip()[:3]:
                is_cont = (frec.latex_normalized or "").strip().startswith("=")

            diag_cnt[diag_val] += 1
            if parse_ok and frec.renders_syntax_ok:
                safe_parsed_f += 1
                if constraints_ok and not is_cont:
                    strict_ver_f += 1

        q_safe_admitted = (
            is_vce
            and q.retrievable
            and q.usage_tier != UsagePermissionTier.ARCHIVE_ONLY
            and not q_has_unusable_formula
            and bool(q.verification_evidence.latex_syntax_ok)
        )
        if q_safe_admitted:
            admitted_q += 1
        else:
            if not is_vce:
                q_blocks[f"input_type:{q.input_type}"] += 1
            elif q_has_unusable_formula:
                q_blocks["formula_revoked_stale_or_conflict"] += 1
            elif not q.verification_evidence.latex_syntax_ok:
                q_blocks["latex_syntax_not_ok"] += 1
            elif not q.retrievable or q.usage_tier == UsagePermissionTier.ARCHIVE_ONLY:
                q_blocks["archive_or_not_retrievable"] += 1

        if q.admitted_for_generation and q_safe_admitted:
            gen_eligible_q += 1

        if solve_evaluator is not None and is_vce:
            solvable_eval_n += 1
            if solve_evaluator(q):
                solvable_q += 1

    return CorpusAdmissionFunnelReport(
        split_scope=split_scope,
        total_formulas_seen=tot_f,
        safely_parsed_formulas_count=safe_parsed_f,
        strictly_verifiable_formulas_count=strict_ver_f,
        total_questions_seen=tot_q,
        vce_questions_seen=vce_q,
        unsupported_or_report_questions_seen=unsup_q,
        safely_admitted_questions_count=admitted_q,
        independently_solvable_questions_count=solvable_q,
        independently_solved_evaluated_count=solvable_eval_n,
        generation_eligible_questions_count=gen_eligible_q,
        revoked_or_stale_formulas_blocked=rev_stale_f,
        conflicting_formulas_blocked=conf_f,
        formula_diagnostic_counts=dict(diag_cnt),
        question_block_reasons=dict(q_blocks),
    )


def summarize_raw_record_funnel(
    raw_records: Sequence[dict[str, Any]],
    *,
    upstream_metadata_aware: bool = True,
    ir_cache: dict[tuple[str, Any, tuple[str, ...]], tuple[bool, bool, bool]] | None = None,
) -> dict[str, int]:
    """Fast raw Contract v1.x/TITAN record-level parse & admission summary without full SQLite roundtrip."""
    cache = ir_cache if ir_cache is not None else {}
    tot_f = 0
    safe_f = 0
    strict_f = 0
    tot_q = len(raw_records)
    vce_q = 0
    admitted_q = 0
    for rec in raw_records:
        it = str((rec.get("document") or {}).get("input_type") or "vce")
        if it == "vce":
            vce_q += 1
        q_ok = it == "vce" and bool((rec.get("verification") or {}).get("latex_syntax_ok", True))
        for fm in (rec.get("formulas") or []):
            tot_f += 1
            ltx = str(fm.get("latex_normalized") or fm.get("latex_extracted") or "").strip()
            if not ltx or fm.get("revoked") or fm.get("evidence_stale") or fm.get("uncertainty") == "conflict":
                q_ok = False
                continue
            r_val = fm.get("renders") if upstream_metadata_aware else None
            f_val = tuple(str(x) for x in (fm.get("flags") or [])) if upstream_metadata_aware else ()
            key = (ltx, r_val, f_val)
            cached = cache.get(key)
            if cached is None:
                meta = {"renders": r_val, "flags": list(f_val)} if upstream_metadata_aware else None
                ir = parse_to_canonical_ir(ltx, upstream_metadata=meta)
                cached = (
                    bool(ir.parse_ok),
                    bool(ir.layer_status.get("constraints_preserved")),
                    bool(ir.metadata.get("continuation_fragment")),
                )
                cache[key] = cached
            parse_ok, constraints_ok, is_cont = cached
            if parse_ok:
                safe_f += 1
                if constraints_ok and not is_cont:
                    strict_f += 1
        if q_ok and (rec.get("admission") or {}).get("tier") not in ("archive", "rejected"):
            admitted_q += 1
    return {
        "total_formulas_seen": tot_f,
        "safely_parsed_formulas_count": safe_f,
        "strictly_verifiable_formulas_count": strict_f,
        "total_questions_seen": tot_q,
        "vce_questions_seen": vce_q,
        "safely_admitted_questions_count": admitted_q,
    }

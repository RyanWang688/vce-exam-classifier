"""Stage-2 deterministic, interpretable CPU mathematical relevance reranker (ADR-013).

Operates only on the Stage-1 candidate pool (Pool@60) produced by the existing FTS5 / MathAST /
Dense-SVD / KG channels. It never rebuilds an index, never calls an external model, and every
score component is exposed in `RerankBreakdown` so ranking decisions remain auditable.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from mie.retrieval.math_features import _STEM_NORMALIZE, VCE_MATH_SYNONYMS

# Task facets whose absence in a candidate signals a different solve target (hard negative)
_DISCRIMINATIVE_TASKS: frozenset[str] = frozenset(
    {
        "task:cond_prob",
        "task:stationary_turning",
        "task:tangent_normal",
        "task:complex_argand_polar",
        "task:markov_transition",
        "task:inverse_func",
        "task:piecewise_hybrid",
        "task:ode_solve",
        "task:kinematics",
        "task:domain_range",
    }
)

_STRUCT_PREFIXES = ("ast:", "ir:", "ir_kind:", "ir_type:", "ir_dom:")


@dataclass(frozen=True)
class RerankWeights:
    """Ablation-friendly weights; setting a weight to 0 disables that component exactly."""

    stage1: float = 1.0
    dense: float = 0.35
    task: float = 0.90
    conjunction: float = 0.70
    ir_constraint: float = 0.35
    task_mismatch_penalty: float = 0.45
    confounder_penalty: float = 0.15


@dataclass
class RerankBreakdown:
    sid: str
    stage1_norm: float
    dense_cos: float
    task_alignment: float
    concept_conjunction: float
    ir_constraint: float
    penalty_multiplier: float
    final_score: float
    reasons: list[str] = field(default_factory=list)


def _concept_facets(core_terms: frozenset[str]) -> list[frozenset[str]]:
    """Group query core terms into synonym-equivalence facets (each facet must be satisfied once)."""
    facets: list[frozenset[str]] = []
    seen: set[str] = set()
    for term in sorted(core_terms):
        if term in seen:
            continue
        group = {term}
        for syn in VCE_MATH_SYNONYMS.get(term, []):
            group.add(_STEM_NORMALIZE.get(syn, syn))
        for head, syns in VCE_MATH_SYNONYMS.items():
            if term in syns:
                group.add(_STEM_NORMALIZE.get(head, head))
        seen |= group & core_terms
        facets.append(frozenset(group))
    return facets


class MathRelevanceReranker:
    """Interpretable Stage-2 reranker over a bounded candidate pool (O(pool) per query)."""

    def __init__(self, weights: RerankWeights | None = None) -> None:
        self.weights = weights or RerankWeights()

    def rerank(
        self,
        *,
        candidates: Sequence[tuple[float, str]],
        q_tasks: frozenset[str],
        q_core: frozenset[str],
        q_tags: set[str],
        q_pol: frozenset[str],
        q_vec: np.ndarray | None,
        d_tasks: Mapping[str, frozenset[str]],
        d_core: Mapping[str, frozenset[str]],
        d_tags: Mapping[str, set[str]],
        d_pol: Mapping[str, frozenset[str]],
        dense_lookup: Mapping[str, np.ndarray] | None = None,
    ) -> list[RerankBreakdown]:
        w = self.weights
        if not candidates:
            return []
        max_s1 = max(s for s, _ in candidates) or 1.0
        q_struct = {t for t in q_tags if t.startswith(_STRUCT_PREFIXES)}
        q_facets = _concept_facets(q_core)
        q_disc = q_tasks & _DISCRIMINATIVE_TASKS

        out: list[RerankBreakdown] = []
        for s1, sid in candidates:
            reasons: list[str] = []
            s1n = s1 / max_s1

            dcos = 0.0
            if w.dense and q_vec is not None and dense_lookup is not None and sid in dense_lookup:
                dcos = max(0.0, float(np.dot(dense_lookup[sid], q_vec)))

            tasks = d_tasks.get(sid, frozenset())
            task_al = len(q_tasks & tasks) / len(q_tasks) if q_tasks else 0.0

            core = d_core.get(sid, frozenset())
            if q_facets:
                sat = sum(1 for f in q_facets if f & core)
                frac = sat / len(q_facets)
                conj = frac * frac  # superlinear: full conjunctions beat single-facet partial matches
            else:
                conj = 0.0

            tags = d_tags.get(sid, set())
            d_struct = {t for t in tags if t.startswith(_STRUCT_PREFIXES)}
            ir_sc = len(q_struct & d_struct) / len(q_struct | d_struct) if (q_struct and d_struct) else 0.0

            pen = 1.0
            missing = q_disc - tasks
            if w.task and missing:
                pen *= max(0.0, 1.0 - w.task_mismatch_penalty * len(missing) / max(1, len(q_disc)))
                reasons.append(f"missing_task:{','.join(sorted(missing))}")
            pol = d_pol.get(sid, frozenset())
            if w.confounder_penalty:
                conf = (
                    ("cond_prob" in q_pol and "cond_prob" not in pol and "uncond_prob" in pol)
                    or ("exp_neg" in q_pol and "exp_pos_scaled" in pol and "exp_neg" not in pol)
                    or ("exp_pos_scaled" in q_pol and "exp_neg" in pol and "exp_pos_scaled" not in pol)
                    or ("ode_analytic" in q_pol and "ode_euler" in pol)
                )
                if conf:
                    pen *= w.confounder_penalty
                    reasons.append("polarity_confounder")

            final = (w.stage1 * s1n) * (
                1.0 + w.dense * dcos + w.task * task_al + w.conjunction * conj + w.ir_constraint * ir_sc
            ) * pen
            out.append(
                RerankBreakdown(
                    sid=sid,
                    stage1_norm=round(s1n, 6),
                    dense_cos=round(dcos, 6),
                    task_alignment=round(task_al, 6),
                    concept_conjunction=round(conj, 6),
                    ir_constraint=round(ir_sc, 6),
                    penalty_multiplier=round(pen, 6),
                    final_score=final,
                    reasons=reasons,
                )
            )
        out.sort(key=lambda b: (-b.final_score, b.sid))
        return out

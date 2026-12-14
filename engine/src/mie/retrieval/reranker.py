"""Stage-2 deterministic, interpretable CPU Mathematical Relevance Reranker 2.0 (ADR-013 / Phase V-A).

Operates over the bounded Stage-1 candidate pool produced by FTS5 / Typed-MathIR / SubExprAST /
Dense-SVD / KG channels. Never calls external APIs, and exposes every score component in
`RerankBreakdown` for full auditability and component ablation.
"""

from __future__ import annotations

import math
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
        "task:vectors",
        "task:kinematics",
        "task:domain_range",
        "task:logarithm_exp",
        "task:normal_dist",
        "task:binomial_dist",
        "task:ci_proportion",
        "task:continuous_pdf",
        "task:trapezoidal_rule",
        "task:recurrence_finance",
        "task:newton_algorithm",
    }
)

_STRUCT_PREFIXES = ("ast:", "ir:", "ir_kind:", "ir_type:", "ir_dom:", "ir_ckind:")
_SUBSKEL_PREFIXES = ("sub_skel:", "ir_hash:")


@dataclass(frozen=True)
class RerankWeights:
    """Ablation-friendly weights; setting any weight to 0 disables that component cleanly."""

    stage1: float = 1.0
    dense: float = 0.45
    task: float = 1.35
    conjunction: float = 0.85
    ir_constraint: float = 0.85
    concept_hierarchy: float = 1.65
    operation_intent: float = 1.05
    subexpr_skeleton: float = 0.85
    reasoning_graph: float = 1.25
    subpart_reasoning: float = 0.70
    primary_stem_zone: float = 1.40
    additive_structural_rescue: float = 1.15
    task_mismatch_penalty: float = 0.82
    confounder_penalty: float = 0.10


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
    concept_hierarchy_score: float = 0.0
    operation_intent_score: float = 0.0
    subexpr_skeleton_score: float = 0.0
    primary_stem_score: float = 0.0
    reasoning_graph_score: float = 0.0
    subpart_reasoning_score: float = 0.0
    reasons: list[str] = field(default_factory=list)


def _concept_facets(core_terms: frozenset[str]) -> list[frozenset[str]]:
    """Group query core terms into synonym-equivalence facets (each facet must be satisfied once)."""
    facets: list[frozenset[str]] = []
    seen: set[str] = set()
    # Exclude synthetic `concept_*` tokens from lexical conjunction facets (scored separately in concept_hierarchy)
    lexical_terms = frozenset(t for t in core_terms if not t.startswith("concept_"))
    for term in sorted(lexical_terms):
        if term in seen:
            continue
        group = {term}
        for syn in VCE_MATH_SYNONYMS.get(term, []):
            group.add(_STEM_NORMALIZE.get(syn, syn))
        for head, syns in VCE_MATH_SYNONYMS.items():
            if term in syns:
                group.add(_STEM_NORMALIZE.get(head, head))
        seen |= group & lexical_terms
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
        d_stem_tasks: Mapping[str, frozenset[str]] | None = None,
        d_stem_tags: Mapping[str, set[str]] | None = None,
        d_has_stem: Mapping[str, bool] | None = None,
        q_reasoning: frozenset[str] | None = None,
        d_reasoning: Mapping[str, frozenset[str]] | None = None,
        d_part_reasoning: Mapping[str, tuple[frozenset[str], ...]] | None = None,
    ) -> list[RerankBreakdown]:
        w = self.weights
        if not candidates:
            return []
        max_s1 = max(s for s, _ in candidates) or 1.0
        q_struct = {t for t in q_tags if t.startswith(_STRUCT_PREFIXES)}
        q_subskel = {t for t in q_tags if t.startswith(_SUBSKEL_PREFIXES)}
        q_concepts = {t for t in q_tags if t.startswith("concept:")}
        q_intents = {t for t in q_tags if t.startswith("op_intent:")}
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
                conj = frac * frac
            else:
                conj = 0.0

            tags = d_tags.get(sid, set())
            d_struct = {t for t in tags if t.startswith(_STRUCT_PREFIXES)}
            ir_sc = len(q_struct & d_struct) / len(q_struct) if q_struct else 0.0

            d_subskel = {t for t in tags if t.startswith(_SUBSKEL_PREFIXES)}
            skel_sc = len(q_subskel & d_subskel) / len(q_subskel) if q_subskel else 0.0
            if skel_sc > 0:
                reasons.append("subexpr_skeleton_match")

            d_concepts = {t for t in tags if t.startswith("concept:")}
            concept_sc = len(q_concepts & d_concepts) / len(q_concepts) if q_concepts else 0.0
            if concept_sc > 0:
                reasons.append(f"concept:{','.join(sorted(q_concepts & d_concepts))}")

            d_intents = {t for t in tags if t.startswith("op_intent:")}
            intent_sc = len(q_intents & d_intents) / len(q_intents) if q_intents else 0.0
            if intent_sc > 0:
                reasons.append(f"intent:{','.join(sorted(q_intents & d_intents))}")

            # Zone-weighted structured score (BM25F): primary stem setup > tangential late sub-part mention
            stem_sc = 0.0
            if d_stem_tasks is not None and d_stem_tags is not None:
                s_tasks = d_stem_tasks.get(sid, frozenset())
                s_tags = d_stem_tags.get(sid, set())
                s_task_al = len(q_tasks & s_tasks) / len(q_tasks) if q_tasks else 0.0
                s_concepts = {t for t in s_tags if t.startswith("concept:")}
                s_conc_al = len(q_concepts & s_concepts) / len(q_concepts) if q_concepts else 0.0
                s_struct = {t for t in s_tags if t.startswith(_STRUCT_PREFIXES)}
                s_ir_al = len(q_struct & s_struct) / len(q_struct) if q_struct else 0.0
                active_dims = []
                if q_concepts:
                    active_dims.append(1.35 * s_conc_al)
                if q_tasks:
                    active_dims.append(1.10 * s_task_al)
                if q_struct:
                    active_dims.append(0.75 * s_ir_al)
                if active_dims:
                    norm_div = (1.35 if q_concepts else 0.0) + (1.10 if q_tasks else 0.0) + (0.75 if q_struct else 0.0)
                    stem_sc = sum(active_dims) / norm_div
                if stem_sc > 0:
                    reasons.append("primary_stem_focus")

            pen = 1.0
            if d_has_stem is not None and not d_has_stem.get(sid, True):
                # Mild completeness discount for orphaned empty-stem extraction shells
                pen *= 0.62
                reasons.append("empty_stem_shell")
            missing = q_disc - tasks
            if w.task and missing:
                pen *= max(0.05, 1.0 - w.task_mismatch_penalty * len(missing) / max(1, len(q_disc)))
                reasons.append(f"missing_task:{','.join(sorted(missing))}")

            # Penalize conflicting operation directions on the same statistical/numerical topic
            if w.operation_intent and q_intents and d_intents and not (q_intents & d_intents):
                if (
                    ("op_intent:construct_estimate" in q_intents and "op_intent:recover_parameter" in d_intents)
                    or ("op_intent:interpret_meaning" in q_intents and "op_intent:interpret_meaning" not in d_intents)
                    or ("op_intent:algorithm_trace" in q_intents and "op_intent:algorithm_trace" not in d_intents)
                    or ("op_intent:iterate_step" in q_intents and "op_intent:algorithm_trace" in d_intents)
                ):
                    pen *= 0.40
                    reasons.append("operation_direction_mismatch")

            # MRI 3.0: Reasoning graph, algebraic deformation invariant & per-part alignment
            reason_sc = 0.0
            subpart_sc = 0.0
            if q_reasoning and d_reasoning is not None and (w.reasoning_graph > 0 or w.subpart_reasoning > 0):
                d_r = d_reasoning.get(sid, frozenset())
                q_hi = {t for t in q_reasoning if t.startswith(("gog:", "rpath:", "deform:", "domsig:", "goal:"))}
                if q_hi:
                    reason_sc = len(q_hi & d_r) / len(q_hi)
                    if reason_sc > 0:
                        reasons.append("reasoning_graph_match")
                    if d_part_reasoning is not None:
                        parts_r = d_part_reasoning.get(sid, ())
                        if parts_r:
                            subpart_sc = max(len(q_hi & pr) / len(q_hi) for pr in parts_r)
                            if subpart_sc > reason_sc:
                                reasons.append("targeted_subpart_match")
                # Hard-negative MRI 3.0 goal / domain-boundary conflict penalties
                q_goals = {t for t in q_reasoning if t.startswith("goal:")}
                d_goals = {t for t in d_r if t.startswith("goal:")}
                if q_goals and d_goals:
                    if ("goal:tangent_normal" in q_goals and "goal:area_integral" in d_goals and "goal:tangent_normal" not in d_goals) or (
                        "goal:area_integral" in q_goals and "goal:tangent_normal" in d_goals and "goal:area_integral" not in d_goals
                    ):
                        pen *= 0.42
                        reasons.append("goal_axis_tangent_vs_area_conflict")
                    if "goal:quantile_inverse_prob" in q_goals and "goal:quantile_inverse_prob" not in d_goals:
                        pen *= 0.48
                        reasons.append("goal_axis_forward_vs_inverse_prob")
                    if "goal:inverse_domain" in q_goals and "goal:inverse_domain" not in d_goals and "goal:solve_root" in d_goals:
                        pen *= 0.55
                        reasons.append("domain_inverse_vs_unrestricted_root")
                    if "rpath:ci_halfwidth->solve_sample_n" in q_reasoning and "rpath:estimate_phat->construct_ci" in d_r and "rpath:ci_halfwidth->solve_sample_n" not in d_r:
                        pen *= 0.45
                        reasons.append("ci_construct_vs_sample_n_conflict")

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

            full_semantic = (
                w.dense * dcos
                + w.task * task_al
                + w.conjunction * conj
                + w.ir_constraint * ir_sc
                + w.concept_hierarchy * concept_sc
                + w.operation_intent * intent_sc
                + w.subexpr_skeleton * skel_sc
                + w.reasoning_graph * reason_sc
                + w.subpart_reasoning * subpart_sc
            )
            # Sublinear Stage-1 anchor + additive BM25F zone-weighted semantic score eliminates
            # 400-word multi-part length bias while preserving multi-part recall when stem_sc == 0.
            s1_anchor = w.stage1 * math.sqrt(max(0.0, s1n))
            final = (s1_anchor + full_semantic + 2.25 * w.primary_stem_zone * stem_sc) * pen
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
                    concept_hierarchy_score=round(concept_sc, 6),
                    operation_intent_score=round(intent_sc, 6),
                    subexpr_skeleton_score=round(skel_sc, 6),
                    primary_stem_score=round(stem_sc, 6),
                    reasoning_graph_score=round(reason_sc, 6),
                    subpart_reasoning_score=round(subpart_sc, 6),
                    reasons=reasons,
                )
            )
        out.sort(key=lambda b: (-b.final_score, b.sid))
        return out

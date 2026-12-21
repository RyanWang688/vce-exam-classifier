"""Operation NEXUS P3 — Mathematical Reasoning Graph & Invariant Retrieval Features (MRI 3.0).

Extracts deeper structural reasoning semantics beyond keyword/AST overlap:
  - Given roles (`given:*`) and mathematical solve goals (`goal:*`)
  - Given-Operation-Goal triples (`gog:<given>-><op>-><goal>`)
  - Ordered multi-step reasoning path bigrams (`rpath:<step1>-><step2>`)
  - Algebraic deformation invariants (`deform:*`) across variable/surface rewrites
  - Domain & constraint signatures (`domsig:*`)
  - Per-part sub-question feature isolation so single-part matching avoids 400-word dilution
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ReasoningFeatureBundle:
    """Structured reasoning-level retrieval representation for a question or query."""

    givens: frozenset[str]
    goals: frozenset[str]
    gog_triples: frozenset[str]
    reasoning_paths: frozenset[str]
    deformations: frozenset[str]
    domain_signatures: frozenset[str]
    all_tags: frozenset[str]
    part_tags: tuple[frozenset[str], ...] = ()


_GIVEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("given:func_def", re.compile(r"\b[fghp]\s*\(\s*[xtu]\s*\)\s*=|\\mapsto", re.I)),
    ("given:derivative", re.compile(r"[fgh]\s*'\s*\(|\\frac\{d[a-z]\}\{d[a-z]\}|dy/dx|gradient\s+function", re.I)),
    ("given:initial_cond", re.compile(r"[fghy]\s*\(\s*0\s*\)\s*=|[fghy]\s*\(\s*-?\d+\s*\)\s*=|when\s+[xt]\s*=\s*-?\d+", re.I)),
    ("given:prob_dist", re.compile(r"\\mathrm\{bi\}|\\mathrm\{n\}\s*\(|binomial|normal(?:ly)?\s+distribut|probability\s+density|pdf\b|random\s+variable", re.I)),
    ("given:matrix", re.compile(r"\\begin\{[bp]?matrix\}|transition\s+matrix|determinant", re.I)),
    ("given:vector", re.compile(r"\\mathbf\{[ijk]\}|\\underset\{~\}|\\overrightarrow|dot\s+product|scalar\s+resolute", re.I)),
    ("given:recurrence", re.compile(r"[uv]_\{?\s*n\s*\+\s*1\s*\}?|recurrence\s+relation|difference\s+equation", re.I)),
    ("given:parameter_family", re.compile(r"(?:real\s+(?:constant|number|parameter)|where)\s+[abckmp]\b|\\in\s*\\mathbb\{r\}", re.I)),
)

_GOAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("goal:tangent_normal", re.compile(r"equation\s+of\s+(?:the\s+)?(?:tangent|normal)|normal\s+to\s+(?:the\s+)?(?:curve|graph)|tangent\s+(?:to|at)", re.I)),
    ("goal:stationary_opt", re.compile(r"stationary\s+point|turning\s+point|local\s+(?:max|min)|maximum\s+(?:area|volume|value|profit)|minimum\s+(?:distance|cost|value)", re.I)),
    ("goal:area_integral", re.compile(r"area\s+(?:enclosed|bounded|between|under)|definite\s+integral|\\int_\{?[-0-9a-z\\]|average\s+value\s+of", re.I)),
    ("goal:avg_rate", re.compile(r"average\s+rate\s+of\s+change|gradient\s+of\s+the\s+(?:chord|secant)", re.I)),
    ("goal:conditional_prob", re.compile(r"given\s+that|conditional\s+prob|\\pr\s*\([^()]*?(?:\\mid|\|)[^()]*?\)", re.I)),
    ("goal:inverse_domain", re.compile(r"inverse\s+function|f\^\{\s*-1\s*\}|maximal\s+domain|implied\s+domain|domain\s+and\s+range", re.I)),
    ("goal:parameter_discriminant", re.compile(r"(?:values?\s+of|find)\s+[abckmp]\s+(?:for\s+which|so\s+that|such\s+that)|no\s+real\s+solutions|two\s+distinct|unique\s+solution|infinitely\s+many\s+solutions", re.I)),
    ("goal:kinematics_rate", re.compile(r"velocity|acceleration|displacement|particle\s+moves|related\s+rates|rate\s+of\s+(?:increase|decrease|change\s+of\s+volume)", re.I)),
    ("goal:hypothesis_ci", re.compile(r"confidence\s+interval|margin\s+of\s+error|sample\s+size\s+n|p-value|null\s+hypothesis", re.I)),
    ("goal:quantile_inverse_prob", re.compile(r"\bquantile\b|percentile|find\s+[ck]\s+such\s+that\s+\\pr|median\s+of\s+the\s+distribution|inverse\s+normal", re.I)),
    ("goal:solve_root", re.compile(r"\bsolve\b|x-?intercept|roots?\s+of|general\s+solution", re.I)),
    ("goal:steady_state_markov", re.compile(r"steady\s+state|long[-\s]?run|after\s+\d+\s+(?:days|weeks|steps|transitions)", re.I)),
)

_DEFORM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # e^(2x) - 5e^x + 6 = 0 or a*e^(2kt) + b*e^(kt) + c = 0 (variable-agnostic hidden quadratic)
    ("deform:quad_in_exp", re.compile(r"e\^\{\s*2[a-z]+\s*\}|e\^\{2\*?[a-z]+\}|e\^\{?\s*-[a-z]\s*\}?\s*\+\s*\d+e\^", re.I)),
    # sin^2(x), cos(2x) linear/quadratic trig reduction
    ("deform:quad_in_trig", re.compile(r"(?:\\sin|\\cos)\s*\^\{\s*2\s*\}|\\cos\s*\(\s*2[a-z]|sin\s*\^\s*2\b", re.I)),
    # log_a(b) + log_a(c) or k*log(x) = log(x^k)
    ("deform:log_power_law", re.compile(r"(?:\\log|\\ln)[^$]{0,35}(?:\+|-)\s*(?:\d+\s*)?(?:\\log|\\ln)|\\log_\{?[0-9a-z]+\}?", re.I)),
    # (ax+b)/(cx+d) or quotient decomposition for asymptotes/integration
    ("deform:rational_asymptote", re.compile(r"\\frac\s*\{[^}]*[a-z][^}]*\}\s*\{[^}]*[a-z][^}]*\}|asymptote", re.I)),
    # chain / product derivative or integration by recognition (g'(x) f(g(x)))
    ("deform:integration_by_recognition", re.compile(r"hence\s+(?:find|evaluate)\s+(?:an\s+antiderivative|\\int)|by\s+recognition|d/dx.*\bhence\b|\\int", re.I)),
    ("deform:chain_product_comp", re.compile(r"f\s*\(\s*g\s*\(|g\s*\(\s*f\s*\(|e\^\{[^}]+\}\s*(?:\\sin|\\cos|[a-z]\^)|[a-z]\s*\\log", re.I)),
    # difference of squares disguised: x^4 - a^4, e^(2x) - a^2, etc.
    ("deform:hidden_diff_squares", re.compile(r"[a-z]\^\{?4\}?\s*-|e\^\{2[a-z]\}\s*-\s*\d+", re.I)),
)

_DOMSIG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("domsig:restricted_open_positive", re.compile(r"\(\s*0\s*,\s*\\infty\s*\)|x\s*>\s*0|t\s*>\s*0|t\s*\\ge\s*0|x\s*\\in\s*\\mathbb\{r\}\^\{?\+\}?", re.I)),
    ("domsig:restricted_half_line", re.compile(r"\[\s*-?\d+[a-z]*\s*,\s*\\infty\s*\)|\(\s*-\\infty\s*,\s*-?\d+|x\s*(?:\\ge|>=|\\le|<=)\s*-?\d+", re.I)),
    ("domsig:periodic_bounded_window", re.compile(r"0\s*(?:\\le|<=|<)\s*[a-z]\s*(?:\\le|<=|<)\s*2?\\pi|\[0\s*,\s*2?\\pi\]", re.I)),
    ("domsig:denom_singularity", re.compile(r"denominator|undefined\s+when|x\s*(?:\\ne|!=)\s*-?\d+|vertical\s+asymptote", re.I)),
    ("domsig:parameter_k_family", re.compile(r"[abckmp]\s*\\in\s*\\mathbb\{r\}|(?:real\s+constant|parameter)\s+[abckmp]\b", re.I)),
    ("domsig:discrete_integer", re.compile(r"n\s*\\in\s*\\mathbb\{z\}\^?\+?|integer\s+values?\s+of\s+n|least\s+(?:number|integer)\s+of\s+(?:trials|samples)", re.I)),
)


def _derive_reasoning_paths(givens: set[str], goals: set[str], deformations: set[str], low: str) -> tuple[set[str], set[str]]:
    """Infer Given->Op->Goal (`gog:*`) triples and 2-step reasoning chain bigrams (`rpath:*`)."""
    gog: set[str] = set()
    rpath: set[str] = set()

    if "goal:stationary_opt" in goals:
        rpath.add("rpath:differentiate->equate_zero")
        rpath.add("rpath:equate_zero->classify_extremum")
        gog.add("gog:func->differentiate->stationary_opt")
    if "goal:tangent_normal" in goals:
        rpath.add("rpath:differentiate->eval_gradient")
        if "normal" in low:
            rpath.add("rpath:eval_gradient->neg_reciprocal")
            gog.add("gog:func->differentiate_neg_inv->normal_line")
        else:
            rpath.add("rpath:eval_gradient->point_slope")
            gog.add("gog:func->differentiate->tangent_line")
    if "goal:area_integral" in goals:
        if "between" in low or "enclosed" in low:
            rpath.add("rpath:find_intersections->definite_integral")
            gog.add("gog:curves->intersect_integrate->area_between")
        else:
            rpath.add("rpath:antidifferentiate->apply_bounds")
            gog.add("gog:integrand->antidifferentiate->definite_integral")
    if "deform:integration_by_recognition" in deformations or ("hence" in low and ("integral" in low or "\\int" in low)):
        rpath.add("rpath:differentiate->rearrange_integral")
        gog.add("gog:derivative->rearrange->antiderivative")
    if "goal:parameter_discriminant" in goals:
        if "infinitely many" in low or "no solution" in low or "unique solution" in low:
            rpath.add("rpath:matrix_det->equate_zero")
            rpath.add("rpath:equate_zero->check_ratio_consistency")
            gog.add("gog:linear_system->determinant->parameter_regime")
        else:
            rpath.add("rpath:compute_discriminant->solve_inequality")
            gog.add("gog:quadratic->discriminant->parameter_bounds")
    if "goal:inverse_domain" in goals:
        if "inverse" in low or "f^{-1}" in low or "f^-1" in low:
            rpath.add("rpath:restrict_monotonic->swap_xy_solve")
            gog.add("gog:func->swap_xy->inverse_with_domain")
        else:
            rpath.add("rpath:extract_arg_constraints->intersect_domain")
            gog.add("gog:func->solve_inequality->maximal_domain")
    if "goal:conditional_prob" in goals:
        rpath.add("rpath:compute_intersection->divide_marginal")
        gog.add("gog:events->bayes_ratio->conditional_prob")
    if "goal:quantile_inverse_prob" in goals:
        rpath.add("rpath:inv_norm->standardize_z")
        gog.add("gog:prob_target->inv_norm->quantile_cutoff")
    if "goal:hypothesis_ci" in goals:
        if "sample size" in low or "margin of error" in low or ("find n" in low and "confidence" in low):
            rpath.add("rpath:ci_halfwidth->solve_sample_n")
            gog.add("gog:margin_target->solve_n->sample_size")
        else:
            rpath.add("rpath:estimate_phat->construct_ci")
            gog.add("gog:sample_stats->z_se->confidence_interval")
    if "goal:kinematics_rate" in goals:
        if "related rate" in low or "dt" in low and "dv" in low:
            rpath.add("rpath:chain_rule->substitute_instant")
            gog.add("gog:geometry_eq->chain_rate->rate_at_instant")
        else:
            rpath.add("rpath:integrate_accel_vel->apply_initial_cond")
            gog.add("gog:motion_rate->calculus_ic->kinematics_state")
    if "deform:quad_in_exp" in deformations:
        rpath.add("rpath:sub_u_exp->solve_quadratic_positive_u")
        gog.add("gog:exp_eq->u_substitution->positive_roots")
    if "deform:quad_in_trig" in deformations:
        rpath.add("rpath:trig_identity->solve_periodic_window")
        gog.add("gog:trig_eq->pythagorean_identity->window_roots")
    if "goal:steady_state_markov" in goals:
        rpath.add("rpath:transition_matrix->steady_state_eigen")
        gog.add("gog:markov_matrix->power_or_solve->steady_state")
    if "given:derivative" in givens and "given:initial_cond" in givens:
        rpath.add("rpath:antidifferentiate->apply_initial_cond")
        gog.add("gog:deriv_plus_ic->integrate_ic->particular_solution")

    return gog, rpath


def _extract_single_text(text: str) -> ReasoningFeatureBundle:
    src = text or ""
    low = src.lower()
    givens = {name for name, pat in _GIVEN_PATTERNS if pat.search(src)}
    goals = {name for name, pat in _GOAL_PATTERNS if pat.search(src)}
    deforms = {name for name, pat in _DEFORM_PATTERNS if pat.search(src)}
    domsigs = {name for name, pat in _DOMSIG_PATTERNS if pat.search(src)}
    gog, rpath = _derive_reasoning_paths(givens, goals, deforms, low)
    all_tags = frozenset(givens | goals | gog | rpath | deforms | domsigs)
    return ReasoningFeatureBundle(
        givens=frozenset(givens),
        goals=frozenset(goals),
        gog_triples=frozenset(gog),
        reasoning_paths=frozenset(rpath),
        deformations=frozenset(deforms),
        domain_signatures=frozenset(domsigs),
        all_tags=all_tags,
    )


def extract_reasoning_retrieval_features(
    text: str,
    *,
    sub_parts: Sequence[dict[str, Any] | Any] | None = None,
    ir_tags: set[str] | None = None,
) -> ReasoningFeatureBundle:
    """Extract MRI 3.0 reasoning graph, deformation invariants, domain signatures & part bundles."""
    base = _extract_single_text(text)
    part_bundles: list[frozenset[str]] = []
    if sub_parts:
        for sp in sub_parts:
            ptxt = sp.get("text", "") if isinstance(sp, dict) else getattr(sp, "text", "")
            if ptxt:
                pb = _extract_single_text(f"{text[:260]}\n{ptxt}")
                part_bundles.append(pb.all_tags)
    extra_ir: set[str] = set()
    if ir_tags:
        if any(t in ir_tags for t in ("ir_kind:piecewise", "concept:piecewise_hybrid")):
            extra_ir.add("domsig:piecewise_branch")
        if any(t in ir_tags for t in ("ir_kind:matrix",)):
            extra_ir.add("given:matrix")
    merged = base.all_tags | extra_ir
    return ReasoningFeatureBundle(
        givens=base.givens,
        goals=base.goals,
        gog_triples=base.gog_triples,
        reasoning_paths=base.reasoning_paths,
        deformations=base.deformations,
        domain_signatures=base.domain_signatures | ({t for t in extra_ir if t.startswith("domsig:")}),
        all_tags=frozenset(merged),
        part_tags=tuple(part_bundles),
    )

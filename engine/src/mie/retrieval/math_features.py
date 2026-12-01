"""Mathematical lexical, CanonicalMathIR semantic, and Knowledge Graph feature extraction for retrieval."""

from __future__ import annotations

import re
from enum import StrEnum

from mie.data.dedupe import canonical_text_for_question
from mie.data.schemas import CanonicalQuestion
from mie.knowledge_graph import build_default_vcaa_knowledge_graph
from mie.math_engine.latex_parser import extract_latex_blocks, parse_math_expression

VCE_MATH_SYNONYMS: dict[str, list[str]] = {
    "derivative": ["differentiate", "differentiation", "gradient", "tangent", "rate"],
    "differentiate": ["derivative", "differentiation", "gradient"],
    "integral": ["integrate", "antiderivative", "antidifferentiation", "area"],
    "antiderivative": ["integral", "integrate", "antidifferentiation"],
    "binomial": ["bernoulli", "trials"],
    "normal": ["gaussian", "standardised", "standardized", "zscore"],
    "stationary": ["turning", "maximum", "minimum", "inflection"],
    "asymptote": ["vertical", "horizontal", "hyperbola", "truncus"],
    "transition": ["steady", "markov", "matrix"],
    "annuity": ["perpetuity", "reducing", "compound", "loan"],
    "complex": ["argand", "modulus", "argument", "cis", "conjugate"],
    "vector": ["dot", "cross", "projection", "parallel", "perpendicular"],
}

_STOPWORDS = frozenset(
    {
        "the", "a", "an", "of", "and", "or", "in", "to", "for", "is", "are",
        "by", "on", "at",
        "find", "calculate", "let", "if", "that", "with", "using", "given",
        "evaluate", "determine", "consider", "what", "when", "where", "which",
        "equal", "whose", "there", "this", "from", "into", "then",
    }
)

_KG = build_default_vcaa_knowledge_graph()


class QueryIntent(StrEnum):
    FACET_ONLY = "facet_only"
    FORMULA_STRUCTURAL = "formula_structural"
    CONCEPT_METHOD = "concept_method"


def classify_query_intent(query_text: str) -> QueryIntent:
    q = (query_text or "").strip()
    if not q:
        return QueryIntent.FACET_ONLY
    if extract_latex_blocks(q) or any(tok in q for tok in ("\\", "^", "=", "|", "dy/dx", "Bi(", "e^")):
        return QueryIntent.FORMULA_STRUCTURAL
    return QueryIntent.CONCEPT_METHOD


def extract_core_terms(text: str) -> frozenset[str]:
    """Extract normalized non-stopword lexical content tokens for core-term coverage scoring."""
    low = (text or "").lower()
    # Ignore pure LaTeX wrapper tokens while keeping meaningful mathematical identifiers
    cleaned = re.sub(r"\\(?:displaystyle|mathrm|text|left|right|begin|end|quad)\b", " ", low)
    toks = re.findall(r"[a-z]{2,}", cleaned)
    return frozenset(t for t in toks if t not in _STOPWORDS)


def extract_polarity_flags(text: str) -> frozenset[str]:
    """Fast deterministic polarity & mathematical task flags to eliminate confounder collisions."""
    low = (text or "").lower()
    flags: set[str] = set()
    if re.search(r"e\^\{?\s*-|exp\(\s*-", low):
        flags.add("exp_neg")
    if re.search(r"e\^\{?\s*[2-9]|exp\(\s*[2-9]", low):
        flags.add("exp_pos_scaled")
    if re.search(r"\\int|definite\s+integral|antideriv", low):
        flags.add("has_integral")
    if re.search(r"\\frac\{d\}|f'\(|differentiat|derivative|tangent|stationary", low):
        flags.add("has_derivative")
    if re.search(r"given\s+that|conditional\s+prob", low) or (
        re.search(r"\\pr\b|\bpr\s*\(|probability", low) and re.search(r"\\mid|\|", low)
    ):
        flags.add("cond_prob")
    elif re.search(r"\\mathrm\{bi\}|binomial|\\binom|\bprobability\b", low):
        flags.add("uncond_prob")
    if re.search(r"\\begin\{cases\}|piecewise", low):
        flags.add("piecewise")
    if re.search(r"transition\s+matrix|steady\s+state|markov", low):
        flags.add("transition_matrix")
    if re.search(r"euler|step\s+size\s*h", low):
        flags.add("ode_euler")
    elif re.search(r"dy/dx\s*=|\\frac\{dy\}\{dx\}|differential\s+equation|separable", low):
        flags.add("ode_analytic")
    if re.search(r"v_\{?n\+1\}?|u_\{?n\+1\}?|reducing\s+balance|recurrence", low):
        flags.add("recurrence_loan")
    if re.search(r"gst|tax|discount|unit\s+price", low):
        flags.add("consumer_gst")
    return frozenset(flags)


def extract_math_structural_tokens(text: str, *, use_sympy: bool = False) -> set[str]:
    """Extract normalized mathematical formula signatures, polarity pairs, and AST 3-grams."""
    tags: set[str] = set()
    low = (text or "").lower()
    pflags = extract_polarity_flags(text)

    if "exp_neg" in pflags:
        tags.add("ast:neg_exp")
    if "exp_pos_scaled" in pflags:
        tags.add("ast:scaled_pos_exp")
    if "has_integral" in pflags:
        tags.add("ast:integral")
    if "has_derivative" in pflags:
        tags.add("ast:derivative")
    if "has_integral" in pflags and "exp_neg" in pflags:
        tags.add("ir:int_exp_neg")
    if "has_integral" in pflags and "exp_pos_scaled" in pflags:
        tags.add("ir:int_exp_pos")
    if "has_derivative" in pflags and "exp_neg" in pflags:
        tags.add("ir:diff_exp_neg")
    if "cond_prob" in pflags:
        tags.add("ast:conditional_prob")
        tags.add("ir:cond_binomial")
    elif "uncond_prob" in pflags:
        tags.add("ir:uncond_binomial")
    if "piecewise" in pflags:
        tags.add("ast:piecewise")
    if "transition_matrix" in pflags or re.search(r"\\begin\{[pb]?matrix\}", low):
        tags.add("ast:matrix")
    if "ode_euler" in pflags:
        tags.add("ir:ode_euler")
    if "ode_analytic" in pflags:
        tags.add("ast:ode")
    if "recurrence_loan" in pflags:
        tags.add("ast:recurrence")

    if re.search(r"\\mathrm\{bi\}|binomial|\\binom", low):
        tags.add("ast:binomial")
    if re.search(r"normal|n\(\s*\d|standard\s+deviation", low):
        tags.add("ast:normal_dist")
    if re.search(r"\\sin|\\cos|\\tan", low):
        tags.add("ast:trig")
    if re.search(r"\\ln|\\log", low):
        tags.add("ast:logarithm")
    if re.search(r"\\sqrt", low):
        tags.add("ast:radical")
    if re.search(r"cis|arg\(|argand|\\bar\{z\}|1\s*\+\s*i\b|\bcomplex\b", low):
        tags.add("ast:complex")
    if re.search(r"\\vec|dot\s+product|scalar\s+resolute", low):
        tags.add("ast:vector")

    blocks = extract_latex_blocks(text)[:4]
    if use_sympy:
        for blk in blocks:
            try:
                parsed = parse_math_expression(blk)
                if parsed.parse_ok:
                    for op in parsed.operator_signature:
                        tags.add(f"sym:{op}")
            except Exception:
                continue

    for blk in blocks:
        norm = re.sub(r"\d+(?:\.\d+)?", "N", blk)
        norm = re.sub(r"\b[a-zA-Z]\b", "V", norm)
        compact = re.sub(r"\s+", "", norm)
        if 3 <= len(compact) <= 64:
            for i in range(0, len(compact) - 3 + 1):
                tags.add(f"m3:{compact[i : i + 3]}")
    return tags


def build_fts_query(query_text: str) -> str:
    """Build a safe SQLite FTS5 query incorporating core terms and VCE synonym expansion."""
    tokens = re.findall(r"[a-z0-9]+", (query_text or "").lower())
    kept = [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS][:12]
    # Include polarity verbalization tokens so formula queries match verbalized FTS docs
    pflags = extract_polarity_flags(query_text)
    if "exp_neg" in pflags:
        kept.append("sem_exp_neg")
    if "exp_pos_scaled" in pflags:
        kept.append("sem_exp_pos")
    if "cond_prob" in pflags:
        kept.append("sem_cond_prob")
    if "piecewise" in pflags:
        kept.append("sem_piecewise")
    if "transition_matrix" in pflags:
        kept.append("sem_transition_matrix")
    if "has_integral" in pflags:
        kept.append("sem_integral")
    if not kept:
        return ""
    expanded: list[str] = []
    for tok in kept:
        expanded.append(f'"{tok}"')
        for syn in VCE_MATH_SYNONYMS.get(tok, [])[:2]:
            expanded.append(f'"{syn}"')
    return " OR ".join(dict.fromkeys(expanded))


def question_search_document(q: CanonicalQuestion) -> str:
    """Serialize question text paired with semantic IR flags & matched Knowledge Graph strategies."""
    base = " ".join(
        [
            q.topic,
            q.subject.value,
            q.question_type.value,
            q.skill,
            canonical_text_for_question(q),
        ]
    )
    pflags = extract_polarity_flags(base)
    sem_tokens: list[str] = []
    if "exp_neg" in pflags:
        sem_tokens.append("sem_exp_neg")
    if "exp_pos_scaled" in pflags:
        sem_tokens.append("sem_exp_pos")
    if "cond_prob" in pflags:
        sem_tokens.append("sem_cond_prob")
    if "piecewise" in pflags:
        sem_tokens.append("sem_piecewise")
    if "transition_matrix" in pflags:
        sem_tokens.append("sem_transition_matrix")
    if "has_integral" in pflags:
        sem_tokens.append("sem_integral")
    kg_matches = _KG.match_solution_strategies(base, subject=q.subject, top_k=2)
    kg_tokens = [st.node_id.replace(".", "_") for st, _ in kg_matches]
    if sem_tokens or kg_tokens:
        return base + " " + " ".join(sem_tokens + kg_tokens)
    return base

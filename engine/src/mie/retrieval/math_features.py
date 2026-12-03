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
    "deriv": ["derivative", "differentiate", "differentiation", "gradient", "tangent"],
    "integral": ["integrate", "antiderivative", "antidifferentiation", "area"],
    "antiderivative": ["integral", "integrate", "antidifferentiation"],
    "log": ["logarithm", "logarithmic", "domain"],
    "binomial": ["bernoulli", "trials"],
    "normal": ["gaussian", "standardised", "standardized", "zscore"],
    "stationary": ["turning", "maximum", "minimum", "inflection"],
    "asymptote": ["vertical", "horizontal", "hyperbola", "truncus"],
    "transition": ["steady", "markov", "matrix"],
    "annuity": ["perpetuity", "reducing", "compound", "loan"],
    "complex": ["argand", "modulus", "argument", "cis", "conjugate"],
    "vector": ["dot", "cross", "projection", "parallel", "perpendicular"],
    "differential": ["separable", "ode", "slope"],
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

_TEX_ARTIFACT_TOKENS = frozenset(
    {
        "dx", "dt", "du", "dy", "dz", "dp", "dv", "dr",
        "mathrm", "displaystyle", "textstyle", "quad", "qquad",
        "left", "right", "big", "bigg", "frac", "dfrac", "tfrac",
        "mathbb", "mathbf", "mathit", "mathsf", "operatorname", "text",
        "begin", "end", "cases", "bmatrix", "pmatrix", "array",
        "le", "ge", "ne", "to", "rightarrow", "mapsto", "cdot", "times", "infty",
    }
)

_STEM_NORMALIZE: dict[str, str] = {
    "derivative": "deriv",
    "derivatives": "deriv",
    "differentiate": "deriv",
    "differentiating": "deriv",
    "differentiation": "deriv",
    "differentiable": "deriv",
    "antiderivative": "integral",
    "antiderivatives": "integral",
    "antidifferentiation": "integral",
    "integrate": "integral",
    "integrating": "integral",
    "integration": "integral",
    "integrals": "integral",
    "logarithm": "log",
    "logarithms": "log",
    "logarithmic": "log",
    "ln": "log",
    "turning": "stationary",
    "argand": "complex",
    "conjugate": "complex",
    "modulus": "complex",
    "separable": "differential",
    "markov": "transition",
    "steady": "transition",
}

_KG = build_default_vcaa_knowledge_graph()


class QueryIntent(StrEnum):
    FACET_ONLY = "facet_only"
    FORMULA_STRUCTURAL = "formula_structural"
    MIXED_CONCEPT_FORMULA = "mixed_concept_formula"
    CONCEPT_METHOD = "concept_method"


def classify_query_intent(query_text: str) -> QueryIntent:
    q = (query_text or "").strip()
    if not q:
        return QueryIntent.FACET_ONLY
    has_math = bool(
        extract_latex_blocks(q) or any(tok in q for tok in ("\\", "^", "=", "|", "dy/dx", "Bi(", "e^"))
    )
    if has_math:
        prose = re.sub(r"\\\(.*?\\\)|\\\[.*?\\\]|\$\$.*?\$\$|\$.*?\$", " ", q, flags=re.S)
        prose = re.sub(r"\\(?:begin|end|mathbb|mathrm|text|operatorname)\s*\{[^}]*\}", " ", prose)
        prose = re.sub(r"\\[A-Za-z]+\*?", " ", prose)
        prose_terms = {
            tok
            for tok in re.findall(r"[a-z]{3,}", prose.lower())
            if tok not in _STOPWORDS and tok not in _TEX_ARTIFACT_TOKENS
        }
        if len(prose_terms) >= 2:
            return QueryIntent.MIXED_CONCEPT_FORMULA
        return QueryIntent.FORMULA_STRUCTURAL
    return QueryIntent.CONCEPT_METHOD


def extract_core_terms(text: str) -> frozenset[str]:
    """Extract normalized non-stopword lexical content tokens with semantic TeX & VCE stem folding."""
    low = (text or "").lower()
    # Map semantic TeX macros to mathematical concepts before stripping generic layout commands
    low = re.sub(r"\\int\b", " integral ", low)
    low = re.sub(r"\\frac\s*\{\s*d[^}]*\}\s*\{\s*d[^}]*\}", " deriv ", low)
    low = re.sub(r"\\(?:ln|log)\b", " log ", low)
    low = re.sub(r"\\pr\b", " probability ", low)
    low = re.sub(r"\\mid\b", " conditional ", low)
    low = re.sub(r"\\overline\b", " complex ", low)
    low = re.sub(r"\\begin\s*\{\s*cases\s*\}", " piecewise ", low)
    low = re.sub(r"\\operatorname\s*\{\s*cis\s*\}|\bcis\b", " complex ", low)
    # Strip remaining TeX commands completely so macro names do not pollute core lexical terms
    cleaned = re.sub(r"\\[a-z]+\*?", " ", low)
    raw_toks = re.findall(r"[a-z]{2,}", cleaned)
    normed: set[str] = set()
    for t in raw_toks:
        if t in _STOPWORDS or t in _TEX_ARTIFACT_TOKENS:
            continue
        normed.add(_STEM_NORMALIZE.get(t, t))
    return frozenset(normed)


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
    if re.search(r"given\s+that|conditional\s+prob|\\mid\b", low) or re.search(
        r"(?:\\pr|\bpr|\bp)\s*\([^()]*?\|[^()]*?\)", low
    ):
        flags.add("cond_prob")
    elif re.search(r"\\mathrm\{bi\}|binomial|\\binom|\bprobability\b|\\pr\b|\bpr\s*\(", low):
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
    if re.search(r"\\ln|\\log|logarithm", low):
        flags.add("has_logarithm")
    if re.search(r"cis|arg\(|argand|\\overline|\\bar\{z\}|1\s*\+\s*i\b|\bcomplex\b", low):
        flags.add("has_complex")
    if re.search(r"gst|tax|discount|unit\s+price", low):
        flags.add("consumer_gst")
    return frozenset(flags)


_TASK_FACET_PATTERNS: tuple[tuple[str, str], ...] = (
    ("task:integrate", r"\\int\b|antideriv|antidifferent|integrat|area\s+(?:between|under|enclosed|bounded)"),
    ("task:differentiate", r"\\frac\{d[a-z]?\}\{d[a-z]\}|f'\(|differentiat|derivative|rate\s+of\s+change|gradient\s+of"),
    ("task:stationary_turning", r"stationary|turning\s+point|local\s+(?:max|min)|point\s+of\s+inflection|maximum\s+value|minimum\s+value"),
    ("task:tangent_normal", r"\btangent\b|\bnormal\s+to\b|equation\s+of\s+the\s+(?:tangent|normal)"),
    ("task:cond_prob", r"given\s+that|conditional\s+prob|\\mid\b|(?:\\pr|\bpr|\bp)\s*\([^()]*?\|[^()]*?\)"),
    ("task:domain_range", r"\bdomain\b|\brange\b|maximal\s+domain|implied\s+domain"),
    ("task:inverse_func", r"inverse\s+function|f\^\{\s*-1\s*\}|\^\{-1\}\s*\(|f\^-1"),
    ("task:piecewise_hybrid", r"\\begin\{cases\}|piecewise|hybrid\s+function"),
    ("task:ode_solve", r"differential\s+equation|separable|dy/dx\s*=|\\frac\{dy\}\{dx\}\s*=|euler'?s\s+method|slope\s+field"),
    ("task:complex_argand_polar", r"argand|\bcis\b|\\operatorname\{cis\}|modulus|\\arg\b|\barg\(|polar\s+form|conjugate|\\overline\{z|roots\s+of\s+unity|\\mathbb\{c\}"),
    ("task:markov_transition", r"transition\s+matrix|markov|steady\s+state|long[-\s]term"),
    ("task:vectors", r"\\vec|\\underset\{\\sim\}|vector|scalar\s+resolute|vector\s+resolute|dot\s+product|unit\s+vector"),
    ("task:kinematics", r"velocity|acceleration|displacement|particle\s+moves|kinematic"),
    ("task:binomial_normal", r"binomial|\\mathrm\{bi\}|normal(?:ly)?\s+distribut|standard\s+deviation|\bn\(\s*[\d\\]|confidence\s+interval|sample\s+proportion"),
    ("task:logarithm_exp", r"\\ln\b|\\log|logarithm|e\^\{|exponential"),
    ("task:trig", r"\\sin|\\cos|\\tan|trigonometric|period|amplitude"),
    ("task:recurrence_finance", r"recurrence|annuity|perpetuity|reducing\s+balance|compound\s+interest|v_\{?n\+1"),
)
_TASK_FACET_RES = tuple((name, re.compile(pat)) for name, pat in _TASK_FACET_PATTERNS)


def extract_math_task_facets(text: str) -> frozenset[str]:
    """Deterministic mathematical solve-target / task facets used by the Stage-2 relevance reranker."""
    low = (text or "").lower()
    if not low:
        return frozenset()
    facets = {name for name, rx in _TASK_FACET_RES if rx.search(low)}
    # `|x|` absolute value must never masquerade as conditional probability
    if "task:cond_prob" in facets and not re.search(r"\\pr|\bpr\b|\bp\s*\(|probab|given\s+that|conditional", low):
        facets.discard("task:cond_prob")
    return frozenset(facets)


def extract_typed_math_ir_tokens(text: str, *, max_blocks: int = 3) -> set[str]:
    """Extract typed CanonicalMathIR object kinds, value types, operators, and domain tags."""
    from mie.math_semantic.parser import parse_to_canonical_ir

    tags: set[str] = set()
    blocks = [b for b in extract_latex_blocks(text) if 3 <= len(b) <= 160][:max_blocks]
    for blk in blocks:
        try:
            ir = parse_to_canonical_ir(blk, provenance="retrieval_feature")
        except Exception:
            continue
        if not ir.parse_ok:
            continue
        tags.add(f"ir_kind:{ir.kind.value}")
        tags.add(f"ir_type:{ir.value_type.value}")
        for op in ir.operator_signature[:6]:
            tags.add(f"ir_op:{op}")
        for asm in ir.assumptions:
            if asm not in ("unconstrained", "unknown"):
                tags.add(f"ir_dom:{asm}")
        if ir.domain_str or ir.domain_constraints:
            tags.add("ir_dom:restricted")
    return tags


def extract_math_structural_tokens(
    text: str,
    *,
    use_sympy: bool = False,
    use_ir: bool = True,
) -> set[str]:
    """Extract normalized mathematical formula signatures, Typed-MathIR motifs, and AST 3-grams."""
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
    if "has_logarithm" in pflags or re.search(r"\\ln|\\log", low):
        tags.add("ast:logarithm")
    if re.search(r"\\sqrt", low):
        tags.add("ast:radical")
    if "has_complex" in pflags or re.search(r"cis|arg\(|argand|\\bar\{z\}|1\s*\+\s*i\b|\bcomplex\b", low):
        tags.add("ast:complex")
    if re.search(r"\\vec|dot\s+product|scalar\s+resolute", low):
        tags.add("ast:vector")

    if use_ir:
        tags.update(extract_typed_math_ir_tokens(text))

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


def _semantic_verbal_tokens(pflags: frozenset[str], *, broad: bool = True) -> list[str]:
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
    if broad:
        if "has_derivative" in pflags:
            sem_tokens.append("sem_deriv")
        if "has_logarithm" in pflags:
            sem_tokens.append("sem_logarithm")
        if "has_complex" in pflags:
            sem_tokens.append("sem_complex")
        if "ode_analytic" in pflags or "ode_euler" in pflags:
            sem_tokens.append("sem_ode")
    return sem_tokens


def build_fts_query(query_text: str) -> str:
    """Build a safe SQLite FTS5 query incorporating core terms, stem normalization & VCE synonym expansion."""
    tokens = re.findall(r"[a-z0-9]+", (query_text or "").lower())
    kept: list[str] = []
    for t in tokens:
        if len(t) < 2 or t in _STOPWORDS or t in _TEX_ARTIFACT_TOKENS:
            continue
        kept.append(t)
        norm_t = _STEM_NORMALIZE.get(t)
        if norm_t and norm_t not in kept:
            kept.append(norm_t)
    kept = kept[:12]
    # Include high-specificity polarity verbalization tokens so formula queries match verbalized FTS docs
    pflags = extract_polarity_flags(query_text)
    kept.extend(_semantic_verbal_tokens(pflags, broad=False))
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
    sem_tokens = _semantic_verbal_tokens(pflags)
    kg_matches = _KG.match_solution_strategies(base, subject=q.subject, top_k=2)
    kg_tokens = [st.node_id.replace(".", "_") for st, _ in kg_matches]
    if sem_tokens or kg_tokens:
        return base + " " + " ".join(sem_tokens + kg_tokens)
    return base

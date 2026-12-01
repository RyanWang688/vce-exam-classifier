"""Mathematical lexical & AST structural feature extraction for hybrid retrieval."""

from __future__ import annotations

import re

from mie.data.dedupe import canonical_text_for_question
from mie.data.schemas import CanonicalQuestion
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


def extract_math_structural_tokens(text: str, *, use_sympy: bool = False) -> set[str]:
    """Extract normalized mathematical formula signatures, operator motifs, and domain tags."""
    tags: set[str] = set()
    low = (text or "").lower()

    # High-signal domain constructs sensitive to math syntax (exponent sign, conditional prob, etc.)
    if re.search(r"e\^\{?\s*-|exp\(\s*-", low):
        tags.add("ast:neg_exp")
    if re.search(r"e\^\{?\s*[2-9]|exp\(\s*[2-9]", low):
        tags.add("ast:scaled_pos_exp")
    if re.search(r"\\int|integral|antideriv", low):
        tags.add("ast:integral")
    if re.search(r"\\frac\{d\}|f'\(|dy/dx|derivative", low):
        tags.add("ast:derivative")
    if re.search(r"\|.*>=|\|.*<=|given\s+that|pr\([^)]*\|", low):
        tags.add("ast:conditional_prob")
    if re.search(r"\\begin\{cases\}|piecewise", low):
        tags.add("ast:piecewise")
    if re.search(r"\\begin\{[pb]?matrix\}|transition\s+matrix|steady\s+state", low):
        tags.add("ast:matrix")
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
    if re.search(r"dy/dx\s*=|differential\s+equation|euler", low):
        tags.add("ast:ode")
    if re.search(r"v_\{?n\+1\}?|u_\{?n\+1\}?|recurrence", low):
        tags.add("ast:recurrence")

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

    # Normalized algebraic skeleton 3-grams from compacted math (sub-millisecond at 100k scale)
    for blk in blocks:
        norm = re.sub(r"\d+(?:\.\d+)?", "N", blk)
        norm = re.sub(r"\b[a-zA-Z]\b", "V", norm)
        compact = re.sub(r"\s+", "", norm)
        if 3 <= len(compact) <= 64:
            for i in range(0, len(compact) - 3 + 1):
                tags.add(f"m3:{compact[i : i + 3]}")
    return tags


def build_fts_query(query_text: str) -> str:
    """Build a safe SQLite FTS5 OR-query with VCE mathematical synonym expansion."""
    tokens = re.findall(r"[a-z0-9]+", (query_text or "").lower())
    # Filter stopwords
    stop = {"the", "a", "an", "of", "and", "or", "in", "to", "for", "is", "are", "find", "calculate", "let", "if", "that", "with"}
    kept = [t for t in tokens if len(t) >= 2 and t not in stop][:12]
    if not kept:
        return ""
    expanded: list[str] = []
    for tok in kept:
        expanded.append(f'"{tok}"')
        for syn in VCE_MATH_SYNONYMS.get(tok, [])[:3]:
            expanded.append(f'"{syn}"')
    return " OR ".join(dict.fromkeys(expanded))


def question_search_document(q: CanonicalQuestion) -> str:
    return " ".join(
        [
            q.topic,
            q.subject.value,
            q.question_type.value,
            q.skill,
            canonical_text_for_question(q),
        ]
    )

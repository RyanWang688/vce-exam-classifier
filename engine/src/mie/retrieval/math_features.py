"""Mathematical lexical, CanonicalMathIR semantic, sub-expression skeleton, concept hierarchy,
and operation-intent feature extraction for Mathematical Relevance Intelligence 2.0 (Phase V-A).
"""

from __future__ import annotations

import functools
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
    "secant": ["average", "rate", "chord", "gradient"],
    "trapezoidal": ["trapezium", "strips", "sloping", "estimate"],
    "confidence": ["proportion", "sample", "margin"],
}

_STOPWORDS = frozenset(
    {
        "the", "a", "an", "of", "and", "or", "in", "to", "for", "is", "are",
        "by", "on", "at",
        "find", "calculate", "let", "if", "that", "with", "using", "given",
        "evaluate", "determine", "consider", "what", "when", "where", "which",
        "equal", "whose", "there", "this", "from", "into", "then", "specified",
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
    "trapezium": "trapezoidal",
    "trapeziums": "trapezoidal",
    "trapezoids": "trapezoidal",
    "iterates": "iterate",
    "iteration": "iterate",
    "iterations": "iterate",
}

_KG = build_default_vcaa_knowledge_graph()

# Hierarchical mathematical concept taxonomy bridging symbolic math & textbook/VCAA phrasing
_CONCEPT_HIERARCHY_PATTERNS: tuple[tuple[str, str], ...] = (
    (
        "concept:trapezoidal_rule",
        r"trapezoid|trapezium|strips?\s+with\s+sloping|sloping\s+upper\s+edges|straight[-\s]line\s+segments?\s+between",
    ),
    (
        "concept:avg_rate_secant",
        r"average\s+rate\s+of\s+change|secant\s+(?:slope|line|gradient)|gradient\s+of\s+the\s+(?:chord|secant)|"
        r"\\frac\s*\{\s*f\([^)]+\)\s*-\s*f\([^)]+\)",
    ),
    (
        "concept:instantaneous_tangent",
        r"instantaneous\s+rate\s+of\s+change|equation\s+of\s+the\s+tangent|tangent\s+(?:line|at\s+the\s+point|to\s+the\s+graph|to\s+the\s+curve)",
    ),
    (
        "concept:normal_line",
        r"equation\s+of\s+the\s+normal|normal\s+to\s+the\s+(?:curve|graph)|perpendicular\s+to\s+the\s+tangent",
    ),
    (
        "concept:stationary_turning",
        r"stationary\s+point|turning\s+point|local\s+(?:maximum|minimum|extremum)|f'\s*\([^)]+\)\s*=\s*0|zero\s+gradient",
    ),
    (
        "concept:inflection",
        r"point\s+of\s+inflection|inflexion|f''\s*\([^)]+\)\s*=\s*0",
    ),
    (
        "concept:newton_method",
        r"newton'?s\s+method|newton\s+iterate|newton'?s?\s+root|x_\{?\s*n\s*\+\s*1\s*\}?\s*=\s*x_\{?\s*n\s*\}?\s*-\s*\\frac",
    ),
    (
        "concept:algorithm_pseudocode",
        r"pseudocode|algorithm|\bwhile\b[\s\S]{0,120}\bend\s*while\b|\bdefine\b[\s\S]{0,80}\breturn\b",
    ),
    (
        "concept:ci_proportion",
        r"confidence\s+interval|interval\s+estimate\s+for\s+(?:the\s+|an?\s+)?population\s+proportion|"
        r"population\s+proportion.*interval\s+estimate|1\.96\s*\\sqrt|\\hat\{p\}\s*(?:\\pm|±)",
    ),
    (
        "concept:cond_prob",
        r"conditional\s+probab|(?:\\pr|\bpr|\bp)\s*\([^()]*?(?:\\mid|\|)[^()]*?\)|"
        r"given\s+that[\s\S]{0,90}(?:probab|\\pr\b|\bpr\s*\(|event|random|selected|defective|win|rain)|"
        r"(?:probab|\\pr\b|\bpr\s*\()[\s\S]{0,120}given\s+that",
    ),
    (
        "concept:log_domain",
        r"(?:\\log|\\ln|logarithm)[\s\S]{0,100}(?:domain|\\to\s*(?:\\mathbb\{r\}|r\b))|"
        r"(?:maximal\s+domain|domain\s+of|domain\s+where)[\s\S]{0,100}(?:\\log|\\ln|logarithm)",
    ),
    (
        "concept:stationary_deriv",
        r"(?:stationary|turning\s+point)[\s\S]{0,120}(?:gradient|derivative|f'\(|tangent|differentiate)|"
        r"(?:gradient|derivative|f'\(|tangent|differentiate)[\s\S]{0,120}(?:stationary|turning\s+point)",
    ),
    (
        "concept:binomial_dist",
        r"binomial|\\mathrm\{bi\}\s*\(|\bbi\s*\(\s*\d|bernoulli",
    ),
    (
        "concept:normal_dist",
        r"normal(?:ly)?\s+distribut|standard\s+normal|z[-\s]score|\\mathrm\{n\}\s*\([^,]+,",
    ),
    (
        "concept:continuous_pdf",
        r"probability\s+density\s+function|continuous\s+random\s+variable",
    ),
    (
        "concept:piecewise_hybrid",
        r"\\begin\{cases\}|piecewise|hybrid\s+function|branch\s+function|smooth\s+junction",
    ),
    (
        "concept:maximal_domain",
        r"maximal\s+domain|implied\s+domain|domain\s+where.*defined|find.*domain\s+of|"
        r"(?:\\log|\\ln)[\s\S]{0,80}(?:domain|\\to\s*(?:\\mathbb\{r\}|r\b))",
    ),
    (
        "concept:inverse_func",
        r"inverse\s+function|f\^\{\s*-1\s*\}|g\^\{\s*-1\s*\}|f\^-1|one[-\s]to[-\s]one",
    ),
    (
        "concept:composite_func",
        r"composite\s+function|f\s*\(\s*g\s*\(|g\s*\(\s*f\s*\(|f\s*\\circ\s*g",
    ),
    (
        "concept:exp_neg_integral",
        r"\\int\b[^$]{0,60}(?:e\^\{\s*-|e\^-|\\exp\(\s*-)|(?:antiderivative|integral)[\s\S]{0,45}(?:negative\s+exponential|exponential\s+decay|e\^\{\s*-)",
    ),
    (
        "concept:definite_area_integral",
        r"definite\s+integral|area\s+(?:bounded|enclosed|between|under)|\\int_\{?[-0-9a-z\\]",
    ),
    (
        "concept:complex_argand_polar",
        r"argand|\bcis\b|\\operatorname\{cis\}|polar\s+form|de\s+moivre|roots\s+of\s+unity|"
        r"\\overline\{z|complex\s+conjugate|(?:modulus|argument).*complex|complex.*(?:modulus|argument)",
    ),
    (
        "concept:ode_separable",
        r"differential\s+equation|separable|\\frac\{dy\}\{dx\}|dy/dx|\\frac\{d[a-z]\}\{dt\}",
    ),
    (
        "concept:ode_euler",
        r"euler'?s\s+method|step\s+size\s*h?\s*=",
    ),
    (
        "concept:slope_field",
        r"slope\s+field|direction\s+field",
    ),
    (
        "concept:vector_resolute",
        r"vector\s+resolute|scalar\s+resolute|dot\s+product|scalar\s+product|\\underset\{\\sim\}",
    ),
    (
        "concept:kinematics",
        r"velocity|acceleration|displacement|particle\s+moves|kinematic",
    ),
    (
        "concept:markov_transition",
        r"transition\s+matrix|markov|steady\s+state|long[-\s](?:run|term).*state",
    ),
    (
        "concept:financial_recurrence",
        r"reducing\s+balance|annuity|perpetuity|compound\s+interest|amortis",
    ),
)
_CONCEPT_HIERARCHY_RES = tuple((name, re.compile(pat, re.I)) for name, pat in _CONCEPT_HIERARCHY_PATTERNS)

# Mathematical operation-intent & forward/inverse direction classifier
_OPERATION_INTENT_PATTERNS: tuple[tuple[str, str], ...] = (
    (
        "op_intent:interpret_meaning",
        r"\binterpret\b|repeated\s+sampling|meaning\s+of\s+a?\s*confidence\s+interval|"
        r"random\s+samples.*proportion\s+of.*intervals|expect.*intervals.*contain|statement.*correct.*confidence",
    ),
    (
        "op_intent:construct_estimate",
        r"construct\s+an?\s+(?:approximate\s+(?:\d+\s*%?\s*)?)?(?:confidence\s+)?interval|(?:find|determine|calculate)\s+an?\s+(?:approximate\s+)?(?:\d+\s*%?\s*)?confidence\s+interval|"
        r"interval\s+estimate.*from\s+observed\s+sample",
    ),
    (
        "op_intent:recover_parameter",
        r"confidence\s+interval.*is\s*\(\s*0\.\d+|given.*confidence\s+interval.*find\s+(?:the\s+)?(?:sample\s+size|value\s+of\s+n|margin\s+of\s+error)|"
        r"find\s+the\s+value\s+of\s+(?:k|a|b|c|m)\b",
    ),
    (
        "op_intent:algorithm_trace",
        r"pseudocode|analyse\s+pseudocode|algorithm.*newton|\bwhile\b|\bend\s*while\b|\bprint\b.*x",
    ),
    (
        "op_intent:iterate_step",
        r"newton\s+iterate|starting\s+value|x_0\s*=.*find\s+x_[123]|first\s+approximation|second\s+approximation",
    ),
    (
        "op_intent:numerical_quadrature",
        r"estimate\s+a?\s*definite\s+integral|approximate.*(?:integral|area).*trapez|strips\s+with\s+sloping",
    ),
    (
        "op_intent:compute_rate_slope",
        r"average\s+rate\s+of\s+change|secant\s+slope|compute.*slope\s+on\s+a?\s*(?:specified\s+)?interval",
    ),
    (
        "op_intent:find_domain",
        r"maximal\s+domain|implied\s+domain|find\s+the\s+domain|domain\s+where.*defined",
    ),
    (
        "op_intent:solve_ode_ivp",
        r"solve.*differential\s+equation|particular\s+solution|initial\s+condition",
    ),
    (
        "op_intent:prove_show",
        r"\bshow\s+that\b|\bprove\s+that\b|\bverify\s+that\b|\bhence\s+show\b",
    ),
)
_OPERATION_INTENT_RES = tuple((name, re.compile(pat, re.I)) for name, pat in _OPERATION_INTENT_PATTERNS)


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


def _strip_array_colspecs(low: str) -> str:
    return re.sub(r"\\begin\s*\{\s*array\s*\}\s*\{[^}]*\}", r"\\begin{array}", low)


def extract_concept_hierarchy(text: str) -> frozenset[str]:
    """Extract normalized curriculum & textbook mathematical concept tags (`concept:*`)."""
    low = _strip_array_colspecs((text or "").lower())
    if not low:
        return frozenset()
    concepts = {name for name, rx in _CONCEPT_HIERARCHY_RES if rx.search(low)}
    # Guard `|x|` absolute value from triggering conditional probability
    if "concept:cond_prob" in concepts and not re.search(r"\\pr|\bpr\b|\bp\s*\(|probab|given\s+that|conditional", low):
        concepts.discard("concept:cond_prob")
    # Disambiguate statistical `confidence interval` / `interval estimate` from function `maximal domain`
    if "concept:ci_proportion" in concepts and not re.search(r"maximal\s+domain|domain\s+of", low):
        concepts.discard("concept:maximal_domain")
    return frozenset(concepts)


def extract_operation_intents(text: str) -> frozenset[str]:
    """Extract problem operation & forward/inverse direction intents (`op_intent:*`)."""
    low = (text or "").lower()
    if not low:
        return frozenset()
    intents = {name for name, rx in _OPERATION_INTENT_RES if rx.search(low)}
    # Distinguish direct CI construction from CI parameter recovery or repeated-sampling interpretation
    if "op_intent:construct_estimate" in intents and (
        "op_intent:recover_parameter" in intents or "op_intent:interpret_meaning" in intents
    ):
        if re.search(r"confidence\s+interval.*is\s*\(\s*0\.\d+", low):
            intents.discard("op_intent:construct_estimate")
    return frozenset(intents)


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
    cleaned = re.sub(r"\\[a-z]+\*?", " ", low)
    raw_toks = re.findall(r"[a-z]{2,}", cleaned)
    normed: set[str] = set()
    for t in raw_toks:
        if t in _STOPWORDS or t in _TEX_ARTIFACT_TOKENS:
            continue
        # Prevent statistical "confidence interval" / "interval estimate" from polluting real-interval core term
        if t == "interval" and ("confidence" in low or "proportion" in low):
            normed.add("confidence_interval")
            continue
        normed.add(_STEM_NORMALIZE.get(t, t))
    # Bridge concept hierarchy identifiers into core terms so textbook <-> VCAA paraphrases align
    for c_tag in extract_concept_hierarchy(text):
        normed.add(c_tag.replace(":", "_"))
    return frozenset(normed)


def extract_polarity_flags(text: str) -> frozenset[str]:
    """Fast deterministic polarity & mathematical task flags to eliminate confounder collisions."""
    low = _strip_array_colspecs((text or "").lower())
    flags: set[str] = set()
    if re.search(r"e\^\{?\s*-|exp\(\s*-|negative\s+exponential|exponential\s+decay", low):
        flags.add("exp_neg")
    if re.search(r"e\^\{?\s*[2-9]|exp\(\s*[2-9]", low):
        flags.add("exp_pos_scaled")
    if re.search(r"\\int|definite\s+integral|antideriv", low):
        flags.add("has_integral")
    if re.search(r"\\frac\{d\}|f'\(|differentiat|derivative|tangent|stationary|secant\s+slope|average\s+rate", low):
        flags.add("has_derivative")
    has_prob_cue = bool(re.search(r"probab|\\pr\b|\bpr\s*\(|\\mathrm\{bi\}|binomial|random|sample\s+space", low))
    if has_prob_cue and (
        re.search(r"given\s+that|conditional\s+prob|\\mid\b", low)
        or re.search(r"(?:\\pr|\bpr|\bp)\s*\([^()]*?\|[^()]*?\)", low)
    ):
        flags.add("cond_prob")
    elif re.search(r"\\mathrm\{bi\}|binomial|\\binom|\bprobability\b|\\pr\b|\bpr\s*\(", low):
        flags.add("uncond_prob")
    if re.search(r"\\begin\{cases\}|piecewise|hybrid\s+function|branch\s+function", low):
        flags.add("piecewise")
    if re.search(r"transition\s+matrix|steady\s+state|markov", low):
        flags.add("transition_matrix")
    if re.search(r"euler|step\s+size\s*h", low):
        flags.add("ode_euler")
    elif re.search(r"dy/dx|\\frac\{dy\}\{dx\}|differential\s+equation|separable", low):
        flags.add("ode_analytic")
    if re.search(r"reducing\s+balance|annuity|perpetuity|compound\s+interest|amortis", low) or (
        re.search(r"v_\{?n\+1\}?|u_\{?n\+1\}?", low) and not re.search(r"transition\s+matrix|markov", low)
    ):
        flags.add("recurrence_loan")
    if re.search(r"\\ln|\\log|logarithm", low):
        flags.add("has_logarithm")
    if re.search(r"cis|arg\(|argand|\\overline|\\bar\{z\}|1\s*\+\s*i\b|\bcomplex\b", low):
        flags.add("has_complex")
    if re.search(r"gst|tax|discount|unit\s+price", low):
        flags.add("consumer_gst")
    return frozenset(flags)


_TASK_FACET_PATTERNS: tuple[tuple[str, str], ...] = (
    ("task:integrate", r"\\int\b|antideriv|antidifferent|integrat|area\s+(?:between|under|enclosed|bounded)|trapezoid|sloping\s+upper\s+edges"),
    ("task:differentiate", r"\\frac\{d[a-z]?\}\{d[a-z]\}|f'\(|differentiat|derivative|rate\s+of\s+change|gradient\s+of|secant\s+slope"),
    ("task:stationary_turning", r"stationary|turning\s+point|local\s+(?:max|min)|point\s+of\s+inflection|maximum\s+value|minimum\s+value"),
    ("task:tangent_normal", r"\btangent\b|\bnormal\s+to\b|equation\s+of\s+the\s+(?:tangent|normal)"),
    ("task:cond_prob", r"conditional\s+prob|(?:\\pr|\bpr|\bp)\s*\([^()]*?(?:\\mid|\|)[^()]*?\)|given\s+that"),
    ("task:domain_range", r"maximal\s+domain|implied\s+domain|\bdomain\b|\brange\b|:\s*(?:d|\[|\(|\\mathbb\{r\}|r)\s*\\to\s*(?:\\mathbb\{r\}|r\b)"),
    ("task:inverse_func", r"inverse\s+function|f\^\{\s*-1\s*\}|\^\{-1\}\s*\(|f\^-1"),
    ("task:piecewise_hybrid", r"\\begin\{cases\}|piecewise|hybrid\s+function|branch\s+function"),
    ("task:ode_solve", r"differential\s+equation|separable|dy/dx|\\frac\{dy\}\{dx\}|euler'?s\s+method|slope\s+field|\bdy\b[\s\S]{0,25}\bdx\b"),
    ("task:complex_argand_polar", r"argand|\bcis\b|\\operatorname\{cis\}|modulus|\\arg\b|\barg\(|polar\s+form|conjugate|\\overline\{z|roots\s+of\s+unity|\\mathbb\{c\}"),
    ("task:markov_transition", r"transition\s+matrix|markov|steady\s+state|long[-\s](?:term|run)"),
    ("task:vectors", r"\\vec|\\underset\{\\sim\}|vector|scalar\s+resolute|vector\s+resolute|dot\s+product|unit\s+vector"),
    ("task:kinematics", r"velocity|acceleration|displacement|particle\s+moves|kinematic"),
    ("task:binomial_dist", r"binomial|\\mathrm\{bi\}\s*\(|\bbi\s*\(\s*\d|bernoulli"),
    ("task:normal_dist", r"normal(?:ly)?\s+distribut|standard\s+normal|z[-\s]score|\\mathrm\{n\}\s*\([^,]+,"),
    ("task:ci_proportion", r"confidence\s+interval|interval\s+estimate.*proportion|sample\s+proportion.*(?:confidence|margin|1\.96)"),
    ("task:continuous_pdf", r"probability\s+density\s+function|continuous\s+random\s+variable"),
    ("task:trapezoidal_rule", r"trapezoid|trapezium|strips?\s+with\s+sloping|sloping\s+upper\s+edges"),
    ("task:logarithm_exp", r"\\ln\b|\\log|logarithm|e\^\{|exponential"),
    ("task:trig", r"\\sin|\\cos|\\tan|trigonometric|period|amplitude"),
    ("task:recurrence_finance", r"reducing\s+balance|annuity|perpetuity|compound\s+interest|amortis"),
    ("task:newton_algorithm", r"newton'?s\s+method|newton\s+iterate|newton'?s?\s+root|pseudocode"),
)
_TASK_FACET_RES = tuple((name, re.compile(pat, re.I)) for name, pat in _TASK_FACET_PATTERNS)


def extract_math_task_facets(text: str) -> frozenset[str]:
    """Deterministic mathematical solve-target / task facets used by the Stage-2 relevance reranker."""
    low = _strip_array_colspecs((text or "").lower())
    if not low:
        return frozenset()
    facets = {name for name, rx in _TASK_FACET_RES if rx.search(low)}
    # Require an explicit probability cue for `task:cond_prob` so `"Given that f(1)=4"` never misfires!
    if "task:cond_prob" in facets and not re.search(
        r"\\pr\b|\bpr\s*\(|\bprobab|\bevent\b|sample\s+space|binomial|random", low
    ):
        facets.discard("task:cond_prob")
    # Disambiguate statistical confidence intervals from function domain/range
    if "task:ci_proportion" in facets and not re.search(r"maximal\s+domain|domain\s+of", low):
        facets.discard("task:domain_range")
    return frozenset(facets)


def _select_substantive_latex_blocks(text: str, *, max_blocks: int = 8) -> list[str]:
    """Prioritize operator-bearing mathematical formulas over single-symbol `\\(x\\)` wrappers."""
    raw_blocks = [b for b in extract_latex_blocks(text) if 3 <= len(b) <= 650]
    if not raw_blocks:
        return []
    op_re = re.compile(
        r"\\(?:int|frac|dfrac|begin|log|ln|sin|cos|tan|sqrt|Pr|mid|overline|operatorname|to|rightarrow|sim|sum|lim|vec|underset)\b"
        r"|[=<>^+\-*/|]"
    )
    substantive = [b for b in raw_blocks if op_re.search(b) and len(b) >= 6]
    chosen = substantive[:max_blocks]
    if len(chosen) < max_blocks:
        for b in raw_blocks:
            if b not in chosen:
                chosen.append(b)
                if len(chosen) >= max_blocks:
                    break
    return chosen


@functools.lru_cache(maxsize=16384)
def _cached_single_block_ir_tags(blk: str) -> frozenset[str]:
    from mie.math_semantic.ir import extract_subexpression_skeletons
    from mie.math_semantic.parser import parse_to_canonical_ir

    try:
        ir = parse_to_canonical_ir(blk, provenance="retrieval_feature")
    except Exception:
        return frozenset()
    if not ir.parse_ok:
        return frozenset()
    b_tags: set[str] = {
        f"ir_kind:{ir.kind.value}",
        f"ir_type:{ir.value_type.value}",
    }
    if ir.structural_hash:
        b_tags.add(f"ir_hash:{ir.structural_hash[:12]}")
    for sub_h in extract_subexpression_skeletons(ir.ast_root, max_hashes=8):
        b_tags.add(f"sub_skel:{sub_h}")
    for op in ir.operator_signature[:8]:
        b_tags.add(f"ir_op:{op}")
    for asm in ir.assumptions:
        if asm not in ("unconstrained", "unknown"):
            b_tags.add(f"ir_dom:{asm}")
    for c in ir.constraints[:6]:
        b_tags.add(f"ir_ckind:{c.kind.value}")
    if ir.domain_str or ir.domain_constraints:
        b_tags.add("ir_dom:restricted")
    return frozenset(b_tags)


def extract_typed_math_ir_tokens(text: str, *, max_blocks: int = 8) -> set[str]:
    """Extract typed CanonicalMathIR object kinds, value types, operators, sub-skeletons, and constraint tags."""
    tags: set[str] = set()
    for blk in _select_substantive_latex_blocks(text, max_blocks=max_blocks):
        tags.update(_cached_single_block_ir_tags(blk))
    return tags


def extract_math_structural_tokens(
    text: str,
    *,
    use_sympy: bool = False,
    use_ir: bool = True,
) -> set[str]:
    """Extract normalized mathematical formula signatures, Concept/Intent nodes, Typed-MathIR & Sub-AST skeletons."""
    tags: set[str] = set()
    low = (text or "").lower()
    pflags = extract_polarity_flags(text)
    concepts = extract_concept_hierarchy(text)
    op_intents = extract_operation_intents(text)

    tags.update(concepts)
    tags.update(op_intents)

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
    if "recurrence_loan" in pflags or re.search(r"[vu]_\{?\s*n\s*\+\s*1\s*\}?", low):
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
    if re.search(r"\\vec|dot\s+product|scalar\s+resolute|\\underset\{\\sim\}", low):
        tags.add("ast:vector")

    if use_ir:
        tags.update(extract_typed_math_ir_tokens(text))

    blocks = _select_substantive_latex_blocks(text, max_blocks=6)
    if use_sympy:
        for blk in blocks:
            try:
                parsed = parse_math_expression(blk)
                if parsed.parse_ok:
                    for op in parsed.operator_signature:
                        tags.add(f"sym:{op}")
            except Exception:
                continue

    for blk in blocks[:4]:
        norm = re.sub(r"\d+(?:\.\d+)?", "N", blk)
        norm = re.sub(r"\b[a-zA-Z]\b", "V", norm)
        compact = re.sub(r"\s+", "", norm)
        if 3 <= len(compact) <= 64:
            for i in range(0, len(compact) - 3 + 1):
                tags.add(f"m3:{compact[i : i + 3]}")
    return tags


def _semantic_verbal_tokens(
    pflags: frozenset[str],
    concepts: frozenset[str] = frozenset(),
    op_intents: frozenset[str] = frozenset(),
    *,
    broad: bool = True,
) -> list[str]:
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
    for c_tag in sorted(concepts):
        sem_tokens.append(c_tag.replace(":", "_"))
    for op_tag in sorted(op_intents):
        sem_tokens.append(op_tag.replace(":", "_"))
    return sem_tokens


def build_fts_query(query_text: str, *, include_semantic_bridges: bool = True) -> str:
    """Build a safe SQLite FTS5 query incorporating core terms, stem normalization & concept bridge tokens."""
    low = (query_text or "").lower()
    tokens = re.findall(r"[a-z0-9]+", low)
    kept: list[str] = []
    for t in tokens:
        if len(t) < 2 or t in _STOPWORDS or t in _TEX_ARTIFACT_TOKENS:
            continue
        if t == "interval" and ("confidence" in low or "proportion" in low):
            continue
        kept.append(t)
        norm_t = _STEM_NORMALIZE.get(t)
        if norm_t and norm_t not in kept:
            kept.append(norm_t)
    kept = kept[:14]
    if include_semantic_bridges:
        pflags = extract_polarity_flags(query_text)
        concepts = extract_concept_hierarchy(query_text)
        op_intents = extract_operation_intents(query_text)
        kept.extend(_semantic_verbal_tokens(pflags, concepts, op_intents, broad=True))
    if not kept:
        return ""
    expanded: list[str] = []
    for tok in kept:
        expanded.append(f'"{tok}"')
        for syn in VCE_MATH_SYNONYMS.get(tok, [])[:2]:
            expanded.append(f'"{syn}"')
    return " OR ".join(dict.fromkeys(expanded))


def question_search_document(q: CanonicalQuestion) -> str:
    """Serialize question text paired with semantic IR flags, concept hierarchy, operation intents & KG strategies."""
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
    concepts = extract_concept_hierarchy(base)
    op_intents = extract_operation_intents(base)
    sem_tokens = _semantic_verbal_tokens(pflags, concepts, op_intents, broad=True)
    kg_matches = _KG.match_solution_strategies(base, subject=q.subject, top_k=2)
    kg_tokens = [st.node_id.replace(".", "_") for st, _ in kg_matches]
    if sem_tokens or kg_tokens:
        return base + " " + " ".join(dict.fromkeys(sem_tokens + kg_tokens))
    return base

"""TITAN rule vocabulary v1: mathematical objects, task verbs and cognitive cues.

The same patterns run over official curriculum wording and over question text,
which is what joins questions to curriculum nodes. They are heuristics: every
label produced from them carries method=RULES_VERSION and is never presented
as human-verified.
"""

import re

RULES_VERSION = "titan-rules-v10"

# Mathematical objects. Order is irrelevant; a text can carry several.
OBJECTS = {
    "polynomial": r"polynomial|cubic(?!\s+(?:metres|centimetres|millimetres|units|cm|m)\b)|quartic|quadratic|parabola|x\^\{?[2-4]\}?|\)\^\{?[2-4]\}?(?![0-9])|degree [2-4n]",
    "power_function": r"power function|x\^\{?-|\\sqrt(?!\{\d+\})|x\^\{?\\frac|\\frac\{-?\d*\}\{\(?x\s*[-+)}]|hyperbola|truncus",
    "exponential": r"exponential|e\^\{|\\mathrm\{e\}\^|\be\^|\\exp",
    "logarithmic": r"logarithm|\\log|log_?e|\bln\b",
    "circular": r"circular function|\\sin|\\cos|\\tan|\bsin\b|\bcos\b|\btan\b|period|amplitude",
    "piecewise": r"piecewise|hybrid|\\begin\{cases\}",
    "composite": r"composite|composition|(?<!\^\{)(?<!\^)\\circ\b|f\(g\(|g\(f\(",
    "inverse_function": r"inverse function|inverse relation|(?<!s\})(?<!s)(?<!min\})(?<!h\})\^\{-1\}|\\text\{-1\}|f\^-1",
    "transformation": r"transformation|dilat|reflect|translat|\bmaps?\b.*onto",
    "derivative": r"derivative|differentiat|\\frac\{d|f'|f\^\{\\prime|gradient|rate of change|tangent|stationary|inflection",
    "antiderivative_integral": r"anti-?derivative|anti-?differentiat|integra|\\int|area (under|between|of the region|bounded|of the shaded|enclosed|defined by)|length of the curve|arc length|volume of the solid|solid of revolution|trapezium rule|trapezoidal|distance travelled",
    "optimisation": r"maximum|minimum|maximi[sz]e|minimi[sz]e|optimi[sz]",
    "equation_solving": r"\bsolve\b|solution|simultaneous|literal equation|newton'?s method",
    "discrete_rv": r"discrete random variable|probability (mass )?function|\\Pr\(X *=|Pr\(X *=|probability distribution table",
    "binomial": r"binomial|bernoulli|\\mathrm\{Bi\}|\bBi\(",
    "continuous_rv": r"probability density|density function|continuous random variable",
    "normal_distribution": r"normal(ly)? distribut|(?-i:(?<![A-Za-z\\])N\s*\(\s*-?[0-9a-z\\])|standard normal|\\mathrm\{N\}\s*\\?\(|normal random|normal approximation",
    "sample_proportion": r"sample proportion|\\hat\{p\}|\\hat\{P\}|confidence interval|population proportion",
    "conditional_probability": r"conditional|given that|\\mid|Pr\s*\([^)]*\|",
    "expectation_variance": r"\bmean\b|expected value|\\mathrm\{E\}\(|E\(X\)|variance|standard deviation|\\operatorname\{Var\}|Var\(",
    "set_logic_algebra": r"exponent law|logarithm law|index law|simplif",
    "average_value": r"average value|average rate",
    "vectors": r"vector|\\underset\{\\sim\}|\\tilde|\\mathbf\{[ijk]\}|scalar product|dot product",
    "complex_numbers": r"complex number|argand|\\operatorname\{Arg\}|\\mathrm\{cis\}|\bcis\b|z\^\{?n|\\bar\{z\}|polar form|(?<![A-Za-z])z_\{?[n0-9]\}?|a\s*\+\s*b\s*i\b|\\in\s*C\b|f\(z\)",
    "differential_equation": r"differential equation|euler'?s method|slope field",
    "kinematics": r"velocity|acceleration|displacement|particle|\bforces?\b|newtons?\b|tension|friction|inclined (?:plane|at)|resistance|braking|equilibrium|\bkg\b",
    "proof_logic": r"\bprove\b|proof|contrapositive|counter-?example|induction|there exists",
    "matrices": r"matri(x|ces)|\\begin\{(b|p)matrix\}|transition",
    "recurrence_finance": r"recurrence|depreciat|\binterest\b|annuit|loan|perpetuit|amorti",
    "networks_graphs": r"network|spanning tree|eulerian|hamiltonian|critical path|\bedges?\b.{0,80}\bvert(ex|ices)\b|\bvert(ex|ices)\b.{0,80}\bedges?\b",
    "data_statistics": r"scatterplot|regression|correlation|boxplot|histogram|time series|median|interquartile|residual",
}

TASKS = {
    "find_determine": r"^\s*(find|determine|calculate|evaluate|compute)\b",
    "show_that": r"\bshow that\b|\bverify\b",
    "hence": r"^\s*hence\b|\bhence\b",
    "sketch_draw": r"^\s*(sketch|draw|label|shade|plot)\b|on the axes",
    "solve": r"^\s*solve\b",
    "state_write": r"^\s*(state|write down|write|give|list|express)\b",
    "explain_justify": r"\b(explain|justify|give a reason|interpret|comment|describe)\b",
    "prove": r"\bprove\b",
    "differentiate": r"\bdifferentiate\b",
    "integrate": r"\bintegrate\b|\banti-?differentiat",
    "optimise": r"\b(maximi[sz]e|minimi[sz]e|maximum|minimum)\b",
    "model_context": r"\bmodel(s|led)?\b",
    "compare": r"\bcompare\b",
    "choose_option": r"^\s*$",  # filled for MC by question_type, not by text
}

CUES = {
    "exact_answer": r"exact (value|form|answer)|in the form",
    "approximate_answer": r"correct to (one|two|three|four|\d)|decimal place|nearest",
    "parameter": r"(values? of|for which|in terms of) (?:\\\(\s*)?(?![xytgeiz]\b)[a-z](?:_\{?\w\}?)?\b|where (?:\\\(\s*)?[a-z](?:\s*\\\))? (is (a|an) |>|<|\\in)|(?:\\\(\s*)?(?![xytgeiz]\b)[a-z]\s*\\in\s*(R|Z|N)\b|\b(constant|parameter)s?\b|real constants?|\bLet \\\(\\Pr \([^)]*\)=[a-z]\\\)|[A-Z]\((?![xt]\))[a-z]\)",
    "domain_condition": r"domain|interval|\\in|for x *(>|<|\\geq|\\leq)|\[0,|\(0,",
    "context": r"\b(metres|cm|km|kg|mL|millilitres|grams?|newtons?|customers|visitors|per (?:day|week|hour)|games?|players?|spinners?|quiz|bag|cards?|dice|die|coins?|litres|minutes|hours|seconds|dollars|\$|cost|profit|population|temperature|height|water|tank|company|people|students|factory|machine|bus|train|tree|river|bridge)\b",
    "graph_reference": r"graph|shown (below|above)|diagram|the figure|sketch|axes|shaded",
    "table_reference": r"table|\\begin\{(array|tabular)\}",
    "multiple_representations": r"graph.*(rule|equation)|(rule|equation).*graph",
    "explicit_dependency": r"\bhence\b|your answer to|part ?\(?[a-h]\)?(\.[ivx]+)?|previous part|from (part|question)|found in|using (your|the) (answer|result)",
}

_compiled = {}


def _rx(group, key):
    k = (group, key)
    if k not in _compiled:
        src = {"o": OBJECTS, "t": TASKS, "c": CUES}[group][key]
        _compiled[k] = re.compile(src, re.I | re.M)
    return _compiled[k]


def objects(text):
    return sorted(k for k in OBJECTS if _rx("o", k).search(text or ""))


# Objects a stem sets up and its parts work on (functions, distributions, vectors ...). Operations
# (derivative, integral, solving, optimising ...) are taken from the part's own wording only.
ENTITY = {"polynomial", "power_function", "exponential", "logarithmic", "circular", "piecewise", "composite",
          "inverse_function", "discrete_rv", "binomial", "continuous_rv", "normal_distribution", "sample_proportion",
          "vectors", "complex_numbers", "differential_equation", "kinematics", "matrices", "recurrence_finance",
          "networks_graphs", "data_statistics"}


def part_objects(stem, parent, part):
    """Leaf-part objects (titan-rules-v3): own wording + parent part + entities set up by the stem."""
    return sorted(set(objects(part)) | set(objects(parent)) | (ENTITY & set(objects(stem))))


def tasks(text):
    return sorted(k for k in TASKS if k != "choose_option" and _rx("t", k).search(text or ""))


def cues(text):
    return sorted(k for k in CUES if _rx("c", k).search(text or ""))

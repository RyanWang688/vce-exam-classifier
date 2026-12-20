"""Pairwise part-dependency model (titan-dep-lr-v1). Stdlib only.

For each ordered pair (earlier leaf i, later leaf j) of one question, compute interpretable features from
the wording and score P(j needs a result, object or definition from i) with logistic regression.
An edge is predicted when P >= THRESHOLD. Each edge keeps its probability as a confidence.
"""

import math
import re

CUE_HENCE = re.compile(r"\bhence\b|\bthus\b|\btherefore\b", re.I)
CUE_ANSWER = re.compile(r"your answer|the answer (?:to|from|in)|the result|found in|obtained in|from part|in part|previous part|"
                        r"part\s*\(?[a-h](?:\.?[ivx]+)?\)?|above|earlier|this result|these results|that value", re.I)
RESET = re.compile(r"^\s*(?:now\s+(?:consider|let|suppose)|another|a (?:different|second|new)|suppose (?:instead|now)|"
                   r"in (?:a|another) (?:new|different)|for (?:a|another) different)", re.I)
DEMONSTR = re.compile(r"\b(?:this|these|that|those)\s+(?:value|values|point|points|line|tangent|curve|region|area|equation|"
                      r"function|probability|solution|solutions|interval|rate|time|distance|result|graph|answer|normal|model)\b|"
                      r"\bthe (?:tangent|normal|line|region|point|area)\b", re.I)
SHOW = re.compile(r"\bshow that\b|\bverify that\b|\bprove that\b|\bshow\b", re.I)
DERIV = re.compile(r"deriv|f'\(|\\prime|differentiat|\\frac\{d|rate of change|gradient function", re.I)
USES_DERIV = re.compile(r"stationary|turning point|maximum|minimum|gradient|tangent|normal|increasing|decreasing|inflection|rate", re.I)
ANTI = re.compile(r"antiderivative|anti-derivative|integra|\\int", re.I)
USES_ANTI = re.compile(r"area|average value|\\int|evaluate|definite|exact value", re.I)
FIND_SYM = re.compile(r"(?:find|determine|state|calculate|show that|evaluate|write down|give)\s+(?:the\s+)?(?:exact\s+)?(?:possible\s+)?"
                      r"(?:value|values|coordinates|rule|equation|probability|expression)?\s*(?:of|for)?\s*(?:\\\(|\$)?\s*\\?([A-Za-z])\b", re.I)
DEFINE = re.compile(r"(?:let|define|consider|suppose)\s+(?:\\\(|\$)?\s*\\?([A-Za-z])", re.I)
MATH = re.compile(r"\\\((.*?)\\\)|\$(.*?)\$", re.S)
STOPSYM = set("xyteidr")
FEATURES = ["bias", "adjacent", "inv_gap", "same_parent", "label_ref", "hence", "answer_cue", "hence_adj", "reset_j",
            "demonstrative_j", "show_i", "deriv_pair", "anti_pair", "find_sym_used", "defined_sym_used",
            "new_shared_syms", "early_i", "j_marks", "j_has_new_given", "setup_i", "segment_owner", "term_overlap",
            "hence_overlap", "sketch_read", "shared_condition", "j_setup"]


IMPERATIVE = re.compile(r"^\s*(?:\(?[a-z]{1,3}\)\s*)?(?:find|show|sketch|state|write|determine|calculate|explain|hence|what|how|"
                        r"give|evaluate|solve|express|complete|label|draw|use|using|verify|on the|for what|for which|"
                        r"if|is|are|does|why|describe|deduce|justify|prove|mark|identify|list|by|without|assuming|"
                        r"with|in terms|correct|the derivative|the graph of)\b", re.I)
SKETCH = re.compile(r"\bsketch|\bdraw\b|on the axes", re.I)
READ = re.compile(r"values? of \\?\(?\s*x|for which|inequalit|how many|number of (?:solutions|times)|range|\\ge|\\le|>|<", re.I)
STOPW = set("find show that this with from which where their there these those have been given answer correct decimal places "
            "value values each other than into such the and for are what when part parts using exact form write state "
            "determine calculate places nearest whole hence otherwise function graph point below above shown".split())
COND = re.compile(r"(?:if|for|when|given that|assuming)\s+(?:\\\(|\$)?\s*([A-Za-z])\s*=\s*(-?[\d.]+)", re.I)


def is_setup(t):
    t = norm(t).strip()
    if len(t) < 60:
        return False
    sentences = [x for x in re.split(r"(?<=[.?])\s+", t) if x.strip()]
    return not IMPERATIVE.search(t) or (len(sentences) >= 2 and not IMPERATIVE.search(sentences[0]))


def terms(t, stem_terms):
    words = {w for w in re.findall(r"[a-z]{4,}", re.sub(r"\\\(.*?\\\)", " ", norm(t)).lower())} - STOPW
    return words - stem_terms


def norm(t):
    return (t or "").replace("\n", " ")


def math_symbols(text):
    """Single-letter symbols and function names appearing inside math delimiters."""
    syms = set()
    for a, b in MATH.findall(text or ""):
        seg = a or b
        seg = re.sub(r"\\(?:frac|sqrt|left|right|mathrm|text|displaystyle|times|cdot|log|ln|sin|cos|tan|pi|infty|int|lim|sum|"
                     r"in|le|ge|leq|geq|neq|mathbb|operatorname|begin|end|quad|dfrac|tfrac|prime|circ|to|ldots|dots|approx)\b", " ", seg)
        for m in re.finditer(r"(?<![A-Za-z\\])([A-Za-z])(?![A-Za-z])", seg):
            syms.add(m.group(1))
    return syms


def given_values(text):
    """Symbols assigned a value in this text (e.g. 'k = 3', 'Let a = 2')."""
    return {m.group(1) for m in re.finditer(r"(?<![A-Za-z\\])([A-Za-z])\s*=\s*-?\s*[\d\\]", text or "")}


def pair_features(stem, parts, i, j):
    """parts: list of (label, marks, text) leaves in order; i < j indices."""
    li, _, ti = parts[i]
    lj, mj, tj = parts[j]
    ti, tj, st = norm(ti), norm(tj), norm(stem)
    gap = j - i - 1
    stem_syms = math_symbols(st)
    si, sj = math_symbols(ti), math_symbols(tj)
    found = {m.group(1) for m in FIND_SYM.finditer(ti)} - STOPSYM
    defined = {m.group(1) for m in DEFINE.finditer(ti)} - STOPSYM
    new_i = si - stem_syms - STOPSYM
    gv_j = given_values(tj)
    label_core = li.replace(".", "")
    ref = bool(re.search(r"part\s*\(?%s\)?\b|\(%s\)|question\s*\d+\s*\(?%s\)?" % (re.escape(li), re.escape(li), re.escape(label_core)), tj, re.I))
    f = {
        "bias": 1.0,
        "adjacent": 1.0 if gap == 0 else 0.0,
        "inv_gap": 1.0 / (1 + gap),
        "same_parent": 1.0 if "." in li and "." in lj and li.split(".")[0] == lj.split(".")[0] else 0.0,
        "label_ref": 1.0 if ref else 0.0,
        "hence": 1.0 if CUE_HENCE.search(tj) else 0.0,
        "answer_cue": 1.0 if CUE_ANSWER.search(tj) else 0.0,
        "hence_adj": 1.0 if CUE_HENCE.search(tj) and gap == 0 else 0.0,
        "reset_j": 1.0 if RESET.search(tj) else 0.0,
        "demonstrative_j": 1.0 if DEMONSTR.search(tj) else 0.0,
        "show_i": 1.0 if SHOW.search(ti) else 0.0,
        "deriv_pair": 1.0 if DERIV.search(ti) and USES_DERIV.search(tj) else 0.0,
        "anti_pair": 1.0 if ANTI.search(ti) and USES_ANTI.search(tj) else 0.0,
        "find_sym_used": 1.0 if (found & sj) - gv_j else 0.0,
        "defined_sym_used": 1.0 if ((defined | new_i) & sj) - gv_j - stem_syms else 0.0,
        "new_shared_syms": min(3, len((si & sj) - stem_syms - STOPSYM)) / 3.0,
        "early_i": 1.0 if i == 0 else 0.0,
        "j_marks": min(4, mj or 1) / 4.0,
        "j_has_new_given": 1.0 if gv_j - stem_syms else 0.0,
    }
    stem_terms = {w for w in re.findall(r"[a-z]{4,}", st.lower())}
    wi, wj = terms(ti, stem_terms), terms(tj, stem_terms)
    ov = len(wi & wj) / len(wi | wj) if wi | wj else 0.0
    setups = [k for k in range(j) if is_setup(parts[k][2])]
    f["setup_i"] = 1.0 if is_setup(ti) else 0.0
    f["segment_owner"] = 1.0 if setups and setups[-1] == i else 0.0
    f["term_overlap"] = min(1.0, ov * 3)
    f["hence_overlap"] = f["hence"] * f["term_overlap"]
    f["sketch_read"] = 1.0 if SKETCH.search(ti) and READ.search(tj) else 0.0
    ci, cj = set(COND.findall(ti)), set(COND.findall(tj))
    f["shared_condition"] = 1.0 if ci & cj else 0.0
    f["j_setup"] = 1.0 if is_setup(tj) else 0.0
    return [f[k] for k in FEATURES]


def candidates(stem, parts):
    return [(i, j) for j in range(len(parts)) for i in range(j)]


def sigmoid(z):
    return 1 / (1 + math.exp(-max(-30, min(30, z))))


def train(X, y, l2=0.5, epochs=600, lr=0.3, pos_weight=1.0):
    w = [0.0] * len(X[0])
    n = len(X)
    for _ in range(epochs):
        g = [0.0] * len(w)
        for x, t in zip(X, y):
            p = sigmoid(sum(a * b for a, b in zip(w, x)))
            c = (p - t) * (pos_weight if t else 1.0)
            for k in range(len(w)):
                g[k] += c * x[k]
        for k in range(len(w)):
            w[k] -= lr * (g[k] / n + (l2 * w[k] / n if k else 0.0))
    return w


def predict(w, stem, parts, threshold):
    out = []
    for i, j in candidates(stem, parts):
        p = sigmoid(sum(a * b for a, b in zip(w, pair_features(stem, parts, i, j))))
        if p >= threshold:
            out.append((parts[i][0], parts[j][0], round(p, 3)))
    return out

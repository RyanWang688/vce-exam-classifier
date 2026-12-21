"""Derive text-free question structure records from authorised Dev parses.

Inputs (local, passed as arguments):
  --catalog  TITAN catalog JSON obtained through the CC1 gate (project("TITAN").catalog())
  --bank     a parse bank directory (<sha12>.bank.json), e.g. apex3-dev
Only papers whose full SHA-256 is in the catalog are read. Question text is
read in memory to compute features and is never written out.

usage: python -I -B titan_ki/build/corpus.py --catalog cc1-titan-catalog.json --bank <dir>
"""

import argparse
import glob
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import sha256_file, write_json  # noqa: E402
import vocab  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from service import SIG_VERSION, signature  # noqa: E402

CC1 = "cc1-d7190edc0269-40731c7fc171"
COMMERCIAL = {"mav", "neap", "tssm", "heffernan", "kilbaha", "insight", "engage", "tsfx", "iartv", "qat",
              "exampro", "twm", "triumph", "elite", "cse", "aea", "legac"}
SCHOOL = {"fhs", "girton", "puffy"}
HINT = {"Mathematical Methods": "MM", "methods": "MM", "Specialist Mathematics": "SM", "spec": "SM",
        "General Mathematics": "GM", "Further Mathematics": "GM-legacy-further", "Foundation Mathematics": "FM"}
BANK_SUBJ = {"Mathematical Methods": "MM", "Specialist Mathematics": "SM", "General Mathematics": "GM",
             "Foundation Mathematics": "FM"}
TOPIC_AOS = {
    "MM": [("Functions, relations and graphs", 1), ("Algebra, number and structure", 2), ("Calculus", 3),
           ("Probability", 4), ("Statistics", 4), ("Data analysis", 4)],
    "SM": [("Logic and proof", 1), ("Proof and number", 1), ("Graph theory", 1), ("Functions, relations", 2),
           ("Trigonometry", 2), ("Complex numbers", 3), ("Algebra, number", 3), ("Differential calculus", 4),
           ("Differential equations", 4), ("Kinematics", 4), ("Vector", 5), ("Distribution", 6),
           ("Confidence intervals", 6), ("Hypothesis", 6)],
    "GM": [("Investigating", 1), ("data", 1), ("Annuities", 2), ("Compound", 2), ("Depreciation", 2),
           ("Reducing", 2), ("Matrices", 2), ("Transition", 2), ("Graphs and networks", 2), ("problems", 2),
           ("Trees", 2), ("Scheduling", 2)],
}
def subject_of(paper, cat):
    b = BANK_SUBJ.get(paper.get("subject"))
    h = HINT.get(cat["subject_hint"])
    if h and b and h.startswith(b):
        return h, "catalog+classifier"
    if h:
        return h, "catalog"
    if b:
        return b, "classifier"
    return None, "unresolved"


def stratum(pub):
    if pub == "vcaa":
        return "vcaa_official"
    if pub in COMMERCIAL:
        return "commercial_trial"
    if pub in SCHOOL:
        return "school_or_teacher"
    return "unknown"


def era(year):
    if year is None:
        return "unknown"
    return "sd2023" if year >= 2023 else "sd2016" if year >= 2016 else "pre2016"


def aos_of(subject, topic):
    for key, n in TOPIC_AOS.get((subject or "")[:2], []):
        if topic and key.lower() in topic.lower():
            return f"VCE.{subject[:2]}.U34.AOS{n}"
    return None


SYM = r"([a-zA-Z])(?:_\{?([A-Za-z0-9]+)\}?)?"
DEF_RX = re.compile(r"\b(?:let|suppose|consider|define|defined)\s+(?:the\s+\w+\s+)?\\?\(?\s*" + SYM + r"\s*(?:\\\)|\\left|\(|:|=|\s+be\b|\s+is\b)", re.I)
FUNC_DEF_RX = re.compile(r"(?<![A-Za-z\\])" + SYM + r"\s*(?:\\left)?\(\s*([a-z])\s*(?:\\right)?\)\s*=")
OPENER_RX = re.compile(r"^\s*(?!(?:find|show|hence|state|determine|calculate|evaluate|sketch|explain|write|give|solve|use|using|verify|prove|express|what|how|which|is|does|can|label|draw|complete)\b)[A-Z\\(]", re.I)
# Task chains (v4): an earlier part whose result a later part needs although neither names the other.
# (earlier-part pattern, later-part pattern); applied only to the nearest earlier part that matches.
TASK_CHAINS = [
    (r"anti-?derivative|antidifferentiat|integral of|\\int", r"average value|area (?:of|between|bounded|enclosed)|\\int_|definite integral|exact value of the integral"),
    (r"second derivative|f''|f\^\{\\prime\s*\\prime\}|\\frac\{d\^\{?2", r"inflection|concav"),
    (r"(?:find|show|determine|write down)[^.?]{0,40}(?:(?<!second )\bderivative\b|f'\s*\(|f\^\{\\prime\}|\\frac\{d[a-z]?\}\{d|gradient function)",
     r"stationary|turning point|tangent|normal to|maximum|minimum|increasing|decreasing|rate of change at"),
    (r"show that", r"limiting|terminal velocity|long[- ]term|in the long run|as \\?\(?\s*t\s*\\to"),
    (r".", r"\bincreases? by\b|\bdecreases? by\b|than (?:in|that found in) (?:the )?previous|compared (?:with|to) (?:the|your) (?:previous|answer)"),
    (r"show that[^.?]{0,20}probability|probability[^.?]{0,60}\bis\s*\\?\(?\s*0?\.\d", r"at least (?:one|once)|exactly (?:one|two|three|four|five|\d+) of|in a (?:random )?sample of|(?:working )?week|consecutive"),
    (r"infinitely many solutions|no solutions?|unique solution", r"infinitely many solutions|no solutions?|unique solution"),
    (r"show that[^.]*?can be (?:written|expressed)|express[^.]*?in the form", r"\\bgraph\\b|sketch|asymptote|y\s*=\s*[a-z]\s*\(|\\bfind\\b"),
]
TASK_CHAINS = [(re.compile(a, re.I), re.compile(b, re.I)) for a, b in TASK_CHAINS]
FEATURE_WORDS = [r"stationary points?", r"turning points?", r"points? of inflection", r"asymptotes?", r"axial intercepts|axis intercepts|x-intercepts?",
                 r"tangent", r"maximal domain", r"\brange\b"]
# A 'show that' part that fixes the parameters of the stem's model provides them to every later leaf part.
PARAM1_SHOW_RX = re.compile(r"show that\s*\\?\(?\s*([a-z])\s*=\s*-?\s*\\?(?:frac|\d)", re.I)
SHOW_FORM_RX = re.compile(r"show that the [a-z ]{0,30}?(?:equation|form|rule)s? (?:of|for) \\?\(?\s*([A-Za-z])\s*\\?\)? (?:is|can)", re.I)


def _num_grams(text):
    w = re.findall(r"[a-z]+|\d+(?:\.\d+)?", re.sub(r"\\[a-z]+", " ", (text or "").lower()))
    return {" ".join(w[i:i + 3]) for i in range(len(w) - 2) if any(c.isdigit() for c in " ".join(w[i:i + 3]))
            and sum(len(x) > 3 and not x[0].isdigit() for x in w[i:i + 3]) >= 1}


PARAM_SHOW_RX = re.compile(r"show that[^.]*?(?:\b|\\\(|\()([a-z])\s*=\s*[^,]{1,40}?(?:,|\band\b)\s*\\?\(?\s*([a-z])\s*=", re.I)
SHOW_RX = re.compile(r"show that[^.]*?\\?\(?\s*(?:\\displaystyle\s*)?" + SYM + r"\s*=", re.I)
REF_RX = re.compile(r"(?:part|question)\s*\(?([a-h])\)?(?:\s*\(?\.?\s*([ivx]+)\)?)?|your answer (?:to|from|in) (?:part|question)|answer (?:to|from|in) (?:part|question)|previous part|from (?:the )?(?:previous|above)|found (?:above|in part)", re.I)
HENCE_RX = re.compile(r"(?:^|[.?]\s+)hence\b|^\s*\\?\(?\s*hence", re.I)
GARBAGE_RX = re.compile(r"\{\}\^\{[.,!]|\^\{[.,!|]|_\{[.,!|]|![\\'.^]|\\\.[A-Za-z]|\.\s*[|/]\s*\^|\(\.[A-Za-z0-9]['^]|\^\{[^{}]*[!|][^{}]*\}|[»«°©]")


# v4 additions: inline math that opens with punctuation, punctuation subscripts, math holding no symbol at all.
GARBAGE2_RX = re.compile(r"\\\(\s*[,;:.]|[_^]\{\s*[,;:]|\\\((?:\s|[-,;:.\]\[|'])+\\\)|,\s*\d\\\(|\\\(\s*d[a-z]\s*\\\)|\n\s*\d{1,2}\.\s*\n")  # bare 'dx' = lost integral; stray page/question number line


def part_text_usable(text):
    """Part-level readability (titan-rules-v4): False when OCR damage likely hides the mathematical condition."""
    t = (text or "").strip()
    if not t:
        return False
    hits = len(GARBAGE_RX.findall(t)) + len(GARBAGE2_RX.findall(t))
    if hits >= 2 or (hits and len(t) < 120) or hits / max(1.0, len(t) / 100.0) >= 0.5:
        return False
    # a fragment: starts mid-sentence and is too short to state a task
    if re.match(r"[a-z]", t) and len(t.split()) < 8 and "\\(" not in t:
        return False
    return True


GARBAGE3_RX = re.compile(r"\\\(\s*'|\|\|\s*-|![a-z]:|\\\(\s*(?:ii|jj)\s*\\\)")


def stem_damaged(stem):
    """titan-rules-v7: OCR damage in the stem hides the question's set-up even when the parts read cleanly."""
    t = (stem or "").strip()
    hits = len(GARBAGE_RX.findall(t)) + len(GARBAGE2_RX.findall(t)) + len(GARBAGE3_RX.findall(t))
    return hits >= 3 or (hits >= 2 and len(t) < 400)


def text_quality(text):
    """Share of garbled OCR fragments per 100 characters (0 = clean)."""
    t = text or ""
    return round(len(GARBAGE_RX.findall(t)) / max(1.0, len(t) / 100.0), 3)


def _uses(sym, sub, txt):
    pat = re.escape(sym) + (r"_\{?" + re.escape(sub) + r"\}?" if sub else r"(?![A-Za-z_])")
    return re.search(r"(?<![A-Za-z\\])" + pat, txt) is not None


def _parent_text(parts, label):
    if not label or "." not in label:
        return ""
    head = label.split(".")[0]
    return next((p.get("text") or "" for p in parts if p.get("label") == head), "")


SYM_TOKEN_RX = re.compile(r"(?<![A-Za-z\\])([A-Za-z])(?:_\{?([A-Za-z0-9]+)\}?)?(?![A-Za-z])|\\(theta|alpha|beta|sigma|mu|lambda|phi|omega)\b")
COMMON_LETTERS = set("xytiedXY")


def _math_syms(text):
    """Symbols written inside inline maths, minus generic variables (x, y, t) and constants (e, i, d of dx)."""
    out = set()
    for seg in re.findall(r"\\\((.*?)\\\)", text or "", re.S):
        for m in SYM_TOKEN_RX.finditer(seg):
            tok = m.group(3) or (m.group(1) + ("_" + m.group(2) if m.group(2) else ""))
            if tok not in COMMON_LETTERS:
                out.add(tok)
    return out


def dependency_graph(stem, parts):
    """Computable part dependency graph (titan-rules-v2). Nodes: 'stem' and part labels.

    Edge types: context (stem -> part), sub_context (letter part -> its roman sub-parts),
    explicit_reference, hence, provides_result (a 'show that X = ...' part to later
    parts using X), uses_definition (object defined in a part and used later).
    """
    labels = [p["label"] for p in parts]
    nodes = ["stem"] + labels
    edges = []
    defined = {}
    introduced = {}
    stem_syms = {(m.group(1), m.group(2)) for m in DEF_RX.finditer(stem or "")} | \
        {(m.group(1), m.group(2)) for m in FUNC_DEF_RX.finditer(stem or "")}
    opener = None
    opener_syms = set()
    for k, p in enumerate(parts):
        lab, txt = p["label"], p.get("text") or ""
        if stem and stem.strip():
            edges.append(["stem", lab, "context"])
        if "." in lab and lab.split(".")[0] in labels:
            edges.append([lab.split(".")[0], lab, "sub_context"])
        prev = labels[k - 1] if k else None
        refs = set()
        for m in REF_RX.finditer(txt):
            if m.group(1):
                target = m.group(1).lower() + ("." + m.group(2).lower() if m.group(2) else "")
                cand = [q for q in labels[:k] if q == target or q.startswith(target + ".")]
                refs.update(cand[-1:])
            elif prev:
                refs.add(prev)
        for r in sorted(refs):
            edges.append([r, lab, "explicit_reference"])
        if prev and HENCE_RX.search(txt) and not refs and prev != lab.split(".")[0]:
            edges.append([prev, lab, "hence"])
        for (sym, sub), (src, kind) in list(defined.items()):
            if src not in (lab, lab.split(".")[0]) and _uses(sym, sub, txt):
                edges.append([src, lab, kind])
        # Segment context (v3): a letter part that opens with new information (a declarative sentence
        # before its question) governs the following letter parts until the next such part.
        # v5: an opener is a top-level part that introduces information (a declarative header with sub-parts,
        # or a declarative sentence before its question); 'Let ...' parts are self-contained. A later part is
        # governed by the opener only if it uses a symbol the opener introduced (absent from the stem).
        top = "." not in lab
        has_children = any(x.startswith(lab + ".") for x in labels)
        header = has_children and "?" not in txt and not re.search(r"\b(?:find|show|sketch|state|determine|calculate|evaluate)\b", txt, re.I)
        opens = top and not re.match(r"\s*let\b", txt, re.I) and (header or (OPENER_RX.search(txt) and len(re.findall(r"[.?](?:\s|$)", txt)) >= 2))
        if top and opener and not opens and not refs and (_math_syms(txt) & opener_syms):
            edges.append([opener, lab, "segment_context"])
        if opens:
            opener = lab
            opener_syms = _math_syms(txt) - _math_syms(stem or "")
        # x and y defined inside a part ("Let y = x^2 cos x. Find dy/dx") are local to that part (v4).
        new = [(m.group(1), m.group(2)) for m in DEF_RX.finditer(txt) if m.group(1) not in "xyXY"]
        # f(k)=0 is an equation, not a definition: the argument must appear on the right-hand side,
        # and symbols already defined in the stem are not redefined by a part.
        new += [(m.group(1), m.group(2)) for m in FUNC_DEF_RX.finditer(txt)
                if (m.group(1), m.group(2)) not in new and m.group(1) not in "xyXY" and (m.group(1), m.group(2)) not in defined
                and (m.group(1), m.group(2)) not in stem_syms and re.search(r"\b" + re.escape(m.group(3)) + r"\b", txt[m.end():m.end() + 60])]
        new = [k for k in new if k not in stem_syms]
        if new:
            introduced[lab] = len(new)
            for key in new:
                defined[key] = (lab, "uses_definition")
        for m in SHOW_RX.finditer(txt):
            if len(m.group(1)) == 1 and m.group(1).lower() not in ("x", "y", "f", "g"):
                defined[(m.group(1), m.group(2))] = (lab, "provides_result")
    # Task chains (v4) and model-parameter 'show that' parts.
    texts = {p["label"]: p.get("text") or "" for p in parts}
    # Parts that define their own function or variable ("Let f(x) = ...") are self-contained for chains.
    own = {x for x in labels if re.match(r"\s*(?:let|consider|suppose)\b", texts[x], re.I) and (DEF_RX.search(texts[x]) or FUNC_DEF_RX.search(texts[x]))}
    leaves = [x for x in labels if not any(y.startswith(x + ".") for y in labels)]
    chain_targets = [x for x in leaves if x not in own]
    have = {(a2, b2) for a2, b2, t in edges if t not in ("context", "sub_context", "segment_context")}
    for k, lab in enumerate(labels):
        if lab not in chain_targets:
            continue
        for pre, post in TASK_CHAINS:
            if not post.search(texts[lab]):
                continue
            for src in reversed(labels[:k]):
                if src in leaves and pre.search(texts[src]):
                    if (src, lab) not in have:
                        edges.append([src, lab, "task_chain"])
                        have.add((src, lab))
                    break
    # Feature chains (v4): a later part that uses a named feature (stationary point, asymptote, ...) found in an
    # earlier part of the same question.
    for k, lab in enumerate(labels):
        if lab not in chain_targets:
            continue
        for feat in FEATURE_WORDS:
            if not re.search(feat, texts[lab], re.I):
                continue
            for src in reversed(labels[:k]):
                if src in leaves and re.search(r"(?:find|state|determine|write down)[^.?]{0,60}" + feat, texts[src], re.I):
                    if (src, lab) not in have:
                        edges.append([src, lab, "task_chain"])
                        have.add((src, lab))
                    break
    # A sketch or graph part depends on earlier sibling sub-parts that state or find values it needs.
    for k, lab in enumerate(labels):
        if "." in lab and re.search(r"\bsketch|\bdraw\b|on the axes", texts[lab], re.I):
            for src in labels[:k]:
                if src.split(".")[0] == lab.split(".")[0] and src in leaves and re.search(r"(?:state|find|determine)[^.]{0,30}values?\b", texts[src], re.I) and (src, lab) not in have:
                    edges.append([src, lab, "task_chain"])
                    have.add((src, lab))
    # v5: 'show that k = 2' for a stem parameter, 'show that the equation of L is ...', and a later part that
    # repeats a numerical phrase established by an earlier 'show that' part.
    for k, lab in enumerate(labels):
        if lab not in leaves:
            continue
        t = texts[lab]
        m1 = PARAM1_SHOW_RX.search(t)
        if m1 and stem and re.search(r"(?<![A-Za-z\\])" + m1.group(1) + r"(?![A-Za-z])", stem):
            targets = [x for x in labels[k + 1:] if x in leaves]
        else:
            targets = []
        m2 = SHOW_FORM_RX.search(t)
        if m2:
            targets += [x for x in labels[k + 1:] if x in leaves and m2.group(1) in _math_syms(texts[x]) | set(re.findall(r"\b([A-Z])\b", texts[x]))]
        if re.search(r"show that", t, re.I):
            grams = _num_grams(t)
            targets += [x for x in labels[k + 1:] if x in chain_targets and grams & _num_grams(texts[x])]
        for later in targets:
            if (lab, later) not in have:
                edges.append([lab, later, "provides_result"])
                have.add((lab, later))
    for k, lab in enumerate(labels):
        m = PARAM_SHOW_RX.search(texts[lab])
        if m and stem and all(re.search(r"(?<![A-Za-z\\])" + v + r"(?![A-Za-z])", stem) for v in m.groups()):
            for later in labels[k + 1:]:
                if later in leaves and (lab, later) not in have:
                    edges.append([lab, later, "provides_result"])
                    have.add((lab, later))
    seen, uniq = set(), []
    for e in edges:
        if tuple(e) not in seen and e[0] != e[1]:
            seen.add(tuple(e))
            uniq.append(e)
    depth = {n: 0 for n in nodes}
    for a2, b2, t in uniq:
        if t not in ("context", "sub_context", "segment_context"):
            depth[b2] = max(depth[b2], depth.get(a2, 0) + 1)
    dependent = {b2 for a2, b2, t in uniq if t not in ("context", "sub_context")}
    return {
        "nodes": nodes, "edges": uniq,
        "longest_chain": max(depth.values()) if depth else 0,
        "no_detected_dependency": [x for x in labels if x not in dependent],
        "parts_introducing_objects": introduced,
        "method": "titan-dependency-rules-v5",
        "semantics": "rule-based; segment_context and task_chain edges are inferred from wording patterns; see docs/eval/titan_ki/validation.json for measured precision and recall; a missing edge is not evidence of independence",
    }


VISUAL = [
    ("shaded_region", r"shaded|region (bounded|enclosed)|area of the region"),
    ("tangent_or_normal", r"tangent|normal to the"),
    ("intersection", r"intersect|point(s)? of intersection|meet"),
    ("pdf_or_distribution_graph", r"probability density|density function.*graph|graph.*density|normal curve|bell"),
    ("data_display", r"histogram|scatterplot|boxplot|box plot|stem plot|time series plot|dot plot|table"),
    ("network_diagram", r"network|vertices|vertex|edge weights|directed graph"),
    ("geometric_model", r"diagram|rectangle|triangle|circle|cylinder|cone|prism|angle|metres|cm"),
    ("transformation_family", r"famil(y|ies)|dilation|reflection|translation|transformation"),
    ("asymptote_axes", r"asymptote|axis intercept|axes intercepts|x-intercept|y-intercept"),
    ("argand_or_vector_diagram", r"argand|complex plane|vector diagram|position vector"),
    ("given_function_graph", r"graph of .{0,40}(is )?shown|shown (below|above)|part of the graph|the graph below"),
    ("graph_to_complete", r"sketch|on the axes (below|provided)|complete the graph|draw the graph|label"),
]


def visual_roles(text, figures, parts):
    t = text or ""
    roles = sorted({r for r, rx in VISUAL if re.search(rx, t, re.I)})
    essential = "likely" if re.search(r"shown (below|above)|diagram below|graph below|in the diagram|from the graph|the figure", t, re.I) \
        else "response_space" if re.search(r"sketch|on the axes", t, re.I) else "unknown"
    attached = sorted({f.get("sub_part") for f in figures if f.get("sub_part")})
    return {"figure_count": len(figures), "roles": roles, "essential": essential,
            "attached_to_parts": attached, "method": vocab.RULES_VERSION}


INVERSE_RX = re.compile(r"such that|for which|values? of (?:\\\(\s*)?[a-z](?:_\{?\w\}?)?(?:\s*\\\))? (so|such|for|that|which|if|when)\b"
                        r"|(largest|smallest|greatest|least|maximum|minimum) possible value"
                        r"|explain why (the value of )?(?:\\\(\s*)?[a-z]\b"
                        r"|(find|determine) the values? of (?:\\\(\s*)?(?![xyt]\b)[a-z][^.?]{0,60}\b(if|given|when)\b"
                        r"|(find|determine|calculate|state) (all )?(the )?(possible )?values?(?:\(s\))? (of|for) \\\(\s*(?![xytz]\b)[a-z](?:_\{?\w\}?)?\s*(,|\\\)|and)"
                        r"|given that [^.?]{0,80}\b(is a (solution|root|factor|zero))", re.I)
FORM_RX = re.compile(r"(give|express|write)[^.]{0,40}\bin the form\b[^.]*?\.", re.I)


def cognitive(stem, parts, qtype, marks):
    texts = [stem or ""] + [p.get("text") or "" for p in parts]
    full = "\n".join(texts)
    pm = [p.get("marks") for p in parts if isinstance(p.get("marks"), (int, float))]
    c = set(vocab.cues(full))
    # titan-rules-v9: constants that only fix an answer's form ("in the form a√b, where a, b ∈ Z") are not parameters
    if "parameter" in c and "parameter" not in vocab.cues(FORM_RX.sub(" ", full)):
        c.discard("parameter")
    t = set()
    for x in texts:
        t |= set(vocab.tasks(x))
    objs = vocab.objects(full)
    f = {
        "direct_recall": qtype == "multiple choice" and (marks or 0) <= 1 and not ({"parameter", "context"} & c),
        "procedural": bool({"find_determine", "differentiate", "integrate", "solve"} & t) and max(pm or [marks or 0]) <= 2,
        "multi_step": max(pm or [marks or 0]) >= 3,
        "representation_transfer": "multiple_representations" in c or ("graph_reference" in c and bool({"find_determine", "state_write"} & t)),
        "parameter_analysis": "parameter" in c,
        "modelling": "context" in c and ("model_context" in t or "optimise" in t
                                          or bool({"kinematics", "normal_distribution", "binomial", "continuous_rv",
                                                   "discrete_rv", "differential_equation", "sample_proportion"} & set(objs))),
        "reasoning": bool({"show_that", "prove", "explain_justify"} & t),
        "hidden_condition": "domain_condition" in c,
        "interpretation": "explain_justify" in t,
        "inverse_reasoning": bool(INVERSE_RX.search(full)),
        "exact_vs_approx": sorted({"exact_answer", "approximate_answer"} & c),
    }
    return objs, sorted(t), sorted(c), f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--bank", required=True)
    a = ap.parse_args()
    catj = json.load(open(a.catalog, encoding="utf8"))
    if catj.get("version") != CC1 or catj.get("role") != "TITAN":
        raise SystemExit("catalog is not the expected CC1 TITAN release")
    cat = {r["sha"]: r for r in catj["catalog"]}
    run = json.load(open(os.path.join(a.bank, "_run.json"), encoding="utf8"))
    bank_name = os.path.basename(os.path.normpath(a.bank))
    papers, questions, sim = [], [], {}
    seen = set()
    for f in sorted(glob.glob(os.path.join(a.bank, "*.bank.json"))):
        d = json.load(open(f, encoding="utf8"))
        p = d["paper"]
        sha = p["paper_id"]
        if sha not in cat:
            continue
        seen.add(sha)
        c = cat[sha]
        subj, subj_src = subject_of(p, c)
        title = (p.get("file_name") or "") + " " + (p.get("paper_title") or "")
        sitting = "nht" if re.search(r"nht|\bNH\b|-NH-", title, re.I) else "main" if c["publisher"] == "vcaa" else "n/a"
        qrecs = []
        for q in d["questions"]:
            parts = q.get("sub_parts") or []
            objs, tasks, cues, cog = cognitive(q.get("text"), parts, q.get("question_type"), q.get("marks"))
            if q.get("question_type") == "multiple choice":
                tasks = sorted(set(tasks) | {"choose_option"})
            qid = f"tq:{sha[:12]}:{(q.get('section') or '-').replace(' ', '')}:{q.get('question_number')}"
            if qid in sim:
                qid += f"#{q.get('page')}"
            full = (q.get("text") or "") + "\n" + "\n".join((x.get("text") or "") for x in parts)
            sim[qid] = signature(full)
            rec = {
                "id": qid,
                "paper": sha,
                "question_number": q.get("question_number"),
                "section": q.get("section"),
                "page": q.get("page"),
                "question_type": q.get("question_type"),
                "marks": q.get("marks"),
                "topic": q.get("topic"),
                "topic_fit": q.get("topic_fit"),
                "area_of_study": aos_of(subj, q.get("topic")) if subj in ("MM", "SM", "GM") else None,
                "math_objects": objs,
                "tasks": tasks,
                "cues": cues,
                "cognitive": cog,
                "parts": [{"label": x.get("label"), "marks": x.get("marks"), "topic": x.get("topic"),
                           "area_of_study": aos_of(subj, x.get("topic")) if subj in ("MM", "SM", "GM") else None,
                           "math_objects": vocab.part_objects(q.get("text"), _parent_text(parts, x.get("label")), x.get("text")),
                           "tasks": vocab.tasks(x.get("text")),
                           "text_usable": part_text_usable(x.get("text")),
                           "cues": vocab.cues(x.get("text"))} for x in parts],
                "dependency": dependency_graph(q.get("text"), parts) if parts else None,
                "visual": visual_roles(full, q.get("figures") or [], parts),
                "quality": {"marks_mismatch": bool(q.get("marks_mismatch")), "crop_flags": len(q.get("crop_flags") or []),
                            "review_reasons": len(q.get("review_reasons") or []), "confidence": q.get("confidence"),
                            "human_confirmed": bool(q.get("confirmed")),
                            "text_garble_per_100_chars": text_quality(full),
                            # v7 stem-damage exclusion failed its pre-registered test (precision 25/40);
                            # the flag is reported but does not change text_usable.
                            "text_usable": text_quality(full) < 0.5,
                            "stem_damaged": stem_damaged(q.get("text"))},
                "observed_facility_from_bank": q.get("facility"),
            }
            qrecs.append(rec)
        questions += qrecs
        total = sum((r["marks"] or 0) for r in qrecs if isinstance(r["marks"], (int, float)))
        papers.append({
            "sha": sha, "year": c["year"], "publisher": c["publisher"], "stratum": stratum(c["publisher"]),
            "exam": c["exam"], "sitting": sitting, "format": c["format"], "subject": subj, "subject_source": subj_src,
            "curriculum_era": era(c["year"]), "questions": len(qrecs), "total_marks_parsed": total,
            "marks_missing": sum(1 for r in qrecs if not isinstance(r["marks"], (int, float))),
        })
    missing = sorted(set(cat) - seen)
    manifest = {
        "schema": "titan-ki/question-structure/v1",
        "cc1_release": CC1,
        "bank": {"name": bank_name, "run_id": run.get("run_id"), "split_sha256": run.get("split_sha256"),
                 "index_html": run.get("code_fingerprint_end", {}).get("index.html"),
                 "manifest_sha256": sha256_file(os.path.join(a.bank, "_assets.manifest")) if os.path.exists(os.path.join(a.bank, "_assets.manifest")) else None},
        "rules": vocab.RULES_VERSION,
        "counts": {"catalog": len(cat), "papers_with_parse": len(seen), "questions": len(questions)},
        "missing_papers": [{"sha": h, "reason": "no parse in bank"} for h in missing],
        "notes": ["Text-free: features only. Topic/area labels come from the TITAN classifier recorded in bank.index_html.",
                  "math_objects/tasks/cues/cognitive/dependency/visual are titan-rules-v1 heuristics, not human-verified.",
                  "Questions are not independent: analyses must resample papers, not questions."],
    }
    print(write_json("papers.json", {"manifest": manifest, "papers": papers}))
    print(write_json("questions.json", {"manifest": manifest, "questions": questions}))
    print(write_json("similarity_index.json", {"schema": "titan-ki/similarity-index/v1", "method": SIG_VERSION,
                                               "signatures": sim}))
    print(manifest["counts"], "missing", len(missing))


if __name__ == "__main__":
    main()

"""Grade one part of a student submission and diagnose errors.

Policy (every result is PROVISIONAL until a teacher confirms):
- MC: the chosen label against the key; a wrong choice is diagnosed from the designed distractor note.
- Written, final answer: compared with the rubric's stated result. Full marks are awarded only when that
  stated result was cross-checked against a NEXUS-verified value (`key.verified`). Otherwise the
  comparison is recorded but nothing is awarded (`untrusted_key`) and the part goes to the teacher.
- Method marks, when the final answer is wrong: one mark per distinct NEXUS-verified intermediate
  value that appears in the student's working, capped at marks - 1.
- Unparsable answers or a missing key give method=abstained, awarded 0: never a guess.
- 'Show that' parts need working that reaches a verified intermediate; the final line alone earns nothing.
- A correct final answer earns full marks only when the prompt asks for one thing and, for parts that
  require working (or carry 3+ marks), the working contains a verified intermediate; otherwise the answer
  mark is awarded and the rest is flagged for the teacher.
- An 'exact' question answered with decimals earns no answer mark (diagnosed as exact_answer_required).
"""

from __future__ import annotations

import itertools
import logging
import re
import time

import sympy as sp

from olympus_platform.learner import models as M

from .answers import (
    HEDGE,
    Answer,
    alternative_readings,
    answer_head,
    equivalent,
    parse_answer,
    same_value,
    strip_units,
    values,
)

GRADER = "olympus-grader/1"
MULTI_REQUEST = re.compile(r"\b(?:state|find|give|write down|determine)\b[^.?]*\band\b[^.?]*\b(?:the|its|state|find)\b", re.IGNORECASE)
WORKING_REQUIRED = re.compile(r"show (?:your )?working|show that|justify|explain", re.IGNORECASE)
REQUEST_VERBS = re.compile(r"\b(?:state|find|give|write down|determine|obtain|calculate|evaluate|sketch|show|showing|justify|"
                           r"explain|assess|compare|verify|interpret|describe|deduce|hence)\b", re.IGNORECASE)
JUDGEMENT = re.compile(r"\b(?:assess|compare|interpret|describe|explain|justify|verify)\b", re.IGNORECASE)


LHS = re.compile(r"^\s*([A-Za-z]\w*(?:\^\(?-1\)?)?(?:'*\([^()=]*\))?|Pr\([^()]*\))\s*=(?!=)")


def same_target(student_raw: str, key_raw: str, student, key) -> bool:
    """Whether the student answered the thing the stated key is about: same kind of answer and the same named quantity
    (if either names one). 'x>3' vs 'x>1' is the same target; '8/T' vs 't=T' (the maximum vs the time) is not."""
    if student.kind != key.kind:
        return False
    a, b = LHS.match(student_raw or ""), LHS.match(key_raw or "")
    na, nb = (re.sub(r"\s", "", m.group(1)) if m else None for m in (a, b))
    return na == nb


def _safe_equiv(a, b) -> bool:
    try:
        return bool(equivalent(a, b))
    except Exception:  # noqa: BLE001 - an unreadable criterion value is simply not a match
        return False


def rubric_values(part) -> list:
    """Every readable value the marking criteria state (teacher-only; unverified, so used only to decide whether a
    mismatch can be judged, never to award marks)."""
    out = []
    for c in part.rubric or ():
        for seg in re.findall(r"\$([^$]+)\$", getattr(c, "description", str(c))):
            for cand in {seg, re.sub(r"^[^=<>]*=(?!=)", "", seg).strip()}:
                a = parse_answer(cand)
                if a is not None:
                    out.append(a)
    return out


_LABEL_SKIP = r"(?!(?:ln|log|sin|cos|tan|sqrt|exp|pi|oo|inf|infinity|in)\b)"
_LABEL = re.compile(rf"^\s*(?:(?:{_LABEL_SKIP}[A-Za-z]{{2,}}|of\s+[A-Za-z](?:\^\(?-1\)?)?)\s+)*{_LABEL_SKIP}[A-Za-z]{{2,}}"
                    rf"(?:\s+of\s+[A-Za-z](?:\^\(?-1\)?)?)?\s*(?::|=(?!=)|\bis\b|\bare\b)?\s*")


_FN_REQUEST = re.compile(r"in terms of \$?\s*([a-z])\s*\(\s*x\s*\)\s*\$?\s*(?:and|,)\s*\$?\s*\1\s*'\s*\(\s*x\s*\)", re.IGNORECASE)


def _function_notation(text: str):
    """'Find F'(x) in terms of u(x) and u'(x)' -> ('u', value symbol, derivative symbol): two letters that appear nowhere
    in the question, so 'u(x)' and "u'(x)" can be read as two quantities."""
    m = _FN_REQUEST.search(text or "")
    if not m:
        return None
    used = set(re.sub(r"\\[A-Za-z]+", "", text).lower())
    free = [c for c in "pqrswzmn" if c not in used]
    return (m.group(1), free[0], free[1]) if len(free) >= 2 else None


def _fn_symbols(text: str, fn) -> str:
    n, val, der = fn
    text = re.sub(rf"(?<![A-Za-z]){n}\s*(?:'|′|’)\s*(?:\(\s*x\s*\))?", f" {der} ", text)
    return re.sub(rf"(?<![A-Za-z]){n}(?![A-Za-z'])\s*(?:\(\s*x\s*\))?", f" {val} ", text)


def value_pair_request(text: str) -> bool:
    """One sentence asking for exactly two values joined by one 'and' ('State the range of f and the equation of its
    asymptote', 'Find a rule for the inverse function and state its domain'), with nothing to justify, explain,
    show or sketch. Only for such a part can two verified values stand for the whole answer."""
    plain = re.sub(r"\$[^$]*\$", "M", text or "").strip()
    sentences = [x for x in re.split(r"[.?!](?:\s|$)", plain) if x.strip()]
    if JUDGEMENT.search(plain) or WORKING_REQUIRED.search(plain) or re.search(r"\b(?:sketch|hence|show|label)\b", plain, re.IGNORECASE):
        return False
    if len(sentences) == 1:
        return bool(MULTI_REQUEST.search(plain)) and len(re.findall(r"\band\b", plain)) == 1
    # 'At what time is the water rising fastest? Give this rate.': two sentences, one request each, no 'and'
    full = _sentences(text)
    return (len(full) == 2 and all(_requests_in(x) == 1 for x in full) and not re.search(r"\band\b", plain, re.IGNORECASE))


def _top_level_split(text: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for tok in re.split(r"(\band\b|[,;()\[\]{}])", text):
        if tok in ("(", "[", "{"):
            depth += 1
        elif tok in (")", "]", "}"):
            depth -= 1
        if depth == 0 and tok in (",", ";", "and"):
            out.append(cur)
            cur = ""
        else:
            cur += tok
    out.append(cur)
    return [x.strip(" .") for x in out if x.strip(" .")]


def _covers_demands(final: str, demands: list) -> list | None:
    """'f^(-1)(x) = (1/3)ln(4/(x-1)), domain (1, oo)' against the verified final key and the verified second demand of a
    two-value part: every piece of the answer is exactly one verified value and every verified value is given. Returns
    the demands in the order given, or None (the part is then graded as before). Exact values only; no hedges."""
    if not final or HEDGE.search(final) or len(demands) != 2 \
            or re.search(r"≠|!=|=/=|≈|~|\b(?:approx\w*|about|around|roughly|nearly|almost|circa|ca)\b", final, re.IGNORECASE):
        # 'y = 5 (approx.)': an exact value called approximate is not the committed value, and the teacher decides
        return None
    pieces = _top_level_split(final)
    if len(pieces) != len(demands):
        return None
    read = []
    for piece in pieces:
        body = _LABEL.sub("", piece, count=1) if _LABEL.match(piece) and _LABEL.sub("", piece, count=1).strip() else piece
        a = parse_answer(body)
        if (a is None or _free(a)) and (bare := strip_units(body)) is not None and _numeric(b := parse_answer(bare)):
            a = b  # '2pi/3 m/h': the unit, not m divided by h
        if a is None or a.decimals is not None:
            return None
        read.append((_lhs_name(body), a))
    want = [(_lhs_name(k.answer), parse_answer(k.answer), k) for k in demands]
    if any(w[1] is None for w in want):
        return None
    for order in ((0, 1), (1, 0)):
        ok = True
        for (pname, pa), j in zip(read, order, strict=True):
            dname, da, _k = want[j]
            if (pname and dname and pname != dname) or not _safe_equiv(pa, da):
                ok = False
                break
        if ok:
            return [want[j][2].params.get("demand", "final") for j in order]
    return None


VALUE_REQUEST = re.compile(r"\b(?:state|find|give|write down|determine|obtain|calculate|evaluate|how many|how much|how long|how far|what is|what are|at what|which|when|show that)\b", re.IGNORECASE)


def pure_judgement(text: str) -> bool:
    """The part asks only for a judgement (assess, interpret, explain, justify a claim...) and requests no value."""
    return bool(JUDGEMENT.search(text)) and not VALUE_REQUEST.search(text)


_INTERROGATIVE = re.compile(r"^\s*(?:at what|for what|what|when|how (?:many|much|long|far)|which|where)\b", re.IGNORECASE)


def _sentences(text: str) -> list[str]:
    plain = re.sub(r"\$[^$]*\$", "M", text or "").strip()
    return [x.strip() for x in re.split(r"(?<=[.?!])\s+", plain) if x.strip()]


_INSTRUCTION = re.compile(r"\bgive (?:your |the |each |all |both )?(?:answers?|values?|results?)\b|decimal places?|significant figures?|"
                          r"correct to|exact (?:form|value|answer)|nearest|in (?:simplest|exact) form", re.IGNORECASE)


def _requests_in(sentence: str) -> int:
    """Requests in one sentence: imperative verbs ('Find', 'Give'), or one direct question ('At what time ...?'). A
    sentence that only says how to write the answer ('Give your answer to 2 decimal places') asks for nothing new."""
    if _INSTRUCTION.search(sentence):
        return 0
    verbs = len(REQUEST_VERBS.findall(sentence))
    return verbs or int(sentence.endswith("?") and bool(_INTERROGATIVE.search(sentence)))


def multi_demand(text: str) -> bool:
    """The part asks for more than one thing (two requests, or a judgement), so its single stated result is only one of
    the things a correct answer contains. A mismatch with that result is then not evidence of an error. A direct
    question counts as a request: 'At what time is the water rising fastest? Give this rate.' asks for two values."""
    asks = re.sub(r"\bshow(?:ing)? (?:all |your |full )?working\b", "", text, flags=re.IGNORECASE)  # method, not another answer
    return bool(MULTI_REQUEST.search(asks) or JUDGEMENT.search(asks) or sum(_requests_in(x) for x in _sentences(asks)) >= 2)

DISTRACTOR_CATEGORIES = [
    (r"sign|negat", "sign_error"),
    (r"chain|inner", "chain_rule_omitted"),
    (r"exponent|power", "power_rule_misapplied"),
    (r"tangent|gradient", "wrong_operation_gradient"),
    (r"evaluat|substitut", "wrong_operation_evaluate"),
    (r"interval|length|divide", "average_value_misapplied"),
    (r"limit|bound", "limits_misapplied"),
    (r"complement|1 ?-", "complement_error"),
]


def _distractor_category(note: str) -> str:
    for rx, cat in DISTRACTOR_CATEGORIES:
        if re.search(rx, note or "", re.IGNORECASE):
            return cat
    return "distractor_selected"


def _final_key(part: M.QuestionPart):
    for k in part.answer_keys:
        if k.role == "final":
            return k
    return None


ORDERED = re.compile(r"\b(?:successive|in (?:that |this )?order|in turn|respectively|in sequence)\b", re.IGNORECASE)


def ordered_part(part: M.QuestionPart) -> bool:
    """The answer is a sequence, not a set: the question or its marking criteria say the order matters."""
    return bool(ORDERED.search(part.text) or any(ORDERED.search(r.description or "") for r in part.rubric))


def _plausible_factor(ratio, s, k) -> bool:
    """Any two different numbers have a rational ratio, so between plain numbers only a slip-sized factor (2, 3, 4,
    a half, a power of ten) is evidence of a factor error; 7 against a key of 5 is not '7/5 times the value'."""
    if getattr(s, "free_symbols", None) or getattr(k, "free_symbols", None):
        return True
    if ratio == 0:
        return False  # 0 is not a multiple of a non-zero key by any slip
    p, q = abs(ratio.p), abs(ratio.q)
    tens = {10 ** i for i in range(1, 7)}
    return max(p, q) <= 4 or (q == 1 and p in tens) or (p == 1 and q in tens)


def _diagnose_value(student: Answer, key: Answer, part: M.QuestionPart) -> tuple[str, str, str]:
    """(category, explanation, confidence) for a wrong final answer."""
    sv, kv = values(student), values(key)
    if student.kind == "interval" and key.kind == "interval":
        a, b = student.value, key.value
        if same_value(a[0], b[0]) and same_value(a[1], b[1]):
            return "endpoint_inclusion", "Correct endpoints, but open/closed ends differ from the required set.", "high"
        return "interval_wrong", "The interval's endpoints differ from the required ones.", "medium"
    if student.kind in ("set", "tuple") or key.kind in ("set", "tuple"):
        ss = [x for x in sv]
        extra = [x for x in ss if not any(same_value(x, y) for y in kv)]
        missing = [y for y in kv if not any(same_value(x, y) for x in ss)]
        if extra and not missing:
            return ("domain_restriction_ignored",
                    "Includes values outside the required set; check the stated domain or conditions.", "medium")
        if missing and not extra:
            return "missing_solutions", "Some required values are missing.", "medium"
        return "solution_set_wrong", "The set of values differs from the required one.", "low"
    if len(sv) == 1 and len(kv) == 1:
        s, k = sv[0], kv[0]
        if same_value(s, -k) and not same_value(k, 0):
            return "sign_error", "The answer has the opposite sign.", "high"
        try:
            ratio = sp.simplify(s / k) if k != 0 else None
        except Exception:  # noqa: BLE001 - sympy raises many types; any failure means abstain
            ratio = None
        if ratio is not None and ratio.is_number and ratio.is_rational and ratio != 1 and _plausible_factor(ratio, s, k):
            return "constant_factor_error", f"The answer is {ratio} times the required value (coefficient or factor slip).", "medium"
        if ratio is not None and not ratio.is_number and part.answer_keys and any(
                k_.operation in ("differentiate", "tangent_gradient") for k_ in part.answer_keys):
            return "chain_rule_or_factor_omitted", "Differs by a non-constant factor, typical of a missing inner derivative.", "low"
        try:
            vs, vk = complex(sp.N(s)), complex(sp.N(k))
            if vk != 0 and abs(vs - vk) / abs(vk) < 0.05:
                return "arithmetic_or_rounding", "Close to the required value: arithmetic or premature rounding.", "low"
        except (TypeError, ValueError):
            pass
    return "unclassified", "Incorrect; no common error pattern recognised.", "low"


log = logging.getLogger("olympus.grader")
GRADE_BUDGET_S = 30.0  # wall-clock seconds for one submission; an ordinary paper grades in well under a second
MAX_STEP_VALUES = 60  # distinct values from one part's working that are compared with the keys
MAX_SEGMENTS = 12  # '='-separated pieces read from one working line
MAX_PIECES = 4  # connective-separated pieces read from one segment
MAX_STEP_PARSES = 240  # parses for all the working of one part

CONNECTOR = re.compile(r"\b(?:since|because|as|for|when|where|hence|so|therefore|thus|gives|giving|which|then|and|"
                       r"with|but|i\.e\.?)\b|∴|⇒|=>|→", re.IGNORECASE)


def _free(a) -> bool:
    try:
        return bool(a.value.free_symbols) if a.kind == "expr" else False
    except AttributeError:
        return False


def _step_values(steps):
    """Every value a working line states: each side of each '=', with connective words ('so', 'since x > 0',
    'hence') and a trailing condition in brackets ('(x > 0)') taken off."""
    out, budget = [], MAX_STEP_PARSES
    for st in steps:
        for seg in re.split(r"(?<![<>!=])=(?!=)", st.text)[:MAX_SEGMENTS]:
            seen = False
            for piece in [seg, *CONNECTOR.split(seg)[:MAX_PIECES]]:
                budget -= 1
                if budget < 0:
                    return out  # a working line is a few equalities; past this it is not working worth parsing
                piece = re.sub(r"\s*\([^()]*[<>≤≥][^()]*\)\s*$", "", piece).strip(" ,.;:")
                a = parse_answer(piece) if piece else None
                if (a is None or _free(a)) and piece and (bare := strip_units(piece)) is not None:
                    b = parse_answer(bare)  # '8/3 L/min', '2 L': a unit in working, not a variable
                    a = b if b is not None and not _free(b) else a
                if a is not None:
                    out.append((st.index, a))
                    seen = True
                if seen and piece is seg:
                    break
    return out


RELATION = re.compile(r"(?<![<>!=])=(?!=)|<|>|≤|≥")


_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
PLACES = re.compile(r"(?:correct\s+)?to\s+(?:the\s+)?(?:(\d+|one|two|three|four|five)\s+(?:decimal\s+places?|d\.?\s*p\.?)"
                    r"|nearest\s+(whole\s+number|integer|tenth|hundredth|thousandth))", re.IGNORECASE)


def required_places(text: str) -> int | None:
    """Decimal places the question asks for ('correct to two decimal places' -> 2, 'nearest whole number' -> 0)."""
    m = PLACES.search(text or "")
    if not m:
        return None
    if m.group(1):
        return int(m.group(1)) if m.group(1).isdigit() else _WORD_NUM[m.group(1).lower()]
    return {"whole number": 0, "integer": 0, "tenth": 1, "hundredth": 2, "thousandth": 3}[re.sub(r"\s+", " ", m.group(2).lower())]


_UNIT_CANON = {"second": "s", "seconds": "s", "sec": "s", "secs": "s", "s": "s", "minute": "min", "minutes": "min",
               "min": "min", "mins": "min", "hour": "h", "hours": "h", "hr": "h", "hrs": "h", "h": "h", "day": "day",
               "days": "day", "week": "week", "weeks": "week", "year": "year", "years": "year", "metre": "m", "metres": "m",
               "meter": "m", "meters": "m", "m": "m", "centimetre": "cm", "centimetres": "cm", "cm": "cm", "mm": "mm",
               "km": "km", "kilometre": "km", "kilometres": "km", "kg": "kg", "kilogram": "kg", "kilograms": "kg",
               "gram": "g", "grams": "g", "g": "g", "litre": "L", "litres": "L", "liter": "L", "liters": "L", "l": "L",
               "ml": "mL", "kwh": "kWh", "kilowatt-hour": "kWh", "kilowatt-hours": "kWh", "kw": "kW", "kilowatt": "kW",
               "kilowatts": "kW"}
_UNIT_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(sorted(map(re.escape, _UNIT_CANON), key=len, reverse=True)) + r")(?![A-Za-z])",
                      re.IGNORECASE)


_TIME_UNITS = {"s", "min", "h", "day", "week", "year"}
APPROX_REQUEST = re.compile(r"decimal|significant figure|nearest|correct to|approximat|estimate|\bround", re.IGNORECASE)


def _exactly_equal(student, kans, raw: str | None = None) -> bool:
    """A decimal that is the key's exact value ('0.25' for 1/4, '4.5' for 9/2, '15*(0.25)^(1/3)'), not a rounding
    of it. The decimals are read as the fractions they write, and the result must equal the key exactly."""
    if raw:
        frac = re.sub(r"(?<![\d.])(\d+)\.(\d+)(?![\d.])", lambda m: f"({int(m.group(1) + m.group(2))}/{10 ** len(m.group(2))})", raw)
        if frac != raw:
            a = parse_answer(frac)
            return a is not None and a.decimals is None and bool(_safe_equiv(a, kans))
    def rat(v):
        return v.xreplace({f: sp.Rational(str(f)) for f in v.atoms(sp.Float)})
    try:
        if student.kind == "expr":
            return kans.kind == "expr" and bool(sp.simplify(rat(student.value) - kans.value) == 0)
        if student.kind in ("set", "tuple") and isinstance(student.value, tuple):
            return bool(equivalent(Answer(student.kind, tuple(rat(v) for v in student.value), None), kans))
    except (TypeError, ValueError, AttributeError, sp.SympifyError):
        return False
    return False


_DIMENSION = {"kWh": "energy", "kW": "power", "s": "time", "min": "time", "h": "time", "day": "time", "week": "time",
              "year": "time", "m": "length", "cm": "length", "mm": "length", "km": "length", "kg": "mass", "g": "mass",
              "L": "volume", "mL": "volume"}
_ASKED_DIMENSION = [(re.compile(r"\b(?:energy|stored|charge)\b", re.IGNORECASE), "energy"),
                    (re.compile(r"\bpower\b", re.IGNORECASE), "power"),
                    (re.compile(r"\b(?:when|how long|duration|what time|how many (?:hours|minutes|seconds|days|years))\b",
                                re.IGNORECASE), "time"),
                    (re.compile(r"\b(?:distance|length|height|depth|displacement|width)\b", re.IGNORECASE), "length"),
                    (re.compile(r"\b(?:volume|litres?)\b", re.IGNORECASE), "volume"),
                    (re.compile(r"\b(?:mass|weight)\b", re.IGNORECASE), "mass"),
                    (re.compile(r"\b(?:rate|speed|velocity)\b", re.IGNORECASE), "rate")]


def _unit_mismatch(answer: str | None, question_text: str, part_text: str = "") -> str | None:
    """A unit written after a value that the question never uses, when the question does name units; or a unit of
    another kind than the one quantity the part asks for ('24 kW' or '24 hours' for the stored energy)."""
    found = list(re.finditer(r"(?<=[\d)])\s*" + _UNIT_RE.pattern + r"(\s*(?:/|\bper\b))?", answer or "", re.IGNORECASE))
    stated = {_UNIT_CANON[m.group(1).lower()] for m in found}
    kinds = {"rate" if m.group(2) else _DIMENSION.get(_UNIT_CANON[m.group(1).lower()]) for m in found}
    asked = {dim for rx, dim in _ASKED_DIMENSION if rx.search(re.sub(r"\$[^$]*\$", " ", part_text or ""))}
    if found and len(asked) == 1:
        ok = {"rate", "power"} if asked == {"rate"} else asked  # a power in kW is a rate of energy
        other = sorted(u for m, u in ((m, _UNIT_CANON[m.group(1).lower()]) for m in found)
                       if ("rate" if m.group(2) else _DIMENSION.get(u)) not in (None, *ok))
        if other or (asked != {"rate"} and "rate" in kinds):
            return ", ".join(other) or "a rate"
    # in the question only whole words count: a single letter there is usually a variable
    named = {_UNIT_CANON[m.group(1).lower()] for m in _UNIT_RE.finditer(question_text or "") if len(m.group(1)) > 1}
    odd = sorted(stated - named)
    simple = {_UNIT_CANON[m.group(1).lower()] for m in found if not m.group(2)}
    if simple - _TIME_UNITS and re.match(r"^\s*[tT]\s*=(?!=)", answer or "") and len(_top_level_split(answer or "")) == 1:
        return ", ".join(sorted(simple - _TIME_UNITS))  # 't = 3 metres': a time given in another unit (not 't = 3; 2 m/h')
    return ", ".join(odd) if stated and named and odd else None


def _lhs_name(text) -> str | None:
    """The single letter a whole answer is stated for ('y = 4' -> 'y'); None for a bare value or a longer name."""
    m = re.match(r"^\s*([A-Za-z])\s*=(?!=)", text or "")
    return m.group(1) if m and "," not in text and ";" not in text and not re.search(r"\b(?:and|or)\b", text) else None


def _named_for_other(text, question, part) -> str | None:
    """'t = 24' for an unnamed key where t is the argument of the question's functions (E(t), r(t)) and the part does not
    ask for a time or a value of t; or 'E(0) = 24', a value stated at a particular point, which is not checked here."""
    if not text or "," in text or ";" in text or re.search(r"\b(?:and|or)\b", text):
        return None
    m = re.match(r"^\s*([A-Za-z])\s*(?:\(\s*([^()=]*?)\s*\))?\s*=(?!=)", text)
    if not m:
        return None
    name, arg = m.group(1), m.group(2)
    if arg is not None and not re.fullmatch(r"[A-Za-z]", arg):
        # 'E(4) = 24' is checked against a verified value recorded at that point; any other point is the teacher's
        rhs = parse_answer(text.split("=", 1)[1])
        pt = parse_answer(arg)
        for k in part.answer_keys:
            at = k.params.get("at") if k.verified else None
            if at is not None and pt is not None and rhs is not None and _safe_equiv(pt, parse_answer(str(at))) \
                    and _safe_equiv(rhs, parse_answer(k.answer)):
                return None
        return f"{name}({arg})"
    if arg is not None:
        return None  # 'E(t) = 24': the function, named with its argument
    args = set(re.findall(r"[A-Za-z]\(\s*([a-z])\s*\)", f"{question.context_text} {part.text}"))
    plain = re.sub(r"\$[^$]*\$", " ", part.text)
    asks_for_it = re.search(r"\b(?:when|time|how long|at what|which value|for what value)\b", plain, re.IGNORECASE) \
        or re.search(rf"\$\s*{re.escape(name)}\s*\$", part.text)
    return name if name in args and not asks_for_it else None


def _named_value(text, name: str, kans) -> bool:
    pieces = [x for x in re.split(r"[,;]|\band\b", text or "") if x.strip()]
    mine = [x for x in pieces if re.match(rf"^\s*{re.escape(name)}\s*=(?!=)", x)]
    return len(pieces) > 1 and len(mine) == 1 and equivalent(parse_answer(mine[0]), kans)


def _numeric(ans) -> bool:
    vals = values(ans) if ans is not None else []
    if ans is not None and ans.kind == "interval":
        vals = [ans.value[0], ans.value[1]]
    return bool(vals) and all(getattr(v, "free_symbols", None) == set() for v in vals)


def _scattershot(steps) -> bool:
    """Working that lists guesses instead of a method: three or more lines that are a bare value (no '=' or relation),
    or three or more different values given to the same letter ('x = 1', 'x = 2', 'x = 3')."""
    bare, by_name = [], {}
    for st in steps:
        txt = CONNECTOR.sub(" ", st.text).strip()  # 'so sqrt(3)', 'hence 4' are still bare values
        if not RELATION.search(txt):
            a = parse_answer(txt)
            if a is not None and not any(equivalent(a, b) for b in bare):
                bare.append(a)
            continue
        m = re.match(r"^\s*([A-Za-z])\s*=(?!=)\s*([^=<>]+)$", txt)
        if m and (a := parse_answer(m.group(2))) is not None:
            seen = by_name.setdefault(m.group(1), [])
            if not any(equivalent(a, b) for b in seen):
                seen.append(a)
    return len(bare) >= 3 or any(len(v) >= 3 for v in by_name.values())


_APPROX_CLAUSE = re.compile(r"(?:≈|~|\bapprox(?:imately|\.)?|\babout|\broughly)\s*(-?\d*\.?\d+)", re.IGNORECASE)


def _claims_more(rest: str, value) -> bool:
    """The rest of a sentence answer states a number or relation beyond an approximation of the value read."""
    def consistent(m):
        try:
            v, note = complex(sp.N(value.value)).real, m.group(1)
            places = len(note.split(".")[1]) if "." in note else 0
            return "" if abs(v - float(note)) <= 0.5 * 10 ** -places + 1e-9 else m.group(0)
        except (TypeError, ValueError, AttributeError):
            return m.group(0)  # a pair or set read from the sentence has no single value to approximate
    left = _APPROX_CLAUSE.sub(consistent, rest or "")
    return bool(re.search(r"[\d=<>≤≥]", left) or HEDGE.search(left))


_PAIR = re.compile(r"([A-Za-z][\w']*(?:\s*\([^()]*\))?)\s*=(?!=)\s*([^,;=]+?)\s*(?=[,;]|$)")


def _norm_name(n: str) -> str:
    return re.sub(r"[_\s]|\([^()]*\)", "", n or "").lower()


def _named_list(text: str, key, part):
    """(value of the keyed name, whether every other named value is a verified value of the part), or None when the
    answer is not a list of at least two 'name = value' pairs that includes the key's name."""
    km = re.match(r"^\s*([A-Za-z][\w']*(?:\s*\([^()]*\))?)\s*=(?!=)", key.answer or "")
    name = km.group(1) if km and "," not in key.answer and ";" not in key.answer else None
    pairs = _PAIR.findall(text)
    if not name or len(pairs) < 2 or len(pairs) != len([x for x in re.split(r"[,;]", text) if x.strip()]):
        return None
    mine = [parse_answer(v) for n, v in pairs if _norm_name(n) == _norm_name(name)]
    if len(mine) != 1 or mine[0] is None:
        return None
    verified = [parse_answer(k.answer) for k in part.answer_keys if k.verified]
    others = [parse_answer(v) for n, v in pairs if _norm_name(n) != _norm_name(name)]
    ok = all(o is not None and any(_safe_equiv(o, k) for k in verified if k is not None) for o in others)
    return mine[0], ok


def _in_terms_of_givens(student, kans, question, part) -> bool:
    try:
        free = {str(x) for x in student.value.free_symbols}
        if not free or kans.value.free_symbols:
            return False
    except AttributeError:
        return False
    named = set(re.findall(r"\$\s*([A-Za-z])\s*\$", f"{question.context_text} {part.text}"))
    return free <= named


def _substituted_given(student, kans, question, part) -> str | None:
    """The key is in terms of a quantity the question names ('C - (t-3)^2/2', C the capacity) and the answer has put a
    number in its place ('57/4 - (t-3)^2/2'). Whether that number is right is not checked here: the teacher decides."""
    try:
        kfree = {str(x) for x in kans.value.free_symbols}
        sfree = {str(x) for x in student.value.free_symbols}
    except AttributeError:
        return None
    named = set(re.findall(r"\$\s*([A-Za-z])\s*\$", f"{question.context_text} {part.text}"))
    missing = (kfree - sfree) & named
    return ", ".join(sorted(missing)) if missing and sfree <= kfree else None


def _first_inconsistent_step(steps):
    """First working line whose own '=' chain is not an identity (only for lines without unknown functions)."""
    budget = MAX_STEP_VALUES
    for st in steps:
        segs = [s for s in re.split(r"(?<![<>!=])=(?!=)", st.text) if s.strip()][:MAX_SEGMENTS]
        if len(segs) < 2:
            continue
        budget -= len(segs)
        if budget < 0:
            return None
        parsed = [parse_answer(s) for s in segs]
        if any(p is None or p.kind != "expr" for p in parsed):
            continue
        for a, b in itertools.pairwise(parsed):
            if not same_value(a.value, b.value):
                return st.index
    return None


NON_ANSWER = re.compile(r"^\s*(?:|-+|\?+|n/?a|none|skip(?:ped)?|i\s*(?:do\s*not|don'?t)\s*know|(?:i\s*am\s*)?not\s*sure|no\s*idea)\s*\.?\s*$",
                        re.IGNORECASE)


MC_CHOICE = re.compile(r"^\s*(?:(?:the\s+)?answer\s*(?:is|:)?\s*)?(?:option\s*)?\(?\s*([A-Za-z])\s*[).:]?\s*$", re.IGNORECASE)
# 'B, C', 'B or C', 'C/B', 'B & C': more than one option. The VCE rule is no mark for more than one answer.
MC_SEVERAL = re.compile(r"^\s*\(?([A-Ea-e])\)?(?:\s*(?:,|/|&|\band\b|\bor\b)\s*\(?([A-Ea-e])\)?)+\s*$", re.IGNORECASE)


def mc_by_value(raw: str | None, options) -> str | None:
    """'1/2' or 'C. 1/2' typed for the option whose value is 1/2: that option's label, when exactly one matches and
    a written label agrees."""
    m = re.match(r"^\s*\(?([A-Ea-e])[).:]\s+(.+)$", raw or "")
    label, text = (m.group(1).upper(), m.group(2)) if m else (None, raw or "")
    if HEDGE.search(text) or re.search(r"approx|about|≈|~|\bi\.?e\b|\be\.?g\b|[()].*[,;]", text, re.IGNORECASE) \
            or re.search(r"(?<![A-Za-z])[A-E](?![A-Za-z(])", text):
        return None  # '-59 (approximately 13, E)': not one committed value
    val = parse_answer(text)
    if val is None:
        return None
    hits = []
    for opt in options:
        om = re.match(r"^\s*([A-E])\.\s*(.+)$", opt)
        if om and equivalent(parse_answer(om.group(2)), Answer(val.kind, val.value, None)):
            hits.append(om.group(1))
    if len(hits) != 1 or (label and label != hits[0]):
        return None
    k = text.strip()
    if not label and k.isdigit() and 1 <= int(k) <= len(options) and chr(64 + int(k)) != hits[0]:
        return None  # '2' could be the second option or the option worth 2: a person reads it
    return hits[0]


def mc_choice(raw: str | None, n_options: int = 0) -> str | None:
    """'b', '(B)', 'B.', 'B)', 'option b' -> 'B'. Anything else ('B or C', 'Z' when there are five options) is not
    one option label: None."""
    m = MC_CHOICE.match(raw or "")
    if not m:
        return None
    letter = m.group(1).upper()
    return letter if ord(letter) - ord("A") < (n_options or 5) else None


def attempted(question: M.Question, resp: M.PartResponse | None) -> bool:
    """A blank or explicit non-answer is 'not attempted' (no evidence), never 'cannot auto-grade'."""
    if resp is None:
        return False
    if question.kind == "multiple_choice":
        return bool(resp.choice and resp.choice.strip())
    return not NON_ANSWER.match(resp.final_answer or "") or any(s.text.strip() for s in resp.steps)


def grade_part(question: M.Question, part: M.QuestionPart, resp: M.PartResponse):
    detail: dict = {"grader": GRADER}
    diags: list[dict] = []
    nodes = part.curriculum_nodes
    if not attempted(question, resp):
        return 0, "not_attempted", {**detail, "reason": "blank or explicit non-answer"}, diags

    if question.kind == "multiple_choice":
        if not question.mc_key:
            return 0, "abstained", {**detail, "reason": "no key"}, diags
        if question.mc_key_status in ("disputed", "unchecked"):
            why = ("the independent solver chose a different option" if question.mc_key_status == "disputed"
                   else "the key could not be checked independently")
            return 0, "abstained", {**detail, "reason": f"key not trusted: {why}", "choice": resp.choice}, diags
        choice = mc_choice(resp.choice, len(question.options))
        if choice is None and MC_SEVERAL.match(resp.choice or "") and len(set(re.findall(r"[A-Ea-e]", resp.choice.upper()))) > 1:
            diags.append({"category": "several_options", "explanation": "More than one option was chosen; no mark is given.",
                          "confidence": "high", "nodes": nodes})
            return 0, "exact_match", {**detail, "choice": resp.choice, "reason": "more than one option chosen"}, diags
        if choice is None and (choice := mc_by_value(resp.choice, question.options)) is not None:
            detail["choice_from_value"] = True
        if choice is None:
            return 0, "abstained", {**detail, "reason": "the choice is not one option label", "choice": resp.choice}, diags
        if choice == question.mc_key:
            return part.marks, "exact_match", {**detail, "choice": resp.choice}, diags
        note = question.distractors.get(choice, "")
        diags.append({"category": _distractor_category(note), "explanation": note or "Chose a distractor.",
                      "confidence": "medium" if note else "low", "nodes": nodes})
        return 0, "exact_match", {**detail, "choice": resp.choice, "key": question.mc_key}, diags

    key = _final_key(part)
    fn = _function_notation(f"{question.context_text} {part.text}")
    if fn is not None and key is not None:
        # "Find F'(x) in terms of u(x) and u'(x)": u'(x) and u(x) are two quantities, not u times x
        resp = resp.model_copy(update={"final_answer": _fn_symbols(resp.final_answer or "", fn)})
        key = key.model_copy(update={"answer": _fn_symbols(key.answer, fn)})
    student = parse_answer(resp.final_answer)
    detail["final_parsed"] = student is not None
    if key is None:
        return 0, "abstained", {**detail, "reason": "no final key", "pending_teacher_marks": part.marks}, diags
    kans = parse_answer(key.answer)
    if kans is None:
        return 0, "abstained", {**detail, "reason": "key not machine-readable", "pending_teacher_marks": part.marks}, diags
    if fn is not None and student is not None and _free(student) and _free(kans) \
            and student.value.free_symbols - kans.value.free_symbols:
        # '16x(x^2-3)' when the answer is asked in terms of u(x): perhaps right, but not in the form asked
        detail.update(reason=f"the answer is not written in terms of {fn[0]}(x) and {fn[0]}'(x), as asked; the teacher decides",
                      pending_teacher_marks=part.marks)
        return 0, "abstained", detail, diags
    bracket = re.search(r"\([^()]*,[^()]*\)\s*$", resp.final_answer or "")
    if kans.kind == "interval" and student is not None and student.kind == "set" and len(student.value) == 2 and bracket:
        # a bare '(0, 5)' is ambiguous between a point and an interval; where an interval is asked, it is one
        alt = parse_answer("x in " + bracket.group(0).strip())
        if alt is not None and alt.kind == "interval":
            student = alt
    if _numeric(kans) and not _numeric(student) and (bare := strip_units(resp.final_answer or "")) is not None:
        # '12 m^2' against a plain-number key: the letters are a unit, not a variable
        alt = parse_answer(bare)
        if _numeric(alt):
            student, detail["final_parsed"], detail["unit_removed"] = alt, True, True
    detail["key_trusted"] = key.verified

    steps = resp.steps
    stepvals, seen_vals = [], set()
    for i, a in _step_values(steps):  # 'x = ...' repeated forty times is one value to compare, not forty
        sig = (a.kind, str(a.value))
        if sig not in seen_vals and len(seen_vals) < MAX_STEP_VALUES:
            seen_vals.add(sig)
            stepvals.append((i, a))
    inter = [k for k in part.answer_keys if k.role == "intermediate" and k.verified]
    hits = []
    for k in inter:
        ka = parse_answer(k.answer)
        seen = ka is not None and any(equivalent(sa, ka) for _, sa in stepvals)
        if seen and not any(equivalent(ka, parse_answer(h.answer)) for h in hits):
            hits.append(k)
    if hits and _scattershot(steps):
        # a list of candidate values is not a method: credit would go to whoever lists the most guesses
        detail["review"] = "the working lists several candidate values rather than a method; method marks need the teacher"
        detail["listed_values_matched"] = [k.answer for k in hits]
        hits = []
    detail["method_evidence"] = [k.answer for k in hits]
    bad_step = _first_inconsistent_step(steps)
    if bad_step is not None:
        detail["first_inconsistent_step"] = bad_step
        diags.append({"category": "invalid_step", "explanation": f"Working line {bad_step} states an equality that does not hold.",
                      "confidence": "medium", "step": bad_step, "nodes": nodes})

    demand_keys = [k for k in part.answer_keys if k.verified and k.params.get("demand")]
    if demand_keys and key.verified and part.marks > 1 and value_pair_request(part.text) \
            and not _unit_mismatch(resp.final_answer, f"{question.context_text} {part.text}", part.text) \
            and (cov := _covers_demands(resp.final_answer or "", [key, *demand_keys])) is not None:
        # both values a two-value part asks for, each verified (stated key + independent solver), and nothing else
        detail.update(final_parsed=True, final_correct=True, demands_covered=cov)
        awarded = part.marks
        if part.marks >= 3 and not hits:
            awarded = 1
            detail["review"] = "working required for method marks; none matched a verified intermediate"
            detail["pending_teacher_marks"] = part.marks - awarded
        return awarded, "symbolic_equivalence", detail, diags

    from_sentence = False
    named = _named_list(resp.final_answer or "", key, part) if student is None else None
    if named is not None:
        # "u1' = -sin(2x), u2' = -4sin(x)cos^3(x)" for a key on u2': that value is graded; every other value given
        # must equal a verified value of this part, or the part goes to the teacher below
        student, others_ok = named
        detail["final_parsed"], detail["named_values"] = True, True
        if not others_ok:
            detail["reason"] = "several named values were given; the keyed one is graded, the others are not all verified"
            detail["pending_teacher_marks"] = part.marks
            return 0, "abstained", detail, diags
    if student is None and (hr := answer_head(resp.final_answer or "")) is not None:
        # 'Smallest p = 4 - 2sqrt(2) ≈ 1.17 kW': read the value the sentence opens with. Read this way an answer can
        # earn the mark, but a mismatch is never marked wrong (the reading may have picked the wrong piece).
        head, rest = hr
        alt = parse_answer(head)
        name = _lhs_name(key.answer)
        clash = name and any(not _safe_equiv(parse_answer(v), kans)
                             for v in re.findall(rf"(?<![A-Za-z]){re.escape(name)}\s*=(?!=)\s*([^,;()]+)", rest))
        if alt is not None and not clash:
            student, from_sentence = alt, True
            detail["final_parsed"], detail["read_from_sentence"] = True, head
    if student is None:
        awarded = min(len(hits), part.marks - 1) if hits and key.verified else 0
        # the final mark is not lost: the machine cannot read it, so the teacher marks it
        detail["pending_teacher_marks"] = part.marks - awarded
        return awarded, ("rubric_step" if awarded else "abstained"), {**detail, "reason": "final answer unreadable"}, diags

    if pure_judgement(part.text):
        # 'Assess this claim quantitatively': the answer is a conclusion. The stated value may be the quantity the
        # conclusion rejects (seed 440 B3e keys the saving that 'disappears'), so no value can be marked either way.
        detail["reason"] = "the part asks for a judgement; a value alone cannot be marked"
        detail["matches_stated_value"] = bool(equivalent(student, kans))
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags

    correct = equivalent(student, kans)
    repeats = kans.kind == "set" and len({str(v) for v in kans.value}) < len(kans.value)
    if correct and (ordered_part(part) or repeats) and student.kind == "set" and kans.kind == "set":
        # a key that repeats a value ('-4/3, 4/3, -4/3') is a sequence, not a set
        # "successive displacements", "in order": the same values in another order are not the answer
        correct = len(student.value) == len(kans.value) and all(
            _safe_equiv(Answer("expr", a, student.decimals), Answer("expr", b)) for a, b in zip(student.value, kans.value, strict=True))
    places = required_places(part.text)
    if correct and places is None and student.decimals is not None and student.decimals < 2 \
            and not _safe_equiv(Answer(student.kind, student.value, 2), kans):
        # '0.5' for 32/65, '2.3' for 4sqrt(3)/3: with no precision asked, one decimal place is too coarse to show the value
        diags.append({"category": "arithmetic_or_rounding", "explanation": "The answer is rounded to one decimal place "
                      "or fewer; give the exact value or at least two decimal places.", "confidence": "medium", "nodes": nodes})
        correct = False
    if not correct and places == 0 and student.kind == "expr" and kans.kind == "expr" and student.decimals is None \
            and getattr(student.value, "is_Integer", False):
        # '312' for 1561/5 when the nearest whole number is asked: the integer is a rounded value
        correct = _safe_equiv(Answer("expr", student.value, 0), kans)
    if correct and places is not None and student.decimals is not None and student.decimals < places:
        # '3.9' when the question asks for two decimal places: the value is not given as asked
        diags.append({"category": "arithmetic_or_rounding", "explanation": f"The answer is rounded to {student.decimals} decimal "
                      f"place(s); the question asks for {places}.", "confidence": "high", "nodes": nodes})
        correct = False
    exact_needed = bool(re.search(r"\bexact", part.text, re.IGNORECASE))
    if correct and places is None and student.decimals is not None and not exact_needed \
            and not APPROX_REQUEST.search(f"{part.text} {question.context_text}") \
            and not _exactly_equal(student, kans, detail.get("read_from_sentence") or resp.final_answer):
        # the paper's rule: 'Give exact values unless an approximation is requested'. '0.4' for 32/81 is a rounding
        diags.append({"category": "exact_answer_required", "explanation": "Exact values are required unless an "
                      "approximation is asked for; a rounded decimal was given.", "confidence": "high", "nodes": nodes})
        correct = False
    if correct and exact_needed and student.decimals is not None:
        diags.append({"category": "exact_answer_required", "explanation": "An exact value was required; a decimal was given.",
                      "confidence": "high", "nodes": nodes})
        correct = False
    method = "numeric_tolerance" if student.decimals is not None else "symbolic_equivalence"
    detail["final_correct"] = correct
    if not correct and student.kind == "expr" and kans.kind == "expr" and _in_terms_of_givens(student, kans, question, part):
        # 't = T/4^(1/3)' when T was found earlier: right or wrong depends on that value, which a person substitutes
        detail["reason"] = "the answer is in terms of a quantity the question names, not a number; the teacher substitutes it"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    if not correct and (given := _substituted_given(student, kans, question, part)):
        detail["reason"] = f"the key is in terms of {given}, and the answer puts a value in its place; the teacher decides"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    if named is not None and not correct:
        # the other values are verified, the keyed one is not: part of the answer is right, and how the marks divide
        # between the values is the teacher's call
        detail["reason"] = "one named value differs from the key; the others are verified; the teacher divides the marks"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    wrong_unit = _unit_mismatch(resp.final_answer, f"{question.context_text} {part.text}", part.text)
    if correct and wrong_unit:
        # '6 minutes' where the question is in hours, '24 kW' for an amount in kWh
        detail["reason"] = f"the value matches, but its unit ({wrong_unit}) is not the question's; the teacher decides"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    if from_sentence and correct and _claims_more(rest, student):
        # 't=4 with rate 2' when the part also asks for the rate: the value read is right, the rest is unchecked
        detail["reason"] = "the value read from the sentence matches, but the sentence states more; the teacher checks the rest"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    names = [_lhs_name(x) for x in (resp.final_answer, key.answer)]
    if correct and all(names) and names[0] != names[1]:
        # right value for the wrong quantity: 'x = 4' when the asymptote is y = 4
        detail["reason"] = f"the value matches, but it is given for {names[0]} where the key is for {names[1]}; the teacher decides"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    if correct and names[1] is None and (other := _named_for_other(resp.final_answer, question, part)):
        # 't = 24' when the stored energy's maximum is 24: the value is stated for t, the function's argument
        detail["reason"] = f"the value matches, but it is stated for {other}, not for the quantity asked; the teacher decides"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    if not correct and key.verified and names[1] and _named_value(resp.final_answer, names[1], kans):
        # 't=4, rate = pi/4' when the key is t = 4: the key's quantity is right, the rest is not keyed
        detail["reason"] = f"the answer gives {names[1]} correctly together with other values; the teacher decides"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    if not correct and key.verified and not exact_needed:
        alt = next((a for a in alternative_readings(resp.final_answer or "") if equivalent(parse_answer(a), kans)), None)
        if alt is not None:
            # 'e^2x', '1/2sqrt(x)', 'x-1/x+2': read literally it is wrong, read as many students mean it, it is right
            detail["reason"] = "the notation can be read two ways and one of them is the key; the teacher decides"
            detail["alternative_reading"] = alt
            awarded = min(len(hits), part.marks - 1)
            detail["pending_teacher_marks"] = part.marks - awarded
            return awarded, "abstained", detail, diags

    if not key.verified:
        detail["reason"] = "untrusted_key: rubric result not cross-checked by NEXUS"
        return 0, "abstained", detail, diags

    if correct:
        pl = [re.match(r"^\s*(Pr\([^()]*\))\s*=", x or "") for x in (resp.final_answer, key.answer)]
        if all(pl) and re.sub(r"\s", "", pl[0].group(1)) != re.sub(r"\s", "", pl[1].group(1)):
            # right number under the wrong event (Pr(X=2)=4/9 when Pr(X=1) was asked): not shown to be correct
            detail["reason"] = "the value matches, but it is stated for a different event"
            detail["pending_teacher_marks"] = part.marks
            return 0, "abstained", detail, diags
        if part.show_that and not hits and len(steps) < 2:
            detail["reason"] = "show-that needs working"
            return 0, "rubric_step", detail, diags
        awarded = part.marks
        if part.marks > 1 and (MULTI_REQUEST.search(part.text) or multi_demand(part.text)) and not detail.get("named_values"):
            awarded = part.marks - 1
            detail["review"] = "prompt asks for more than the checked result; remaining mark is the teacher's"
        if part.marks > 1 and (WORKING_REQUIRED.search(part.text) or part.marks >= 3) and not hits:
            awarded = min(awarded, 1)
            detail.setdefault("review", "working required for method marks; none matched a verified intermediate")
        if awarded < part.marks:
            detail["pending_teacher_marks"] = part.marks - awarded  # not a deduction: the machine cannot assess these
        return awarded, method, detail, diags

    if from_sentence:
        detail.setdefault("reason", "the answer is a sentence and the value read from it differs from the key; the teacher decides")
        awarded = min(len(hits), part.marks - 1)
        detail["pending_teacher_marks"] = part.marks - awarded
        return awarded, ("rubric_step" if awarded else "abstained"), detail, diags
    if (multi_demand(part.text) and student.kind in ("tuple", "set") and kans.kind == "expr"
            and any(_safe_equiv(Answer("expr", v, student.decimals), kans) for v in student.value)):
        # 'A_max = 20/9; loss = ...' when the part asks for the area and the loss: the keyed value is among them
        detail["reason"] = "the part asks for several things and the keyed value is among those given; the teacher checks the rest"
        detail["pending_teacher_marks"] = part.marks - min(len(hits), part.marks - 1)
        return min(len(hits), part.marks - 1), ("rubric_step" if hits else "abstained"), detail, diags
    if multi_demand(part.text) and not same_target(resp.final_answer, key.answer, student, kans) and (
            not (vals := rubric_values(part)) or any(_safe_equiv(student, v) for v in vals)):
        # The stated key is one of several things this part asks for (e.g. the time of a maximum when the maximum itself is
        # also asked), and the answer is something the marking criteria state, or they state nothing readable. Such a
        # student is not shown to be wrong: no mark, no diagnosis; the teacher decides. An answer that matches nothing
        # the criteria state is still marked and diagnosed below.
        detail["reason"] = "answer differs from the one checked result, but the part asks for more than that result"
        detail["pending_teacher_marks"] = part.marks
        return 0, "abstained", detail, diags
    cat, why, conf = _diagnose_value(student, kans, part)
    diags.append({"category": cat, "explanation": why, "confidence": conf, "nodes": nodes,
                  "step": bad_step if bad_step is not None else (steps[-1].index if steps else None)})
    awarded = min(len(hits), max(part.marks - 1, 0))
    if "listed_values_matched" in detail and part.marks > 1:
        detail["pending_teacher_marks"] = part.marks - 1  # the method marks the listed values might have earned
    return awarded, ("rubric_step" if awarded else method), detail, diags


def grade_submission(store_questions, sub: M.StudentSubmission, engine: str = GRADER):
    """Returns (MarkingEvidence list, ErrorDiagnosis list) for every part of the assessment.

    A part with no response gets a `not_attempted` record, so every mark ends up in exactly one state."""
    parts = {p.id: (q, p) for q in store_questions for p in q.parts}
    given = {r.part_id: r for r in sub.responses}
    evid, diag = [], []
    started = time.monotonic()
    for pid, (q, p) in parts.items():
        r = given.get(pid)
        if r is None:
            awarded, method, detail, ds = 0, "not_attempted", {"grader": GRADER, "reason": "no response"}, []
        elif time.monotonic() - started > GRADE_BUDGET_S:
            # one submission must not hold the grader: whatever is left goes to the teacher, unmarked
            awarded, method, ds = 0, "abstained", []
            detail = {"grader": GRADER, "reason": "grading time limit for this submission reached; the teacher marks this part",
                      "pending_teacher_marks": p.marks}
        else:
            try:
                awarded, method, detail, ds = grade_part(q, p, r)
            except Exception as e:
                log.exception("grading %s failed", p.id)
                awarded, method, ds = 0, "abstained", []
                detail = {"grader": GRADER, "reason": f"the grader could not process this response ({type(e).__name__}); "
                          "the teacher marks it", "pending_teacher_marks": p.marks}
        eid = f"{sub.id}:{p.id}:m"
        evid.append(M.MarkingEvidence(id=eid, school_id=sub.school_id, submission_id=sub.id, part_id=p.id,
                                      awarded=float(awarded), available=p.marks, method=method, detail=detail, engine=engine))
        for i, d in enumerate(ds):
            diag.append(M.ErrorDiagnosis(id=f"{sub.id}:{p.id}:d{i}", school_id=sub.school_id, submission_id=sub.id, part_id=p.id,
                                         category=d["category"], step_index=d.get("step"), curriculum_nodes=tuple(d.get("nodes") or ()),
                                         explanation=d["explanation"], confidence=d["confidence"], evidence=(eid,)))
    return evid, diag

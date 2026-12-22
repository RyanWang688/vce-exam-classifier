"""Parse and compare mathematical answers (student text, rubric math, engine results).

Accepts plain text, light LaTeX and Typst math. Returns None (abstain) rather than guessing:
anything with an unknown function, an integral sign, or several named assignments that
cannot be lined up is left to the teacher.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fractions import Fraction

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

TRANSFORMS = (*standard_transformations, implicit_multiplication_application, convert_xor)
FUNCS = {"sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "exp": sp.exp, "log": sp.log, "ln": sp.log, "sqrt": sp.sqrt,
         "e": sp.E, "pi": sp.pi, "E": sp.E, "abs": sp.Abs}
ALLOWED_FUNCS = {sp.sin, sp.cos, sp.tan, sp.exp, sp.log, sp.Abs}


@dataclass(frozen=True)
class Answer:
    kind: str  # expr | set | interval | tuple
    value: object
    decimals: int | None = None  # smallest number of decimal places the writer used (None = exact)


def _latex_lite(t: str) -> str:
    t = t.replace("\\left", "").replace("\\right", "").replace("\\,", " ").replace("\\cdot", "*").replace("\\times", "*")
    for _ in range(4):
        t = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", t)
        t = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", t)
    t = re.sub(r"\^\{([^{}]*)\}", r"^(\1)", t)
    t = t.replace("\\pi", "pi").replace("\\ln", "ln").replace("\\sin", "sin").replace("\\cos", "cos").replace("\\tan", "tan")
    t = t.replace("\\infty", "oo").replace("\\in", " in ").replace("\\leq", "<=").replace("\\geq", ">=").replace("\\le", "<=").replace("\\ge", ">=")
    t = t.replace("\\{", "{").replace("\\}", "}")
    return t.replace("\\", " ")


# Unit words that are never a product of variables in a VCE answer. Single-letter units (m, s, h, g, L) are
# stripped only by `strip_units`, which the grader uses when the key is a plain number.
UNIT_WORDS = (r"(?:minutes?|mins?|hours?|hrs?|seconds?|secs?|days?|weeks?|months?|years?|metres?|meters?|centimetres?|"
              r"centimeters?|millimetres?|kilometres?|kilometers?|cm|mm|km|kg|kWh|kW|litres?|liters?|mL|ml|"
              r"(?:square |sq\.? |cubic )?units?|degrees?|dollars?|cents?|people|students|items|kilograms?|grams?|kilowatt-hours?|kilowatts?|watts?|times?)")
_UNIT_ONE = UNIT_WORDS + r"(?:\s*(?:\^\s*[23]|[²³]|squared|cubed))?"
_UNIT_COMPOUND = _UNIT_ONE + r"(?:\s*(?:/|\bper\b)\s*" + _UNIT_ONE + r")?"  # 'kg per minute squared', 'litres/minute'
_UNIT_TAIL = re.compile(r"(?<=[\w)\s])\s+(?:\(\s*" + _UNIT_COMPOUND + r"\s*\)|" + _UNIT_COMPOUND + r")\s*\.?\s*$|"
                        r"(?<=[\d)])(?:\(\s*" + _UNIT_COMPOUND + r"\s*\)|" + _UNIT_COMPOUND + r")\s*\.?\s*$", re.IGNORECASE)
_SHORT_UNIT_TAIL = re.compile(r"(?<=[\d)])\s*(?:m|s|h|g|L)(?:\s*(?:\^\s*[23]|[²³]))?\s*\.?\s*$")
# a leading 'approximately' / '≈' says the value is rounded; the decimal policy already allows for that
_APPROX = re.compile(r"^\s*(?:≈|~|approx(?:imately|\.)?|about|roughly)\s*", re.IGNORECASE)


_ALTERNATIVES = (
    (re.compile(r"e\^\s*(-?\d*\.?\d*[a-z]\w*|-?\d+(?:\.\d+)?[a-z]\w*)"), r"e^(\1)"),  # 'e^2x' written for e^(2x)
    (re.compile(r"(?<![a-z^_])([a-z])(\d)(?![\d.])"), r"\1^\2"),  # 'x2' written for x^2
    (re.compile(r"(\d+(?:\.\d+)?)\s*/\s*(\d*\s*(?:sqrt\s*\([^()]*\)|√\s*\w+|[a-z](?:\^\w+)?))"), r"\1/(\2)"),  # '1/2sqrt(x)', '1/2x'
    (re.compile(r"^\s*([^/()]*[+-][^/()]*)/([^/()]*)\s*$"), r"(\1)/(\2)"),  # 'x-1/x+2' written for (x-1)/(x+2)
    (re.compile(r"^\s*([^/()]*)/([^/()]*[+-][^/()]*)\s*$"), r"(\1)/(\2)"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*°"), r"(\1*pi/180)"),  # degrees for a radian key
    (re.compile(r"\s*(?:\+\s*[cC]|d[a-z])\s*$"), ""),  # '+ c' on an antiderivative, a trailing 'dx'
    # a clock time for 'hours after midnight': '8am' -> 8, '2:30 pm' -> 14.5
    (re.compile(r"^\s*(\d{1,2})(?::(\d\d))?\s*([ap])\.?\s*m\.?\s*$", re.IGNORECASE),
     lambda m: str((int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)) + int(m.group(2) or 0) / 60)),
    (re.compile(r"^\s*(?:from\s+)?([^\s,]+)\s+to\s+([^\s,]+)(?:\s+[A-Za-z]+)?\s*$", re.IGNORECASE), r"[\1, \2]"),  # '4 to 8 hours'
    (re.compile(r"^\s*(?:at\s+)?(\d{1,2}):(\d\d)\s*(?:hrs?|h)?\s*$", re.IGNORECASE),  # '06:00', 'at 14:30'
     lambda m: str(int(m.group(1)) + int(m.group(2)) / 60)),
)


def alternative_readings(text: str) -> list[str]:
    """Other ways a reader could take the same writing. Used only to send a mismatch to the teacher instead of
    marking it wrong; an alternative reading never earns a mark by itself."""
    out = []
    for pat, rep in _ALTERNATIVES:
        alt = pat.sub(rep, text)
        if alt != text and alt not in out:
            out.append(alt)
    return out


# a trailing remark in brackets made of words: 'y = 4 (horizontal asymptote)', '1/32 (i.e. k)', '0.395 (approx)'
_REMARK_TAIL = re.compile(r"\s*\(([^()]*)\)\s*$")
# a leading label: 'domain x > 4', 'Dom: x>4', 'value 3', 'asymptote y = 4', 'max: 24'
_LABEL_HEAD = re.compile(r"^\s*(?:(?:the\s+)?(?:domain|dom|range|ran|value|answer|ans|asymptote|maximum|minimum|max|min|area|"
                         r"total|probability|prob|gradient|solution|solutions|result)\b\s*(?:is\b)?\s*:?|[A-Za-z][\w ]{0,20}:)\s*",
                         re.IGNORECASE)
# a compound unit: '4 L/min', '3.86 litres per minute', '0.785 m/h', '4 L min^-1' (stripped only for a plain-number key)
_COMPOUND_UNIT_TAIL = re.compile(r"(?<=[\d)])\s*[A-Za-z]{1,12}(?:-[A-Za-z]{1,8})?(?:\^-?\d|[²³])?\s*(?:/|\bper\b|\s)\s*"
                                 r"[A-Za-z]{1,8}(?:\^-?\d|[²³])?\s*\.?\s*$")


# A hedge or a second answer written in words: '(or perhaps four)', ', or possibly five', '(not t = 4)', '(or later)'.
HEDGE = re.compile(r"\b(?:or|maybe|perhaps|possibly|probably|unless|otherwise|either|alternatively|might|could|not|nor|else|"
                   r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
                   r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|hundred|half|halves|thirds?|quarters?|once|twice)\b",
                   re.IGNORECASE)


def _restates(head: str, remark: str) -> bool:
    """'(i.e. 1/32)', '(that is, k = 2)': the remark states the same value as the answer before it."""
    body = re.sub(r"^\s*(?:i\.?\s*e\.?|e\.?\s*g\.?|that is|so|which is|giving)\s*,?\s*", "", remark, flags=re.IGNORECASE)
    a, b = parse_answer(head), parse_answer(body)
    try:
        return a is not None and b is not None and bool(equivalent(a, b))
    except Exception:  # noqa: BLE001 - an unreadable restatement is not a restatement
        return False


def _remark(text: str) -> bool:
    if HEDGE.search(text):
        return False  # not a harmless remark: it hedges or states another value, so a person reads the answer
    if re.match(r"^\s*(?:i\.?\s*e\.?|e\.?\s*g\.?)\s", text, re.IGNORECASE):
        return True  # '(i.e. 1/32)' restates the value
    words = re.findall(r"[A-Za-z]{2,}", text)
    return any(w.lower() not in _MATH_WORDS for w in words)


_VULGAR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅕": "1/5", "⅙": "1/6", "⅛": "1/8"}
# a note after the answer: '-0.039 (3 dp)', '2.31 (correct to 2 decimal places)', '0.25 (approx)'
_NOTE_TAIL = re.compile(r"\s*\(\s*(?:correct\s+)?(?:to\s+)?(?:\d+\s*)?(?:dp|d\.\s*p\.?|decimal places?|sf|s\.\s*f\.?|"
                        r"sig\.?\s*figs?\.?|significant figures?|approx\.?|approximately|exact)\s*\)\s*$", re.IGNORECASE)
# unit words before a separator: 't=1 seconds and t=4 seconds'
_UNIT_MID = re.compile(r"(?<=[\d)])\s*" + UNIT_WORDS + r"(?:\s*(?:\^\s*[23]|[²³]))?(?=\s*(?:[,;]|\band\b|\bor\b))",
                       re.IGNORECASE)
_SHORT_UNIT_MID = re.compile(r"(?<=[\d)])\s*(?:m|s|h|g|L)(?:\s*(?:\^\s*[23]|[²³]))?(?=\s*(?:[,;]|\band\b|\bor\b))")
# a mixed number as one item of a list: '-1 5/6, 4.5' is -11/6 and 9/2, not -5/6
_MIXED_ITEM = re.compile(r"(^|[,;])(\s*)(-?)(\d+)\s+(\d+)\s*/\s*(\d+)(?=\s*(?:[,;]|$))")


_QUALIFIER = re.compile(r"\s*;|,\s+(?=[A-Za-z])|\s*[≈~]|\s+(?:approx\.?|approximately|about|roughly|i\.e\.?|at|occurring|occurs|"
                        r"when|which|so|since|because|where|giving|attained|reached|with)\b|\s+\((?=[^()]*[A-Za-z]{2,})|\.\s+[A-Z]",
                        re.IGNORECASE)
_LEADING_WORDS = re.compile(r"^\s*(?:(?!(?:sin|cos|tan|ln|log|exp|sqrt|pi)\b)[A-Za-z]{2,}\s+){1,4}"
                            r"(?=[-+\d(√.]|sqrt|pi\b|[A-Za-z](?:\([^()]*\))?\s*(?:=|<|>|≤|≥))")


def answer_head(text: str) -> tuple[str, str] | None:
    """A final answer written as a sentence: the value it opens with, and the rest. 'Smallest p = 4 - 2sqrt(2)
    ≈ 1.17 kW' -> ('p = 4 - 2sqrt(2)', '≈ 1.17 kW'); 'Safe interval 16/3 <= t <= 32/3, i.e. 5:20am to 10:40am' ->
    ('16/3 <= t <= 32/3', ...). None if there is nothing to take off."""
    t = (text or "").strip()
    m = _QUALIFIER.search(t)
    head, rest = (t[:m.start()], t[m.start():]) if m and m.start() > 0 else (t, "")
    lead = _LEADING_WORDS.match(head)
    if lead and (HEDGE.search(lead.group(0)) or re.search(r"\b(?:least|most|more|less|than|over|under|nearly|almost|around|"
                                                          r"between|within|up|roughly|about|approx\w*)\b", lead.group(0), re.IGNORECASE)):
        return None  # 'at least 2', 'about 3': not a committed value
    head = _LEADING_WORDS.sub("", head, count=1).strip()
    return (head, rest) if head and head != t else None


def strip_units(text: str) -> str | None:
    """The answer without a trailing unit, including single-letter ones ('12 m^2', '3.5 s'); None if it has none."""
    t = _SHORT_UNIT_MID.sub("", _UNIT_MID.sub("", text))
    t = _UNIT_TAIL.sub("", t)
    t = _COMPOUND_UNIT_TAIL.sub("", t)
    t = _SHORT_UNIT_TAIL.sub("", t)
    return t.strip() if t.strip() and t != text else None


def _typst(t: str) -> str:
    t = t.replace("–", "-").replace("—", "-")  # an en or em dash typed as a minus sign
    # VCE writes the natural logarithm log_e: 'log_e(3)', 'loge 3', 'log_{e} x', 'log_(e)(x)'
    t = re.sub(r"\blog\s*_?\s*(?:\{\s*e\s*\}|\(\s*e\s*\)|e)(?![a-z])\s*", "ln", t)
    sup = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺ˣⁿᵗʸᵏᵃᵇ", "0123456789-+xntykab")
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺ˣⁿᵗʸᵏᵃᵇ]+", lambda m: "^" + (d if len(d := m.group(0).translate(sup)) == 1 else f"({d})"),
               t)  # 'cos³x' as before ('cos^3x'); 'T⁻¹', 'e⁻²ˣ' grouped
    t = re.sub(r"∛\s*(\([^()]*\)|[\w.]+)", r"(\1)^(1/3)", t)  # cube root
    t = re.sub(r"∜\s*(\([^()]*\)|[\w.]+)", r"(\1)^(1/4)", t)
    for ch, fr in _VULGAR.items():
        t = re.sub(r"(\d)\s*" + ch, r"(\1+" + fr + ")", t)  # '2½' is 5/2
        t = t.replace(ch, "(" + fr + ")")
    t = re.sub(r"\s*≈\s*", "=", _APPROX.sub("", t))
    t = t.replace("dif ", "d").replace("quad", ",").replace("≤", "<=").replace("≥", ">=").replace("∈", " in ").replace("−", "-")
    t = t.replace("×", "*").replace("·", "*").replace("π", "pi").replace("√", "sqrt").replace("∞", "oo")
    t = re.sub(r"\b(?:infinity|inf)\b", "oo", t, flags=re.IGNORECASE)
    # a function name glued to what precedes it ('3cos^3(x)', 'xcos(x)') is a product: separate it, or the parser splits
    # 'xcos' into x*c*o*s
    t = re.sub(r"(?<=[0-9A-Za-z)])(?<!arc)(?=(?:sin|cos|tan|ln|log|exp|sqrt)(?:\b|[\^(]|[a-z0-9]\b))", " ", t)
    t = t.replace("÷", "/")
    t = re.sub(r"\bsqrt\s*(\d+|[a-z])(?![\w(.])", r"sqrt(\1)", t)  # sqrt2, sqrt x -> sqrt(2), sqrt(x)
    t = re.sub(r"\b(ln|log)\s*(\d+|[a-z])(?![\w(.^])", r"\1(\2)", t)  # ln3, ln x -> ln(3), ln(x)
    # cos^3 (x) -> cos(x)^3; cos^3 x -> cos(x)^3
    t = re.sub(r"\b(sin|cos|tan)\^(\d+)\s*\(([^()]*)\)", r"(\1(\3))^\2", t)
    t = re.sub(r"\b(sin|cos|tan)\^(\d+)\s*([a-z0-9])(?![\w(])", r"(\1(\3))^\2", t)
    t = re.sub(r"\b(sin|cos|tan)\s*([a-z0-9])(?![\w(])", r"\1(\2)", t)  # "cos x", "cosx" -> cos(x); not "cost(x)"
    return t


def _decimals(t: str) -> int | None:
    ds = [len(m) for m in re.findall(r"\d\.(\d+)", t)]
    return min(ds) if ds else None


MAX_INPUT = 400  # characters; no VCE answer comes near it
MAX_DEPTH = 12  # bracket nesting
MAX_EXPONENT = 100  # |numeric exponent|; 2^64 and e^(-50) are fine, 9^(9^9) and (x+1)^5000 are not
MAX_SYMBOLIC_EXPONENT = 20  # a power of an expression in variables: VCE never needs more than this
MAX_DIGITS = 60


def _depth(t: str) -> int:
    d = m = 0
    for ch in t:
        if ch in "([{":
            d += 1
            m = max(m, d)
        elif ch in ")]}":
            d -= 1
    return m


MAX_TOWER = 3  # exponentials nested in exponents: e^(e^x) occurs; e^(e^(e^(e^x))) only stalls numeric checks


def _tower(n) -> int:
    if isinstance(n, sp.Pow):
        return max(_tower(n.args[0]), 1 + _tower(n.args[1]))
    if isinstance(n, sp.Function) and n.func is sp.exp:
        return 1 + _tower(n.args[0])
    return max((_tower(a) for a in n.args), default=0)


def _bounded(e) -> bool:
    """Check an unevaluated expression before evaluating it: evaluating '9^9^9^9', '(x+1)^5000' or '99999999999!'
    takes unbounded time and memory in the grading process (a single student answer could stall the server)."""
    if _tower(e) > MAX_TOWER:
        return False
    stack = [e]
    while stack:
        n = stack.pop()
        if isinstance(n, sp.Integer) and len(str(abs(int(n)))) > MAX_DIGITS:
            return False
        if isinstance(n, sp.Function) and n.func not in ALLOWED_FUNCS and n.func is not sp.Abs:
            return False  # factorial, gamma, ... never needed, and their evaluation is unbounded
        if isinstance(n, (sp.Pow, sp.exp)) or (isinstance(n, sp.Function) and n.func is sp.exp):
            ex = n.args[0] if not isinstance(n, sp.Pow) else n.args[1]
            if ex.is_number:
                if not _bounded(ex):
                    return False
                try:
                    v = complex(sp.N(ex, 15))
                except (OverflowError, TypeError, ValueError, ZeroDivisionError):
                    return False
                symbolic_base = isinstance(n, sp.Pow) and bool(n.args[0].free_symbols)
                if abs(v) > (MAX_SYMBOLIC_EXPONENT if symbolic_base else MAX_EXPONENT):
                    return False  # (x+y+z+1)^100 is cheap to write and very slow to simplify
        stack.extend(n.args)
    return True


def _expr(t: str):
    t = t.strip().rstrip(".").strip()
    if not t or re.search(r"integral|\\int|∫|lim", t):
        return None
    if len(t) > MAX_INPUT or _depth(t) > MAX_DEPTH:
        return None
    # small factorials ('4!', '5!/(2!3!)') are computed here; any other '!' is refused (its evaluation is unbounded)
    t = re.sub(r"(?<![\w.])(\d{1,2})!", lambda m: f"({math.factorial(int(m.group(1)))})" if int(m.group(1)) <= 20 else m.group(0), t)
    if "!" in t:
        return None
    if re.search(r"(?<![A-Za-z])[fghuvFGHUV]'*\s*\(", t) or "'" in t:
        return None  # named function application (u(x), f'(x)) is not a product: abstain
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)  # 1,000 -> 1000
    known = {"sin", "cos", "tan", "ln", "log", "exp", "sqrt", "pi", "abs", "oo", "Abs"}
    if any(w not in known for w in re.findall(r"[A-Za-z]{3,}", t)):
        return None  # an unknown word (arcsin, 'answer', ...) would be split into a product of letters
    if _SHORT_WORD.search(t):
        return None  # 'at t = 3' is a*t*t: a short English word is not a product of two letters either
    try:
        raw = parse_expr(t, local_dict=dict(FUNCS), transformations=TRANSFORMS, evaluate=False)
        if not _bounded(raw):
            return None
        e = parse_expr(t, local_dict=dict(FUNCS), transformations=TRANSFORMS, evaluate=True)
    except Exception:  # noqa: BLE001 - sympy raises many types; any failure means abstain
        return None
    if not isinstance(e, sp.Expr):
        return None
    for f in e.atoms(sp.Function):
        if f.func not in ALLOWED_FUNCS and not isinstance(f, sp.Abs):
            return None
    for s in e.free_symbols:
        if len(s.name) > 1:
            return None
    named = {"sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "ln": sp.log, "log": sp.log, "exp": sp.exp}
    for word, fn in named.items():  # a function the writer named must survive parsing (never read 'cos' as c*o*s)
        if (e.free_symbols and re.search(rf"(?<![a-z]){word}(?![a-z])", t) and not e.has(fn)
                and not (fn is sp.exp and e.has(sp.E))):
            return None
    return e


def _strip_lhs(t: str) -> str:
    """'Pr(X=1)=1/4' -> '1/4'; 'k = 2/5' -> '2/5' (rightmost '=' outside brackets)."""
    depth, cut = 0, -1
    for i, ch in enumerate(t):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "=" and depth == 0 and t[i - 1:i] not in ("<", ">", "!") and t[i + 1:i + 2] != "=":
            cut = i
    if cut < 0:
        return t
    for seg in _top_level_split(t[:cut], "="):
        if not _lhs_ok(seg):
            return ""  # 'rate 3pi/2 at t=3' is a sentence, not 'something = 3': unreadable, so a person reads it
        if len(_top_level_split(seg, ",")) > 1 or ";" in seg:
            return ""  # "u1' = -2sin(2x), u2' = ...": several values, not the last one alone
    return t[cut + 1:]


_SHORT_WORD = re.compile(r"(?<![A-Za-z_^'])(?:at|is|so|if|to|be|by|on|of|as|it|we|an|am|pm|do|no|up|my|or)(?=\s|$|[,;.])",
                         re.IGNORECASE)
_MATH_WORDS = {"sin", "cos", "tan", "ln", "log", "exp", "sqrt", "pi", "pr", "var", "sd", "oo", "infinity", "inf", "lambda", "mu", "sigma",
               "theta", "alpha", "beta", "arcsin", "arccos", "arctan", "abs"}
_NAME = re.compile(r"^\s*(?:[A-Za-z][A-Za-z0-9_']*\s*'*(?:\s*\([^()]*\))?|d\w*\s*/\s*d\w+|d\s*/\s*d\w+(?:\s*\([^()]*\))?)\s*$")


def _lhs_ok(seg: str) -> bool:
    """A left-hand side is a name ('k', 'Total', "f'(x)", 'Pr(X=1)', 'dy/dx') or an expression whose words are all
    mathematical. Words next to values ('rate 3pi/2 at t') make it a sentence."""
    if _NAME.match(seg):
        return True
    return all(w.lower() in _MATH_WORDS for w in re.findall(r"[A-Za-z]{2,}", seg))


def _top_level_split(t: str, sep: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for i, ch in enumerate(t):
        depth += ch in "([{"
        depth -= ch in ")]}"
        if ch == sep and depth == 0 and t[i - 1:i] not in ("<", ">", "!") and t[i + 1:i + 2] != "=":
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [*out, cur]


_REL = r"(<=|>=|<|>)"
_FLIP = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}


def _one_sided(piece: str):
    """'x > a' or 'a < x' -> (var, op normalised so the variable is on the left, value text); else None."""
    m = re.match(rf"^\s*([a-zA-Z])\s*{_REL}\s*(.+?)\s*$", piece)
    if m and not re.search(_REL, m.group(3)):
        return m.group(1), m.group(2), m.group(3)
    m = re.match(rf"^\s*(.+?)\s*{_REL}\s*([a-zA-Z])\s*$", piece)
    if m and not re.search(_REL, m.group(1)):
        return m.group(3), _FLIP[m.group(2)], m.group(1)
    return None


def _interval_from(pieces: list[str], dec):
    """One or two one-sided inequalities on the same variable ('t>=1 and t<=4', '3<x') -> interval."""
    sides = [_one_sided(x) for x in pieces]
    if not sides or any(x is None for x in sides) or len({x[0] for x in sides}) != 1 or len(sides) > 2:
        return None
    lo, hi, lo_in, hi_in = -sp.oo, sp.oo, False, False
    for _, op, val in sides:
        v = _expr(val)
        if v is None:
            return None
        if op in (">", ">="):
            if lo != -sp.oo:
                return None
            lo, lo_in = v, op == ">="
        else:
            if hi != sp.oo:
                return None
            hi, hi_in = v, op == "<="
    return Answer("interval", (lo, hi, lo_in, hi_in), dec)


def _interval_notation(t: str):
    """'x in [a, b)' or '(a, b]' -> (open, a, b, close), with endpoints that may contain brackets ('sqrt(2)',
    'log(3)'): split at the one comma outside nested brackets. None if it is not of that shape."""
    m = re.match(r"^\s*(?:[a-zA-Z]\s*\bin\s*)?([\[\(])(.*)([\]\)])\s*$", t)
    if not m:
        return None
    inner, depth, cuts = m.group(2), 0, []
    for i, ch in enumerate(inner):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return None  # '(1, 2) + (3, 4)': the outer brackets do not enclose the whole
        elif ch == "," and depth == 0:
            cuts.append(i)
    if depth != 0 or len(cuts) != 1:
        return None
    lo, hi = inner[: cuts[0]].strip(), inner[cuts[0] + 1 :].strip()
    return (m.group(1), lo, hi, m.group(3)) if lo and hi else None


# An exact value followed by its decimal approximation: '1/4 (0.25)', '4 - 2sqrt(2) hours ≈ 1.17 h', 'sqrt(3) approx 1.73'.
_APPROX_NOTE = re.compile(r"^(?P<head>.*?\S)\s*(?:\(\s*(?:≈|~|approx(?:imately|\.)?|about)?\s*(?P<a>-?\d*\.\d+|-?\d+)\s*"
                          r"(?:[A-Za-z]+(?:\s*/\s*[A-Za-z]+)?\s*)?\)|(?:≈|~|\bapprox(?:imately|\.)?|\babout)\s*"
                          r"(?P<b>-?\d*\.\d+|-?\d+)\s*(?:[A-Za-z]+(?:\s*/\s*[A-Za-z]+)?)?)\s*\.?\s*$", re.IGNORECASE)
_NOTE_FAILED = object()


_BINOM_CALL = re.compile(r"(?<![A-Za-z])(?:C|nCr|binom|ncr)\s*\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)|\(\s*(\d{1,3})\s+choose\s+(\d{1,3})\s*\)",
                         re.IGNORECASE)
_BINOM_INFIX = re.compile(r"(?<![\w.])(\d{1,3})\s*C\s*(\d{1,3})(?![\w.])")


def _binom(m) -> str:
    n, k = (int(g) for g in m.groups() if g is not None)
    return f"({math.comb(n, k)})" if 0 <= k <= n <= 200 else m.group(0)


def _drop_approximation(raw: str):
    """'1/4 (0.25)' -> '1/4'. The note is dropped only when the exact value before it rounds to it; when it does not,
    which of the two the student means cannot be told, so the answer is unreadable (a person reads it). Text with
    no such note is returned unchanged."""
    m = _APPROX_NOTE.match(raw)
    if not m or not re.search(r"[\d)]", m.group("head")) or re.search(r"[,;]", raw):
        return raw
    note = m.group("a") or m.group("b")
    head = parse_answer(m.group("head"))
    if head is None or head.kind != "expr":
        return raw
    try:
        v = complex(sp.N(head.value))
    except (TypeError, ValueError):
        return raw  # a symbolic head ('18/T (about 2)') is not an exact value with an approximation
    if abs(v.imag) > 1e-12:
        return raw
    places = len(note.split(".")[1]) if "." in note else 0
    if abs(v.real - float(note)) <= 0.5 * 10 ** -places + 1e-9:
        return m.group("head")
    return _NOTE_FAILED


_MIXED_NUMBER = re.compile(r"(?:(?<=^)|(?<=[=<>≤≥(\[{,;:+\-−]))(\s*)(\d+)\s+(\d+)\s*/\s*(\d+)"
                           r"(?=\s*(?:$|[,;)\]}<>≤≥=+\-−]|[A-Za-z]{2,}))")


def _mixed(m) -> str:
    """'3 1/4' is three and a quarter. Only a proper fraction after a whole number: '3 5/4' is left as written."""
    lead, whole, num, den = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
    if not 0 < num < den:
        return m.group(0)
    return f"{lead}({whole}+{num}/{den})"


_NUMBER_WORDS = {"zero": 0, "one": 1, "once": 1, "two": 2, "twice": 2, "three": 3, "thrice": 3,
                 "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_WHOLE_NUMBER_WORD = re.compile(r"\s*(zero|one|once|two|twice|three|thrice|four|five|six|seven|eight|nine|ten)"
                                r"(?:\s+times?)?\s*\.?\s*", re.IGNORECASE)


def _parse_answer(text: str | None) -> Answer | None:
    if text is None:
        return None
    raw = str(text).strip()
    if not raw or len(raw) > 2 * MAX_INPUT:
        return None
    raw = re.sub(r"^\$([^$]+)\$$", r"\1", raw).strip()  # inline maths delimiters '$12$'
    word = _WHOLE_NUMBER_WORD.fullmatch(raw)
    if word:  # the whole answer is one number word: 'two', 'twice', 'Three times' (inside a sentence it is a hedge)
        return Answer("expr", sp.Integer(_NUMBER_WORDS[word.group(1).lower()]))
    raw = re.sub(r"\s*\(?\s*\bexact(?:ly)?\b\s*\)?\s*\.?\s*$", "", raw, flags=re.IGNORECASE).strip() or raw  # 'λ = 4 exactly'
    pc = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*%\s*", raw)
    if pc:  # '25%' for a probability of 1/4: the exact decimal it writes, rounded or not
        dec = len(pc.group(1).split(".")[1]) + 2 if "." in pc.group(1) else None
        return Answer("expr", sp.Rational(pc.group(1)) / 100, dec)
    bw = re.fullmatch(r"\s*(?:([A-Za-z])\s+(?:is\s+)?)?between\s+(\S+)\s+and\s+(\S+)\s+(inclusive|exclusive)\s*\.?\s*", raw,
                      re.IGNORECASE)
    if bw:  # 'a between 1 and 3 inclusive': the endpoints are said; without 'inclusive'/'exclusive' a person reads it
        rel = "<=" if bw.group(4).lower() == "inclusive" else "<"
        raw = f"{bw.group(2)} {rel} {bw.group(1) or 'x'} {rel} {bw.group(3)}"
    raw = re.sub(r"(?<=[\d)])\s+[x×]\s+(?=[\d(])", " * ", raw)  # '1 x 2', '3 × (2/3)': a times sign between numbers
    if re.search(r"(?:^|[=<>≤≥(\[{,;:+\-−])\s*\d+\s+\d+\s*/\s*\d+\s*[A-Za-z](?![A-Za-z])", raw):
        return None  # '2 1/2 x': five halves of x, or one x? A person reads it
    raw = _MIXED_NUMBER.sub(_mixed, raw)  # 'x = 3 1/4', '5 1/3 <= t', 't = 5 1/3 hours': 13/4 and 16/3, not 3/4 and 5/3
    if not re.fullmatch(r"\s*C\s*\([^()]*\)\s*", raw):  # a whole answer 'C(3, 1)' may be the point C, not 3C1
        raw = _BINOM_CALL.sub(_binom, raw)  # 'C(3,1)(1/3)', 'nCr(5, 2)', 'binom(4,2)', '(5 choose 2)': the integer
    raw = _BINOM_INFIX.sub(_binom, raw)
    if "≠" in raw or "!=" in raw or "=/=" in raw:
        return None  # 'x = 4 (x ≠ 0)' was read as 4*(x != 0) = 0: a condition is not a value, a person reads it
    raw = _NOTE_TAIL.sub("", raw).strip() or raw  # '(3 dp)' first: it is not an approximation note
    raw = _drop_approximation(raw)
    if raw is _NOTE_FAILED:
        return None
    m = _REMARK_TAIL.search(raw)
    if m and m.start() > 0 and _remark(m.group(1)) and not re.search(r"(?:[<>≤≥=∈]|\bin)\s*$", raw[:m.start()]):
        if not re.search(r"[\d=<>≤≥]", m.group(1)) or _restates(raw[:m.start()], m.group(1)):
            raw = raw[:m.start()].strip()
        else:
            return None  # '(approximately y = 3 - x^2/5)', '(2 if counting the endpoint)': a second answer, read by a person
    raw = _LABEL_HEAD.sub("", raw, count=1).strip() or raw
    raw = re.sub(r"\s+only\s*\.?\s*$", "", raw, flags=re.IGNORECASE).strip() or raw  # 'k = -1 only'
    raw = re.sub(r"\s+for\s+[^,;]*[<>≤≥][^,;]*$", lambda m: m.group(0) if HEDGE.search(m.group(0)) else "",
                 raw).strip() or raw  # '(1-t/8)^2 for 0<=t<=8': the domain (not 'for x > 2 or x = 4')
    dec = _decimals(raw)  # after remarks are removed: '32/81 (approx 0.395)' is exact
    raw = _UNIT_TAIL.sub("", _UNIT_MID.sub("", raw)).strip() or raw  # '12 minutes', 'T = 12 minutes', '20 (square units)'
    raw = _MIXED_ITEM.sub(r"\1\2\3(\4+\5/\6)", raw) if re.search(r"[,;]", raw) else raw
    pm = re.split(r"±|\+/-|\+-(?=\s*[\w(√])", raw)
    if len(pm) == 2 and pm[0].strip() and not re.search(r"[,;]", raw):
        # 'k = ±1', 'x = 2 ± sqrt(3)': the two values
        lhs, _, head = pm[0].rpartition("=")
        name = (lhs + "=") if lhs.strip() else ""
        raw = f"{name}{head}+{pm[1]}, {name}{head}-({pm[1].strip()})" if head.strip() else f"{name}{pm[1]}, {name}-({pm[1].strip()})"
    elif len(pm) == 2 and not pm[0].strip():
        raw = f"{pm[1]}, -({pm[1].strip()})"
    t = _typst(_latex_lite(raw)).strip().rstrip(".")
    m = re.match(r"^\s*(-?)(\d+)\s+(\d+)\s*/\s*(\d+)\s*$", t)  # mixed number '5 1/3' is 16/3, not 5*(1/3)
    if m:
        t = f"{m.group(1)}({m.group(2)}+{m.group(3)}/{m.group(4)})"
    t = t.replace(";", ",")
    t = re.sub(r"\s+(or|and)\s+", ", ", t)
    t = re.sub(r"(?<=[\w)])\s+(?=[A-Za-z]\w*\s*=(?!=))", ", ", t)  # 'A=-1 B=1/3' -> 'A=-1, B=1/3'
    t = re.sub(r",\s*,", ",", t).strip().strip(",")
    pieces = [x for x in t.split(",") if x.strip()]
    lhs = {m.group(1) for x in pieces if (m := re.match(r"^\s*([A-Za-z])\s*=(?!=)", x))}
    if len(pieces) > 1 and len(lhs) == 1 and all(re.match(r"^\s*[A-Za-z]\s*=", x) for x in pieces):
        t = ", ".join(_strip_lhs(x) for x in pieces)
    # several named assignments "A=1/3, B=-1/3" -> tuple in order
    names = re.findall(r"(?:^|,)\s*([A-Za-z]\w*)\s*=", t)
    if len(names) > 1 and len(set(names)) > 1:
        pairs = []
        for x in t.split(","):
            m = re.match(r"^\s*([A-Za-z]\w*)\s*=", x)
            pairs.append((m.group(1) if m else "", _expr(_strip_lhs(x))))
        if any(v is None for _, v in pairs) or len({n for n, _ in pairs}) != len(pairs):
            return None
        return Answer("tuple", tuple(v for _, v in sorted(pairs, key=lambda nv: nv[0])), dec)  # by name: order-free
    # x in {1, 3, 4} | x in [a, b]
    iv = _interval_notation(t)
    # bare "[a, b]", "[a, b)", "(a, b]" are intervals; a bare "(a, b)" stays ambiguous (could be a point)
    if iv and (re.match(r"^\s*[a-zA-Z]\s*\bin\b", t) or iv[0] == "[" or iv[3] == "]" or "oo" in iv[1] or "oo" in iv[2]):
        lo, hi = _expr(iv[1]), _expr(iv[2])
        if lo is None or hi is None:
            return None
        return Answer("interval", (lo, hi, iv[0] == "[", iv[3] == "]"), dec)
    # a < x < b, a <= x <= b, x > a
    m = re.match(r"^\s*(.+?)\s*(>=|>)\s*([a-zA-Z])\s*(>=|>)\s*(.+?)\s*$", t)  # b >= x >= a -> a <= x <= b
    if m:
        t = f"{m.group(5)} {_FLIP[m.group(4)]} {m.group(3)} {_FLIP[m.group(2)]} {m.group(1)}"
    ineq = [x for x in t.split(",") if x.strip()]
    if 1 <= len(ineq) <= 2 and all(re.search(_REL, x) for x in ineq) and not re.search(rf"{_REL}.*{_REL}", t if len(ineq) == 1 else ""):
        iv = _interval_from(ineq, dec)
        if iv is not None:
            return iv
    m = re.match(r"^\s*(.+?)\s*(<=|<)\s*[a-zA-Z]\s*(<=|<)\s*(.+?)\s*$", t)
    if m:
        lo, hi = _expr(m.group(1)), _expr(m.group(4))
        if lo is None or hi is None:
            return None
        return Answer("interval", (lo, hi, m.group(2) == "<=", m.group(3) == "<="), dec)
    m = re.match(r"^\s*[a-zA-Z]\s*(>=|>|<=|<)\s*(.+?)\s*$", t)
    if m:
        v = _expr(m.group(2))
        if v is None:
            return None
        if m.group(1) in (">", ">="):
            return Answer("interval", (v, sp.oo, m.group(1) == ">=", False), dec)
        return Answer("interval", (-sp.oo, v, False, m.group(1) == "<="), dec)
    t = re.sub(r"^\s*[a-zA-Z]\s*\bin\b\s*", "", t)  # 'x in {...}'; \b keeps 'sin(x)' from losing 'sin'
    t = _strip_lhs(t)
    body = t.strip()
    if body.startswith("{") and body.endswith("}") or body.startswith("(") and body.endswith(")") and _wraps(body) and \
            len(_top_split(body[1:-1])) > 1:
        body = body[1:-1]  # '(1/k, -log(k) - 1)': a point whose coordinates contain brackets of their own
    elif body.startswith("(") and body.endswith(",)"):
        body = body[1:-2]
    if len(_top_split(body)) > 1:
        parts = [_expr(_strip_lhs(x)) for x in _top_split(body) if x.strip()]
        if not parts or any(v is None for v in parts):
            return None
        return Answer("set", tuple(parts), dec) if len(parts) > 1 else Answer("expr", parts[0], dec)
    e = _expr(body)
    return Answer("expr", e, dec) if e is not None else None


def _wraps(body: str) -> bool:
    """The first bracket closes at the very end: '(k, log(k))' yes, '(1)(2)' no."""
    depth = 0
    for i, ch in enumerate(body):
        depth += ch in "([{"
        depth -= ch in ")]}"
        if depth == 0:
            return i == len(body) - 1
    return False


def _top_split(body: str) -> list[str]:
    """Split on commas outside any bracket: 'log(2), f(1, 2)' is two items, not three."""
    out, depth, cur = [], 0, ""
    for ch in body:
        depth += ch in "([{"
        depth -= ch in ")]}"
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return [x for x in out if x.strip()]


_SYMBOL_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*|[α-ωΑ-Ω]|°")  # ° stays a symbol: degrees are read further on


def parse_answer(text: str | None) -> Answer | None:
    """The answer a student or key states, or None when it cannot be read with confidence (a person reads it)."""
    a = _parse_answer(text)
    if a is None:
        return None
    vals = [a.value[0], a.value[1]] if a.kind == "interval" else (list(a.value) if a.kind in ("set", "tuple") else [a.value])
    for v in vals:
        for sym in getattr(v, "free_symbols", ()):
            if not _SYMBOL_NAME.fullmatch(str(sym)):
                return None  # 'e⁻²ˣ' read as ˣ*exp(-2): a character the reader does not know became a symbol
    return a


def _num(e):
    try:
        v = complex(sp.N(e, 30))
    except (TypeError, ValueError):
        return None
    return v if abs(v.imag) < 1e-12 else None


def _nonreal(e) -> bool:
    """A finite value with a non-zero imaginary part (not undefined, not infinite)."""
    try:
        v = complex(sp.N(e, 30))
    except (TypeError, ValueError):
        return False
    return abs(v.imag) >= 1e-12 and math.isfinite(abs(v))


def _zero_difference(a, b, vb: complex) -> bool:
    """a - b is zero, judged at 50 significant digits relative to the size of b. Double precision is not enough:
    e^64 - e^5 + 1/7 and e^64 - e^5 agree to every bit of a float."""
    try:
        d = complex(sp.N(a - b, 50))
    except (TypeError, ValueError, OverflowError):
        return False
    return abs(d) <= 1e-30 * max(1.0, abs(vb))


def same_value(a, b, decimals: int | None = None) -> bool:
    """Exact symbolic equality; numeric tolerance only when the writer used decimals."""
    if a is None or b is None:
        return False
    a, b = sp.sympify(a), sp.sympify(b)
    if a.is_infinite or b.is_infinite:  # interval endpoints: oo == oo, -oo == -oo, never "close to"
        return a == b
    if a.free_symbols or b.free_symbols:
        # a decimal coefficient in an expression is the exact decimal written: '(1-0.1t)^2' is (1-t/10)^2
        a, b = (e.xreplace({f: sp.Rational(str(f)) for f in e.atoms(sp.Float)}) for e in (a, b))
        syms = sorted(a.free_symbols | b.free_symbols, key=str)
        try:
            # simplify is the slow step; on a large expression go straight to the numeric samples below
            if sp.count_ops(a) + sp.count_ops(b) <= 120 and sp.simplify(a - b) == 0:
                return True
        except Exception:  # noqa: BLE001, S110 - simplify failure falls through to sampling
            pass
        rng = [Fraction(1, 3), Fraction(7, 5), Fraction(-2, 7), Fraction(5, 2), Fraction(11, 13),
               Fraction(13, 4), Fraction(9, 2), Fraction(-17, 5), Fraction(31, 7), Fraction(6, 1)]
        agree = 0
        for k in range(len(rng)):
            sub = {s: sp.Rational(rng[(i + k) % len(rng)].numerator, rng[(i + k) % len(rng)].denominator) for i, s in enumerate(syms)}
            ea, eb = a.subs(sub), b.subs(sub)
            va, vb = _num(ea), _num(eb)
            if va is None and vb is None and _nonreal(ea) and _nonreal(eb):
                # neither is a real number here ('ln(4/(x-1))' and '-ln((x-1)/4)' at x = 1/3): outside both real domains,
                # where principal complex branches can differ. A point where only one of them is real still counts below.
                continue
            if va is None or vb is None or not _zero_difference(ea, eb, vb):
                return False
            agree += 1
            if agree == 4:
                return True
        return False
    va, vb = _num(a), _num(b)
    if va is None or vb is None:
        return False
    if decimals is not None:
        return abs(va - vb) <= 0.5 * 10 ** (-decimals) + 1e-12
    return _zero_difference(a, b, vb)


def equivalent(student: Answer | None, key: Answer | None) -> bool:
    if student is None or key is None:
        return False
    d = student.decimals
    if key.kind == "expr" and student.kind in ("set", "tuple") and len(student.value) == 1:
        student = Answer("expr", student.value[0], d)
    if student.kind == "expr" and key.kind in ("set", "tuple") and len(key.value) == 1:
        key = Answer("expr", key.value[0])
    if student.kind != key.kind:
        if {student.kind, key.kind} == {"set", "tuple"}:
            pass
        else:
            return False
    if student.kind == "expr":
        return same_value(student.value, key.value, d)
    if student.kind == "interval":
        a, b = student.value, key.value
        return same_value(a[0], b[0], d) and same_value(a[1], b[1], d) and a[2] == b[2] and a[3] == b[3]
    sv, kv = list(student.value), list(key.value)
    if len(sv) != len(kv):
        return False
    if student.kind == "tuple" and key.kind == "tuple":
        return all(same_value(x, y, d) for x, y in zip(sv, kv, strict=True))
    used = set()
    for x in sv:
        hit = next((j for j, y in enumerate(kv) if j not in used and same_value(x, y, d)), None)
        if hit is None:
            return False
        used.add(hit)
    return True


def values(ans: Answer | None):
    if ans is None:
        return []
    if ans.kind == "expr":
        return [ans.value]
    if ans.kind in ("set", "tuple"):
        return list(ans.value)
    return []

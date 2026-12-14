"""Bounded, DoS-safe VCE LaTeX & math expression parser to MathAST and SymPy."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Any

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
    stringify_expr,
)

MAX_LATEX_LENGTH = 4096
MAX_BRACE_DEPTH = 25
MAX_AST_NODES = 250
MAX_CALL_DEPTH = 8
MAX_SYMBOLIC_EXPONENT = 64
MAX_NUMERIC_EXPONENT = 200

FORBIDDEN_MACROS = re.compile(
    r"\\(?:def|gdef|edef|xdef|csname|endcsname|repeat|loop|input|include|write|openin|openout|catcode)\b"
)
FORBIDDEN_CODE_KEYWORDS = re.compile(
    r"(?<!\\)\b(?:import|exec|eval|open|lambda|getattr|setattr|delattr|builtins|globals|locals|compile|breakpoint|class|subclasses|mro|os|sys|subprocess)\b",
    re.I,
)
ATTRIBUTE_ACCESS_RE = re.compile(r"[A-Za-z_\)\]\}]\s*\.\s*[A-Za-z_]")
FORBIDDEN_CHARS_RE = re.compile(r"""["';`#]|:=|__""")

_ALLOWED_AST_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Call,
    ast.Name,
    ast.Constant,
    ast.Tuple,
    ast.List,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Pow,
    ast.UAdd,
    ast.USub,
    ast.Load,
)
_ALLOWED_CALLABLES = frozenset(
    {
        "Integer",
        "Float",
        "Rational",
        "Symbol",
        "Function",
        "Derivative",
        "Integral",
        "Limit",
        "Sum",
        "sin",
        "cos",
        "tan",
        "sinh",
        "cosh",
        "tanh",
        "sec",
        "csc",
        "cot",
        "asin",
        "acos",
        "atan",
        "exp",
        "log",
        "ln",
        "sqrt",
        "root",
        "Abs",
        "conjugate",
        "arg",
        "Arg",
        "re",
        "Re",
        "im",
        "Im",
        "cis",
        "sign",
        "factorial",
        "binomial",
        "det",
        *{f"_fn_{ch}" for ch in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"},
        *{f"_fn_{ch}_d" for ch in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"},
        *{f"_fn_{ch}_dd" for ch in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"},
        *{f"_fn_{ch}_inv" for ch in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"},
    }
)
_SAFE_GLOBALS: dict[str, Any] = {
    "__builtins__": {},
    "Integer": sp.Integer,
    "Float": sp.Float,
    "Rational": sp.Rational,
    "Symbol": sp.Symbol,
    "binomial": sp.binomial,
    "arg": sp.arg,
    "re": sp.re,
    "im": sp.im,
    "Derivative": sp.Derivative,
    "Integral": sp.Integral,
    "Limit": sp.Limit,
    "Sum": sp.Sum,
}

_TRANSFORMS = standard_transformations + (
    implicit_multiplication_application,
    convert_xor,
)


class UnsafeMathInputError(ValueError):
    """Raised when LaTeX input violates length, nesting, AST, complexity, or macro safety bounds."""


@dataclass(frozen=True)
class ParsedMath:
    raw: str
    normalized_expr: str
    sympy_obj: Any
    variables: list[str]
    operator_signature: list[str]
    parse_ok: bool
    error: str | None = None


def validate_latex_safety(text: str) -> None:
    if len(text) > MAX_LATEX_LENGTH:
        raise UnsafeMathInputError(f"Math input length {len(text)} exceeds {MAX_LATEX_LENGTH}")
    if FORBIDDEN_MACROS.search(text):
        raise UnsafeMathInputError("Forbidden TeX macro detected in math input")
    # Permit mathematical prime notation (f'(x), L^{'}(3), V^{\prime}(40)) while still blocking string literals ('os')
    quote_safe = re.sub(r"\{\s*'{1,3}\s*\}|(?<=[A-Za-z0-9\}\)\]])'{1,3}", "", text)
    if FORBIDDEN_CHARS_RE.search(quote_safe) or ATTRIBUTE_ACCESS_RE.search(quote_safe):
        raise UnsafeMathInputError("Forbidden code syntax or attribute access detected in math input")
    if FORBIDDEN_CODE_KEYWORDS.search(text) or re.search(r"\b(?:str|bytes|repr|type)\s*\(", text):
        raise UnsafeMathInputError("Forbidden code keyword detected in math input")
    depth = 0
    for ch in text:
        if ch in "{([":
            depth += 1
            if depth > MAX_BRACE_DEPTH:
                raise UnsafeMathInputError(f"Nesting depth exceeds {MAX_BRACE_DEPTH}")
        elif ch in "})]":
            depth = max(0, depth - 1)


def _extract_const_num(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in ("Integer", "Float")
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
    ):
        try:
            return float(node.args[0].value)
        except (TypeError, ValueError):
            return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        inner = _extract_const_num(node.operand)
        if inner is not None:
            return -inner if isinstance(node.op, ast.USub) else inner
    return None


def _validate_ast_and_complexity(code_str: str) -> None:
    try:
        tree = ast.parse(code_str, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid math syntax: {exc}") from exc

    node_count = 0

    def walk(node: ast.AST, call_depth: int) -> None:
        nonlocal node_count
        node_count += 1
        if node_count > MAX_AST_NODES:
            raise UnsafeMathInputError(f"Math AST complexity {node_count} exceeds {MAX_AST_NODES} nodes")
        if not isinstance(node, _ALLOWED_AST_NODES):
            raise UnsafeMathInputError(f"Disallowed Python AST node: {type(node).__name__}")

        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str)):
            raise UnsafeMathInputError(f"Disallowed constant type: {type(node.value).__name__}")

        next_call_depth = call_depth
        if isinstance(node, ast.Call):
            if node.keywords:
                raise UnsafeMathInputError("Keyword arguments are not permitted in math expressions")
            is_allowed_fn = isinstance(node.func, ast.Name) and (
                node.func.id in _ALLOWED_CALLABLES
                or bool(re.fullmatch(r"_ufn_[A-Za-z0-9_]{1,24}", node.func.id))
            )
            if not is_allowed_fn:
                fname = getattr(node.func, "id", type(node.func).__name__)
                raise UnsafeMathInputError(f"Disallowed function call in math expression: {fname}")
            if node.func.id not in ("Integer", "Float", "Rational", "Symbol"):
                next_call_depth += 1
                if next_call_depth > MAX_CALL_DEPTH:
                    raise UnsafeMathInputError(f"Function call nesting exceeds {MAX_CALL_DEPTH}")
            if node.func.id == "factorial" and node.args:
                arg_val = _extract_const_num(node.args[0])
                if arg_val is not None and abs(arg_val) > 200:
                    raise UnsafeMathInputError(f"Factorial argument {arg_val} exceeds complexity cap 200")

        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            # Reject dangerous numeric power towers (9^9^9) and triple-nested powers, while allowing e^(x^2)
            if isinstance(node.right, ast.BinOp) and isinstance(node.right.op, ast.Pow):
                if isinstance(node.right.right, ast.BinOp) and isinstance(node.right.right.op, ast.Pow):
                    raise UnsafeMathInputError("Triple-nested power tower exceeds complexity cap")
                top_exp = _extract_const_num(node.right.right)
                base_right = _extract_const_num(node.right.left)
                if base_right is not None and top_exp is not None and abs(base_right) ** abs(top_exp) > 16:
                    raise UnsafeMathInputError("Nested power tower exceeds exponent complexity cap")
                if top_exp is not None and abs(top_exp) > MAX_SYMBOLIC_EXPONENT:
                    raise UnsafeMathInputError("Nested exponent exceeds complexity cap")
            exp_val = _extract_const_num(node.right)
            if exp_val is not None:
                base_val = _extract_const_num(node.left)
                limit = MAX_NUMERIC_EXPONENT if base_val is not None else MAX_SYMBOLIC_EXPONENT
                if abs(exp_val) > limit:
                    raise UnsafeMathInputError(f"Exponent {exp_val} exceeds complexity cap {limit}")

        for child in ast.iter_child_nodes(node):
            walk(child, next_call_depth)

    walk(tree, 0)


def _rewrite_overline_conjugates_and_vectors(s: str) -> str:
    """Preserve complex conjugates (\\overline{z}), Newton fluxion overdots, and VCE vector accents BEFORE stripping layout macros."""
    out = s
    # Rewrite nested double-dot and single-dot vector fluxions first (\dot{\dot{\underset{\sim}{r}}}, \ddot{r}, \dot{r})
    out = re.sub(
        r"\\dot\s*\{\s*\\dot\s*\{\s*\\underset\s*\{\s*\\sim\s*\}\s*\{\s*(?:\\(?:mathrm|mathbf))?\{?\s*([A-Za-z]+)\s*\}?\s*\}\s*\}\s*\}",
        r" vec_\1_ddot",
        out,
    )
    out = re.sub(
        r"\\ddot\s*\{\s*\\underset\s*\{\s*\\sim\s*\}\s*\{\s*(?:\\(?:mathrm|mathbf))?\{?\s*([A-Za-z]+)\s*\}?\s*\}\s*\}",
        r" vec_\1_ddot",
        out,
    )
    out = re.sub(
        r"\\dot\s*\{\s*\\underset\s*\{\s*\\sim\s*\}\s*\{\s*(?:\\(?:mathrm|mathbf))?\{?\s*([A-Za-z]+)\s*\}?\s*\}\s*\}",
        r" vec_\1_dot",
        out,
    )
    # Partial outline overline vector ray `\overline{O}A` -> `vec_OA` (distinct from lowercase conjugate `\overline{z}`)
    out = re.sub(r"\\overline\s*\{\s*([A-Z])\s*\}\s*([A-Z])\b", r" vec_\1\2 ", out)
    # Rewrite VCE tilde-under / vec / overrightarrow / bold unit-vector accents so unit vector i never collides with imaginary I
    out = re.sub(r"\\underset\s*\{\s*\\sim\s*\}\s*\{\s*(?:\\(?:mathrm|mathbf)\s*\{)?\s*([A-Za-z]+)\s*\}?\s*\}", r" vec_\1", out)
    out = re.sub(r"\\tilde\s*\{\s*(?:\\(?:mathrm|mathbf)\s*\{)?\s*([A-Za-z]+)\s*\}?\s*\}", r" vec_\1", out)
    out = re.sub(r"\\(?:vec|overrightarrow)\s*\{\s*(?:\\(?:mathrm|mathbf)\s*\{)?\s*([A-Za-z0-9]+)\s*\}?\s*\}", r" vec_\1", out)
    out = re.sub(r"\\mathbf\s*\{\s*([ijk])\s*\}", r" vec_\1 ", out)
    out = re.sub(r"\\ddot\s*\{\s*([A-Za-z][A-Za-z0-9_]*)\s*\}", r" \1_ddot", out)
    out = re.sub(r"\\dot\s*\{\s*([A-Za-z][A-Za-z0-9_]*)\s*\}", r" \1_dot", out)
    # Ensure trailing tokens after vec_* without subscript/paren are separated by space (e.g. `vec_i+` ok, `vec_ix` separated)
    out = re.sub(r"(vec_[A-Za-z0-9]+(?:_(?:dot|ddot))?)(?=[A-Za-z])", r"\1 ", out)
    # Balanced \overline{expr} -> conjugate(expr) unless placeholder '|' or pure decimal overline digits
    while r"\overline" in out:
        idx = out.find(r"\overline")
        i = idx + 9
        while i < len(out) and out[i].isspace():
            i += 1
        if i >= len(out) or out[i] != "{":
            break
        depth = 0
        start = i + 1
        while i < len(out):
            if out[i] == "{":
                depth += 1
            elif out[i] == "}":
                depth -= 1
                if depth == 0:
                    inner = out[start:i].strip()
                    i += 1
                    break
            i += 1
        else:
            break
        if inner == "|":
            out = out[:idx] + "|" + out[i:]
        elif inner.isdigit():
            out = out[:idx] + inner + out[i:]
        else:
            out = out[:idx] + f" conjugate({inner})" + out[i:]
    return out


def _extract_balanced_group(s: str, pos: int, open_ch: str = "{", close_ch: str = "}") -> tuple[str, int] | None:
    """Extract balanced delimited slice starting at `pos` (after skipping whitespace)."""
    i = pos
    while i < len(s) and s[i].isspace():
        i += 1
    if i >= len(s) or s[i] != open_ch:
        return None
    depth = 0
    start = i + 1
    while i < len(s):
        if s[i] == open_ch:
            depth += 1
        elif s[i] == close_ch:
            depth -= 1
            if depth == 0:
                return s[start:i], i + 1
        i += 1
    return None


def _unwrap_tex_wrappers(s: str) -> str:
    """Safely unwrap font/text macros preserving inner expressions without corrupting brace/prime syntax."""
    out = re.sub(r"\^\s*\{\s*(?:\\prime|')\s*(?:\\prime|')?\s*\}", lambda m: "''" if m.group(0).count("prime") + m.group(0).count("'") >= 2 else "'", s)
    out = out.replace(r"\prime", "'")
    wrap_re = re.compile(r"\\(?:mathrm|mathbf|boldsymbol|mathit|mathsf|textbf|textit|text|operatorname\*?|mbox)\s*(?=\{)")
    for _ in range(32):
        m = wrap_re.search(out)
        if not m:
            break
        grp = _extract_balanced_group(out, m.end())
        if grp is None:
            break
        inner, end_pos = grp
        inner_s = inner.strip()
        if inner_s.lower() in ("or", "and", "if", "for", "otherwise", "elsewhere"):
            rep = f" {inner_s} "
        elif inner_s in ("Number", "Integer", "Float", "Rational", "Matrix", "Set"):
            rep = f" _word_{inner_s.lower()} "
        elif inner_s in ("Pr", "P", "E", "Var", "cis", "Re", "Im", "Arg", "arg", "det", "log", "ln", "sin", "cos", "tan"):
            rep = f" {inner_s} " if inner_s in ("cis",) else inner_s
        else:
            rep = inner_s
        out = out[: m.start()] + rep + out[end_pos:]
    return out


def _strip_delimiters(raw: str) -> str:
    s = raw.strip()
    if (s.startswith(r"\(") and s.endswith(r"\)")) or (s.startswith(r"\[") and s.endswith(r"\]")):
        s = s[2:-2].strip()
    elif s.startswith("$$") and s.endswith("$$"):
        s = s[2:-2].strip()
    elif s.startswith("$") and s.endswith("$"):
        s = s[1:-1].strip()
    if "\\begin" not in s and "\n" in s:
        s = re.sub(r"\s*\r?\n\s*", " ", s).strip()
    s = re.sub(
        r"(\^\s*\{\s*\\circ\s*\}\s*(?:\\mathrm\s*\{\s*C\s*\}|C)|\\(?:text|mathrm)\s*\{\s*[A-Za-z0-9/\-\^]+\s*\})'\s*$",
        r"\1",
        s,
    )
    s = _rewrite_overline_conjugates_and_vectors(s)
    s = _unwrap_tex_wrappers(s)
    s = re.sub(
        r"\\(?:left|right|big|Big|bigg|Bigg|displaystyle|textstyle|scriptstyle|mathrm|mathbf|boldsymbol|mathit|mathsf|rm|bf|it|text|operatorname\*?|widehat|hat|tilde|bar|dot|ddot|underline|overline|vec)\s*",
        "",
        s,
    )
    s = s.replace(r"\quad", " ").replace(r"\qquad", " ").replace(r"\enspace", " ").replace(r"\thinspace", " ")
    s = s.replace(r"\,", " ").replace(r"\;", " ").replace(r"\!", "")
    s = re.sub(r"(?<!\\)\\ ", " ", s)
    return s.strip()


def _replace_frac(s: str) -> str:
    # Iterative balanced-brace replacement for \frac{num}{den} and \dfrac{num}{den}
    s = s.replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac")
    while r"\frac" in s:
        idx = s.find(r"\frac")
        g1 = _extract_balanced_group(s, idx + 5)
        if g1 is None:
            break
        num, p1 = g1
        g2 = _extract_balanced_group(s, p1)
        if g2 is None:
            break
        den, p2 = g2
        mult_sep = "*" if (p2 < len(s) and (s[p2].isalnum() or s[p2] in ("\\", "("))) else ""
        s = s[:idx] + f"(({num})/({den})){mult_sep}" + s[p2:]
    return s


def _replace_sqrt(s: str) -> str:
    while r"\sqrt" in s:
        idx = s.find(r"\sqrt")
        i = idx + 5
        root_n = None
        if i < len(s) and s[i] == "[":
            end_b = s.find("]", i + 1)
            if end_b != -1:
                root_n = s[i + 1 : end_b].strip()
                i = end_b + 1
        g1 = _extract_balanced_group(s, i)
        if g1 is None:
            break
        inner, p1 = g1
        rep_body = f"root(({inner}), {root_n})" if root_n else f"sqrt({inner})"
        lead = " " if (idx > 0 and (s[idx - 1].isalnum() or s[idx - 1] == ")")) else ""
        trail = " " if (p1 < len(s) and s[p1].isalnum()) else ""
        s = s[:idx] + lead + rep_body + trail + s[p1:]
    return s


_GREEK_REPLACEMENTS: list[tuple[str, str]] = [
    (r"\alpha", " alpha "),
    (r"\beta", " beta "),
    (r"\gamma", " gamma "),
    (r"\delta", " delta "),
    (r"\varepsilon", " epsilon "),
    (r"\epsilon", " epsilon "),
    (r"\zeta", " zeta "),
    (r"\eta", " eta "),
    (r"\vartheta", " theta "),
    (r"\theta", " theta "),
    (r"\iota", " iota "),
    (r"\kappa", " kappa "),
    (r"\lambda", " lam "),
    (r"\mu", " mu "),
    (r"\nu", " nu "),
    (r"\xi", " xi "),
    (r"\rho", " rho "),
    (r"\sigma", " sigma "),
    (r"\tau", " tau "),
    (r"\varphi", " phi "),
    (r"\phi", " phi "),
    (r"\chi", " chi "),
    (r"\psi", " psi "),
    (r"\omega", " omega "),
    (r"\Delta", " Delta "),
    (r"\Gamma", " Gamma "),
    (r"\Lambda", " Lambda "),
    (r"\Omega", " Omega "),
    (r"\Phi", " Phi "),
    (r"\Psi", " Psi "),
    (r"\Sigma", " Sigma "),
    (r"\Theta", " Theta "),
]

_KNOWN_CALLABLES_IN_TEXT = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "sinh",
        "cosh",
        "tanh",
        "sec",
        "csc",
        "cot",
        "asin",
        "acos",
        "atan",
        "exp",
        "log",
        "ln",
        "sqrt",
        "root",
        "Abs",
        "conjugate",
        "arg",
        "Arg",
        "re",
        "Re",
        "im",
        "Im",
        "cis",
        "sign",
        "factorial",
        "binomial",
        "Derivative",
        "Integral",
        "Limit",
        "Sum",
        "Integer",
        "Float",
        "Rational",
        "Symbol",
    }
)


def _rewrite_balanced_integrals(s: str) -> str:
    """Scan \\int occurrences with arbitrarily nested braces in limits and differential numerator support."""
    out = s
    for _ in range(16):
        idx = out.find(r"\int")
        if idx == -1:
            break
        # Ensure we don't match already-converted text if somehow present
        i = idx + 4
        while i < len(out) and out[i].isspace():
            i += 1
        lo: str | None = None
        hi: str | None = None
        if i < len(out) and out[i] == "_":
            i += 1
            grp = _extract_balanced_group(out, i)
            if grp is not None:
                lo, i = grp
            else:
                m_tok = re.match(r"\s*([A-Za-z0-9\-]+)", out[i:])
                if m_tok:
                    lo = m_tok.group(1)
                    i += m_tok.end()
            while i < len(out) and out[i].isspace():
                i += 1
            if i < len(out) and out[i] == "^":
                i += 1
                grp2 = _extract_balanced_group(out, i)
                if grp2 is not None:
                    hi, i = grp2
                else:
                    m_tok2 = re.match(r"\s*([A-Za-z0-9\-]+)", out[i:])
                    if m_tok2:
                        hi = m_tok2.group(1)
                        i += m_tok2.end()
        elif i < len(out) and out[i] == "^":
            # Reversed order \int^{hi}_{lo}
            i += 1
            grp2 = _extract_balanced_group(out, i)
            if grp2 is not None:
                hi, i = grp2
            while i < len(out) and out[i].isspace():
                i += 1
            if i < len(out) and out[i] == "_":
                i += 1
                grp = _extract_balanced_group(out, i)
                if grp is not None:
                    lo, i = grp

        # Stop body before next top-level \int, binary separator if after dx, or end of string
        rest = out[i:]
        m_dx = re.search(r"^(.*?)(?:\\,?|\s|^|(?<=[)\]}0-9]))d\s*([A-Za-z])\b(.*)$", rest)
        if m_dx and not re.match(r"^\s*\\frac\s*\{\s*d", rest):
            body_raw = m_dx.group(1).strip()
            var = m_dx.group(2)
            tail = m_dx.group(3)
        elif re.match(r"^\s*\\frac\s*\{\s*d\s*([A-Za-z])\s*\}", rest):
            m_f = re.match(r"^\s*\\frac\s*\{\s*d\s*([A-Za-z])\s*\}(.*)$", rest)
            assert m_f is not None
            var = m_f.group(1)
            after = m_f.group(2)
            grp_den = _extract_balanced_group(after, 0)
            if grp_den is not None:
                den_s, p_end = grp_den
                body_raw = rf"\frac{{1}}{{{den_s}}}"
                tail = after[p_end:]
            else:
                body_raw = rest.strip()
                tail = ""
        else:
            # Allow definite integral without trailing dx if both bounds present (e.g. \int_0^2 [f(x)-g(x)])
            body_raw = rest.strip()
            var = "x"
            tail = ""

        # Reject missing upper bound when lower bound is numeric (incomplete OCR truncation)
        if lo is not None and hi is None:
            if re.fullmatch(r"[A-Za-z]", lo.strip()):
                # Domain integral \int_D f(x) dx -> treat as domain-tagged integral
                rep = f"Integral(({body_raw}), {var})"
            else:
                break
        elif lo is not None and hi is not None:
            rep = f"Integral(({body_raw}), ({var}, {lo}, {hi}))"
        else:
            rep = f"Integral(({body_raw}), {var})"
        out = out[:idx] + rep + tail
    return out


def _rewrite_inline_calculus(s: str) -> str:
    """Normalize definite/indefinite integrals, Leibniz derivatives, limits & sums before scalar lowering."""
    # Leibniz derivatives: \frac{d^2y}{dx^2} or \frac{dE}{dt} (handles \mathrm{d} stripped earlier)
    s = re.sub(
        r"\\frac\s*\{\s*\{?d\}?\s*\^\s*(\d+)\s*([A-Za-z]+)\s*\}\s*\{\s*\{?d\}?\s*([A-Za-z]+)\s*\^\s*\1\s*\}",
        lambda m: f"Derivative(_fn_{m.group(2)}({m.group(3)}), {m.group(3)}, {m.group(1)})"
        if len(m.group(2)) == 1
        else f"Derivative({m.group(2)}, {m.group(3)}, {m.group(1)})",
        s,
    )
    s = re.sub(
        r"\\frac\s*\{\s*\{?d\}?\s*([A-Za-z])\s*\}\s*\{\s*\{?d\}?\s*([A-Za-z])\s*\}",
        r"Derivative(_fn_\1(\2), \2)",
        s,
    )
    # Balanced Leibniz derivative operator: \frac{d}{dx}(...) or \frac{d}{dx}[...] supporting nested parens
    for _ in range(8):
        m_lop = re.search(r"\\frac\s*\{\s*\{?d\}?\s*\}\s*\{\s*\{?d\}?\s*([A-Za-z])\s*\}\s*", s)
        if not m_lop:
            break
        v_d = m_lop.group(1)
        pos_after = m_lop.end()
        grp_p = _extract_balanced_group(s, pos_after, "(", ")") or _extract_balanced_group(s, pos_after, "[", "]")
        if grp_p is not None:
            inner_d, end_d = grp_p
            s = s[: m_lop.start()] + f"Derivative(({inner_d}), {v_d})" + s[end_d:]
        else:
            m_tok = re.match(r"([A-Za-z0-9_]+)", s[pos_after:])
            if not m_tok:
                break
            s = s[: m_lop.start()] + f"Derivative(({m_tok.group(1)}), {v_d})" + s[pos_after + m_tok.end() :]
    s = _rewrite_balanced_integrals(s)
    # Balanced Limits: \lim_{x \to a} body
    for _ in range(4):
        idx_lim = s.find(r"\lim")
        if idx_lim == -1:
            break
        i = idx_lim + 4
        while i < len(s) and s[i].isspace():
            i += 1
        if i >= len(s) or s[i] != "_":
            break
        grp = _extract_balanced_group(s, i + 1)
        if grp is None:
            break
        spec, p_end = grp
        m_lim = re.match(r"^\s*([A-Za-z])\s*(?:\\to|\\rightarrow|->)\s*(.+)$", spec)
        if not m_lim:
            break
        body = s[p_end:].strip()
        s = s[:idx_lim] + f"Limit(({body}), {m_lim.group(1)}, ({m_lim.group(2).strip()}))"
    # Balanced Summations: \sum_{k=a}^{b} body
    for _ in range(4):
        idx_sum = s.find(r"\sum")
        if idx_sum == -1:
            break
        i = idx_sum + 4
        while i < len(s) and s[i].isspace():
            i += 1
        if i >= len(s) or s[i] != "_":
            break
        g_lo = _extract_balanced_group(s, i + 1)
        if g_lo is None:
            break
        lo_spec, p1 = g_lo
        m_var = re.match(r"^\s*([A-Za-z])\s*=\s*(.+)$", lo_spec)
        if not m_var:
            break
        while p1 < len(s) and s[p1].isspace():
            p1 += 1
        if p1 >= len(s) or s[p1] != "^":
            break
        g_hi = _extract_balanced_group(s, p1 + 1)
        if g_hi is None:
            break
        hi_s, p2 = g_hi
        body = s[p2:].strip()
        s = s[:idx_sum] + f"Sum(({body}), ({m_var.group(1)}, ({m_var.group(2).strip()}), ({hi_s})))"
    return s


def _replace_percentages(s: str) -> str:
    """Convert numeric, symbolic, and nested parenthesized percentages `(expr)%` into `((expr)/100)`."""
    out = s
    for _ in range(8):
        idx = out.find("%")
        if idx == -1:
            break
        j = idx - 1
        while j >= 0 and out[j].isspace():
            j -= 1
        if j < 0:
            break
        if out[j] == ")":
            depth = 0
            k = j
            while k >= 0:
                if out[k] == ")":
                    depth += 1
                elif out[k] == "(":
                    depth -= 1
                    if depth == 0:
                        break
                k -= 1
            if k >= 0 and depth == 0:
                inner_p = out[k + 1 : j]
                out = out[:k] + f"(({inner_p})/100)" + out[idx + 1 :]
                continue
        m_num = re.search(r"(\d+(?:\.\d+)?|[A-Za-z][A-Za-z0-9_]*)\s*$", out[: idx])
        if m_num:
            out = out[: m_num.start()] + f"(({m_num.group(1)})/100)" + out[idx + 1 :]
        else:
            break
    return out


def _latex_to_sympy_str(raw: str) -> str:
    pre = raw.replace(r"\overline{|}", "|").replace(r"\%", "%").replace(r"\surd", r"\sqrt")
    s = _strip_delimiters(pre)
    s = (
        s.replace("−", "-")
        .replace("\u2012", "-")
        .replace("\u2013", "-")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("·", "*")
        .replace("\u00b2", "^2")
        .replace("\u00b3", "^3")
    )
    # Normalize prefix combinations {}^{n}C_{r} / ^{n}C_{r} and factorial C_r^n before power lowering
    s = re.sub(
        r"(?:\{\s*\}\s*)?\^\s*\{?\s*([A-Za-z0-9]+)\s*\}?\s*C\s*_\s*\{?\s*([A-Za-z0-9]+)\s*\}?",
        r"binomial(\1, \2)",
        s,
    )
    # Complex cis, Re, Im, Arg normalization
    s = re.sub(r"\bcis\s*\(([^()]+)\)", r"((cos(\1)) + I*(sin(\1)))", s)
    s = re.sub(r"\\?Arg\s*\(", "arg(", s)
    s = re.sub(r"\\?Re\s*\(", "re(", s)
    s = re.sub(r"\\?Im\s*\(", "im(", s)
    s = re.sub(r"\\arg\b", "arg", s)
    # Degrees Celsius / numeric or symbolic degree angles & \pm symbol preservation
    s = re.sub(r"\^\s*\{\s*\\circ\s*\}\s*C\b", "", s)
    s = re.sub(r"(\\[A-Za-z]+|\d+(?:\.\d+)?|[A-Za-z]+|\([^()]+\))\s*\^\s*\{\s*\\circ\s*\}", r"((\1)*pi/180)", s)
    s = re.sub(r"([A-Za-z])\s*\^\{\s*\*\s*\}", r"\1_star", s)
    s = re.sub(r"\\pm|±", " + pm_sign * ", s)
    s = _rewrite_inline_calculus(s)
    s = s.replace(r"\binom", r"\frac_binom_placeholder")
    s = _replace_frac(s)
    while r"\frac_binom_placeholder" in s:
        idx_b = s.find(r"\frac_binom_placeholder")
        g_b1 = _extract_balanced_group(s, idx_b + len(r"\frac_binom_placeholder"))
        if g_b1 is None:
            break
        b_top, p_b1 = g_b1
        g_b2 = _extract_balanced_group(s, p_b1)
        if g_b2 is None:
            break
        b_bot, p_b2 = g_b2
        s = s[:idx_b] + f"binomial(({b_top}), ({b_bot}))" + s[p_b2:]
    s = _replace_sqrt(s)
    # Remaining square brackets after \sqrt[n] and matrices act strictly as algebraic parentheses
    s = s.replace("[", "(").replace("]", ")")
    s = re.sub(r"C_\{?([a-zA-Z0-9]+)\}?\^\{?([a-zA-Z0-9]+)\}?", r"binomial(\2, \1)", s)
    # VCE logarithm (including spaced `\log _{e}(4)`, `\log _{e}5`, `\log _{e}\frac{6}{5}`) & determinant conventions
    s = re.sub(r"\\log\s*_\s*\{?\s*e\s*\}?", " log ", s)
    s = re.sub(r"\\log\s*_\s*\{?\s*10\s*\}?\s*\(([^()]+)\)", r" log(\1, 10)", s)
    s = re.sub(r"\\log\s*_\s*\{?\s*(\d+|[A-Za-z])\s*\}?\s*\(([^()]+)\)", r" log(\2, \1)", s)
    s = re.sub(r"(?<=[A-Za-z0-9\)\]])\\(log|ln|det|arcsin|arccos|arctan|arg)\b", r" \\\1", s)
    s = s.replace(r"\ln", " log ").replace(r"\log", " log ").replace(r"\det", " det ")
    s = s.replace(r"\sin^{-1}", "asin").replace(r"\cos^{-1}", "acos").replace(r"\tan^{-1}", "atan")
    s = s.replace(r"\arcsin", " asin ").replace(r"\arccos", " acos ").replace(r"\arctan", " atan ")
    # Inverse function call notation: f^{-1}(x), 2f^{-1}(x), g^{-1}(2x)
    s = re.sub(r"(?<=\d)(?=[A-Za-z]\s*\^\s*\{\s*-1\s*\}\s*\()", "*", s)
    s = re.sub(r"(?<![A-Za-z_])([A-Za-z])\s*\^\s*\{\s*-1\s*\}\s*\(", r"_fn_\1_inv(", s)
    # Convert \sin^{2}(x), \cos ^{3}(x) or \sin^2 x -> (sin(x))**2
    s = re.sub(r"\\(sinh|cosh|tanh|sin|cos|tan|sec|csc|cot)\s*\^\s*\{?(\d+)\}?\s*\(([^()]+)\)", r"(\1(\3))**\2", s)
    s = re.sub(r"\\(sinh|cosh|tanh|sin|cos|tan|sec|csc|cot)\s*\^\s*\{?(\d+)\}?\s+([A-Za-z0-9]+)", r"(\1(\3))**\2", s)
    for fn in ("sinh", "cosh", "tanh", "sin", "cos", "tan", "sec", "csc", "cot", "exp", "abs"):
        s = s.replace(f"\\{fn}", f" {fn} ")
    # Scaled unparenthesized trig argument with nested parens/fractions: cos 2((3/2)*x + pi/4) -> cos(2*(...))
    for _ in range(6):
        m_st = re.search(r"\b(sin|cos|tan|sec|csc|cot)\s+(\d+)\s*(?=\()", s)
        if not m_st:
            break
        grp_t = _extract_balanced_group(s, m_st.end(), "(", ")")
        if grp_t is None:
            break
        inner_t, end_t = grp_t
        s = s[: m_st.start()] + f"{m_st.group(1)}({m_st.group(2)}*({inner_t}))" + s[end_t:]
    s = s.replace(r"\pi", "pi").replace(r"\infty", "oo").replace("∞", "oo")
    for tex_g, py_g in _GREEK_REPLACEMENTS:
        s = s.replace(tex_g, py_g)
    # Unwrap Word OMML braced bases (`{W}_{2}(t)` -> `W_{2}(t)`) & insert implicit product (`b{x}^{3}` -> `b*(x)^{3}`)
    s = re.sub(r"(?<=\d)\{([A-Za-z][A-Za-z0-9]*)\}(?=\s*[_^])", r"*\1", s)
    s = re.sub(r"(?<![\\A-Za-z0-9_^])\{([A-Za-z0-9]+)\}(?=\s*[_^])", r"\1", s)
    s = re.sub(r"(?<![A-Za-z_])([A-Za-z0-9])\{([^{}]+)\}", r"\1*(\2)", s)
    # Normalize Greek, Latin & vector subscript identifiers cleanly (including `vec_r_{C}` / `P_{N}` / `\mu _{x}`)
    s = re.sub(r"\b([A-Za-z][A-Za-z0-9_]{0,12})\s*_\s*\{([A-Za-z0-9]{1,6})\}", r"\1_\2", s)
    s = re.sub(r"\b([A-Za-z][A-Za-z0-9_]{0,12})\s*_\s*([A-Za-z0-9])\b", r"\1_\2", s)
    s = s.replace(r"\cdot", "*").replace(r"\times", "*")
    # Subscripted inverse/prime function calls after subscript flattening: `f_1^{-1}(x)` -> `_ufn_f_1_inv(x)`
    s = re.sub(r"\b([A-Za-z]{1,6}_[A-Za-z0-9_]{1,10})\s*\^\s*\{\s*-1\s*\}\s*\(", r"_ufn_\1_inv(", s)
    s = s.replace("{", "(").replace("}", ")")
    # Prefix trig/log/det application without parens: `log x`, `2cos 2x`, `sin 2x`, `det A` (never steal callable `binomial(...)`)
    for _ in range(4):
        m_tc = re.search(r"(?<![A-Za-z_])(sin|cos|tan|sec|csc|cot|log|exp|asin|acos|atan)\s+(?=(?:binomial|sqrt|root|Abs)\s*\()", s)
        if not m_tc:
            break
        fn_tc = m_tc.group(1)
        rest_tc = s[m_tc.end() :]
        m_inner_hd = re.match(r"(binomial|sqrt|root|Abs)\s*", rest_tc)
        if not m_inner_hd:
            break
        grp_tc = _extract_balanced_group(rest_tc, m_inner_hd.end(), "(", ")")
        if grp_tc is None:
            break
        inner_call = rest_tc[: grp_tc[1]]
        lead_mul = "*" if (m_tc.start() > 0 and s[m_tc.start() - 1].isdigit()) else ""
        s = s[: m_tc.start()] + f"{lead_mul}{fn_tc}({inner_call})" + rest_tc[grp_tc[1] :]
    s = re.sub(
        r"(?<![A-Za-z_])(sin|cos|tan|sec|csc|cot|log|exp|asin|acos|atan|sqrt|det|arg|re|im)\s*(?!\()(\d*[A-Za-z][A-Za-z0-9_]*|\d+)(?!\s*\()",
        lambda m: ("*" if m.start() > 0 and m.string[m.start() - 1].isdigit() else "") + f"{m.group(1)}({m.group(2)})",
        s,
    )
    # Insert implicit product before adjacent prime derivatives: `hf'(x)` -> `h*f'(x)`, `g'(x)f'(x)` -> `g'(x)*f'(x)`
    s = re.sub(r"([A-Za-z0-9\)\]])([A-Za-z])('{1,2})\s*\(", r"\1*\2\3(", s)
    # Prime derivatives: pure symbol arg f''(x), f'(x) -> Derivative; composite/subscripted -> _fn / _ufn
    s = re.sub(r"\b([A-Za-z])''\s*\(\s*([A-Za-z])\s*\)", r"Derivative(_fn_\1(\2), \2, 2)", s)
    s = re.sub(r"\b([A-Za-z])'\s*\(\s*([A-Za-z])\s*\)", r"Derivative(_fn_\1(\2), \2)", s)
    s = re.sub(r"\b([A-Za-z]{1,6}_[A-Za-z0-9_]{1,10})''\s*\(", r"_ufn_\1_dd(", s)
    s = re.sub(r"\b([A-Za-z]{1,6}_[A-Za-z0-9_]{1,10})'\s*\(", r"_ufn_\1_d(", s)
    s = re.sub(r"\b([A-Za-z])''\s*\(", r"_fn_\1_dd(", s)
    s = re.sub(r"\b([A-Za-z])'\s*\(", r"_fn_\1_d(", s)
    s = re.sub(r"(?<![A-Za-z_])([A-Za-z]{1,6}(?:_[A-Za-z0-9_]{1,10})?)''(?![A-Za-z0-9_'])", r"\1_dd", s)
    s = re.sub(r"(?<![A-Za-z_])([A-Za-z]{1,6}(?:_[A-Za-z0-9_]{1,10})?)'(?![A-Za-z0-9_'])", r"\1_d", s)

    # Uninterpreted function symbols: f(x), 2f(x), f_1(x), P_N(t), vec_r(t); treat self-referencing x(x-3) as implicit product
    def _fn_sub(m: re.Match[str]) -> str:
        ident = m.group(1)
        if ident in _KNOWN_CALLABLES_IN_TEXT or ident == "det" or ident.startswith(("_fn_", "_ufn_")):
            return m.group(0)
        lead_mul = "*" if (m.start() > 0 and m.string[m.start() - 1].isdigit()) else ""
        grp = _extract_balanced_group(m.string, m.end() - 1, "(", ")")
        if len(ident) == 1 and ident.isalpha():
            if ident in ("x", "y", "z", "t", "n", "k", "u", "v", "a", "b", "c", "p", "q", "r"):
                if grp is not None and re.search(rf"\b{ident}\b", grp[0]):
                    return f"{lead_mul}{ident}*("
            return f"{lead_mul}_fn_{ident}("
        if "_" in ident and len(ident) <= 18:
            if grp is not None and re.search(rf"\b{re.escape(ident)}\b", grp[0]):
                return f"{lead_mul}{ident}*("
            return f"{lead_mul}_ufn_{ident}("
        return m.group(0)

    s = re.sub(r"(?<![A-Za-z_])([A-Za-z][A-Za-z0-9_]{0,17})\s*\(", _fn_sub, s)
    # Replace scalar `e^` and `2.88e^` with `*E**`, fix leading 0x -> 0*x before Python hex lexing
    s = re.sub(r"\b0([A-Za-z])", r"0*\1", s)
    s = re.sub(r"(?<=\d)e\s*\^", "*E**", s)
    s = re.sub(r"\be\s*\^", "E**", s)
    # Replace ||expr|| or |expr| with Abs(expr)
    s = re.sub(r"\|\|([^|]+)\|\|", r"Abs(\1)", s)
    s = re.sub(r"\|([^|]+)\|", r"Abs(\1)", s)
    # Handle numeric, symbolic, and nested parenthesized percentages: `25%`, `p%`, `((3/2)*p - 10)%`
    s = _replace_percentages(s)
    s = s.replace("^", "**")
    return s.strip()


def _sympy_ast_signature(obj: Any) -> tuple[list[str], list[str]]:
    ops: list[str] = []
    vars_found: set[str] = set()

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 20:
            return
        if isinstance(node, sp.Symbol):
            vars_found.add(node.name)
            return
        if isinstance(node, sp.Basic):
            cls_name = type(node).__name__
            if not isinstance(node, (sp.Number, sp.Integer, sp.Rational, sp.Float)):
                ops.append(cls_name)
            for arg in node.args:
                if isinstance(arg, sp.Basic):
                    child_cls = type(arg).__name__
                    if not isinstance(arg, (sp.Number, sp.Integer, sp.Rational, sp.Float, sp.Symbol)):
                        ops.append(f"{cls_name}->{child_cls}")
                    walk(arg, depth + 1)

    if isinstance(obj, (tuple, list)):
        for item in obj:
            walk(item)
    else:
        walk(obj)
    return sorted(vars_found), sorted(set(ops))


def _local_dict(*, real_vars: bool = True) -> dict[str, Any]:
    r_flag = True if real_vars else None
    ld: dict[str, Any] = {}
    for ch in "abcdfghjklmnopqrstuvwxyzABCDFGHIJKLMNOPQRSTUVWXYZ":
        if ch in ("e", "E", "i", "I"):
            continue
        ld[ch] = sp.Symbol(ch, real=r_flag)
    for g in (
        "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
        "iota", "kappa", "lam", "mu", "nu", "xi", "rho", "sigma", "tau",
        "phi", "chi", "psi", "omega", "Delta", "Gamma", "Lambda", "Omega",
        "Phi", "Psi", "Sigma", "Theta",
    ):
        ld[g] = sp.Symbol(g, real=r_flag)
    for ch in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ":
        ld[f"_fn_{ch}"] = sp.Function(ch)
        ld[f"_fn_{ch}_d"] = sp.Function(f"{ch}_d")
        ld[f"_fn_{ch}_dd"] = sp.Function(f"{ch}_dd")
        ld[f"_fn_{ch}_inv"] = sp.Function(f"{ch}_inv")
    ld["det"] = sp.Function("det")
    ld["pm_sign"] = sp.Symbol("pm_sign", real=True)
    for wtok in ("number", "integer", "float", "rational", "matrix", "set"):
        ld[f"_word_{wtok}"] = sp.Symbol(f"_word_{wtok}", real=r_flag)
    ld.update(
        {
            "e": sp.E,
            "E": sp.E,
            "i": sp.I,
            "I": sp.I,
            "pi": sp.pi,
            "oo": sp.oo,
            "sin": sp.sin,
            "cos": sp.cos,
            "tan": sp.tan,
            "sinh": sp.sinh,
            "cosh": sp.cosh,
            "tanh": sp.tanh,
            "sec": sp.sec,
            "csc": sp.csc,
            "cot": sp.cot,
            "asin": sp.asin,
            "acos": sp.acos,
            "atan": sp.atan,
            "exp": sp.exp,
            "log": sp.log,
            "ln": sp.log,
            "sqrt": sp.sqrt,
            "root": sp.root,
            "Abs": sp.Abs,
            "conjugate": sp.conjugate,
            "arg": sp.arg,
            "re": sp.re,
            "im": sp.im,
            "sign": sp.sign,
            "factorial": sp.factorial,
            "binomial": sp.binomial,
            "Derivative": sp.Derivative,
            "Function": sp.Function,
            "Integral": sp.Integral,
            "Limit": sp.Limit,
            "Sum": sp.Sum,
        }
    )
    return ld


def _try_parse_matrix(s: str) -> sp.Matrix | None:
    # Merge VCE PDF 2-column split matrices: `\begin{bmatrix} a \\ c \end{bmatrix}\begin{matrix} b \\ d \end{matrix}`
    s_merged = re.sub(
        r"\\begin\{([pb]?matrix)\}\s*([^&\\]+?)\s*\\\\\s*([^&\\]+?)\s*\\end\{\1\}\s*"
        r"\\begin\{matrix\}\s*([^&\\]+?)\s*\\\\\s*([^&\\]+?)\s*\\end\{matrix\}",
        r"\\begin{\1} \2 & \4 \\\\ \3 & \5 \\end{\1}",
        s,
    )
    m = re.search(r"\\begin\{[pb]?matrix\}(.*?)\\end\{[pb]?matrix\}", s_merged, re.S)
    if not m:
        return None
    body = m.group(1).strip()
    rows = []
    for row_str in body.split(r"\\"):
        row_str = row_str.strip()
        if not row_str:
            continue
        cells = [_parse_scalar(c.strip()) for c in row_str.split("&")]
        if not all(isinstance(c, sp.Expr) for c in cells):
            return None
        rows.append(cells)
    return sp.Matrix(rows)


def _piecewise_source_with_params(s: str) -> tuple[str, list[tuple[str, str]], list[str]] | None:
    m = re.search(r"\\begin\{cases\}(.*?)\\end\{cases\}", s, re.S)
    if not m:
        return None
    prefix = s[: m.start()].strip()
    trailing = s[m.end() :].strip(" ,.")
    body = m.group(1).strip()
    rows: list[tuple[str, str]] = []
    param_clauses: list[str] = []
    if trailing and re.match(r"^(?:where\b|,?\s*where\b)", trailing, re.I):
        param_clauses.append(re.sub(r"^,?\s*where\s+", "", trailing, flags=re.I).strip())

    for row_str in body.split(r"\\"):
        row_str = row_str.strip()
        if not row_str or row_str in (".", ",", ";"):
            continue
        # Handle VCE parameter side-rows inside cases: `where a, b \in R` or `& where k > 0`
        clean_row = re.sub(r"^&\s*", "", row_str).strip()
        if re.match(r"^where\b", clean_row, re.I):
            param_clauses.append(re.sub(r"^where\s+", "", clean_row, flags=re.I).strip(" ,."))
            continue
        parts = row_str.split("&")
        if len(parts) == 1:
            # Handle OCR/LaTeX cases rows missing `&`: e.g. `2x - 1\ x < 0` or `x^2 + 4x + a for x >= 0`
            m_inline_pw = re.match(
                r"^(.+?)(?:,\s*|\s+)(?:(?:if|for|when)\s+)?([A-Za-z]\s*(?:<=|>=|!=|\\le|\\ge|\\leq|\\geq|\\ne|\\in\b|<|>)\s*[^&]+|otherwise|elsewhere)\s*$",
                row_str,
                re.I,
            )
            if m_inline_pw and not re.search(r"=.*=", row_str):
                # Only split as expr + guard if left side isn't itself a relational equation without if/for
                has_kw = bool(re.search(r"\b(?:if|for|when|otherwise|elsewhere)\b", row_str, re.I))
                if has_kw or not re.search(r"<=|>=|!=|\\le|\\ge|\\ne|=|<|>", m_inline_pw.group(1)):
                    parts = [m_inline_pw.group(1), m_inline_pw.group(2)]
        expr_s = re.sub(r"[,.]\s*$", "", parts[0].strip())
        if not expr_s:
            continue
        cond_str = ""
        if len(parts) > 1:
            cond_str = " ".join(p.strip() for p in parts[1:] if p.strip())
            cond_str = re.sub(r"\\(?:text|mathrm)\{([^}]*)\}", r" \1 ", cond_str)
            cond_str = re.sub(r"\{\s*(or|otherwise|elsewhere|if|for|and|where)\s*\}", r" \1 ", cond_str, flags=re.I)
            cond_str = cond_str.replace(r"\ ", " ").strip(" ,.")
            # Strip trailing inline `where a \in R` attached to the final branch condition
            m_wh = re.search(r"\bwhere\s+(.+)$", cond_str, re.I)
            if m_wh:
                param_clauses.append(m_wh.group(1).strip())
                cond_str = cond_str[: m_wh.start()].strip(" ,;")
            cond_str = re.sub(r"^(?:if|for|when)\s+", "", cond_str, flags=re.I)
            if cond_str.lower() in {"otherwise", "elsewhere"}:
                cond_str = ""
        rows.append((expr_s, cond_str))
    if not rows:
        return None
    return prefix, rows, param_clauses


def _piecewise_source(s: str) -> tuple[str, list[tuple[str, str]]] | None:
    res = _piecewise_source_with_params(s)
    if res is None:
        return None
    prefix, rows, _params = res
    return prefix, rows


def _try_parse_piecewise(s: str) -> Any:
    res = _piecewise_source_with_params(s)
    if res is None:
        return None
    prefix, rows, _params = res
    # Simultaneous equation / inequality system inside `\begin{cases} x + y = 5 \\ x - y = 1 \end{cases}`
    rel_check_re = re.compile(r"<=|>=|!=|\\le|\\ge|\\leq|\\geq|\\ne|\\neq|=|<|>")
    if not prefix and all(not guard and rel_check_re.search(rule) for rule, guard in rows):
        parsed_sys = [parse_math_expression(rule) for rule, _ in rows]
        if all(pm.parse_ok and pm.sympy_obj is not None for pm in parsed_sys):
            return tuple(pm.sympy_obj for pm in parsed_sys)
    pw = sp.Piecewise(*[
        (_parse_scalar(rule), _parse_condition(guard) if guard else True)
        for rule, guard in rows
    ])
    if prefix.endswith("="):
        lhs_str = prefix[:-1].strip()
        if lhs_str:
            try:
                lhs_obj = _parse_scalar(lhs_str)
                return sp.Eq(lhs_obj, pw)
            except Exception:
                pass
    return pw


def _parse_condition(cond_str: str) -> Any:
    c = (
        cond_str.replace(r"\leq", "<=")
        .replace(r"\geq", ">=")
        .replace(r"\le", "<=")
        .replace(r"\ge", ">=")
        .replace(r"\neq", "!=")
        .replace(r"\ne", "!=")
    )
    if re.search(r"\bor\b", c, re.I):
        subs = [_parse_condition(p.strip()) for p in re.split(r"\bor\b", c, flags=re.I) if p.strip()]
        return sp.Or(*subs)
    if "," in c or re.search(r"\band\b", c, re.I):
        clauses = [part.strip() for group in _split_top_level_commas(c)
                   for part in re.split(r"\band\b", group, flags=re.I) if part.strip()]
        if len(clauses) > 1:
            return sp.And(*(_parse_condition(part) for part in clauses))
    if re.search(r"\\in\b", c):
        lhs_in, rhs_in = re.split(r"\\in\b", c, maxsplit=1)
        rhs_s = _parse_number_set(rhs_in.strip())
        if rhs_s is not None:
            return sp.Contains(_parse_scalar(lhs_in.strip()), rhs_s)
    rel_map = {"<=": sp.Le, ">=": sp.Ge, "!=": sp.Ne, "<": sp.Lt, ">": sp.Gt, "=": sp.Eq}
    toks = [t.strip() for t in re.split(r"(<=|>=|!=|<|>|=)", c) if t.strip()]
    if len(toks) == 3 and toks[1] in rel_map:
        return rel_map[toks[1]](_parse_scalar(toks[0]), _parse_scalar(toks[2]))
    if len(toks) == 5 and toks[1] in rel_map and toks[3] in rel_map:
        p0, p1, p2 = _parse_scalar(toks[0]), _parse_scalar(toks[2]), _parse_scalar(toks[4])
        return sp.And(rel_map[toks[1]](p0, p1), rel_map[toks[3]](p1, p2))
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", c.strip()):
        return sp.Symbol(c.strip(), boolean=True)
    raise ValueError("Unrecognized mathematical condition")


def _parse_number_set(token: str) -> sp.Set | None:
    t = token.strip().replace(r"\mathrm{R}", "R").replace(r"\mathrm{Z}", "Z").replace(r"\mathrm{C}", "C").replace(r"\mathrm{N}", "N").replace(r"\mathrm{J}", "J").replace(r"\mathrm{Q}", "Q")
    t_nospace = re.sub(r"\s+", "", t)
    if t_nospace in ("R", r"\mathbb{R}"):
        return sp.S.Reals
    if t_nospace in ("C", r"\mathbb{C}"):
        return sp.S.Complexes
    if t_nospace in ("Z", r"\mathbb{Z}", "J", r"\mathbb{J}"):
        return sp.S.Integers
    if t_nospace in ("Q", r"\mathbb{Q}"):
        return sp.S.Rationals
    if t_nospace in ("N", r"\mathbb{N}", "Z^+", "Z^{+}", r"\mathbb{Z}^+", r"\mathbb{Z}^{+}", "J^+", "J^{+}"):
        return sp.S.Naturals
    if t_nospace in ("R^+", "R^{+}", r"\mathbb{R}^+", r"\mathbb{R}^{+}"):
        return sp.Interval.open(0, sp.oo)
    if t_nospace in ("R^-", "R^{-}", r"\mathbb{R}^-", r"\mathbb{R}^{-}"):
        return sp.Interval.open(-sp.oo, 0)
    iv = _try_parse_interval(t)
    if iv is None:
        iv = _try_parse_shorthand_set(t)
    if iv is not None:
        return iv
    if t.startswith(r"\{") and t.endswith(r"\}"):
        inner_fs = t[2:-2].strip()
        if inner_fs and ":" not in inner_fs and r"\mid" not in inner_fs:
            vals = [_parse_scalar(v) for v in _split_top_level_commas(inner_fs) if v.strip()]
            if vals:
                return sp.FiniteSet(*vals)
    return None


def _try_parse_shorthand_set(piece: str, *, real_vars: bool = True) -> sp.Set | None:
    p = piece.strip()
    if not (p.startswith(r"\{") and p.endswith(r"\}")):
        return None
    inner = p[2:-2].strip()
    sb_m = re.match(r"^\s*([A-Za-z](?:_[A-Za-z0-9]+)?)\s*(?::|\\mid|\|)\s*(.+)$", inner)
    if sb_m:
        var_sym = _parse_scalar(sb_m.group(1), real_vars=real_vars)
        raw_pred = sb_m.group(2)
        base_set: sp.Set = sp.S.Reals
        # Extract explicit base set e.g. `x \in \mathbb{R}, x \ne 2`
        sub_clauses = [sc.strip() for sc in _split_top_level_commas(raw_pred) if sc.strip()]
        rem_clauses: list[str] = []
        for sc in sub_clauses:
            if re.search(r"\\in\b", sc):
                _, r_in = re.split(r"\\in\b", sc, maxsplit=1)
                ns = _parse_number_set(r_in.strip())
                if ns is not None:
                    base_set = ns
                    continue
            rem_clauses.append(sc)
        if not rem_clauses:
            return base_set
        cond_obj = _parse_condition(", ".join(rem_clauses))
        if cond_obj is not True and isinstance(var_sym, sp.Symbol):
            return sp.ConditionSet(var_sym, cond_obj, base_set)
        return None
    # Shorthand predicate set without `x :`, e.g. `\{-0.4 < x < 3.8\}` or `\{x < -2\}`
    if re.search(r"<=|>=|!=|\\le|\\ge|\\leq|\\geq|\\ne|<|>", inner):
        cond_obj = _parse_condition(inner)
        if isinstance(cond_obj, sp.Basic):
            syms = sorted(cond_obj.free_symbols, key=lambda sy: sy.name)
            if len(syms) == 1:
                try:
                    if isinstance(cond_obj, sp.Ne):
                        return sp.Complement(sp.S.Reals, sp.solveset(sp.Eq(cond_obj.lhs, cond_obj.rhs), syms[0], domain=sp.S.Reals))
                    if isinstance(cond_obj, (sp.And, sp.Or)):
                        return cond_obj.as_set()
                    return sp.solveset(cond_obj, syms[0], domain=sp.S.Reals)
                except Exception:
                    return sp.ConditionSet(syms[0], cond_obj, sp.S.Reals)
    return None


def _try_parse_interval(s: str) -> sp.Set | None:
    stripped = _strip_delimiters(s)
    # Set difference e.g. `R \setminus \{-\frac{1}{2}\}`, `R \setminus [-1, 0]`, `(-\pi/2, 3\pi/2) \setminus \{\pi/2\}`
    if r"\setminus" in stripped or r"\backslash" in stripped:
        parts = re.split(r"\\(?:setminus|backslash)", stripped, maxsplit=1)
        lhs_s = parts[0].strip()
        base_set = _parse_number_set(lhs_s)
        if base_set is None and lhs_s in ("R", r"\mathbb{R}"):
            base_set = sp.S.Reals
        if base_set is not None and len(parts) == 2:
            rhs_s = parts[1].strip()
            # First check if excluded set is itself an interval or union (e.g. `R \setminus [-1, 0]`)
            rhs_iv = _try_parse_interval(rhs_s) or _try_parse_shorthand_set(rhs_s)
            if rhs_iv is not None:
                return sp.Complement(base_set, rhs_iv)
            exc = rhs_s
            if exc.startswith(r"\{") and exc.endswith(r"\}"):
                exc = exc[2:-2].strip()
            elif exc.startswith("{") and exc.endswith("}"):
                exc = exc[1:-1].strip()
            vals = [_parse_scalar(v) for v in _split_top_level_commas(exc) if v.strip()]
            if vals:
                return sp.Complement(base_set, sp.FiniteSet(*vals))
    if r"\cup" in stripped:
        subs = [_try_parse_interval(p) or _parse_number_set(p) or _try_parse_shorthand_set(p) for p in stripped.split(r"\cup")]
        if all(x is not None for x in subs):
            return sp.Union(*subs)  # type: ignore[arg-type]
    if r"\cap" in stripped:
        subs = [_try_parse_interval(p) or _parse_number_set(p) or _try_parse_shorthand_set(p) for p in stripped.split(r"\cap")]
        if all(x is not None for x in subs):
            return sp.Intersection(*subs)  # type: ignore[arg-type]
    if len(stripped) >= 5 and stripped[0] in "[(" and stripped[-1] in "])":
        inner_iv = stripped[1:-1].strip()
        iv_parts = _split_top_level_commas(inner_iv)
        if len(iv_parts) == 2 and not any(
            op in iv_parts[0] + iv_parts[1] for op in ("=", "<", ">", r"\le", r"\ge", r"\ne")
        ):
            left_open = stripped[0] == "("
            right_open = stripped[-1] == ")"
            lo = _parse_scalar(iv_parts[0])
            hi = _parse_scalar(iv_parts[1])
            # Do not collapse ordered coordinate pairs `(3, 2)` (both parens) with lo >= hi into EmptySet
            if (
                left_open
                and right_open
                and getattr(lo, "is_number", False)
                and getattr(hi, "is_number", False)
                and lo.is_real
                and hi.is_real
                and lo >= hi
            ):
                return None
            return sp.Interval(lo, hi, left_open=left_open, right_open=right_open)
    return None


def _contains_uncalled_callable(obj: Any, depth: int = 0) -> bool:
    if isinstance(obj, type):
        return True
    if depth > 24:
        return False
    if isinstance(obj, (tuple, list)):
        return any(_contains_uncalled_callable(x, depth + 1) for x in obj)
    if isinstance(obj, sp.Basic):
        return any(_contains_uncalled_callable(x, depth + 1) for x in obj.args)
    return False


def _safe_eval_sympy(norm: str, *, real_vars: bool = True) -> Any:
    ld = _local_dict(real_vars=real_vars)
    for ufn_name in re.findall(r"\b_ufn_[A-Za-z0-9_]{1,24}\b", norm):
        if "__" not in ufn_name and ufn_name not in ld:
            ld[ufn_name] = sp.Function(ufn_name[5:])
    for sub_sym in re.findall(r"\b[A-Za-z]{1,10}_[A-Za-z0-9_]{1,10}\b", norm):
        if "__" not in sub_sym and not sub_sym.startswith(("_fn_", "_ufn_")) and sub_sym not in ld:
            ld[sub_sym] = sp.Symbol(sub_sym, real=True if real_vars else None)
    code_str = stringify_expr(norm, ld, dict(_SAFE_GLOBALS), _TRANSFORMS)
    _validate_ast_and_complexity(code_str)
    res = parse_expr(
        norm,
        local_dict=ld,
        global_dict=dict(_SAFE_GLOBALS),
        transformations=_TRANSFORMS,
        evaluate=True,
    )
    if _contains_uncalled_callable(res):
        raise ValueError("Uncalled function operator without operand")
    return res


def _parse_scalar(raw: str, *, real_vars: bool = True) -> Any:
    norm = _latex_to_sympy_str(raw)
    return _safe_eval_sympy(norm, real_vars=real_vars)


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0 and (idx == 0 or text[idx - 1] != "\\"):
            parts.append(text[start:idx].strip())
            start = idx + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def expand_grouped_condition_clauses(items: list[str]) -> list[str]:
    """Expand multi-symbol trailing constraints: `[expr, 'z_1', 'z_2 \\in \\mathbb{C}']` -> `[expr, 'z_1 \\in ...', 'z_2 \\in ...']`."""
    if len(items) < 2:
        return items
    out: list[str] = [items[0]]
    pending_vars: list[str] = []
    tail_op_re = re.compile(r"^([A-Za-z](?:_[A-Za-z0-9]+)?)\s*((?:\\in\b|<=|>=|!=|\\le|\\ge|\\leq|\\geq|\\ne|\\neq|<|>).+)$")
    bare_var_re = re.compile(r"^[A-Za-z](?:_[A-Za-z0-9]+)?$")
    for tok in items[1:]:
        t = tok.strip()
        if bare_var_re.fullmatch(t):
            pending_vars.append(t)
            continue
        m_op = tail_op_re.match(t)
        if m_op and pending_vars:
            op_rhs = m_op.group(2)
            for pv in pending_vars:
                out.append(f"{pv} {op_rhs}")
            pending_vars.clear()
            out.append(t)
        else:
            out.extend(pending_vars)
            pending_vars.clear()
            out.append(t)
    out.extend(pending_vars)
    return out


def parse_math_expression(raw: str, *, real_vars: bool = True) -> ParsedMath:
    """Parse LaTeX or plain math text safely into a SymPy object + AST signature."""
    validate_latex_safety(raw)
    stripped = _strip_delimiters(raw)
    if not stripped:
        return ParsedMath(raw=raw, normalized_expr="", sympy_obj=None, variables=[], operator_signature=[], parse_ok=False, error="Empty expression")

    try:
        if re.fullmatch(r"(?:\\mathbb\{[RCZNQJ]\}\s*(?:\^\s*\{?[+\-]\}?)?|[RCZNQJ]\s*\^\s*\{?[+\-]\}?)", stripped):
            number_set = _parse_number_set(stripped)
            if number_set is not None:
                return ParsedMath(raw=raw, normalized_expr=str(number_set), sympy_obj=number_set,
                                  variables=[], operator_signature=[type(number_set).__name__], parse_ok=True)

        # Named matrix equation e.g. A = \begin{bmatrix} ... \end{bmatrix}
        if "=" in stripped and re.search(r"\\begin\{[pb]?matrix\}", stripped):
            lhs_m, rhs_m = stripped.split("=", 1)
            mat = _try_parse_matrix(rhs_m.strip())
            if mat is not None:
                v, ops = _sympy_ast_signature(mat)
                return ParsedMath(raw=raw, normalized_expr=f"{lhs_m.strip()} = {mat}", sympy_obj=mat, variables=v, operator_signature=ops, parse_ok=True)

        mat = _try_parse_matrix(stripped)
        if mat is not None:
            v, ops = _sympy_ast_signature(mat)
            return ParsedMath(raw=raw, normalized_expr=str(mat), sympy_obj=mat, variables=v, operator_signature=ops, parse_ok=True)

        pw = _try_parse_piecewise(stripped)
        if pw is not None:
            v, ops = _sympy_ast_signature(pw)
            return ParsedMath(raw=raw, normalized_expr=str(pw), sympy_obj=pw, variables=v, operator_signature=ops, parse_ok=True)

        # Explicit set assignment e.g. `A = \{1, 2, 3\}`, `D = R \setminus \{0\}`, `S = [0, 2\pi]`
        m_set_eq = re.match(r"^([A-Za-z](?:_[A-Za-z0-9]+)?)\s*=\s*(.+)$", stripped)
        if m_set_eq:
            rhs_cand = m_set_eq.group(2).strip()
            rhs_set_obj: sp.Set | None = None
            if rhs_cand.startswith(r"\{") and rhs_cand.endswith(r"\}"):
                rhs_set_obj = _try_parse_shorthand_set(rhs_cand, real_vars=real_vars)
                if rhs_set_obj is None:
                    inner_fs = rhs_cand[2:-2]
                    items_fs = [_parse_scalar(x, real_vars=real_vars) for x in _split_top_level_commas(inner_fs) if x.strip()]
                    rhs_set_obj = sp.FiniteSet(*items_fs)
            elif (
                r"\cup" in rhs_cand
                or r"\cap" in rhs_cand
                or r"\setminus" in rhs_cand
                or r"\backslash" in rhs_cand
                or (len(rhs_cand) >= 5 and rhs_cand[0] in "[(" and rhs_cand[-1] in "])" and (rhs_cand[0], rhs_cand[-1]) != ("(", ")"))
            ):
                rhs_set_obj = _try_parse_interval(rhs_cand)
            if rhs_set_obj is not None:
                lhs_sym = _parse_scalar(m_set_eq.group(1), real_vars=real_vars)
                eq_set = sp.Eq(lhs_sym, rhs_set_obj, evaluate=False)
                v, ops = _sympy_ast_signature(eq_set)
                return ParsedMath(raw=raw, normalized_expr=str(eq_set), sympy_obj=eq_set, variables=v, operator_signature=ops, parse_ok=True)

        if r"\cup" in stripped or r"\cap" in stripped or r"\setminus" in stripped or r"\backslash" in stripped or re.fullmatch(r"(\[|\().*,.*(\]|\))", stripped):
            iv = _try_parse_interval(stripped)
            if iv is not None:
                v, ops = _sympy_ast_signature(iv)
                return ParsedMath(raw=raw, normalized_expr=str(iv), sympy_obj=iv, variables=v, operator_signature=ops, parse_ok=True)

        # Simultaneous equations joined by `and` e.g. `mx - 6y = 10 \text{ and } 4x - my = 10 - m`
        if re.search(r"\band\b", stripped) and not stripped.startswith(r"\{"):
            and_parts = [p.strip() for p in re.split(r"\band\b", stripped) if p.strip()]
            if len(and_parts) >= 2 and all(re.search(r"<=|>=|!=|\\le|\\ge|\\ne|=|<|>", p) for p in and_parts):
                p_ands = [parse_math_expression(p, real_vars=real_vars) for p in and_parts]
                if all(pa.parse_ok and pa.sympy_obj is not None for pa in p_ands):
                    tup_and = tuple(pa.sympy_obj for pa in p_ands)
                    v, ops = _sympy_ast_signature(tup_and)
                    return ParsedMath(raw=raw, normalized_expr=str(tup_and), sympy_obj=tup_and, variables=v, operator_signature=ops, parse_ok=True)

        # Set-builder notation \{x : P(x)\} / \{x \mid P(x)\}, shorthand \{-0.4 < x < 3.8\}, or finite set \{1, 2\}
        if stripped.startswith(r"\{") and stripped.endswith(r"\}"):
            sh_set = _try_parse_shorthand_set(stripped, real_vars=real_vars)
            if sh_set is not None:
                v, ops = _sympy_ast_signature(sh_set)
                return ParsedMath(raw=raw, normalized_expr=str(sh_set), sympy_obj=sh_set, variables=v, operator_signature=ops, parse_ok=True)
            inner = stripped[2:-2]
            items = [_parse_scalar(x, real_vars=real_vars) for x in _split_top_level_commas(inner)]
            fs = sp.FiniteSet(*items)
            v, ops = _sympy_ast_signature(fs)
            return ParsedMath(raw=raw, normalized_expr=str(fs), sympy_obj=fs, variables=v, operator_signature=ops, parse_ok=True)

        # Top-level comma-separated clauses first (handles `f(x) = 1/x, x > 0`, `z_1, z_2 \in C`, and `A(-2, 7), B(1, 3)`)
        top_items = expand_grouped_condition_clauses(_split_top_level_commas(stripped))
        if len(top_items) > 1:
            parsed_items = tuple(parse_math_expression(it, real_vars=real_vars).sympy_obj for it in top_items)
            if any(it is None for it in parsed_items):
                raise ValueError("One or more comma-separated clauses failed parsing")
            v, ops = _sympy_ast_signature(parsed_items)
            return ParsedMath(raw=raw, normalized_expr=str(parsed_items), sympy_obj=parsed_items, variables=v, operator_signature=ops, parse_ok=True)

        # Equation / Inequality / Chained comparison / Membership (`x \in R`, `b \in \mathbb{Z}^+`)
        if re.search(r"\\in\b", stripped):
            lhs_in, rhs_in = re.split(r"\\in\b", stripped, maxsplit=1)
            lhs_obj = _parse_scalar(lhs_in, real_vars=real_vars)
            rhs_clean = rhs_in.strip()
            rhs_set = _parse_number_set(rhs_clean)
            if rhs_set is None:
                rhs_set = _parse_scalar(rhs_clean, real_vars=real_vars)
            obj = sp.Contains(lhs_obj, rhs_set)
            v, ops = _sympy_ast_signature(obj)
            return ParsedMath(raw=raw, normalized_expr=str(obj), sympy_obj=obj, variables=v, operator_signature=ops, parse_ok=True)

        cleaned_rel = (
            stripped.replace(r"\leq", "<=")
            .replace(r"\geq", ">=")
            .replace(r"\le", "<=")
            .replace(r"\ge", ">=")
            .replace(r"\neq", "!=")
            .replace(r"\ne", "!=")
        )
        # Protect \sum_{k=...} equals sign from relational splitting
        sum_safe = re.sub(r"\\sum\s*_\{[^}]*\}", lambda m: m.group(0).replace("=", "@EQ@"), cleaned_rel)
        rel_tokens = re.split(r"(<=|>=|!=|<|>|=)", sum_safe)
        rel_op_map = {"<=": sp.Le, ">=": sp.Ge, "!=": sp.Ne, "<": sp.Lt, ">": sp.Gt, "=": sp.Eq}
        if len(rel_tokens) == 3 and rel_tokens[1] in rel_op_map and not re.search(r"log_?=", cleaned_rel):
            lhs_s = rel_tokens[0].replace("@EQ@", "=")
            rhs_s = rel_tokens[2].replace("@EQ@", "=")
            sym_op = rel_op_map[rel_tokens[1]]
            obj = sym_op(_parse_scalar(lhs_s, real_vars=real_vars), _parse_scalar(rhs_s, real_vars=real_vars))
            v, ops = _sympy_ast_signature(obj)
            return ParsedMath(raw=raw, normalized_expr=str(obj), sympy_obj=obj, variables=v, operator_signature=ops, parse_ok=True)
        if len(rel_tokens) == 5 and rel_tokens[1] in rel_op_map and rel_tokens[3] in rel_op_map:
            p0 = _parse_scalar(rel_tokens[0].replace("@EQ@", "="), real_vars=real_vars)
            p1 = _parse_scalar(rel_tokens[2].replace("@EQ@", "="), real_vars=real_vars)
            p2 = _parse_scalar(rel_tokens[4].replace("@EQ@", "="), real_vars=real_vars)
            obj = sp.And(rel_op_map[rel_tokens[1]](p0, p1), rel_op_map[rel_tokens[3]](p1, p2))
            v, ops = _sympy_ast_signature(obj)
            return ParsedMath(raw=raw, normalized_expr=str(obj), sympy_obj=obj, variables=v, operator_signature=ops, parse_ok=True)

        # Standard scalar expression (or single tuple (1, 2))
        norm = _latex_to_sympy_str(raw)
        obj = _safe_eval_sympy(norm, real_vars=real_vars)
        v, ops = _sympy_ast_signature(obj)
        return ParsedMath(raw=raw, normalized_expr=norm, sympy_obj=obj, variables=v, operator_signature=ops, parse_ok=True)
    except UnsafeMathInputError:
        raise
    except Exception as exc:
        return ParsedMath(
            raw=raw,
            normalized_expr=_latex_to_sympy_str(raw),
            sympy_obj=None,
            variables=[],
            operator_signature=[],
            parse_ok=False,
            error=str(exc),
        )


def extract_latex_blocks(text: str) -> list[str]:
    """Extract inline \\(...\\), display \\[...\\], and $...$ math blocks from question text."""
    blocks = re.findall(r"\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$[^$\n]+\$", text or "")
    return [b.strip() for b in blocks if b.strip()]

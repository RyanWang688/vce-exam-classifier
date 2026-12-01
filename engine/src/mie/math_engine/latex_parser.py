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
    r"\b(?:import|exec|eval|open|lambda|getattr|setattr|delattr|builtins|globals|locals|compile|breakpoint|class|subclasses|mro|os|sys|subprocess)\b",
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
        "sin",
        "cos",
        "tan",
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
        "sign",
        "factorial",
    }
)
_SAFE_GLOBALS: dict[str, Any] = {
    "__builtins__": {},
    "Integer": sp.Integer,
    "Float": sp.Float,
    "Rational": sp.Rational,
    "Symbol": sp.Symbol,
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
    if FORBIDDEN_CHARS_RE.search(text) or ATTRIBUTE_ACCESS_RE.search(text):
        raise UnsafeMathInputError("Forbidden code syntax or attribute access detected in math input")
    if FORBIDDEN_CODE_KEYWORDS.search(text):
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
            if not (isinstance(node.func, ast.Name) and node.func.id in _ALLOWED_CALLABLES):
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


def _strip_delimiters(raw: str) -> str:
    s = raw.strip()
    if (s.startswith(r"\(") and s.endswith(r"\)")) or (s.startswith(r"\[") and s.endswith(r"\]")):
        s = s[2:-2].strip()
    elif s.startswith("$$") and s.endswith("$$"):
        s = s[2:-2].strip()
    elif s.startswith("$") and s.endswith("$"):
        s = s[1:-1].strip()
    s = re.sub(r"\\(?:left|right|displaystyle|mathrm|text|operatorname)\s*", "", s)
    s = s.replace(r"\,", " ").replace(r"\;", " ").replace(r"\!", "")
    return s.strip()


def _replace_frac(s: str) -> str:
    # Iterative balanced-brace replacement for \frac{num}{den} and \dfrac{num}{den}
    s = s.replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac")
    while r"\frac" in s:
        idx = s.find(r"\frac")
        i = idx + 5
        while i < len(s) and s[i].isspace():
            i += 1
        args: list[str] = []
        ok = True
        for _ in range(2):
            if i >= len(s) or s[i] != "{":
                ok = False
                break
            depth = 0
            start = i + 1
            while i < len(s):
                if s[i] == "{":
                    depth += 1
                elif s[i] == "}":
                    depth -= 1
                    if depth == 0:
                        args.append(s[start:i])
                        i += 1
                        break
                i += 1
            else:
                ok = False
                break
            while i < len(s) and s[i].isspace():
                i += 1
        if not ok or len(args) != 2:
            break
        s = s[:idx] + f"(({args[0]})/({args[1]}))" + s[i:]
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
        while i < len(s) and s[i].isspace():
            i += 1
        if i < len(s) and s[i] == "{":
            depth = 0
            start = i + 1
            while i < len(s):
                if s[i] == "{":
                    depth += 1
                elif s[i] == "}":
                    depth -= 1
                    if depth == 0:
                        inner = s[start:i]
                        i += 1
                        break
                i += 1
            else:
                break
        else:
            break
        rep = f"root(({inner}), {root_n})" if root_n else f"sqrt({inner})"
        s = s[:idx] + rep + s[i:]
    return s


def _latex_to_sympy_str(raw: str) -> str:
    s = _strip_delimiters(raw)
    s = s.replace("−", "-").replace("×", "*").replace("÷", "/").replace("·", "*")
    s = _replace_frac(s)
    s = _replace_sqrt(s)
    # VCE logarithm conventions: \ln and \log_e -> log (natural log); \log_{10}(x) -> log(x, 10)
    s = re.sub(r"\\log_\{?e\}?", "log", s)
    s = re.sub(r"\\log_\{?10\}?\s*\(([^()]+)\)", r"log(\1, 10)", s)
    s = re.sub(r"\\log_\{?(\d+)\}?\s*\(([^()]+)\)", r"log(\2, \1)", s)
    s = s.replace(r"\ln", "log").replace(r"\log", "log")
    s = s.replace(r"\sin^{-1}", "asin").replace(r"\cos^{-1}", "acos").replace(r"\tan^{-1}", "atan")
    s = s.replace(r"\arcsin", "asin").replace(r"\arccos", "acos").replace(r"\arctan", "atan")
    # Convert \sin^2(x) or \cos^{2}(x) -> (sin(x))**2
    s = re.sub(r"\\(sin|cos|tan|sec|csc|cot)\^\{?(\d+)\}?\s*\(([^()]+)\)", r"(\1(\3))**\2", s)
    for fn in ("sin", "cos", "tan", "sec", "csc", "cot", "exp", "abs"):
        s = s.replace(f"\\{fn}", fn)
    s = s.replace(r"\pi", "pi").replace(r"\infty", "oo").replace("∞", "oo")
    s = s.replace(r"\cdot", "*").replace(r"\times", "*")
    s = s.replace("{", "(").replace("}", ")")
    # Replace standalone `e^` with `E**`
    s = re.sub(r"\be\s*\^", "E**", s)
    # Replace |expr| with Abs(expr) when single pair
    s = re.sub(r"\|([^|]+)\|", r"Abs(\1)", s)
    # Handle trailing percentage like 25% -> (25/100)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"((\1)/100)", s)
    # Handle ± or \pm -> keep first error or split elsewhere; normalize ^ to **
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
    x, y, z, t, n, k, a, b, c, p = sp.symbols("x y z t n k a b c p", real=True if real_vars else None)
    return {
        "x": x,
        "y": y,
        "z": z,
        "t": t,
        "n": n,
        "k": k,
        "a": a,
        "b": b,
        "c": c,
        "p": p,
        "e": sp.E,
        "E": sp.E,
        "i": sp.I,
        "I": sp.I,
        "pi": sp.pi,
        "oo": sp.oo,
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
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
        "sign": sp.sign,
        "factorial": sp.factorial,
    }


def _try_parse_matrix(s: str) -> sp.Matrix | None:
    m = re.search(r"\\begin\{[pb]?matrix\}(.*?)\\end\{[pb]?matrix\}", s, re.S)
    if not m:
        return None
    body = m.group(1).strip()
    rows = []
    for row_str in body.split(r"\\"):
        row_str = row_str.strip()
        if not row_str:
            continue
        cells = [_parse_scalar(c.strip()) for c in row_str.split("&")]
        rows.append(cells)
    return sp.Matrix(rows)


def _try_parse_piecewise(s: str) -> sp.Piecewise | None:
    m = re.search(r"\\begin\{cases\}(.*?)\\end\{cases\}", s, re.S)
    if not m:
        return None
    body = m.group(1).strip()
    clauses = []
    for row_str in body.split(r"\\"):
        row_str = row_str.strip()
        if not row_str:
            continue
        parts = row_str.split("&")
        expr = _parse_scalar(parts[0].strip())
        if len(parts) > 1:
            cond_str = parts[1].strip()
            cond_str = re.sub(r"\\(?:text|mathrm)\{[^}]*\}", "", cond_str).replace(",", "").strip()
            if "otherwise" in cond_str.lower() or not cond_str:
                clauses.append((expr, True))
            else:
                clauses.append((expr, _parse_condition(cond_str)))
        else:
            clauses.append((expr, True))
    return sp.Piecewise(*clauses)


def _parse_condition(cond_str: str) -> Any:
    c = cond_str.replace(r"\leq", "<=").replace(r"\geq", ">=").replace(r"\le", "<=").replace(r"\ge", ">=")
    for op, sym_op in [("<=", sp.Le), (">=", sp.Ge), ("<", sp.Lt), (">", sp.Gt), ("=", sp.Eq)]:
        if op in c:
            lhs, rhs = c.split(op, 1)
            return sym_op(_parse_scalar(lhs), _parse_scalar(rhs))
    return True


def _try_parse_interval(s: str) -> sp.Set | None:
    stripped = _strip_delimiters(s)
    # e.g. R \setminus \{0\} or (-oo, 3]
    if r"\setminus" in stripped or r"\backslash" in stripped:
        parts = re.split(r"\\(?:setminus|backslash)", stripped, maxsplit=1)
        base_set = sp.S.Reals if any(t in parts[0] for t in ("R", r"\mathbb{R}")) else _try_parse_interval(parts[0])
        if base_set is not None and len(parts) == 2:
            exc = parts[1].strip().lstrip(r"\{").rstrip(r"\}").strip("{} ")
            vals = [_parse_scalar(v) for v in exc.split(",") if v.strip()]
            return sp.Complement(base_set, sp.FiniteSet(*vals))
    if r"\cup" in stripped:
        subs = [_try_parse_interval(p) for p in stripped.split(r"\cup")]
        if all(x is not None for x in subs):
            return sp.Union(*subs)  # type: ignore[arg-type]
    m = re.fullmatch(r"(\[|\()\s*([^,]+)\s*,\s*([^,]+)\s*(\]|\))", stripped)
    if not m:
        return None
    left_open = m.group(1) == "("
    right_open = m.group(4) == ")"
    lo = _parse_scalar(m.group(2))
    hi = _parse_scalar(m.group(3))
    return sp.Interval(lo, hi, left_open=left_open, right_open=right_open)


def _safe_eval_sympy(norm: str, *, real_vars: bool = True) -> Any:
    ld = _local_dict(real_vars=real_vars)
    code_str = stringify_expr(norm, ld, dict(_SAFE_GLOBALS), _TRANSFORMS)
    _validate_ast_and_complexity(code_str)
    return parse_expr(
        norm,
        local_dict=ld,
        global_dict=dict(_SAFE_GLOBALS),
        transformations=_TRANSFORMS,
        evaluate=True,
    )


def _parse_scalar(raw: str, *, real_vars: bool = True) -> Any:
    norm = _latex_to_sympy_str(raw)
    return _safe_eval_sympy(norm, real_vars=real_vars)


def parse_math_expression(raw: str, *, real_vars: bool = True) -> ParsedMath:
    """Parse LaTeX or plain math text safely into a SymPy object + AST signature."""
    validate_latex_safety(raw)
    stripped = _strip_delimiters(raw)
    if not stripped:
        return ParsedMath(raw=raw, normalized_expr="", sympy_obj=None, variables=[], operator_signature=[], parse_ok=False, error="Empty expression")

    try:
        mat = _try_parse_matrix(stripped)
        if mat is not None:
            v, ops = _sympy_ast_signature(mat)
            return ParsedMath(raw=raw, normalized_expr=str(mat), sympy_obj=mat, variables=v, operator_signature=ops, parse_ok=True)

        pw = _try_parse_piecewise(stripped)
        if pw is not None:
            v, ops = _sympy_ast_signature(pw)
            return ParsedMath(raw=raw, normalized_expr=str(pw), sympy_obj=pw, variables=v, operator_signature=ops, parse_ok=True)

        if r"\cup" in stripped or r"\setminus" in stripped or re.fullmatch(r"(\[|\().*,.*(\]|\))", stripped):
            iv = _try_parse_interval(stripped)
            if iv is not None:
                v, ops = _sympy_ast_signature(iv)
                return ParsedMath(raw=raw, normalized_expr=str(iv), sympy_obj=iv, variables=v, operator_signature=ops, parse_ok=True)

        # Finite set \{1, 2\}
        if stripped.startswith(r"\{") and stripped.endswith(r"\}"):
            inner = stripped[2:-2]
            items = [_parse_scalar(x, real_vars=real_vars) for x in inner.split(",") if x.strip()]
            fs = sp.FiniteSet(*items)
            v, ops = _sympy_ast_signature(fs)
            return ParsedMath(raw=raw, normalized_expr=str(fs), sympy_obj=fs, variables=v, operator_signature=ops, parse_ok=True)

        # Equation / Inequality
        cleaned_rel = stripped.replace(r"\leq", "<=").replace(r"\geq", ">=").replace(r"\le", "<=").replace(r"\ge", ">=")
        for op, sym_op in [("<=", sp.Le), (">=", sp.Ge), ("<", sp.Lt), (">", sp.Gt), ("=", sp.Eq)]:
            if op in cleaned_rel and not re.search(r"log_?=", cleaned_rel):
                lhs, rhs = cleaned_rel.split(op, 1)
                obj = sym_op(_parse_scalar(lhs, real_vars=real_vars), _parse_scalar(rhs, real_vars=real_vars))
                v, ops = _sympy_ast_signature(obj)
                return ParsedMath(raw=raw, normalized_expr=str(obj), sympy_obj=obj, variables=v, operator_signature=ops, parse_ok=True)

        # Standard scalar expression (or tuple like (1, 2))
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

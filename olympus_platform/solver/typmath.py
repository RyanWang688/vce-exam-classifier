"""Typst-style math (as printed on OLYMPUS papers) -> SymPy, with a definitions environment.

Supported: integral_a^b BODY dif x, f'(x) for defined or generic functions, sin^2 (x), e^(...), pi,
subscripted names (u_1), implicit multiplication, greek names. Anything else raises Unsupported
(the solver then abstains rather than guess).
"""

from __future__ import annotations

import re
import tokenize

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

TRANSFORMS = (*standard_transformations, implicit_multiplication_application, convert_xor)
GREEK = {"lambda": "lamda", "alpha": "alpha", "beta": "beta", "theta": "theta", "mu": "mu", "sigma": "sigma"}
FUNCS = ("sin", "cos", "tan", "ln", "log", "exp", "sqrt")
ALLOWED_NAMES = set(GREEK.values()) | {"pi", "E"}


class Unsupported(ValueError):
    pass


def _group(s: str, i: int) -> int:
    """Index just past the balanced group starting at s[i] == '('."""
    depth = 0
    for j in range(i, len(s)):
        depth += {"(": 1, ")": -1}.get(s[j], 0)
        if depth == 0:
            return j + 1
    raise Unsupported("unbalanced parentheses")


def _bound(s: str, i: int) -> tuple[str, int]:
    if i < len(s) and s[i] == "(":
        j = _group(s, i)
        return s[i + 1 : j - 1], j
    m = re.match(r"-?[\w.]+", s[i:])
    if not m:
        raise Unsupported("integral bound")
    return m.group(0), i + m.end()


def _integrals(s: str) -> str:
    while "integral" in s:
        i = s.index("integral")
        j = i + len("integral")
        if s[j : j + 1] != "_":
            raise Unsupported("indefinite integral")
        lo, j = _bound(s, j + 1)
        if s[j : j + 1] != "^":
            raise Unsupported("integral upper bound")
        hi, j = _bound(s, j + 1)
        m = re.search(r"\bdif\s*([a-z])\b", s[j:])
        if not m:
            raise Unsupported("integral without dif")
        body, var = s[j : j + m.start()], m.group(1)
        s = s[:i] + f" Integral(({body}), ({var}, ({lo}), ({hi}))) " + s[j + m.end() :]
    return s


def _powers_of_funcs(s: str) -> str:
    """sin^2 (x) -> (sin(x))^2"""
    while True:
        m = re.search(r"\b(sin|cos|tan)\^(\(?[\w/]+\)?)\s*\(", s)
        if not m:
            return s
        start = m.end() - 1
        end = _group(s, start)
        s = s[: m.start()] + f"({m.group(1)}{s[start:end]})^{m.group(2)}" + s[end:]


def normalise(text: str) -> str:
    s = text.strip().strip("$").strip()
    s = s.replace("−", "-").replace("·", "*").replace("×", "*")
    s = re.sub(r"\bquad\b", " ", s)
    s = re.sub(r"\b([A-Za-z])_(\d)\b", r"\1\2", s)  # u_1 -> u1
    s = re.sub(r"\b([A-Za-z]\d?)\s+\(", r"\1(", s)  # 'u1 (x)' -> 'u1(x)' (function application)
    for g, rep in GREEK.items():
        s = re.sub(rf"\b{g}\b", rep, s)
    s = re.sub(r"\b([A-Za-z]\d?)'\(", r"\1__d(", s)  # f'(x) -> f__d(x)
    s = _integrals(s)
    s = _powers_of_funcs(s)
    s = re.sub(r"\be\^", "E^", s)
    s = re.sub(r"\bln\b", "log", s)
    return s


def to_sympy(text: str, env: dict | None = None):
    env = env or {}
    s = normalise(text)
    local = {"E": sp.E, "pi": sp.pi, "Integral": sp.Integral, "log": sp.log, **env}
    for name in set(re.findall(r"\b([A-Za-z]\d?)__d\(", s)):
        if f"{name}__d" not in local:
            if name in env and isinstance(env[name], sp.Lambda):
                lam = env[name]
                local[f"{name}__d"] = sp.Lambda(lam.variables, sp.diff(lam.expr, lam.variables[0]))
            else:
                f = env.get(name) or sp.Function(name)
                local[name] = f
                local[f"{name}__d"] = sp.Lambda(sp.Symbol("x_"), sp.Derivative(f(sp.Symbol("x_")), sp.Symbol("x_")))
    try:
        expr = parse_expr(s, local_dict=local, transformations=TRANSFORMS, evaluate=True)
    except (SyntaxError, TypeError, ValueError, AttributeError, IndexError, KeyError, RecursionError, OverflowError,
            NotImplementedError, sp.SympifyError, tokenize.TokenError) as e:  # malformed input is unsupported, never a crash
        raise Unsupported(f"parse: {s!r}") from e
    if isinstance(expr, sp.Basic):
        for sym in expr.free_symbols:
            if len(sym.name) > 1 and sym.name not in ALLOWED_NAMES and not re.fullmatch(r"[A-Za-z]\d", sym.name):
                raise Unsupported(f"multi-letter symbol {sym.name}")
    return expr


def equation(text: str, env: dict | None = None):
    """'lhs = rhs' -> lhs - rhs (single '=' only)."""
    s = text.strip().strip("$").strip().rstrip(".,")
    parts = re.split(r"(?<![<>!=])=(?!=)", s)
    if len(parts) != 2:
        raise Unsupported("not a single equation")
    return to_sympy(parts[0], env) - to_sympy(parts[1], env)

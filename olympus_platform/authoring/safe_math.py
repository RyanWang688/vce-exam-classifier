"""Evaluate model-written SymPy text without running model-written code.

Only a whitelisted namespace of SymPy functions is visible, builtins are removed, and text containing
attribute access, dunders, keywords or string literals is refused before it reaches the parser.
"""

from __future__ import annotations

import re

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_application,
    implicit_multiplication,
    parse_expr,
    standard_transformations,
)

_FORBIDDEN = re.compile(r"__|\bimport\b|\blambda\b|\bexec\b|\beval\b|\bglobals\b|\blocals\b|['\"`;\\]")
_ATTR = re.compile(r"\.\s*([A-Za-z_]\w*)")
ALLOWED_ATTRS = {"subs", "open", "Lopen", "Ropen", "lhs", "rhs", "evalf", "doit", "args", "as_set", "simplify", "expand",
                 "factor", "boundary", "inf", "sup", "is_positive", "is_negative", "n"}
MAX_LEN = 600

x, t, k, n, a, b, c, p, m, u, v, y, z, h, w, q, r, s = sp.symbols("x t k n a b c p m u v y z h w q r s", real=True)

SAFE = {
    "x": x, "t": t, "k": k, "n": n, "a": a, "b": b, "c": c, "p": p, "m": m, "u": u, "v": v, "y": y, "z": z, "h": h, "w": w,
    "q": q, "r": r, "s": s,
    "pi": sp.pi, "E": sp.E, "e": sp.E, "oo": sp.oo, "I": sp.I, "Rational": sp.Rational, "Integer": sp.Integer, "Float": sp.Float,
    "sqrt": sp.sqrt, "exp": sp.exp, "log": sp.log, "ln": sp.log, "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "asin": sp.asin,
    "acos": sp.acos, "atan": sp.atan, "Abs": sp.Abs, "abs": sp.Abs, "floor": sp.floor, "ceiling": sp.ceiling, "Min": sp.Min,
    "Max": sp.Max, "Piecewise": sp.Piecewise, "binomial": sp.binomial, "factorial": sp.factorial, "erf": sp.erf, "erfc": sp.erfc,
    "erfinv": sp.erfinv,
    "diff": sp.diff, "integrate": sp.integrate, "limit": sp.limit, "solve": sp.solve, "solveset": sp.solveset,
    "simplify": sp.simplify, "expand": sp.expand, "factor": sp.factor, "nsolve": sp.nsolve, "N": sp.N, "Sum": sp.Sum,
    "summation": sp.summation, "Interval": sp.Interval, "FiniteSet": sp.FiniteSet, "Union": sp.Union, "Reals": sp.S.Reals,
    "S": sp.S, "Eq": sp.Eq, "Ne": sp.Ne, "Lt": sp.Lt, "Le": sp.Le, "Gt": sp.Gt, "Ge": sp.Ge, "And": sp.And, "Or": sp.Or,
    "Symbol": sp.Symbol, "Function": sp.Function, "Lambda": sp.Lambda, "Tuple": sp.Tuple, "nroots": sp.nroots,
    "real_roots": sp.real_roots, "Poly": sp.Poly, "degree": sp.degree, "maximum": sp.maximum, "minimum": sp.minimum,
    "function_range": sp.calculus.util.function_range, "continuous_domain": sp.calculus.util.continuous_domain,
    "Normal": None, "Binomial": None,
}


class UnsafeText(ValueError):
    pass


def _norm_prob():
    from sympy import stats

    return {"Normal": stats.Normal, "Binomial": stats.Binomial, "P": stats.P, "E_": stats.E, "variance": stats.variance,
            "density": stats.density, "cdf": stats.cdf}


_SAFE = {k: v for k, v in SAFE.items() if v is not None}
_SAFE.update(_norm_prob())
# no split_symbols: a multi-letter name such as "area" or "framef" stays one name
TRANSFORMS = standard_transformations + (implicit_multiplication, implicit_application, convert_xor)


def _num(v):
    return float(sp.N(v)) if isinstance(v, sp.Basic) else v


def _round(v, nd=0):
    return sp.Float(round(_num(v), int(nd)), 15)


SAFE_BUILTINS = {"max": lambda *a: max(*a, key=_num) if len(a) > 1 else max(a[0], key=_num),
                 "min": lambda *a: min(*a, key=_num) if len(a) > 1 else min(a[0], key=_num),
                 "round": _round, "sorted": lambda xs: sorted(xs, key=_num), "len": len, "sum": lambda xs: sp.Add(*xs),
                 "list": list, "set": lambda xs: sp.FiniteSet(*xs)}
# names an item may not redefine: the functions and constants the checks themselves rely on
PROTECTED = {"diff", "integrate", "limit", "solve", "solveset", "simplify", "expand", "factor", "nsolve", "N", "Sum", "Eq", "Ne",
             "Lt", "Le", "Gt", "Ge", "And", "Or", "Interval", "FiniteSet", "Union", "Piecewise", "Rational", "sqrt", "exp", "log",
             "ln", "sin", "cos", "tan", "pi", "oo", "I", "S", "Lambda", "Tuple", "Abs", "abs", "max", "min", "round", "sum", "len",
             "binomial", "e", "Symbol", "Function"}


def evaluate(text: str, names: dict | None = None):
    """Parse and evaluate one SymPy expression from model text; `names` adds the item's own definitions."""
    if not isinstance(text, str) or not text.strip():
        raise UnsafeText("empty")
    if len(text) > MAX_LEN or _FORBIDDEN.search(text) or any(m not in ALLOWED_ATTRS for m in _ATTR.findall(text)):
        raise UnsafeText(f"refused: {text[:80]!r}")
    glob = {"__builtins__": {}, **_SAFE, **SAFE_BUILTINS, **(names or {})}
    return parse_expr(text, local_dict={}, global_dict=glob, transformations=TRANSFORMS, evaluate=True)


def define(definitions: list[dict]) -> dict:
    """Item definitions -> callable SymPy Lambdas (f(2) works) plus the plain expressions under name_expr."""
    names: dict = {}
    for d in definitions:
        var = sp.Symbol(d.get("variable") or "x", real=True)
        names_here = {**names, d.get("variable") or "x": var}
        expr = evaluate(d["expr"], names_here)
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,15}", d["name"]) or d["name"] in PROTECTED:
            raise UnsafeText(f"bad definition name {d['name']!r}")
        names[d["name"]] = sp.Lambda(var, expr) if d.get("variable") else expr
        names[d["name"] + "_expr"] = expr
    return names


def truth(claim: str, names: dict, samples=(0.37, 1.21, 2.9)) -> bool | None:
    """True/False when a claim can be decided exactly or, for identities in one free symbol, at sample points; None if not."""
    val = evaluate(claim, names)
    if val is sp.true or val is True:
        return True
    if val is sp.false or val is False:
        return False
    if isinstance(val, sp.Equality):
        diff = sp.simplify(val.lhs - val.rhs)
        if diff == 0:
            return True
        free = diff.free_symbols
        if not free:
            try:
                return abs(complex(sp.N(diff, 30))) < 1e-9
            except TypeError:
                return None
        if len(free) == 1:
            s0 = next(iter(free))
            try:
                return all(abs(complex(sp.N(diff.subs(s0, v), 30))) < 1e-9 for v in samples)
            except TypeError:
                return None
        return None
    if isinstance(val, sp.core.relational.Relational) and not val.free_symbols:
        try:
            return bool(val)
        except TypeError:
            return None
    return None

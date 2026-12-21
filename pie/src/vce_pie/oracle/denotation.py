"""Bounded, student-only algebra. Preserve partial-function domains before cancellation."""

import ast
import re
from dataclasses import dataclass

import sympy as s

X, K = s.symbols("x k", real=True)
R = s.S.Reals


def check(ok):
    if not ok:
        raise ValueError("Unresolved printed expression, domain or choice.")


def half(edge, op):
    if op in (">", ">="):
        return s.Interval(edge, s.oo, left_open=op == ">")
    return s.Interval(-s.oo, edge, right_open=op == "<")


def affine(expr, var, op):
    p = s.Poly(expr, var, domain=s.QQ)
    check(p.degree() == 1)
    a, b = p.all_coeffs()
    return half(-b / a, op if a > 0 else op.translate(str.maketrans("<>", "><")))


@dataclass(frozen=True)
class Term:
    value: object
    domain: object = R
    radical: bool = False


def parse(source, allow_k=False):
    # Do not evaluate Python or pass printed code to sympify.
    toks = re.findall(r"\d+|sqrt|[xk()+*/^-]", source)
    check(
        source.count("^") <= 3
        and "**" not in source
        and 0 < len(toks) <= 48
        and "".join(toks) == re.sub(r"\s+", "", source)
    )
    compiled = []
    previous = ""
    for token in toks:
        if token.isdigit():
            check(len(token) <= 4 and not previous.isdigit())
        if (previous == ")" or previous in ("x", "k") or previous.isdigit()) and (
            token in ("(", "x", "k", "sqrt") or token.isdigit()
        ):
            compiled.append("*")
        compiled.append("**" if token == "^" else token)
        previous = token
    try:
        root = ast.parse("".join(compiled), mode="eval").body
    except SyntaxError as exc:
        raise ValueError("Malformed printed formula") from exc

    def visit(t):
        if isinstance(t, ast.Constant) and type(t.value) is int:
            return Term(s.Integer(t.value))
        if isinstance(t, ast.Name):
            check(t.id == "x" or (allow_k and t.id == "k"))
            return Term(X if t.id == "x" else K)
        if isinstance(t, ast.UnaryOp) and isinstance(t.op, (ast.USub, ast.UAdd)):
            a = visit(t.operand)
            return Term(
                -a.value if isinstance(t.op, ast.USub) else a.value, a.domain, a.radical
            )
        if isinstance(t, ast.Call):
            check(
                isinstance(t.func, ast.Name)
                and t.func.id == "sqrt"
                and len(t.args) == 1
            )
            a = visit(t.args[0])
            check(not a.radical and not a.value.has(K))
            return Term(s.sqrt(a.value), a.domain & affine(a.value, X, ">="), True)
        check(isinstance(t, ast.BinOp))
        a = visit(t.left)
        if isinstance(t.op, ast.Pow):
            check(
                isinstance(t.right, ast.Constant)
                and 1 <= t.right.value <= 6
                and not a.radical
            )
            check(
                s.Poly(a.value, X, K).total_degree() * t.right.value <= 8
                and not a.value.is_Pow
            )
            return Term(a.value**t.right.value, a.domain)
        b = visit(t.right)
        domain = a.domain & b.domain
        rad = a.radical or b.radical
        if isinstance(t.op, ast.Div):
            if b.radical:
                check(b.value.is_Pow and b.value.exp == s.Rational(1, 2))
                domain &= affine(b.value.base, X, ">")
            else:
                check(b.value.is_Rational and b.value != 0)
            return Term(a.value / b.value, domain, rad)
        check(isinstance(t.op, (ast.Add, ast.Sub, ast.Mult)))
        val = (
            a.value * b.value
            if isinstance(t.op, ast.Mult)
            else a.value - b.value
            if isinstance(t.op, ast.Sub)
            else a.value + b.value
        )
        if not rad:
            check(s.Poly(val, X, K).total_degree() <= 8)
        return Term(val, domain, rad)

    try:
        return visit(root)
    except (s.PolynomialError, s.polys.polyerrors.CoercionFailed) as exc:
        raise ValueError("Unsupported polynomial domain") from exc


def poly(source, allow_k=False):
    v = parse(source, allow_k)
    check(v.domain == R and not v.radical)
    return s.expand(v.value)


def option(text, var):
    m = re.fullmatch(r"(\|x\||[xyk])\s*(>=|<=|>|<)\s*(-?\d{1,4})", text)
    check(m and (m[1] == var or (m[1] == "|x|" and var == "x")))
    edge = int(m[3])
    right = half(edge, m[2])
    if m[1] == var:
        return right
    left = half(-edge, m[2].translate(str.maketrans("<>", "><")))
    return right.union(left) if ">" in m[2] else right.intersect(left)


def decide(stem, opts):
    """Consume a complete task clause. Unknown conditions are not dropped."""
    var = "x"
    if m := re.fullmatch(r"What is the real domain of f\(x\) = (.+)\?", stem):
        target = parse(m[1]).domain
    elif m := re.fullmatch(r"Find the range of f\(x\) = (.+) on the real line\.", stem):
        var = "y"
        p = s.Poly(poly(m[1]), X)
        check(p.degree() == 2)
        a, b, c = p.all_coeffs()
        target = half(c - b * b / (4 * a), ">=" if a > 0 else "<=")
    elif m := re.fullmatch(
        r"For which k is (.+) strictly positive for every real x\?", stem
    ):
        var = "k"
        p = s.Poly(poly(m[1], True), X)
        check(p.degree() == 2)
        a, b, c = p.all_coeffs()
        check(a.is_positive and a.is_Rational)
        target = affine(c - b * b / (4 * a), K, ">")
    elif m := re.fullmatch(
        r"For real x, which condition is necessary and sufficient for (.+?) (>=|<=|>|<) (.+)\?",
        stem,
    ):
        delta = poly(m[1]) - poly(m[3])
        check(s.Poly(delta, X).degree() <= 2)
        target = s.solve_univariate_inequality(
            s.Rel(delta, 0, m[2]), X, relational=False
        )
    elif m := re.fullmatch(r"Find the derivative of (.+)\.", stem):
        target = s.diff(poly(m[1]), X)
        var = None
    else:
        raise ValueError("No complete mathematical task")
    alternatives = [option(o, var) if var else poly(o) for o in opts]
    check(
        len(alternatives) == len(set(alternatives)) == 5
        and alternatives.count(target) == 1
    )
    return alternatives.index(target)

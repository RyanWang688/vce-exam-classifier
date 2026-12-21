"""Independent multiple-choice solving (olympus-solver/1, MC).

Input: the student view of a multiple-choice question (stem + options only). The stem is solved to an exact value
without looking at the options; then exactly one option must equal that value. No option, or more than one,
means abstention. The options are never used to steer the solving, and no teacher-only field is read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import sympy as sp

from olympus_platform.solver.exact import exact
from olympus_platform.solver.typmath import Unsupported, to_sympy

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "zero": 0, "no": 0}


@dataclass
class MCResult:
    status: str  # solved | abstained
    value: str = ""
    choice: str = ""
    method: str = ""
    reason: str = ""
    matches: list = field(default_factory=list)


def _v(s, env=None):
    return exact(to_sympy(s, env or {}))


def _rule(seg):
    """'y=6x^4+3' or 'f(x)=2x+1' -> (expr in x, x)."""
    m = re.fullmatch(r"\s*(?:y|[a-zA-Z]\(\s*x\s*\))\s*=\s*(.+?)\s*", seg)
    x = sp.Symbol("x")
    return (to_sympy(m.group(1)), x) if m else (to_sympy(seg), x)


def _interval(seg):
    m = re.fullmatch(r"\s*\[\s*([^,]+),\s*([^\]]+)\]\s*", seg)
    return (_v(m.group(1)), _v(m.group(2))) if m else None


def solve_stem(text: str):
    """(exact value, method) or raises Unsupported with the reason."""
    from olympus_platform.solver.independent import State, _read

    st = State()
    _read(text, st)
    env, _segs = st.env, re.findall(r"\$([^$]+)\$", text)
    x = sp.Symbol("x")
    low = text.lower()

    m = re.search(r"area under the graph of \$([^$]+)\$ on \$([^$]+)\$", text)
    if m:
        f, _ = _rule(m.group(1))
        a, b = _interval(m.group(2))
        crossing = sp.solveset(f, x, sp.Interval.open(a, b))
        if crossing is not sp.S.EmptySet:
            raise Unsupported("the graph crosses the axis; signed and total area differ")
        return abs(sp.integrate(f, (x, a, b))), "definite integral of a function of one sign"
    m = re.search(r"mean value of \$([^$]+)\$ on \$([^$]+)\$", text)
    if m:
        name = m.group(1).strip()
        f = env[name](x) if name in env else _rule(name)[0]
        a, b = _interval(m.group(2))
        return sp.integrate(f, (x, a, b)) / (b - a), "average value (1/(b-a)) * integral"
    m = re.search(r"gradient of the chord joining the points at \$x=([^$]+)\$ and \$x=([^$]+)\$", text)
    if m:
        name, fn = next(iter(env.items()))
        a, b = _v(m.group(1)), _v(m.group(2))
        return (fn(b) - fn(a)) / (b - a), "chord gradient (f(b)-f(a))/(b-a)"
    m = re.search(r"local rate of change of \$([^$]+)\$ at \$x=([^$]+)\$", text)
    if m:
        f, _ = _rule(m.group(1))
        return sp.diff(f, x).subs(x, _v(m.group(2))), "derivative at the point"
    m = re.search(r"slope of the normal to \$([^$]+)\$ at \$x=([^$]+)\$", text)
    if m:
        f, _ = _rule(m.group(1))
        d = sp.diff(f, x).subs(x, _v(m.group(2)))
        if d == 0:
            raise Unsupported("vertical normal")
        return -1 / d, "normal slope -1/f'(a)"
    m = re.search(r"The graph \$([^$]+)\$ is translated \$([^$]+)\$ units? (right|left) and \$([^$]+)\$ units? (up|down)\. "
                  r"Its new height at \$x=([^$]+)\$", text)
    if m:
        f, _ = _rule(m.group(1))
        h = _v(m.group(2)) * (1 if m.group(3) == "right" else -1)
        k = _v(m.group(4)) * (1 if m.group(5) == "up" else -1)
        return f.subs(x, _v(m.group(6)) - h) + k, "y=f(x-h)+k"
    m = re.search(r"The quadratic \$([^$]+)\$ has a repeated real zero\. The value of \$?([a-z])\$? is", text)
    if m:
        q, k = to_sympy(m.group(1)), sp.Symbol(m.group(2))
        sols = sp.solve(sp.discriminant(q, x), k)
        if len(sols) != 1:
            raise Unsupported(f"{len(sols)} values make the discriminant zero")
        return sols[0], "discriminant = 0"
    m = re.search(r"The (minimum|maximum) value of \$([^$]+)\$ is", text)
    if m:
        f = to_sympy(m.group(2))
        crit = sp.solve(sp.diff(f, x), x)
        lead = sp.Poly(f, x).LC() if f.is_polynomial(x) else None
        if len(crit) != 1 or lead is None or (lead > 0) != (m.group(1) == "minimum"):
            raise Unsupported("extremum not global")
        return f.subs(x, crit[0]), "vertex of the quadratic"
    m = re.search(r"For \$([^$]+)\$, the preimage of \$([^$]+)\$ is", text)
    if m:
        f, _ = _rule(m.group(1))
        sols = [s for s in sp.solve(f - _v(m.group(2)), x) if s.is_real]
        if len(sols) != 1:
            raise Unsupported(f"{len(sols)} preimages")
        return sols[0], "solve f(x)=c"
    m = re.search(r"The period of \$([^$]+)\$ is", text)
    if m:
        f, _ = _rule(m.group(1))
        p = sp.periodicity(f, x)
        if p is None:
            raise Unsupported("not periodic")
        return p, "fundamental period"
    m = re.search(r"The solution of \$([^$]+)\$ is", text)
    if m:
        lhs, rhs = m.group(1).split("=", 1)
        xr = sp.Symbol("x", real=True)
        e = (to_sympy(lhs) - to_sympy(rhs)).subs(x, xr)
        sols = [s for s in sp.solve(e, xr) if s.is_real and sp.simplify(e.subs(xr, s)) == 0]
        if len(sols) != 1:
            raise Unsupported(f"{len(sols)} real solutions")
        return sols[0], "solve the equation on its domain"
    m = re.search(r"variance \$([^$]+)\$ then the variance of \$([^$]+)\$ is", text)
    if m:
        lin = to_sympy(m.group(2).replace("X", "x"))
        if not lin.is_polynomial(x) or sp.degree(lin, x) != 1:
            raise Unsupported("not a linear transformation")
        return sp.Poly(lin, x).LC() ** 2 * _v(m.group(1)), "Var(aX+b) = a^2 Var(X)"
    m = re.search(r"mean \$([^$]+)\$ and standard deviation \$([^$]+)\$\. Its standardised value at \$([^$]+)\$", text)
    if m:
        mu, sd, v = (_v(m.group(i)) for i in (1, 2, 3))
        return (v - mu) / sd, "z = (x - mu)/sigma"
    m = re.search(r"holds \$(\d+)\$ (\w+) and \$(\d+)\$ (\w+) \w+\. Two are drawn without replacement\. Given that the first is "
                  r"(\w+), the probability that the second is (\w+)", text)
    if m:
        cnt = {m.group(2): int(m.group(1)), m.group(4): int(m.group(3))}
        if m.group(5) not in cnt or m.group(6) not in cnt:
            raise Unsupported("colour not in the bag")
        total = sum(cnt.values())
        left = cnt[m.group(6)] - (m.group(5) == m.group(6))
        return sp.Rational(left, total - 1), "conditional draw without replacement"
    m = re.search(r"sample of \$(\d+)\$ items contains \$(\d+)\$ defects?\. A second sample of \$(\d+)\$ items contains \$(\d+)\$ "
                  r"defects?\. The combined sample proportion", text)
    if m:
        n1, d1, n2, d2 = (int(m.group(i)) for i in range(1, 5))
        return sp.Rational(d1 + d2, n1 + n2), "pooled proportion"
    m = re.search(r"\$(\d+)\$ independent trials with success probability \$([^$]+)\$\. The probability of exactly (\w+) success", text)
    if m and m.group(3) in WORDS:
        n, p, k = int(m.group(1)), _v(m.group(2)), WORDS[m.group(3)]
        return sp.binomial(n, k) * p**k * (1 - p) ** (n - k), "binomial pmf"
    if st.densities and re.search(r"\bits mean is\b", low):
        dens, var, lo, hi = st.densities[-1]
        if sp.simplify(sp.integrate(dens, (var, lo, hi)) - 1) != 0:
            raise Unsupported("density does not integrate to 1")
        return sp.integrate(var * dens, (var, lo, hi)), "E(X) = integral of x f(x)"
    m = re.search(r"starts with \$([a-z])_(\d+)\s*=\s*([^$]+)\$ and satisfies \$\1_\(n\s*\+\s*1\)\s*=\s*([^$]+)\$\. "
                  r"Find \$\1_(\d+)\$", text)
    if m:
        name, start, target = m.group(1), int(m.group(2)), int(m.group(5))
        rule = to_sympy(re.sub(rf"(?<![A-Za-z]){name}_n(?![A-Za-z0-9])", "U", m.group(4)))
        if target < start or target - start > 50 or rule.free_symbols - {sp.Symbol("U")}:
            raise Unsupported("recurrence outside the supported form")
        u = _v(m.group(3))
        for _ in range(target - start):
            u = exact(rule.subs(sp.Symbol("U"), u))
        return u, "iterate the first-order recurrence"
    m = re.search(r"\b(Two|Three|Four|Five|\d+) independent \w+ each \w+ with probability \$([^$]+)\$\. [^.]*?\bonly when "
                  r"(?:both|all|every one) \w+, and always then\.", text)
    if m:  # 'only when all ..., and always then': the event is exactly the intersection of n independent events
        n = {"two": 2, "three": 3, "four": 4, "five": 5}.get(m.group(1).lower()) or int(m.group(1))
        return _v(m.group(2)) ** n, "product of independent probabilities"
    m = re.search(r"\bFind \$([^$]+)\$\.", text) or re.search(r"\bthe value of \$([^$]+)\$ is\s*$", text.strip())
    if m and env:
        e = exact(sp.simplify(to_sympy(m.group(1), env).doit()))
        if e.free_symbols:
            raise Unsupported("unknowns remain")
        return e, "evaluate with the defined functions"
    raise Unsupported("stem type not recognised")


def option_value(opt: str):
    m = re.match(r"^\s*([A-E])\.\s*(.+)$", opt)
    if not m:
        raise Unsupported(f"option {opt!r}")
    return m.group(1), to_sympy(m.group(2))


def solve_mc(student_question: dict) -> MCResult:
    from olympus_platform.solver.independent import FORBIDDEN

    leaked = [f for f in FORBIDDEN if f in student_question]
    if leaked:
        raise PermissionError(f"independent solver received teacher-only fields: {leaked}")
    try:
        value, how = solve_stem(student_question.get("context_text", ""))
        value = exact(sp.simplify(value))
    except (Unsupported, NotImplementedError, TypeError, ValueError, ZeroDivisionError, AttributeError, KeyError, IndexError,
            StopIteration) as e:
        return MCResult("abstained", reason=f"{type(e).__name__}: {str(e)[:120]}")
    matches = []
    for opt in student_question.get("options", ()):
        try:
            lab, ov = option_value(opt)
        except Unsupported:
            continue
        if sp.simplify(ov - value) == 0:
            matches.append(lab)
    val = str(value).replace("**", "^")
    if len(matches) != 1:
        return MCResult("abstained", value=val, method=how, matches=matches,
                        reason="no option equals the independent value" if not matches else f"options {matches} all equal it")
    return MCResult("solved", value=val, choice=matches[0], method=how, matches=matches)

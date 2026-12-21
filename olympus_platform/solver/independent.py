"""Independent solver (olympus-solver/1). Input: the STUDENT view of a question only.

It never receives answer keys, rubric, solutions, verification status or MC keys: `solve_question` refuses an
input that carries any of them. Conditions are rebuilt from the printed text (definitions, domains,
densities, given equations, identities), carried forward across the parts of one question, and solved
with SymPy. Every result is a complete real solution set or an abstention with a reason. Nothing is guessed.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

import sympy as sp

from olympus_platform.solver import tasks
from olympus_platform.solver.exact import exact
from olympus_platform.solver.figure import strip_figures
from olympus_platform.solver.typmath import Unsupported, equation, to_sympy

SOLVER = "olympus-solver/1"
FORBIDDEN = ("answer_keys", "rubric", "solution", "verification", "mc_key", "mc_key_status", "distractors")
MATH = re.compile(r"\$([^$]+)\$")
DEF = re.compile(r"^\s*([A-Za-z](?:_?\d)?)\s*\(\s*([a-z])\s*\)\s*=\s*([^=<>]+?)\s*[,.]?\s*$")
DOMAIN = re.compile(r"^\s*([-\w/.()*+ ]+?)\s*<=\s*([a-z])\s*<=\s*([-\w/.()*+ ]+?)\s*[,.]?\s*$")
TARGET = re.compile(r"(?:find|determine|obtain|calculate)\b[^.?]*?(?:\$(\w+)\$|(coefficients))", re.IGNORECASE)
STOP_CARRY = re.compile(r"\b(instead|replace|now (?:lasts|changes))\b", re.IGNORECASE)


@dataclass
class Result:
    part_id: str
    status: str  # solved | abstained
    answer: str = ""
    components: dict = field(default_factory=dict)
    method: str = ""
    reason: str = ""
    checks: list = field(default_factory=list)
    primary: tuple = ()  # components that answer the question; the rest (e.g. where a maximum occurs) are working only


@dataclass
class State:
    env: dict = field(default_factory=dict)
    domains: dict = field(default_factory=dict)
    densities: list = field(default_factory=list)  # (expr, var, lo, hi)
    facts: list = field(default_factory=list)  # expr == 0
    identities: list = field(default_factory=list)  # (expr, var) == 0 for all var
    solved: dict = field(default_factory=dict)
    extra: dict = field(default_factory=dict)  # figures, stem, and task-family models (see tasks.py)


def _segments(text: str) -> list[str]:
    out = []
    for m in MATH.findall(text or ""):
        out += [s.strip() for s in re.split(r"\bquad\b", m) if s.strip()]
    return out


def _sub(e, st: State):
    return e.subs(st.solved) if isinstance(e, sp.Basic) else e


def _read(text: str, st: State, carry: bool = True):
    """Absorb definitions, domains, densities and given equations from one block of printed text."""
    segs = _segments(text)
    for v in re.findall(r"\$\s*([a-z])\s+in\s+RR\s*\$", text or ""):
        st.domains[sp.Symbol(v)] = (-sp.oo, sp.oo)
    sentences = re.split(r"(?<=[.?])\s+", text or "")
    new_facts, new_ids = [], []
    last_def = None
    for seg in segs:
        d = DEF.match(seg)
        if d and not re.search(r"[<>]", d.group(3)):
            name, var, rhs = d.group(1).replace("_", ""), sp.Symbol(d.group(2)), d.group(3)
            try:
                st.env[name] = sp.Lambda(var, to_sympy(rhs, st.env))
            except Unsupported:
                continue
            last_def = (name, var)
            continue
        dm = DOMAIN.match(seg)
        if dm:
            try:
                lo, hi = to_sympy(dm.group(1), st.env), to_sympy(dm.group(3), st.env)
            except Unsupported:
                continue
            var = sp.Symbol(dm.group(2))
            st.domains[var] = (lo, hi)
            sent = next((s for s in sentences if seg in s), "")
            if last_def and "density" in sent.lower():
                st.densities.append((st.env[last_def[0]](last_def[1]), last_def[1], lo, hi))
            continue
        if "=" in seg and not re.search(r"[<>]=?|\bin\b|\{", seg):
            try:
                e = equation(seg, st.env)
            except Unsupported:
                continue
            sent = next((s for s in sentences if seg in s), text)
            if re.search(r"for all", sent, re.IGNORECASE):
                free = [s for s in e.free_symbols if s.name in ("x", "t")]
                if free:
                    new_ids.append((e, free[0]))
                    continue
            new_facts.append(e)
    # density given inline: "density ... is $EXPR$ for $a <= x <= b$"
    for m in re.finditer(r"density.*?\$([^$]+)\$\s*for\s*\$([^$]+)\$", text or "", re.IGNORECASE):
        dm = DOMAIN.match(m.group(2))
        if dm and not DEF.match(m.group(1)):
            try:
                st.densities.append((to_sympy(m.group(1), st.env), sp.Symbol(dm.group(2)),
                                     to_sympy(dm.group(1), st.env), to_sympy(dm.group(3), st.env)))
            except Unsupported:
                pass
    if carry:
        st.facts += new_facts
        st.identities += new_ids
    return new_facts, new_ids


def _fmt(v) -> str:
    return str(exact(v)).replace("**", "^")


def _nonneg_poly(expr, var, lo, hi) -> str:
    """Z3 proof that a polynomial density is non-negative on [lo, hi]; 'unknown' when outside its reach."""
    try:
        import z3
    except ImportError:
        return "z3_unavailable"
    poly = sp.Poly(sp.expand(expr), var) if expr.is_polynomial(var) else None
    if poly is None or not all(c.is_Rational for c in poly.all_coeffs()) or not (lo.is_Rational and hi.is_Rational):
        return "unknown"
    x = z3.Real("x")
    zexpr = sum(z3.RealVal(str(c)) * x**i for (i,), c in zip(poly.monoms(), poly.coeffs(), strict=True))
    s = z3.Solver()
    s.add(x >= z3.RealVal(str(lo)), x <= z3.RealVal(str(hi)), zexpr < 0)
    return "proved" if s.check() == z3.unsat else "refuted"


def _solve_constants(targets, st: State, pid: str, all_values: bool) -> Result:
    eqs = [_sub(e, st) for e in st.facts]
    for dens, var, lo, hi in st.densities:
        if dens.free_symbols & set(targets):
            eqs.append(sp.integrate(dens, (var, lo, hi)) - 1)
    for e, var in st.identities:
        if _sub(e, st).free_symbols & set(targets):
            rng = random.Random(7)
            pts = [sp.Rational(rng.randint(1, 97), rng.randint(5, 23)) for _ in range(len(targets) + 3)]
            eqs += [sp.simplify(_sub(e, st).subs(var, p)) for p in pts]
    eqs = [sp.simplify(e.doit()) for e in eqs if isinstance(e, sp.Basic) and e.free_symbols & set(targets)]
    if not eqs:
        return Result(pid, "abstained", reason="no condition involving the unknowns was found in the text")
    sols = sp.solve(eqs, targets, dict=True)
    sols = [s for s in sols if all(v.is_real for v in s.values()) and len(s) == len(targets)]
    if not sols:
        return Result(pid, "abstained", reason="conditions have no real solution (or SymPy could not solve them)")
    checks = []
    for e, var in st.identities:  # verify the identity holds after solving
        for s in sols:
            resid = sp.simplify(_sub(e, st).subs(s))
            checks.append({"identity_holds": resid == 0})
    for dens, var, lo, hi in st.densities:
        if dens.free_symbols & set(targets):
            for s in sols:
                checks.append({"density_nonnegative": _nonneg_poly(dens.subs(s), var, lo, hi)})
    if any(c.get("identity_holds") is False for c in checks) or any(c.get("density_nonnegative") == "refuted" for c in checks):
        return Result(pid, "abstained", reason="a solution failed its own check", checks=checks)
    if len(sols) > 1 and not all_values:
        ans = " or ".join(", ".join(f"{k}={_fmt(v)}" for k, v in s.items()) for s in sols)
        return Result(pid, "abstained", answer=ans, reason="several solutions satisfy the printed conditions", checks=checks)
    if len(sols) == 1:
        st.solved.update(sols[0])
    names = {k: k.name.replace("lamda", "lambda") for k in targets}
    ans = " or ".join(", ".join(f"{names[k]}={_fmt(v)}" for k, v in s.items()) for s in sols)
    return Result(pid, "solved", answer=ans, components={names[k]: [_fmt(s[k]) for s in sols] for k in targets},
                  method="sympy.solve on reconstructed conditions", checks=checks)


def _single_function(st: State):
    fs = [(n, f) for n, f in st.env.items() if isinstance(f, sp.Lambda) and n[0].isupper() or n in ("D", "f", "v", "E")]
    return fs[-1] if fs else None


def _task(text: str, st: State, pid: str) -> Result:
    low = (text or "").lower()
    m = re.search(r"formula for \$pr\(\s*x\s*>\s*([a-z])\s*\)\$", low)
    if m and st.densities:
        dens, var, lo, hi = st.densities[-1]
        dens = _sub(dens, st)
        if dens.free_symbols - {var}:
            return Result(pid, "abstained", reason="density still has unknown constants")
        t = sp.Symbol(m.group(1))
        surv = sp.factor(sp.integrate(dens, (var, t, hi)))
        return Result(pid, "solved", answer=_fmt(surv), components={"Pr": [_fmt(surv)]}, method="integrate density tail")
    if "inverse function" in low:
        fn = next(((n, f) for n, f in reversed(st.env.items()) if isinstance(f, sp.Lambda)), None)
        if not fn:
            return Result(pid, "abstained", reason="no function defined")
        lam = fn[1]
        x, y = lam.variables[0], sp.Symbol("y")
        xr = sp.Symbol(x.name, real=True)
        dom = st.domains.get(x, (-sp.oo, sp.oo))
        rng = sp.calculus.util.function_range(lam.expr, x, sp.Interval(*dom))
        if not isinstance(rng, sp.Interval):
            return Result(pid, "abstained", reason="range is not a single interval")
        # pick the branch that really inverts f at two interior points of the range (numerical check)
        lo_r = rng.start if rng.start.is_finite else rng.end - 10
        hi_r = rng.end if rng.end.is_finite else rng.start + 10
        probes = [lo_r + (hi_r - lo_r) * sp.Rational(1, 3), lo_r + (hi_r - lo_r) * sp.Rational(2, 3)]
        inv = []
        for cand in sp.solve(sp.Eq(y, lam.expr.subs(x, xr)), xr):
            ok = True
            for y0 in probes:
                v = complex(sp.N(cand.subs(y, y0)))
                if abs(v.imag) > 1e-9 or abs(complex(sp.N(lam.expr.subs(x, v.real))) - complex(sp.N(y0))) > 1e-7:
                    ok = False
            if ok:
                inv.append(cand)
        if len(inv) != 1:
            return Result(pid, "abstained", reason=f"{len(inv)} candidate inverse branches passed the check")
        rule = _fmt(inv[0].subs(y, sp.Symbol(x.name)))
        dom_txt = _interval_text(rng, "x")
        return Result(pid, "solved", answer=dom_txt, components={"rule": [rule], "domain": [dom_txt]},
                      method="solve y=f(x); domain = range of f")
    if re.search(r"rising fastest|increasing fastest|time of maximum|maximum depth|range", low):
        fn = next(((n, f) for n, f in reversed(st.env.items()) if isinstance(f, sp.Lambda)), None)
        if not fn:
            return Result(pid, "abstained", reason="no function defined")
        lam = fn[1]
        v = lam.variables[0]
        if v not in st.domains:
            return Result(pid, "abstained", reason="no domain stated for the function")
        lo, hi = st.domains[v]
        comps = {}
        if re.search(r"rising fastest|increasing fastest", low):
            d = sp.diff(lam.expr, v)
            tm, val = _argmax(d, v, lo, hi)
            if tm is None:
                return Result(pid, "abstained", reason="maximum of the rate not unique")
            comps = {"time": [f"{v}={_fmt(tm)}"], "rate": [_fmt(val)]}
        else:
            if "range" in low:
                comps["range"] = [_interval_text(sp.calculus.util.function_range(lam.expr, v, sp.Interval(lo, hi)), None)]
            if "asymptote" in low:
                lims = {sp.limit(lam.expr, v, b) for b in (lo, hi) if not b.is_finite}
                lims = [z for z in lims if z.is_finite]
                if len(lims) != 1:
                    return Result(pid, "abstained", reason="no single horizontal asymptote")
                comps["asymptote"] = [f"y={_fmt(lims[0])}"]
            if re.search(r"time of maximum|maximum depth", low):
                tm, _ = _argmax(lam.expr, v, lo, hi)
                if tm is None:
                    return Result(pid, "abstained", reason="maximum not unique")
                comps["time"] = [f"{v}={_fmt(tm)}"]
        ans = "; ".join(c[0] for c in comps.values())
        return Result(pid, "solved", answer=ans, components=comps, method="critical points and endpoints on the stated domain")
    m = re.search(r"find \$(\w)'\(x\)\$ in terms of \$(\w)\(x\)\$", text or "", re.IGNORECASE)
    if m:
        name, inner = m.group(1), m.group(2)
        x = sp.Symbol("x")
        g = sp.Function(inner)
        outer = st.env.get(name)
        if not isinstance(outer, sp.Lambda):
            return Result(pid, "abstained", reason="function not defined")
        generic = outer.expr.subs(st.env[inner](x), g(x)) if inner in st.env else outer.expr
        d = sp.diff(generic, x)
        return Result(pid, "solved", answer=str(d), components={"derivative": [str(d)]}, method="chain rule with generic inner function")
    t = TARGET.search(text or "")
    if t:
        if t.group(2):  # coefficients: unknown constants of the defined functions
            consts = set()
            for f in st.env.values():
                if isinstance(f, sp.Lambda):
                    consts |= {s for s in f.expr.free_symbols if s.name.isupper() and len(s.name) == 1}
            targets = sorted(consts, key=lambda s: s.name)
        else:
            nm = t.group(1).replace("lambda", "lamda")
            if not re.fullmatch(r"[a-z]|lamda|mu|sigma", nm):
                return Result(pid, "abstained", reason=f"target {nm} is not an unknown constant")
            targets = [sp.Symbol(nm)]
        if not targets:
            return Result(pid, "abstained", reason="no unknown constants")
        return _solve_constants(targets, st, pid, all_values=bool(re.search(r"all possible values", low)))
    return Result(pid, "abstained", reason="task type not recognised")


def _argmax(expr, v, lo, hi):
    cands = {lo, hi}
    try:
        crit = sp.solveset(sp.diff(expr, v), v, sp.Interval(lo, hi))
    except (NotImplementedError, ValueError):
        return None, None
    if not isinstance(crit, sp.FiniteSet):
        return None, None
    cands |= set(crit)
    vals = {c: exact(sp.simplify(expr.subs(v, c))) for c in cands}
    best = max(vals.values(), key=lambda z: float(z))
    winners = [c for c, z in vals.items() if sp.simplify(z - best) == 0]
    return (winners[0], best) if len(winners) == 1 else (None, None)


def _interval_text(iv, var):
    if isinstance(iv, sp.Interval):
        if var and iv.end == sp.oo and iv.left_open:
            return f"{var}>{_fmt(iv.start)}"
        lb = "(" if iv.left_open else "["
        rb = ")" if iv.right_open else "]"
        return f"{lb}{_fmt(iv.start)}, {_fmt(iv.end)}{rb}"
    return str(iv)


def solve_question(student_question: dict) -> list[Result]:
    """student_question: the student view (as served to a student). Refuses teacher-only fields."""
    leaked = [f for f in FORBIDDEN if f in student_question or any(f in p for p in student_question.get("parts", ()))]
    if leaked:
        raise PermissionError(f"independent solver received teacher-only fields: {leaked}")
    st = State()
    stem = student_question.get("context_text", "")
    _read(strip_figures(stem), st)
    tasks.read_stem(stem, st)
    base = (dict(st.solved), list(st.facts), list(st.identities))  # what the stem itself states
    out = []
    for p in student_question.get("parts", ()):
        snapshot = (dict(st.solved), list(st.facts), list(st.identities))
        carry = not STOP_CARRY.search(p.get("text", ""))
        if not carry:  # "Instead ...": a new scenario built on the stem only, not on earlier parts' givens
            st.solved, st.facts, st.identities = dict(base[0]), list(base[1]), list(base[2])
        try:
            text = tasks.preread_path(p.get("text", ""), st)
            _read(text, st, carry=True)
            r = tasks.dispatch(text, st, p["id"]) or _task(text, st, p["id"])
        except (Unsupported, NotImplementedError, TypeError, ValueError, ZeroDivisionError, AttributeError, KeyError,
                IndexError) as e:
            r = Result(p["id"], "abstained", reason=f"{type(e).__name__}: {str(e)[:120]}")
        r.method = r.method and f"{SOLVER}: {r.method}"
        out.append(r)
        if not carry:  # a part that changes the scenario must not leak its conditions forward
            st.solved, st.facts, st.identities = snapshot
    return out

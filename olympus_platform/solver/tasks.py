"""Task families of olympus-solver beyond constants and single-function analysis.

Each handler reads only the student-visible text (and figures, read by `figure.py`) of the question so far,
returns a Result when it recognises its task, and None when it does not. A handler that recognises a task but
cannot finish it returns an abstention with a reason; it never guesses.

Families: figure rules, triangle area on a curve and constrained optimisation, accumulation with capacity
and load, rates along a parametrised path (including a changed exponent), conditional and order-statistic
probability, binomial counts, discrete maps from dot plots, straight-line kinematics, plain evaluation,
differentiation of the defined functions, threshold intervals.
"""

from __future__ import annotations

import itertools
import re

import sympy as sp

from olympus_platform.solver import figure
from olympus_platform.solver.exact import exact
from olympus_platform.solver.typmath import Unsupported, to_sympy

WORD_N = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "zero": 0, "no": 0}
FRACTION_WORDS = {"half": sp.Rational(1, 2), "third": sp.Rational(1, 3), "quarter": sp.Rational(1, 4), "fifth": sp.Rational(1, 5),
                  "sixth": sp.Rational(1, 6), "eighth": sp.Rational(1, 8)}


def _fmt(v) -> str:
    return str(exact(v)).replace("**", "^")


def _R(pid, answer, comps, method, **kw):
    from olympus_platform.solver.independent import Result

    return Result(pid, "solved", answer=answer, components=comps, method=method, **kw)


def _A(pid, reason):
    from olympus_platform.solver.independent import Result

    return Result(pid, "abstained", reason=reason)


def _math(text):
    return re.findall(r"\$([^$]+)\$", text or "")


def _val(s, st):
    return exact(to_sympy(s, st.env).subs(st.solved))


def _fraction_phrase(s: str):
    m = re.search(r"\b(one|two|three|four)?\s*(half|halves|third|thirds|quarter|quarters|fifth|fifths|sixth|sixths|eighth|eighths)\b", s)
    if not m:
        return None
    n = WORD_N.get(m.group(1) or "one", 1)
    base = m.group(2).rstrip("s").replace("halve", "half")
    return n * FRACTION_WORDS[base]


def _last_fn(st, exclude=()):
    for n, f in reversed(list(st.env.items())):
        if isinstance(f, sp.Lambda) and n not in exclude:
            return n, f
    return None


def _max_on(expr, v, lo, hi, lo_open=False, hi_open=False):
    """Exact maximum on an interval; (value, argument, attained)."""
    lo, hi = sp.sympify(lo), sp.sympify(hi)
    crit = sp.solveset(sp.diff(expr, v), v, sp.Interval(lo, hi, lo_open, hi_open))
    if crit is not sp.S.EmptySet and not isinstance(crit, sp.FiniteSet):
        return None
    crit = [] if crit is sp.S.EmptySet else list(crit)
    cands = [(exact(sp.simplify(expr.subs(v, c))), c, True) for c in crit]
    for b, opn in ((lo, lo_open), (hi, hi_open)):
        if b.is_finite:
            cands.append((exact(sp.simplify(sp.limit(expr, v, b))), b, not opn))
    if not cands:
        return None
    best = max(cands, key=lambda c: float(c[0]))
    tops = [c for c in cands if sp.simplify(c[0] - best[0]) == 0]
    attained = [c for c in tops if c[2]]
    return (best[0], attained[0][1], True) if attained else (best[0], tops[0][1], False)


# ---------------------------------------------------------------- figures, geometry, optimisation
def fig_rule(text, st, pid):
    if not re.search(r"\b(find|obtain|write|state|determine)\b[^.?]*\b(equation|rule)\b", text, re.IGNORECASE) or re.search(r"\breplace\b", text, re.IGNORECASE):
        return None
    curves = [c for p in st.extra.get("figures", []) for c in p.curves]
    if not curves:
        return None
    ctx = (st.extra.get("stem", "") + " " + text).lower()
    if re.search(r"affine|linear|straight line", ctx):
        fam = "affine"
    elif re.search(r"parabola|quadratic", ctx):
        fam = "even_quadratic" if re.search(r"vertex (is )?on the (vertical|y-?) ?axis|symmetric about the (vertical|y-?) ?axis", ctx) else "quadratic"
    else:
        return _A(pid, "the text does not name the family of the graphed curve")
    m = re.search(r"rule for \$([A-Za-z])\$", text)
    name = m.group(1) if m else None
    var = sp.Symbol("x")
    if name:
        mv = re.search(rf"\${name}\(([a-z])\)\$", st.extra.get("stem", ""))
        var = sp.Symbol(mv.group(1)) if mv else var
    rule = figure.fit_curve(curves[0], fam, var)
    if rule is None:
        return _A(pid, f"no exact {fam} rule passes through every drawn point")
    st.extra["curve"] = (var, rule)
    if name:
        st.env[name] = sp.Lambda(var, rule)
    poly = sp.Poly(rule, var)
    comps = {"rule": [f"{name}({var})={_fmt(rule)}" if name else f"y={_fmt(rule)}"]}
    if fam != "affine":
        comps["a"] = [f"a={_fmt(poly.coeff_monomial(var**2))}"]
        comps["c"] = [f"c={_fmt(poly.coeff_monomial(1))}"]
    else:
        comps["m"] = [f"m={_fmt(poly.coeff_monomial(var))}"]
    return _R(pid, comps["rule"][0], comps, f"read {figure.__name__} axes; exact {fam} fit through all drawn points")


def area_on_curve(text, st, pid):
    if not re.search(r"\barea \$[A-Z]\([a-z]\)\$|\bfind the area\b", text, re.IGNORECASE) or "curve" not in st.extra:
        return None
    stem = st.extra.get("stem", "")
    sent = next((s for s in re.split(r"(?<=\.)\s+", stem) if "vertices" in s.lower()), "")
    if not sent:
        return None
    var, rule = st.extra["curve"]
    y = sp.Symbol("y")
    pts = [(0, 0)] if re.search(r"\bthe origin\b", sent) else []
    for seg in _math(sent):
        m = re.fullmatch(r"\s*\((.+),(.+)\)\s*", seg)
        if m:
            pts.append((to_sympy(m.group(1)), to_sympy(m.group(2))))
    if len(pts) != 3:
        return _A(pid, "could not read three vertices")
    pts = [(sp.sympify(a), sp.sympify(b).subs(y, rule)) for a, b in pts]
    (x1, y1), (x2, y2), (x3, y3) = pts
    signed = sp.expand((x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2)) / 2)
    shaded = [s for p in st.extra.get("figures", []) for s in p.shaded]
    if shaded:
        lo = exact(round(min(u for u, _ in shaded[0]), 6))
        hi = exact(round(max(u for u, _ in shaded[0]), 6))
    else:
        lo, hi = -sp.oo, sp.oo
    mid = (lo + hi) / 2 if lo.is_finite and hi.is_finite else 1
    area = signed if signed.subs(var, mid) > 0 else -signed
    xr = sp.Symbol(var.name, real=True)
    pos = sp.solveset(area.subs(var, xr) > 0, xr, sp.Interval.open(lo, hi))
    if not isinstance(pos, sp.Interval):
        return _A(pid, "positive-area set is not one interval")
    st.env["A"] = sp.Lambda(var, area)
    st.domains[var] = (pos.start, pos.end)
    st.extra["open_domain"] = (pos.left_open, pos.right_open)
    st.extra["sheet"] = (lo, hi)
    dom = f"{_fmt(pos.start)}<{var}<{_fmt(pos.end)}" if pos.left_open and pos.right_open else str(pos)
    return _R(pid, f"A({var})={_fmt(area)}; {dom}", {"area": [_fmt(area)], "domain": [dom]},
              "shoelace area with the vertex on the fitted curve; domain where the area is positive on the sheet")


def optimise(text, st, pid):
    m = re.search(r"\b(largest|greatest|maximum)\b[^.?]*\b(area|volume|value|attainable)", text, re.IGNORECASE)
    if not m or "A" not in st.env:
        return None
    fn = st.env["A"]
    v = fn.variables[0]
    lo, hi = st.domains.get(v, (-sp.oo, sp.oo))
    lo_open, hi_open = st.extra.get("open_domain", (False, False))
    c = re.search(r"at least ([a-z ]+?) of the (?:sheet )?width", text, re.IGNORECASE)
    if c:
        frac = _fraction_phrase(c.group(1))
        sheet = st.extra.get("sheet")
        if frac is None or not sheet:
            return _A(pid, "constraint not understood")
        lo, lo_open = sheet[0] + frac * (sheet[1] - sheet[0]), False
    res = _max_on(fn.expr, v, lo, hi, lo_open, hi_open)
    if res is None:
        return _A(pid, "could not locate the maximum")
    val, at, attained = res
    if not attained:
        return _A(pid, "the supremum is not attained on the allowed values")
    return _R(pid, _fmt(val), {"max": [_fmt(val)], "at": [f"{v}={_fmt(at)}"]},
              "critical points and endpoints on the (constrained) domain", primary=("max",))


# ---------------------------------------------------------------- accumulation
def read_accumulation(stem, st):
    m = re.search(r"initially (?:holds|contains|has|stores) \$([^$]+)\$", stem, re.IGNORECASE)
    h = re.search(r"(?:for|over) the (?:next|first) \$([^$]+)\$ (?:hours|minutes|days|seconds)", stem, re.IGNORECASE)
    rate = next(((n, f) for n, f in st.env.items() if isinstance(f, sp.Lambda) and n == "r"), None)
    if m and h and rate:
        st.extra["acc"] = {"init": _val(m.group(1), st), "T": _val(h.group(1), st), "rate": rate[1]}


def accumulation(text, st, pid):
    acc = st.extra.get("acc")
    if not acc:
        return None
    t = acc["rate"].variables[0]
    s = sp.Symbol("s")
    low = text.lower()
    E = acc["init"] + sp.integrate(acc["rate"].expr.subs(t, s), (s, 0, t))
    T = acc["T"]
    cap = re.search(r"capacity is \$([^$]+)\$", text)
    if cap:
        st.extra["cap"] = _val(cap.group(1), st)
    if "load" in low and "discard" in low:
        p = sp.Symbol("p")
        C = st.extra.get("cap")
        if C is None:
            return _A(pid, "no capacity known")
        Ep = sp.expand(E - p * t)
        cands = {sp.Integer(0)}
        for sol in sp.solve([sp.diff(Ep, t), Ep - C], [t, p], dict=True):
            cands.add(sol[p])
        cands |= set(sp.solve(Ep.subs(t, T) - C, p))
        ok = []
        for c in cands:
            if not (c.is_real and c >= 0):
                continue
            mx = _max_on(Ep.subs(p, c), t, 0, T)
            if mx and float(mx[0]) <= float(C) + 1e-9:
                ok.append(c)
        if not ok:
            return _A(pid, "no non-negative load keeps the store within capacity")
        best = min(ok, key=float)
        mn = -_max_on(-Ep.subs(p, best), t, 0, T)[0]
        return _R(pid, f"p={_fmt(best)}", {"p": [f"p={_fmt(best)}"], "min_stored": [f"{float(mn):.4g}"]},
                  "smallest p>=0 with max E_p <= capacity (critical-point system), then minimum stored value",
                  checks=[{"never_empties": bool(mn > 0)}], primary=("p",))
    if "piecewise" in low:
        C = st.extra.get("cap")
        if C is None:
            return _A(pid, "no capacity known")
        u = min(sp.solveset(E - C, t, sp.Interval(0, T)), key=float)
        after = [z for z in sp.solveset(acc["rate"].expr, t, sp.Interval(u, T)) if z > u]
        if len(after) != 1:
            return _A(pid, "the store does not leave capacity exactly once")
        t1 = after[0]
        Cs = sp.Symbol("C")
        drain = sp.expand(Cs + sp.integrate(acc["rate"].expr.subs(t, s), (s, t1, t)))
        pieces = [_fmt(sp.expand(E)), "C", _fmt(sp.factor(drain - Cs) + Cs)]
        return _R(pid, f"{pieces[0]} (0<=t<=u); C (u<=t<={_fmt(t1)}); {pieces[2]} ({_fmt(t1)}<=t<={_fmt(T)})",
                  {"before_full": [pieces[0]], "full": ["C"], "after_full": [pieces[2]], "leaves_capacity_at": [f"t={_fmt(t1)}"]},
                  "fill until capacity, hold while the net rate is positive, then integrate the net rate",
                  primary=("before_full", "full", "after_full"))
    if "first fills" in low or ("when" in low and "fill" in low):
        C = st.extra.get("cap")
        roots = sorted(sp.solveset(E - C, t, sp.Interval(0, T)), key=float) if C is not None else []
        if not roots:
            return _A(pid, "never reaches capacity")
        return _R(pid, f"t={_fmt(roots[0])}", {"time": [f"t={_fmt(roots[0])}"]}, "first root of E(t)=capacity")
    if "average" in low:
        avg = exact(sp.integrate(E, (t, 0, T)) / T)
        return _R(pid, _fmt(avg), {"average": [_fmt(avg)]}, "mean value of E over the interval")
    m = re.search(r"\$([A-Z])\(t\)\$", text)
    if m and re.search(r"\b(write|find)\b", low):
        st.env[m.group(1)] = sp.Lambda(t, E)
        comps = {"rule": [f"{m.group(1)}(t)={_fmt(sp.expand(E))}"]}
        ans = comps["rule"][0]
        if "maximum" in low:
            mx = _max_on(E, t, 0, T)
            comps["max"] = [_fmt(mx[0])]
            comps["at"] = [f"t={_fmt(mx[1])}"]
            ans = comps["max"][0]
        return _R(pid, ans, comps, "initial amount plus the integral of the net rate", primary=("rule", "max"))
    return None


# ---------------------------------------------------------------- rates along a parametrised path
PATH = re.compile(r"\$\s*([a-z])\s*=\s*([^$]+?)\s*\$\s*for\s*\$\s*0\s*<=\s*([a-z])\s*<=\s*([A-Za-z0-9]+)\s*\$")


def preread_path(text, st):
    m = PATH.search(text or "")
    if not m:
        return text
    var = sp.Symbol(m.group(1))
    fn = next(((n, f) for n, f in st.env.items() if isinstance(f, sp.Lambda) and f.variables[0] == var), None)
    if not fn:
        return text
    st.extra["path"] = {"fn": fn[1], "x": var, "expr": to_sympy(m.group(2), st.env), "src": m.group(2), "t": sp.Symbol(m.group(3)),
                        "T": to_sympy(m.group(4), st.env)}
    return text[: m.start()] + " " + text[m.end():]


def _G(path, expr=None):
    return sp.expand(path["fn"](expr if expr is not None else path["expr"]))


def path_tasks(text, st, pid):
    path = st.extra.get("path")
    if not path:
        return None
    low = text.lower()
    t, T = path["t"], path["T"]
    if re.search(r"rate of change of the [\w ]*rate", low) and re.search(r"greatest|largest|maximum", low):
        d = sp.diff(_G(path), t)
        s = sp.Symbol("s", nonnegative=True)
        Tp = sp.Symbol(T.name, positive=True) if isinstance(T, sp.Symbol) else T
        ds = sp.simplify(d.subs(T, Tp).subs(t, s * Tp))
        sep = sp.separatevars(ds, symbols=[s, Tp], dict=True) if isinstance(Tp, sp.Symbol) else None
        g = sep[s] * sep["coeff"] if sep else ds
        scale = sep[Tp] if sep else 1
        cands = list(sp.solveset(sp.diff(g, s), s, sp.Interval(0, 1))) if g.has(s) else []
        cands = [c for c in cands if c.is_real] + [sp.Integer(0), sp.Integer(1)]
        best = max(cands, key=lambda c: abs(float(g.subs(s, c))))
        mag = sp.simplify(abs(g.subs(s, best)) * scale).subs(Tp, T)
        when = sp.simplify(best * T)
        return _R(pid, f"{_fmt(mag)}; t={_fmt(when)}", {"magnitude": [_fmt(mag)], "time": [f"t={_fmt(when)}"]},
                  "differentiate F along the path; maximise |rate| over 0<=t<=T with t=sT")
    tot = re.search(r"\btotal \w+ (?:delivered|dispensed|pumped|used|travelled|produced)?[^$]*\$([^$]+)\$", text, re.IGNORECASE)
    if tot and isinstance(T, sp.Symbol) and re.search(rf"\${T.name}\$", text):
        vol = sp.integrate(_G(path), (t, 0, T))
        sols = [z for z in sp.solve(vol - _val(tot.group(1), st), T) if z.is_real and z > 0]
        if len(sols) != 1:
            return _A(pid, f"{len(sols)} positive solutions")
        st.solved[T] = sols[0]
        path["T_value"] = sols[0]  # survives "replace"/"instead" parts that keep the duration
        return _R(pid, f"{T}={_fmt(sols[0])}", {T.name: [f"{T}={_fmt(sols[0])}"]}, "integral of the rate over the run equals the total")
    if "uniform" in low and re.search(r"equally fast|same rate", low):
        Tv = path.get("T_value", T)
        x0, x1 = path["expr"].subs(t, 0), path["expr"].subs(t, T)
        uni = x0 + (x1 - x0) * t / T
        eq = sp.diff(_G(path), t) - sp.diff(_G(path, uni), t)
        sols = [z for z in sp.solveset(eq.subs(T, Tv), t, sp.Interval.open(0, Tv)) if z.is_real]
        if len(sols) != 1:
            return _A(pid, f"{len(sols)} times where the rates of change are equal")
        return _R(pid, f"t={_fmt(sols[0])}", {"time": [f"t={_fmt(sols[0])}"]}, "equal derivatives of the two delivery rates")
    m = re.search(r"replace the exponent \$([^$]+)\$[^$]*\$([a-z])\s*>=\s*([^$]+)\$", text, re.IGNORECASE)
    if m and "mean" in low:
        old, a, lo = m.group(1).strip(), sp.Symbol(m.group(2), positive=True), _val(m.group(3), st)
        # change the printed rule, then re-read it: SymPy would already have distributed (t/T)^2 into t^2/T^2
        hits = re.findall(rf"\^\s*\(?{re.escape(old)}\)?(?![\d.])", path["src"])
        if len(hits) != 1:
            return _A(pid, f"exponent {old} occurs {len(hits)} times in the printed rule")
        src = re.sub(rf"\^\s*\(?{re.escape(old)}\)?(?![\d.])", f"^({a.name})", path["src"])
        new_expr = to_sympy(src, st.env).subs(sp.Symbol(a.name), a)
        Tv = path.get("T_value")
        if Tv is None:
            return _A(pid, "duration not known")
        thr = re.search(r"at (least|most) \$([^$]+)\$", text)
        if not thr:
            return _A(pid, "no threshold")
        mean = sp.simplify(sp.integrate(_G(path, new_expr).subs(T, Tv), (t, 0, Tv), conds="none") / Tv)
        ar = sp.Symbol(a.name, real=True)
        gap = sp.simplify(mean.subs(a, ar)) - _val(thr.group(2), st)
        sol = sp.solveset(gap >= 0 if thr.group(1) == "least" else gap <= 0, ar, sp.Interval(lo, sp.oo))
        if not isinstance(sol, sp.Interval):
            return _A(pid, "solution set is not an interval")
        if sol.end == sp.oo:
            txt = f"{a}>={_fmt(sol.start)}" if not sol.left_open else f"{a}>{_fmt(sol.start)}"
        else:
            txt = f"{_fmt(sol.start)}<={a}<={_fmt(sol.end)}" if not sol.left_open and not sol.right_open else str(sol)
        return _R(pid, txt, {"values": [txt], "mean": [_fmt(mean)]}, "mean of the modified rate over the fixed duration; solve the inequality",
                  primary=("values",))
    return None


# ---------------------------------------------------------------- probability
def _density(st):
    if not st.densities:
        return None
    dens, var, lo, hi = st.densities[-1]
    dens = dens.subs(st.solved)
    return None if dens.free_symbols - {var} else (dens, var, lo, hi)


def probability(text, st, pid):
    low = text.lower()
    d = _density(st)
    w = re.search(r"already (?:waited|lasted|run|been waiting)[^$]*\$([^$]+)\$", text, re.IGNORECASE)
    a = re.search(r"another \$([^$]+)\$", text)
    if d and w and a:
        dens, var, lo, hi = d
        t0, extra = _val(w.group(1), st), _val(a.group(1), st)
        p = exact(sp.integrate(dens, (var, t0 + extra, hi)) / sp.integrate(dens, (var, t0, hi)))
        return _R(pid, _fmt(p), {"probability": [_fmt(p)]}, "conditional probability Pr(X>a+b | X>a) from the density")
    if d and re.search(r"two independent", low) and re.search(r"first to (arrive|finish|occur)|whichever is (first|earlier)|minimum", low) and "mean" in low:
        dens, var, lo, hi = d
        tt = sp.Symbol("t")
        surv = sp.integrate(dens, (var, tt, hi))
        emin = exact(lo + sp.integrate(surv**2, (tt, lo, hi)))
        ex = exact(sp.integrate(var * dens, (var, lo, hi)))
        st.extra["order"] = {"E_min": emin, "E_X": ex}
        return _R(pid, f"E(Y)={_fmt(emin)}", {"E_min": [_fmt(emin)]}, "E(min) = lo + integral of the squared survival function")
    if "order" in st.extra and re.search(r"(exactly )?the same delay|identical (delays|times)|same (delay|time)", low):
        o = st.extra["order"]
        diff = exact(o["E_X"] - o["E_min"])
        return _R(pid, f"same delay: mean {_fmt(o['E_X'])} vs independent {_fmt(o['E_min'])}; benefit lost {_fmt(diff)}",
                  {"E_same": [_fmt(o["E_X"])], "E_independent": [_fmt(o["E_min"])], "difference": [_fmt(diff)]},
                  "identical delays make the minimum equal to X; compare means")
    m = re.search(r"\$Pr\(\s*([A-Z])\s*([<>]=?)\s*([^)]+)\)\$", text)
    if d and m and not re.fullmatch(r"[a-z]", m.group(3).strip()):
        dens, var, lo, hi = d
        c = _val(m.group(3), st)
        p = sp.integrate(dens, (var, c, hi)) if m.group(2).startswith(">") else sp.integrate(dens, (var, lo, c))
        p = exact(sp.simplify(p))
        return _R(pid, _fmt(p), {"probability": [_fmt(p)]}, "integrate the density")
    b = st.extra.get("binom")
    if b:
        n, p = b
        k = sp.Symbol("k")
        pmf = sp.Lambda(k, sp.binomial(n, k) * p**k * (1 - p) ** (n - k))

        def pr(op, c):
            ks = [i for i in range(n + 1) if {"=": i == c, ">=": i >= c, ">": i > c, "<=": i <= c, "<": i < c}[op]]
            return sum(pmf(i) for i in ks)
        m = re.search(r"\$Pr\(\s*X\s*(=|>=|<=|>|<)\s*(\d+)\s*\)\$", text)
        if m:
            v = exact(pr(m.group(1), int(m.group(2))))
            return _R(pid, _fmt(v), {"probability": [_fmt(v)]}, "binomial probability")
        g = re.search(r"given that there (?:is|are) at least (\w+) success", low)
        e = re.search(r"exactly (\w+) success", low)
        if g and e and g.group(1) in WORD_N and e.group(1) in WORD_N:
            lo_, k_ = WORD_N[g.group(1)], WORD_N[e.group(1)]
            v = exact(pr("=", k_) / pr(">=", lo_)) if k_ >= lo_ else sp.Integer(0)
            return _R(pid, _fmt(v), {"probability": [_fmt(v)]}, "conditional binomial probability")
    return None


def read_binomial(stem, st):
    p = re.search(r"probability \$([^$]+)\$ of success", stem, re.IGNORECASE)
    n = re.search(r"number of successes in \$(\d+)\$ independent", stem, re.IGNORECASE)
    if p and n:
        st.extra["binom"] = (int(n.group(1)), _val(p.group(1), st))


# ---------------------------------------------------------------- discrete maps from dot plots
def read_maps(stem, st):
    maps = {}
    for pan in st.extra.get("figures", []):
        m = re.fullmatch(r"([a-z])\(([a-z])\)", pan.y_name or "")
        if m and pan.dots and not pan.curves:
            pts = {}
            for x, y in pan.dots:
                xs, ys = figure.snap(x), figure.snap(y)
                if xs is None or ys is None or xs in pts:
                    return
                pts[xs] = ys
            maps[m.group(1)] = pts
    s = re.search(r"\$S\s*=\s*\{([^}]*)\}", stem)
    if maps and s:
        st.extra["maps"] = maps
        st.extra["S"] = [int(v) for v in s.group(1).split(",")]
        st.extra["map_sets"] = []


def _evalc(expr: str, x, maps):
    expr = expr.strip()
    if expr == "x":
        return x
    m = re.fullmatch(r"([a-z])\s*\((.+)\)", expr)
    if not m or m.group(1) not in maps:
        raise Unsupported(expr)
    inner = _evalc(m.group(2), x, maps)
    return None if inner is None else maps[m.group(1)].get(inner)


def map_tasks(text, st, pid):
    maps = st.extra.get("maps")
    if not maps:
        return None
    m = re.search(r"\$x\s+in\s+S\$ for which \$(.+?)=(\d+)\$", text)
    if m:
        sol = [x for x in st.extra["S"] if _evalc(m.group(1), x, maps) == int(m.group(2))]
        st.extra["map_sets"].append(set(sol))
        txt = "x in {" + ", ".join(map(str, sol)) + "}"
        return _R(pid, txt, {"set": [txt]}, "evaluate the composition at every element of S (graph read)")
    m = re.search(r"satisfies all the preceding equations\. Find \$(.+?)\$", text)
    if m and st.extra["map_sets"]:
        common = set.intersection(*st.extra["map_sets"])
        if len(common) != 1:
            return _A(pid, f"{len(common)} inputs satisfy every preceding equation")
        x = common.pop()
        v = _evalc(m.group(1), x, maps)
        return _R(pid, str(v), {"value": [str(v)], "input": [f"x={x}"]}, "intersection of the earlier solution sets, then evaluate",
                  primary=("value",))
    return None


# ---------------------------------------------------------------- kinematics
def kinematics(text, st, pid):
    v = st.env.get("v")
    stem = st.extra.get("stem", "")
    if not isinstance(v, sp.Lambda) or "particle" not in stem.lower():
        return None
    t = v.variables[0]
    lo, hi = st.domains.get(t, (0, sp.oo))
    low = text.lower()
    rest = sorted(sp.solveset(v.expr, t, sp.Interval(lo, hi)), key=float)
    if "at rest" in low and "divide" not in low:
        txt = "t=" + ", ".join(_fmt(r) for r in rest)
        return _R(pid, txt, {"times": [txt]}, "v(t)=0 on the domain")
    if "displacement over each" in low:
        cuts = [lo, *[r for r in rest if lo < r < hi], hi]
        disp = [exact(sp.integrate(v.expr, (t, a, b))) for a, b in itertools.pairwise(cuts)]
        txt = ", ".join(_fmt(d) for d in disp)
        return _R(pid, txt, {"displacements": [txt]}, "integrate v between consecutive instants of rest")
    if re.search(r"how many times[^.?]*starting position", low):
        x0 = re.search(r"position at time \$t=0\$ is (zero|\$([^$]+)\$)", stem)
        if not x0:
            return _A(pid, "initial position not stated")
        s = sp.Symbol("s")
        pos = sp.integrate(v.expr.subs(t, s), (s, 0, t))
        hits = sp.solveset(pos, t, sp.Interval.Lopen(lo, hi))
        if not isinstance(hits, sp.FiniteSet):
            return _A(pid, "returns are not isolated")
        return _R(pid, str(len(hits)), {"count": [str(len(hits))], "times": [", ".join(_fmt(h) for h in sorted(hits, key=float))]},
                  "zeros of the displacement after t=0", primary=("count",))
    return None


# ---------------------------------------------------------------- evaluation, differentiation, thresholds
def evaluate(text, st, pid):
    m = re.search(r"\b(?:evaluate|calculate) \$([^$]+)\$", text, re.IGNORECASE)
    if not m or "Pr(" in m.group(1):
        return None
    e = to_sympy(m.group(1), st.env).subs(st.solved)
    e = exact(sp.simplify(e.doit()))
    if e.free_symbols:
        return _A(pid, f"unknowns remain: {sorted(map(str, e.free_symbols))}")
    return _R(pid, _fmt(e), {"value": [_fmt(e)]}, "substitute the established constants and evaluate")


def differentiate(text, st, pid):
    if not re.search(r"\bdifferentiate each of the given functions\b", text, re.IGNORECASE):
        return None
    comps = {}
    for n, f in st.env.items():
        if isinstance(f, sp.Lambda) and not (f.expr.free_symbols - set(f.variables)):
            d = sp.simplify(sp.diff(f.expr, f.variables[0]))
            alt = sp.expand(sp.trigsimp(d.rewrite(sp.cos))) if d.has(sp.sin, sp.cos) else d
            comps[f"{n}'"] = [_fmt(d), _fmt(alt)]
    if not comps:
        return None
    return _R(pid, "; ".join(f"{k}(x)={v[0]}" for k, v in comps.items()), comps, "differentiate each defined function")


def threshold(text, st, pid):
    m = re.search(r"at least \$([^$]+)\$", text)
    if not m or not re.search(r"\binterval\b", text, re.IGNORECASE):
        return None
    fn = next(((n, f) for n, f in reversed(list(st.env.items())) if isinstance(f, sp.Lambda) and n.isupper()), None)
    if not fn:
        return None
    v = fn[1].variables[0]
    if v not in st.domains:
        return _A(pid, "no domain")
    lo, hi = st.domains[v]
    vr = sp.Symbol(v.name, real=True)
    sol = sp.solveset(fn[1].expr.subs(v, vr) - _val(m.group(1), st) >= 0, vr, sp.Interval(lo, hi))
    if not isinstance(sol, sp.Interval):
        return _A(pid, "the set is not a single interval")
    st.extra["threshold"] = {"fn": fn, "level": _val(m.group(1), st)}
    txt = f"[{_fmt(sol.start)}, {_fmt(sol.end)}]"
    return _R(pid, txt, {"interval": [txt]}, "solve the inequality on the domain")


# ---------------------------------------------------------------- staged rates (weighted mean)
STAGE = re.compile(r"at \$([^$]+)\$ [a-z]+ per ([a-z]+) for (?:(one|two|three|four|five|six)|\$([^$]+)\$) \2s?|"
                   r"at \$([^$]+)\$ [a-z]+ per ([a-z]+) for the same length of time", re.IGNORECASE)


def read_stages(stem, st):
    stages = []
    for m in STAGE.finditer(stem):
        if m.group(1):
            dur = WORD_N[m.group(3).lower()] if m.group(3) else _val(m.group(4), st)
            stages.append([_val(m.group(1), st), sp.sympify(dur)])
        elif stages:
            stages.append([_val(m.group(5), st), stages[-1][1]])
    if len(stages) >= 2:
        st.extra["stages"] = stages


def stages(text, st, pid):
    base = st.extra.get("stages")
    if not base or "mean" not in text.lower():
        return None
    cur = [list(x) for x in base]  # a part that changes a stage never alters the stem's own stages
    ch = re.search(r"\b(first|second|third) stage changes\. It now lasts (?:\$([^$]+)\$|(one|two|three|four|five|six)\b)", text, re.IGNORECASE)
    if ch:
        dur = _val(ch.group(2), st) if ch.group(2) else sp.Integer(WORD_N[ch.group(3).lower()])
        cur[{"first": 0, "second": 1, "third": 2}[ch.group(1).lower()]][1] = dur
    elif re.search(r"\bchanges?\b|\bnow\b|\binstead\b", text, re.IGNORECASE):
        return _A(pid, "the part changes a stage in a way that was not read")
    total = sum(r * d for r, d in cur)
    time = sum(d for _, d in cur)
    mean = exact(total / time)
    return _R(pid, _fmt(mean), {"mean": [_fmt(mean)]}, "total delivered divided by total time")


# ---------------------------------------------------------------- threshold with a systematic error
def shifted_threshold(text, st, pid):
    m = re.search(r"overestimated by \$([a-z])\$", text)
    q = re.search(r"lasting at least ([a-z ]+?) of the (?:model )?period", text, re.IGNORECASE)
    thr = st.extra.get("threshold")
    if not (m and q and thr):
        return None
    _name, f = thr["fn"]
    v = f.variables[0]
    lo, hi = st.domains[v]
    per = sp.periodicity(f.expr, v)
    frac = _fraction_phrase(q.group(1))
    if per is None or frac is None:
        return _A(pid, "period or required fraction not understood")
    need = frac * per
    mx = _max_on(f.expr, v, lo, hi)
    if not mx or not mx[2]:
        return _A(pid, "no attained maximum")
    tstar = mx[1]
    if not (tstar - need / 2 >= lo and tstar + need / 2 <= hi):
        return _A(pid, "a centred window of the required length does not fit in the domain")
    d = exact(sp.simplify(f.expr.subs(v, tstar + need / 2) - thr["level"]))
    if d < 0:
        return _A(pid, "no non-negative error allows the required interval")
    vr = sp.Symbol(v.name, real=True)  # check: at this d the safe set is one interval of exactly the required length
    safe = sp.solveset(f.expr.subs(v, vr) - d - thr["level"] >= 0, vr, sp.Interval(lo, hi))
    ok = isinstance(safe, sp.Interval) and sp.simplify(safe.measure - need) == 0
    if not ok:
        return _A(pid, "check failed: the safe set at this error is not a single interval of the required length")
    dn = sp.Symbol(m.group(1))
    return _R(pid, f"{dn}={_fmt(d)}", {dn.name: [f"{dn}={_fmt(d)}"]},
              "largest shift keeping a centred window of the required length above the level (checked by solving)")


HANDLERS = (stages, shifted_threshold, fig_rule, area_on_curve, optimise, accumulation, path_tasks, probability, map_tasks, kinematics, evaluate,
            differentiate, threshold)


def read_stem(stem_text, st):
    st.extra["figures"] = figure.read_figures(stem_text)
    st.extra["stem"] = figure.strip_figures(stem_text)
    read_accumulation(st.extra["stem"], st)
    read_binomial(st.extra["stem"], st)
    read_maps(st.extra["stem"], st)
    read_stages(st.extra["stem"], st)


def dispatch(text, st, pid):
    for h in HANDLERS:
        r = h(text, st, pid)
        if r is not None:
            return r
    return None

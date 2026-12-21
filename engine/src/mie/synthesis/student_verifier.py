"""Independent Student-Facing Mathematical Verifier (Phase XIII).

Critical design guarantee:
- Accepts ONLY student-facing artifacts (`context`, `conditions`, `part_texts`,
  `options`, `plot`) plus the claimed `(answer_texts, key)` to audit.
- NEVER reads `m.verified`, `verified_route_a`, `verified_route_b`, or any
  generator internal SymPy object/metadata.
- Reconstructs equations, domain constraints, sample-count feasibility,
  plot consistency, and MCQ uniqueness strictly from the rendered text/plot.
- Returns explicit statuses: `"verified"`, `"failed"`, or `"unverified"`.
  NEVER silently defaults unknown checks to `True`.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Literal

import sympy as sp

X = sp.Symbol("x", real=True)
T = sp.Symbol("t", real=True)
Y = sp.Symbol("y", real=True)

CheckStatus = Literal["verified", "failed", "unverified"]


@dataclass(frozen=True)
class IndependentCheck:
    name: str
    status: CheckStatus
    detail: str
    computed: str = ""
    claimed: str = ""


@dataclass(frozen=True)
class IndependentAuditResult:
    question_id: str
    overall_status: CheckStatus
    checks: tuple[IndependentCheck, ...] = field(default_factory=tuple)

    @property
    def passed(self) -> bool:
        return self.overall_status == "verified"

    @property
    def failed_checks(self) -> tuple[IndependentCheck, ...]:
        return tuple(c for c in self.checks if c.status == "failed")

    @property
    def unverified_checks(self) -> tuple[IndependentCheck, ...]:
        return tuple(c for c in self.checks if c.status == "unverified")


def _normalize_unicode_math(raw: str) -> str:
    """Convert Cambria/Unicode math back to parseable Python/SymPy syntax."""
    s = raw.strip()
    s = (
        s.replace("−", "-")
        .replace("–", "-")
        .replace("·", "*")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("π", "pi")
        .replace("²", "**2")
        .replace("³", "**3")
        .replace("∛(", "cbrt(")
        .replace("√(", "sqrt(")
        .replace("ln(", "log(")
        .replace("e^(", "exp(")
        .replace("^", "**")
        .replace("i", "I")  # only safe inside complex parsing helper below
    )
    return s


def parse_student_expr(raw: str, *, allow_complex: bool = False) -> sp.Expr:
    """Parse a clean student-facing mathematical string into a SymPy expression."""
    s = raw.strip()
    # Strip trailing units or labels safely
    s = re.sub(r"\s*(cm²|m²|cm|m/s|m/h|mg/L|mg·h/L|mg/\(L·h\)|hours|h|s)\s*$", "", s)
    s = (
        s.replace("−", "-")
        .replace("–", "-")
        .replace("·", "*")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("π", "pi")
        .replace("²", "**2")
        .replace("³", "**3")
        .replace("∛(", "cbrt(")
        .replace("√(", "sqrt(")
        .replace("ln(", "log(")
        .replace("e^(", "exp(")
        .replace("^", "**")
    )
    # Handle implicit multiplication like 2x, 3pi, 2sin(, 2exp(, 2sqrt(, 2log(, 3(x+1), x(2-x), )x
    s = re.sub(r"(\d)([a-zA-Z(])", r"\1*\2", s)
    s = re.sub(r"(\))([\d(a-zA-Z])", r"\1*\2", s)
    s = re.sub(r"\b(pi|x|t|k)([\(])", r"\1*\2", s)
    # Undo accidental breaking of known function names
    for fn in ("sin", "cos", "tan", "exp", "log", "sqrt", "cbrt", "Abs", "pi"):
        s = s.replace("p*i", "pi")
        s = s.replace(f"{fn}*(", f"{fn}(")
    local_dict: dict[str, Any] = {
        "x": X,
        "t": T,
        "y": Y,
        "e": sp.E,
        "pi": sp.pi,
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
        "exp": sp.exp,
        "log": sp.log,
        "ln": sp.log,
        "sqrt": sp.sqrt,
        "cbrt": lambda v: sp.cbrt(v),
    }
    if allow_complex:
        s = re.sub(r"(?<![a-zA-Z])i(?![a-zA-Z])", "I", s)
        local_dict["I"] = sp.I
    return sp.sympify(s, locals=local_dict)


def _expr_equiv(a: sp.Expr, b: sp.Expr, tol: float = 1e-7) -> bool:
    try:
        diff = sp.simplify(a - b)
        if diff == 0:
            return True
        if not diff.free_symbols:
            return abs(complex(diff.evalf())) < tol
        # Numerical spot check across safe domain points if symbolic simplify didn't collapse
        free = sorted(diff.free_symbols, key=lambda s: s.name)
        if len(free) == 1:
            sym = free[0]
            checked = 0
            for pt in (0.37, 0.91, 1.43, 2.17):
                val = diff.subs(sym, pt).evalf()
                if val.is_finite:
                    if abs(complex(val)) > tol:
                        return False
                    checked += 1
            return checked >= 3
    except Exception:
        return False
    return False


def _parse_number_or_fraction(s: str) -> Fraction:
    s = s.strip().replace("−", "-")
    if "/" in s:
        a, b = s.split("/", 1)
        return Fraction(int(a.strip()), int(b.strip()))
    return Fraction(s)


def _check_statistical_feasibility(context: str, part_texts: tuple[str, ...]) -> list[IndependentCheck]:
    """Catch impossible sample statistics such as n=100, p̂=2/3 (non-integer count)."""
    joined = context + " " + " ".join(part_texts)
    checks: list[IndependentCheck] = []
    m_n = re.search(r"\bn\s*=\s*(-?\d+)", joined)
    m_p = re.search(r"(?:p̂|\bp_?hat)\s*=\s*(\d+/\d+|\d+\.\d+)", joined)
    if not m_p and "sample proportion" in joined.lower():
        m_p = re.search(r"\bp\s*=\s*(\d+/\d+|\d+\.\d+)", joined)
    if m_n and m_p:
        n = int(m_n.group(1))
        p = _parse_number_or_fraction(m_p.group(1))
        if n <= 0:
            checks.append(IndependentCheck("stat_n_positive", "failed", f"Sample size n={n} must be positive."))
        elif not (Fraction(0) <= p <= Fraction(1)):
            checks.append(IndependentCheck("stat_p_range", "failed", f"Proportion p̂={p} outside [0, 1]."))
        else:
            count = n * p
            if count.denominator != 1:
                checks.append(
                    IndependentCheck(
                        "stat_integer_count",
                        "failed",
                        f"Impossible sample proportion: n={n}, p̂={p} implies non-integer count n·p̂={float(count):.4f}.",
                        computed=f"{float(count):.4f}",
                        claimed=f"n={n}, p̂={p}",
                    )
                )
            else:
                checks.append(
                    IndependentCheck(
                        "stat_integer_count",
                        "verified",
                        f"Feasible sample count: n={n}, p̂={p} ⇒ {count.numerator}/{n} observations.",
                        computed=str(count.numerator),
                    )
                )
    return checks


def _check_plot_consistency(context: str, conditions: tuple[str, ...], plot: Any | None) -> list[IndependentCheck]:
    """Verify plotted trace points match the mathematical rule stated in student text."""
    if plot is None or not getattr(plot, "traces", None):
        return []
    joined = context + " " + " ".join(conditions)
    # Match explicit definitions like f(x) = ... , h(t) = ... , C(t) = ...
    m = re.search(r"\b([fghCA])\(([xt])\)\s*=\s*([^.,;\n]+)", joined)
    if not m:
        return [IndependentCheck("plot_consistency", "unverified", "No explicit single-formula definition found in student stem for plot.")]
    var_name = m.group(2)
    expr_str = m.group(3).strip()
    try:
        expr = parse_student_expr(expr_str)
        var = X if var_name == "x" else T
        fn = sp.lambdify(var, expr, modules=["math"])
        trace = plot.traces[0]
        if not trace:
            return [IndependentCheck("plot_consistency", "failed", "Plot trace is empty.")]
        max_err = 0.0
        max_abs_y = max(abs(float(y)) for _, y in trace) or 1.0
        checked = 0
        for xv, yv in trace[:: max(1, len(trace) // 12)]:
            pred = float(fn(float(xv)))
            if math.isfinite(pred):
                err = abs(pred - float(yv))
                if err > max_err:
                    max_err = err
                checked += 1
        if checked == 0:
            return [IndependentCheck("plot_consistency", "failed", "No finite plot points evaluated.")]
        rel_err = max_err / max_abs_y
        if rel_err <= 0.02:
            return [IndependentCheck("plot_consistency", "verified", f"Plot matches {m.group(1)}({var_name}) within {rel_err:.4f} relative error.")]
        return [
            IndependentCheck(
                "plot_consistency",
                "failed",
                f"Plot trace diverges from {m.group(1)}({var_name})={expr_str} (max_rel_err={rel_err:.4f}).",
                computed=f"rel_err={rel_err:.4f}",
                claimed="<=0.02",
            )
        ]
    except Exception as exc:
        return [IndependentCheck("plot_consistency", "unverified", f"Could not parse plot equation '{expr_str}': {exc}")]


def _check_mcq_uniqueness(options: tuple[str, ...], key: str | None) -> IndependentCheck | None:
    if not options:
        return None
    if len(options) != 5 or key not in ("A", "B", "C", "D", "E"):
        return IndependentCheck("mcq_format", "failed", f"Expected 5 options and key in A..E, got len={len(options)}, key={key}.")
    parsed: list[sp.Expr | None] = []
    for opt in options:
        try:
            parsed.append(parse_student_expr(opt, allow_complex=True))
        except Exception:
            parsed.append(None)
    # Pairwise uniqueness check (symbolic if parseable, else strict normalized string)
    for i in range(5):
        for j in range(i + 1, 5):
            if parsed[i] is not None and parsed[j] is not None:
                if _expr_equiv(parsed[i], parsed[j]):
                    return IndependentCheck(
                        "mcq_unique_options",
                        "failed",
                        f"Duplicate equivalent options {options[i]!r} and {options[j]!r}.",
                    )
            elif options[i].strip() == options[j].strip():
                return IndependentCheck(
                    "mcq_unique_options",
                    "failed",
                    f"Duplicate identical options {options[i]!r}.",
                )
    return IndependentCheck("mcq_unique_options", "verified", "All 5 MCQ options are pairwise distinct.")


def _check_known_student_problems(
    context: str,
    conditions: tuple[str, ...],
    part_texts: tuple[str, ...],
    answer_texts: tuple[str, ...],
    options: tuple[str, ...],
    key: str | None,
) -> list[IndependentCheck]:
    """Re-solve mathematical obligations strictly from student-facing text."""
    checks: list[IndependentCheck] = []
    joined = context + " " + " ".join(conditions) + " " + " ".join(part_texts)

    # 1. Fencing enclosure / rectangular area inequality (catches MM2-B2 int() truncation bug!)
    m_fence = re.search(r"using\s+(\d+(?:\.\d+)?)\s*m\s+of\s+fencing", joined, re.I)
    if m_fence:
        L = sp.Rational(m_fence.group(1))
        A_model = sp.expand(X * (L - 2 * X))
        # Check part (a) area model if present
        m_shown_a = re.search(r"show\s+A\(x\)\s*=\s*([^.,\n]+)", " ".join(part_texts), re.I)
        if m_shown_a:
            claimed_a = parse_student_expr(m_shown_a.group(1))
            ok = _expr_equiv(A_model, claimed_a)
            checks.append(IndependentCheck("fence_area_model", "verified" if ok else "failed",
                                           "Area model matches x(L - 2x)." if ok else f"Stem A(x)={claimed_a} != {A_model}."))
        # Check inequality threshold part: "at least <num> m²"
        for p_txt, ans_txt in zip(part_texts, answer_texts, strict=True):
            m_thr = re.search(r"at least\s+([0-9]+(?:\.[0-9]+)?(?:/[0-9]+)?)\s*m²", p_txt, re.I)
            if m_thr:
                thr = sp.Rational(m_thr.group(1))
                roots = sorted(float(r.evalf()) for r in sp.solve(A_model - thr, X))
                nums = re.findall(r"[0-9]+(?:/[0-9]+|\.[0-9]+)?", ans_txt)
                if len(roots) == 2 and len(nums) >= 2:
                    c_lo = float(sp.Rational(nums[0]).evalf())
                    c_hi = float(sp.Rational(nums[1]).evalf())
                    if abs(c_lo - roots[0]) < 1e-4 and abs(c_hi - roots[1]) < 1e-4:
                        checks.append(IndependentCheck("fence_area_inequality", "verified",
                                                       f"Independent roots match [{roots[0]:.4f}, {roots[1]:.4f}] for A>={thr}."))
                    else:
                        checks.append(IndependentCheck(
                            "fence_area_inequality",
                            "failed",
                            f"Area threshold A>={thr} gives [{roots[0]:.4f}, {roots[1]:.4f}], NOT [{c_lo:.4f}, {c_hi:.4f}]!",
                            computed=f"[{roots[0]:.4f}, {roots[1]:.4f}]",
                            claimed=ans_txt,
                        ))
            elif "maximises the area" in p_txt.lower():
                x_opt = float(sp.solve(sp.diff(A_model, X), X)[0].evalf())
                nums = re.findall(r"[0-9]+(?:/[0-9]+|\.[0-9]+)?", ans_txt)
                if nums and abs(float(sp.Rational(nums[0]).evalf()) - x_opt) < 1e-4:
                    checks.append(IndependentCheck("fence_x_opt", "verified", f"Optimal x={x_opt} confirmed."))
                else:
                    checks.append(IndependentCheck("fence_x_opt", "failed", f"Optimal x should be {x_opt}, got {ans_txt}."))
            elif "maximum possible enclosed area" in p_txt.lower():
                x_opt = sp.solve(sp.diff(A_model, X), X)[0]
                a_max = float(A_model.subs(X, x_opt).evalf())
                nums = re.findall(r"[0-9]+(?:/[0-9]+|\.[0-9]+)?", ans_txt)
                if nums and abs(float(sp.Rational(nums[0]).evalf()) - a_max) < 1e-4:
                    checks.append(IndependentCheck("fence_a_max", "verified", f"Max area={a_max} confirmed."))
                else:
                    checks.append(IndependentCheck("fence_a_max", "failed", f"Max area should be {a_max}, got {ans_txt}."))
            elif "practical domain" in p_txt.lower():
                hi = float((L / 2).evalf())
                nums = re.findall(r"[0-9]+(?:/[0-9]+|\.[0-9]+)?", ans_txt)
                if len(nums) >= 2 and abs(float(nums[0])) < 1e-6 and abs(float(sp.Rational(nums[1]).evalf()) - hi) < 1e-4:
                    checks.append(IndependentCheck("fence_domain", "verified", f"Practical domain (0, {hi}) confirmed."))
                else:
                    checks.append(IndependentCheck("fence_domain", "failed", f"Expected domain (0, {hi}), got {ans_txt}."))

    # 2. Standard Error MCQ check (MM2-A18 and composable SE items)
    if options and key and "standard error" in joined.lower():
        m_n = re.search(r"\bn\s*=\s*(\d+)", joined)
        m_p = re.search(r"p[̂^]?\s*=\s*(\d+/\d+|\d+\.\d+)", joined)
        if m_n and m_p:
            n = int(m_n.group(1))
            p = _parse_number_or_fraction(m_p.group(1))
            p_sym = sp.Rational(p.numerator, p.denominator)
            se_true = sp.sqrt(p_sym * (1 - p_sym) / n)
            idx = "ABCDE".index(key)
            claimed_opt = parse_student_expr(options[idx])
            ok = _expr_equiv(se_true, claimed_opt)
            checks.append(IndependentCheck("se_value", "verified" if ok else "failed",
                                           "SE formula matches key." if ok else f"SE={sp.simplify(se_true)} != {claimed_opt}."))

    # 3. Composable problem signature re-solver: explicit [EVAL], [DIFF], [INT], [SOLVE], [STAT_PT], [COMPLEX], [VECTOR], [PYTH], [PDF_MEAN], [AVG]
    if not checks:
        for _idx, (p_txt, ans_txt) in enumerate(zip(part_texts, answer_texts, strict=True)):
            c = _resolve_generic_part(context, conditions, p_txt, ans_txt, options, key)
            if c is not None:
                checks.append(c)

    return checks


def _extract_domain_filter(text: str):
    """Extract explicit domain inequalities on x/t from student text (e.g. x > 0, 0 ≤ x ≤ 2)."""
    low = text.replace("−", "-").replace("–", "-")
    # Bounded interval: a ≤ x ≤ b, a < x < b, a ≤ x < b, a < x ≤ b
    m_bnd = re.search(
        r"(-?\d+(?:/\d+|\.\d+)?)\s*(≤|<|<=)\s*[xt]\s*(≤|<|<=)\s*(-?\d+(?:/\d+|\.\d+)?)",
        low,
    )
    if m_bnd:
        lo = float(sp.Rational(m_bnd.group(1)))
        lo_strict = m_bnd.group(2) == "<"
        hi_strict = m_bnd.group(3) == "<"
        hi = float(sp.Rational(m_bnd.group(4)))

        def _in_bnd(v: float) -> bool:
            ok_lo = (v > lo + 1e-9) if lo_strict else (v >= lo - 1e-9)
            ok_hi = (v < hi - 1e-9) if hi_strict else (v <= hi + 1e-9)
            return ok_lo and ok_hi

        return _in_bnd, f"[{lo}, {hi}]" if not (lo_strict or hi_strict) else f"({lo}, {hi})"

    # Lower bound: x > a, x ≥ a, x >= a
    m_lo = re.search(r"\b[xt]\s*(>|≥|>=)\s*(-?\d+(?:/\d+|\.\d+)?)", low)
    if m_lo:
        bound = float(sp.Rational(m_lo.group(2)))
        strict = m_lo.group(1) == ">"
        return (
            (lambda v: v > bound + 1e-9) if strict else (lambda v: v >= bound - 1e-9),
            f"x {m_lo.group(1)} {bound}",
        )

    # Upper bound: x < b, x ≤ b, x <= b
    m_hi = re.search(r"\b[xt]\s*(<|≤|<=)\s*(-?\d+(?:/\d+|\.\d+)?)", low)
    if m_hi:
        bound = float(sp.Rational(m_hi.group(2)))
        strict = m_hi.group(1) == "<"
        return (
            (lambda v: v < bound - 1e-9) if strict else (lambda v: v <= bound + 1e-9),
            f"x {m_hi.group(1)} {bound}",
        )

    return None, ""


def _resolve_generic_part(
    context: str,
    conditions: tuple[str, ...],
    part_text: str,
    answer_text: str,
    options: tuple[str, ...],
    key: str | None,
) -> IndependentCheck | None:
    """Re-solve standard mathematical phrasing directly from student text."""
    full = context + " " + " ".join(conditions) + " " + part_text

    # Linear or quadratic solve: "Solve <expr> = <rhs>" (RESPECTING explicit domain!)
    m_solve = re.search(r"Solve\s+([^.=]+?)\s*=\s*([^.,;\n]+?)(?:\s+(?:for|where|given)\b|[.,;\n]|$)", full, re.I)
    if m_solve and (
        "value of x" in part_text.lower()
        or "values of x" in part_text.lower()
        or "solve" in part_text.lower()
        or re.search(r"\bfind\s+x\b", part_text.lower())
    ):
        try:
            lhs = parse_student_expr(m_solve.group(1))
            rhs = parse_student_expr(m_solve.group(2))
            dom_fn, dom_label = _extract_domain_filter(full)
            # For trig equations on explicit intervals x ∈ [lo, hi], use solveset to avoid missing periodic roots
            m_mem = re.search(r"[xt]\s*∈\s*\[\s*([^,\]]+)\s*,\s*([^\]]+)\s*\]", full)
            if m_mem and lhs.has(sp.sin, sp.cos, sp.tan):
                lo_e = parse_student_expr(m_mem.group(1))
                hi_e = parse_student_expr(m_mem.group(2))
                sset = sp.solveset(lhs - rhs, X, domain=sp.Interval(lo_e, hi_e))
                if isinstance(sset, sp.FiniteSet):
                    all_real_sols = sorted(float(s.evalf()) for s in sset if s.is_real)
                else:
                    return IndependentCheck("solve_eq", "unverified", f"Non-finite trig solution set {sset}.")
            else:
                all_real_sols = sorted(float(s.evalf()) for s in sp.solve(lhs - rhs, X) if s.is_real)
            sols = [v for v in all_real_sols if dom_fn(v)] if dom_fn is not None else all_real_sols
            # Parse symbolic OR numeric claimed roots cleanly (handles e.g. "(ln(4), ln(5))" as well as "-2, 2")
            cleaned_ans = answer_text.strip()
            if cleaned_ans.startswith("(") and cleaned_ans.endswith(")"):
                cleaned_ans = cleaned_ans[1:-1]
            raw_tokens = [tok.strip() for tok in re.split(r",|\bor\b", cleaned_ans) if tok.strip()]
            claimed_nums: list[float] = []
            for tok in raw_tokens:
                try:
                    ev = parse_student_expr(tok).evalf()
                    if ev.is_real:
                        claimed_nums.append(float(ev))
                except Exception:
                    pass
            if not claimed_nums:
                claimed_nums = [
                    float(sp.Rational(tok.replace("−", "-")).evalf()) if "/" in tok else float(tok.replace("−", "-"))
                    for tok in re.findall(r"[−-]?\d+(?:/\d+|\.\d+)?", answer_text)
                ]
            claimed_nums.sort()
            if dom_fn is not None and any(not dom_fn(v) for v in claimed_nums):
                return IndependentCheck(
                    "solve_eq",
                    "failed",
                    f"Claimed answer {claimed_nums} violates explicit domain {dom_label} (valid roots: {sols}).",
                    computed=str(sols),
                    claimed=answer_text,
                )
            if sols and len(sols) == len(claimed_nums) and all(abs(a - b) < 1e-4 for a, b in zip(sols, claimed_nums, strict=True)):
                dom_note = f" within {dom_label}" if dom_label else ""
                return IndependentCheck("solve_eq", "verified", f"Independent roots {sols}{dom_note} match claimed.")
            return IndependentCheck("solve_eq", "failed", f"Independent roots {sols} != claimed {answer_text!r}.")
        except Exception as exc:
            return IndependentCheck("solve_eq", "unverified", f"Parse error in solve: {exc}")

    # Evaluate f(a)
    m_fn = re.search(r"\b([fgh])\(([xt])\)\s*=\s*([^.,;\n]+)", full)
    m_ev = re.search(r"Evaluate\s+[fgh]\(([−-]?\d+(?:/\d+|\.\d+)?)\)", part_text)
    if m_fn and m_ev:
        try:
            var = X if m_fn.group(2) == "x" else T
            expr = parse_student_expr(m_fn.group(3))
            pt = parse_student_expr(m_ev.group(1))
            val = expr.subs(var, pt)
            claimed = parse_student_expr(options["ABCDE".index(key)] if (options and key) else answer_text)
            ok = _expr_equiv(val, claimed)
            return IndependentCheck("evaluate_fn", "verified" if ok else "failed",
                                    f"f({pt}) matched." if ok else f"f({pt})={val} != {claimed}.")
        except Exception as exc:
            return IndependentCheck("evaluate_fn", "unverified", f"Evaluate parse error: {exc}")

    # Differentiate f'(x)
    if m_fn and ("find f'(x)" in part_text.lower() or "find h'(t)" in part_text.lower() or "find g'(x)" in part_text.lower() or "derivative" in part_text.lower()):
        try:
            var = X if m_fn.group(2) == "x" else T
            expr = parse_student_expr(m_fn.group(3))
            d_true = sp.diff(expr, var)
            claimed = parse_student_expr(options["ABCDE".index(key)] if (options and key) else answer_text)
            ok = _expr_equiv(d_true, claimed)
            return IndependentCheck("differentiate", "verified" if ok else "failed",
                                    "Derivative matches." if ok else f"Expected {d_true}, got {claimed}.")
        except Exception as exc:
            return IndependentCheck("differentiate", "unverified", f"Derivative parse error: {exc}")

    # Definite integral from a to b
    m_int = re.search(r"integral.*?from\s+([−-]?\d+(?:/\d+)?)\s+to\s+([−-]?\d+(?:/\d+)?)", part_text, re.I)
    if m_fn and m_int:
        try:
            var = X if m_fn.group(2) == "x" else T
            expr = parse_student_expr(m_fn.group(3))
            a = parse_student_expr(m_int.group(1))
            b = parse_student_expr(m_int.group(2))
            val = sp.integrate(expr, (var, a, b))
            if "average value" in part_text.lower():
                val = val / (b - a)
            claimed = parse_student_expr(options["ABCDE".index(key)] if (options and key) else answer_text)
            ok = _expr_equiv(val, claimed)
            return IndependentCheck("definite_integral", "verified" if ok else "failed",
                                    "Integral matches." if ok else f"Expected {val}, got {claimed}.")
        except Exception as exc:
            return IndependentCheck("definite_integral", "unverified", f"Integral parse error: {exc}")

    # Tangent gradient at x = a
    m_tan = re.search(r"gradient of the tangent.*?at\s+[xt]\s*=\s*([−-]?\d+(?:/\d+)?)", part_text, re.I)
    if m_fn and m_tan:
        try:
            var = X if m_fn.group(2) == "x" else T
            expr = parse_student_expr(m_fn.group(3))
            pt = parse_student_expr(m_tan.group(1))
            val = sp.diff(expr, var).subs(var, pt)
            claimed = parse_student_expr(options["ABCDE".index(key)] if (options and key) else answer_text)
            ok = _expr_equiv(val, claimed)
            return IndependentCheck("tangent_gradient", "verified" if ok else "failed",
                                    "Tangent gradient matches." if ok else f"Expected {val}, got {claimed}.")
        except Exception as exc:
            return IndependentCheck("tangent_gradient", "unverified", f"Tangent parse error: {exc}")

    # Right triangle Pythagoras
    m_tri = re.search(r"shorter sides\s+(\d+)\s*cm\s+and\s+(\d+)\s*cm", full, re.I)
    if m_tri:
        a, b = int(m_tri.group(1)), int(m_tri.group(2))
        c_true = sp.sqrt(a**2 + b**2)
        if "area" in part_text.lower():
            val = sp.Rational(a * b, 2)
        elif "perimeter" in part_text.lower():
            val = a + b + c_true
        else:
            val = c_true
        try:
            claimed = parse_student_expr(answer_text)
            ok = _expr_equiv(val, claimed)
            return IndependentCheck("pythagoras", "verified" if ok else "failed",
                                    "Right-triangle result matches." if ok else f"Expected {val}, got {claimed}.")
        except Exception as exc:
            return IndependentCheck("pythagoras", "unverified", f"Pythagoras parse error: {exc}")

    # Complex number modulus / conjugate product / real/imag
    m_z = re.search(r"z\s*=\s*([−-]?\d+)\s*([+−-])\s*(\d+)i", full)
    if m_z:
        re_p = int(m_z.group(1).replace("−", "-"))
        sgn = -1 if m_z.group(2) in ("−", "-") else 1
        im_p = sgn * int(m_z.group(3))
        z = re_p + sp.I * im_p
        if "|z|²" in part_text or "z·z̄" in part_text or "z*z" in part_text:
            val = sp.expand(z * sp.conjugate(z))
        elif "|z|" in part_text or "modulus" in part_text.lower():
            val = sp.Abs(z)
        elif "real part" in part_text.lower() and "square" in part_text.lower():
            val = sp.re(z**2)
        elif "imaginary part" in part_text.lower() and "square" in part_text.lower():
            val = sp.im(z**2)
        else:
            return None
        try:
            claimed = parse_student_expr(answer_text, allow_complex=True)
            ok = _expr_equiv(val, claimed)
            return IndependentCheck("complex_calc", "verified" if ok else "failed",
                                    "Complex calculation matches." if ok else f"Expected {val}, got {claimed}.")
        except Exception as exc:
            return IndependentCheck("complex_calc", "unverified", f"Complex parse error: {exc}")

    # 2D vector dot product / magnitude
    m_uv = re.search(r"u\s*=\s*\(([−-]?\d+),\s*([−-]?\d+)\)\s*and\s*v\s*=\s*\(([−-]?\d+),\s*([−-]?\d+)\)", full)
    if m_uv:
        u1, u2, v1, v2 = (int(m_uv.group(k).replace("−", "-")) for k in (1, 2, 3, 4))
        if "dot product" in part_text.lower() or "u·v" in part_text:
            val = sp.Integer(u1 * v1 + u2 * v2)
        elif "|u|" in part_text:
            val = sp.sqrt(u1**2 + u2**2)
        else:
            return None
        try:
            claimed = parse_student_expr(answer_text)
            ok = _expr_equiv(val, claimed)
            return IndependentCheck("vector2d", "verified" if ok else "failed",
                                    "Vector calculation matches." if ok else f"Expected {val}, got {claimed}.")
        except Exception as exc:
            return IndependentCheck("vector2d", "unverified", f"Vector parse error: {exc}")

    # Continuous PDF normalization / mean on [0, b]
    m_pdf = re.search(r"PDF.*?f\(x\)\s*=\s*k\*?([^*.,;\n]+?)\s+for\s+0\s*≤\s*x\s*≤\s*(\d+)", full, re.I)
    if m_pdf:
        try:
            kernel = parse_student_expr(m_pdf.group(1))
            hi = sp.Integer(int(m_pdf.group(2)))
            mass = sp.integrate(kernel, (X, 0, hi))
            k_val = sp.Rational(1, 1) / mass
            if "value of k" in part_text.lower():
                val = k_val
            elif "mean" in part_text.lower() or "e(x)" in part_text.lower():
                val = sp.integrate(X * k_val * kernel, (X, 0, hi))
            else:
                return None
            claimed = parse_student_expr(options["ABCDE".index(key)] if (options and key) else answer_text)
            ok = _expr_equiv(val, claimed)
            return IndependentCheck("pdf_calc", "verified" if ok else "failed",
                                    "PDF calculation matches." if ok else f"Expected {val}, got {claimed}.")
        except Exception as exc:
            return IndependentCheck("pdf_calc", "unverified", f"PDF parse error: {exc}")

    return None


def verify_student_question(
    *,
    question_id: str,
    context: str,
    conditions: tuple[str, ...],
    part_texts: tuple[str, ...],
    answer_texts: tuple[str, ...],
    options: tuple[str, ...] = (),
    key: str | None = None,
    plot: Any | None = None,
) -> IndependentAuditResult:
    """Audit a single question STRICTLY from student-facing text, plot, options, and claimed answer."""
    checks: list[IndependentCheck] = []

    # Always run statistical/domain feasibility & plot consistency & MCQ uniqueness
    checks.extend(_check_statistical_feasibility(context, part_texts))
    checks.extend(_check_plot_consistency(context, conditions, plot))
    mc_chk = _check_mcq_uniqueness(options, key)
    if mc_chk is not None:
        checks.append(mc_chk)

    # Independent math re-solving
    checks.extend(_check_known_student_problems(context, conditions, part_texts, answer_texts, options, key))

    if any(c.status == "failed" for c in checks):
        overall: CheckStatus = "failed"
    elif checks and all(c.status == "verified" for c in checks):
        # Ensure at least one domain/math check actually ran beyond just MCQ uniqueness
        non_trivial = [c for c in checks if c.name != "mcq_unique_options"]
        overall = "verified" if non_trivial else "unverified"
    else:
        overall = "unverified"

    return IndependentAuditResult(question_id=question_id, overall_status=overall, checks=tuple(checks))

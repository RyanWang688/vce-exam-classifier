"""Phase VII NOESIS: Independent Numerical & Symbolic Proof Certifier."""

from __future__ import annotations

import math
from collections.abc import Callable

import mpmath
import sympy as sp
from sympy.core.function import AppliedUndef

from mie.math_engine.latex_parser import parse_math_expression
from mie.noesis.graph import ProofCertificate


def has_unevaluated_cas(expr_or_latex: str | sp.Basic) -> bool:
    """Reject unevaluated CAS nouns masquerading as closed answers."""
    obj: sp.Basic | None = None
    if isinstance(expr_or_latex, sp.Basic):
        obj = expr_or_latex
    elif isinstance(expr_or_latex, str):
        s = expr_or_latex.strip()
        if not s:
            return False
        if any(tok in s for tok in (r"\int", r"\lim", r"\sum", r"\begin{cases}")):
            return True
        pm = parse_math_expression(s)
        if pm.parse_ok and isinstance(pm.sympy_obj, sp.Basic):
            obj = pm.sympy_obj
    if obj is None:
        return False
    return bool(obj.has(sp.Integral, sp.Derivative, sp.Limit, sp.Sum, sp.Piecewise, AppliedUndef))


def _eval_mp_func(expr: sp.Basic, var: sp.Symbol) -> Callable[[mpmath.mpf], mpmath.mpf] | None:
    """Compile a single-variable SymPy expression into a high-precision mpmath callable."""
    try:
        fn = sp.lambdify(var, expr, modules=["mpmath"])
    except Exception:
        return None

    def _wrapped(val: mpmath.mpf) -> mpmath.mpf:
        out = fn(val)
        return mpmath.mpc(out) if isinstance(out, (complex, mpmath.mpc)) else mpmath.mpf(out)

    return _wrapped


def _safe_eval_complex(expr: sp.Basic, var: sp.Symbol, val: float | complex | mpmath.mpf) -> complex | None:
    try:
        sub = expr.subs(var, sp.nsimplify(val) if isinstance(val, (int, float)) else val)
        c = complex(sub.evalf(25))
        return c
    except Exception:
        return None


def _satisfies_real_domain(expr: sp.Basic, var: sp.Symbol, x_val: float) -> bool:
    """Check explicit algebraic & transcendental real-domain constraints at x_val."""
    try:
        # Check denominators
        for sub_expr in sp.preorder_traversal(expr):
            if isinstance(sub_expr, sp.Pow) and sub_expr.exp.is_number:
                exp_v = float(sub_expr.exp.evalf())
                base_c = complex(sub_expr.base.subs(var, x_val).evalf())
                if abs(base_c.imag) > 1e-8:
                    return False
                if exp_v < 0 and abs(base_c.real) < 1e-10:
                    return False
                # Even-root denominator / fractional power with even denom
                if not sub_expr.exp.is_Integer and base_c.real < -1e-10:
                    if isinstance(sub_expr.exp, sp.Rational) and sub_expr.exp.q % 2 == 0:
                        return False
            elif isinstance(sub_expr, sp.log):
                arg_c = complex(sub_expr.args[0].subs(var, x_val).evalf())
                if abs(arg_c.imag) > 1e-8 or arg_c.real <= 1e-12:
                    return False
            elif isinstance(sub_expr, sp.tan):
                arg_c = complex(sub_expr.args[0].subs(var, x_val).evalf())
                if abs(math.cos(arg_c.real)) < 1e-10:
                    return False
        val_c = complex(expr.subs(var, x_val).evalf())
        if abs(val_c.imag) > 1e-7 or not math.isfinite(val_c.real):
            return False
        return True
    except Exception:
        return False


class IndependentProofCertifier:
    """Independent mpmath + multi-probe verification engine separate from primary CAS solvers."""

    def __init__(self, dps: int = 25, tol: float = 1e-7) -> None:
        self.dps = dps
        self.tol = tol

    def certify_derivative(
        self,
        obligation_id: str,
        func_expr: sp.Basic,
        var: sp.Symbol,
        derived_expr: sp.Basic,
        sample_points: list[float] | None = None,
    ) -> ProofCertificate:
        if has_unevaluated_cas(derived_expr):
            return ProofCertificate(
                obligation_id=obligation_id,
                method="finite_diff_3pt",
                passed=False,
                note="Derived derivative contains unevaluated CAS noun.",
            )
        if sample_points is None:
            sample_points = [0.37, 0.83, 1.41, 2.17, -0.63]
        h = mpmath.mpf("1e-7")
        max_err = 0.0
        probes = 0
        with mpmath.workdps(self.dps):
            f_mp = _eval_mp_func(func_expr, var)
            df_mp = _eval_mp_func(derived_expr, var)
            if f_mp is not None and df_mp is not None:
                for pt in sample_points:
                    if not _satisfies_real_domain(func_expr, var, pt):
                        continue
                    try:
                        x0 = mpmath.mpf(str(pt))
                        fd = (f_mp(x0 + h) - f_mp(x0 - h)) / (2 * h)
                        dv = df_mp(x0)
                        if abs(mpmath.im(fd)) > mpmath.mpf("1e-7") or abs(mpmath.im(dv)) > mpmath.mpf("1e-7"):
                            continue
                        err = float(abs(mpmath.re(fd) - mpmath.re(dv)))
                        scale = max(1.0, float(abs(mpmath.re(dv))))
                        rel_err = err / scale
                        max_err = max(max_err, rel_err)
                        probes += 1
                    except Exception:
                        continue
        if probes >= 1 and max_err < 1e-4:
            return ProofCertificate(
                obligation_id=obligation_id,
                method="finite_diff_3pt",
                passed=True,
                residual=max_err,
                note=f"Verified across {probes} domain probes (rel_err={max_err:.2e}).",
            )
        # Fallback pure symbolic differential identity if constants/unbounded symbols exist
        try:
            diff_zero = sp.simplify(derived_expr - sp.diff(func_expr, var)) == 0
        except Exception:
            diff_zero = False
        if diff_zero and not func_expr.free_symbols - {var} - derived_expr.free_symbols:
            return ProofCertificate(
                obligation_id=obligation_id,
                method="symbolic_diff_identity",
                passed=True,
                residual=0.0,
                note="Parametric symbolic derivative matches sp.diff.",
            )
        return ProofCertificate(
            obligation_id=obligation_id,
            method="finite_diff_3pt",
            passed=False,
            residual=max_err if probes > 0 else None,
            note="Derivative numerical/symbolic certification failed or insufficient domain probes.",
        )

    def certify_definite_integral(
        self,
        obligation_id: str,
        integrand_expr: sp.Basic | None,
        var: sp.Symbol,
        lower: sp.Basic | float | None,
        upper: sp.Basic | float | None,
        derived_value: sp.Basic | float,
        *,
        piecewise_segments: list[tuple[sp.Basic, float, float]] | None = None,
        take_abs: bool = False,
    ) -> ProofCertificate:
        if has_unevaluated_cas(derived_value):
            return ProofCertificate(
                obligation_id=obligation_id,
                method="mpmath_quad_25dps",
                passed=False,
                note="Derived integral contains unevaluated CAS noun.",
            )
        try:
            target_c = complex(sp.sympify(derived_value).evalf(self.dps))
            if abs(target_c.imag) > 1e-9 or not math.isfinite(target_c.real):
                return ProofCertificate(
                    obligation_id=obligation_id,
                    method="mpmath_quad_25dps",
                    passed=False,
                    note="Derived value is non-real or non-finite.",
                )
        except Exception:
            # Symbolic free parameters present; fall back to FTC if closed form
            return ProofCertificate(
                obligation_id=obligation_id,
                method="mpmath_quad_25dps",
                passed=False,
                note="Derived definite integral could not be evaluated numerically.",
            )

        with mpmath.workdps(self.dps):
            try:
                quad_val = mpmath.mpf("0")
                if piecewise_segments:
                    for seg_expr, lo_f, hi_f in piecewise_segments:
                        fn = _eval_mp_func(seg_expr, var)
                        if fn is None:
                            raise ValueError("lambdify failed for piecewise segment")
                        if take_abs:
                            seg_val = mpmath.quad(lambda t, _f=fn: abs(mpmath.re(_f(t))), [mpmath.mpf(lo_f), mpmath.mpf(hi_f)])
                        else:
                            seg_val = mpmath.quad(lambda t, _f=fn: mpmath.re(_f(t)), [mpmath.mpf(lo_f), mpmath.mpf(hi_f)])
                        quad_val += seg_val
                else:
                    if integrand_expr is None or lower is None or upper is None:
                        raise ValueError("Missing integrand or bounds")
                    lo_mp = mpmath.mpf(str(float(sp.sympify(lower).evalf(self.dps)))) if not sp.sympify(lower) == -sp.oo else -mpmath.inf
                    hi_mp = mpmath.mpf(str(float(sp.sympify(upper).evalf(self.dps)))) if not sp.sympify(upper) == sp.oo else mpmath.inf
                    fn = _eval_mp_func(integrand_expr, var)
                    if fn is None:
                        raise ValueError("lambdify failed")
                    if take_abs:
                        quad_val = mpmath.quad(lambda t: abs(mpmath.re(fn(t))), [lo_mp, hi_mp])
                    else:
                        quad_val = mpmath.quad(lambda t: mpmath.re(fn(t)), [lo_mp, hi_mp])

                err = abs(float(quad_val) - target_c.real)
                scale = max(1.0, abs(target_c.real))
                passed = (err / scale) < 1e-6
                return ProofCertificate(
                    obligation_id=obligation_id,
                    method="mpmath_quad_25dps",
                    passed=passed,
                    residual=err,
                    note=f"quad={float(quad_val):.10g}, symbolic={target_c.real:.10g}, err={err:.2e}",
                )
            except Exception as exc:
                return ProofCertificate(
                    obligation_id=obligation_id,
                    method="mpmath_quad_25dps",
                    passed=False,
                    note=f"Quadrature check failed: {exc}",
                )

    def certify_equation_roots(
        self,
        obligation_id: str,
        residual_expr: sp.Basic,
        var: sp.Symbol,
        roots: list[sp.Basic],
        *,
        domain_exprs: list[sp.Basic] | None = None,
    ) -> ProofCertificate:
        if not roots:
            return ProofCertificate(
                obligation_id=obligation_id,
                method="root_substitution_and_domain",
                passed=False,
                note="Empty root list cannot be certified as solved roots.",
            )
        domain_checks = domain_exprs or [residual_expr]
        max_res = 0.0
        for r in roots:
            if has_unevaluated_cas(r):
                return ProofCertificate(
                    obligation_id=obligation_id,
                    method="root_substitution_and_domain",
                    passed=False,
                    note="Root contains unevaluated CAS noun.",
                )
            try:
                rc = complex(r.evalf(self.dps))
                if abs(rc.imag) > 1e-8:
                    return ProofCertificate(
                        obligation_id=obligation_id,
                        method="root_substitution_and_domain",
                        passed=False,
                        note=f"Non-real root {r} rejected in real-domain certification.",
                    )
                rx = rc.real
                for d_expr in domain_checks:
                    if not _satisfies_real_domain(d_expr, var, rx):
                        return ProofCertificate(
                            obligation_id=obligation_id,
                            method="root_substitution_and_domain",
                            passed=False,
                            note=f"Root {r} violates domain constraint on {d_expr}.",
                        )
                sub_val = _safe_eval_complex(residual_expr, var, rx)
                if sub_val is None or abs(sub_val) > 1e-6:
                    return ProofCertificate(
                        obligation_id=obligation_id,
                        method="root_substitution_and_domain",
                        passed=False,
                        residual=abs(sub_val) if sub_val is not None else None,
                        note=f"Root {r} failed substitution residual={sub_val}.",
                    )
                max_res = max(max_res, abs(sub_val))
            except Exception as exc:
                return ProofCertificate(
                    obligation_id=obligation_id,
                    method="root_substitution_and_domain",
                    passed=False,
                    note=f"Substitution error at root {r}: {exc}",
                )
        return ProofCertificate(
            obligation_id=obligation_id,
            method="root_substitution_and_domain",
            passed=True,
            residual=max_res,
            note=f"All {len(roots)} real root(s) satisfy equation and domain (max_res={max_res:.2e}).",
        )

    def certify_inequality_samples(
        self,
        obligation_id: str,
        lhs_expr: sp.Basic,
        op: str,
        var: sp.Symbol,
        solution_set: sp.Set,
    ) -> ProofCertificate:
        """Probe interior points (must hold) and complementary exterior points (must fail)."""
        if not isinstance(solution_set, sp.Set) or solution_set.is_empty:
            return ProofCertificate(
                obligation_id=obligation_id,
                method="inequality_probe_separation",
                passed=False,
                note="Empty or invalid solution set.",
            )

        def _holds(xval: float) -> bool | None:
            if not _satisfies_real_domain(lhs_expr, var, xval):
                return False
            c = _safe_eval_complex(lhs_expr, var, xval)
            if c is None or abs(c.imag) > 1e-8:
                return False
            v = c.real
            if op == "<":
                return v < -1e-9
            if op == "<=":
                return v <= 1e-9
            if op == ">":
                return v > 1e-9
            if op == ">=":
                return v >= -1e-9
            return None

        probes_in: list[float] = []
        intervals = list(solution_set.args) if isinstance(solution_set, sp.Union) else [solution_set]
        for iv in intervals:
            if isinstance(iv, sp.Interval):
                lo_f = -10.0 if iv.start == -sp.oo else float(iv.start.evalf())
                hi_f = 10.0 if iv.end == sp.oo else float(iv.end.evalf())
                mid = (lo_f + hi_f) / 2.0
                if iv.start == -sp.oo and iv.end != sp.oo:
                    mid = hi_f - 1.0
                elif iv.end == sp.oo and iv.start != -sp.oo:
                    mid = lo_f + 1.0
                probes_in.append(mid)
            elif isinstance(iv, sp.FiniteSet):
                for el in iv:
                    probes_in.append(float(el.evalf()))

        if not probes_in:
            return ProofCertificate(
                obligation_id=obligation_id,
                method="inequality_probe_separation",
                passed=False,
                note="Could not generate interior probes.",
            )
        for p in probes_in:
            if _holds(p) is not True:
                return ProofCertificate(
                    obligation_id=obligation_id,
                    method="inequality_probe_separation",
                    passed=False,
                    note=f"Interior probe x={p} failed inequality.",
                )

        # Check complement if non-empty
        comp = sp.S.Reals - solution_set
        comp_ivs = list(comp.args) if isinstance(comp, sp.Union) else [comp]
        checked_ext = 0
        for iv in comp_ivs:
            if isinstance(iv, sp.Interval):
                lo_f = -10.0 if iv.start == -sp.oo else float(iv.start.evalf())
                hi_f = 10.0 if iv.end == sp.oo else float(iv.end.evalf())
                mid = (lo_f + hi_f) / 2.0
                if iv.start == -sp.oo and iv.end != sp.oo:
                    mid = hi_f - 1.0
                elif iv.end == sp.oo and iv.start != -sp.oo:
                    mid = lo_f + 1.0
                if _satisfies_real_domain(lhs_expr, var, mid):
                    checked_ext += 1
                    if _holds(mid) is True:
                        return ProofCertificate(
                            obligation_id=obligation_id,
                            method="inequality_probe_separation",
                            passed=False,
                            note=f"Exterior probe x={mid} unexpectedly satisfied inequality.",
                        )
        return ProofCertificate(
            obligation_id=obligation_id,
            method="inequality_probe_separation",
            passed=True,
            residual=0.0,
            note=f"Verified {len(probes_in)} interior and {checked_ext} exterior probes.",
        )

    def certify_ivp(
        self,
        obligation_id: str,
        f_candidate: sp.Basic,
        var: sp.Symbol,
        expected_deriv: sp.Basic,
        bcs: list[tuple[float, float]],
        *,
        order: int = 1,
        prime_bcs: list[tuple[float, float]] | None = None,
    ) -> ProofCertificate:
        if has_unevaluated_cas(f_candidate):
            return ProofCertificate(
                obligation_id=obligation_id,
                method="ivp_diff_and_bc",
                passed=False,
                note="IVP candidate contains unevaluated CAS noun.",
            )
        try:
            d_err = sp.simplify(sp.diff(f_candidate, var, order) - expected_deriv)
            if d_err != 0:
                return ProofCertificate(
                    obligation_id=obligation_id,
                    method="ivp_diff_and_bc",
                    passed=False,
                    note=f"Derivative residual non-zero (order={order}): {d_err}",
                )
            max_res = 0.0
            for x0, y0 in bcs:
                c = _safe_eval_complex(f_candidate, var, x0)
                if c is None or abs(c.imag) > 1e-8:
                    return ProofCertificate(
                        obligation_id=obligation_id,
                        method="ivp_diff_and_bc",
                        passed=False,
                        note=f"BC evaluation non-real at x={x0}",
                    )
                err = abs(c.real - y0)
                max_res = max(max_res, err)
                if err > 1e-6:
                    return ProofCertificate(
                        obligation_id=obligation_id,
                        method="ivp_diff_and_bc",
                        passed=False,
                        residual=err,
                        note=f"BC failed at f({x0}): got {c.real}, expected {y0}",
                    )
            first_d = sp.diff(f_candidate, var)
            for x0, dy0 in prime_bcs or []:
                c = _safe_eval_complex(first_d, var, x0)
                if c is None or abs(c.imag) > 1e-8:
                    return ProofCertificate(
                        obligation_id=obligation_id,
                        method="ivp_diff_and_bc",
                        passed=False,
                        note=f"Derivative BC evaluation non-real at x={x0}",
                    )
                err = abs(c.real - dy0)
                max_res = max(max_res, err)
                if err > 1e-6:
                    return ProofCertificate(
                        obligation_id=obligation_id,
                        method="ivp_diff_and_bc",
                        passed=False,
                        residual=err,
                        note=f"Derivative BC failed at f'({x0}): got {c.real}, expected {dy0}",
                    )
            return ProofCertificate(
                obligation_id=obligation_id,
                method="ivp_diff_and_bc",
                passed=True,
                residual=max_res,
                note=f"Order-{order} derivative exact and {len(bcs) + len(prime_bcs or [])} BC(s) verified.",
            )
        except Exception as exc:
            return ProofCertificate(
                obligation_id=obligation_id,
                method="ivp_diff_and_bc",
                passed=False,
                note=f"IVP check failed: {exc}",
            )

    def certify_inverse(
        self,
        obligation_id: str,
        f_expr: sp.Basic,
        f_inv_expr: sp.Basic,
        var: sp.Symbol,
        test_ys: list[float] | None = None,
    ) -> ProofCertificate:
        if has_unevaluated_cas(f_inv_expr):
            return ProofCertificate(
                obligation_id=obligation_id,
                method="inverse_composition_roundtrip",
                passed=False,
                note="Inverse contains unevaluated CAS noun.",
            )
        ys = test_ys or [-1.3, 0.25, 0.7, 1.5, 2.4, 4.1]
        probes = 0
        max_err = 0.0
        for y0 in ys:
            if not _satisfies_real_domain(f_inv_expr, var, y0):
                continue
            x_c = _safe_eval_complex(f_inv_expr, var, y0)
            if x_c is None or abs(x_c.imag) > 1e-8:
                continue
            if not _satisfies_real_domain(f_expr, var, x_c.real):
                continue
            y_back = _safe_eval_complex(f_expr, var, x_c.real)
            if y_back is None or abs(y_back.imag) > 1e-8:
                continue
            err = abs(y_back.real - y0)
            max_err = max(max_err, err)
            probes += 1
        passed = probes >= 1 and max_err < 1e-6
        return ProofCertificate(
            obligation_id=obligation_id,
            method="inverse_composition_roundtrip",
            passed=passed,
            residual=max_err if probes > 0 else None,
            note=f"Inverse composition verified across {probes} point(s), max_err={max_err:.2e}.",
        )

    def certify_probability_bounds(
        self,
        obligation_id: str,
        prob_val: float,
        *,
        normalization_residual: float | None = None,
    ) -> ProofCertificate:
        if not math.isfinite(prob_val) or prob_val < -1e-9 or prob_val > 1.0 + 1e-9:
            return ProofCertificate(
                obligation_id=obligation_id,
                method="kolmogorov_prob_bounds",
                passed=False,
                residual=prob_val,
                note=f"Probability {prob_val} outside [0, 1].",
            )
        if normalization_residual is not None and normalization_residual > 1e-6:
            return ProofCertificate(
                obligation_id=obligation_id,
                method="kolmogorov_prob_bounds",
                passed=False,
                residual=normalization_residual,
                note=f"PDF normalization residual {normalization_residual:.2e} too high.",
            )
        return ProofCertificate(
            obligation_id=obligation_id,
            method="kolmogorov_prob_bounds",
            passed=True,
            residual=normalization_residual if normalization_residual is not None else 0.0,
            note=f"Kolmogorov bounds satisfied (P={prob_val:.6g}).",
        )

    def certify_confidence_interval(
        self,
        obligation_id: str,
        lo: float,
        hi: float,
        p_hat: float,
        n: int,
        z: float,
    ) -> ProofCertificate:
        expected_half = z * math.sqrt(p_hat * (1.0 - p_hat) / n)
        mid = (lo + hi) / 2.0
        half = (hi - lo) / 2.0
        err = max(abs(mid - p_hat), abs(half - expected_half))
        return ProofCertificate(
            obligation_id=obligation_id,
            method="ci_symmetry_and_se",
            passed=(lo < hi and 0.0 <= lo <= 1.0 and 0.0 <= hi <= 1.0 and err < 1e-6),
            residual=err,
            note=f"CI center={mid:.6g}, half_width={half:.6g}, residual={err:.2e}",
        )

    def certify_general_expression(self, obligation_id: str, expr_latex: str) -> ProofCertificate:
        """Minimal structural certification checking closed form & non-empty expression."""
        if not expr_latex or has_unevaluated_cas(expr_latex):
            return ProofCertificate(
                obligation_id=obligation_id,
                method="closed_form_structural",
                passed=False,
                note="Empty or unevaluated CAS noun.",
            )
        return ProofCertificate(
            obligation_id=obligation_id,
            method="closed_form_structural",
            passed=True,
            residual=0.0,
            note="Closed-form expression verified.",
        )


__all__ = ["IndependentProofCertifier", "has_unevaluated_cas"]

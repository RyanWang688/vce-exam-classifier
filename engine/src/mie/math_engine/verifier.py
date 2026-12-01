"""Symbolic & numerical mathematical verification engine with 4-valued epistemic output."""

from __future__ import annotations

import math
import time
from typing import Any

import mpmath
import sympy as sp
from pydantic import Field
from sympy.calculus.util import continuous_domain, function_range
from sympy.core.relational import Relational

from mie.data.schemas import (
    CanonicalQuestion,
    FigureSpec,
    QuestionType,
    StrictModel,
    VerificationEpistemicStatus,
)
from mie.math_engine.latex_parser import parse_math_expression

mpmath.mp.dps = 50

_SAMPLE_OFFSETS = [
    -7.31, -4.19, -2.718, -1.618, -1.13, -0.77, -0.43, -0.17,
    0.13, 0.37, 0.618, 0.89, 1.27, 1.732, 2.35, 3.1415, 4.67, 6.29,
]


class VerificationResult(StrictModel):
    status: VerificationEpistemicStatus
    confidence: float = Field(..., ge=0.0, le=1.0)
    proof_trace: list[str] = Field(default_factory=list)
    domain_checked: str = "unspecified"
    counterexample: str | None = None
    computed_value: str | None = None
    latency_ms: float = 0.0


def _timed(fn):
    def wrapper(*args, **kwargs) -> VerificationResult:
        t0 = time.perf_counter()
        res = fn(*args, **kwargs)
        res.latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        return res

    return wrapper


def _real_domain(expr: sp.Expr, var: sp.Symbol, domain: sp.Set) -> sp.Set | None:
    try:
        normalized = expr
        if expr.has(sp.tan, sp.cot, sp.sec, sp.csc):
            normalized = expr.replace(sp.tan, lambda u: sp.sin(u) / sp.cos(u))
            normalized = normalized.replace(sp.cot, lambda u: sp.cos(u) / sp.sin(u))
            normalized = normalized.replace(sp.sec, lambda u: 1 / sp.cos(u))
            normalized = normalized.replace(sp.csc, lambda u: 1 / sp.sin(u))
        return continuous_domain(normalized, var, domain)
    except Exception:
        return None


def _pick_sample_points(domain: sp.Set, count: int = 16) -> list[float]:
    if domain.has(sp.ImageSet):
        return list(_SAMPLE_OFFSETS[:count])
    pts: list[float] = []
    candidates = list(_SAMPLE_OFFSETS)
    for k in range(1, 20):
        candidates.extend([k * 0.23, -k * 0.23, math.pi * k / 7.0])
    for v in candidates:
        try:
            if domain.contains(sp.Float(v)) is sp.true:
                pts.append(v)
                if len(pts) >= count:
                    break
        except Exception:
            continue
    return pts


def _eval_mp(expr: sp.Expr, subs_map: dict[sp.Symbol, float]) -> complex | None:
    try:
        val = expr.evalf(50, subs=subs_map)
        c = complex(val)
        if math.isfinite(c.real) and math.isfinite(c.imag):
            return c
    except Exception:
        return None
    return None


class MathVerificationEngine:
    """Domain-aware symbolic + high-precision numerical mathematical verifier."""

    def _result(
        self,
        status: VerificationEpistemicStatus,
        confidence: float,
        trace: list[str],
        *,
        domain: str = "R",
        counterexample: str | None = None,
        computed: str | None = None,
    ) -> VerificationResult:
        return VerificationResult(
            status=status,
            confidence=confidence,
            proof_trace=trace,
            domain_checked=domain,
            counterexample=counterexample,
            computed_value=computed,
        )

    @_timed
    def verify_equivalence(
        self,
        expr_a_raw: str,
        expr_b_raw: str,
        *,
        var_name: str = "x",
        domain: sp.Set | None = None,
        positive_assumptions: bool = False,
        tolerance: float = 1e-10,
    ) -> VerificationResult:
        pa = parse_math_expression(expr_a_raw)
        pb = parse_math_expression(expr_b_raw)
        if not pa.parse_ok or not pb.parse_ok:
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"Parse failure: A={pa.error}, B={pb.error}"],
            )
        a, b = pa.sympy_obj, pb.sympy_obj

        # Sets / Intervals / Matrices / Equations
        if isinstance(a, sp.MatrixBase) or isinstance(b, sp.MatrixBase):
            if type(a) is not type(b) and not (isinstance(a, sp.MatrixBase) and isinstance(b, sp.MatrixBase)):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Type mismatch: matrix vs scalar"])
            if a.shape != b.shape:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Shape mismatch: {a.shape} vs {b.shape}"])
            diff = sp.simplify(a - b)
            if diff.is_zero_matrix:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Matrix difference simplified to zero matrix"])
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Matrix diff non-zero: {diff}"])

        if isinstance(a, sp.Set) or isinstance(b, sp.Set):
            if isinstance(a, sp.Set) and isinstance(b, sp.Set):
                sym_eq = a.symmetric_difference(b)
                if sym_eq is sp.EmptySet:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Sets proved identical via symmetric difference"])
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Set mismatch: diff={sym_eq}"], counterexample=str(sym_eq))
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Type mismatch: set/interval vs scalar"])

        if isinstance(a, (Relational, sp.And)) or isinstance(b, (Relational, sp.And)):
            if isinstance(a, (Relational, sp.And)) and isinstance(b, (Relational, sp.And)):
                if a == b:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Symbolic relationals identical: {a}"])
                if isinstance(a, sp.Eq) and isinstance(b, sp.Eq):
                    try:
                        if sp.simplify((a.lhs - a.rhs) - (b.lhs - b.rhs)) == 0 or sp.simplify((a.lhs - a.rhs) + (b.lhs - b.rhs)) == 0:
                            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Equations proved algebraically equivalent"])
                    except Exception:
                        pass
                rel_syms = sorted(a.free_symbols | b.free_symbols, key=lambda s: s.name)
                target_var = rel_syms[0] if len(rel_syms) == 1 else sp.Symbol(var_name, real=True)
                dom = domain or sp.S.Reals
                try:
                    sa = a.as_set() if isinstance(a, sp.And) and len(rel_syms) == 1 else sp.solveset(a, target_var, domain=dom)
                    sb = b.as_set() if isinstance(b, sp.And) and len(rel_syms) == 1 else sp.solveset(b, target_var, domain=dom)
                    if isinstance(sa, sp.Set) and isinstance(sb, sp.Set) and not isinstance(sa, sp.ConditionSet) and not isinstance(sb, sp.ConditionSet):
                        if sa.symmetric_difference(sb) is sp.EmptySet:
                            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Relational solution sets equal: {sa}"])
                        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Relational sets differ: {sa} vs {sb}"])
                except Exception:
                    pass
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, ["Relational equivalence could not be proved symbolically"])
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Relational vs non-relational mismatch"])

        if isinstance(a, tuple) or isinstance(b, tuple):
            if not (isinstance(a, tuple) and isinstance(b, tuple)) or len(a) != len(b):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Tuple structure mismatch"])
            for i, (ca, cb) in enumerate(zip(a, b, strict=True)):
                if ca == cb:
                    continue
                if isinstance(ca, (Relational, sp.And)) or isinstance(cb, (Relational, sp.And)):
                    return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, [f"Relational tuple coordinate {i} differs"])
                if sp.simplify(ca - cb) != 0:
                    return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Tuple coordinate {i} differs: {ca} vs {cb}"])
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["All tuple coordinates symbolically equal"])

        if isinstance(a, (bool, sp.logic.boolalg.BooleanAtom)) or isinstance(b, (bool, sp.logic.boolalg.BooleanAtom)):
            if isinstance(a, (bool, sp.logic.boolalg.BooleanAtom)) and isinstance(b, (bool, sp.logic.boolalg.BooleanAtom)):
                return self._result(
                    VerificationEpistemicStatus.PROVED_CORRECT if bool(a) == bool(b) else VerificationEpistemicStatus.PROVED_INCORRECT,
                    1.0,
                    [f"Boolean propositions compared: {a} vs {b}"],
                )
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Boolean vs non-boolean mismatch"])

        check_domain = domain or (sp.Interval.open(0, sp.oo) if positive_assumptions else sp.S.Reals)

        # 1. Explicit domain comparison on univariate real expressions (fast & handles ImageSet safely)
        free_syms = sorted((a.free_symbols | b.free_symbols), key=lambda s: s.name)
        da: sp.Set | None = None
        if len(free_syms) == 1:
            sym = free_syms[0]
            da = _real_domain(a, sym, check_domain)
            db = _real_domain(b, sym, check_domain)
            if da is not None and db is not None and da != db:
                if not da.has(sp.ImageSet) and not db.has(sp.ImageSet):
                    probe_pts: list[Any] = [
                        sp.Integer(-3), sp.Integer(-2), sp.Integer(-1), sp.Integer(0),
                        sp.Integer(1), sp.Integer(2), sp.Integer(3),
                    ]
                    for expr_i in (a, b):
                        try:
                            _, den = sp.fraction(sp.together(expr_i))
                            if den != 1:
                                roots = sp.solve(den, sym)
                                if isinstance(roots, list):
                                    probe_pts.extend(roots[:6])
                        except Exception:
                            pass
                    for pt in probe_pts:
                        try:
                            if pt.is_real is False:
                                continue
                            ca = da.contains(pt)
                            cb = db.contains(pt)
                            if (ca is sp.true and cb is sp.false) or (ca is sp.false and cb is sp.true):
                                return self._result(
                                    VerificationEpistemicStatus.PROVED_INCORRECT,
                                    1.0,
                                    [f"Natural domain mismatch at {sym}={pt}: D(A)={da}, D(B)={db}"],
                                    domain=str(check_domain),
                                    counterexample=f"{sym}={pt}",
                                )
                        except Exception:
                            continue
                    try:
                        diff_dom = da.symmetric_difference(db)
                        if diff_dom is not sp.EmptySet and not isinstance(diff_dom, sp.Complement):
                            return self._result(
                                VerificationEpistemicStatus.PROVED_INCORRECT,
                                1.0,
                                [f"Natural domain mismatch: D(A)={da}, D(B)={db}"],
                                domain=str(check_domain),
                                counterexample=f"Domain difference: {diff_dom}",
                            )
                    except Exception:
                        pass
                else:
                    # Fast numeric & singularity check when ImageSet trig domains exist (avoids 5s Diophantine calls)
                    for pt in (-3.141592653589793 / 2.0, -1.0, 0.0, 1.0, 3.141592653589793 / 2.0):
                        fa = _eval_mp(a, {sym: pt})
                        fb = _eval_mp(b, {sym: pt})
                        a_real = fa is not None and abs(fa.imag) < 1e-9
                        b_real = fb is not None and abs(fb.imag) < 1e-9
                        if a_real != b_real:
                            return self._result(
                                VerificationEpistemicStatus.PROVED_INCORRECT,
                                1.0,
                                [f"Natural domain realness mismatch near {sym}={pt}"],
                                domain=str(check_domain),
                                counterexample=f"{sym}={pt}",
                            )

        # 2. Constant / numeric fast path
        if not free_syms:
            try:
                diff_expr = sp.simplify(a - b)
                if diff_expr == 0:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Constant difference simplified to 0"])
                va = complex(a.evalf(50))
                vb = complex(b.evalf(50))
                if abs(va - vb) > tolerance:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Constant values differ: {va} vs {vb}"],
                        counterexample=f"{va} != {vb}",
                    )
            except Exception as exc:
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, [f"Constant eval failed: {exc}"])

        # 3. High-precision numerical falsification before expensive symbolic proof
        if free_syms:
            dom_for_pts = da if (len(free_syms) == 1 and da is not None) else check_domain
            pts = _pick_sample_points(dom_for_pts or check_domain, count=16)
            valid_checks = 0
            for pt in pts:
                subs = {s: pt + 0.07 * idx for idx, s in enumerate(free_syms)}
                va = _eval_mp(a, subs)
                vb = _eval_mp(b, subs)
                if va is None or vb is None:
                    continue
                valid_checks += 1
                if abs(va - vb) > max(tolerance, 1e-12 * max(1.0, abs(va), abs(vb))):
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Numerical counterexample at {subs}: A={va}, B={vb}"],
                        domain=str(check_domain),
                        counterexample=f"{subs} -> A={va}, B={vb}",
                    )

        # 4. Symbolic zero-equivalence proof (fast expand / trigsimp before general simplify)
        try:
            diff = a - b
            if positive_assumptions:
                pos_map = {s: sp.Symbol(s.name, positive=True) for s in free_syms}
                diff = diff.subs(pos_map)
            if sp.expand(diff) == 0:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Symbolic expand(A - B) == 0"], domain=str(check_domain))
            if diff.has(sp.sin, sp.cos, sp.tan, sp.sec, sp.csc, sp.cot):
                if sp.trigsimp(diff) == 0:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Symbolic trigsimp(A - B) == 0"], domain=str(check_domain))
            simp = sp.simplify(diff)
            if simp == 0:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Symbolic simplify(A - B) == 0"], domain=str(check_domain))
        except Exception:
            pass

        # Symbolic check inconclusive: only emit NUMERICALLY_PLAUSIBLE_UNPROVED if numerical sampling actually succeeded
        if free_syms and valid_checks >= 8:
            return self._result(
                VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
                0.75,
                [f"Matched at {valid_checks} 50-digit interior sample points; symbolic proof did not close"],
                domain=str(check_domain),
            )
        return self._result(
            VerificationEpistemicStatus.UNVERIFIABLE,
            0.2,
            ["Insufficient valid sample points and symbolic simplification inconclusive"],
            domain=str(check_domain),
        )

    @_timed
    def verify_solution_set(
        self,
        equation_or_ineq_raw: str,
        candidate_set_raw: str,
        *,
        var_name: str = "x",
        domain_raw: str | None = None,
        complex_domain: bool = False,
    ) -> VerificationResult:
        pe = parse_math_expression(equation_or_ineq_raw, real_vars=not complex_domain)
        pc = parse_math_expression(candidate_set_raw, real_vars=not complex_domain)
        if not pe.parse_ok or not pc.parse_ok:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, [f"Parse error: {pe.error or pc.error}"])
        x = sp.Symbol(var_name) if complex_domain else sp.Symbol(var_name, real=True)
        eq_obj = pe.sympy_obj
        if complex_domain and isinstance(eq_obj, sp.Basic):
            for s in list(eq_obj.free_symbols):
                if s.name == var_name:
                    eq_obj = eq_obj.subs(s, x)
        dom = sp.S.Complexes if complex_domain else sp.S.Reals
        if domain_raw:
            pd = parse_math_expression(domain_raw)
            if pd.parse_ok and isinstance(pd.sympy_obj, sp.Set):
                dom = pd.sympy_obj

        try:
            expected = sp.solveset(eq_obj, x, domain=dom)
        except Exception as exc:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.1, [f"solveset failed: {exc}"])

        cand = pc.sympy_obj
        if not isinstance(cand, sp.Set):
            cand = sp.FiniteSet(cand) if not isinstance(cand, (list, tuple)) else sp.FiniteSet(*cand)

        if isinstance(expected, sp.ConditionSet):
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.3,
                [f"Equation yielded symbolic ConditionSet: {expected}"],
                domain=str(dom),
                computed=str(expected),
            )

        sym_diff = expected.symmetric_difference(cand)
        if sym_diff is sp.EmptySet:
            return self._result(
                VerificationEpistemicStatus.PROVED_CORRECT,
                1.0,
                [f"Solution set exact match: {expected}"],
                domain=str(dom),
                computed=str(expected),
            )
        return self._result(
            VerificationEpistemicStatus.PROVED_INCORRECT,
            1.0,
            [f"Solution set mismatch: expected {expected}, got {cand}"],
            domain=str(dom),
            counterexample=f"Expected={expected}, Got={cand}",
            computed=str(expected),
        )

    @_timed
    def verify_linear_system(
        self,
        equations_raw: list[str],
        variables: list[str],
        candidate_raw: list[str] | str,
    ) -> VerificationResult:
        syms = [sp.Symbol(v, real=True) for v in variables]
        eqs = []
        for raw in equations_raw:
            p = parse_math_expression(raw)
            if not p.parse_ok:
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, [f"Parse error: {p.error}"])
            eqs.append(p.sympy_obj)
        try:
            sol = sp.solve(eqs, syms, dict=True)
        except Exception as exc:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.1, [f"System solve error: {exc}"])

        if isinstance(candidate_raw, str) and candidate_raw.strip().lower() in ("no solution", "none", "inconsistent", r"\emptyset"):
            if not sol:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["System confirmed inconsistent (no solution)"])
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"System actually has solution {sol}"], counterexample=str(sol))

        if not sol:
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["System has no solution"])
        if isinstance(candidate_raw, list) and len(candidate_raw) == len(syms):
            cand_vals = [parse_math_expression(c).sympy_obj for c in candidate_raw]
            for sdict in sol:
                if all(sp.simplify(sdict.get(sym, sym) - cv) == 0 for sym, cv in zip(syms, cand_vals, strict=True)):
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"System solution verified: {sdict}"])
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Expected {sol}, got {cand_vals}"], computed=str(sol))
        return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, ["Unsupported candidate format"])

    @_timed
    def verify_derivative(self, func_raw: str, candidate_deriv_raw: str, *, var_name: str = "x", order: int = 1) -> VerificationResult:
        pf = parse_math_expression(func_raw)
        if not pf.parse_ok:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, [f"Function parse error: {pf.error}"])
        x = sp.Symbol(var_name, real=True)
        expected = sp.diff(pf.sympy_obj, x, order)
        res = self.verify_equivalence(str(expected), candidate_deriv_raw, var_name=var_name)
        res.computed_value = sp.latex(expected)
        res.proof_trace.insert(0, f"Computed exact d^{order}/d{var_name}^{order} = {expected}")
        return res

    @_timed
    def verify_antiderivative(
        self,
        integrand_raw: str,
        candidate_raw: str,
        *,
        var_name: str = "x",
        domain_raw: str | None = None,
        positive_assumptions: bool = False,
    ) -> VerificationResult:
        pf = parse_math_expression(integrand_raw)
        pc = parse_math_expression(candidate_raw)
        if not pf.parse_ok or not pc.parse_ok:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Parse error in integrand or candidate"])
        x = sp.Symbol(var_name, real=True)
        # Strip "+ c" / "+ C" integration constant if present
        cand_expr = pc.sympy_obj
        for cname in ("c", "C"):
            csym = sp.Symbol(cname)
            if csym in cand_expr.free_symbols:
                cand_expr = cand_expr.subs(csym, 0)
        target_dom = sp.Interval.open(0, sp.oo) if positive_assumptions else sp.S.Reals
        if domain_raw:
            pd = parse_math_expression(domain_raw)
            if pd.parse_ok and isinstance(pd.sympy_obj, sp.Set):
                target_dom = pd.sympy_obj

        # Domain coverage check: F(x) must be defined wherever integrand f(x) is defined on target_dom
        int_dom = _real_domain(pf.sympy_obj, x, target_dom)
        cand_dom = _real_domain(cand_expr, x, target_dom)
        if int_dom is not None and cand_dom is not None:
            for pt in (sp.Integer(-3), sp.Integer(-2), sp.Integer(-1), sp.Rational(1, 2), sp.Integer(2), sp.Integer(3)):
                try:
                    if int_dom.contains(pt) is sp.true and cand_dom.contains(pt) is sp.false:
                        return self._result(
                            VerificationEpistemicStatus.PROVED_INCORRECT,
                            1.0,
                            [f"Antiderivative domain {cand_dom} misses integrand point {var_name}={pt} in {int_dom}"],
                            domain=str(target_dom),
                            counterexample=f"{var_name}={pt}",
                        )
                except Exception:
                    continue
            if not int_dom.has(sp.ImageSet) and not cand_dom.has(sp.ImageSet):
                try:
                    missing = sp.Complement(int_dom, cand_dom)
                    if isinstance(missing, sp.Interval) or (isinstance(missing, sp.Union) and missing is not sp.EmptySet):
                        return self._result(
                            VerificationEpistemicStatus.PROVED_INCORRECT,
                            1.0,
                            [f"Antiderivative domain {cand_dom} excludes sub-interval {missing} of integrand domain {int_dom}"],
                            domain=str(target_dom),
                            counterexample=str(missing),
                        )
                except Exception:
                    pass

        deriv = sp.diff(cand_expr, x)
        if deriv.has(sp.sign, sp.Abs):
            diff_expr = sp.simplify(deriv - pf.sympy_obj)
            if diff_expr == 0:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Symbolic F'(x) == f(x) on {target_dom}"], domain=str(target_dom))
            if isinstance(diff_expr, sp.Piecewise):
                bad_branch = False
                for br_expr, br_cond in diff_expr.args:
                    if br_expr == 0:
                        continue
                    # Singularities outside int_dom (e.g. Eq(x, 0) for 1/x) do not invalidate antiderivative
                    if isinstance(br_cond, sp.Eq) and br_cond.lhs == x and int_dom is not None and int_dom.contains(br_cond.rhs) is sp.false:
                        continue
                    bad_branch = True
                    break
                if not bad_branch:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_CORRECT,
                        1.0,
                        [f"Symbolic Piecewise F'(x) == f(x) everywhere on domain {int_dom or target_dom}"],
                        domain=str(int_dom or target_dom),
                    )
        res = self.verify_equivalence(
            str(deriv),
            str(pf.sympy_obj),
            var_name=var_name,
            domain=target_dom,
            positive_assumptions=positive_assumptions,
        )
        res.proof_trace.insert(0, f"Differentiated candidate F'(x) = {deriv} on {target_dom}")
        return res

    @_timed
    def verify_definite_integral(self, integrand_raw: str, lower_raw: str, upper_raw: str, candidate_raw: str, *, var_name: str = "x") -> VerificationResult:
        pf = parse_math_expression(integrand_raw)
        plo = parse_math_expression(lower_raw)
        phi = parse_math_expression(upper_raw)
        if not (pf.parse_ok and plo.parse_ok and phi.parse_ok):
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Parse error in definite integral inputs"])
        x = sp.Symbol(var_name, real=True)
        try:
            exact = sp.integrate(pf.sympy_obj, (x, plo.sympy_obj, phi.sympy_obj))
            if exact.has(sp.Integral):
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, ["Symbolic integration returned unevaluated Integral"])
            res = self.verify_equivalence(str(exact), candidate_raw, var_name=var_name)
            res.computed_value = sp.latex(exact)
            return res
        except Exception as exc:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.1, [f"Integral error: {exc}"])

    @_timed
    def verify_stationary_points(
        self,
        func_raw: str,
        expected_x_coords_raw: list[str],
        *,
        var_name: str = "x",
        domain_raw: str | None = None,
    ) -> VerificationResult:
        pf = parse_math_expression(func_raw)
        if not pf.parse_ok:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, [f"Parse error: {pf.error}"])
        x = sp.Symbol(var_name, real=True)
        dom = sp.S.Reals
        if domain_raw:
            pd = parse_math_expression(domain_raw)
            if pd.parse_ok and isinstance(pd.sympy_obj, sp.Set):
                dom = pd.sympy_obj
        df = sp.diff(pf.sympy_obj, x)
        exact_set = sp.solveset(sp.Eq(df, 0), x, domain=dom)
        cand_vals = [parse_math_expression(c).sympy_obj for c in expected_x_coords_raw]
        cand_set = sp.FiniteSet(*cand_vals)
        if isinstance(exact_set, sp.ConditionSet):
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.3, [f"Unevaluated ConditionSet: {exact_set}"])
        if exact_set.symmetric_difference(cand_set) is sp.EmptySet:
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Stationary x-values verified: {exact_set}"], computed=str(exact_set))
        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Expected {exact_set}, got {cand_set}"], counterexample=str(exact_set))

    @_timed
    def verify_domain_range(
        self,
        func_raw: str,
        *,
        expected_domain_raw: str | None = None,
        expected_range_raw: str | None = None,
        given_domain_raw: str | None = None,
        var_name: str = "x",
    ) -> VerificationResult:
        pf = parse_math_expression(func_raw)
        if not pf.parse_ok:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, [f"Parse error: {pf.error}"])
        x = sp.Symbol(var_name, real=True)
        base_dom = sp.S.Reals
        if given_domain_raw:
            pg = parse_math_expression(given_domain_raw)
            if pg.parse_ok and isinstance(pg.sympy_obj, sp.Set):
                base_dom = pg.sympy_obj
        nat_dom = _real_domain(pf.sympy_obj, x, base_dom)
        if nat_dom is None:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, ["Failed to determine continuous domain"])

        if expected_domain_raw is not None:
            ped = parse_math_expression(expected_domain_raw)
            if not ped.parse_ok or not isinstance(ped.sympy_obj, sp.Set):
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.1, ["Failed to parse expected domain"])
            if nat_dom.symmetric_difference(ped.sympy_obj) is not sp.EmptySet:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Domain mismatch: exact={nat_dom}, got={ped.sympy_obj}"], computed=str(nat_dom))

        if expected_range_raw is not None:
            per = parse_math_expression(expected_range_raw)
            if not per.parse_ok or not isinstance(per.sympy_obj, sp.Set):
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.1, ["Failed to parse expected range"])
            try:
                rng = function_range(pf.sympy_obj, x, nat_dom)
            except Exception as exc:
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, [f"Range computation failed: {exc}"])
            if rng.symmetric_difference(per.sympy_obj) is not sp.EmptySet:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Range mismatch: exact={rng}, got={per.sympy_obj}"], computed=str(rng))

        return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Domain={nat_dom} verified"], computed=str(nat_dom))

    @_timed
    def verify_binomial_probability(
        self,
        n: int,
        p: float,
        k_min: int,
        k_max: int,
        candidate_prob: float,
        *,
        tolerance: float = 1e-4,
    ) -> VerificationResult:
        if n <= 0 or not (0.0 <= p <= 1.0) or k_min < 0 or k_max > n or k_min > k_max:
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Invalid Binomial(n,p) parameters"])
        exact = sum(math.comb(n, k) * (p ** k) * ((1.0 - p) ** (n - k)) for k in range(k_min, k_max + 1))
        if abs(exact - candidate_prob) <= tolerance:
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Bi({n},{p}) Pr({k_min}<=X<={k_max})={exact:.6f}"], computed=f"{exact:.6f}")
        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Expected {exact:.6f}, got {candidate_prob}"], counterexample=f"{exact:.6f}", computed=f"{exact:.6f}")

    @_timed
    def verify_discrete_pmf(self, probs: list[float], *, tolerance: float = 1e-6) -> VerificationResult:
        if not probs or any(p < -tolerance or p > 1.0 + tolerance for p in probs):
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["PMF probabilities out of [0, 1]"])
        total = sum(probs)
        if abs(total - 1.0) <= tolerance:
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Valid discrete PMF: sum={total:.6f}"])
        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"PMF sum={total:.6f} != 1"], counterexample=f"sum={total}")

    @_timed
    def verify_continuous_pdf(self, pdf_raw: str, lower_raw: str, upper_raw: str, *, var_name: str = "x") -> VerificationResult:
        pf = parse_math_expression(pdf_raw)
        plo = parse_math_expression(lower_raw)
        phi = parse_math_expression(upper_raw)
        if not (pf.parse_ok and plo.parse_ok and phi.parse_ok):
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Parse error in PDF inputs"])
        x = sp.Symbol(var_name, real=True)
        try:
            lo_f = float(plo.sympy_obj.evalf())
            hi_f = float(phi.sympy_obj.evalf())
            if hi_f <= lo_f:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["PDF support upper <= lower"])

            # 1. Dense interior falsification check
            for i in range(1, 64):
                pt = lo_f + (hi_f - lo_f) * i / 64.0
                v = float(pf.sympy_obj.subs(x, pt).evalf())
                if v < -1e-12:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"PDF negative at x={pt}: {v}"],
                        domain=f"[{lower_raw}, {upper_raw}]",
                        counterexample=f"f({pt})={v}",
                    )

            # 2. Exact symbolic normalization integral == 1
            area = sp.simplify(sp.integrate(pf.sympy_obj, (x, plo.sympy_obj, phi.sympy_obj)))
            if sp.simplify(area - 1) != 0:
                return self._result(
                    VerificationEpistemicStatus.PROVED_INCORRECT,
                    1.0,
                    [f"PDF integral={area} != 1"],
                    domain=f"[{lower_raw}, {upper_raw}]",
                    counterexample=f"integral={area}",
                    computed=str(area),
                )

            # 3. Symbolic non-negativity proof via solveset (NEVER promote sampling alone to PROVED_CORRECT)
            support = sp.Interval(plo.sympy_obj, phi.sympy_obj)
            try:
                neg_set = sp.solveset(sp.Lt(pf.sympy_obj, 0), x, domain=support)
            except Exception:
                neg_set = None

            if neg_set is sp.EmptySet:
                return self._result(
                    VerificationEpistemicStatus.PROVED_CORRECT,
                    1.0,
                    ["Symbolic solveset confirmed f(x) >= 0 across support and integral == 1"],
                    domain=str(support),
                    computed="1",
                )
            if neg_set is not None and not isinstance(neg_set, sp.ConditionSet):
                return self._result(
                    VerificationEpistemicStatus.PROVED_INCORRECT,
                    1.0,
                    [f"Symbolic solveset found f(x) < 0 on {neg_set}"],
                    domain=str(support),
                    counterexample=str(neg_set),
                    computed="1",
                )
            return self._result(
                VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
                0.75,
                ["PDF integral == 1 proved and 63 interior samples >= 0, but symbolic non-negativity yielded ConditionSet"],
                domain=str(support),
                computed="1",
            )
        except Exception as exc:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, [f"PDF check failed: {exc}"])

    @_timed
    def verify_normal_probability(self, mean: float, sd: float, lower: float | None, upper: float | None, candidate_prob: float, *, tolerance: float = 1e-4) -> VerificationResult:
        if sd <= 0:
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Normal SD must be positive"])
        def cdf(z: float) -> float:
            return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
        hi = 1.0 if upper is None else cdf((upper - mean) / sd)
        lo = 0.0 if lower is None else cdf((lower - mean) / sd)
        exact = hi - lo
        if abs(exact - candidate_prob) <= tolerance:
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"N({mean},{sd}^2) prob={exact:.6f}"], computed=f"{exact:.6f}")
        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Expected {exact:.6f}, got {candidate_prob}"], computed=f"{exact:.6f}")

    @_timed
    def verify_piecewise_continuity(self, pw_raw: str, knot_raw: str, *, var_name: str = "x", check_differentiable: bool = False) -> VerificationResult:
        ppw = parse_math_expression(pw_raw)
        pk = parse_math_expression(knot_raw)
        if not ppw.parse_ok or not pk.parse_ok or not isinstance(ppw.sympy_obj, sp.Piecewise):
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Expected valid Piecewise LaTeX cases"])
        x = sp.Symbol(var_name, real=True)
        k = pk.sympy_obj
        pw = ppw.sympy_obj
        try:
            # Evaluate left & right active branches directly to avoid SymPy limit(Piecewise) bugs
            eps = sp.Rational(1, 100000)
            left_expr = next((e for e, c in pw.args if c is True or c.subs(x, k - eps) is sp.true), None)
            right_expr = next((e for e, c in pw.args if c is True or c.subs(x, k + eps) is sp.true), None)
            if left_expr is None or right_expr is None:
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, [f"Could not isolate branches around {k}"])
            lim_l = sp.limit(left_expr, x, k, dir="-")
            lim_r = sp.limit(right_expr, x, k, dir="+")
            val = pw.subs(x, k)
            if sp.simplify(lim_l - lim_r) != 0 or sp.simplify(lim_l - val) != 0:
                return self._result(
                    VerificationEpistemicStatus.PROVED_INCORRECT,
                    1.0,
                    [f"Discontinuous at {k}: L={lim_l}, R={lim_r}, f(k)={val}"],
                    counterexample=f"x={k}",
                )
            if check_differentiable:
                dl = sp.limit(sp.diff(left_expr, x), x, k, dir="-")
                dr = sp.limit(sp.diff(right_expr, x), x, k, dir="+")
                if sp.simplify(dl - dr) != 0:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Continuous but non-differentiable at {k}: f'(- )={dl}, f'(+)={dr}"],
                        counterexample=f"x={k}",
                    )
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Piecewise {'differentiability' if check_differentiable else 'continuity'} verified at {k}"])
        except Exception as exc:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, [f"Piecewise check failed: {exc}"])

    @_timed
    def verify_transition_steady_state(self, matrix_raw: str, steady_vec_raw: str) -> VerificationResult:
        pm = parse_math_expression(matrix_raw)
        pv = parse_math_expression(steady_vec_raw)
        if not pm.parse_ok or not pv.parse_ok:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Matrix/vector parse error"])
        T, S = pm.sympy_obj, pv.sympy_obj
        if not (isinstance(T, sp.MatrixBase) and isinstance(S, sp.MatrixBase)):
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Expected Matrix inputs"])
        if T.rows != T.cols or T.cols != S.rows or S.cols != 1:
            return self._result(
                VerificationEpistemicStatus.PROVED_INCORRECT,
                1.0,
                [f"Dimension mismatch: T is {T.rows}x{T.cols}, S is {S.rows}x{S.cols}"],
            )

        def _rationalize(val: Any) -> Any:
            try:
                return sp.nsimplify(val, rational=True)
            except Exception:
                return val

        T_rat = T.applyfunc(_rationalize)
        S_rat = S.applyfunc(_rationalize)

        # Verify column stochasticity when entries are concrete numbers
        for col in range(T_rat.cols):
            col_entries = [T_rat[r, col] for r in range(T_rat.rows)]
            if all(getattr(v, "is_number", False) for v in col_entries):
                for v in col_entries:
                    if float(sp.N(v)) < -1e-9:
                        return self._result(
                            VerificationEpistemicStatus.PROVED_INCORRECT,
                            1.0,
                            [f"Negative transition probability {v} in column {col}"],
                        )
                col_sum = sp.simplify(sum(col_entries) - 1)
                if col_sum != 0 and abs(float(sp.N(col_sum))) > 1e-9:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Column {col} of transition matrix sums to {sum(col_entries)} != 1"],
                    )

        sum_diff = sp.simplify(sum(S_rat) - 1)
        if sum_diff != 0 and (not getattr(sum_diff, "is_number", False) or abs(float(sp.N(sum_diff))) > 1e-9):
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"State vector sum={sum(S_rat)} != 1"])

        diff = sp.simplify(T_rat * S_rat - S_rat)
        if diff.is_zero_matrix:
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["T * S == S and sum(S) == 1 verified"])
        if all(getattr(v, "is_number", False) for v in diff):
            max_err = max(abs(complex(sp.N(v))) for v in diff)
            if max_err <= 1e-12:
                return self._result(
                    VerificationEpistemicStatus.PROVED_CORRECT,
                    0.99,
                    [f"T * S == S verified within 1e-12 (max_err={max_err:.2e}) and sum(S) == 1"],
                )
        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"T * S != S (diff={diff})"])

    @_timed
    def verify_recurrence_term(self, u0: float, r: float, d: float, n: int, candidate_un: float, *, tolerance: float = 1e-4) -> VerificationResult:
        """Verify first-order linear recurrence u_{k+1} = r * u_k + d at step n."""
        if n < 0 or n > 10000:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Step n out of bounds"])
        u = float(u0)
        for _ in range(n):
            u = r * u + d
        if abs(u - candidate_un) <= tolerance * max(1.0, abs(u)):
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"u_{n} = {u:.6f}"], computed=f"{u:.6f}")
        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Expected u_{n}={u:.6f}, got {candidate_un}"], computed=f"{u:.6f}")

    @_timed
    def verify_figure_consistency(self, fig: FigureSpec, answer_texts: list[str] | None = None) -> VerificationResult:
        x = sp.Symbol("x", real=True)
        problems: list[str] = []
        ans_joined = " ".join(answer_texts or []).replace(" ", "")

        # Anti-leakage check
        for pt in fig.points:
            coord = f"({pt.x:g},{pt.y:g})"
            if coord in ans_joined or (pt.label and pt.label.replace(" ", "") in ans_joined and "(" in pt.label):
                problems.append(f"Figure point {coord} leaks an expected answer")

        for curve in fig.functions:
            p = parse_math_expression(curve.expr)
            if not p.parse_ok or p.sympy_obj is None:
                problems.append(f"Unparseable curve expr: {curve.expr}")
                continue
            lo = max(curve.from_x if curve.from_x is not None else fig.x_min, fig.x_min)
            hi = min(curve.to_x if curve.to_x is not None else fig.x_max, fig.x_max)
            if hi <= lo:
                problems.append(f"Invalid curve domain [{lo}, {hi}]")
                continue
            visible = 0
            for i in range(41):
                xv = lo + (hi - lo) * i / 40.0
                val = _eval_mp(p.sympy_obj, {x: xv})
                if val is not None and abs(val.imag) < 1e-9 and fig.y_min <= val.real <= fig.y_max:
                    visible += 1
            if visible == 0:
                problems.append(f"Curve {curve.expr} has 0 visible points inside viewport")

            # Verify declared vertical asymptotes match actual poles/undefined points
            for vx in fig.vertical:
                if lo <= vx <= hi:
                    try:
                        lim = sp.limit(p.sympy_obj, x, sp.Float(vx))
                        if lim.is_finite is True:
                            problems.append(f"Declared vertical asymptote x={vx} has finite limit {lim} for {curve.expr}")
                    except Exception:
                        pass

        if problems:
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, problems, counterexample=problems[0])
        return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Figure bounds, curves, asymptotes, and anti-leak checks passed"])

    @_timed
    def verify_question_package(self, q: CanonicalQuestion) -> VerificationResult:
        """Holistic structural + mathematical validation of a CanonicalQuestion."""
        traces: list[str] = []
        if q.marks <= 0:
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Question marks must be > 0"])

        if q.question_type == QuestionType.MULTIPLE_CHOICE:
            if len(q.options) < 4:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["MC question has < 4 options"])
            # Check pairwise distinctness of options
            for i in range(len(q.options)):
                for j in range(i + 1, len(q.options)):
                    if q.options[i].strip() == q.options[j].strip():
                        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Duplicate MC options at {i} and {j}"])
                    eq_res = self.verify_equivalence(q.options[i], q.options[j])
                    if eq_res.status == VerificationEpistemicStatus.PROVED_CORRECT:
                        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Mathematically equivalent MC options {i} and {j}"])
            traces.append(f"MC options ({len(q.options)}) verified pairwise distinct")
        else:
            if q.parts:
                psum = sum(p.marks for p in q.parts)
                if psum != q.marks:
                    return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Sub-part marks sum {psum} != {q.marks}"])
                traces.append(f"Sub-part marks sum verified ({psum} == {q.marks})")

        if q.figure is not None:
            fig_res = self.verify_figure_consistency(q.figure, [a.value_latex for a in q.answers])
            if fig_res.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                return fig_res
            traces.extend(fig_res.proof_trace)

        if not q.answers:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.3, traces + ["No structured answers attached to verify"])

        return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 0.95, traces + ["Question structure & package checks passed"])

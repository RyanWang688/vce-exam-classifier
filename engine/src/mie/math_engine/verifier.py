"""Symbolic & numerical mathematical verification engine with 4-valued epistemic output."""

from __future__ import annotations

import math
import re
import time
from enum import StrEnum
from itertools import product
from typing import TYPE_CHECKING, Any

import mpmath
import sympy as sp
from pydantic import Field
from sympy.calculus.util import continuous_domain, function_range
from sympy.core.function import AppliedUndef
from sympy.core.relational import Relational

from mie.data.schemas import (
    CanonicalQuestion,
    FigureSpec,
    QuestionType,
    StrictModel,
    VerificationEpistemicStatus,
)
from mie.math_engine.latex_parser import (
    UnsafeMathInputError,
    _parse_condition,
    _parse_number_set,
    _parse_scalar,
    _piecewise_source,
    parse_math_expression,
)

if TYPE_CHECKING:
    from mie.math_semantic.ir import CanonicalMathIR, MathConstraint

mpmath.mp.dps = 50


class ProofEquivalenceMode(StrEnum):
    """Explicit equivalence relation proved or refuted by MathVerificationEngine."""

    EXPRESSION_EQUIVALENCE = "expression_equivalence"
    FUNCTION_EQUIVALENCE = "function_equivalence"
    SOLUTION_SET_EQUIVALENCE = "solution_set_equivalence"
    CONDITIONAL_EQUIVALENCE = "conditional_equivalence"


class VerificationFailureReason(StrEnum):
    """Granular reason taxonomy when symbolic proof cannot conclude or abstains."""

    NONE = "none"
    UNPARSED_INPUT = "unparsed_input"
    INCOMPLETE_MATH_IR = "incomplete_math_ir"
    NON_EVALUATABLE_OBJECT = "non_evaluatable_object"
    UNKNOWN_DOMAIN_OR_CONDITIONS = "unknown_domain_or_conditions"
    UNINTERPRETED_SYMBOL_ABSTENTION = "uninterpreted_symbol_abstention"
    SYMBOLIC_DECIDABILITY_LIMIT = "symbolic_decidability_limit"
    TIMEOUT = "timeout"
    SANDBOX_BLOCKED = "sandbox_blocked"

_SAMPLE_OFFSETS = [
    -7.31, -4.19, -2.718, -1.618, -1.13, -0.77, -0.43, -0.17,
    0.13, 0.37, 0.618, 0.89, 1.27, 1.732, 2.35, 3.1415, 4.67, 6.29,
]


class VerificationResult(StrictModel):
    status: VerificationEpistemicStatus
    confidence: float = Field(..., ge=0.0, le=1.0)
    equivalence_mode: ProofEquivalenceMode = ProofEquivalenceMode.EXPRESSION_EQUIVALENCE
    proof_trace: list[str] = Field(default_factory=list)
    domain_checked: str = "unspecified"
    constraints_checked: list[str] = Field(default_factory=list)
    failure_reason: VerificationFailureReason = VerificationFailureReason.NONE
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


def _unify_symbol_by_name(obj: Any, target_var: sp.Symbol) -> Any:
    """Replace any free Symbol sharing `target_var.name` with `target_var` so SymPy set/domain ops align."""
    if not isinstance(obj, sp.Basic):
        return obj
    repl = {s: target_var for s in obj.free_symbols if s.name == target_var.name and s != target_var}
    return obj.xreplace(repl) if repl else obj


class MathVerificationEngine:
    """Domain-aware symbolic + high-precision numerical mathematical verifier."""

    def _result(
        self,
        status: VerificationEpistemicStatus,
        confidence: float,
        trace: list[str],
        *,
        equivalence_mode: ProofEquivalenceMode = ProofEquivalenceMode.EXPRESSION_EQUIVALENCE,
        domain: str = "R",
        constraints_checked: list[str] | None = None,
        failure_reason: VerificationFailureReason | None = None,
        counterexample: str | None = None,
        computed: str | None = None,
    ) -> VerificationResult:
        if failure_reason is None:
            failure_reason = (
                VerificationFailureReason.NONE
                if status in (VerificationEpistemicStatus.PROVED_CORRECT, VerificationEpistemicStatus.PROVED_INCORRECT)
                else VerificationFailureReason.SYMBOLIC_DECIDABILITY_LIMIT
            )
        return VerificationResult(
            status=status,
            confidence=confidence,
            equivalence_mode=equivalence_mode,
            proof_trace=trace,
            domain_checked=domain,
            constraints_checked=list(constraints_checked or []),
            failure_reason=failure_reason,
            counterexample=counterexample,
            computed_value=computed,
        )

    @staticmethod
    def _resolve_symbol(a: Any, b: Any, name: str, complex_mode: bool) -> sp.Symbol:
        """Reuse the actual free Symbol object (never `real=False`, which SymPy reads as 'non-real')."""
        for obj in (a, b):
            items = obj if isinstance(obj, tuple) else (obj,)
            for it in items:
                if isinstance(it, sp.Basic):
                    for s in it.free_symbols:
                        if s.name == name and isinstance(s, sp.Symbol):
                            return s
        return sp.Symbol(name) if complex_mode else sp.Symbol(name, real=True)

    @staticmethod
    def _infer_equivalence_mode(
        ir_a: CanonicalMathIR,
        ir_b: CanonicalMathIR,
        *,
        domain: sp.Set | None = None,
        positive_assumptions: bool = False,
    ) -> ProofEquivalenceMode:
        fn_kinds = {"function_signature_and_rule", "piecewise_function"}
        fn_vtypes = {"function_signature", "function_rule", "mapping_transform"}
        if (
            ir_a.kind.value in fn_kinds
            or ir_b.kind.value in fn_kinds
            or ir_a.value_type.value in fn_vtypes
            or ir_b.value_type.value in fn_vtypes
            or bool(ir_a.metadata.get("codomain_str"))
            or bool(ir_b.metadata.get("codomain_str"))
        ):
            return ProofEquivalenceMode.FUNCTION_EQUIVALENCE

        sol_kinds = {"equation_or_system", "inequality", "chained_comparison", "differential_equation"}
        sol_vtypes = {"equation", "equation_system", "inequality", "set", "interval", "logical_proposition"}
        if (
            ir_a.kind.value in sol_kinds
            or ir_b.kind.value in sol_kinds
            or ir_a.value_type.value in sol_vtypes
            or ir_b.value_type.value in sol_vtypes
        ):
            return ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE

        explicit_cond_kinds = {"explicit_domain", "side_condition", "number_set_membership"}
        if (
            domain is not None
            or positive_assumptions
            or any(c.kind.value in explicit_cond_kinds for c in (*ir_a.constraints, *ir_b.constraints))
        ):
            return ProofEquivalenceMode.CONDITIONAL_EQUIVALENCE

        return ProofEquivalenceMode.EXPRESSION_EQUIVALENCE

    @classmethod
    def _parse_domain_spec(cls, domain_str: str) -> sp.Set | None:
        if not domain_str or not domain_str.strip():
            return None
        ds = domain_str.strip()
        if re.search(r"\\mathbb\s*\{\s*C\s*\}|\\in\s*C\b", ds):
            return sp.S.Complexes
        # Handle semicolon-joined compound domain specs (e.g. `[0, \infty); x \ne 2`)
        if ";" in ds:
            sub_sets = [cls._parse_domain_spec(part) for part in ds.split(";") if part.strip()]
            if sub_sets and all(isinstance(s_i, sp.Set) for s_i in sub_sets):
                acc: sp.Set = sub_sets[0]  # type: ignore[assignment]
                for s_i in sub_sets[1:]:
                    acc = sp.Intersection(acc, s_i)  # type: ignore[arg-type]
                return acc
        d_s = _parse_number_set(ds)
        if d_s is not None:
            return d_s
        pm_iv = parse_math_expression(ds, real_vars=True)
        if pm_iv.parse_ok and isinstance(pm_iv.sympy_obj, sp.Set) and not isinstance(pm_iv.sympy_obj, sp.ConditionSet):
            return pm_iv.sympy_obj
        try:
            cond = _parse_condition(ds)
            if isinstance(cond, sp.Contains) and isinstance(cond.args[1], sp.Set):
                return cond.args[1]
            if cond is True or cond is sp.S.true:
                return sp.S.Reals
            if isinstance(cond, sp.Basic):
                syms = sorted(cond.free_symbols, key=lambda s: s.name)
                t_sym = sp.Symbol(syms[0].name, real=True) if syms else sp.Symbol("x", real=True)
                sol_s = cls._to_solution_set(cond, t_sym, sp.S.Reals)
                if isinstance(sol_s, sp.Set) and not isinstance(sol_s, sp.ConditionSet):
                    return sol_s
        except Exception:
            pass
        return None

    @classmethod
    def _to_solution_set(cls, obj: Any, target_var: sp.Symbol, dom: sp.Set) -> sp.Set | None:
        eff_dom = sp.S.Reals if dom is sp.S.UniversalSet else dom
        if obj is True or obj is sp.S.true:
            return eff_dom
        if obj is False or obj is sp.S.false:
            return sp.EmptySet
        if isinstance(obj, tuple) and obj and all(
            isinstance(it, (Relational, sp.And, sp.Or, sp.Contains, sp.Set, sp.ConditionSet)) for it in obj
        ):
            parts_sol: list[sp.Set] = []
            for it in obj:
                ps = cls._to_solution_set(it, target_var, eff_dom)
                if not isinstance(ps, sp.Set) or isinstance(ps, sp.ConditionSet):
                    return None
                parts_sol.append(ps)
            return sp.Intersection(*parts_sol) if parts_sol else eff_dom

        obj = _unify_symbol_by_name(obj, target_var)
        if isinstance(obj, sp.ConditionSet):
            try:
                base = sp.Intersection(obj.base_set, eff_dom)
                cond_u = _unify_symbol_by_name(obj.condition.subs(obj.sym, target_var), target_var)
                if isinstance(cond_u, sp.Ne):
                    eq_s = sp.solveset(sp.Eq(cond_u.lhs, cond_u.rhs), target_var, domain=base)
                    return sp.Complement(base, eq_s)
                if isinstance(cond_u, (Relational, sp.And, sp.Or)):
                    if isinstance(cond_u, (sp.And, sp.Or)):
                        return sp.Intersection(base, cond_u.as_set())
                    return sp.solveset(cond_u, target_var, domain=base)
                return obj.as_set()
            except Exception:
                return obj
        if isinstance(obj, sp.Set):
            return sp.S.Reals if obj is sp.S.UniversalSet else sp.Intersection(eff_dom, obj) if eff_dom != sp.S.Reals and eff_dom != sp.S.Complexes else obj
        if isinstance(obj, sp.Contains) and isinstance(obj.args[1], sp.Set):
            return obj.args[1] if eff_dom in (sp.S.Reals, sp.S.Complexes) else sp.Intersection(eff_dom, obj.args[1])
        if isinstance(obj, (Relational, sp.And, sp.Or)):
            try:
                syms = sorted(obj.free_symbols, key=lambda s: s.name)
                if len(syms) > 1:
                    return None
                v = syms[0] if len(syms) == 1 else target_var
                if isinstance(obj, sp.Ne):
                    eq_sol = sp.solveset(sp.Eq(obj.lhs, obj.rhs), v, domain=eff_dom)
                    if eq_sol.has(sp.ConditionSet):
                        return None
                    return sp.Complement(eff_dom, eq_sol)
                if isinstance(obj, (sp.And, sp.Or)):
                    sub_sets = [cls._to_solution_set(arg, v, eff_dom) for arg in obj.args]
                    if all(isinstance(ss, sp.Set) and not isinstance(ss, sp.ConditionSet) for ss in sub_sets):
                        return sp.Intersection(*sub_sets) if isinstance(obj, sp.And) else sp.Union(*sub_sets)  # type: ignore[arg-type]
                    return sp.Intersection(eff_dom, obj.as_set())
                sol = sp.solveset(obj, v, domain=eff_dom)
                # A finite output of solve() does not establish completeness.
                if sol.has(sp.ConditionSet):
                    return None
                if isinstance(obj, sp.Eq) and isinstance(sol, sp.FiniteSet):
                    verified_roots = []
                    for root in sol:
                        member = eff_dom.contains(root)
                        residual = sp.simplify((obj.lhs - obj.rhs).subs(v, root))
                        if member is sp.false or residual.is_zero is False:
                            continue
                        if member is not sp.true or residual.is_zero is not True:
                            return None
                        verified_roots.append(root)
                    return sp.FiniteSet(*verified_roots)
                return sol
            except Exception:
                return None
        return None

    @classmethod
    def _effective_domain_from_constraints(
        cls,
        constraints: list[MathConstraint],
        sym: sp.Symbol,
        base_dom: sp.Set,
        *,
        include_explicit: bool = True,
    ) -> sp.Set | None:
        """Compute exact univariate effective domain from `CanonicalMathIR.constraints` provenance."""
        cur: sp.Set = sp.S.Reals if base_dom is sp.S.UniversalSet else base_dom
        if not constraints:
            return cur
        op_kinds = {
            "denominator_nonzero",
            "removable_singularity",
            "log_positive",
            "log_base_valid",
            "even_root_nonnegative",
            "inverse_trig_bounds",
            "trig_pole_exclusion",
        }
        exp_kinds = {"explicit_domain", "side_condition", "number_set_membership"}
        for c in constraints:
            kv = c.kind.value
            if kv not in op_kinds and not (include_explicit and kv in exp_kinds):
                continue
            if c.variables and not (set(c.variables) <= {sym.name}):
                return None
            cs: sp.Set | None = None
            if base_dom == sp.S.Complexes and kv in {"denominator_nonzero", "removable_singularity"}:
                operand = parse_math_expression(c.condition_latex.removesuffix(r"\ne 0").strip(), real_vars=False)
                if operand.parse_ok and isinstance(operand.sympy_obj, sp.Expr):
                    poles = sp.solveset(_unify_symbol_by_name(operand.sympy_obj, sym), sym, domain=base_dom)
                    cs = base_dom - poles
            elif kv == "number_set_membership" and r"\in" in c.condition_latex:
                cs = _parse_number_set(c.condition_latex.split(r"\in", 1)[1].strip())
            elif kv == "explicit_domain":
                cs = cls._parse_domain_spec(c.condition_latex)
            elif kv == "log_base_valid":
                cs = cls._parse_domain_spec(c.condition_latex)
            else:
                pm_c = parse_math_expression(c.condition_latex, real_vars=True)
                if pm_c.parse_ok and pm_c.sympy_obj is not None:
                    cs = cls._to_solution_set(pm_c.sympy_obj, sym, sp.S.Reals)
                else:
                    cs = cls._parse_domain_spec(c.condition_latex)
            if not isinstance(cs, sp.Set) or cs.has(sp.ConditionSet):
                return None
            cur = sp.Intersection(cur, cs)
        return cur

    def _compare_sets(self, left: sp.Set, right: sp.Set, mode: ProofEquivalenceMode) -> VerificationResult:
        if left == right or left.as_dummy() == right.as_dummy():
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0,
                                ["Sets are identical up to renaming of bound variables"], equivalence_mode=mode)
        difference = left.symmetric_difference(right)
        if difference.is_empty is True:
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0,
                                ["Set equality established by empty symmetric difference"], equivalence_mode=mode)
        if difference.is_empty is False:
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0,
                                [f"Sets differ: {left} versus {right}"], equivalence_mode=mode,
                                counterexample=str(difference))
        witnesses = {sp.S.Zero, sp.S.One, -sp.S.One, sp.I, sp.pi / 2, -sp.pi / 2}
        for finite in difference.atoms(sp.FiniteSet):
            witnesses.update(point for point in finite if not point.free_symbols)
        for pt in sorted(witnesses, key=sp.default_sort_key):
            if difference.contains(pt) is sp.true:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0,
                                    [f"Exact witness in the symmetric difference: {pt}"],
                                    equivalence_mode=mode, counterexample=str(pt))
        return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                            ["Could not decide emptiness of the symmetric difference"], equivalence_mode=mode)

    def _check_multivariate_cancelled_constraints(self, constraints_a, constraints_b, free_syms, a, b, *, real_domain=True):
        """Compare polynomial denominator exclusions before an algebraic cancellation."""
        if len(free_syms) < 2:
            return None
        den_kinds = {"removable_singularity", "denominator_nonzero"}
        unresolved = self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                                  ["Could not establish equality of the multivariate domains"])
        side_conditions = [{c.canonical_sexpr for c in guards if c.kind.value not in den_kinds}
                           for guards in (constraints_a, constraints_b)]
        if side_conditions[0] != side_conditions[1]:
            # At an exact real point, a finite real value on one side and a
            # nonreal/undefined value on the other refutes real-domain equality.
            operator_kinds = {"log_positive", "even_root_nonnegative", "inverse_trig_bounds"}
            if real_domain and len(free_syms) <= 4 and all(c.kind.value in operator_kinds for c in (*constraints_a, *constraints_b)):
                for coords in product((-1, 1, 0), repeat=len(free_syms)):
                    point = dict(zip(free_syms, coords, strict=True))
                    values = [expr.subs(point) for expr in (a, b)]
                    real = [v.is_real is True and v.is_finite is True for v in values]
                    invalid = [v.is_real is False or v.is_finite is False or v is sp.nan for v in values]
                    if (real[0] and invalid[1]) or (real[1] and invalid[0]):
                        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0,
                                            [f"Real definedness differs at {point}: {values}"], counterexample=str(point))
            return unresolved
        variables = {s.name: s for s in free_syms}
        factors = []
        for expr, guards in ((a, constraints_a), (b, constraints_b)):
            denominators = [sp.denom(sp.together(expr))]
            for guard in guards:
                if guard.kind.value in den_kinds:
                    raw = guard.condition_latex.removesuffix(r"\ne 0").strip()
                    parsed = parse_math_expression(raw)
                    if not parsed.parse_ok or not isinstance(parsed.sympy_obj, sp.Expr):
                        return unresolved
                    denominators.append(parsed.sympy_obj)
            side = set()
            for denominator in denominators:
                denominator = denominator.xreplace({s: variables.get(s.name, s) for s in denominator.free_symbols})
                if not denominator.is_polynomial(*free_syms):
                    return unresolved
                for factor, _ in sp.factor_list(denominator)[1]:
                    side.add(sp.Poly(factor, *free_syms).monic().as_expr())
            factors.append(side)
        if factors[0] == factors[1]:
            return None
        if any(side_conditions) or not all(expr.is_rational_function(*free_syms) for expr in (a, b)):
            return unresolved
        for side, other in (factors, factors[::-1]):
            for factor in sorted(side - other, key=sp.default_sort_key):
                if not factor.free_symbols:
                    continue
                variable = min(factor.free_symbols, key=sp.default_sort_key)
                witness = {s: sp.Rational(13 + 4*i, 10) for i, s in enumerate(free_syms) if s != variable}
                for root in sp.solve(factor.subs(witness), variable):
                    point = {**witness, variable: root}
                    if root.is_real is True and all(f.subs(point).is_zero is False for f in other):
                        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0,
                                            ["An exact point belongs to only one rational domain"],
                                            counterexample=str(point))
        return unresolved

    @classmethod
    def _canonicalize_definite_integrals(cls, expr: Any) -> Any:
        """Map 1D proper definite integrals to formal antiderivative 0-chains F_body(hi) - F_body(lo).

        Sound and complete for alpha-renaming, bound reversal (\\int_b^a = -\\int_a^b), zero-width
        (\\int_a^a = 0), scalar linearity, and Chasles interval additivity (\\int_a^b + \\int_b^c = \\int_a^c).
        """
        if not isinstance(expr, sp.Basic) or not expr.has(sp.Integral):
            return expr
        u_sym = sp.Symbol("_mie_int_u_", real=True)
        if u_sym in expr.free_symbols:
            return expr

        antideriv_heads: dict[sp.Basic, Any] = {}

        def _get_F(canon_body: sp.Basic) -> Any:
            if canon_body not in antideriv_heads:
                antideriv_heads[canon_body] = sp.Function(f"_Antideriv_{len(antideriv_heads)}")
            return antideriv_heads[canon_body]

        def _lower_int(node: sp.Integral) -> sp.Basic:
            if len(node.limits) != 1 or len(node.limits[0]) != 3:
                return node
            var, lo, hi = node.limits[0]
            if not isinstance(var, sp.Symbol):
                return node
            if sp.simplify(lo - hi) == 0:
                return sp.Integer(0)
            # Do not cancel improper infinity bounds via formal F(oo) - F(oo)
            if lo.has(sp.oo, sp.S.NegativeInfinity) or hi.has(sp.oo, sp.S.NegativeInfinity):
                body_u = node.function.xreplace({var: u_sym})
                return sp.Integral(body_u, (u_sym, lo, hi))
            body_u = sp.expand(node.function.xreplace({var: u_sym}))
            terms_out: list[sp.Expr] = []
            for term in sp.Add.make_args(body_u):
                coeff_factors = [f for f in sp.Mul.make_args(term) if not f.has(u_sym)]
                dep_factors = [f for f in sp.Mul.make_args(term) if f.has(u_sym)]
                coeff = sp.Mul(*coeff_factors) if coeff_factors else sp.Integer(1)
                core = sp.Mul(*dep_factors) if dep_factors else sp.Integer(1)
                if core == 1:
                    terms_out.append(coeff * (hi - lo))
                else:
                    F_head = _get_F(core)
                    # Canonicalize endpoint expressions via simplify so equivalent bounds match
                    s_hi = sp.nsimplify(hi) if getattr(hi, "is_number", False) else sp.simplify(hi)
                    s_lo = sp.nsimplify(lo) if getattr(lo, "is_number", False) else sp.simplify(lo)
                    terms_out.append(coeff * (F_head(s_hi) - F_head(s_lo)))
            return sp.Add(*terms_out)

        return sp.expand(expr.replace(lambda n: isinstance(n, sp.Integral), _lower_int))

    def _refute_multivariate_polynomial_equations(
        self,
        eq_a: sp.Eq,
        eq_b: sp.Eq,
        *,
        complex_mode: bool = False,
        equivalence_mode: ProofEquivalenceMode = ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE,
    ) -> VerificationResult | None:
        """Find an exact algebraic witness solving one multivariate equation while violating the other."""
        all_names = sorted({s.name for s in (eq_a.free_symbols | eq_b.free_symbols)})
        if len(all_names) < 2 or len(all_names) > 4:
            return None
        canon_syms = [sp.Symbol(nm) if complex_mode else sp.Symbol(nm, real=True) for nm in all_names]
        sym_map = {nm: sy for nm, sy in zip(all_names, canon_syms, strict=True)}
        ra = (eq_a.lhs - eq_a.rhs).xreplace({s: sym_map[s.name] for s in eq_a.free_symbols})
        rb = (eq_b.lhs - eq_b.rhs).xreplace({s: sym_map[s.name] for s in eq_b.free_symbols})
        for p_solve, p_check, label in ((ra, rb, "A"), (rb, ra, "B")):
            p_vars = sorted(p_solve.free_symbols, key=lambda s: s.name)
            if not p_vars:
                continue
            v0 = p_vars[0]
            other_vars = [s for s in canon_syms if s != v0]
            for anchor in (sp.Integer(0), sp.Integer(1), sp.Integer(-1), sp.Integer(2)):
                fixed = {s: anchor + idx for idx, s in enumerate(other_vars)}
                try:
                    roots = sp.solve(p_solve.subs(fixed), v0)
                except Exception:
                    continue
                for rt in roots[:4]:
                    if not complex_mode and rt.is_real is not True:
                        continue
                    pt = {**fixed, v0: rt}
                    try:
                        c1 = sp.simplify(p_solve.subs(pt))
                        c2 = sp.simplify(p_check.subs(pt))
                    except Exception:
                        continue
                    if c1 == 0 and c2.is_finite is True and c2.is_zero is False:
                        return self._result(
                            VerificationEpistemicStatus.PROVED_INCORRECT,
                            1.0,
                            [f"Exact solution {pt} of equation {label} yields residual {c2} in the other equation"],
                            equivalence_mode=equivalence_mode,
                            counterexample=str(pt),
                        )
        return None

    def _verify_simultaneous_equation_systems(
        self,
        a: Any,
        b: Any,
        *,
        raw_a: str = "",
        raw_b: str = "",
        complex_mode: bool = False,
        conds_a: list[MathConstraint] | None = None,
        conds_b: list[MathConstraint] | None = None,
        equivalence_mode: ProofEquivalenceMode = ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE,
    ) -> VerificationResult | None:
        """Prove or refute simultaneous equation system equivalence and system-vs-coordinate-tuple solutions."""
        if any(not c.preserved_in_lowering for c in (*(conds_a or []), *(conds_b or []))):
            return None
        is_sys_a = isinstance(a, tuple) and len(a) >= 2 and all(isinstance(it, sp.Eq) for it in a)
        is_sys_b = isinstance(b, tuple) and len(b) >= 2 and all(isinstance(it, sp.Eq) for it in b)

        def _canon_sys(sys_t: tuple[sp.Eq, ...], sym_map: dict[str, sp.Symbol]) -> list[sp.Expr]:
            return [
                sp.expand((eq.lhs - eq.rhs).xreplace({s: sym_map[s.name] for s in eq.free_symbols}))
                for eq in sys_t
            ]

        if is_sys_a and is_sys_b:
            names = sorted({s.name for eq in (*a, *b) for s in eq.free_symbols})
            if len(names) < 2:
                return None
            syms = [sp.Symbol(nm) if complex_mode else sp.Symbol(nm, real=True) for nm in names]
            smap = dict(zip(names, syms, strict=True))
            res_a = _canon_sys(a, smap)
            res_b = _canon_sys(b, smap)
            try:
                polys_a = [sp.Poly(r, *syms) for r in res_a]
                polys_b = [sp.Poly(r, *syms) for r in res_b]
                if all(p.total_degree() <= 1 for p in (*polys_a, *polys_b)):
                    sol_a = sp.linsolve(res_a, *syms)
                    sol_b = sp.linsolve(res_b, *syms)
                    return self._compare_sets(sol_a, sol_b, ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE)
            except Exception:
                pass
            return None

        # System vs candidate coordinate tuple e.g. `\begin{cases} x+y=5 \\ x-y=1 \end{cases}` vs `(2, 3)`
        sys_side = a if is_sys_a else b
        cand_side = b if is_sys_a else a
        cand_raw = (raw_b if is_sys_a else raw_a).strip()
        names = sorted({s.name for eq in sys_side for s in eq.free_symbols})
        if len(names) < 2:
            return None
        cand_coords: tuple[Any, ...] | None = None
        if isinstance(cand_side, tuple) and len(cand_side) == len(names) and all(isinstance(x, sp.Expr) for x in cand_side):
            cand_coords = cand_side
        elif (
            len(names) == 2
            and isinstance(cand_side, sp.Interval)
            and cand_side.left_open
            and cand_side.right_open
            and cand_raw.startswith("(")
            and cand_raw.endswith(")")
        ):
            cand_coords = (cand_side.start, cand_side.end)
        if cand_coords is None:
            return None

        syms = [sp.Symbol(nm) if complex_mode else sp.Symbol(nm, real=True) for nm in names]
        smap = dict(zip(names, syms, strict=True))
        res_sys = _canon_sys(sys_side, smap)
        pt = dict(zip(syms, cand_coords, strict=True))
        for r_eq in res_sys:
            val = sp.simplify(r_eq.subs(pt))
            if val.is_finite is True and val.is_zero is False:
                return self._result(
                    VerificationEpistemicStatus.PROVED_INCORRECT,
                    1.0,
                    [f"Candidate point {pt} fails system residual {r_eq} = {val} != 0"],
                    equivalence_mode=ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE,
                    counterexample=f"{pt} -> residual={val}",
                )
        try:
            polys = [sp.Poly(r, *syms) for r in res_sys]
            if all(p.total_degree() <= 1 for p in polys):
                sol_sys = sp.linsolve(res_sys, *syms)
                return self._compare_sets(
                    sol_sys,
                    sp.FiniteSet(cand_coords),
                    ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE,
                )
        except Exception:
            pass
        return None

    def _verify_piecewise_univariate(
        self,
        operands: tuple[tuple[sp.Expr, str, list[MathConstraint]], tuple[sp.Expr, str, list[MathConstraint]]],
        sym: sp.Symbol,
        check_domain: sp.Set,
        eq_mode: ProofEquivalenceMode,
    ) -> VerificationResult | None:
        """Compare the exact domains and rules of the selected branches."""
        from mie.math_semantic.parser import _extract_prelowering_operator_constraints

        def operator_domain(text: str, parsed: Any, domain: sp.Set) -> sp.Set:
            guards = _extract_prelowering_operator_constraints(text, parsed, eff_real=True, has_complex_cue=False)
            result = self._effective_domain_from_constraints(guards, sym, domain)
            if result is None:
                raise NotImplementedError
            return result

        def branch_domains(expr: sp.Expr, raw: str, constraints: list[MathConstraint]) -> list[tuple[sp.Expr, sp.Set]]:
            source = _piecewise_source(raw)
            if source is None:
                restricted = self._effective_domain_from_constraints(constraints, sym, check_domain)
                if restricted is None:
                    raise NotImplementedError
                folded = sp.piecewise_fold(expr)
                pairs = folded.as_expr_set_pairs(domain=restricted) if isinstance(folded, sp.Piecewise) else [(folded, restricted)]
            else:
                prefix, rows = source
                if prefix:
                    raise NotImplementedError
                explicit = [c for c in constraints if c.origin.value == "explicit"]
                remaining = self._effective_domain_from_constraints(explicit, sym, check_domain)
                if remaining is None:
                    raise NotImplementedError
                pairs = []
                for rule_text, guard_text in rows:
                    if remaining.is_empty is True:
                        break
                    guard = _parse_condition(guard_text) if guard_text else sp.S.true
                    if operator_domain(guard_text, guard, remaining) != remaining:
                        raise NotImplementedError
                    selected = self._to_solution_set(guard, sym, remaining)
                    if selected is None or selected.has(sp.ConditionSet):
                        raise NotImplementedError
                    selected = remaining.intersect(selected)
                    remaining -= selected
                    if selected.is_empty is True:
                        continue
                    rule = _unify_symbol_by_name(_parse_scalar(rule_text), sym)
                    pairs.append((rule, operator_domain(rule_text, rule, selected)))

            branches = []
            for rule, region in pairs:
                if rule is sp.nan:
                    continue
                natural = _real_domain(rule, sym, sp.S.Reals)
                if natural is None:
                    raise NotImplementedError
                branches.append((rule, region.intersect(natural)))
            return branches

        try:
            left, right = (branch_domains(*operand) for operand in operands)
            support_a = sp.Union(*(region for _, region in left))
            support_b = sp.Union(*(region for _, region in right))
            difference = support_a.symmetric_difference(support_b)
            if difference.is_empty is False:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0,
                                    ["Piecewise functions have different domains"], counterexample=str(difference))
            if difference.is_empty is not True or support_a.is_empty is True:
                return None
            for rule_a, region_a in left:
                for rule_b, region_b in right:
                    region = region_a.intersect(region_b)
                    if region.is_empty is True or rule_a == rule_b:
                        continue
                    equal_on = sp.solveset(rule_a - rule_b, sym, domain=region)
                    if equal_on.has(sp.ConditionSet):
                        return None
                    unequal_on = region - equal_on
                    if unequal_on.is_empty is False:
                        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0,
                                            ["Piecewise rules differ on their common support"], counterexample=str(unequal_on))
                    if unequal_on.is_empty is not True:
                        return None
        except (TypeError, ValueError, NotImplementedError):
            return None
        return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0,
                            ["Each pair of overlapping branches agrees on its exact support"],
                            equivalence_mode=eq_mode, domain=str(support_a))

    @_timed
    def verify_ir_equivalence(
        self,
        ir_a: CanonicalMathIR,
        ir_b: CanonicalMathIR,
        *,
        var_name: str = "x",
        domain: sp.Set | None = None,
        positive_assumptions: bool = False,
        tolerance: float = 1e-10,
    ) -> VerificationResult:
        """Typed IR proof router enforcing 4 equivalence modes and end-to-end constraint conservation."""
        from mie.math_semantic.parser import parse_to_canonical_ir

        def restore_ledger(ir):
            if ir.parse_ok and ir.source_format == "latex" and "constraints" not in ir.model_fields_set:
                restored = parse_to_canonical_ir(ir.raw_input, provenance=ir.provenance)
                if not restored.parse_ok:
                    return restored
                return ir.model_copy(update={"constraints": restored.constraints,
                                             "metadata": {**ir.metadata, **restored.metadata}})
            return ir

        ir_a, ir_b = restore_ledger(ir_a), restore_ledger(ir_b)
        eq_mode = self._infer_equivalence_mode(
            ir_a,
            ir_b,
            domain=domain,
            positive_assumptions=positive_assumptions,
        )
        checked_ledger = list(
            dict.fromkeys(f"{c.kind.value}:{c.condition_latex}" for c in (*ir_a.constraints, *ir_b.constraints))
        )

        if not ir_a.parse_ok or not ir_b.parse_ok:
            bad = ir_a if not ir_a.parse_ok else ir_b
            if bad.diagnostic.value == "sandbox_safety_block":
                fr = VerificationFailureReason.SANDBOX_BLOCKED
            elif bad.diagnostic.value in ("ocr_or_font_encoding_corruption", "source_extraction_non_math_artifact"):
                fr = VerificationFailureReason.INCOMPLETE_MATH_IR
            else:
                fr = VerificationFailureReason.UNPARSED_INPUT
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"IR failure ({bad.diagnostic.value}): {bad.diagnostic_detail}"],
                equivalence_mode=eq_mode,
                constraints_checked=checked_ledger,
                failure_reason=fr,
            )

        if (
            ir_a.kind.value in ("probability_stat_obj", "proof_obligation", "multipart_dependency")
            or ir_b.kind.value in ("probability_stat_obj", "proof_obligation", "multipart_dependency")
            or ir_a.metadata.get("series_ellipsis")
            or ir_b.metadata.get("series_ellipsis")
        ):
            if (ir_a.raw_input == ir_b.raw_input and ir_a.kind == ir_b.kind
                    and ir_a.constraints == ir_b.constraints and ir_a.canonical_sexpr == ir_b.canonical_sexpr):
                return self._result(
                    VerificationEpistemicStatus.PROVED_CORRECT,
                    1.0,
                    [f"Identical typed {ir_a.kind.value} IR AST"],
                    equivalence_mode=eq_mode,
                    constraints_checked=checked_ledger,
                )
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"Object kind {ir_a.kind.value} / {ir_b.kind.value} requires specialized probability/proof deduction"],
                equivalence_mode=eq_mode,
                constraints_checked=checked_ledger,
                failure_reason=VerificationFailureReason.NON_EVALUATABLE_OBJECT,
            )

        if ir_a.metadata.get("continuation_fragment") or ir_b.metadata.get("continuation_fragment"):
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                ["Incomplete continuation fragment (= rhs) lacks LHS context"],
                equivalence_mode=eq_mode,
                constraints_checked=checked_ledger,
                failure_reason=VerificationFailureReason.INCOMPLETE_MATH_IR,
            )

        if {ir_a.value_type.value, ir_b.value_type.value} == {"vector", "scalar"} or (
            (ir_a.value_type.value == "vector") != (ir_b.value_type.value == "vector")
            and ir_a.value_type.value in ("vector", "scalar", "real_scalar", "integer_scalar", "quantity_with_unit")
            and ir_b.value_type.value in ("vector", "scalar", "real_scalar", "integer_scalar", "quantity_with_unit")
        ):
            return self._result(
                VerificationEpistemicStatus.PROVED_INCORRECT,
                1.0,
                ["Scalar and vector quantities have incompatible types"],
                equivalence_mode=eq_mode,
                constraints_checked=checked_ledger,
            )

        unit_a = ir_a.quantity.canonical_unit if (ir_a.quantity and ir_a.quantity.canonical_unit) else ir_a.units
        unit_b = ir_b.quantity.canonical_unit if (ir_b.quantity and ir_b.quantity.canonical_unit) else ir_b.units
        si_scale_ratio_a: sp.Rational | None = None
        si_scale_ratio_b: sp.Rational | None = None
        if unit_a != unit_b:
            qa, qb = ir_a.quantity, ir_b.quantity
            if qa is not None and qb is not None and qa.dimensions and qb.dimensions:
                if qa.dimensions != qb.dimensions:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Incompatible physical dimensions: {qa.dimensions} vs {qb.dimensions}"],
                        equivalence_mode=eq_mode,
                        constraints_checked=checked_ledger,
                    )
                if qa.si_scale_factor is not None and qb.si_scale_factor is not None:
                    si_scale_ratio_a = sp.Rational(qa.si_scale_factor).limit_denominator(1_000_000)
                    si_scale_ratio_b = sp.Rational(qb.si_scale_factor).limit_denominator(1_000_000)
                else:
                    return self._result(
                        VerificationEpistemicStatus.UNVERIFIABLE,
                        0.0,
                        ["Same dimensions with non-multiplicative unit offset require explicit formula"],
                        equivalence_mode=eq_mode,
                        constraints_checked=checked_ledger,
                    )
            else:
                return self._result(
                    VerificationEpistemicStatus.UNVERIFIABLE,
                    0.0,
                    ["A unit conversion or missing unit must be resolved before comparison"],
                    equivalence_mode=eq_mode,
                    constraints_checked=checked_ledger,
                )

        if si_scale_ratio_a is not None and si_scale_ratio_b is not None:
            pa = parse_math_expression(ir_a.cleaned_latex or ir_a.raw_input)
            pb = parse_math_expression(ir_b.cleaned_latex or ir_b.raw_input)
            if pa.parse_ok and pb.parse_ok and isinstance(pa.sympy_obj, sp.Expr) and isinstance(pb.sympy_obj, sp.Expr):
                diff_si = sp.simplify(pa.sympy_obj * si_scale_ratio_a - pb.sympy_obj * si_scale_ratio_b)
                if diff_si == 0:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_CORRECT,
                        1.0,
                        [f"Exact SI unit conversion verified ({unit_a} <-> {unit_b})"],
                        equivalence_mode=eq_mode,
                        constraints_checked=checked_ledger,
                    )
                if diff_si.free_symbols == set():
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Physical magnitudes differ after SI conversion ({diff_si})"],
                        equivalence_mode=eq_mode,
                        constraints_checked=checked_ledger,
                    )

        if ir_a == ir_b and ir_a.ast_root is not None:
            return self._result(
                VerificationEpistemicStatus.PROVED_CORRECT, 1.0,
                ["Reflexivity of the same typed mathematical object with the same constraints"],
                equivalence_mode=eq_mode, constraints_checked=checked_ledger,
            )

        if {ir_a.value_type.value, ir_b.value_type.value} == {"function_signature", "scalar"}:
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0,
                                ["A function signature and a scalar have different types"],
                                equivalence_mode=eq_mode, constraints_checked=checked_ledger)

        # Function codomain check under FUNCTION_EQUIVALENCE
        if eq_mode == ProofEquivalenceMode.FUNCTION_EQUIVALENCE:
            cod_a_s = str(ir_a.metadata.get("codomain_str") or "")
            cod_b_s = str(ir_b.metadata.get("codomain_str") or "")
            if cod_a_s != cod_b_s:
                cod_a = self._parse_domain_spec(cod_a_s)
                cod_b = self._parse_domain_spec(cod_b_s)
                if cod_a is None or cod_b is None:
                    return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                                        ["Missing or unresolved function codomain"], equivalence_mode=eq_mode)
                comparison = self._compare_sets(cod_a, cod_b, eq_mode)
                if comparison.status != VerificationEpistemicStatus.PROVED_CORRECT:
                    comparison.constraints_checked = checked_ledger
                    return comparison

        dom_a = self._parse_domain_spec(ir_a.domain_str)
        dom_b = self._parse_domain_spec(ir_b.domain_str)
        all_free_vars = set(ir_a.variables) | set(ir_b.variables)
        # For expressions, functions, and multivariate curves, explicit domain asymmetry refutes equivalence;
        # for univariate SOLUTION_SET_EQUIVALENCE (e.g. `x^2=4, x>0` vs `x=2`), side conditions filter S(A) and S(B).
        enforce_explicit_domain_match = (
            eq_mode != ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE or len(all_free_vars) > 1
        )
        compare_natural_domains = (
            len(all_free_vars) <= 1
            and all(ir.value_type.value == "scalar" for ir in (ir_a, ir_b))
            and all(d is None or d.is_subset(sp.S.Reals) is True for d in (dom_a, dom_b))
        )
        if enforce_explicit_domain_match and domain is None and not compare_natural_domains:
            if dom_a is not None and dom_b is not None and dom_a != dom_b:
                try:
                    if dom_a.symmetric_difference(dom_b) is not sp.EmptySet:
                        return self._result(
                            VerificationEpistemicStatus.PROVED_INCORRECT,
                            1.0,
                            [f"Explicit domain mismatch: D(A)={dom_a} vs D(B)={dom_b}"],
                            equivalence_mode=eq_mode,
                            domain=f"{dom_a} vs {dom_b}",
                            constraints_checked=checked_ledger,
                            counterexample=f"D(A)={dom_a}, D(B)={dom_b}",
                        )
                except Exception:
                    pass
            elif (dom_a is not None) != (dom_b is not None):
                present = dom_a if dom_a is not None else dom_b
                if present is not None and present != sp.S.Reals:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Domain restriction asymmetry: explicit {present} vs unrestricted"],
                        equivalence_mode=eq_mode,
                        domain=str(present),
                        constraints_checked=checked_ledger,
                        counterexample=f"Domain difference vs {present}",
                    )

        eff_domain = domain if domain is not None else (dom_a if (dom_a is not None and dom_a == dom_b) else (dom_a or dom_b if enforce_explicit_domain_match else None))
        if compare_natural_domains:
            eff_domain = domain
        is_complex = (
            ir_a.value_type.value == "complex_scalar"
            or ir_b.value_type.value == "complex_scalar"
            or "complex" in ir_a.assumptions
            or "complex" in ir_b.assumptions
            or eff_domain == sp.S.Complexes
        )

        # Standalone FunctionSignature comparison (`f: D1 -> C1` vs `f: D2 -> C2`)
        if ir_a.value_type.value == "function_signature" or ir_b.value_type.value == "function_signature":
            if ir_a.value_type.value == "function_signature" and ir_b.value_type.value == "function_signature":
                if ir_a.defined_symbols != ir_b.defined_symbols:
                    return self._result(
                        VerificationEpistemicStatus.UNVERIFIABLE,
                        0.0,
                        [f"Distinct function symbols {ir_a.defined_symbols} vs {ir_b.defined_symbols}"],
                        equivalence_mode=eq_mode,
                        constraints_checked=checked_ledger,
                        failure_reason=VerificationFailureReason.UNINTERPRETED_SYMBOL_ABSTENTION,
                    )
                if dom_a is not None and dom_b is not None and dom_a.symmetric_difference(dom_b) is sp.EmptySet:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_CORRECT,
                        1.0,
                        [f"Function signatures proved equivalent on domain {dom_a}"],
                        equivalence_mode=eq_mode,
                        domain=str(dom_a),
                        constraints_checked=checked_ledger,
                    )
                if ir_a.canonical_sexpr == ir_b.canonical_sexpr:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_CORRECT,
                        1.0,
                        ["Identical FunctionSignature IR"],
                        equivalence_mode=eq_mode,
                        domain=ir_a.domain_str or "R",
                        constraints_checked=checked_ledger,
                    )
            return self._result(
                VerificationEpistemicStatus.PROVED_INCORRECT,
                1.0,
                ["Function signature mismatch"],
                equivalence_mode=eq_mode,
                constraints_checked=checked_ledger,
            )

        res = self._verify_sympy_strs(
            (ir_a.metadata.get("constrained_body_latex") if compare_natural_domains else None) or ir_a.cleaned_latex or ir_a.raw_input,
            (ir_b.metadata.get("constrained_body_latex") if compare_natural_domains else None) or ir_b.cleaned_latex or ir_b.raw_input,
            var_name=var_name,
            domain=eff_domain,
            positive_assumptions=positive_assumptions,
            complex_mode=is_complex,
            tolerance=tolerance,
            equivalence_mode=eq_mode,
            constraints_a=ir_a.constraints,
            constraints_b=ir_b.constraints,
        )
        res.equivalence_mode = eq_mode
        if not res.constraints_checked and checked_ledger:
            res.constraints_checked = checked_ledger
        if (
            res.status == VerificationEpistemicStatus.UNVERIFIABLE
            and ir_a.raw_input == ir_b.raw_input
            and ir_a.value_type == ir_b.value_type
            and ir_a.constraints == ir_b.constraints
            and ir_a.canonical_sexpr == ir_b.canonical_sexpr
            and ir_a.domain_str == ir_b.domain_str
        ):
            return self._result(
                VerificationEpistemicStatus.PROVED_CORRECT,
                1.0,
                [f"Identical typed CanonicalMathIR structure ({ir_a.value_type.value})"],
                equivalence_mode=eq_mode,
                domain=str(eff_domain or ir_a.domain_str or "R"),
                constraints_checked=checked_ledger,
            )
        return res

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
        from mie.math_semantic.parser import parse_to_canonical_ir

        ir_a = parse_to_canonical_ir(expr_a_raw, provenance="verify_equivalence:A")
        ir_b = parse_to_canonical_ir(expr_b_raw, provenance="verify_equivalence:B")
        for bad_ir in (ir_a, ir_b):
            if not bad_ir.parse_ok and bad_ir.diagnostic.value == "sandbox_safety_block":
                raise UnsafeMathInputError(bad_ir.diagnostic_detail or "Unsafe math input blocked")
        return self.verify_ir_equivalence(
            ir_a,
            ir_b,
            var_name=var_name,
            domain=domain,
            positive_assumptions=positive_assumptions,
            tolerance=tolerance,
        )

    def _verify_sympy_strs(
        self,
        expr_a_raw: str,
        expr_b_raw: str,
        *,
        var_name: str = "x",
        domain: sp.Set | None = None,
        positive_assumptions: bool = False,
        complex_mode: bool = False,
        tolerance: float = 1e-10,
        equivalence_mode: ProofEquivalenceMode = ProofEquivalenceMode.EXPRESSION_EQUIVALENCE,
        constraints_a: list[MathConstraint] | None = None,
        constraints_b: list[MathConstraint] | None = None,
    ) -> VerificationResult:
        try:
            pa = parse_math_expression(expr_a_raw, real_vars=not complex_mode)
            pb = parse_math_expression(expr_b_raw, real_vars=not complex_mode)
        except UnsafeMathInputError as exc:
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"Sandbox blocked: {exc}"],
                equivalence_mode=equivalence_mode,
                failure_reason=VerificationFailureReason.SANDBOX_BLOCKED,
            )
        if not pa.parse_ok or not pb.parse_ok:
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"Parse failure: A={pa.error}, B={pb.error}"],
                equivalence_mode=equivalence_mode,
                failure_reason=VerificationFailureReason.UNPARSED_INPUT,
            )
        return self._verify_sympy_objs(
            pa.sympy_obj,
            pb.sympy_obj,
            raw_a=expr_a_raw,
            raw_b=expr_b_raw,
            var_name=var_name,
            domain=domain,
            positive_assumptions=positive_assumptions,
            complex_mode=complex_mode,
            tolerance=tolerance,
            equivalence_mode=equivalence_mode,
            constraints_a=constraints_a,
            constraints_b=constraints_b,
        )

    def _verify_sympy_objs(
        self,
        a: Any,
        b: Any,
        *,
        raw_a: str = "",
        raw_b: str = "",
        var_name: str = "x",
        domain: sp.Set | None = None,
        positive_assumptions: bool = False,
        complex_mode: bool = False,
        tolerance: float = 1e-10,
        equivalence_mode: ProofEquivalenceMode = ProofEquivalenceMode.EXPRESSION_EQUIVALENCE,
        constraints_a: list[MathConstraint] | None = None,
        constraints_b: list[MathConstraint] | None = None,
    ) -> VerificationResult:
        conds_a = list(constraints_a or [])
        conds_b = list(constraints_b or [])

        # A limit binds its variable locally. Isolated denominator zeros in a
        # rational body do not remove points from the domain of the limit value.
        def rational_limit(obj, guards):
            if not isinstance(obj, sp.Limit):
                return obj, guards
            body, variable, point, _ = obj.args
            if body.free_symbols - {variable} or not body.is_rational_function(variable):
                return obj, guards
            if any(c.kind.value not in {"denominator_nonzero", "removable_singularity"}
                   or set(c.variables) != {variable.name} for c in guards):
                return obj, guards
            try:
                value = sp.limit(body, variable, point, dir="+-")
            except (NotImplementedError, ValueError):
                return obj, guards
            if value.is_finite is True:
                return value, []
            return obj, guards

        a, conds_a = rational_limit(a, conds_a)
        b, conds_b = rational_limit(b, conds_b)

        # Evaluate closed-form derivatives free of uninterpreted functions (constraints already captured in conds_a/conds_b)
        def _eval_closed_form_derivatives(obj: Any) -> Any:
            if not isinstance(obj, sp.Basic) or not obj.has(sp.Derivative):
                return obj
            return obj.replace(
                lambda n: isinstance(n, sp.Derivative) and not n.has(AppliedUndef),
                lambda n: n.doit(),
            )

        a = _eval_closed_form_derivatives(a)
        b = _eval_closed_form_derivatives(b)

        # Same-head explicit function rule definitions (`f(x) = rhs_a` vs `f(x) = rhs_b`) reduce to RHS function equivalence
        if (
            isinstance(a, sp.Eq)
            and isinstance(b, sp.Eq)
            and isinstance(a.lhs, AppliedUndef)
            and a.lhs == b.lhs
            and len(a.lhs.args) == 1
            and isinstance(a.lhs.args[0], sp.Symbol)
            and a.lhs.func not in {u.func for u in a.rhs.atoms(AppliedUndef)}
            and b.lhs.func not in {u.func for u in b.rhs.atoms(AppliedUndef)}
            and not a.rhs.has(sp.Derivative)
            and not b.rhs.has(sp.Derivative)
        ):
            return self._verify_sympy_objs(
                a.rhs,
                b.rhs,
                raw_a=raw_a.split("=", 1)[1].strip() if "=" in raw_a else raw_a,
                raw_b=raw_b.split("=", 1)[1].strip() if "=" in raw_b else raw_b,
                var_name=a.lhs.args[0].name,
                domain=domain,
                positive_assumptions=positive_assumptions,
                complex_mode=complex_mode,
                tolerance=tolerance,
                equivalence_mode=ProofEquivalenceMode.FUNCTION_EQUIVALENCE,
                constraints_a=conds_a,
                constraints_b=conds_b,
            )

        # Matrices
        if isinstance(a, sp.MatrixBase) or isinstance(b, sp.MatrixBase):
            if not (isinstance(a, sp.MatrixBase) and isinstance(b, sp.MatrixBase)):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Type mismatch: matrix vs scalar"], equivalence_mode=equivalence_mode)
            if a.shape != b.shape:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Shape mismatch: {a.shape} vs {b.shape}"], equivalence_mode=equivalence_mode)
            diff = sp.simplify(a - b)
            if diff.is_zero_matrix:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Matrix difference simplified to zero matrix"], equivalence_mode=equivalence_mode)
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Matrix diff non-zero: {diff}"], equivalence_mode=equivalence_mode)

        # Simultaneous multivariate equation system proof / candidate point verification (e.g. D10, D_trap11)
        is_eq_tuple_a = isinstance(a, tuple) and len(a) >= 2 and all(isinstance(it, sp.Eq) for it in a)
        is_eq_tuple_b = isinstance(b, tuple) and len(b) >= 2 and all(isinstance(it, sp.Eq) for it in b)
        if is_eq_tuple_a or is_eq_tuple_b:
            sys_res = self._verify_simultaneous_equation_systems(
                a, b, raw_a=raw_a, raw_b=raw_b, complex_mode=complex_mode,
                conds_a=conds_a, conds_b=conds_b, equivalence_mode=equivalence_mode,
            )
            if sys_res is not None:
                return sys_res

        # Unify Set / Interval / Contains / ConditionSet / Conjunction-Tuple / Inequality comparisons
        dom_rel = domain or (sp.S.Complexes if complex_mode else sp.S.Reals)
        target_sym = self._resolve_symbol(a, b, var_name, complex_mode)
        is_conj_tuple_a = isinstance(a, tuple) and bool(a) and all(isinstance(it, (Relational, sp.And, sp.Or, sp.Contains, sp.Set, sp.ConditionSet)) for it in a)
        is_conj_tuple_b = isinstance(b, tuple) and bool(b) and all(isinstance(it, (Relational, sp.And, sp.Or, sp.Contains, sp.Set, sp.ConditionSet)) for it in b)
        is_set_like_a = isinstance(a, (sp.Set, sp.Contains, sp.ConditionSet))
        is_set_like_b = isinstance(b, (sp.Set, sp.Contains, sp.ConditionSet))
        if is_set_like_a or is_set_like_b or (is_conj_tuple_a != is_conj_tuple_b):
            all_s_syms = set()
            for obj_x in (a, b):
                if isinstance(obj_x, sp.Basic):
                    all_s_syms |= {s.name for s in obj_x.free_symbols}
                elif isinstance(obj_x, tuple):
                    for it_x in obj_x:
                        if isinstance(it_x, sp.Basic):
                            all_s_syms |= {s.name for s in it_x.free_symbols}
            if len(all_s_syms) >= 2 and isinstance(a, sp.Set) and isinstance(b, sp.Set) and not isinstance(a, sp.ConditionSet) and not isinstance(b, sp.ConditionSet):
                if a == b:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Symbolic sets structurally identical: {a}"], equivalence_mode=equivalence_mode)
                mv_syms = sorted((a.free_symbols | b.free_symbols), key=lambda s: s.name)
                for w_off in (0, 1, 2):
                    witness = {s: sp.Rational(3 + 7 * i + 5 * w_off, 10) * (1 if i % 2 == 0 else 3) for i, s in enumerate(mv_syms)}
                    try:
                        wa, wb = a.subs(witness), b.subs(witness)
                        if not wa.free_symbols and not wb.free_symbols and wa.symmetric_difference(wb) is not sp.EmptySet:
                            return self._result(
                                VerificationEpistemicStatus.PROVED_INCORRECT,
                                1.0,
                                [f"Parametric sets differ at witness {witness}: {wa} vs {wb}"],
                                equivalence_mode=equivalence_mode,
                                counterexample=str(witness),
                            )
                    except Exception:
                        continue
            if len(all_s_syms) <= 1:
                v_name = next(iter(all_s_syms)) if all_s_syms else var_name
                t_sym = self._resolve_symbol(a, b, v_name, complex_mode)
                dom_eff_a = self._effective_domain_from_constraints(conds_a, t_sym, dom_rel, include_explicit=True)
                dom_eff_b = self._effective_domain_from_constraints(conds_b, t_sym, dom_rel, include_explicit=True)
                if dom_eff_a is None or dom_eff_b is None:
                    return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Unresolved solution domain"])
                sa = self._to_solution_set(a, t_sym, dom_eff_a)
                sb = self._to_solution_set(b, t_sym, dom_eff_b)
                if isinstance(sa, sp.Set) and isinstance(sb, sp.Set) and not isinstance(sa, sp.ConditionSet) and not isinstance(sb, sp.ConditionSet):
                    return self._compare_sets(sa, sb, equivalence_mode)
            if (is_set_like_a and not isinstance(b, (sp.Set, sp.Contains, sp.ConditionSet, Relational, sp.And, sp.Or, tuple))) or (
                is_set_like_b and not isinstance(a, (sp.Set, sp.Contains, sp.ConditionSet, Relational, sp.And, sp.Or, tuple))
            ):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Type mismatch: set/interval vs scalar expression"], equivalence_mode=equivalence_mode)

        rel_types = (Relational, sp.And, sp.Or, sp.logic.boolalg.BooleanAtom)
        if isinstance(a, rel_types) or isinstance(b, rel_types):
            if isinstance(a, rel_types) and isinstance(b, rel_types):
                syms_a = a.free_symbols if isinstance(a, sp.Basic) else set()
                syms_b = b.free_symbols if isinstance(b, sp.Basic) else set()
                sym_names = sorted(
                    {s.name for s in (syms_a | syms_b)}
                    | {v for c in (*conds_a, *conds_b) for v in c.variables}
                )
                has_lost_conds = any(not c.preserved_in_lowering for c in (*conds_a, *conds_b))
                if a == b and not has_lost_conds and len(conds_a) == len(conds_b):
                    if all(ca.canonical_sexpr == cb.canonical_sexpr for ca, cb in zip(conds_a, conds_b, strict=False)):
                        return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Symbolic relationals & constraints identical: {a}"], equivalence_mode=equivalence_mode)
                if len(sym_names) <= 1:
                    t_v = self._resolve_symbol(a, b, sym_names[0], complex_mode) if sym_names else target_sym
                    dom_eff_a = self._effective_domain_from_constraints(conds_a, t_v, dom_rel, include_explicit=True)
                    dom_eff_b = self._effective_domain_from_constraints(conds_b, t_v, dom_rel, include_explicit=True)
                    if dom_eff_a is None or dom_eff_b is None:
                        return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Unresolved solution domain"])
                    sa = self._to_solution_set(a, t_v, dom_eff_a)
                    sb = self._to_solution_set(b, t_v, dom_eff_b)
                    if isinstance(sa, sp.Set) and isinstance(sb, sp.Set) and not isinstance(sa, sp.ConditionSet) and not isinstance(sb, sp.ConditionSet):
                        return self._compare_sets(sa, sb, equivalence_mode)
                if isinstance(a, sp.Eq) and isinstance(b, sp.Eq) and not has_lost_conds:
                    has_nonlin_guard = any(
                        c.kind.value in ("log_positive", "even_root_nonnegative", "inverse_trig_bounds")
                        for c in (*conds_a, *conds_b)
                    )
                    if not has_nonlin_guard:
                        try:
                            da_eq = sp.simplify(a.lhs - a.rhs)
                            db_eq = sp.simplify(b.lhs - b.rhs)
                            _, den_a = sp.fraction(sp.together(a.lhs - a.rhs))
                            _, den_b = sp.fraction(sp.together(b.lhs - b.rhs))
                            if db_eq != 0 and sp.simplify(den_a - den_b) == 0:
                                ratio = sp.simplify(da_eq / db_eq)
                                if ratio.is_constant() and ratio != 0:
                                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Equations proved scalar-equivalent (ratio={ratio})"], equivalence_mode=equivalence_mode)
                        except Exception:
                            pass
                        # Constructive rational-anchor witness refutation for non-equivalent multivariate polynomial equations
                        mv_eq_res = self._refute_multivariate_polynomial_equations(a, b, complex_mode=complex_mode, equivalence_mode=equivalence_mode)
                        if mv_eq_res is not None:
                            return mv_eq_res
                return self._result(
                    VerificationEpistemicStatus.UNVERIFIABLE,
                    0.2,
                    ["Relational equivalence could not be proved symbolically"],
                    equivalence_mode=equivalence_mode,
                    failure_reason=VerificationFailureReason.SYMBOLIC_DECIDABILITY_LIMIT,
                )
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Relational vs non-relational mismatch"], equivalence_mode=equivalence_mode)

        if isinstance(a, tuple) or isinstance(b, tuple):
            if not (isinstance(a, tuple) and isinstance(b, tuple)) or len(a) != len(b):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Tuple structure mismatch"], equivalence_mode=equivalence_mode)
            tuple_dom = dom_rel
            for ca, cb in zip(a, b, strict=True):
                if ca == cb:
                    if isinstance(ca, sp.Contains) and isinstance(ca.args[1], sp.Set):
                        if ca.args[1] == sp.S.Complexes or tuple_dom == sp.S.Complexes:
                            tuple_dom = ca.args[1] if tuple_dom == sp.S.Complexes else sp.S.Complexes
                        else:
                            tuple_dom = sp.Intersection(tuple_dom, ca.args[1])
                    elif isinstance(ca, (Relational, sp.And, sp.Or)) and not isinstance(ca, sp.Eq):
                        c_syms = sorted(ca.free_symbols, key=lambda s: s.name)
                        if len(c_syms) == 1:
                            cs = self._to_solution_set(ca, c_syms[0], dom_rel)
                            if isinstance(cs, sp.Set) and not isinstance(cs, sp.ConditionSet):
                                tuple_dom = cs if tuple_dom == sp.S.Reals else sp.Intersection(tuple_dom, cs)
            for i, (ca, cb) in enumerate(zip(a, b, strict=True)):
                if ca == cb and (i > 0 or not any(not c.preserved_in_lowering for c in (*conds_a, *conds_b))):
                    continue
                if isinstance(ca, (sp.Set, sp.Contains, sp.ConditionSet)) or isinstance(cb, (sp.Set, sp.Contains, sp.ConditionSet)):
                    if isinstance(ca, sp.Contains) and isinstance(cb, sp.Contains):
                        if ca.args[0] == cb.args[0] and isinstance(ca.args[1], sp.Set) and isinstance(cb.args[1], sp.Set):
                            if ca.args[1].symmetric_difference(cb.args[1]) is sp.EmptySet:
                                continue
                            return self._result(
                                VerificationEpistemicStatus.PROVED_INCORRECT,
                                1.0,
                                [f"Tuple domain constraint differs: {ca} vs {cb}"],
                                equivalence_mode=equivalence_mode,
                                counterexample=f"{ca.args[1]} != {cb.args[1]}",
                            )
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Tuple domain/set coordinate {i} differs: {ca} vs {cb}"],
                        equivalence_mode=equivalence_mode,
                    )
                sub_res = self._verify_sympy_objs(
                    ca,
                    cb,
                    raw_a=raw_a.split(",", 1)[0].strip() if i == 0 else "",
                    raw_b=raw_b.split(",", 1)[0].strip() if i == 0 else "",
                    var_name=var_name,
                    domain=tuple_dom,
                    positive_assumptions=positive_assumptions,
                    complex_mode=(tuple_dom == sp.S.Complexes),
                    tolerance=tolerance,
                    equivalence_mode=equivalence_mode,
                    constraints_a=conds_a if i == 0 else None,
                    constraints_b=conds_b if i == 0 else None,
                )
                if sub_res.status != VerificationEpistemicStatus.PROVED_CORRECT:
                    return sub_res
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["All tuple coordinates proved equivalent"], equivalence_mode=equivalence_mode, domain=str(tuple_dom))

        # Bound-variable alpha-normalized, orientation-canonical, & Chasles-additive Integral comparison
        if (isinstance(a, sp.Basic) and a.has(sp.Integral)) or (isinstance(b, sp.Basic) and b.has(sp.Integral)):
            na, nb = a.as_dummy(), b.as_dummy()
            cond_sexprs_a = {c.canonical_sexpr for c in conds_a}
            cond_sexprs_b = {c.canonical_sexpr for c in conds_b}
            if na == nb and cond_sexprs_a == cond_sexprs_b:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0,
                                    ["Alpha-equivalent integrals with identical constraints"],
                                    equivalence_mode=equivalence_mode)
            diff_int = self._canonicalize_definite_integrals(na - nb)
            if sp.simplify(diff_int) == 0 and cond_sexprs_a == cond_sexprs_b:
                return self._result(
                    VerificationEpistemicStatus.PROVED_CORRECT,
                    1.0,
                    ["Definite integral equivalence proved via bound alpha-renaming, orientation & Chasles additivity"],
                    equivalence_mode=equivalence_mode,
                )
            ea, eb = na.doit(), nb.doit()
            if ea.has(sp.Integral) or eb.has(sp.Integral):
                # A single admissible smooth function suffices to refute a universal integral identity.
                functions = na.atoms(AppliedUndef) | nb.atoms(AppliedUndef)
                if functions and not (conds_a or conds_b):
                    for label_m, model in (
                        ("f = 1", dict.fromkeys(functions, sp.S.One)),
                        ("f(t) = t", {u: (u.args[0] if u.args else sp.S.One) for u in functions}),
                    ):
                        witness = sp.simplify(na.xreplace(model).doit() - nb.xreplace(model).doit())
                        if witness.is_finite is True and witness.is_zero is False:
                            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0,
                                                [f"Smooth witness ({label_m}) yields distinct integrals"],
                                                counterexample=f"{label_m}, residual = {witness}", equivalence_mode=equivalence_mode)
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                                    ["An integral remained unevaluated"], equivalence_mode=equivalence_mode)
            a, b = ea, eb

        # Explicit complex arithmetic & conjugate verification
        if complex_mode or (isinstance(a, sp.Basic) and a.has(sp.I, sp.conjugate, sp.arg, sp.re, sp.im)) or (isinstance(b, sp.Basic) and b.has(sp.I, sp.conjugate, sp.arg, sp.re, sp.im)):
            syms_c = sorted((a.free_symbols | b.free_symbols), key=lambda s: s.name)
            mv_c = self._check_multivariate_cancelled_constraints(conds_a, conds_b, syms_c, a, b, real_domain=False)
            if mv_c is not None:
                mv_c.equivalence_mode = equivalence_mode
                return mv_c
            rep_map = {
                s: sp.Symbol(f"_re_{s.name}", real=True) + sp.I * sp.Symbol(f"_im_{s.name}", real=True)
                for s in syms_c
                if not s.is_real
            }
            diff_c = sp.expand_complex((a - b).subs(rep_map))
            if sp.simplify(diff_c) == 0:
                denominator_guards = [
                    [c for c in guards if c.kind.value in {"removable_singularity", "denominator_nonzero"}]
                    for guards in (conds_a, conds_b)
                ]
                if any(denominator_guards):
                    variables = {name for guards in denominator_guards for c in guards for name in c.variables}
                    if len(variables) == 1:
                        symbol = sp.Symbol(next(iter(variables)))
                        pole_sets = []
                        for expression, guards in zip((a, b), denominator_guards, strict=True):
                            denominators = [sp.denom(sp.together(expression))]
                            for guard in guards:
                                raw_den = guard.condition_latex.removesuffix(r"\ne 0").strip()
                                parsed_den = parse_math_expression(raw_den, real_vars=False)
                                if not parsed_den.parse_ok or not isinstance(parsed_den.sympy_obj, sp.Expr):
                                    return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                                                        ["Complex denominator is unresolved"], equivalence_mode=equivalence_mode)
                                denominators.append(parsed_den.sympy_obj)
                            poles = sp.solveset(_unify_symbol_by_name(sp.prod(denominators), symbol),
                                                symbol, domain=sp.S.Complexes)
                            if poles.has(sp.ConditionSet):
                                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                                                    ["Complex singularity set is unresolved"], equivalence_mode=equivalence_mode)
                            pole_sets.append(poles)
                        comparison = self._compare_sets(*pole_sets, equivalence_mode)
                        if comparison.status != VerificationEpistemicStatus.PROVED_CORRECT:
                            return comparison
                    elif {c.canonical_sexpr for c in denominator_guards[0]} != {c.canonical_sexpr for c in denominator_guards[1]}:
                        return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                                            ["Multivariate complex pole sets remain unresolved"], equivalence_mode=equivalence_mode)
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Complex algebraic/conjugate identity proved via Re+iIm decomposition"], equivalence_mode=equivalence_mode, domain="C")
            for idx_pt in range(6):
                subs_c = {s: complex(1.13 + 0.31 * k + 0.17 * idx_pt, 0.71 - 0.29 * k + 0.41 * idx_pt) for k, s in enumerate(syms_c)}
                va = _eval_mp(a, subs_c)
                vb = _eval_mp(b, subs_c)
                if va is not None and vb is not None and abs(va - vb) > max(tolerance, 1e-10 * max(1.0, abs(va), abs(vb))):
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Complex counterexample at {subs_c}: A={va}, B={vb}"],
                        equivalence_mode=equivalence_mode,
                        domain="C",
                        counterexample=f"{subs_c} -> {va} != {vb}",
                    )
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.3,
                ["Complex proof inconclusive"],
                equivalence_mode=equivalence_mode,
                domain="C",
                failure_reason=VerificationFailureReason.SYMBOLIC_DECIDABILITY_LIMIT,
            )

        # Uninterpreted function expressions (e.g. f(x), f'(x), h(3), f^{-1}(x))
        if (isinstance(a, sp.Basic) and a.has(AppliedUndef)) or (isinstance(b, sp.Basic) and b.has(AppliedUndef)):
            def _norm_prime_derivs(expr: Any) -> Any:
                if not isinstance(expr, sp.Basic):
                    return expr
                for u in list(expr.atoms(AppliedUndef)):
                    fn = u.func.__name__
                    if fn.endswith("_d") and len(fn) >= 3 and len(u.args) == 1 and isinstance(u.args[0], sp.Symbol):
                        expr = expr.xreplace({u: sp.Derivative(sp.Function(fn[:-2])(u.args[0]), u.args[0])})
                return expr

            a_n = _norm_prime_derivs(a)
            b_n = _norm_prime_derivs(b)
            diff_u = sp.expand((a_n - b_n).doit()) if isinstance(a_n - b_n, sp.Basic) else sp.expand(a_n - b_n)
            if diff_u == 0 or sp.together(diff_u) == 0:
                if {c.canonical_sexpr for c in conds_a} == {c.canonical_sexpr for c in conds_b}:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Symbolic identity over uninterpreted function terms proved"], equivalence_mode=equivalence_mode)
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Uninterpreted function terms match algebraically but domain constraints differ"], equivalence_mode=equivalence_mode)
            if not diff_u.has(AppliedUndef):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Non-zero scalar difference {diff_u}"], equivalence_mode=equivalence_mode, counterexample=str(diff_u))
            fa = {u.func.__name__ for u in (a_n.atoms(AppliedUndef) if isinstance(a_n, sp.Basic) else set())}
            fb = {u.func.__name__ for u in (b_n.atoms(AppliedUndef) if isinstance(b_n, sp.Basic) else set())}
            if fa == fb and fa:
                sub_f = {u: (u.args[0] ** 2 + 3 * u.args[0] + 1) if u.args else 1 for u in (a_n.atoms(AppliedUndef) | b_n.atoms(AppliedUndef))}
                witness_diff = sp.simplify((a_n - b_n).subs(sub_f).doit())
                if witness_diff != 0:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Not identically equal for general function {sorted(fa)}; falsified under model u^2+3u+1"],
                        equivalence_mode=equivalence_mode,
                        counterexample=f"Model u^2+3u+1 -> diff={witness_diff}",
                    )
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                ["Distinct or non-identically-equal uninterpreted function symbols cannot be universally equated or refuted"],
                equivalence_mode=equivalence_mode,
                failure_reason=VerificationFailureReason.UNINTERPRETED_SYMBOL_ABSTENTION,
            )

        check_domain = domain or (sp.Interval.open(0, sp.oo) if positive_assumptions else sp.S.Reals)
        free_syms = sorted((a.free_symbols | b.free_symbols), key=lambda s: s.name)

        # Cancellation can remove the last variable from the CAS expression.
        symbols_by_name = {s.name: s for s in free_syms}
        for constraint in (*conds_a, *conds_b):
            for name in constraint.variables:
                symbols_by_name.setdefault(name, sp.Symbol(name, real=True))
        free_syms = sorted(symbols_by_name.values(), key=lambda s: s.name)

        if any(r"\begin{cases}" in raw or expr.has(sp.Piecewise) for expr, raw in ((a, raw_a), (b, raw_b))):
            if len(free_syms) <= 1:
                sym = free_syms[0] if free_syms else sp.Symbol(var_name, real=True)
                pw_res = self._verify_piecewise_univariate(
                    ((a, raw_a, conds_a), (b, raw_b, conds_b)), sym, check_domain, equivalence_mode,
                )
                if pw_res is not None:
                    return pw_res
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                                ["Could not resolve every piecewise branch support"],
                                failure_reason=VerificationFailureReason.SYMBOLIC_DECIDABILITY_LIMIT)

        # Multivariate constraint conservation gate
        if len(free_syms) >= 2:
            mv_res = self._check_multivariate_cancelled_constraints(conds_a, conds_b, free_syms, a, b)
            if mv_res is not None:
                mv_res.equivalence_mode = equivalence_mode
                return mv_res

        # 1. Explicit + Pre-lowering Constraint Effective-Domain Gate on univariate real expressions
        da: sp.Set | None = None
        if len(free_syms) == 1:
            sym = free_syms[0]
            base_da = _real_domain(a, sym, check_domain)
            base_db = _real_domain(b, sym, check_domain)
            if conds_a or conds_b:
                c_dom_a = self._effective_domain_from_constraints(conds_a, sym, check_domain, include_explicit=True)
                c_dom_b = self._effective_domain_from_constraints(conds_b, sym, check_domain, include_explicit=True)
                if c_dom_a is None or c_dom_b is None:
                    return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Unresolved operator domain"])
                da = sp.Intersection(base_da, c_dom_a) if base_da is not None else c_dom_a
                db = sp.Intersection(base_db, c_dom_b) if base_db is not None else c_dom_b
            else:
                da, db = base_da, base_db
            if da is not None and db is not None and da != db:
                comparison = self._compare_sets(da, db, equivalence_mode)
                if comparison.status != VerificationEpistemicStatus.PROVED_CORRECT:
                    comparison.domain_checked = str(check_domain)
                    return comparison

            if da is sp.EmptySet and db is sp.EmptySet:
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0,
                                    ["Neither operand has a real evaluation point"], equivalence_mode=equivalence_mode)

        # 2. Constant / numeric fast path
        if not free_syms:
            try:
                diff_expr = sp.simplify(a - b)
                if diff_expr == 0:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Constant difference simplified to 0"], equivalence_mode=equivalence_mode)
                va = complex(a.evalf(50))
                vb = complex(b.evalf(50))
                if abs(va - vb) > tolerance:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Constant values differ: {va} vs {vb}"],
                        equivalence_mode=equivalence_mode,
                        counterexample=f"{va} != {vb}",
                    )
            except Exception as exc:
                return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.2, [f"Constant eval failed: {exc}"], equivalence_mode=equivalence_mode)

        # 3. High-precision numerical falsification before expensive symbolic proof
        valid_checks = 0
        eff_sym_dom = da if (len(free_syms) == 1 and da is not None) else check_domain
        if free_syms:
            pts = _pick_sample_points(eff_sym_dom or check_domain, count=16)
            for pt in pts:
                subs = {s: pt + 0.07 * idx for idx, s in enumerate(free_syms)}
                va = _eval_mp(a, subs)
                vb = _eval_mp(b, subs)
                if va is None or vb is None:
                    continue
                valid_checks += 1
                if abs(va - vb) > max(tolerance, 1e-12 * max(1.0, abs(va), abs(vb))):
                    exact = {s: sp.Rational(str(value)) for s, value in subs.items()}
                    if not all(eff_sym_dom.contains(value) is sp.true for value in exact.values()):
                        continue
                    residual = sp.simplify((a - b).subs(exact))
                    if residual.is_finite is not True or residual.is_zero is not False:
                        continue
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Exact residual at {exact}: {residual}"],
                        equivalence_mode=equivalence_mode,
                        domain=str(eff_sym_dom),
                        counterexample=f"{exact} -> residual={residual}",
                    )

        # 4. Symbolic zero-equivalence proof (domain-refined symbols + fast expand/trigsimp/logcombine)
        try:
            diff = a - b
            ref_dom = eff_sym_dom or check_domain
            is_pos = positive_assumptions or ref_dom == sp.Interval.open(0, sp.oo) or (isinstance(ref_dom, sp.Interval) and ref_dom.start > 0) or (isinstance(ref_dom, sp.Interval) and ref_dom.start == 0 and ref_dom.left_open)
            is_nonneg = isinstance(ref_dom, sp.Interval) and ref_dom.start >= 0 and not is_pos
            is_neg = isinstance(ref_dom, sp.Interval) and (ref_dom.end < 0 or (ref_dom.end == 0 and ref_dom.right_open))
            is_nonpos = isinstance(ref_dom, sp.Interval) and ref_dom.end <= 0 and not is_neg
            if (
                len(free_syms) == 1
                and isinstance(ref_dom, sp.Interval)
                and ref_dom.end is sp.oo
                and ref_dom.start.is_finite is True
                and ref_dom.start != 0
            ):
                p_var = sp.Symbol("_mie_pos_", positive=True) if ref_dom.left_open else sp.Symbol("_mie_nn_", nonnegative=True)
                diff = diff.subs({free_syms[0]: ref_dom.start + p_var})
                if diff.has(sp.log):
                    diff = sp.logcombine(sp.expand_log(diff))
            elif (
                len(free_syms) == 1
                and isinstance(ref_dom, sp.Interval)
                and ref_dom.start is sp.S.NegativeInfinity
                and ref_dom.end.is_finite is True
                and ref_dom.end != 0
            ):
                p_var = sp.Symbol("_mie_pos_", positive=True) if ref_dom.right_open else sp.Symbol("_mie_nn_", nonnegative=True)
                diff = diff.subs({free_syms[0]: ref_dom.end - p_var})
                if diff.has(sp.log):
                    diff = sp.logcombine(sp.expand_log(diff))
            elif is_pos:
                diff = diff.subs({s: sp.Symbol(s.name, positive=True) for s in free_syms})
                if diff.has(sp.log):
                    diff = sp.logcombine(sp.expand_log(diff))
            elif is_nonneg:
                diff = diff.subs({s: sp.Symbol(s.name, nonnegative=True) for s in free_syms})
            elif is_neg:
                diff = diff.subs({s: sp.Symbol(s.name, negative=True) for s in free_syms})
            elif is_nonpos:
                diff = diff.subs({s: sp.Symbol(s.name, nonpositive=True) for s in free_syms})
            elif ref_dom.contains(sp.Integer(0)) is sp.false:
                diff = diff.subs({s: sp.Symbol(s.name, real=True, nonzero=True) for s in free_syms})
            if sp.expand(diff) == 0:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Symbolic expand(A - B) == 0"], equivalence_mode=equivalence_mode, domain=str(ref_dom))
            if diff.has(sp.sin, sp.cos, sp.tan, sp.sec, sp.csc, sp.cot):
                if sp.trigsimp(diff) == 0:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Symbolic trigsimp(A - B) == 0"], equivalence_mode=equivalence_mode, domain=str(ref_dom))
            simp = sp.simplify(diff)
            if simp == 0:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Symbolic simplify(A - B) == 0"], equivalence_mode=equivalence_mode, domain=str(ref_dom))
        except Exception:
            pass

        # Symbolic check inconclusive: NEVER upgrade numerical agreement to PROVED_CORRECT
        if free_syms and valid_checks >= 8:
            return self._result(
                VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
                0.75,
                [f"Matched at {valid_checks} 50-digit interior sample points; symbolic proof did not close"],
                equivalence_mode=equivalence_mode,
                domain=str(eff_sym_dom),
            )
        return self._result(
            VerificationEpistemicStatus.UNVERIFIABLE,
            0.2,
            ["Insufficient valid sample points and symbolic simplification inconclusive"],
            equivalence_mode=equivalence_mode,
            domain=str(eff_sym_dom),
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
        from mie.math_semantic.parser import parse_to_canonical_ir

        ir_eq = parse_to_canonical_ir(equation_or_ineq_raw, provenance="verify_solution_set:eq", real_vars=not complex_domain)
        pe = parse_math_expression(equation_or_ineq_raw, real_vars=not complex_domain)
        pc = parse_math_expression(candidate_set_raw, real_vars=not complex_domain)
        if not pe.parse_ok or not pc.parse_ok:
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"Parse error: {pe.error or pc.error}"],
                equivalence_mode=ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE,
            )
        x = sp.Symbol(var_name) if complex_domain else sp.Symbol(var_name, real=True)
        eq_obj = _unify_symbol_by_name(pe.sympy_obj, x)
        dom: sp.Set = sp.S.Complexes if complex_domain else sp.S.Reals
        if domain_raw:
            d_parsed = self._parse_domain_spec(domain_raw)
            if d_parsed is not None:
                dom = d_parsed
            else:
                pd = parse_math_expression(domain_raw)
                if not pd.parse_ok or not isinstance(pd.sympy_obj, sp.Set):
                    return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Unresolved requested domain"])
                dom = pd.sympy_obj
        if ir_eq.parse_ok and ir_eq.constraints:
            dom = self._effective_domain_from_constraints(ir_eq.constraints, x, dom, include_explicit=True)

        if dom is None:
            return self._result(VerificationEpistemicStatus.UNVERIFIABLE, 0.0, ["Incomplete solution constraints"])
        expected = self._to_solution_set(eq_obj, x, dom)
        if expected is None:
            try:
                expected = sp.solveset(eq_obj, x, domain=dom)
            except Exception as exc:
                return self._result(
                    VerificationEpistemicStatus.UNVERIFIABLE,
                    0.1,
                    [f"solveset failed: {exc}"],
                    equivalence_mode=ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE,
                )

        cand = pc.sympy_obj
        if not isinstance(cand, sp.Set):
            cand = sp.FiniteSet(cand) if not isinstance(cand, (list, tuple)) else sp.FiniteSet(*cand)

        if isinstance(expected, sp.ConditionSet):
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.3,
                [f"Equation yielded symbolic ConditionSet: {expected}"],
                equivalence_mode=ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE,
                domain=str(dom),
                computed=str(expected),
            )

        result = self._compare_sets(expected, cand, ProofEquivalenceMode.SOLUTION_SET_EQUIVALENCE)
        result.domain_checked = str(dom)
        result.computed_value = str(expected)
        result.constraints_checked = [f"{c.kind.value}:{c.condition_latex}" for c in ir_eq.constraints]
        return result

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

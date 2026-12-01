"""Symbolic & numerical mathematical verification engine with 4-valued epistemic output."""

from __future__ import annotations

import math
import re
import time
from enum import StrEnum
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
    parse_math_expression,
)

if TYPE_CHECKING:
    from mie.math_semantic.ir import CanonicalMathIR

mpmath.mp.dps = 50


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
    proof_trace: list[str] = Field(default_factory=list)
    domain_checked: str = "unspecified"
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


class MathVerificationEngine:
    """Domain-aware symbolic + high-precision numerical mathematical verifier."""

    def _result(
        self,
        status: VerificationEpistemicStatus,
        confidence: float,
        trace: list[str],
        *,
        domain: str = "R",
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
            proof_trace=trace,
            domain_checked=domain,
            failure_reason=failure_reason,
            counterexample=counterexample,
            computed_value=computed,
        )

    @staticmethod
    def _parse_domain_spec(domain_str: str) -> sp.Set | None:
        if not domain_str or not domain_str.strip():
            return None
        ds = domain_str.strip()
        if re.search(r"\\mathbb\s*\{\s*C\s*\}|\\in\s*C\b", ds):
            return sp.S.Complexes
        d_s = _parse_number_set(ds)
        if d_s is not None:
            return d_s
        try:
            cond = _parse_condition(ds)
            if isinstance(cond, sp.Contains) and isinstance(cond.args[1], sp.Set):
                return cond.args[1]
            if cond is True or cond is sp.S.true:
                return sp.S.Reals
            if hasattr(cond, "as_set"):
                as_s = cond.as_set()
                return sp.S.Reals if as_s is sp.S.UniversalSet else as_s
        except Exception:
            pass
        return None

    @staticmethod
    def _to_solution_set(obj: Any, target_var: sp.Symbol, dom: sp.Set) -> sp.Set | None:
        eff_dom = sp.S.Reals if dom is sp.S.UniversalSet else dom
        if obj is True or obj is sp.S.true:
            return eff_dom
        if obj is False or obj is sp.S.false:
            return sp.EmptySet
        if isinstance(obj, sp.ConditionSet):
            try:
                base = sp.Intersection(obj.base_set, eff_dom)
                if isinstance(obj.condition, sp.Ne):
                    eq_s = sp.solveset(sp.Eq(obj.condition.lhs.subs(obj.sym, target_var), obj.condition.rhs.subs(obj.sym, target_var)), target_var, domain=base)
                    return sp.Complement(base, eq_s)
                if isinstance(obj.condition, (Relational, sp.And, sp.Or)):
                    cond_sub = obj.condition.subs(obj.sym, target_var)
                    if isinstance(cond_sub, (sp.And, sp.Or)):
                        return sp.Intersection(base, cond_sub.as_set())
                    return sp.solveset(cond_sub, target_var, domain=base)
                return obj.as_set()
            except Exception:
                return obj
        if isinstance(obj, sp.Set):
            return sp.S.Reals if obj is sp.S.UniversalSet else obj
        if isinstance(obj, sp.Contains) and isinstance(obj.args[1], sp.Set):
            return obj.args[1]
        if isinstance(obj, (Relational, sp.And, sp.Or)):
            try:
                syms = sorted(obj.free_symbols, key=lambda s: s.name)
                v = syms[0] if len(syms) == 1 else target_var
                if isinstance(obj, sp.Ne):
                    eq_sol = sp.solveset(sp.Eq(obj.lhs, obj.rhs), v, domain=eff_dom)
                    return sp.Complement(eff_dom, eq_sol)
                if isinstance(obj, (sp.And, sp.Or)) and len(syms) <= 1:
                    return sp.Intersection(eff_dom, obj.subs(v, target_var).as_set())
                return sp.solveset(obj, v, domain=eff_dom)
            except Exception:
                return None
        return None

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
        """Typed IR proof router separating syntax/IR readiness from domain, type, and CAS checks."""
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
                failure_reason=fr,
            )

        if ir_a.kind.value in ("probability_stat_obj", "proof_obligation", "multipart_dependency") or ir_b.kind.value in ("probability_stat_obj", "proof_obligation", "multipart_dependency"):
            if ir_a.structural_hash == ir_b.structural_hash and ir_a.canonical_sexpr == ir_b.canonical_sexpr:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Identical typed {ir_a.kind.value} IR AST"])
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"Object kind {ir_a.kind.value} / {ir_b.kind.value} requires specialized probability/proof deduction"],
                failure_reason=VerificationFailureReason.NON_EVALUATABLE_OBJECT,
            )

        if ir_a.metadata.get("continuation_fragment") or ir_b.metadata.get("continuation_fragment"):
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                ["Incomplete continuation fragment (= rhs) lacks LHS context"],
                failure_reason=VerificationFailureReason.INCOMPLETE_MATH_IR,
            )

        dom_a = self._parse_domain_spec(ir_a.domain_str)
        dom_b = self._parse_domain_spec(ir_b.domain_str)
        if dom_a is not None and dom_b is not None and dom_a != dom_b:
            try:
                if dom_a.symmetric_difference(dom_b) is not sp.EmptySet:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Explicit domain mismatch: D(A)={dom_a} vs D(B)={dom_b}"],
                        domain=f"{dom_a} vs {dom_b}",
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
                    domain=str(present),
                    counterexample=f"Domain difference vs {present}",
                )

        eff_domain = domain or dom_a or dom_b
        is_complex = (
            ir_a.value_type.value == "complex_scalar"
            or ir_b.value_type.value == "complex_scalar"
            or "complex" in ir_a.assumptions
            or "complex" in ir_b.assumptions
            or eff_domain == sp.S.Complexes
        )
        # Re-use direct SymPy AST evaluation on pure cleaned_latex (never polluted by sympy strings)
        res = self._verify_sympy_strs(
            ir_a.cleaned_latex or ir_a.raw_input,
            ir_b.cleaned_latex or ir_b.raw_input,
            var_name=var_name,
            domain=eff_domain,
            positive_assumptions=positive_assumptions,
            complex_mode=is_complex,
            tolerance=tolerance,
        )
        # Fast fallback when non-scalar typed ASTs (FunctionSignature, MappingTransform) match identically
        if res.status == VerificationEpistemicStatus.UNVERIFIABLE and ir_a.canonical_sexpr == ir_b.canonical_sexpr and ir_a.domain_str == ir_b.domain_str:
            return self._result(
                VerificationEpistemicStatus.PROVED_CORRECT,
                1.0,
                [f"Identical typed CanonicalMathIR structure ({ir_a.value_type.value})"],
                domain=str(eff_domain or ir_a.domain_str or "R"),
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
    ) -> VerificationResult:
        try:
            pa = parse_math_expression(expr_a_raw, real_vars=not complex_mode)
            pb = parse_math_expression(expr_b_raw, real_vars=not complex_mode)
        except UnsafeMathInputError as exc:
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"Sandbox blocked: {exc}"],
                failure_reason=VerificationFailureReason.SANDBOX_BLOCKED,
            )
        if not pa.parse_ok or not pb.parse_ok:
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                [f"Parse failure: A={pa.error}, B={pb.error}"],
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
        )

    @staticmethod
    def _recover_cancelled_log_domain(raw_str: str, sym: sp.Symbol, base_dom: sp.Set, cur_dom: sp.Set | None) -> sp.Set | None:
        if not raw_str or cur_dom is None:
            return cur_dom
        out = cur_dom
        for inner in re.findall(r"e\s*\^\s*\{?\s*(?:\\ln|\\log(?:_\{?e\}?)?)\s*\(([^()]+)\)", raw_str):
            pm_i = parse_math_expression(inner, real_vars=True)
            if pm_i.parse_ok and isinstance(pm_i.sympy_obj, sp.Basic) and pm_i.sympy_obj.free_symbols <= {sym}:
                try:
                    pos_set = sp.solveset(pm_i.sympy_obj > 0, sym, domain=base_dom)
                    if isinstance(pos_set, sp.Set):
                        out = sp.Intersection(out, pos_set)
                except Exception:
                    pass
        # Recover poles from denominators that SymPy auto-cancelled during parse_expr (e.g. x(x-3)/(x-3))
        from mie.math_engine.latex_parser import _extract_balanced_group

        frac_s = raw_str.replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac")
        pos = 0
        while True:
            idx = frac_s.find(r"\frac", pos)
            if idx == -1:
                break
            g1 = _extract_balanced_group(frac_s, idx + 5)
            if g1 is None:
                break
            _, p1 = g1
            g2 = _extract_balanced_group(frac_s, p1)
            if g2 is None:
                break
            den_raw, pos = g2
            pm_d = parse_math_expression(den_raw, real_vars=True)
            if pm_d.parse_ok and isinstance(pm_d.sympy_obj, sp.Basic) and sym in pm_d.sympy_obj.free_symbols and pm_d.sympy_obj.free_symbols <= {sym}:
                try:
                    zeros = sp.solveset(sp.Eq(pm_d.sympy_obj, 0), sym, domain=base_dom)
                    if isinstance(zeros, sp.Set) and zeros is not sp.EmptySet and not isinstance(zeros, sp.ConditionSet):
                        out = sp.Complement(out, zeros)
                except Exception:
                    pass
        return out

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
    ) -> VerificationResult:
        # Matrices
        if isinstance(a, sp.MatrixBase) or isinstance(b, sp.MatrixBase):
            if not (isinstance(a, sp.MatrixBase) and isinstance(b, sp.MatrixBase)):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Type mismatch: matrix vs scalar"])
            if a.shape != b.shape:
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Shape mismatch: {a.shape} vs {b.shape}"])
            diff = sp.simplify(a - b)
            if diff.is_zero_matrix:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Matrix difference simplified to zero matrix"])
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Matrix diff non-zero: {diff}"])

        # Unify Set / Interval / Contains / ConditionSet / Inequality comparisons
        dom_rel = domain or (sp.S.Complexes if complex_mode else sp.S.Reals)
        target_sym = sp.Symbol(var_name, real=not complex_mode)
        is_set_like_a = isinstance(a, (sp.Set, sp.Contains, sp.ConditionSet))
        is_set_like_b = isinstance(b, (sp.Set, sp.Contains, sp.ConditionSet))
        if is_set_like_a or is_set_like_b:
            sa = self._to_solution_set(a, target_sym, dom_rel)
            sb = self._to_solution_set(b, target_sym, dom_rel)
            if isinstance(sa, sp.Set) and isinstance(sb, sp.Set) and not isinstance(sa, sp.ConditionSet) and not isinstance(sb, sp.ConditionSet):
                sym_eq = sa.symmetric_difference(sb)
                if sym_eq is sp.EmptySet:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Sets/domains proved identical: {sa}"], domain=str(dom_rel))
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Set/domain mismatch: {sa} vs {sb}"], domain=str(dom_rel), counterexample=str(sym_eq))
            if (is_set_like_a and not isinstance(b, (sp.Set, sp.Contains, sp.ConditionSet, Relational, sp.And, sp.Or))) or (
                is_set_like_b and not isinstance(a, (sp.Set, sp.Contains, sp.ConditionSet, Relational, sp.And, sp.Or))
            ):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Type mismatch: set/interval vs scalar expression"])

        rel_types = (Relational, sp.And, sp.Or, sp.logic.boolalg.BooleanAtom)
        if isinstance(a, rel_types) or isinstance(b, rel_types):
            if isinstance(a, rel_types) and isinstance(b, rel_types):
                if a == b:
                    return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Symbolic relationals identical: {a}"])
                syms_a = a.free_symbols if isinstance(a, sp.Basic) else set()
                syms_b = b.free_symbols if isinstance(b, sp.Basic) else set()
                rel_syms = sorted(syms_a | syms_b, key=lambda s: s.name)
                if len(rel_syms) <= 1:
                    t_v = rel_syms[0] if rel_syms else target_sym
                    sa = self._to_solution_set(a, t_v, dom_rel)
                    sb = self._to_solution_set(b, t_v, dom_rel)
                    if isinstance(sa, sp.Set) and isinstance(sb, sp.Set) and not isinstance(sa, sp.ConditionSet) and not isinstance(sb, sp.ConditionSet):
                        if sa.symmetric_difference(sb) is sp.EmptySet:
                            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Relational solution sets equal: {sa}"], domain=str(dom_rel))
                        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Relational solution sets differ: {sa} vs {sb}"], domain=str(dom_rel), counterexample=f"{sa} != {sb}")
                if isinstance(a, sp.Eq) and isinstance(b, sp.Eq):
                    try:
                        da_eq = sp.simplify(a.lhs - a.rhs)
                        db_eq = sp.simplify(b.lhs - b.rhs)
                        _, den_a = sp.fraction(sp.together(a.lhs - a.rhs))
                        _, den_b = sp.fraction(sp.together(b.lhs - b.rhs))
                        if db_eq != 0 and sp.simplify(den_a - den_b) == 0:
                            ratio = sp.simplify(da_eq / db_eq)
                            if ratio.is_constant() and ratio != 0:
                                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, [f"Equations proved scalar-equivalent (ratio={ratio})"])
                    except Exception:
                        pass
                return self._result(
                    VerificationEpistemicStatus.UNVERIFIABLE,
                    0.2,
                    ["Relational equivalence could not be proved symbolically"],
                    failure_reason=VerificationFailureReason.SYMBOLIC_DECIDABILITY_LIMIT,
                )
            return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Relational vs non-relational mismatch"])

        if isinstance(a, tuple) or isinstance(b, tuple):
            if not (isinstance(a, tuple) and isinstance(b, tuple)) or len(a) != len(b):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, ["Tuple structure mismatch"])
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
                                tuple_dom = cs
            for i, (ca, cb) in enumerate(zip(a, b, strict=True)):
                if ca == cb:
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
                                counterexample=f"{ca.args[1]} != {cb.args[1]}",
                            )
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Tuple domain/set coordinate {i} differs: {ca} vs {cb}"],
                    )
                sub_res = self._verify_sympy_objs(
                    ca,
                    cb,
                    var_name=var_name,
                    domain=tuple_dom,
                    positive_assumptions=positive_assumptions,
                    complex_mode=(tuple_dom == sp.S.Complexes),
                    tolerance=tolerance,
                )
                if sub_res.status != VerificationEpistemicStatus.PROVED_CORRECT:
                    return sub_res
            return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["All tuple coordinates proved equivalent"])

        # Bound-variable alpha-normalized Integral / Sum comparison
        if (isinstance(a, sp.Basic) and a.has(sp.Integral)) or (isinstance(b, sp.Basic) and b.has(sp.Integral)):
            dummy = sp.Dummy("tau")
            def _alpha_int(expr: Any) -> Any:
                if not isinstance(expr, sp.Basic):
                    return expr
                for it in list(expr.atoms(sp.Integral)):
                    sub_m = {lim[0]: dummy for lim in it.limits if lim and isinstance(lim[0], sp.Symbol)}
                    if sub_m:
                        new_it = sp.Integral(it.function.subs(sub_m), *[(dummy, *lim[1:]) for lim in it.limits])
                        expr = expr.xreplace({it: new_it})
                return expr
            na, nb = _alpha_int(a), _alpha_int(b)
            if sp.simplify(na - nb) == 0:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Integrals proved identical after alpha-normalizing bound variables"])
            # Evaluate if definite numeric bounds allow falsification
            try:
                ea, eb = na.doit(), nb.doit()
                if not ea.has(sp.Integral) and not eb.has(sp.Integral):
                    a, b = ea, eb
                else:
                    if isinstance(na, sp.Integral) and isinstance(nb, sp.Integral) and na.limits != nb.limits:
                        # Check swapped limits or differing limits
                        return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Integral bounds/structure differ: {na.limits} vs {nb.limits}"], counterexample=f"{na.limits} != {nb.limits}")
            except Exception:
                pass

        # Explicit complex arithmetic & conjugate verification
        if complex_mode or (isinstance(a, sp.Basic) and a.has(sp.I, sp.conjugate, sp.arg, sp.re, sp.im)) or (isinstance(b, sp.Basic) and b.has(sp.I, sp.conjugate, sp.arg, sp.re, sp.im)):
            syms_c = sorted((a.free_symbols | b.free_symbols), key=lambda s: s.name)
            rep_map = {
                s: sp.Symbol(f"_re_{s.name}", real=True) + sp.I * sp.Symbol(f"_im_{s.name}", real=True)
                for s in syms_c
                if not s.is_real
            }
            diff_c = sp.expand_complex((a - b).subs(rep_map))
            if sp.simplify(diff_c) == 0:
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Complex algebraic/conjugate identity proved via Re+iIm decomposition"], domain="C")
            # Sample complex grid
            for idx_pt in range(6):
                subs_c = {s: complex(1.13 + 0.31 * k + 0.17 * idx_pt, 0.71 - 0.29 * k + 0.41 * idx_pt) for k, s in enumerate(syms_c)}
                va = _eval_mp(a, subs_c)
                vb = _eval_mp(b, subs_c)
                if va is not None and vb is not None and abs(va - vb) > max(tolerance, 1e-10 * max(1.0, abs(va), abs(vb))):
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Complex counterexample at {subs_c}: A={va}, B={vb}"],
                        domain="C",
                        counterexample=f"{subs_c} -> {va} != {vb}",
                    )
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.3,
                ["Complex proof inconclusive"],
                domain="C",
                failure_reason=VerificationFailureReason.SYMBOLIC_DECIDABILITY_LIMIT,
            )

        # Uninterpreted function expressions (e.g. f(x), f'(x), h(3))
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
                return self._result(VerificationEpistemicStatus.PROVED_CORRECT, 1.0, ["Symbolic identity over uninterpreted function terms proved"])
            if not diff_u.has(AppliedUndef):
                return self._result(VerificationEpistemicStatus.PROVED_INCORRECT, 1.0, [f"Non-zero scalar difference {diff_u}"], counterexample=str(diff_u))
            fa = {u.func.__name__ for u in (a_n.atoms(AppliedUndef) if isinstance(a_n, sp.Basic) else set())}
            fb = {u.func.__name__ for u in (b_n.atoms(AppliedUndef) if isinstance(b_n, sp.Basic) else set())}
            if fa == fb and fa:
                # Test same-symbol identity under concrete non-linear model f(u) = u^2 + 3u + 1
                sub_f = {u: (u.args[0] ** 2 + 3 * u.args[0] + 1) if u.args else 1 for u in (a_n.atoms(AppliedUndef) | b_n.atoms(AppliedUndef))}
                witness_diff = sp.simplify((a_n - b_n).subs(sub_f).doit())
                if witness_diff != 0:
                    return self._result(
                        VerificationEpistemicStatus.PROVED_INCORRECT,
                        1.0,
                        [f"Not identically equal for general function {sorted(fa)}; falsified under model u^2+3u+1"],
                        counterexample=f"Model u^2+3u+1 -> diff={witness_diff}",
                    )
            return self._result(
                VerificationEpistemicStatus.UNVERIFIABLE,
                0.0,
                ["Distinct or non-identically-equal uninterpreted function symbols cannot be universally equated or refuted"],
                failure_reason=VerificationFailureReason.UNINTERPRETED_SYMBOL_ABSTENTION,
            )

        check_domain = domain or (sp.Interval.open(0, sp.oo) if positive_assumptions else sp.S.Reals)

        # 1. Explicit domain comparison on univariate real expressions (fast & handles cancelled exp(ln(x)) + ImageSet)
        free_syms = sorted((a.free_symbols | b.free_symbols), key=lambda s: s.name)
        da: sp.Set | None = None
        if len(free_syms) == 1:
            sym = free_syms[0]
            da = self._recover_cancelled_log_domain(raw_a, sym, check_domain, _real_domain(a, sym, check_domain))
            db = self._recover_cancelled_log_domain(raw_b, sym, check_domain, _real_domain(b, sym, check_domain))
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

        # 4. Symbolic zero-equivalence proof (domain-refined symbols + fast expand/trigsimp/logcombine)
        try:
            diff = a - b
            if positive_assumptions or check_domain == sp.Interval.open(0, sp.oo):
                diff = diff.subs({s: sp.Symbol(s.name, positive=True) for s in free_syms})
                if diff.has(sp.log):
                    diff = sp.logcombine(diff, force=True)
            elif check_domain == sp.Interval(0, sp.oo):
                diff = diff.subs({s: sp.Symbol(s.name, nonnegative=True) for s in free_syms})
            elif check_domain == sp.Interval.open(-sp.oo, 0):
                diff = diff.subs({s: sp.Symbol(s.name, negative=True) for s in free_syms})
            elif check_domain == sp.Interval(-sp.oo, 0):
                diff = diff.subs({s: sp.Symbol(s.name, nonpositive=True) for s in free_syms})
            elif check_domain.contains(sp.Integer(0)) is sp.false:
                diff = diff.subs({s: sp.Symbol(s.name, real=True, nonzero=True) for s in free_syms})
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

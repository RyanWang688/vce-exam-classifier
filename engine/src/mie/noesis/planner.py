"""Phase VII NOESIS: Goal-Directed Compositional Mathematical Cognitive Planner."""

from __future__ import annotations

import math
import re
import time
from typing import Any

import sympy as sp
from scipy import stats as scipy_stats
from sympy.core.function import AppliedUndef

from mie.data.schemas import QuestionType, VerificationEpistemicStatus
from mie.math_engine.latex_parser import extract_latex_blocks, parse_math_expression
from mie.math_engine.verifier import MathVerificationEngine
from mie.noesis.certifier import (
    IndependentProofCertifier,
    _satisfies_real_domain,
    has_unevaluated_cas,
)
from mie.noesis.compiler import SemanticProblemCompiler, _strip_tex
from mie.noesis.graph import (
    CognitionState,
    MathCognitionGraph,
    MathObligation,
    ObligationKind,
    PiecewiseBranch,
    ProofCertificate,
)
from mie.reasoning.ir import (
    GoalKind,
    ReasoningStep,
    SolvedPartResult,
    SolverInputQuestion,
)
from mie.sapience.reasoner import SapienceReasoner
from mie.sapience.world_model import (
    AnonymousStudentProblem,
    DerivedFact,
    SapienceSolveResult,
    VisualMathEvidence,
)


def _to_goal_kind(tag: str) -> GoalKind:
    try:
        return GoalKind(tag)
    except ValueError:
        return GoalKind.EVAL_EXPRESSION


def _parse_expr(latex_str: str) -> sp.Basic | None:
    s = _strip_tex(latex_str)
    if not s or r"\begin{cases}" in s:
        return None
    pm = parse_math_expression(s)
    if pm.parse_ok and isinstance(pm.sympy_obj, sp.Basic):
        return pm.sympy_obj
    return None


def _safe_float(expr: sp.Basic | None) -> float | None:
    if expr is None:
        return None
    if getattr(expr, "free_symbols", None):
        return None
    try:
        c = complex(expr.evalf())
        if abs(c.imag) < 1e-8 and math.isfinite(c.real):
            return float(c.real)
    except Exception:
        return None
    return None


def _parse_bound(bound_str: str) -> sp.Basic | None:
    s = _strip_tex(bound_str)
    if not s:
        return None
    if s in (r"\infty", "oo", "+\\infty", "inf"):
        return sp.oo
    if s in (r"-\infty", "-oo", "-inf"):
        return -sp.oo
    return _parse_expr(s)


def _pick_var(expr: sp.Basic, preferred: str = "x") -> sp.Symbol:
    syms = sorted(expr.free_symbols, key=lambda s: s.name)
    for s in syms:
        if s.name == preferred:
            return s
    for s in syms:
        if s.name in ("x", "t", "u", "z", "n"):
            return s
    return sp.Symbol(preferred, real=True)


def _apply_bindings(expr: sp.Basic, bindings: dict[str, str]) -> sp.Basic:
    out = expr
    if not bindings:
        return out
    sym_by_name = {s.name: s for s in out.free_symbols}
    for k, v_ltx in bindings.items():
        if k in sym_by_name:
            v_obj = _parse_expr(v_ltx)
            if v_obj is not None:
                out = out.subs(sym_by_name[k], v_obj)
    return out


def _format_roots_latex(roots: list[sp.Basic], var_name: str = "x") -> str:
    if not roots:
        return ""
    if len(roots) == 1:
        return f"{var_name} = {sp.latex(roots[0])}"
    return f"{var_name} = " + ", ".join(sp.latex(r) for r in roots)


def _match_mc_option(candidate_latex: str, candidate_num: float | None, options: list[str]) -> str | None:
    """Match a verified derived mathematical result against MC choices (A..E) without guessing."""
    if not options:
        return None
    cand_obj = _parse_expr(candidate_latex)
    cand_norm = _strip_tex(candidate_latex).replace("\\{", "{").replace("\\}", "}").replace(" ", "")

    letters = "ABCDEFGHIJ"
    for idx, opt in enumerate(options):
        opt_clean = _strip_tex(opt)
        if opt_clean.replace("\\{", "{").replace("\\}", "}").replace(" ", "") == cand_norm:
            return letters[idx] if idx < len(letters) else str(idx + 1)
        opt_obj = _parse_expr(opt_clean)
        if cand_obj is not None and opt_obj is not None:
            try:
                if sp.simplify(cand_obj - opt_obj) == 0:
                    return letters[idx] if idx < len(letters) else str(idx + 1)
            except Exception:
                pass
            if isinstance(opt_obj, sp.Equality) and not isinstance(cand_obj, sp.Equality):
                try:
                    if sp.simplify(opt_obj.rhs - cand_obj) == 0 or sp.simplify(opt_obj.lhs - opt_obj.rhs - cand_obj) == 0:
                        return letters[idx] if idx < len(letters) else str(idx + 1)
                except Exception:
                    pass
            elif isinstance(cand_obj, sp.Equality) and isinstance(opt_obj, sp.Equality):
                try:
                    if sp.simplify((cand_obj.lhs - cand_obj.rhs) - (opt_obj.lhs - opt_obj.rhs)) == 0:
                        return letters[idx] if idx < len(letters) else str(idx + 1)
                    if sp.simplify((cand_obj.lhs - cand_obj.rhs) + (opt_obj.lhs - opt_obj.rhs)) == 0:
                        return letters[idx] if idx < len(letters) else str(idx + 1)
                except Exception:
                    pass

    if candidate_num is not None and math.isfinite(candidate_num):
        matched_indices: list[int] = []
        for idx, opt in enumerate(options):
            opt_clean = _strip_tex(opt)
            opt_obj = _parse_expr(opt_clean)
            if opt_obj is None:
                continue
            try:
                if isinstance(opt_obj, sp.Equality):
                    val = float(opt_obj.rhs.evalf())
                else:
                    val = float(opt_obj.evalf())
                tol = max(1e-4, 5e-3 * max(1.0, abs(candidate_num)))
                if abs(val - candidate_num) <= tol:
                    matched_indices.append(idx)
            except Exception:
                continue
        if len(matched_indices) == 1:
            idx = matched_indices[0]
            return letters[idx] if idx < len(letters) else str(idx + 1)
    return None


def _active_piecewise_segments(
    branches: list[PiecewiseBranch],
    bindings: dict[str, str],
    clip_lo: float | None = None,
    clip_hi: float | None = None,
) -> list[tuple[sp.Basic, float, float]]:
    """Convert non-trivial PiecewiseBranch records into numeric (expr, lo, hi) segments."""
    segs: list[tuple[sp.Basic, float, float]] = []
    for br in branches:
        if br.is_otherwise and br.expr_latex.strip() == "0":
            continue
        expr = _parse_expr(br.expr_latex)
        if expr is None:
            continue
        expr = _apply_bindings(expr, bindings)
        if br.lower is None or br.upper is None:
            continue
        lo_sp = _parse_bound(br.lower)
        hi_sp = _parse_bound(br.upper)
        if lo_sp is None or hi_sp is None:
            continue
        lo_f = -1e6 if lo_sp == -sp.oo else _safe_float(lo_sp)
        hi_f = 1e6 if hi_sp == sp.oo else _safe_float(hi_sp)
        if lo_f is None or hi_f is None:
            continue
        if clip_lo is not None:
            lo_f = max(lo_f, clip_lo)
        if clip_hi is not None:
            hi_f = min(hi_f, clip_hi)
        if hi_f > lo_f:
            segs.append((expr, lo_f, hi_f))
    return segs


def _extract_event_interval(ev_str: str, segs: list[tuple[sp.Basic, float, float]]) -> tuple[float, float] | None:
    if not segs:
        return None
    supp_lo = min(lo for _, lo, _ in segs)
    supp_hi = max(hi for _, _, hi in segs)
    s = ev_str.strip()
    m_ch = re.match(r"^([^<>\\]+?)\s*(?:\\le|\\leq|<=|<)\s*[a-zA-Z]\s*(?:\\le|\\leq|<=|<)\s*(.+)$", s)
    if m_ch:
        a = _safe_float(_parse_expr(m_ch.group(1)))
        b = _safe_float(_parse_expr(m_ch.group(2)))
        if a is not None and b is not None:
            return a, b
    m_gt = re.match(r"^[a-zA-Z]\s*(?:\\ge|\\geq|>=|>)\s*(.+)$", s)
    if m_gt:
        a = _safe_float(_parse_expr(m_gt.group(1)))
        if a is not None:
            return a, supp_hi
    m_lt = re.match(r"^[a-zA-Z]\s*(?:\\le|\\leq|<=|<)\s*(.+)$", s)
    if m_lt:
        b = _safe_float(_parse_expr(m_lt.group(1)))
        if b is not None:
            return supp_lo, b
    return None


def _integrate_segments_on(
    branches: list[PiecewiseBranch],
    var: sp.Symbol,
    bindings: dict[str, str],
    lo: float,
    hi: float,
) -> sp.Basic | None:
    clipped = _active_piecewise_segments(branches, bindings, clip_lo=lo, clip_hi=hi)
    if not clipped:
        return sp.Integer(0)
    total = sp.Integer(0)
    for expr, a, b in clipped:
        total += sp.integrate(expr, (var, sp.nsimplify(a), sp.nsimplify(b)))
    return None if has_unevaluated_cas(total) else sp.simplify(total)


def _solve_continuous_pdf(
    graph: MathCognitionGraph,
    obl: MathObligation,
    state: CognitionState,
    certifier: IndependentProofCertifier,
) -> tuple[SolvedPartResult | None, ProofCertificate | None]:
    pmodels = [pm for pm in graph.probability_models if pm.model_kind == "continuous_pdf"]
    if not pmodels:
        return None, None
    pm = pmodels[0]
    segs = _active_piecewise_segments(pm.branches, state.bindings_latex)
    if not segs:
        return None, None
    var = sp.Symbol((pm.variable or "x").lower())
    for expr, _, _ in segs:
        by_name = {s.name: s for s in expr.free_symbols}
        if "x" in by_name:
            var = by_name["x"]
            break
        if pm.variable and pm.variable.lower() in by_name:
            var = by_name[pm.variable.lower()]
            break

    p_low = obl.prompt_text.lower()
    free_params = sorted(
        {sym for expr, _, _ in segs for sym in expr.free_symbols if sym.name != var.name},
        key=lambda s: s.name,
    )
    if "value of" in p_low and free_params:
        param = free_params[0]
        total_int = sp.Integer(0)
        for seg_expr, lo_f, hi_f in segs:
            total_int += sp.integrate(seg_expr, (var, sp.nsimplify(lo_f), sp.nsimplify(hi_f)))
        if has_unevaluated_cas(total_int):
            return None, None
        sols = sp.solve(sp.Eq(total_int, 1), param)
        if len(sols) != 1:
            return None, None
        k_val = sols[0]
        state.bindings_latex[param.name] = sp.latex(k_val)
        sub_segs = [(expr.subs(param, k_val), lo_f, hi_f) for expr, lo_f, hi_f in segs]
        cert = certifier.certify_definite_integral(
            obl.obligation_id, None, var, None, None, sp.Integer(1), piecewise_segments=sub_segs
        )
        if not cert.passed:
            return None, cert
        ans_ltx = f"{param.name} = {sp.latex(k_val)}"
        num_v = _safe_float(k_val)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.CONTINUOUS_PDF_PARAM,
                status="solved_verified",
                answer_latex=ans_ltx,
                exact_latex=sp.latex(k_val),
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans_ltx, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="NormalizePDFSupport", formula_latex=ans_ltx)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                derived_bindings={param.name: sp.latex(k_val)},
            ),
            cert,
        )

    segs = _active_piecewise_segments(pm.branches, state.bindings_latex)
    if any(expr.free_symbols - {var} for expr, _, _ in segs):
        return None, None

    if "mean" in p_low or "expected" in p_low or "e(" in p_low:
        ev = sp.Integer(0)
        weighted_segs: list[tuple[sp.Basic, float, float]] = []
        for expr, lo_f, hi_f in segs:
            w_expr = var * expr
            weighted_segs.append((w_expr, lo_f, hi_f))
            ev += sp.integrate(w_expr, (var, sp.nsimplify(lo_f), sp.nsimplify(hi_f)))
        if has_unevaluated_cas(ev):
            return None, None
        cert = certifier.certify_definite_integral(
            obl.obligation_id, None, var, None, None, ev, piecewise_segments=weighted_segs
        )
        if not cert.passed:
            return None, cert
        num_v = float(ev.evalf())
        ans_ltx = sp.latex(sp.simplify(ev))
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.CONTINUOUS_PDF_PROB_OR_EV,
                status="solved_verified",
                answer_latex=ans_ltx,
                exact_latex=ans_ltx,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans_ltx, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="ComputeMean", formula_latex=f"E(X) = {ans_ltx}")],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    m_cond = re.search(r"\\Pr\s*\(\s*([^|()]+)\s*(?:\||\\mid)\s*([^()]+)\s*\)", obl.prompt_text)
    if m_cond:
        ev_a, ev_b = m_cond.group(1), m_cond.group(2)
        b_a = _extract_event_interval(ev_a, segs)
        b_b = _extract_event_interval(ev_b, segs)
        if b_a is None or b_b is None:
            return None, None
        lo_ab, hi_ab = max(b_a[0], b_b[0]), min(b_a[1], b_b[1])
        p_b = _integrate_segments_on(pm.branches, var, state.bindings_latex, b_b[0], b_b[1])
        p_ab = sp.Integer(0) if hi_ab <= lo_ab else _integrate_segments_on(pm.branches, var, state.bindings_latex, lo_ab, hi_ab)
        if p_b is None or p_ab is None or p_b == 0:
            return None, None
        prob = sp.simplify(p_ab / p_b)
        num_v = float(prob.evalf())
        cert = certifier.certify_probability_bounds(obl.obligation_id, num_v)
        if not cert.passed:
            return None, cert
        ans_ltx = sp.latex(prob)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.CONTINUOUS_PDF_PROB_OR_EV,
                status="solved_verified",
                answer_latex=ans_ltx,
                exact_latex=ans_ltx,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans_ltx, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="ConditionalPDFProb", formula_latex=ans_ltx)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    m_pr = re.search(r"\\Pr\s*\(\s*([^()]+)\s*\)", obl.prompt_text)
    if m_pr:
        iv = _extract_event_interval(m_pr.group(1), segs)
        if iv is None:
            return None, None
        clipped = _active_piecewise_segments(pm.branches, state.bindings_latex, clip_lo=iv[0], clip_hi=iv[1])
        val = sp.Integer(0)
        for seg_expr, lo_f, hi_f in clipped:
            val += sp.integrate(seg_expr, (var, sp.nsimplify(lo_f), sp.nsimplify(hi_f)))
        if has_unevaluated_cas(val):
            return None, None
        cert_int = certifier.certify_definite_integral(obl.obligation_id, None, var, None, None, val, piecewise_segments=clipped)
        if not cert_int.passed:
            return None, cert_int
        num_v = float(val.evalf())
        cert_p = certifier.certify_probability_bounds(obl.obligation_id, num_v)
        if not cert_p.passed:
            return None, cert_p
        ans_ltx = sp.latex(sp.simplify(val))
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.CONTINUOUS_PDF_PROB_OR_EV,
                status="solved_verified",
                answer_latex=ans_ltx,
                exact_latex=ans_ltx,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans_ltx, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="IntegratePDFInterval", formula_latex=f"\\Pr = {ans_ltx}")],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert_int,
        )
    return None, None


def _select_primary_rule(graph: MathCognitionGraph, obl: MathObligation, state: CognitionState) -> tuple[sp.Basic, sp.Symbol] | None:
    """Resolve part-local symbolic expression & variable FIRST before falling back to stem-defined functions."""
    candidates: list[str] = []
    # 1. Part-local definitions / expressions inside prompt_text take highest precedence
    m_req_fn = re.search(r"([a-zA-Z])\s*'\s*\(", obl.prompt_text)
    req_fn_name = m_req_fn.group(1) if m_req_fn else ""
    for blk in extract_latex_blocks(obl.prompt_text):
        clean = _strip_tex(blk)
        m_fn = re.match(r"^([a-zA-Z])\s*\(\s*[a-zA-Z]\s*\)\s*=\s*(.+)$", clean)
        if m_fn and len(m_fn.group(2)) > 1:
            candidates.insert(0, m_fn.group(2).split(",", 1)[0].strip())
        elif re.match(r"^y\s*=\s*(.+)$", clean):
            candidates.append(clean.split("=", 1)[1].split(",", 1)[0].strip())
        elif "=" not in clean:
            candidates.append(clean)

    # 2. Target expression from legacy goal if present in prompt or unambiguous
    if obl.target_expr_latex:
        candidates.append(obl.target_expr_latex)

    # 3. Stem-defined functions ONLY (ignore sibling sub-part functions to prevent cross-part leakage)
    stem_text = graph.problem.stem or ""
    stem_fns = [fn for fn in graph.functions if (not fn.branches) and (fn.rule_latex in stem_text or not graph.problem.parts)]
    if req_fn_name:
        for fn in stem_fns:
            if fn.name == req_fn_name:
                candidates.append(fn.rule_latex)
    for fn in stem_fns:
        if fn.rule_latex not in candidates:
            candidates.append(fn.rule_latex)

    if not graph.problem.parts:
        candidates.extend(graph.expressions)

    for c in candidates:
        c_clean = _strip_tex(c)
        if obl.kind in (ObligationKind.INDEFINITE_INTEGRAL, ObligationKind.DEFINITE_INTEGRAL, ObligationKind.DIFFERENTIATE):
            if len(c_clean) == 1 and c_clean.isalpha():
                continue
        expr = _parse_expr(c)
        if expr is not None and isinstance(expr, sp.Basic) and not isinstance(expr, sp.Equality):
            if isinstance(expr, sp.Integral):
                v_sym = expr.limits[0][0] if expr.limits and len(expr.limits[0]) >= 1 else sp.Symbol("x")
                return expr, v_sym
            expr = _apply_bindings(expr, state.bindings_latex)
            if not expr.free_symbols:
                continue
            return expr, _pick_var(expr)
    return None


def _solve_calculus_obligation(
    graph: MathCognitionGraph,
    obl: MathObligation,
    state: CognitionState,
    certifier: IndependentProofCertifier,
) -> tuple[SolvedPartResult | None, ProofCertificate | None]:
    sel = _select_primary_rule(graph, obl, state)
    if sel is None:
        return None, None
    expr, var = sel
    extra_syms = expr.free_symbols - {var}

    if obl.kind == ObligationKind.DIFFERENTIATE:
        deriv = sp.simplify(sp.diff(expr, var))
        cert = certifier.certify_derivative(obl.obligation_id, expr, var, deriv)
        if not cert.passed:
            return None, cert
        ans = sp.latex(deriv)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.DIFFERENTIATE,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="Differentiate", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.EVAL_DERIVATIVE_AT:
        if extra_syms or not obl.eval_point:
            return None, None
        pt = _parse_expr(obl.eval_point)
        if pt is None:
            return None, None
        deriv = sp.diff(expr, var)
        cert = certifier.certify_derivative(obl.obligation_id, expr, var, deriv)
        if not cert.passed:
            return None, cert
        val = sp.simplify(deriv.subs(var, pt))
        if has_unevaluated_cas(val):
            return None, None
        num_v = float(val.evalf())
        ans = sp.latex(val)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.EVAL_DERIVATIVE_AT,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="EvaluateDerivative", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind in (ObligationKind.TANGENT_LINE, ObligationKind.NORMAL_LINE):
        if extra_syms:
            return None, None
        pt_str = obl.eval_point
        if not pt_str and "y-axis" in obl.prompt_text.lower():
            pt_str = "0"
        if not pt_str:
            m_pt = re.search(r"\(\s*([-+]?\d+(?:/\d+)?)\s*,", obl.prompt_text)
            if m_pt:
                pt_str = m_pt.group(1)
        if not pt_str:
            return None, None
        x0 = _parse_expr(pt_str)
        if x0 is None:
            return None, None
        deriv = sp.diff(expr, var)
        cert = certifier.certify_derivative(obl.obligation_id, expr, var, deriv)
        if not cert.passed:
            return None, cert
        y0 = sp.simplify(expr.subs(var, x0))
        m_tan = sp.simplify(deriv.subs(var, x0))
        if has_unevaluated_cas(y0) or has_unevaluated_cas(m_tan):
            return None, None
        if obl.kind == ObligationKind.TANGENT_LINE:
            rhs = sp.simplify(sp.expand(m_tan * (var - x0) + y0))
            line_eq = f"y = {sp.latex(rhs)}"
            gk = GoalKind.TANGENT_LINE
        else:
            if m_tan == 0:
                line_eq = f"x = {sp.latex(x0)}"
            else:
                m_norm = sp.simplify(-1 / m_tan)
                rhs = sp.simplify(sp.expand(m_norm * (var - x0) + y0))
                line_eq = f"y = {sp.latex(rhs)}"
            gk = GoalKind.NORMAL_LINE
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=gk,
                status="solved_verified",
                answer_latex=line_eq,
                exact_latex=line_eq,
                selected_mc_option=_match_mc_option(line_eq, None, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="PointSlopeLine", formula_latex=line_eq)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.AVERAGE_VALUE:
        if extra_syms or not obl.lower_bound or not obl.upper_bound:
            return None, None
        lo = _parse_bound(obl.lower_bound)
        hi = _parse_bound(obl.upper_bound)
        if lo is None or hi is None or lo == hi:
            return None, None
        int_val = sp.simplify(sp.integrate(expr, (var, lo, hi)))
        if has_unevaluated_cas(int_val):
            return None, None
        cert = certifier.certify_definite_integral(obl.obligation_id, expr, var, lo, hi, int_val)
        if not cert.passed:
            return None, cert
        avg = sp.simplify(int_val / (hi - lo))
        num_v = float(avg.evalf())
        ans = sp.latex(avg)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.AVERAGE_VALUE,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="AverageValueIntegral", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.DEFINITE_INTEGRAL:
        if isinstance(expr, sp.Integral):
            var = expr.limits[0][0] if expr.limits and len(expr.limits[0]) >= 1 else var
            expr = expr.function
            extra_syms = expr.free_symbols - {var}
        if extra_syms or not obl.lower_bound or not obl.upper_bound:
            return None, None
        lo = _parse_bound(obl.lower_bound)
        hi = _parse_bound(obl.upper_bound)
        if lo is None or hi is None:
            return None, None
        int_val = sp.simplify(sp.integrate(expr, (var, lo, hi)))
        if has_unevaluated_cas(int_val):
            return None, None
        cert = certifier.certify_definite_integral(obl.obligation_id, expr, var, lo, hi, int_val)
        if not cert.passed:
            return None, cert
        num_v = float(int_val.evalf())
        ans = sp.latex(int_val)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.DEFINITE_INTEGRAL,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="DefiniteIntegral", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.INDEFINITE_INTEGRAL:
        if isinstance(expr, sp.Integral):
            var = expr.limits[0][0] if expr.limits and len(expr.limits[0]) >= 1 else var
            expr = expr.function
            extra_syms = expr.free_symbols - {var}
        if extra_syms:
            return None, None
        anti = sp.simplify(sp.integrate(expr, var))
        if has_unevaluated_cas(anti):
            return None, None
        cert = certifier.certify_derivative(obl.obligation_id, anti, var, expr)
        if not cert.passed:
            return None, cert
        ans = sp.latex(anti)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.INDEFINITE_INTEGRAL,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="IndefiniteIntegral", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.AREA_ENCLOSED_AXIS:
        if extra_syms or expr.has(AppliedUndef):
            return None, None
        try:
            roots_raw = sp.solve(sp.Eq(expr, 0), var)
        except Exception:
            return None, None
        real_roots = sorted(
            [r for r in roots_raw if _safe_float(r) is not None],
            key=lambda r: float(_safe_float(r) or 0.0),
        )
        lo = _parse_bound(obl.lower_bound) if obl.lower_bound else None
        hi = _parse_bound(obl.upper_bound) if obl.upper_bound else None
        lo_f, hi_f = _safe_float(lo), _safe_float(hi)
        if lo is not None and hi is not None and lo_f is not None and hi_f is not None:
            pts = [lo] + [r for r in real_roots if lo_f < float(_safe_float(r) or 0.0) < hi_f] + [hi]
        elif len(real_roots) >= 2:
            pts = real_roots
        else:
            return None, None
        total_area = sp.Integer(0)
        area_segs: list[tuple[sp.Basic, float, float]] = []
        for i in range(len(pts) - 1):
            sub_int = sp.integrate(expr, (var, pts[i], pts[i + 1]))
            if has_unevaluated_cas(sub_int):
                return None, None
            total_area += sp.Abs(sub_int)
            a_f, b_f = _safe_float(pts[i]), _safe_float(pts[i + 1])
            if a_f is not None and b_f is not None:
                area_segs.append((expr, a_f, b_f))
        total_area = sp.simplify(total_area)
        cert = certifier.certify_definite_integral(
            obl.obligation_id, expr, var, pts[0], pts[-1], total_area, piecewise_segments=area_segs or None, take_abs=True
        )
        if not cert.passed:
            return None, cert
        num_v = float(total_area.evalf())
        ans = sp.latex(total_area)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.AREA_BETWEEN_CURVES,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="PartitionAxisArea", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.AREA_BETWEEN_CURVES and len(graph.functions) >= 2 and not extra_syms:
        e1 = _parse_expr(graph.functions[0].rule_latex)
        e2 = _parse_expr(graph.functions[1].rule_latex)
        if e1 is not None and e2 is not None and not e1.has(AppliedUndef) and not e2.has(AppliedUndef):
            diff_expr = sp.simplify(e1 - e2)
            try:
                roots_raw = sp.solve(sp.Eq(diff_expr, 0), var)
            except Exception:
                return None, None
            real_roots = sorted(
                [r for r in roots_raw if _safe_float(r) is not None],
                key=lambda r: float(_safe_float(r) or 0.0),
            )
            lo = _parse_bound(obl.lower_bound) if obl.lower_bound else None
            hi = _parse_bound(obl.upper_bound) if obl.upper_bound else None
            lo_f, hi_f = _safe_float(lo), _safe_float(hi)
            if lo is not None and hi is not None and lo_f is not None and hi_f is not None:
                pts = [lo] + [r for r in real_roots if lo_f < float(_safe_float(r) or 0.0) < hi_f] + [hi]
            elif len(real_roots) >= 2:
                pts = real_roots
            else:
                return None, None
            total_area = sp.Integer(0)
            area_segs_b: list[tuple[sp.Basic, float, float]] = []
            for i in range(len(pts) - 1):
                seg = sp.integrate(diff_expr, (var, pts[i], pts[i + 1]))
                if has_unevaluated_cas(seg):
                    return None, None
                total_area += sp.Abs(seg)
                a_f, b_f = _safe_float(pts[i]), _safe_float(pts[i + 1])
                if a_f is not None and b_f is not None:
                    area_segs_b.append((diff_expr, a_f, b_f))
            total_area = sp.simplify(total_area)
            cert = certifier.certify_definite_integral(
                obl.obligation_id, diff_expr, var, pts[0], pts[-1], total_area, piecewise_segments=area_segs_b or None, take_abs=True
            )
            if not cert.passed:
                return None, cert
            num_v = float(total_area.evalf())
            ans = sp.latex(total_area)
            return (
                SolvedPartResult(
                    label=obl.part_label,
                    goal_kind=GoalKind.AREA_BETWEEN_CURVES,
                    status="solved_verified",
                    answer_latex=ans,
                    exact_latex=ans,
                    numeric_approx=num_v,
                    selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                    steps=[ReasoningStep(step_num=1, operation="AreaBetweenCurves", formula_latex=ans)],
                    self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                ),
                cert,
            )

    return None, None


def _solve_functions_and_domain(
    graph: MathCognitionGraph,
    obl: MathObligation,
    state: CognitionState,
    certifier: IndependentProofCertifier,
) -> tuple[SolvedPartResult | None, ProofCertificate | None]:
    if obl.kind == ObligationKind.TRIG_PERIOD_AMP_RANGE:
        sel = _select_primary_rule(graph, obl, state)
        if sel is None:
            return None, None
        expr, var = sel
        if expr.free_symbols - {var}:
            return None, None
        trig_nodes = [n for n in sp.preorder_traversal(expr) if isinstance(n, (sp.sin, sp.cos, sp.tan))]
        if len(trig_nodes) != 1:
            return None, None
        tn = trig_nodes[0]
        b = sp.simplify(sp.diff(tn.args[0], var))
        if b == 0 or b.free_symbols:
            return None, None
        base_period = sp.pi if isinstance(tn, sp.tan) else 2 * sp.pi
        period = sp.simplify(base_period / sp.Abs(b))
        _u = sp.Dummy("_trig")
        sub_u = expr.subs(tn, _u)
        if sub_u.has(var):
            return None, None
        coeff = sp.simplify(sp.diff(sub_u, _u))
        shift = sp.simplify(expr.subs(tn, 0))
        p_low = obl.prompt_text.lower()
        if "amplitude" in p_low and "period" not in p_low and not isinstance(tn, sp.tan):
            val = sp.Abs(coeff)
            ans = sp.latex(val)
            num_v: float | None = float(val.evalf())
        elif "range" in p_low and "period" not in p_low and not isinstance(tn, sp.tan) and not shift.free_symbols:
            lo_r, hi_r = sp.simplify(shift - sp.Abs(coeff)), sp.simplify(shift + sp.Abs(coeff))
            ans = f"[{sp.latex(lo_r)}, {sp.latex(hi_r)}]"
            num_v = None
        else:
            ans = sp.latex(period)
            num_v = float(period.evalf())
        cert = certifier.certify_general_expression(obl.obligation_id, ans)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.TRIG_PERIOD_RANGE_AMP,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="TrigStructureExtract", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.MAXIMAL_DOMAIN:
        sel = _select_primary_rule(graph, obl, state)
        if sel is None:
            return None, None
        expr, var = sel
        if expr.free_symbols - {var}:
            return None, None
        dom: sp.Set = sp.S.Reals
        for node in sp.preorder_traversal(expr):
            if isinstance(node, sp.Pow) and node.exp.is_number:
                exp_v = float(node.exp.evalf())
                if exp_v < 0:
                    dom = sp.Intersection(dom, sp.S.Reals - sp.solveset(node.base, var, domain=sp.S.Reals))
                if not node.exp.is_Integer and isinstance(node.exp, sp.Rational) and node.exp.q % 2 == 0:
                    op_set = sp.solveset(node.base > 0 if exp_v < 0 else node.base >= 0, var, domain=sp.S.Reals)
                    dom = sp.Intersection(dom, op_set)
            elif isinstance(node, sp.log):
                dom = sp.Intersection(dom, sp.solveset(node.args[0] > 0, var, domain=sp.S.Reals))
        ans = sp.latex(dom)
        cert = certifier.certify_general_expression(obl.obligation_id, ans)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.MAXIMAL_DOMAIN,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="ASTDomainIntersect", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.INVERSE_RULE:
        sel = _select_primary_rule(graph, obl, state)
        if sel is None:
            return None, None
        expr, var = sel
        if expr.free_symbols - {var}:
            return None, None
        y_sym = sp.Symbol("_y_target", real=True)
        sols = sp.solve(sp.Eq(y_sym, expr), var)
        valid_cands = [s.subs(y_sym, var) for s in sols if not has_unevaluated_cas(s)]
        if len(valid_cands) == 1:
            inv_expr = sp.simplify(valid_cands[0])
            cert = certifier.certify_inverse(obl.obligation_id, expr, inv_expr, var)
            if cert.passed:
                ans = f"f^{{-1}}({var.name}) = {sp.latex(inv_expr)}"
                return (
                    SolvedPartResult(
                        label=obl.part_label,
                        goal_kind=GoalKind.INVERSE_FUNCTION,
                        status="solved_verified",
                        answer_latex=ans,
                        exact_latex=sp.latex(inv_expr),
                        selected_mc_option=(
                            _match_mc_option(ans, None, obl.mc_options)
                            or _match_mc_option(sp.latex(inv_expr), None, obl.mc_options)
                        ),
                        steps=[ReasoningStep(step_num=1, operation="InvertAndRoundtripCertify", formula_latex=ans)],
                        self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                    ),
                    cert,
                )

    if obl.kind == ObligationKind.FACTOR_REMAINDER:
        txt = graph.problem.stem + "\n" + obl.prompt_text
        m_div = re.search(r"\(([^()]+)\)(?:\s*\$|\\\))?\s+is\s+a\s+factor", txt, re.IGNORECASE)
        sel = _select_primary_rule(graph, obl, state)
        if m_div and sel is not None:
            div_expr = _parse_expr(m_div.group(1))
            poly_expr, var = sel
            if div_expr is not None:
                roots = sp.solve(div_expr, var)
                extra = sorted(poly_expr.free_symbols - {var}, key=lambda s: s.name)
                if len(roots) == 1 and len(extra) == 1:
                    r0, k_sym = roots[0], extra[0]
                    k_sols = sp.solve(poly_expr.subs(var, r0), k_sym)
                    if len(k_sols) == 1:
                        k_val = sp.simplify(k_sols[0])
                        ans = f"{k_sym.name} = {sp.latex(k_val)}"
                        num_v = float(k_val.evalf())
                        cert = certifier.certify_general_expression(obl.obligation_id, ans)
                        state.bindings_latex[k_sym.name] = sp.latex(k_val)
                        return (
                            SolvedPartResult(
                                label=obl.part_label,
                                goal_kind=GoalKind.SOLVE_PARAMETER,
                                status="solved_verified",
                                answer_latex=ans,
                                exact_latex=sp.latex(k_val),
                                numeric_approx=num_v,
                                selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                                steps=[ReasoningStep(step_num=1, operation="FactorTheoremP(r)=0", formula_latex=ans)],
                                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                                derived_bindings={k_sym.name: sp.latex(k_val)},
                            ),
                            cert,
                        )

    if obl.kind == ObligationKind.PARAMETRIC_LINEAR_REGIME and len(graph.equations) >= 2:
        eq1 = _parse_expr(graph.equations[0])
        eq2 = _parse_expr(graph.equations[1])
        if isinstance(eq1, sp.Equality) and isinstance(eq2, sp.Equality):
            f1 = sp.expand(eq1.lhs - eq1.rhs)
            f2 = sp.expand(eq2.lhs - eq2.rhs)
            all_fs = f1.free_symbols | f2.free_symbols
            x_sym = next((s for s in all_fs if s.name == "x"), sp.Symbol("x"))
            y_sym = next((s for s in all_fs if s.name == "y"), sp.Symbol("y"))
            a1, b1, c1 = f1.coeff(x_sym), f1.coeff(y_sym), -f1.subs({x_sym: 0, y_sym: 0})
            a2, b2, c2 = f2.coeff(x_sym), f2.coeff(y_sym), -f2.subs({x_sym: 0, y_sym: 0})
            params = sorted((sp.Tuple(a1, b1, c1, a2, b2, c2).free_symbols) - {x_sym, y_sym}, key=lambda s: s.name)
            if len(params) == 1:
                p_sym = params[0]
                det = sp.simplify(a1 * b2 - a2 * b1)
                det_roots = sp.solve(det, p_sym)
                p_low = (graph.problem.stem + "\n" + obl.prompt_text).lower()
                inf_vals = [
                    r
                    for r in det_roots
                    if sp.simplify((b1 * c2 - b2 * c1).subs(p_sym, r)) == 0
                    and sp.simplify((a1 * c2 - a2 * c1).subs(p_sym, r)) == 0
                ]
                none_vals = [r for r in det_roots if r not in inf_vals]
                target_vals: list[sp.Basic] = []
                if "infinitely many" in p_low:
                    target_vals = inf_vals
                elif "no solution" in p_low:
                    target_vals = none_vals
                if len(target_vals) == 1:
                    val = sp.simplify(target_vals[0])
                    ans = f"{p_sym.name} = {sp.latex(val)}"
                    num_v = float(val.evalf())
                    cert = certifier.certify_general_expression(obl.obligation_id, ans)
                    return (
                        SolvedPartResult(
                            label=obl.part_label,
                            goal_kind=GoalKind.SOLVE_SYSTEM,
                            status="solved_verified",
                            answer_latex=ans,
                            exact_latex=sp.latex(val),
                            numeric_approx=num_v,
                            selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                            steps=[ReasoningStep(step_num=1, operation="AugmentedMatrixRegime", formula_latex=ans)],
                            self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                        ),
                        cert,
                    )

    return None, None


def _solve_equation_or_algebra(
    graph: MathCognitionGraph,
    obl: MathObligation,
    state: CognitionState,
    certifier: IndependentProofCertifier,
) -> tuple[SolvedPartResult | None, ProofCertificate | None]:
    if obl.kind == ObligationKind.SOLVE_EQUATION:
        # Part-local equations first; fall back to stem equations only (avoid sibling parts' equations)
        eq_candidates: list[str] = [
            _strip_tex(b) for b in extract_latex_blocks(obl.prompt_text) if "=" in _strip_tex(b)
        ]
        if "=" in obl.target_expr_latex and obl.target_expr_latex not in eq_candidates:
            eq_candidates.append(obl.target_expr_latex)
        if not eq_candidates:
            eq_candidates = [
                _strip_tex(b) for b in extract_latex_blocks(graph.problem.stem) if "=" in _strip_tex(b)
            ]
        if not eq_candidates and not graph.problem.parts:
            eq_candidates = [t for t in graph.equations if "=" in t]
        # Skip function definitions like f(x) = ... unless no algebraic equation exists
        fn_map = {fn.name: (_parse_expr(fn.rule_latex), sp.Symbol(fn.arg_var)) for fn in graph.functions}
        chosen_eq: sp.Equality | None = None
        for cand_t in eq_candidates:
            parsed = _parse_expr(cand_t)
            if not isinstance(parsed, sp.Equality):
                continue
            if parsed.lhs.has(AppliedUndef):
                # Substitute function definition if both lhs=f(x) and rhs exist elsewhere, or skip definition
                if len(parsed.free_symbols) == 1 and isinstance(parsed.lhs, AppliedUndef):
                    fname = parsed.lhs.func.__name__
                    frule, fvar = fn_map.get(fname, (None, None))
                    if frule is not None and sp.simplify(frule - parsed.rhs) == 0:
                        continue
                    if frule is not None and fvar is not None and not parsed.rhs.has(AppliedUndef):
                        arg_e = parsed.lhs.args[0] if parsed.lhs.args else fvar
                        chosen_eq = sp.Eq(frule.subs(fvar, arg_e), parsed.rhs)
                        break
                continue
            chosen_eq = parsed
            break
        if chosen_eq is None:
            return None, None
        eq_obj = chosen_eq
        res_expr = sp.simplify(eq_obj.lhs - eq_obj.rhs)
        res_expr = _apply_bindings(res_expr, state.bindings_latex)
        t_name = obl.target_symbol
        if not t_name:
            m_exp = re.search(r"express\s+\$?([a-zA-Z])\$?\s+in\s+terms\s+of", obl.prompt_text.lower())
            if m_exp:
                t_name = m_exp.group(1)
        if t_name and len(res_expr.free_symbols) > 1:
            t_sym = next((s for s in res_expr.free_symbols if s.name == t_name), None)
            if t_sym is not None:
                try:
                    sols = sp.solve(res_expr, t_sym)
                except Exception:
                    sols = []
                if len(sols) == 1 and not has_unevaluated_cas(sols[0]):
                    ans = f"{t_sym.name} = {sp.latex(sols[0])}"
                    cert = certifier.certify_general_expression(obl.obligation_id, ans)
                    return (
                        SolvedPartResult(
                            label=obl.part_label,
                            goal_kind=GoalKind.SOLVE_EQUATION,
                            status="solved_verified",
                            answer_latex=ans,
                            exact_latex=ans,
                            selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                            steps=[ReasoningStep(step_num=1, operation="SymbolicIsolate", formula_latex=ans)],
                            self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                        ),
                        cert,
                    )

        var = _pick_var(res_expr)
        if res_expr.free_symbols - {var} or res_expr.has(AppliedUndef):
            return None, None

        try:
            sols = sp.solve(res_expr, var)
        except Exception:
            return None, None
        real_valid: list[sp.Basic] = []
        lo_b = _parse_bound(obl.lower_bound) if obl.lower_bound else None
        hi_b = _parse_bound(obl.upper_bound) if obl.upper_bound else None
        lo_bf, hi_bf = _safe_float(lo_b), _safe_float(hi_b)
        for r in sols:
            try:
                c = complex(r.evalf())
                if abs(c.imag) > 1e-8:
                    continue
                if not _satisfies_real_domain(eq_obj.lhs, var, c.real) or not _satisfies_real_domain(eq_obj.rhs, var, c.real):
                    continue
                if lo_bf is not None and c.real < lo_bf - 1e-8:
                    continue
                if hi_bf is not None and c.real > hi_bf + 1e-8:
                    continue
                real_valid.append(sp.simplify(r))
            except Exception:
                continue
        if not real_valid:
            if lo_bf is not None or hi_bf is not None:
                return (
                    None,
                    ProofCertificate(
                        obligation_id=obl.obligation_id,
                        passed=False,
                        method="domain_bound_filter",
                        note="No real solutions satisfy explicit interval bounds.",
                    ),
                )
            return None, None
        cert = certifier.certify_equation_roots(
            obl.obligation_id, res_expr, var, real_valid, domain_exprs=[eq_obj.lhs, eq_obj.rhs]
        )
        if not cert.passed:
            return None, cert
        ans = _format_roots_latex(real_valid, var.name)
        num_v = float(real_valid[0].evalf()) if len(real_valid) == 1 else None
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.SOLVE_EQUATION,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                numeric_approx=num_v,
                selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="SolveAndFilterDomain", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.FIND_ZEROS:
        sel = _select_primary_rule(graph, obl, state)
        if sel is None:
            return None, None
        expr, var = sel
        if expr.free_symbols - {var}:
            return None, None
        roots = [r for r in sp.solve(expr, var) if r.is_real is not False and abs(complex(r.evalf()).imag) < 1e-8]
        if not roots:
            return None, None
        cert = certifier.certify_equation_roots(obl.obligation_id, expr, var, roots)
        if not cert.passed:
            return None, cert
        ans = _format_roots_latex(roots, var.name)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.SOLVE_EQUATION,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="FindRealZeros", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.SOLVE_INEQUALITY_SIGN:
        sel = _select_primary_rule(graph, obl, state)
        if sel is None:
            return None, None
        expr, var = sel
        if expr.free_symbols - {var}:
            return None, None
        p_low = obl.prompt_text.lower()
        op = "<"
        if r"\ge" in obl.prompt_text or ">=" in obl.prompt_text or "non-negative" in p_low:
            op = ">="
        elif r"\le" in obl.prompt_text or "<=" in obl.prompt_text or "non-positive" in p_low:
            op = "<="
        elif ">" in obl.prompt_text or "positive" in p_low:
            op = ">"
        rel = {"<": expr < 0, "<=": expr <= 0, ">": expr > 0, ">=": expr >= 0}[op]
        sol_set = sp.solveset(rel, var, domain=sp.S.Reals)
        cert = certifier.certify_inequality_samples(obl.obligation_id, expr, op, var, sol_set)
        if not cert.passed:
            return None, cert
        ans = sp.latex(sol_set)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.SOLVE_INEQUALITY,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="SignInequalitySet", formula_latex=ans)],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    if obl.kind == ObligationKind.IVP_RECONSTRUCTION:
        comb_ivp = "\n".join([graph.problem.stem, obl.prompt_text])
        clean_blocks = [_strip_tex(b) for b in extract_latex_blocks(comb_ivp)]
        ivp_blob = "\n".join([*clean_blocks, comb_ivp])
        m_fpp = re.search(r"([a-zA-Z])\s*''\s*\(\s*([a-zA-Z])\s*\)\s*=\s*(.+?)(?=\\\)|\\]|[$;\n.]|$)", ivp_blob)
        fn_name = m_fpp.group(1) if m_fpp else "f"
        m_fp = None if m_fpp else re.search(r"([a-zA-Z])\s*'\s*\(\s*([a-zA-Z])\s*\)\s*=\s*(.+?)(?=\\\)|\\]|[$;\n]|$)", ivp_blob)
        if m_fp:
            fn_name = m_fp.group(1)
        bcs: list[tuple[float, float]] = []
        for m_bc in re.finditer(rf"(?<![a-zA-Z']){re.escape(fn_name)}\s*\(\s*([^,()]+?)\s*\)\s*=\s*([^\s$,;\\\)]+)", ivp_blob):
            xv = _safe_float(_parse_expr(m_bc.group(1)))
            yv = _safe_float(_parse_expr(m_bc.group(2)))
            if xv is not None and yv is not None and (xv, yv) not in bcs:
                bcs.append((xv, yv))
        if m_fpp:
            var = sp.Symbol(m_fpp.group(2))
            second_expr = _parse_expr(m_fpp.group(3).rstrip("."))
            if second_expr is not None:
                for s in second_expr.free_symbols:
                    if s.name == var.name:
                        var = s
                        break
            prime_bcs: list[tuple[float, float]] = []
            for m_p in re.finditer(rf"(?<![a-zA-Z']){re.escape(fn_name)}\s*'\s*\(\s*([^,()]+?)\s*\)\s*=\s*([^\s$,;\\\)]+)", ivp_blob):
                px = _safe_float(_parse_expr(m_p.group(1)))
                py = _safe_float(_parse_expr(m_p.group(2)))
                if px is not None and py is not None and (px, py) not in prime_bcs:
                    prime_bcs.append((px, py))
            if second_expr is not None and prime_bcs and bcs:
                d1_base = sp.integrate(second_expr, var)
                if not has_unevaluated_cas(d1_base):
                    c1 = sp.simplify(sp.nsimplify(prime_bcs[0][1]) - d1_base.subs(var, sp.nsimplify(prime_bcs[0][0])))
                    d1_full = sp.simplify(d1_base + c1)
                    f_base = sp.integrate(d1_full, var)
                    if not has_unevaluated_cas(f_base):
                        c2 = sp.simplify(sp.nsimplify(bcs[0][1]) - f_base.subs(var, sp.nsimplify(bcs[0][0])))
                        f_cand = sp.simplify(f_base + c2)
                        cert = certifier.certify_ivp(
                            obl.obligation_id, f_cand, var, second_expr, bcs, order=2, prime_bcs=prime_bcs
                        )
                        if cert.passed:
                            ans = sp.latex(f_cand)
                            return (
                                SolvedPartResult(
                                    label=obl.part_label,
                                    goal_kind=GoalKind.ODE_SOLVE,
                                    status="solved_verified",
                                    answer_latex=ans,
                                    exact_latex=ans,
                                    selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                                    steps=[ReasoningStep(step_num=1, operation="IntegrateSecondOrderIVP", formula_latex=ans)],
                                    self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                                ),
                                cert,
                            )

        if not m_fp:
            return None, None
        var = sp.Symbol(m_fp.group(2))
        deriv_raw = re.split(r"(?:,\s*|\s+(?:where|given)\s+)", m_fp.group(3).rstrip("."))[0]
        deriv_expr = _parse_expr(deriv_raw)
        if deriv_expr is None or not bcs:
            return None, None
        if deriv_expr.free_symbols - {var}:
            for s in deriv_expr.free_symbols:
                if s.name == var.name:
                    var = s
                    break
        if deriv_expr.free_symbols - {var}:
            return None, None
        anti = sp.integrate(deriv_expr, var)
        if has_unevaluated_cas(anti):
            return None, None
        x0, y0 = bcs[0]
        c_val = sp.simplify(sp.nsimplify(y0) - anti.subs(var, sp.nsimplify(x0)))
        f_cand = sp.simplify(anti + c_val)
        cert = certifier.certify_ivp(obl.obligation_id, f_cand, var, deriv_expr, bcs)
        if not cert.passed:
            return None, cert
        ans = sp.latex(f_cand)
        return (
            SolvedPartResult(
                label=obl.part_label,
                goal_kind=GoalKind.ODE_SOLVE,
                status="solved_verified",
                answer_latex=ans,
                exact_latex=ans,
                selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                steps=[ReasoningStep(step_num=1, operation="IntegrateIVPAndFitBC", formula_latex=f"{fn_name}({var.name}) = {ans}")],
                self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            ),
            cert,
        )

    return None, None


def _solve_probability_obligation(
    graph: MathCognitionGraph,
    obl: MathObligation,
    state: CognitionState,
    certifier: IndependentProofCertifier,
) -> tuple[SolvedPartResult | None, ProofCertificate | None]:
    if obl.kind == ObligationKind.CONDITIONAL_PROB:
        ev_models = [pm for pm in graph.probability_models if pm.model_kind == "events"]
        if ev_models:
            raw_ev = ev_models[0].events
            vals: dict[str, sp.Rational] = {}
            for k, v_s in raw_ev.items():
                parsed = _parse_expr(v_s)
                if parsed is not None:
                    vals[k.replace(" ", "")] = sp.nsimplify(parsed)
            p_a = vals.get("A")
            p_b = vals.get("B")
            p_ab = vals.get(r"A\capB") or vals.get(r"B\capA")
            p_aub = vals.get(r"A\cupB") or vals.get(r"B\cupA")
            p_a_gb = vals.get("A|B") or vals.get(r"A\midB")
            p_b_ga = vals.get("B|A") or vals.get(r"B\midA")

            stem_low = (graph.problem.stem + "\n" + obl.prompt_text).lower()
            if "mutually exclusive" in stem_low:
                p_ab = sp.Integer(0)
            if "independent" in stem_low and p_a is not None and p_b is not None:
                p_ab = sp.simplify(p_a * p_b)
            if p_ab is None and p_a is not None and p_b is not None and p_aub is not None:
                p_ab = sp.simplify(p_a + p_b - p_aub)
            if p_ab is None and p_b is not None and p_a_gb is not None:
                p_ab = sp.simplify(p_a_gb * p_b)
            if p_ab is None and p_a is not None and p_b_ga is not None:
                p_ab = sp.simplify(p_b_ga * p_a)

            targets_pr = list(re.finditer(r"\\Pr\s*\(\s*([^()]+)\s*\)(?!\s*=)", obl.prompt_text))
            m_target = targets_pr[-1] if targets_pr else None
            if m_target and p_ab is not None:
                tkey = m_target.group(1).replace(" ", "")
                res: sp.Basic | None = None
                if tkey in ("A|B", r"A\midB") and p_b is not None and p_b != 0:
                    res = sp.simplify(p_ab / p_b)
                elif tkey in ("B|A", r"B\midA") and p_a is not None and p_a != 0:
                    res = sp.simplify(p_ab / p_a)
                elif tkey in (r"A\capB", r"B\capA"):
                    res = p_ab
                elif tkey in (r"A\cupB", r"B\cupA") and p_a is not None and p_b is not None:
                    res = sp.simplify(p_a + p_b - p_ab)
                if res is not None:
                    num_v = float(res.evalf())
                    cert = certifier.certify_probability_bounds(obl.obligation_id, num_v)
                    if not cert.passed:
                        return None, cert
                    ans = sp.latex(res)
                    return (
                        SolvedPartResult(
                            label=obl.part_label,
                            goal_kind=GoalKind.CONDITIONAL_PROB,
                            status="solved_verified",
                            answer_latex=ans,
                            exact_latex=ans,
                            numeric_approx=num_v,
                            selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                            steps=[ReasoningStep(step_num=1, operation="BayesKolmogorovSolve", formula_latex=ans)],
                            self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                        ),
                        cert,
                    )

    if obl.kind == ObligationKind.DISCRETE_PMF:
        d_models = [pm for pm in graph.probability_models if pm.model_kind == "discrete_pmf"]
        if d_models:
            rows = d_models[0].discrete_rows
            xs: list[sp.Basic] = []
            ps: list[sp.Basic] = []
            for x_s, p_s in rows:
                x_e, p_e = _parse_expr(x_s), _parse_expr(p_s)
                if x_e is None or p_e is None:
                    return None, None
                xs.append(x_e)
                ps.append(_apply_bindings(p_e, state.bindings_latex))
            p_low = obl.prompt_text.lower()
            free_p = sorted({s for p in ps for s in p.free_symbols}, key=lambda s: s.name)
            if "value of" in p_low and len(free_p) == 1:
                k_sym = free_p[0]
                sols = sp.solve(sp.Eq(sum(ps), 1), k_sym)
                if len(sols) != 1:
                    return None, None
                k_val = sols[0]
                state.bindings_latex[k_sym.name] = sp.latex(k_val)
                ans = f"{k_sym.name} = {sp.latex(k_val)}"
                num_v = float(k_val.evalf())
                cert = certifier.certify_probability_bounds(obl.obligation_id, float(sum(p.subs(k_sym, k_val) for p in ps).evalf()))
                if not cert.passed:
                    return None, cert
                return (
                    SolvedPartResult(
                        label=obl.part_label,
                        goal_kind=GoalKind.DISCRETE_PMF_PARAM,
                        status="solved_verified",
                        answer_latex=ans,
                        exact_latex=sp.latex(k_val),
                        numeric_approx=num_v,
                        selected_mc_option=_match_mc_option(ans, num_v, obl.mc_options),
                        steps=[ReasoningStep(step_num=1, operation="NormalizeDiscretePMF", formula_latex=ans)],
                        self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                        derived_bindings={k_sym.name: sp.latex(k_val)},
                    ),
                    cert,
                )
            if not free_p and ("expected" in p_low or "mean" in p_low or "e(" in p_low):
                ev = sp.simplify(sum(x * p for x, p in zip(xs, ps, strict=True)))
                num_v = float(ev.evalf())
                cert = certifier.certify_general_expression(obl.obligation_id, sp.latex(ev))
                return (
                    SolvedPartResult(
                        label=obl.part_label,
                        goal_kind=GoalKind.DISCRETE_PMF_EXPECTED_VAR,
                        status="solved_verified",
                        answer_latex=sp.latex(ev),
                        exact_latex=sp.latex(ev),
                        numeric_approx=num_v,
                        selected_mc_option=_match_mc_option(sp.latex(ev), num_v, obl.mc_options),
                        steps=[ReasoningStep(step_num=1, operation="DiscretePMFMean", formula_latex=sp.latex(ev))],
                        self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                    ),
                    cert,
                )

    if obl.kind == ObligationKind.SAMPLE_PROPORTION_CI:
        txt = graph.problem.stem + "\n" + obl.prompt_text
        m_n = re.search(r"sample\s+of\s+(\d+)", txt, re.IGNORECASE)
        m_p = re.search(r"\\hat\{p\}\s*=\s*([0-9]+(?:\.[0-9]+)?|\\frac\{\d+\}\{\d+\})", txt)
        m_conf = re.search(r"(\d{2,3})\s*%", txt)
        if m_n and m_p and m_conf:
            n_val = int(m_n.group(1))
            p_obj = _parse_expr(m_p.group(1))
            if p_obj is not None and n_val > 0:
                p_hat = float(p_obj.evalf())
                conf = float(m_conf.group(1)) / 100.0
                z_val = float(scipy_stats.norm.ppf(0.5 + conf / 2.0))
                se = math.sqrt(p_hat * (1.0 - p_hat) / n_val)
                lo, hi = p_hat - z_val * se, p_hat + z_val * se
                cert = certifier.certify_confidence_interval(obl.obligation_id, lo, hi, p_hat, n_val, z_val)
                if not cert.passed:
                    return None, cert
                dp = obl.rounding_dp or 4
                ans = f"({lo:.{dp}f}, {hi:.{dp}f})"
                return (
                    SolvedPartResult(
                        label=obl.part_label,
                        goal_kind=GoalKind.CONFIDENCE_INTERVAL,
                        status="solved_verified",
                        answer_latex=ans,
                        exact_latex=ans,
                        selected_mc_option=_match_mc_option(ans, None, obl.mc_options),
                        steps=[ReasoningStep(step_num=1, operation="SampleProportionCI", formula_latex=ans)],
                        self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
                    ),
                    cert,
                )

    return None, None


class NoesisCognitivePlanner:
    """NOESIS Phase VII Cognitive Engine: Compiles problems into cognition graphs & proves obligations."""

    def __init__(
        self,
        *,
        verifier: MathVerificationEngine | None = None,
        compiler: SemanticProblemCompiler | None = None,
        certifier: IndependentProofCertifier | None = None,
        fallback_reasoner: SapienceReasoner | None = None,
        enable_sapience_fallback: bool = True,
    ) -> None:
        self.verifier = verifier or MathVerificationEngine()
        self.compiler = compiler or SemanticProblemCompiler()
        self.certifier = certifier or IndependentProofCertifier()
        self.fallback_reasoner = fallback_reasoner or SapienceReasoner(verifier=self.verifier)
        self.enable_sapience_fallback = enable_sapience_fallback

    def _abstain(
        self,
        graph: MathCognitionGraph,
        legacy_ir: Any,
        reason: str,
        t0: float,
    ) -> SapienceSolveResult:
        return SapienceSolveResult(
            problem_id=graph.problem.problem_id,
            overall_status="abstained",
            supported=False,
            all_parts_solved=False,
            part_results=[],
            reasoning_ir=legacy_ir,
            theorems_used=[],
            derived_facts=[],
            alternative_paths_checked=[],
            verification_certificate=[],
            constraint_fidelity_verified=False,
            obligations_total=len(graph.obligations),
            obligations_verified=0,
            epistemic_proof_level="abstained_honest",
            abstention_reason=reason,
            epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
            engine_version="mie-noesis-v7.0",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    def _certify_fallback_part(self, graph: MathCognitionGraph, obl: MathObligation, pr: SolvedPartResult) -> ProofCertificate:
        """Independently scrutinize a fallback legacy derivation before certifying."""
        if has_unevaluated_cas(pr.answer_latex):
            return ProofCertificate(
                obligation_id=obl.obligation_id,
                method="noesis_fallback_audit",
                passed=False,
                note="Fallback returned unevaluated CAS noun.",
            )
        if obl.kind == ObligationKind.DIFFERENTIATE:
            sel = _select_primary_rule(graph, obl, CognitionState())
            ans_obj = _parse_expr(pr.exact_latex or pr.answer_latex)
            if sel is not None and ans_obj is not None:
                return self.certifier.certify_derivative(obl.obligation_id, sel[0], sel[1], ans_obj)
        if obl.kind in (ObligationKind.NORMAL_PROB, ObligationKind.BINOMIAL_PROB, ObligationKind.CONDITIONAL_PROB):
            if pr.numeric_approx is not None:
                return self.certifier.certify_probability_bounds(obl.obligation_id, pr.numeric_approx)
        if obl.kind == ObligationKind.DEFINITE_INTEGRAL:
            sel = _select_primary_rule(graph, obl, CognitionState())
            ans_obj = _parse_expr(pr.exact_latex or pr.answer_latex)
            lo = _parse_bound(obl.lower_bound) if obl.lower_bound else None
            hi = _parse_bound(obl.upper_bound) if obl.upper_bound else None
            if sel is not None and ans_obj is not None and lo is not None and hi is not None:
                ig, iv = sel
                if isinstance(ig, sp.Integral):
                    iv = ig.limits[0][0] if ig.limits and len(ig.limits[0]) >= 1 else iv
                    ig = ig.function
                return self.certifier.certify_definite_integral(obl.obligation_id, ig, iv, lo, hi, ans_obj)
        return ProofCertificate(
            obligation_id=obl.obligation_id,
            method="legacy_single_path_unverified",
            passed=False,
            note="Fallback succeeded symbolically without independent NOESIS re-certification.",
        )

    def solve(
        self,
        question: AnonymousStudentProblem | SolverInputQuestion,
        *,
        visual_evidence: VisualMathEvidence | None = None,
    ) -> SapienceSolveResult:
        t0 = time.perf_counter()
        problem = (
            question
            if isinstance(question, AnonymousStudentProblem)
            else AnonymousStudentProblem.from_solver_input(question, visual_evidence=visual_evidence)
        )
        eff_vis = visual_evidence if visual_evidence is not None else problem.visual_evidence
        graph = self.compiler.compile(problem, visual_evidence=eff_vis)
        legacy_ir = self.compiler.extractor.extract(problem.to_solver_input())

        if graph.has_unusable_evidence:
            return self._abstain(
                graph,
                legacy_ir,
                "Abstention: unusable, revoked, stale, or corrupted upstream formula evidence.",
                t0,
            )

        if graph.requires_visual_context and not graph.visual_evidence_verified:
            return self._abstain(
                graph,
                legacy_ir,
                "Abstention: question requires verified VisualMathEvidence not yet provided.",
                t0,
            )

        if not graph.obligations:
            return self._abstain(graph, legacy_ir, "No explicit mathematical obligations compiled.", t0)

        state = CognitionState()
        part_results: list[SolvedPartResult] = []
        cert_notes: list[str] = []
        operators_used: list[str] = []
        any_failed_verif = False

        legacy_by_label: dict[str, SolvedPartResult] = {}
        legacy_loaded = False

        for obl in graph.obligations:
            if obl.kind == ObligationKind.UNSUPPORTED_OPEN_TASK:
                part_results.append(
                    SolvedPartResult(
                        label=obl.part_label,
                        goal_kind=GoalKind.UNSUPPORTED,
                        status="abstained",
                        abstention_reason="Unsupported open-ended sketch or proof task.",
                    )
                )
                continue

            res: SolvedPartResult | None = None
            cert: ProofCertificate | None = None

            if obl.kind == ObligationKind.CONTINUOUS_PDF:
                res, cert = _solve_continuous_pdf(graph, obl, state, self.certifier)
            elif obl.kind in (
                ObligationKind.DIFFERENTIATE,
                ObligationKind.EVAL_DERIVATIVE_AT,
                ObligationKind.TANGENT_LINE,
                ObligationKind.NORMAL_LINE,
                ObligationKind.AVERAGE_VALUE,
                ObligationKind.DEFINITE_INTEGRAL,
                ObligationKind.INDEFINITE_INTEGRAL,
                ObligationKind.AREA_ENCLOSED_AXIS,
                ObligationKind.AREA_BETWEEN_CURVES,
            ):
                res, cert = _solve_calculus_obligation(graph, obl, state, self.certifier)
            elif obl.kind in (
                ObligationKind.TRIG_PERIOD_AMP_RANGE,
                ObligationKind.MAXIMAL_DOMAIN,
                ObligationKind.INVERSE_RULE,
                ObligationKind.FACTOR_REMAINDER,
                ObligationKind.PARAMETRIC_LINEAR_REGIME,
            ):
                res, cert = _solve_functions_and_domain(graph, obl, state, self.certifier)
            elif obl.kind in (
                ObligationKind.SOLVE_EQUATION,
                ObligationKind.FIND_ZEROS,
                ObligationKind.SOLVE_INEQUALITY_SIGN,
                ObligationKind.IVP_RECONSTRUCTION,
            ):
                res, cert = _solve_equation_or_algebra(graph, obl, state, self.certifier)
            elif obl.kind in (
                ObligationKind.CONDITIONAL_PROB,
                ObligationKind.DISCRETE_PMF,
                ObligationKind.SAMPLE_PROPORTION_CI,
            ):
                res, cert = _solve_probability_obligation(graph, obl, state, self.certifier)

            if res is not None and cert is not None and cert.passed:
                mc_unmatched = bool(problem.question_type == QuestionType.MULTIPLE_CHOICE and obl.mc_options and res.selected_mc_option is None)
                if not mc_unmatched:
                    state.certificates.append(cert)
                    operators_used.append(f"NOESIS:{obl.kind.value}")
                    cert_notes.append(f"{obl.obligation_id}:{cert.method}:{cert.note}")
                    part_results.append(res)
                    continue
                cert_notes.append(f"NOESIS_MC_FALLBACK:{obl.obligation_id}:{cert.note}")

            if cert is not None and not cert.passed:
                state.certificates.append(cert)
                cert_notes.append(f"CERT_REJECT:{obl.obligation_id}:{cert.note}")
                if cert.method == "kolmogorov_prob_bounds":
                    any_failed_verif = True
                    part_results.append(
                        SolvedPartResult(
                            label=obl.part_label,
                            goal_kind=_to_goal_kind(obl.legacy_goal_kind or obl.kind.value),
                            status="failed_verification",
                            abstention_reason=f"Rejected impossible probability: {cert.note}",
                            self_verification_status=VerificationEpistemicStatus.PROVED_INCORRECT,
                        )
                    )
                    continue
                if cert.method == "domain_bound_filter":
                    part_results.append(
                        SolvedPartResult(
                            label=obl.part_label,
                            goal_kind=_to_goal_kind(obl.legacy_goal_kind or obl.kind.value),
                            status="abstained",
                            abstention_reason=cert.note,
                            self_verification_status=VerificationEpistemicStatus.UNVERIFIABLE,
                        )
                    )
                    continue

            if self.enable_sapience_fallback:
                if not legacy_loaded:
                    leg = self.fallback_reasoner.solve(problem, visual_evidence=eff_vis)
                    legacy_by_label = {pr.label: pr for pr in leg.part_results}
                    legacy_loaded = True
                leg_pr = legacy_by_label.get(obl.part_label)
                if leg_pr is not None and leg_pr.status == "solved_verified":
                    if has_unevaluated_cas(leg_pr.answer_latex):
                        any_failed_verif = True
                        part_results.append(
                            SolvedPartResult(
                                label=obl.part_label,
                                goal_kind=leg_pr.goal_kind,
                                status="failed_verification",
                                abstention_reason="Rejected fallback containing unevaluated CAS noun.",
                                self_verification_status=VerificationEpistemicStatus.UNVERIFIABLE,
                            )
                        )
                        continue
                    fcert = self._certify_fallback_part(graph, obl, leg_pr)
                    state.certificates.append(fcert)
                    cert_notes.append(f"{obl.obligation_id}:{fcert.method}:{fcert.note}")
                    operators_used.append(f"FALLBACK:{obl.kind.value}")
                    if fcert.passed:
                        part_results.append(
                            leg_pr.model_copy(
                                update={"self_verification_status": VerificationEpistemicStatus.PROVED_CORRECT}
                            )
                        )
                    else:
                        part_results.append(
                            leg_pr.model_copy(
                                update={"self_verification_status": VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED}
                            )
                        )
                    continue

            part_results.append(
                SolvedPartResult(
                    label=obl.part_label,
                    goal_kind=_to_goal_kind(obl.legacy_goal_kind or obl.kind.value),
                    status="abstained",
                    abstention_reason=f"NOESIS planner could not close `{obl.kind.value}` with verified proof.",
                )
            )

        expected_labels = [p.label for p in problem.parts if p.label]
        solved_parts = [pr for pr in part_results if pr.status == "solved_verified"]
        solved_labels = {pr.label for pr in solved_parts if pr.label}
        all_expected_present = (
            all(lbl in solved_labels for lbl in expected_labels)
            if expected_labels
            else (len(solved_parts) == len(graph.obligations))
        )
        all_solved = (
            bool(part_results)
            and len(solved_parts) == len(part_results)
            and all_expected_present
            and not any_failed_verif
        )
        any_solved = bool(solved_parts)

        certs_passed = sum(1 for c in state.certificates if c.passed)
        total_obls = len(graph.obligations)
        all_certified = all_solved and (certs_passed >= len(solved_parts))

        if any_failed_verif and not any_solved:
            overall: Any = "failed_verification"
            epistemic_lvl: Any = "refuted_conflict"
            ep_status = VerificationEpistemicStatus.PROVED_INCORRECT
            reason = "All attempted derivations rejected by NOESIS proof certifier."
        elif all_solved:
            overall = "solved_verified"
            if all_certified:
                epistemic_lvl = "certified_exact_proof"
                ep_status = VerificationEpistemicStatus.PROVED_CORRECT
            else:
                epistemic_lvl = "derived_single_path_unverified"
                ep_status = VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED
            reason = ""
        elif any_solved:
            overall = "partial_solved"
            epistemic_lvl = "derived_single_path_unverified"
            ep_status = VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED
            missed = [lbl for lbl in expected_labels if lbl not in solved_labels]
            reason = (
                f"Partial solve ({len(solved_parts)}/{len(part_results)} obligations solved"
                + (f"; missed expected part(s): {missed}" if missed else "")
                + ")."
            )
        else:
            overall = "abstained"
            epistemic_lvl = "abstained_honest"
            ep_status = VerificationEpistemicStatus.UNVERIFIABLE
            reason = "No obligations were solved cleanly."

        derived_facts = [
            DerivedFact(
                fact_id=f"noesis_{i}",
                theorem_id=operators_used[min(i, len(operators_used) - 1)] if operators_used else "noesis",
                part_label=pr.label,
                kind="parameter" if pr.derived_bindings else ("equation" if "=" in pr.answer_latex else "expression"),
                latex=pr.answer_latex,
                numeric_approx=pr.numeric_approx,
                domain_condition=pr.domain_condition,
                units=pr.units,
                verified=(pr.self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT),
                derived_bindings=pr.derived_bindings,
            )
            for i, pr in enumerate(solved_parts)
        ]

        return SapienceSolveResult(
            problem_id=problem.problem_id,
            overall_status=overall,
            supported=any_solved,
            all_parts_solved=all_solved,
            part_results=part_results,
            reasoning_ir=legacy_ir,
            theorems_used=list(dict.fromkeys(operators_used)),
            derived_facts=derived_facts,
            alternative_paths_checked=[c.method for c in state.certificates],
            verification_certificate=cert_notes,
            constraint_fidelity_verified=all_certified,
            obligations_total=total_obls,
            obligations_verified=certs_passed,
            epistemic_proof_level=epistemic_lvl,
            abstention_reason=reason,
            epistemic_status=ep_status,
            engine_version="mie-noesis-v7.0",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )


__all__ = ["NoesisCognitivePlanner"]

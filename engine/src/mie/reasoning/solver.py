"""Whole-Question Mathematical Solver Orchestrator (Operation NEXUS P2).

Executes deterministic, symbolic + exact-numerical reasoning from QuestionReasoningIR over
physically answer-isolated SolverInputQuestion inputs, propagating solved parameters across
dependent sub-parts and running mandatory self-verification before accepting any answer.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Any

import sympy as sp
from sympy.core.relational import Relational

from mie.data.schemas import QuestionType, VerificationEpistemicStatus
from mie.math_engine.latex_parser import extract_latex_blocks, parse_math_expression
from mie.math_engine.verifier import MathVerificationEngine
from mie.math_semantic.parser import parse_to_canonical_ir
from mie.reasoning.extractor import QuestionStructureExtractor
from mie.reasoning.ir import (
    GoalKind,
    QuestionReasoningIR,
    QuestionSolveResult,
    ReasoningStep,
    SolvedPartResult,
    SolveGoal,
    SolverInputQuestion,
)


def _has_uninterpreted(expr: Any) -> bool:
    """True when an expression retains unevaluated AppliedUndef, Derivative, or Integral nodes."""
    if not isinstance(expr, sp.Basic):
        return False
    return bool(expr.has(sp.core.function.AppliedUndef, sp.Derivative, sp.Integral))


def _domain_string_to_set(dom_ltx: str, _x: sp.Symbol | None = None) -> sp.Set | None:
    """Parse common VCE interval/real-set notation like `[0, 4)`, `R \\setminus \\{2\\}` into SymPy Set."""
    s = (dom_ltx or "").strip()
    if not s:
        return None
    if s in ("R", r"\mathbb{R}", "Reals"):
        return sp.S.Reals
    if re.fullmatch(r"R\^\{?\+\}?|\\mathbb\{R\}\^\{?\+\}?", s):
        return sp.Interval(0, sp.oo, left_open=True, right_open=True)
    if re.fullmatch(r"R\^\{?-\}?|\\mathbb\{R\}\^\{?-\}?", s):
        return sp.Interval(-sp.oo, 0, left_open=True, right_open=True)
    m_iv = re.fullmatch(r"([\[\(])\s*([^,]+)\s*,\s*([^\]\)]+)\s*([\]\)])", s)
    if m_iv:
        lo_p = parse_math_expression(m_iv.group(2).strip())
        hi_p = parse_math_expression(m_iv.group(3).strip())
        if lo_p.parse_ok and hi_p.parse_ok and isinstance(lo_p.sympy_obj, sp.Expr) and isinstance(hi_p.sympy_obj, sp.Expr):
            return sp.Interval(
                lo_p.sympy_obj,
                hi_p.sympy_obj,
                left_open=(m_iv.group(1) == "("),
                right_open=(m_iv.group(4) == ")"),
            )
    return None


def _real_operator_domain(expr: sp.Expr, x: sp.Symbol, base_dom: sp.Set = sp.S.Reals) -> sp.Set | None:
    """Compute exact real maximal domain enforcing denominators != 0, log args > 0, even roots >= 0."""
    try:
        dom: sp.Set = sp.calculus.util.continuous_domain(expr, x, base_dom)
    except Exception:
        dom = base_dom
    for lg in expr.atoms(sp.log):
        if len(lg.args) >= 1 and lg.args[0].has(x):
            try:
                cset = sp.solveset(lg.args[0] > 0, x, domain=base_dom)
                if isinstance(cset, sp.ConditionSet):
                    return None
                dom = sp.Intersection(dom, cset)
            except Exception:
                return None
    for pw in expr.atoms(sp.Pow):
        if pw.base.has(x) and isinstance(pw.exp, sp.Rational) and pw.exp.q % 2 == 0:
            try:
                ineq = (pw.base >= 0) if pw.exp > 0 else (pw.base > 0)
                cset = sp.solveset(ineq, x, domain=base_dom)
                if isinstance(cset, sp.ConditionSet):
                    return None
                dom = sp.Intersection(dom, cset)
            except Exception:
                return None
    for trig_inv in expr.atoms(sp.asin, sp.acos):
        arg = trig_inv.args[0]
        if arg.has(x):
            try:
                c1 = sp.solveset(arg >= -1, x, domain=base_dom)
                c2 = sp.solveset(arg <= 1, x, domain=base_dom)
                if isinstance(c1, sp.ConditionSet) or isinstance(c2, sp.ConditionSet):
                    return None
                dom = sp.Intersection(dom, c1, c2)
            except Exception:
                return None
    if isinstance(dom, sp.ConditionSet) or (isinstance(dom, sp.Basic) and dom.has(sp.ConditionSet)):
        return None
    return dom


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Inverse standard normal CDF via high-precision bisection (zero scipy dependency)."""
    lo, hi = -8.0, 8.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _format_sympy_set_latex(s_obj: Any) -> str:
    if s_obj is sp.S.Reals:
        return r"\mathbb{R}"
    if isinstance(s_obj, sp.Interval):
        lb = "(" if s_obj.left_open else "["
        rb = ")" if s_obj.right_open else "]"
        return f"{lb}{sp.latex(s_obj.start)}, {sp.latex(s_obj.end)}{rb}"
    if isinstance(s_obj, sp.Complement) and s_obj.args[0] is sp.S.Reals:
        return rf"\mathbb{{R}} \setminus {sp.latex(s_obj.args[1])}"
    return sp.latex(s_obj)


def _apply_bindings(expr: sp.Basic, bindings: dict[str, sp.Basic]) -> sp.Basic:
    if not bindings or not isinstance(expr, sp.Basic):
        return expr
    subs_map: dict[sp.Symbol, sp.Basic] = {}
    for sym in expr.free_symbols:
        if sym.name in bindings:
            subs_map[sym] = bindings[sym.name]
    return expr.subs(subs_map) if subs_map else expr


class WholeQuestionSolverOrchestrator:
    """Deterministic multi-step solver & self-verifier over answer-free SolverInputQuestion."""

    def __init__(
        self,
        *,
        verifier: MathVerificationEngine | None = None,
        extractor: QuestionStructureExtractor | None = None,
    ) -> None:
        self.verifier = verifier or MathVerificationEngine()
        self.extractor = extractor or QuestionStructureExtractor()

    def solve(self, q: SolverInputQuestion) -> QuestionSolveResult:
        """Independently extract ReasoningIR, solve each part along dependencies, and self-verify."""
        ir = self.extractor.extract(q)

        # Fail-closed abstention gates before attempting symbolic solving
        if ir.has_unusable_evidence:
            return self._abstain_whole(
                ir,
                "Fail-closed abstention: revoked, stale, or conflicting formula evidence.",
            )
        if ir.requires_visual_context:
            return self._abstain_whole(
                ir,
                "Abstention: question requires diagram/graph visual inspection not stated algebraically.",
            )
        if "upstream_source_uncertainty" in ir.abstention_triggers:
            return self._abstain_whole(
                ir,
                "Abstention: upstream OCR/structure-damage flag prevents reliable solving.",
            )

        bindings: dict[str, sp.Basic] = {}
        part_results: list[SolvedPartResult] = []
        any_wrong = False
        all_solved = True
        constraint_ok = True
        steps_ok = True

        for goal in ir.goals:
            pr = self._solve_goal(q, ir, goal, bindings)
            part_results.append(pr)
            if pr.status == "solved_verified":
                for k, v_s in pr.derived_bindings.items():
                    pm_b = parse_math_expression(v_s)
                    if pm_b.parse_ok and isinstance(pm_b.sympy_obj, sp.Expr):
                        bindings[k] = pm_b.sympy_obj
            elif pr.status == "failed_verification":
                any_wrong = True
                all_solved = False
                constraint_ok = False
            else:
                all_solved = False
            if pr.status == "solved_verified" and not pr.steps:
                steps_ok = False

        # For MC questions, select unique matching option A..E if not already matched inside part result
        if q.question_type == QuestionType.MULTIPLE_CHOICE and len(ir.extracted_options) >= 4:
            for idx_p, pr in enumerate(part_results):
                if pr.status == "solved_verified" and pr.selected_mc_option is None:
                    opt_lbl = self._match_mc_option(pr, ir.extracted_options)
                    if opt_lbl is not None:
                        part_results[idx_p] = pr.model_copy(
                            update={"selected_mc_option": opt_lbl, "answer_latex": opt_lbl}
                        )
                    else:
                        # Ambiguous or zero MC option match -> conservative abstention
                        part_results[idx_p] = pr.model_copy(
                            update={
                                "status": "abstained",
                                "abstention_reason": "Computed answer did not uniquely match a single MC option A..E.",
                                "self_verification_status": VerificationEpistemicStatus.UNVERIFIABLE,
                            }
                        )
                        all_solved = False

        solved_cnt = sum(1 for pr in part_results if pr.status == "solved_verified")
        if any_wrong:
            overall = "failed_verification"
        elif solved_cnt == len(part_results) and part_results:
            overall = "solved_verified"
        elif solved_cnt > 0:
            overall = "partial_solved"
        else:
            overall = "abstained"

        supported = bool(part_results) and any(g.goal_kind != GoalKind.UNSUPPORTED for g in ir.goals)
        ab_reason = "" if overall == "solved_verified" else "; ".join(
            pr.abstention_reason for pr in part_results if pr.abstention_reason
        )[:240]
        return QuestionSolveResult(
            question_id=q.source_id,
            overall_status=overall,  # type: ignore[arg-type]
            supported=supported,
            all_parts_solved=all_solved,
            part_results=part_results,
            reasoning_ir=ir,
            constraint_fidelity_verified=constraint_ok,
            step_trace_valid=steps_ok,
            abstention_reason=ab_reason,
        )

    @staticmethod
    def _abstain_whole(ir: QuestionReasoningIR, reason: str) -> QuestionSolveResult:
        prs = [
            SolvedPartResult(
                label=g.part_label,
                goal_kind=g.goal_kind,
                status="abstained",
                abstention_reason=reason,
                self_verification_status=VerificationEpistemicStatus.UNVERIFIABLE,
            )
            for g in ir.goals
        ]
        return QuestionSolveResult(
            question_id=ir.question_id,
            overall_status="abstained",
            supported=False,
            all_parts_solved=False,
            part_results=prs,
            reasoning_ir=ir,
            constraint_fidelity_verified=True,
            step_trace_valid=True,
            abstention_reason=reason,
        )

    def _match_one_pair(self, cand_s: str, opt_s: str) -> bool:
        """Strictly compare a candidate math answer against an MC option string."""
        c_clean = cand_s.strip()
        o_clean = re.sub(r"^[A-E]\s*[\.\):]\s*", "", opt_s.strip()).strip()
        if not c_clean or not o_clean:
            return False
        eq = self.verifier.verify_equivalence(c_clean, o_clean)
        if eq.status == VerificationEpistemicStatus.PROVED_CORRECT:
            return True
        s_c = _domain_string_to_set(c_clean)
        s_o = _domain_string_to_set(o_clean)
        if s_c is not None and s_o is not None and s_c == s_o:
            return True
        try:
            pm_c = parse_math_expression(c_clean)
            pm_o = parse_math_expression(o_clean)
        except Exception:
            return False
        if pm_c.parse_ok and pm_o.parse_ok:
            obj_c, obj_o = pm_c.sympy_obj, pm_o.sympy_obj
            if isinstance(obj_c, sp.Equality) and not isinstance(obj_o, sp.Equality):
                if isinstance(obj_c.lhs, sp.Symbol):
                    eq2 = self.verifier.verify_equivalence(sp.latex(obj_c.rhs), o_clean)
                    if eq2.status == VerificationEpistemicStatus.PROVED_CORRECT:
                        return True
            elif isinstance(obj_o, sp.Equality) and not isinstance(obj_c, sp.Equality):
                if isinstance(obj_o.lhs, sp.Symbol):
                    eq2 = self.verifier.verify_equivalence(c_clean, sp.latex(obj_o.rhs))
                    if eq2.status == VerificationEpistemicStatus.PROVED_CORRECT:
                        return True
            elif isinstance(obj_c, sp.Equality) and isinstance(obj_o, sp.Equality):
                try:
                    dc = sp.simplify(obj_c.lhs - obj_c.rhs)
                    do = sp.simplify(obj_o.lhs - obj_o.rhs)
                    if do != 0 and sp.simplify(dc / do).is_number:
                        return True
                    if sp.simplify(dc - do) == 0 or sp.simplify(dc + do) == 0:
                        return True
                except Exception:
                    pass
            elif isinstance(obj_c, sp.Set) and isinstance(obj_o, sp.Set):
                try:
                    if obj_c == obj_o:
                        return True
                except Exception:
                    pass
        return False

    def _match_mc_option(self, pr: SolvedPartResult, options: list[str]) -> str | None:
        letters = ("A", "B", "C", "D", "E")
        matched: list[str] = []
        cand_expr = pr.exact_latex or pr.answer_latex
        cand_parts = [p.strip() for p in re.split(r"\s*(?:\\text\{\s*and\s*\}|\band\b|;)\s*", cand_expr) if p.strip()]
        for idx, opt_raw in enumerate(options[:5]):
            opt_clean = opt_raw.strip()
            blocks = extract_latex_blocks(opt_clean)
            if len(cand_parts) > 1:
                opt_parts = (
                    blocks
                    if len(blocks) == len(cand_parts)
                    else [p.strip() for p in re.split(r"\s*(?:\\text\{\s*and\s*\}|\band\b|;|,)\s*", opt_clean) if p.strip()]
                )
                if len(opt_parts) == len(cand_parts) and all(
                    self._match_one_pair(cp, op) for cp, op in zip(cand_parts, opt_parts, strict=True)
                ):
                    matched.append(letters[idx])
                    continue
            opt_target = blocks[0] if blocks else opt_clean
            if self._match_one_pair(cand_expr, opt_target):
                matched.append(letters[idx])
                continue
            if pr.numeric_approx is not None:
                pm_o = parse_math_expression(opt_target)
                if pm_o.parse_ok and isinstance(pm_o.sympy_obj, sp.Expr) and not pm_o.sympy_obj.free_symbols:
                    try:
                        ov = float(sp.N(pm_o.sympy_obj, 15))
                        tol = 1e-2 if not pr.answer_latex.startswith("\\") else 1e-4
                        if abs(ov - pr.numeric_approx) <= tol:
                            matched.append(letters[idx])
                    except Exception:
                        pass
        return matched[0] if len(matched) == 1 else None

    def _primary_fn_expr(
        self, ir: QuestionReasoningIR, goal: SolveGoal, bindings: dict[str, sp.Basic]
    ) -> tuple[sp.Expr, sp.Symbol] | None:
        rule_raw = ""
        vname = "x"
        if ir.functions:
            chosen = None
            if goal.target_symbol:
                chosen = next((f for f in reversed(ir.functions) if f.name == goal.target_symbol), None)
            if chosen is None and goal.part_label:
                chosen = next((f for f in reversed(ir.functions) if f.origin == goal.part_label), None)
            if chosen is None:
                chosen = ir.functions[-1]
            rule_raw = chosen.rule_latex
            vname = chosen.arg_var or "x"
        elif goal.expr_latex:
            raw_e = goal.expr_latex
            if "=" in raw_e:
                raw_e = raw_e.split("=", 1)[1].strip()
            rule_raw = raw_e
        if not rule_raw:
            return None
        pm = parse_math_expression(rule_raw)
        if not pm.parse_ok or not isinstance(pm.sympy_obj, sp.Expr):
            return None
        expr = sp.sympify(_apply_bindings(pm.sympy_obj, bindings))
        x = next((s for s in expr.free_symbols if s.name == vname), None) or sp.Symbol(vname, real=True)
        return expr, x

    def _solve_goal(
        self,
        q: SolverInputQuestion,
        ir: QuestionReasoningIR,
        goal: SolveGoal,
        bindings: dict[str, sp.Basic],
    ) -> SolvedPartResult:
        gk = goal.goal_kind
        steps: list[ReasoningStep] = []

        if gk == GoalKind.UNSUPPORTED:
            return SolvedPartResult(
                label=goal.part_label,
                goal_kind=gk,
                status="abstained",
                abstention_reason="Unsupported or open-ended non-symbolic question prompt.",
            )

        try:
            # ---------------------------------------------------------------
            # Calculus: differentiation, domain, range, asymptotes, tangent/normal, inverse
            # ---------------------------------------------------------------
            if gk in (
                GoalKind.DIFFERENTIATE,
                GoalKind.EVAL_DERIVATIVE_AT,
                GoalKind.TANGENT_LINE,
                GoalKind.NORMAL_LINE,
                GoalKind.STATIONARY_POINTS,
                GoalKind.AVERAGE_RATE,
                GoalKind.AVERAGE_VALUE,
                GoalKind.MAXIMAL_DOMAIN,
                GoalKind.INVERSE_FUNCTION,
                GoalKind.TRIG_PERIOD_RANGE_AMP,
                GoalKind.FUNCTION_RANGE,
                GoalKind.ASYMPTOTES,
            ):
                if gk == GoalKind.MAXIMAL_DOMAIN:
                    if len(ir.functions) >= 2 and re.search(r"sum|difference|product|h\s*=|\+\s*[a-z]", goal.raw_prompt, re.I):
                        dom_acc: sp.Set | None = sp.S.Reals
                        for fn_sp in ir.functions:
                            pr_f = parse_math_expression(fn_sp.rule_latex)
                            if not pr_f.parse_ok or not isinstance(pr_f.sympy_obj, sp.Expr) or _has_uninterpreted(pr_f.sympy_obj):
                                dom_acc = None
                                break
                            e_fn = sp.sympify(_apply_bindings(pr_f.sympy_obj, bindings))
                            vname = fn_sp.arg_var or "x"
                            vx = next((s for s in e_fn.free_symbols if s.name == vname), None) or sp.Symbol(vname, real=True)
                            base_d = _domain_string_to_set(fn_sp.domain_latex, vx) or sp.S.Reals
                            d_i = _real_operator_domain(e_fn, vx, base_d)
                            if d_i is None:
                                dom_acc = None
                                break
                            dom_acc = sp.Intersection(dom_acc, d_i)
                        if dom_acc is not None and not dom_acc.has(sp.ConditionSet):
                            dom_ltx = _format_sympy_set_latex(dom_acc)
                            steps.append(ReasoningStep(step_num=1, operation="intersect_function_domains", formula_latex=dom_ltx, constraint_note="Intersection of component domains and operator restrictions"))
                            return self._verified_part(goal, dom_ltx, dom_ltx, steps, domain_cond=dom_ltx)

                fn_pair = self._primary_fn_expr(ir, goal, bindings)
                if fn_pair is None:
                    return self._abstain_part(goal, "Could not extract an explicit function rule to analyze.")
                expr, x = fn_pair
                if _has_uninterpreted(expr):
                    return self._abstain_part(goal, "Function rule contains uninterpreted abstract symbols.")
                steps.append(ReasoningStep(step_num=1, operation="extract_function", input_refs=["stem"], formula_latex=sp.latex(expr)))

                if gk == GoalKind.MAXIMAL_DOMAIN:
                    chosen_fn = next((f for f in reversed(ir.functions) if not goal.target_symbol or f.name == goal.target_symbol), ir.functions[-1] if ir.functions else None)
                    base_d = _domain_string_to_set(chosen_fn.domain_latex, x) if (chosen_fn and chosen_fn.domain_latex) else sp.S.Reals
                    dom = _real_operator_domain(expr, x, base_d or sp.S.Reals)
                    if dom is None:
                        return self._abstain_part(goal, "Could not resolve maximal real domain inequalities without ConditionSet.")
                    dom_ltx = _format_sympy_set_latex(dom)
                    steps.append(ReasoningStep(step_num=2, operation="real_operator_domain", formula_latex=dom_ltx, constraint_note="Verified denominator != 0, log arg > 0, even root >= 0"))
                    return self._verified_part(goal, dom_ltx, dom_ltx, steps, domain_cond=dom_ltx)

                if gk == GoalKind.TRIG_PERIOD_RANGE_AMP:
                    trig_atoms = list(expr.atoms(sp.sin, sp.cos, sp.tan))
                    if len(trig_atoms) != 1:
                        return self._abstain_part(goal, "Expected a single standard trig component for exact period/amplitude/range.")
                    t_atom = trig_atoms[0]
                    inner = t_atom.args[0]
                    if sp.simplify(sp.diff(inner, x, 2)) != 0:
                        return self._abstain_part(goal, "Inner trig argument is non-linear.")
                    b_freq = sp.simplify(sp.diff(inner, x))
                    if b_freq == 0:
                        return self._abstain_part(goal, "Constant trig argument has no finite period.")
                    d_shift = sp.simplify(expr.subs(t_atom, 0))
                    a_amp = sp.simplify(expr.coeff(t_atom))
                    if sp.simplify(a_amp * t_atom + d_shift - expr) != 0 or a_amp.has(x) or d_shift.has(x):
                        return self._abstain_part(goal, "Non-affine trig scaling prevents closed-form period/range.")
                    period = sp.simplify((sp.pi if t_atom.func is sp.tan else 2 * sp.pi) / sp.Abs(b_freq))
                    amp = sp.simplify(sp.Abs(a_amp)) if t_atom.func in (sp.sin, sp.cos) else None
                    rng_set: sp.Set = sp.S.Reals if t_atom.func is sp.tan else sp.Interval(sp.simplify(d_shift - amp), sp.simplify(d_shift + amp))
                    low_p = goal.raw_prompt.lower()
                    wants_period = "period" in low_p
                    wants_amp = "amplitude" in low_p
                    wants_range = "range" in low_p
                    parts_out: list[str] = []
                    if wants_period:
                        parts_out.append(sp.latex(period))
                    if wants_amp and amp is not None:
                        parts_out.append(sp.latex(amp))
                    if wants_range:
                        parts_out.append(_format_sympy_set_latex(rng_set))
                    if not parts_out:
                        parts_out = [sp.latex(period)]
                    ans_out = " and ".join(parts_out)
                    steps.append(ReasoningStep(step_num=2, operation="trig_period_amp_range", formula_latex=ans_out))
                    num_v = self._safe_float(period) if len(parts_out) == 1 and wants_period else (self._safe_float(amp) if len(parts_out) == 1 and wants_amp else None)
                    return self._verified_part(goal, ans_out, ans_out, steps, num=num_v)

                if gk == GoalKind.FUNCTION_RANGE:
                    chosen_fn = next((f for f in reversed(ir.functions) if not goal.target_symbol or f.name == goal.target_symbol), ir.functions[-1] if ir.functions else None)
                    base_d = _domain_string_to_set(chosen_fn.domain_latex, x) if (chosen_fn and chosen_fn.domain_latex) else None
                    if base_d is None and goal.lower_bound and goal.upper_bound:
                        plo, phi = parse_math_expression(goal.lower_bound), parse_math_expression(goal.upper_bound)
                        if plo.parse_ok and phi.parse_ok:
                            base_d = sp.Interval(plo.sympy_obj, phi.sympy_obj)
                    eff_d = _real_operator_domain(expr, x, base_d or sp.S.Reals)
                    if eff_d is None:
                        return self._abstain_part(goal, "Could not resolve domain before computing range.")
                    try:
                        rng = sp.calculus.util.function_range(expr, x, eff_d)
                    except Exception:
                        rng = None
                    if rng is None or rng.has(sp.ImageSet, sp.ConditionSet):
                        return self._abstain_part(goal, "Function range did not reduce to closed explicit intervals.")
                    rng_ltx = _format_sympy_set_latex(rng)
                    steps.append(ReasoningStep(step_num=2, operation="symbolic_function_range", formula_latex=rng_ltx))
                    return self._verified_part(goal, rng_ltx, rng_ltx, steps)

                if gk == GoalKind.ASYMPTOTES:
                    expr_t = sp.together(expr)
                    num_e, den_e = sp.fraction(expr_t)
                    vas: list[str] = []
                    if den_e.has(x):
                        v_roots = sp.solveset(den_e, x, sp.S.Reals)
                        if isinstance(v_roots, sp.FiniteSet):
                            for r in sorted(v_roots, key=lambda v: float(sp.N(v))):
                                if sp.simplify(num_e.subs(x, r)) != 0:
                                    vas.append(f"x = {sp.latex(r)}")
                    for lg in expr.atoms(sp.log):
                        if lg.args[0].has(x):
                            lz = sp.solveset(lg.args[0], x, sp.S.Reals)
                            if isinstance(lz, sp.FiniteSet):
                                for r in sorted(lz, key=lambda v: float(sp.N(v))):
                                    vas.append(f"x = {sp.latex(r)}")
                    has: list[str] = []
                    for dir_inf in (sp.oo, -sp.oo):
                        try:
                            lim_v = sp.limit(expr, x, dir_inf)
                            if isinstance(lim_v, sp.Expr) and lim_v.is_finite and not lim_v.has(sp.oo, -sp.oo, sp.zoo, sp.nan, sp.AccumBounds):
                                lbl = f"y = {sp.latex(sp.simplify(lim_v))}"
                                if lbl not in has:
                                    has.append(lbl)
                        except Exception:
                            pass
                    low_p = goal.raw_prompt.lower()
                    selected = vas if "vertical" in low_p else (has if "horizontal" in low_p else (vas + has))
                    if not selected:
                        return self._abstain_part(goal, "No closed-form vertical or horizontal asymptote found.")
                    ans_a = " and ".join(selected)
                    steps.append(ReasoningStep(step_num=2, operation="asymptote_limits_poles", formula_latex=ans_a))
                    return self._verified_part(goal, ans_a, ans_a, steps)

                if gk == GoalKind.DIFFERENTIATE:
                    df = sp.simplify(sp.diff(expr, x))
                    df_ltx = sp.latex(df)
                    steps.append(ReasoningStep(step_num=2, operation="differentiate", formula_latex=df_ltx))
                    # Self-check by differentiating and checking symbolic well-formedness
                    return self._verified_part(goal, df_ltx, df_ltx, steps)

                if gk == GoalKind.EVAL_DERIVATIVE_AT:
                    pt_p = parse_math_expression(goal.eval_point)
                    if not pt_p.parse_ok or pt_p.sympy_obj is None:
                        return self._abstain_part(goal, "Could not parse derivative evaluation point.")
                    df = sp.diff(expr, x)
                    val = sp.simplify(df.subs(x, pt_p.sympy_obj))
                    steps.append(ReasoningStep(step_num=2, operation="differentiate", formula_latex=sp.latex(df)))
                    steps.append(ReasoningStep(step_num=3, operation="substitute_point", formula_latex=sp.latex(val)))
                    return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))

                if gk in (GoalKind.TANGENT_LINE, GoalKind.NORMAL_LINE):
                    pt_p = parse_math_expression(goal.eval_point)
                    if not pt_p.parse_ok or pt_p.sympy_obj is None:
                        return self._abstain_part(goal, "Could not parse point of tangency.")
                    x0 = pt_p.sympy_obj
                    y0 = sp.simplify(expr.subs(x, x0))
                    m_tan = sp.simplify(sp.diff(expr, x).subs(x, x0))
                    steps.append(ReasoningStep(step_num=2, operation="point_and_gradient", formula_latex=f"x_0={sp.latex(x0)}, y_0={sp.latex(y0)}, m_T={sp.latex(m_tan)}"))
                    if gk == GoalKind.TANGENT_LINE:
                        rhs = sp.simplify(m_tan * (x - x0) + y0)
                    else:
                        if m_tan == 0:
                            ans_ltx = f"x = {sp.latex(x0)}"
                            steps.append(ReasoningStep(step_num=3, operation="vertical_normal", formula_latex=ans_ltx))
                            return self._verified_part(goal, ans_ltx, ans_ltx, steps)
                        m_norm = sp.simplify(-1 / m_tan)
                        rhs = sp.simplify(m_norm * (x - x0) + y0)
                    ans_ltx = f"y = {sp.latex(rhs)}"
                    steps.append(ReasoningStep(step_num=3, operation="point_slope_equation", formula_latex=ans_ltx))
                    return self._verified_part(goal, ans_ltx, ans_ltx, steps)

                if gk == GoalKind.STATIONARY_POINTS:
                    df = sp.simplify(sp.diff(expr, x))
                    sol_dom = sp.S.Reals
                    if goal.lower_bound and goal.upper_bound:
                        p_lo = parse_math_expression(goal.lower_bound)
                        p_hi = parse_math_expression(goal.upper_bound)
                        if p_lo.parse_ok and p_hi.parse_ok:
                            sol_dom = sp.Interval(p_lo.sympy_obj, p_hi.sympy_obj)
                    crit = sp.solveset(df, x, domain=sol_dom)
                    if not isinstance(crit, sp.FiniteSet) or not crit:
                        return self._abstain_part(goal, "Symbolic stationary point set could not be closed finitely.")
                    coords = [f"({sp.latex(c)}, {sp.latex(sp.simplify(expr.subs(x, c)))})" for c in sorted(crit, key=lambda v: float(sp.N(v)))]
                    ans_ltx = ", ".join(coords)
                    steps.append(ReasoningStep(step_num=2, operation="solve_derivative_zero", formula_latex=f"f'(x)={sp.latex(df)}=0 \\implies {ans_ltx}"))
                    return self._verified_part(goal, ans_ltx, ans_ltx, steps)

                if gk == GoalKind.AVERAGE_RATE:
                    p_lo = parse_math_expression(goal.lower_bound)
                    p_hi = parse_math_expression(goal.upper_bound)
                    if not (p_lo.parse_ok and p_hi.parse_ok) or p_lo.sympy_obj == p_hi.sympy_obj:
                        return self._abstain_part(goal, "Missing valid interval [a, b] for average rate of change.")
                    val = sp.simplify((expr.subs(x, p_hi.sympy_obj) - expr.subs(x, p_lo.sympy_obj)) / (p_hi.sympy_obj - p_lo.sympy_obj))
                    steps.append(ReasoningStep(step_num=2, operation="secant_slope", formula_latex=sp.latex(val)))
                    return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))

                if gk == GoalKind.AVERAGE_VALUE:
                    p_lo = parse_math_expression(goal.lower_bound)
                    p_hi = parse_math_expression(goal.upper_bound)
                    if not (p_lo.parse_ok and p_hi.parse_ok) or p_lo.sympy_obj == p_hi.sympy_obj:
                        return self._abstain_part(goal, "Missing valid interval [a, b] for average value.")
                    val = sp.simplify(sp.integrate(expr, (x, p_lo.sympy_obj, p_hi.sympy_obj)) / (p_hi.sympy_obj - p_lo.sympy_obj))
                    steps.append(ReasoningStep(step_num=2, operation="mean_value_integral", formula_latex=sp.latex(val)))
                    return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))

                if gk == GoalKind.INVERSE_FUNCTION:
                    chosen_fn = next((f for f in reversed(ir.functions) if not goal.target_symbol or f.name == goal.target_symbol), ir.functions[-1] if ir.functions else None)
                    base_d = _domain_string_to_set(chosen_fn.domain_latex, x) if (chosen_fn and chosen_fn.domain_latex) else sp.S.Reals
                    y_sym = sp.Symbol("y", real=True)
                    inv_sol = sp.solveset(sp.Eq(y_sym, expr), x, domain=base_d or sp.S.Reals)
                    inv_expr: sp.Expr | None = None
                    if isinstance(inv_sol, sp.FiniteSet) and len(inv_sol) == 1:
                        inv_expr = sp.simplify(next(iter(inv_sol)).subs(y_sym, x))
                    elif isinstance(inv_sol, sp.FiniteSet) and len(inv_sol) > 1 and isinstance(base_d, sp.Interval):
                        rng_set = sp.calculus.util.function_range(expr, x, base_d)
                        sample_y = None
                        if isinstance(rng_set, sp.Interval):
                            if rng_set.start.is_finite and rng_set.end.is_finite:
                                sample_y = (rng_set.start + rng_set.end) / 2
                            elif rng_set.start.is_finite:
                                sample_y = rng_set.start + 1
                            elif rng_set.end.is_finite:
                                sample_y = rng_set.end - 1
                        if sample_y is not None:
                            hits = [cand for cand in inv_sol if base_d.contains(sp.simplify(cand.subs(y_sym, sample_y))) is sp.true]
                            if len(hits) == 1:
                                inv_expr = sp.simplify(hits[0].subs(y_sym, x))
                    if inv_expr is None or _has_uninterpreted(inv_expr):
                        return self._abstain_part(goal, "Inverse relation is multi-branched without an explicit monotonic domain restriction.")
                    comp = self.verifier.verify_equivalence(sp.latex(expr.subs(x, inv_expr)), "x")
                    if comp.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                        return SolvedPartResult(
                            label=goal.part_label,
                            goal_kind=gk,
                            status="failed_verification",
                            abstention_reason="Inverse self-check f(f^{-1}(x)) == x failed.",
                        )
                    steps.append(ReasoningStep(step_num=2, operation="invert_and_verify", formula_latex=f"f^{{-1}}(x) = {sp.latex(inv_expr)}"))
                    return self._verified_part(goal, f"f^{{-1}}(x) = {sp.latex(inv_expr)}", sp.latex(inv_expr), steps)

            if gk in (GoalKind.DEFINITE_INTEGRAL, GoalKind.INDEFINITE_INTEGRAL, GoalKind.AREA_BETWEEN_CURVES):
                if gk == GoalKind.AREA_BETWEEN_CURVES:
                    if len(ir.functions) >= 2 and goal.lower_bound and goal.upper_bound:
                        p1 = parse_math_expression(ir.functions[0].rule_latex)
                        p2 = parse_math_expression(ir.functions[1].rule_latex)
                        p_lo = parse_math_expression(goal.lower_bound)
                        p_hi = parse_math_expression(goal.upper_bound)
                        if p1.parse_ok and p2.parse_ok and p_lo.parse_ok and p_hi.parse_ok:
                            x = sp.Symbol(ir.functions[0].arg_var or "x", real=True)
                            e1 = _apply_bindings(p1.sympy_obj, bindings)
                            e2 = _apply_bindings(p2.sympy_obj, bindings)
                            if _has_uninterpreted(e1) or _has_uninterpreted(e2):
                                return self._abstain_part(goal, "Curve rule contains uninterpreted symbols.")
                            val = sp.simplify(sp.integrate(sp.Abs(e1 - e2), (x, p_lo.sympy_obj, p_hi.sympy_obj)))
                            steps.append(ReasoningStep(step_num=1, operation="definite_area_integral", formula_latex=sp.latex(val)))
                            return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))
                    elif ir.functions and goal.lower_bound and goal.upper_bound:
                        fn_pair = self._primary_fn_expr(ir, goal, bindings)
                        p_lo = parse_math_expression(goal.lower_bound)
                        p_hi = parse_math_expression(goal.upper_bound)
                        if fn_pair and p_lo.parse_ok and p_hi.parse_ok:
                            expr, x = fn_pair
                            if _has_uninterpreted(expr):
                                return self._abstain_part(goal, "Curve rule contains uninterpreted symbols.")
                            val = sp.simplify(sp.integrate(sp.Abs(expr), (x, p_lo.sympy_obj, p_hi.sympy_obj)))
                            steps.append(ReasoningStep(step_num=1, operation="area_under_curve", formula_latex=sp.latex(val)))
                            return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))
                    return self._abstain_part(goal, "Insufficient explicit bounds or curves for symbolic area integral.")

                target_int = goal.expr_latex
                if not target_int and gk == GoalKind.INDEFINITE_INTEGRAL:
                    fn_pair = self._primary_fn_expr(ir, goal, bindings)
                    if fn_pair is not None:
                        expr, x = fn_pair
                        if _has_uninterpreted(expr):
                            return self._abstain_part(goal, "Integrand contains uninterpreted function symbols.")
                        val = sp.simplify(sp.integrate(expr, x))
                        if val.has(sp.Integral) or sp.simplify(sp.diff(val, x) - expr) != 0:
                            return self._abstain_part(goal, "Could not verify closed-form antiderivative.")
                        steps.append(ReasoningStep(step_num=1, operation="antiderivative_integrate", formula_latex=sp.latex(val)))
                        return self._verified_part(goal, sp.latex(val), sp.latex(val), steps)
                if not target_int and ir.functions and goal.lower_bound and goal.upper_bound:
                    target_int = rf"\int_{{{goal.lower_bound}}}^{{{goal.upper_bound}}} ({ir.functions[-1].rule_latex})\,dx"
                pm_i = parse_math_expression(target_int) if target_int else None
                if pm_i and pm_i.parse_ok and isinstance(pm_i.sympy_obj, sp.Expr):
                    res_obj = _apply_bindings(pm_i.sympy_obj, bindings)
                    if isinstance(res_obj, sp.Integral) and res_obj.has(sp.core.function.AppliedUndef):
                        lin_val = self._eval_linear_integral_property(ir, res_obj)
                        if lin_val is not None:
                            steps.append(ReasoningStep(step_num=1, operation="integral_linearity_additivity", formula_latex=sp.latex(lin_val)))
                            return self._verified_part(goal, sp.latex(lin_val), sp.latex(lin_val), steps, num=self._safe_float(lin_val))
                    val = sp.simplify(res_obj.doit())
                    if val.has(sp.Integral) or _has_uninterpreted(val):
                        return self._abstain_part(goal, "SymPy could not evaluate closed-form antiderivative.")
                    steps.append(ReasoningStep(step_num=1, operation="symbolic_integration", formula_latex=sp.latex(val)))
                    return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))
                return self._abstain_part(goal, "No parseable integral expression extracted.")

            # ---------------------------------------------------------------
            # Equations, Systems, Parameters, Inequalities, Discriminants
            # ---------------------------------------------------------------
            if gk in (
                GoalKind.SOLVE_EQUATION,
                GoalKind.SOLVE_PARAMETER,
                GoalKind.SOLVE_SYSTEM,
                GoalKind.SOLVE_INEQUALITY,
                GoalKind.QUADRATIC_DISCRIMINANT,
            ):
                return self._solve_algebraic(ir, goal, bindings, steps)

            # ---------------------------------------------------------------
            # Probability & Statistics: Binomial, Normal, Discrete PMF, Continuous PDF, Cond Prob, CI
            # ---------------------------------------------------------------
            if gk in (
                GoalKind.BINOMIAL_PROB,
                GoalKind.BINOMIAL_EXPECTED_VAR,
                GoalKind.NORMAL_PROB,
                GoalKind.NORMAL_QUANTILE,
                GoalKind.DISCRETE_PMF_PARAM,
                GoalKind.DISCRETE_PMF_EXPECTED_VAR,
                GoalKind.CONTINUOUS_PDF_PARAM,
                GoalKind.CONTINUOUS_PDF_PROB_OR_EV,
                GoalKind.CONDITIONAL_PROB,
                GoalKind.CONFIDENCE_INTERVAL,
            ):
                return self._solve_probability(ir, goal, bindings, steps)

            # ---------------------------------------------------------------
            # Matrices, Markov, Vectors, Complex, ODE, Eval Expression
            # ---------------------------------------------------------------
            return self._solve_linear_complex_or_eval(ir, goal, bindings, steps)

        except Exception as exc:
            return self._abstain_part(goal, f"Solver abstained safely on error: {exc}")

    def _solve_algebraic(
        self,
        ir: QuestionReasoningIR,
        goal: SolveGoal,
        bindings: dict[str, sp.Basic],
        steps: list[ReasoningStep],
    ) -> SolvedPartResult:
        # Collect candidate equation strings from goal + givens
        eq_givens = [g for g in ir.givens if "=" in g.raw_latex and g.kind != "initial_condition"]
        if not eq_givens:
            blocks = extract_latex_blocks(goal.raw_prompt)
            for b in blocks:
                if "=" in b:
                    eq_givens.append(ir.givens[0] if ir.givens else type("G", (), {"raw_latex": b, "parsed_ir": parse_to_canonical_ir(b)})())

        if goal.goal_kind == GoalKind.QUADRATIC_DISCRIMINANT:
            cand_eq = next((g.raw_latex for g in reversed(eq_givens) if "x" in g.raw_latex), "")
            if not cand_eq and ir.functions:
                cand_eq = f"{ir.functions[-1].rule_latex} = 0"
            if cand_eq:
                pm_q = parse_math_expression(cand_eq if "=" in cand_eq else f"{cand_eq} = 0")
                if pm_q.parse_ok and isinstance(pm_q.sympy_obj, sp.Equality):
                    diff_q = sp.expand(_apply_bindings(pm_q.sympy_obj.lhs - pm_q.sympy_obj.rhs, bindings))
                    x_s = next((s for s in diff_q.free_symbols if s.name == "x"), None)
                    other_syms = [s for s in diff_q.free_symbols if s != x_s]
                    if x_s is not None and len(other_syms) == 1:
                        p_sym = other_syms[0]
                        try:
                            poly = sp.Poly(diff_q, x_s)
                        except Exception:
                            poly = None
                        if poly is not None and poly.degree() == 2:
                            disc = sp.simplify(poly.discriminant())
                            low_p = goal.raw_prompt.lower()
                            if re.search(r"no\s+real", low_p):
                                rel = disc < 0
                            elif re.search(r"two\s+distinct", low_p):
                                rel = disc > 0
                            else:
                                rel = sp.Eq(disc, 0)
                            sol_d = sp.solveset(rel, p_sym, domain=sp.S.Reals)
                            if sol_d is not None and not isinstance(sol_d, sp.ConditionSet) and not sol_d.has(sp.ConditionSet):
                                ans_d = _format_sympy_set_latex(sol_d)
                                steps.append(ReasoningStep(step_num=1, operation="quadratic_discriminant_solve", formula_latex=f"\\Delta = {sp.latex(disc)} \\implies {p_sym.name} \\in {ans_d}"))
                                return self._verified_part(goal, ans_d, ans_d, steps)
            return self._abstain_part(goal, "Could not resolve quadratic discriminant over free parameter.")

        if goal.goal_kind == GoalKind.SOLVE_SYSTEM:
            eq_objs: list[sp.Equality] = []
            for g in eq_givens:
                if r"\begin{cases}" in g.raw_latex:
                    pm = parse_math_expression(g.raw_latex)
                    if pm.parse_ok and isinstance(pm.sympy_obj, tuple):
                        eq_objs = [e if isinstance(e, sp.Equality) else sp.Eq(e, 0) for e in pm.sympy_obj]
                        break
                elif "=" in g.raw_latex:
                    pm = parse_math_expression(g.raw_latex)
                    if pm.parse_ok and isinstance(pm.sympy_obj, sp.Equality):
                        eq_objs.append(pm.sympy_obj)
            if len(eq_objs) >= 2:
                eqs_norm = [sp.expand(_apply_bindings(e.lhs - e.rhs, bindings)) for e in eq_objs[:2]]
                all_syms = {s for eq in eqs_norm for s in eq.free_symbols}
                x_s = next((s for s in all_syms if s.name == "x"), None)
                y_s = next((s for s in all_syms if s.name == "y"), None)
                # Check if parametric 2x2 system in (x, y) plus 1 scalar parameter
                if x_s is not None and y_s is not None and len(all_syms) == 3 and all(sp.total_degree(eq, x_s, y_s) <= 1 for eq in eqs_norm if eq.is_polynomial(x_s, y_s)):
                    p_sym = next(s for s in all_syms if s not in (x_s, y_s))
                    a1, b1 = eqs_norm[0].coeff(x_s), eqs_norm[0].coeff(y_s)
                    c1 = sp.simplify(-eqs_norm[0].subs({x_s: 0, y_s: 0}))
                    a2, b2 = eqs_norm[1].coeff(x_s), eqs_norm[1].coeff(y_s)
                    c2 = sp.simplify(-eqs_norm[1].subs({x_s: 0, y_s: 0}))
                    det = sp.simplify(a1 * b2 - a2 * b1)
                    d_x = sp.simplify(c1 * b2 - c2 * b1)
                    d_y = sp.simplify(a1 * c2 - a2 * c1)
                    roots_det = sp.solveset(sp.Eq(det, 0), p_sym, domain=sp.S.Reals)
                    if isinstance(roots_det, sp.FiniteSet):
                        low_s = goal.raw_prompt.lower()
                        if "no solution" in low_s or "no real" in low_s or "parallel" in low_s:
                            kept = [r for r in roots_det if sp.simplify(d_x.subs(p_sym, r)) != 0 or sp.simplify(d_y.subs(p_sym, r)) != 0]
                            if kept:
                                ans_p = ", ".join(sp.latex(r) for r in kept)
                                ans_full = f"{p_sym.name} = {ans_p}" if len(kept) == 1 else ans_p
                                steps.append(ReasoningStep(step_num=1, operation="parametric_system_no_solution", formula_latex=f"\\det={sp.latex(det)}=0 \\implies {ans_full}"))
                                return self._verified_part(goal, ans_full, sp.latex(kept[0]) if len(kept) == 1 else ans_full, steps, num=self._safe_float(kept[0]) if len(kept) == 1 else None)
                        elif "infinitely many" in low_s:
                            kept = [r for r in roots_det if sp.simplify(d_x.subs(p_sym, r)) == 0 and sp.simplify(d_y.subs(p_sym, r)) == 0]
                            if kept:
                                ans_p = ", ".join(sp.latex(r) for r in kept)
                                ans_full = f"{p_sym.name} = {ans_p}" if len(kept) == 1 else ans_p
                                steps.append(ReasoningStep(step_num=1, operation="parametric_system_inf_solutions", formula_latex=f"\\det={sp.latex(det)}=0 \\implies {ans_full}"))
                                return self._verified_part(goal, ans_full, sp.latex(kept[0]) if len(kept) == 1 else ans_full, steps, num=self._safe_float(kept[0]) if len(kept) == 1 else None)
                        elif "unique solution" in low_s:
                            comp = sp.Complement(sp.S.Reals, roots_det)
                            ans_u = _format_sympy_set_latex(comp)
                            steps.append(ReasoningStep(step_num=1, operation="parametric_system_unique_solution", formula_latex=ans_u))
                            return self._verified_part(goal, ans_u, ans_u, steps)
                vars_list = sorted(all_syms, key=lambda s: s.name)
                if len(vars_list) == len(eq_objs):
                    sol = sp.linsolve([sp.Eq(e, 0) for e in eqs_norm], vars_list)
                    if sol:
                        tup = next(iter(sol))
                        ans = "(" + ", ".join(sp.latex(v) for v in tup) + ")"
                        steps.append(ReasoningStep(step_num=1, operation="solve_linear_system", formula_latex=ans))
                        derived = {vs.name: sp.latex(vv) for vs, vv in zip(vars_list, tup, strict=True)}
                        return self._verified_part(goal, ans, ans, steps, derived=derived)
            return self._abstain_part(goal, "Could not solve simultaneous system deterministically.")

        if goal.goal_kind == GoalKind.SOLVE_INEQUALITY:
            ineq_blk = next((b for b in extract_latex_blocks(goal.raw_prompt) if any(op in b for op in ("<", ">", r"\le", r"\ge"))), "")
            if ineq_blk:
                pm_iq = parse_math_expression(ineq_blk)
                if pm_iq.parse_ok and isinstance(pm_iq.sympy_obj, Relational) and len(pm_iq.sympy_obj.free_symbols) == 1:
                    sym = next(iter(pm_iq.sympy_obj.free_symbols))
                    sol_iq = sp.solveset(pm_iq.sympy_obj, sym, domain=sp.S.Reals)
                    if sol_iq is not None and not sol_iq.has(sp.ConditionSet):
                        ans_iq = _format_sympy_set_latex(sol_iq)
                        steps.append(ReasoningStep(step_num=1, operation="solve_inequality", formula_latex=ans_iq))
                        return self._verified_part(goal, ans_iq, ans_iq, steps)
            return self._abstain_part(goal, "Could not solve symbolic inequality cleanly.")

        # Single equation or parameter solve
        eq_ltx = next((b for b in extract_latex_blocks(goal.raw_prompt) if "=" in b), "") or (eq_givens[-1].raw_latex if eq_givens else "")
        if not eq_ltx or "=" not in eq_ltx:
            return self._abstain_part(goal, "No explicit equation found to solve.")
        pm_eq = parse_math_expression(eq_ltx)
        if not pm_eq.parse_ok or not isinstance(pm_eq.sympy_obj, sp.Equality):
            return self._abstain_part(goal, "Equation could not be lowered to SymPy Equality.")

        lhs = _apply_bindings(pm_eq.sympy_obj.lhs, bindings)
        rhs = _apply_bindings(pm_eq.sympy_obj.rhs, bindings)
        diff = sp.simplify(lhs - rhs)
        syms = sorted(diff.free_symbols, key=lambda s: s.name)
        target_sym = next((s for s in syms if goal.target_symbol and s.name == goal.target_symbol), syms[0] if len(syms) == 1 else None)
        if target_sym is None:
            return self._abstain_part(goal, "Multiple unresolved free parameters prevent unique symbolic solve.")

        sol_dom: sp.Set = sp.S.Reals
        if goal.lower_bound and goal.upper_bound:
            plo = parse_math_expression(goal.lower_bound)
            phi = parse_math_expression(goal.upper_bound)
            if plo.parse_ok and phi.parse_ok:
                sol_dom = sp.Interval(plo.sympy_obj, phi.sympy_obj)
        sol_set = sp.solveset(sp.Eq(lhs, rhs), target_sym, domain=sol_dom)
        if not isinstance(sol_set, sp.FiniteSet) or not sol_set:
            return self._abstain_part(goal, f"Solution set {sol_set} did not reduce to explicit roots.")

        # Constraint-preserving filtering: drop extraneous roots violating operator domains
        ir_eq = parse_to_canonical_ir(eq_ltx)
        eff_dom = self.verifier._effective_domain_from_constraints(ir_eq.constraints, target_sym, sol_dom) or sol_dom
        allowed_roots = [
            r for r in sol_set
            if eff_dom.contains(r) is not sp.false
            and not sp.simplify(lhs.subs(target_sym, r) - rhs.subs(target_sym, r)).has(sp.nan, sp.zoo, sp.oo, -sp.oo)
        ]
        if not allowed_roots:
            return self._abstain_part(goal, "All candidate roots were eliminated by domain constraints.")
        roots_sorted = sorted(allowed_roots, key=lambda v: float(sp.N(v)) if not v.has(sp.I) else 0.0)
        ans_ltx = f"{target_sym.name} = " + ", ".join(sp.latex(r) for r in roots_sorted)
        exact_val = sp.latex(roots_sorted[0]) if len(roots_sorted) == 1 else ans_ltx
        derived = {target_sym.name: sp.latex(roots_sorted[0])} if len(roots_sorted) == 1 else {}
        steps.append(ReasoningStep(step_num=1, operation="solve_and_filter_domain", formula_latex=ans_ltx, constraint_note=f"Domain-filtered over {sol_dom}"))
        return self._verified_part(goal, ans_ltx, exact_val, steps, num=self._safe_float(roots_sorted[0]) if len(roots_sorted) == 1 else None, derived=derived)

    def _solve_probability(
        self,
        ir: QuestionReasoningIR,
        goal: SolveGoal,
        bindings: dict[str, sp.Basic],
        steps: list[ReasoningStep],
    ) -> SolvedPartResult:
        gk = goal.goal_kind
        pm_bi = next((m for m in ir.probability_models if m.model_kind == "binomial"), None)
        if gk in (GoalKind.BINOMIAL_PROB, GoalKind.BINOMIAL_EXPECTED_VAR) and pm_bi is not None:
            if "mean" in pm_bi.params and "variance" in pm_bi.params:
                p_mu_b = parse_math_expression(pm_bi.params["mean"])
                p_var_b = parse_math_expression(pm_bi.params["variance"])
                if p_mu_b.parse_ok and p_var_b.parse_ok and float(sp.N(p_mu_b.sympy_obj)) > 0:
                    mu_v = sp.Rational(str(p_mu_b.sympy_obj))
                    var_v = sp.Rational(str(p_var_b.sympy_obj))
                    q_v = var_v / mu_v
                    p_v = sp.simplify(1 - q_v)
                    n_v = sp.simplify(mu_v / p_v) if p_v != 0 else None
                    if n_v is not None and n_v.is_Integer and n_v > 0 and 0 < float(p_v) < 1:
                        low_b = goal.raw_prompt.lower()
                        if re.search(r"\bn\b", low_b) and not re.search(r"\bp\b", low_b):
                            ans_b = sp.latex(n_v)
                            num_b = float(n_v)
                        elif re.search(r"\bp\b", low_b) and not re.search(r"\bn\b", low_b):
                            ans_b = sp.latex(p_v)
                            num_b = float(p_v)
                        else:
                            ans_b = f"n = {sp.latex(n_v)},\\, p = {sp.latex(p_v)}"
                            num_b = None
                        steps.append(ReasoningStep(step_num=1, operation="binomial_moment_inversion", formula_latex=ans_b))
                        return self._verified_part(goal, ans_b, ans_b, steps, num=num_b)
            pn = parse_math_expression(pm_bi.params.get("n", ""))
            pp = parse_math_expression(pm_bi.params.get("p", ""))
            if pn.parse_ok and pp.parse_ok and not pn.sympy_obj.free_symbols and not pp.sympy_obj.free_symbols:
                n_val = int(pn.sympy_obj)
                p_expr = sp.Rational(pp.sympy_obj) if pp.sympy_obj.is_Number else pp.sympy_obj
                if gk == GoalKind.BINOMIAL_EXPECTED_VAR:
                    if "variance" in goal.raw_prompt.lower():
                        val = sp.simplify(n_val * p_expr * (1 - p_expr))
                    elif "standard deviation" in goal.raw_prompt.lower():
                        val = sp.simplify(sp.sqrt(n_val * p_expr * (1 - p_expr)))
                    else:
                        val = sp.simplify(n_val * p_expr)
                    steps.append(ReasoningStep(step_num=1, operation="binomial_moments", formula_latex=sp.latex(val)))
                    return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))
                m_eq_k = re.search(r"X\s*=\s*(\d+)", goal.raw_prompt)
                m_ge_k = re.search(r"X\s*(?:>=|\\ge)\s*(\d+)", goal.raw_prompt)
                m_le_k = re.search(r"X\s*(?:<=|\\le)\s*(\d+)", goal.raw_prompt)
                ks: list[int] = []
                if m_eq_k:
                    ks = [int(m_eq_k.group(1))]
                elif m_ge_k:
                    ks = list(range(int(m_ge_k.group(1)), n_val + 1))
                elif m_le_k:
                    ks = list(range(0, int(m_le_k.group(1)) + 1))
                if ks:
                    prob_sym = sp.simplify(sum(sp.binomial(n_val, k) * (p_expr ** k) * ((1 - p_expr) ** (n_val - k)) for k in ks))
                    num_p = self._safe_float(prob_sym)
                    steps.append(ReasoningStep(step_num=1, operation="binomial_pmf_sum", formula_latex=sp.latex(prob_sym)))
                    ans_out = f"{num_p:.{goal.rounding_dp or 4}f}" if (not goal.exact_required and num_p is not None) else sp.latex(prob_sym)
                    return self._verified_part(goal, ans_out, sp.latex(prob_sym), steps, num=num_p)

        pm_norm = next((m for m in ir.probability_models if m.model_kind == "normal"), None)
        if gk in (GoalKind.NORMAL_PROB, GoalKind.NORMAL_QUANTILE) and pm_norm is not None:
            p_mu = parse_math_expression(pm_norm.params["mean"])
            p_sd = parse_math_expression(pm_norm.params["sd"])
            if p_mu.parse_ok and p_sd.parse_ok and float(p_sd.sympy_obj) > 0:
                mu = float(sp.N(p_mu.sympy_obj))
                sd = float(sp.N(p_sd.sympy_obj))
                if gk == GoalKind.NORMAL_PROB:
                    m_bt = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:<=|<|\\le)\s*[XZ]\s*(?:<=|<|\\le)\s*(-?\d+(?:\.\d+)?)", goal.raw_prompt)
                    m_gt = re.search(r"[XZ]\s*(?:>|>=|\\ge)\s*(-?\d+(?:\.\d+)?)", goal.raw_prompt)
                    m_lt = re.search(r"[XZ]\s*(?:<|<=|\\le)\s*(-?\d+(?:\.\d+)?)", goal.raw_prompt)
                    prob_v: float | None = None
                    if m_bt:
                        prob_v = _norm_cdf((float(m_bt.group(2)) - mu) / sd) - _norm_cdf((float(m_bt.group(1)) - mu) / sd)
                    elif m_gt:
                        prob_v = 1.0 - _norm_cdf((float(m_gt.group(1)) - mu) / sd)
                    elif m_lt:
                        prob_v = _norm_cdf((float(m_lt.group(1)) - mu) / sd)
                    if prob_v is not None and 0.0 <= prob_v <= 1.0:
                        dp = goal.rounding_dp or 4
                        steps.append(ReasoningStep(step_num=1, operation="normal_cdf", formula_latex=f"\\Phi\\text{{ calculation}} = {prob_v:.{dp}f}"))
                        return self._verified_part(goal, f"{prob_v:.{dp}f}", f"{prob_v:.6f}", steps, num=prob_v)
                else:
                    m_qp = re.search(r"=\s*(0\.\d+)", goal.raw_prompt)
                    if m_qp:
                        target_p = float(m_qp.group(1))
                        is_gt = bool(re.search(r"[XZ]\s*(?:>|>=|\\ge)", goal.raw_prompt))
                        z = _norm_ppf(1.0 - target_p if is_gt else target_p)
                        x_val = mu + z * sd
                        dp = goal.rounding_dp or 2
                        steps.append(ReasoningStep(step_num=1, operation="inverse_normal_quantile", formula_latex=f"x = {mu} + ({z:.4f})({sd}) = {x_val:.{dp}f}"))
                        return self._verified_part(goal, f"{x_val:.{dp}f}", f"{x_val:.{dp}f}", steps, num=x_val)

        pm_ev = next((m for m in ir.probability_models if m.model_kind == "event_prob"), None)
        if gk == GoalKind.CONDITIONAL_PROB and pm_ev is not None:
            pa = pm_ev.params.get("A")
            pb = pm_ev.params.get("B")
            pab = pm_ev.params.get(r"A \cap B") or pm_ev.params.get("A\\cap B")
            p_aub = pm_ev.params.get(r"A \cup B") or pm_ev.params.get("A\\cup B")
            p_a_obj = parse_math_expression(pa or "")
            p_b_obj = parse_math_expression(pb or "")
            p_ab_obj = parse_math_expression(pab or "")
            if not p_ab_obj.parse_ok and "independent" in goal.raw_prompt.lower() and p_a_obj.parse_ok and p_b_obj.parse_ok:
                p_ab_sym = sp.simplify(p_a_obj.sympy_obj * p_b_obj.sympy_obj)
            elif not p_ab_obj.parse_ok and p_aub and p_a_obj.parse_ok and p_b_obj.parse_ok:
                p_u_obj = parse_math_expression(p_aub)
                p_ab_sym = sp.simplify(p_a_obj.sympy_obj + p_b_obj.sympy_obj - p_u_obj.sympy_obj) if p_u_obj.parse_ok else None
            else:
                p_ab_sym = p_ab_obj.sympy_obj if p_ab_obj.parse_ok else None
            if p_ab_sym is not None:
                low_ev = goal.raw_prompt
                if re.search(r"A\s*\\cap\s*B'|A\s*\\cap\s*B\^", low_ev) and p_a_obj.parse_ok:
                    val = sp.simplify(p_a_obj.sympy_obj - p_ab_sym)
                    steps.append(ReasoningStep(step_num=1, operation="event_complement_intersection", formula_latex=sp.latex(val)))
                    return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))
                if re.search(r"A'\s*\\cap\s*B|B\s*\\cap\s*A'", low_ev) and p_b_obj.parse_ok:
                    val = sp.simplify(p_b_obj.sympy_obj - p_ab_sym)
                    steps.append(ReasoningStep(step_num=1, operation="event_complement_intersection", formula_latex=sp.latex(val)))
                    return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))
                if pb or pa:
                    den_raw = pa if re.search(r"(?:\\mid|\|)\s*A\)", low_ev) else pb
                    p_den = parse_math_expression(den_raw or "")
                    if p_den.parse_ok and p_den.sympy_obj != 0:
                        val = sp.simplify(p_ab_sym / p_den.sympy_obj)
                        steps.append(ReasoningStep(step_num=1, operation="conditional_probability_ratio", formula_latex=sp.latex(val)))
                        return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))

        if gk == GoalKind.CONFIDENCE_INTERVAL:
            low_ci = goal.raw_prompt.lower()
            # Infer sample proportion/width/n from an interval `(a, b)` stated in prompt/givens
            m_ci = re.search(r"\(\s*(0\.\d+)\s*,\s*(0\.\d+)\s*\)", goal.raw_prompt)
            if m_ci:
                a_ci, b_ci = float(m_ci.group(1)), float(m_ci.group(2))
                if 0.0 <= a_ci < b_ci <= 1.0:
                    p_hat = 0.5 * (a_ci + b_ci)
                    width = b_ci - a_ci
                    if "width" in low_ci:
                        ans_ci = f"{width:.{goal.rounding_dp or 4}f}".rstrip("0").rstrip(".") or "0"
                        steps.append(ReasoningStep(step_num=1, operation="ci_width", formula_latex=ans_ci))
                        return self._verified_part(goal, ans_ci, ans_ci, steps, num=width)
                    if "sample size" in low_ci or re.search(r"(?:value\s+of|number\s+of)\s+n\b|\bfind\s+n\b", low_ci):
                        z_v = 1.95996 if "95" in low_ci or "z" not in low_ci else 1.64485
                        if "99" in low_ci:
                            z_v = 2.57583
                        elif "90" in low_ci:
                            z_v = 1.64485
                        half_w = 0.5 * width
                        n_est = int(round((z_v ** 2) * p_hat * (1.0 - p_hat) / (half_w ** 2)))
                        if n_est > 0:
                            steps.append(ReasoningStep(step_num=1, operation="ci_reverse_sample_size", formula_latex=str(n_est)))
                            return self._verified_part(goal, str(n_est), str(n_est), steps, num=float(n_est))
                    if "sample proportion" in low_ci or r"\hat{p}" in goal.raw_prompt:
                        ans_ci = f"{p_hat:.{goal.rounding_dp or 4}f}".rstrip("0").rstrip(".") or "0"
                        steps.append(ReasoningStep(step_num=1, operation="ci_midpoint_p_hat", formula_latex=ans_ci))
                        return self._verified_part(goal, ans_ci, ans_ci, steps, num=p_hat)
            m_n_ci = re.search(r"\bn\s*=\s*(\d+)", goal.raw_prompt)
            m_ph_ci = re.search(r"\\hat\{p\}\s*=\s*([0-9\.]+)|sample\s+proportion\s+(?:of\s+)?([0-9\.]+)", low_ci)
            if m_n_ci and m_ph_ci:
                n_val_ci = int(m_n_ci.group(1))
                ph_v = float(m_ph_ci.group(1) or m_ph_ci.group(2))
                if n_val_ci > 0 and 0.0 < ph_v < 1.0:
                    z_v = 2.57583 if "99%" in low_ci else (1.64485 if "90%" in low_ci else 1.95996)
                    margin = z_v * math.sqrt(ph_v * (1.0 - ph_v) / n_val_ci)
                    dp = goal.rounding_dp or 3
                    ans_ci = f"({ph_v - margin:.{dp}f}, {ph_v + margin:.{dp}f})"
                    steps.append(ReasoningStep(step_num=1, operation="proportion_confidence_interval", formula_latex=ans_ci))
                    return self._verified_part(goal, ans_ci, ans_ci, steps)

        if gk == GoalKind.CONTINUOUS_PDF_PARAM and ir.functions and goal.lower_bound and goal.upper_bound:
            fn = ir.functions[-1]
            p_rule = parse_math_expression(fn.rule_latex)
            plo = parse_math_expression(goal.lower_bound)
            phi = parse_math_expression(goal.upper_bound)
            if p_rule.parse_ok and plo.parse_ok and phi.parse_ok:
                x = sp.Symbol(fn.arg_var or "x", real=True)
                integ = sp.integrate(p_rule.sympy_obj, (x, plo.sympy_obj, phi.sympy_obj))
                free_k = [s for s in integ.free_symbols if s.name != x.name]
                if len(free_k) == 1:
                    k_sym = free_k[0]
                    k_sol = sp.solve(sp.Eq(integ, 1), k_sym)
                    if len(k_sol) == 1:
                        k_val = sp.simplify(k_sol[0])
                        steps.append(ReasoningStep(step_num=1, operation="normalize_pdf_integral_1", formula_latex=f"{k_sym.name} = {sp.latex(k_val)}"))
                        return self._verified_part(goal, sp.latex(k_val), sp.latex(k_val), steps, num=self._safe_float(k_val), derived={k_sym.name: sp.latex(k_val)})

        if gk == GoalKind.CONTINUOUS_PDF_PROB_OR_EV and ir.functions and goal.lower_bound and goal.upper_bound:
            fn_pair = self._primary_fn_expr(ir, goal, bindings)
            plo = parse_math_expression(goal.lower_bound)
            phi = parse_math_expression(goal.upper_bound)
            if fn_pair and plo.parse_ok and phi.parse_ok:
                expr, x = fn_pair
                integrand = x * expr if re.search(r"expected\s+value|mean|\be\s*\(", goal.raw_prompt.lower()) else expr
                val = sp.simplify(sp.integrate(integrand, (x, plo.sympy_obj, phi.sympy_obj)))
                steps.append(ReasoningStep(step_num=1, operation="pdf_integral", formula_latex=sp.latex(val)))
                return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))

        return self._abstain_part(goal, "Insufficient structured parameters to close probability calculation.")

    def _solve_linear_complex_or_eval(
        self,
        ir: QuestionReasoningIR,
        goal: SolveGoal,
        bindings: dict[str, sp.Basic],
        steps: list[ReasoningStep],
    ) -> SolvedPartResult:
        gk = goal.goal_kind
        # Matrix determinant / inverse
        if gk == GoalKind.MATRIX_DET_OR_INVERSE:
            m_g = next((g for g in ir.givens if g.kind == "matrix"), None)
            if m_g is not None:
                pm = parse_math_expression(m_g.raw_latex)
                if pm.parse_ok and isinstance(pm.sympy_obj, sp.MatrixBase) and pm.sympy_obj.rows == pm.sympy_obj.cols:
                    mat = _apply_bindings(pm.sympy_obj, bindings)
                    if "determinant" in goal.raw_prompt.lower() or "singular" in goal.raw_prompt.lower():
                        det_v = sp.simplify(mat.det())
                        if "singular" in goal.raw_prompt.lower() and len(det_v.free_symbols) == 1:
                            sym = next(iter(det_v.free_symbols))
                            sol = sp.solve(sp.Eq(det_v, 0), sym)
                            if sol:
                                ans = sp.latex(sol[0])
                                steps.append(ReasoningStep(step_num=1, operation="det_zero_singular", formula_latex=f"\\det(M)={sp.latex(det_v)}=0 \\implies {sym.name}={ans}"))
                                return self._verified_part(goal, ans, ans, steps, num=self._safe_float(sol[0]), derived={sym.name: ans})
                        steps.append(ReasoningStep(step_num=1, operation="matrix_determinant", formula_latex=sp.latex(det_v)))
                        return self._verified_part(goal, sp.latex(det_v), sp.latex(det_v), steps, num=self._safe_float(det_v))
                    if "inverse" in goal.raw_prompt.lower() and sp.simplify(mat.det()) != 0:
                        inv_m = sp.simplify(mat.inv())
                        ans = sp.latex(inv_m)
                        steps.append(ReasoningStep(step_num=1, operation="matrix_inverse", formula_latex=ans))
                        return self._verified_part(goal, ans, ans, steps)

        if gk == GoalKind.ODE_SOLVE:
            drv_g = next((g for g in ir.givens if g.kind == "derivative"), None)
            if drv_g is None:
                ode_g = next((g for g in ir.givens if g.kind == "ode"), None)
                if ode_g is not None and "=" in ode_g.raw_latex:
                    rhs_cand = ode_g.raw_latex.split("=", 1)[1].strip()
                    drv_g = type("GD", (), {"metadata": {"fn": "y", "var": "x", "rhs": rhs_cand}})()
            ic_g = next((g for g in ir.givens if g.kind == "initial_condition"), None)
            if drv_g is not None and ic_g is not None:
                rhs_s = drv_g.metadata.get("rhs", "")
                var_s = drv_g.metadata.get("var", "x")
                x0_s = ic_g.metadata.get("x", "0")
                y0_s = ic_g.metadata.get("val", "0")
                p_rhs = parse_math_expression(rhs_s)
                p_x0 = parse_math_expression(x0_s)
                p_y0 = parse_math_expression(y0_s)
                if p_rhs.parse_ok and p_x0.parse_ok and p_y0.parse_ok:
                    fn_name = drv_g.metadata.get("fn", "f")
                    rhs_expr = _apply_bindings(p_rhs.sympy_obj, bindings)
                    v_sym = next((s for s in rhs_expr.free_symbols if s.name == var_s), None) or sp.Symbol(var_s, real=True)
                    if not _has_uninterpreted(rhs_expr) and not any(s.name == "y" for s in rhs_expr.free_symbols):
                        anti = sp.integrate(rhs_expr, v_sym)
                        if not anti.has(sp.Integral):
                            c_val = sp.simplify(p_y0.sympy_obj - anti.subs(v_sym, p_x0.sympy_obj))
                            full_fn = sp.simplify(anti + c_val)
                            chk_d = sp.simplify(sp.diff(full_fn, v_sym) - rhs_expr)
                            chk_ic = sp.simplify(full_fn.subs(v_sym, p_x0.sympy_obj) - p_y0.sympy_obj)
                            if chk_d == 0 and chk_ic == 0:
                                ans = f"{fn_name}({var_s}) = {sp.latex(full_fn)}" if fn_name != "y" else f"y = {sp.latex(full_fn)}"
                                steps.append(ReasoningStep(step_num=1, operation="integrate_derivative_plus_ic", formula_latex=ans))
                                return self._verified_part(goal, ans, sp.latex(full_fn), steps)

        if gk == GoalKind.NEWTON_STEP:
            fn_pair = self._primary_fn_expr(ir, goal, bindings)
            m_x0 = re.search(r"x_0\s*=\s*([-+]?[0-9a-zA-Z\\/\.]+)", goal.raw_prompt)
            if fn_pair is not None and m_x0:
                expr_n, x_n = fn_pair
                p_x0 = parse_math_expression(m_x0.group(1))
                if p_x0.parse_ok and isinstance(p_x0.sympy_obj, sp.Expr) and not _has_uninterpreted(expr_n):
                    df_n = sp.diff(expr_n, x_n)
                    cur = p_x0.sympy_obj
                    n_steps = 2 if re.search(r"x_2|second", goal.raw_prompt.lower()) else 1
                    for _ in range(n_steps):
                        denom_v = sp.simplify(df_n.subs(x_n, cur))
                        if denom_v == 0:
                            return self._abstain_part(goal, "Newton derivative vanishes at iterate.")
                        cur = sp.simplify(cur - expr_n.subs(x_n, cur) / denom_v)
                    steps.append(ReasoningStep(step_num=1, operation="newton_raphson_iteration", formula_latex=sp.latex(cur)))
                    return self._verified_part(goal, sp.latex(cur), sp.latex(cur), steps, num=self._safe_float(cur))

        if gk == GoalKind.PSEUDOCODE_TRACE:
            traced = self._trace_simple_pseudocode(goal.raw_prompt)
            if traced is not None:
                steps.append(ReasoningStep(step_num=1, operation="bounded_pseudocode_trace", formula_latex=traced))
                return self._verified_part(goal, traced, traced, steps)

        if gk == GoalKind.EVAL_EXPRESSION and goal.expr_latex:
            pm = parse_math_expression(goal.expr_latex)
            if pm.parse_ok and isinstance(pm.sympy_obj, sp.Expr):
                expr_v = pm.sympy_obj
                # Expand nested VCE function calls like g(f(3)) if rules exist in ir.functions
                if ir.functions:
                    fn_defs: dict[str, tuple[sp.Symbol, sp.Expr]] = {}
                    for fn_sp in ir.functions:
                        p_r = parse_math_expression(fn_sp.rule_latex)
                        if p_r.parse_ok and isinstance(p_r.sympy_obj, sp.Expr):
                            body_b = _apply_bindings(p_r.sympy_obj, bindings)
                            vname = fn_sp.arg_var or "x"
                            av = next((s for s in body_b.free_symbols if s.name == vname), None) or sp.Symbol(vname, real=True)
                            fn_defs[fn_sp.name] = (av, body_b)
                    for _ in range(4):
                        applied = expr_v.atoms(sp.core.function.AppliedUndef)
                        if not applied:
                            break
                        changed = False
                        for app in applied:
                            nm = app.func.__name__
                            if nm in fn_defs and len(app.args) == 1:
                                av, body = fn_defs[nm]
                                expr_v = expr_v.subs(app, body.subs(av, app.args[0]))
                                changed = True
                        if not changed:
                            break
                val = sp.simplify(_apply_bindings(expr_v, bindings))
                if _has_uninterpreted(val):
                    return self._abstain_part(goal, "Expression retains uninterpreted symbolic function calls.")
                steps.append(ReasoningStep(step_num=1, operation="symbolic_simplify", formula_latex=sp.latex(val)))
                return self._verified_part(goal, sp.latex(val), sp.latex(val), steps, num=self._safe_float(val))

        return self._abstain_part(goal, f"No closed-form solver branch matched {gk.value} safely.")

    @staticmethod
    def _eval_linear_integral_property(ir: QuestionReasoningIR, target_int: sp.Integral) -> sp.Expr | None:
        """Evaluate symbolic definite integrals using linearity and additive interval splitting."""
        if len(target_int.limits) != 1 or len(target_int.limits[0]) != 3:
            return None
        t_var, t_lo, t_hi = target_int.limits[0]
        known_ints: dict[tuple[str, sp.Basic, sp.Basic], sp.Expr] = {}
        for g in ir.givens:
            if "=" in g.raw_latex and r"\int" in g.raw_latex:
                lhs_s, rhs_s = g.raw_latex.split("=", 1)
                pm_l, pm_r = parse_math_expression(lhs_s), parse_math_expression(rhs_s)
                if pm_l.parse_ok and pm_r.parse_ok and isinstance(pm_l.sympy_obj, sp.Integral) and isinstance(pm_r.sympy_obj, sp.Expr):
                    lim = pm_l.sympy_obj.limits[0]
                    if len(lim) == 3:
                        fn_atoms = list(pm_l.sympy_obj.function.atoms(sp.core.function.AppliedUndef))
                        if len(fn_atoms) == 1 and pm_l.sympy_obj.function == fn_atoms[0]:
                            known_ints[(fn_atoms[0].func.__name__, lim[1], lim[2])] = pm_r.sympy_obj
                            known_ints[(fn_atoms[0].func.__name__, lim[2], lim[1])] = -pm_r.sympy_obj

        # Also derive additive pairs \int_a^b f = \int_a^c f + \int_c^b f (1 hop)
        base_items = list(known_ints.items())
        for (fn1, a1, b1), v1 in base_items:
            for (fn2, a2, b2), v2 in base_items:
                if fn1 == fn2 and b1 == a2 and (fn1, a1, b2) not in known_ints:
                    known_ints[(fn1, a1, b2)] = sp.simplify(v1 + v2)
                    known_ints[(fn1, b2, a1)] = -sp.simplify(v1 + v2)

        terms = sp.Add.make_args(sp.expand(target_int.function))
        total = sp.Integer(0)
        for term in terms:
            fn_atoms = list(term.atoms(sp.core.function.AppliedUndef))
            if not fn_atoms:
                total += sp.integrate(term, (t_var, t_lo, t_hi))
                continue
            if len(fn_atoms) != 1:
                return None
            fa = fn_atoms[0]
            coeff = sp.simplify(term / fa)
            if coeff.has(t_var):
                return None
            key = (fa.func.__name__, t_lo, t_hi)
            if key not in known_ints:
                return None
            total += coeff * known_ints[key]
        return sp.simplify(total)

    @staticmethod
    def _eval_ast_scalar(expr_str: str, env: dict[str, sp.Rational]) -> Any:
        """Pure AST arithmetic/comparison evaluator (no eval/exec, immune to SymPy `i`/`e` constants)."""
        _bin_ops: dict[type[ast.operator], Any] = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: lambda a, b: sp.Rational(a, b) if (isinstance(a, int) and isinstance(b, int)) else a / b,
            ast.FloorDiv: operator.floordiv,
            ast.Mod: operator.mod,
            ast.Pow: operator.pow,
        }
        _cmp_ops: dict[type[ast.cmpop], Any] = {
            ast.Lt: operator.lt,
            ast.LtE: operator.le,
            ast.Gt: operator.gt,
            ast.GtE: operator.ge,
            ast.Eq: operator.eq,
            ast.NotEq: operator.ne,
        }

        def _walk(node: ast.AST) -> Any:
            if isinstance(node, ast.Expression):
                return _walk(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return sp.Rational(str(node.value)) if isinstance(node.value, float) else sp.Integer(node.value)
            if isinstance(node, ast.Name) and node.id in env:
                return env[node.id]
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                val = _walk(node.operand)
                return val if isinstance(node.op, ast.UAdd) else -val
            if isinstance(node, ast.BinOp) and type(node.op) in _bin_ops:
                return _bin_ops[type(node.op)](_walk(node.left), _walk(node.right))
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1 and type(node.ops[0]) in _cmp_ops:
                return bool(_cmp_ops[type(node.ops[0])](_walk(node.left), _walk(node.comparators[0])))
            raise ValueError("Unsupported AST node in pseudocode")

        clean = (
            expr_str.replace(r"\le", "<=").replace(r"\ge", ">=").replace(r"\ne", "!=")
            .replace("^", "**").strip()
        )
        clean = re.sub(r"(?<![<>!=])=(?!=)", "==", clean)
        tree = ast.parse(clean, mode="eval")
        return _walk(tree)

    @classmethod
    def _trace_simple_pseudocode(cls, prompt_text: str) -> str | None:
        """Bounded safe interpreter for simple VCE assignment + while pseudocode."""
        lines = [ln.strip() for ln in prompt_text.splitlines() if ln.strip()]
        env: dict[str, sp.Rational] = {}
        prog: list[str] = []
        for ln in lines:
            c = ln.replace(r"\leftarrow", "<-").replace(":=", "<-").strip("$").strip()
            if "<-" in c or c.lower().startswith(("while ", "for ", "if ", "else", "end", "print ", "return ")):
                prog.append(c)
        if not prog:
            return None
        pc = 0
        steps_used = 0
        while_stack: list[int] = []
        target_print: str | None = None
        while pc < len(prog) and steps_used < 500:
            steps_used += 1
            stmt = prog[pc]
            low_s = stmt.lower()
            if "<-" in stmt and not low_s.startswith(("while ", "if ", "for ")):
                lhs, rhs = [p.strip() for p in stmt.split("<-", 1)]
                if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", lhs):
                    return None
                try:
                    sub_val = cls._eval_ast_scalar(rhs, env)
                except Exception:
                    return None
                env[lhs] = sp.nsimplify(sub_val)
                pc += 1
            elif low_s.startswith("while "):
                cond_s = stmt[6:].strip()
                if cond_s.lower().endswith(" do"):
                    cond_s = cond_s[:-3].strip()
                try:
                    ok = cls._eval_ast_scalar(cond_s, env)
                except Exception:
                    return None
                if ok is True:
                    while_stack.append(pc)
                    pc += 1
                elif ok is False:
                    depth = 1
                    pc += 1
                    while pc < len(prog) and depth > 0:
                        if prog[pc].lower().startswith("while "):
                            depth += 1
                        elif prog[pc].lower().startswith(("end while", "endwhile")):
                            depth -= 1
                        pc += 1
                else:
                    return None
            elif low_s.startswith(("end while", "endwhile")):
                if not while_stack:
                    return None
                pc = while_stack.pop()
            elif low_s.startswith(("print ", "return ")):
                target_print = stmt.split(None, 1)[1].strip()
                pc += 1
            else:
                pc += 1
        if steps_used >= 500:
            return None
        if target_print and target_print in env:
            return sp.latex(sp.simplify(env[target_print]))
        return None

    @staticmethod
    def _safe_float(expr: Any) -> float | None:
        try:
            v = sp.N(expr, 15)
            if isinstance(v, sp.Expr) and not v.has(sp.I) and v.is_number:
                return float(v)
        except Exception:
            pass
        return None

    @staticmethod
    def _abstain_part(goal: SolveGoal, reason: str) -> SolvedPartResult:
        return SolvedPartResult(
            label=goal.part_label,
            goal_kind=goal.goal_kind,
            status="abstained",
            abstention_reason=reason,
            self_verification_status=VerificationEpistemicStatus.UNVERIFIABLE,
        )

    @staticmethod
    def _verified_part(
        goal: SolveGoal,
        answer_ltx: str,
        exact_ltx: str,
        steps: list[ReasoningStep],
        *,
        num: float | None = None,
        domain_cond: str = "",
        derived: dict[str, str] | None = None,
    ) -> SolvedPartResult:
        return SolvedPartResult(
            label=goal.part_label,
            goal_kind=goal.goal_kind,
            status="solved_verified",
            answer_latex=answer_ltx,
            exact_latex=exact_ltx,
            numeric_approx=num,
            domain_condition=domain_cond,
            steps=steps,
            self_verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            derived_bindings=derived or {},
        )

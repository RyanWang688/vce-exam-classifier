"""Phase VI SAPIENCE: Declarative Executable Mathematical Theorem Library."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import sympy as sp

from mie.data.schemas import QuestionType, VerificationEpistemicStatus
from mie.math_engine.latex_parser import extract_latex_blocks, parse_math_expression
from mie.math_engine.verifier import MathVerificationEngine
from mie.math_semantic.parser import parse_to_canonical_ir
from mie.reasoning.ir import GoalKind, SolvedPartResult, SolveGoal
from mie.reasoning.solver import (
    WholeQuestionSolverOrchestrator,
    _apply_bindings,
    _domain_string_to_set,
    _format_sympy_set_latex,
    _has_uninterpreted,
)
from mie.sapience.world_model import (
    DerivedFact,
    MathProblemState,
    ProblemTarget,
    TheoremApplyFn,
)


@dataclass(frozen=True)
class ExecutableTheorem:
    """First-class declarative mathematical knowledge unit with applicability & verifier checks."""

    theorem_id: str
    name: str
    category: str
    description: str
    apply: TheoremApplyFn
    priority: int = 50


def _current_bindings(state: MathProblemState) -> dict[str, sp.Basic]:
    out: dict[str, sp.Basic] = {}
    for k, v_ltx in state.bindings.items():
        pm = parse_math_expression(v_ltx)
        if pm.parse_ok and isinstance(pm.sympy_obj, sp.Basic):
            out[k] = pm.sympy_obj
    return out


def _rebind_real(expr: Any) -> Any:
    if not isinstance(expr, sp.Basic):
        return expr
    smap = {s: sp.Symbol(s.name, real=True) for s in expr.free_symbols}
    return expr.xreplace(smap)


def _strip_tex_wrappers(s: str) -> str:
    t = s.strip()
    for dl, dr in ((r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")):
        if t.startswith(dl) and t.endswith(dr):
            t = t[len(dl) : len(t) - len(dr)].strip()
            break
    return t


def _theorem_factor_remainder(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Factor & Remainder Theorem: `(a*x + b)` divides `P(x)` => `P(-b/a) = 0` (excluding forbidden roots)."""
    stem_all = state.problem.stem + "\n" + target.prompt_text
    if "factor" not in stem_all.lower():
        return []
    m_is_fac = re.search(r"\bis\s+a\s+factor\s+of\b", stem_all, re.I)
    m_has_fac = re.search(
        r"has\s+(?:(?:\(|\\\(\s*|\$\s*)?([a-zA-Z0-9\s+\-\\cdot*^()]+?)(?:\)|\\\)|\$)?)\s+as\s+a\s+factor",
        stem_all,
        re.I,
    )

    def _strip_fn_lhs(expr_text: str) -> str:
        if "=" in expr_text:
            lhs, rhs = expr_text.split("=", 1)
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*\s*\([^)]*\)|[A-Za-z]", lhs.strip()):
                return rhs.strip()
        return expr_text.strip()

    blks = [_strip_tex_wrappers(b) for b in extract_latex_blocks(stem_all)]
    div_s = ""
    poly_s = ""
    if m_is_fac:
        blks_before = [_strip_tex_wrappers(b) for b in extract_latex_blocks(stem_all[: m_is_fac.start()])]
        blks_after = [_strip_tex_wrappers(b) for b in extract_latex_blocks(stem_all[m_is_fac.end() :])]
        if blks_before:
            div_s = _strip_fn_lhs(blks_before[-1])
        if blks_after:
            poly_s = _strip_fn_lhs(blks_after[0])
    elif m_has_fac:
        before = stem_all[: m_has_fac.start()]
        blks_before = [_strip_tex_wrappers(b) for b in extract_latex_blocks(before)]
        if blks_before:
            poly_s = _strip_fn_lhs(blks_before[-1])
        div_raw = _strip_tex_wrappers(m_has_fac.group(1))
        div_s = div_raw.strip()
    elif len(blks) >= 2:
        for b in blks:
            b_clean = _strip_fn_lhs(b)
            if "=" not in b_clean:
                if not poly_s and len(b_clean) > 6:
                    poly_s = b_clean
                elif not div_s:
                    div_s = b_clean
                elif not poly_s:
                    poly_s = b_clean
                    break
    if not div_s or not poly_s or "=" in poly_s or "=" in div_s:
        return []

    pm_d = parse_math_expression(div_s)
    pm_p = parse_math_expression(poly_s)
    if not (pm_d.parse_ok and pm_p.parse_ok and isinstance(pm_d.sympy_obj, sp.Expr) and isinstance(pm_p.sympy_obj, sp.Expr)):
        return []

    d_expr = _rebind_real(pm_d.sympy_obj)
    p_expr = _rebind_real(pm_p.sympy_obj)
    if _has_uninterpreted(d_expr) or _has_uninterpreted(p_expr):
        return []

    x_sym = next((s for s in d_expr.free_symbols if s.name in ("x", "t", "z")), None)
    if x_sym is None or not p_expr.has(x_sym):
        return []

    roots_x = sp.solve(sp.Eq(d_expr, 0), x_sym)
    if len(roots_x) != 1:
        return []
    rem_eq = sp.simplify(p_expr.subs(x_sym, roots_x[0]))
    free_params = sorted((s for s in rem_eq.free_symbols if s.name != x_sym.name), key=lambda s: s.name)
    if len(free_params) != 1:
        return []
    psym = free_params[0]
    if psym.name in state.bindings or target.legacy_goal_kind in (
        "differentiate",
        "definite_integral",
        "area_between_curves",
        "indefinite_integral",
        "ode_solve",
        "tangent_line",
        "normal_line",
    ):
        return []
    p_sols = sp.solve(sp.Eq(rem_eq, 0), psym)
    if not p_sols:
        return []

    # Filter forbidden values stated in stem (`a \in R \setminus \{0\}`, `a \ne 0`, `a > 0`)
    excluded: set[sp.Expr] = set()
    if re.search(rf"\\setminus\s*\\\{{\s*0\s*\\\}}|{psym.name}\s*(?:\\ne|!=)\s*0|{psym.name}\s*>\s*0", stem_all):
        excluded.add(sp.Integer(0))
    if re.search(rf"{psym.name}\s*>\s*0", stem_all):
        valid = [sp.simplify(s) for s in p_sols if s not in excluded and (s.is_real is not False) and float(sp.N(s)) > 0]
    else:
        valid = [sp.simplify(s) for s in p_sols if sp.simplify(s) not in excluded]
    if not valid:
        return []
    valid_sorted = sorted(valid, key=lambda v: float(sp.N(v)) if v.is_number and not v.has(sp.I) else 0.0)
    ans = sp.latex(valid_sorted[0]) if len(valid_sorted) == 1 else ", ".join(sp.latex(v) for v in valid_sorted)
    num_v = float(sp.N(valid_sorted[0])) if len(valid_sorted) == 1 and valid_sorted[0].is_number else None
    return [
        DerivedFact(
            fact_id=f"fac_{len(state.derived_facts)}",
            theorem_id="THM_FACTOR_REMAINDER",
            part_label=target.part_label,
            kind="parameter",
            latex=ans,
            target_symbol=psym.name,
            numeric_approx=num_v,
            assumptions=[f"{psym.name} not in {sorted(str(e) for e in excluded)}"] if excluded else [],
            verified=True,
            verification_note=f"Remainder P({sp.latex(roots_x[0])}) = {sp.latex(rem_eq)} = 0",
            derived_bindings={psym.name: sp.latex(valid_sorted[0])} if len(valid_sorted) == 1 else {},
        )
    ]


def _theorem_equation_inversion_filtered(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Solve `F(x, y) = 0` for `x` in terms of `y`, preserving operator-domain positivity & denominator constraints."""
    full_txt = (state.problem.stem + "\n" + target.prompt_text).lower()
    if "express" not in full_txt and "in terms of" not in full_txt and "make" not in full_txt:
        return []
    target_var = target.target_symbols[0] if target.target_symbols else ""
    if not target_var:
        m_var = re.search(r"(?:express|make)\s+[\\(\$\s]*([a-zA-Z])\s*[\\)\$\s]*(?:in\s+terms\s+of|the\s+subject)", full_txt)
        if m_var:
            target_var = m_var.group(1)
    if not target_var or not state.raw_equations:
        return []

    eq_raw = next((e for e in state.raw_equations if target_var in e), "")
    if not eq_raw:
        return []
    pm = parse_math_expression(eq_raw)
    if not pm.parse_ok or not isinstance(pm.sympy_obj, sp.Equality):
        return []

    lhs = _rebind_real(pm.sympy_obj.lhs)
    rhs = _rebind_real(pm.sympy_obj.rhs)
    diff = lhs - rhs
    xsym = next((s for s in diff.free_symbols if s.name == target_var), None)
    if xsym is None:
        return []

    # Check operator domain positivity on target_var (e.g. ln(x) => x > 0)
    ir_eq = parse_to_canonical_ir(eq_raw)
    must_pos = any(
        c.kind.value in ("log_argument_positive", "radical_nonnegative", "explicit_domain")
        and target_var in c.variables
        for c in ir_eq.constraints
    )
    if re.search(rf"\\l(?:n|og)[^{{]*\([^)]*\b{target_var}\b", eq_raw) or re.search(
        rf"\b{target_var}\s*>\s*0", full_txt
    ):
        must_pos = True

    sols: list[sp.Expr] = []
    try:
        raw_sols = sp.solve(sp.Eq(lhs, rhs), xsym)
        if isinstance(raw_sols, list):
            sols = [sp.simplify(s) for s in raw_sols if isinstance(s, sp.Expr)]
    except Exception:
        sols = []
    if not sols:
        return []

    # Filter candidate branches by substituting concrete positive values for remaining parameters
    other_syms = sorted((s for s in diff.free_symbols if s != xsym), key=lambda s: s.name)
    valid_sols: list[sp.Expr] = []
    test_vals = [1, 2, 4]
    for cand in sols:
        ok_all = True
        saw_witness = False
        for tv in test_vals:
            subs_map = {osym: sp.Integer(tv + idx) for idx, osym in enumerate(other_syms)}
            try:
                xv = complex(sp.N(cand.subs(subs_map), 20))
                if abs(xv.imag) > 1e-9:
                    ok_all = False
                    break
                if must_pos and xv.real <= 0:
                    ok_all = False
                    break
                # Check direct residual in original equation
                res = complex(sp.N(diff.subs({**subs_map, xsym: sp.Float(xv.real)}), 20))
                if abs(res) > 1e-6:
                    ok_all = False
                    break
                saw_witness = True
            except Exception:
                continue
        if ok_all and saw_witness:
            valid_sols.append(cand)

    if len(valid_sols) != 1:
        return []
    ans_expr = sp.simplify(valid_sols[0])
    ans_ltx = sp.latex(ans_expr)
    return [
        DerivedFact(
            fact_id=f"inv_eq_{len(state.derived_facts)}",
            theorem_id="THM_EQUATION_INVERSION_FILTERED",
            part_label=target.part_label,
            kind="expression",
            latex=ans_ltx,
            target_symbol=xsym.name,
            domain_condition=f"{xsym.name} > 0" if must_pos else "",
            assumptions=[c.condition_latex for c in ir_eq.constraints],
            verified=True,
            verification_note=f"Solved `{eq_raw}` for `{xsym.name}` and filtered extraneous domain branches",
        )
    ]


def _theorem_function_composition_closure(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Compose `f(f(x))` or `f(g(x))` symbolically and solve restricted composition equations/domains."""
    full_txt = state.problem.stem + "\n" + target.prompt_text
    if not state.reasoning_ir.functions:
        return []
    compact = full_txt.replace(" ", "")
    m_comp_eq = re.search(r"([a-zA-Z])\(([a-zA-Z])\(([a-zA-Z])\)\)=([^\s,;$.\\)]+(?:\{[^}]+\}[^\s,;$.]*)?)", compact)
    m_frac_rhs = re.search(r"([a-zA-Z])\s*\(\s*([a-zA-Z])\s*\(\s*([a-zA-Z])\s*\)\s*\)\s*=\s*(\\frac\{[^{}]+\}\{[^{}]+\}|[^\s,;$.]+)", full_txt)
    outer_n, inner_n, var_n, rhs_ltx = "", "", "x", ""
    if m_frac_rhs:
        outer_n, inner_n, var_n, rhs_ltx = m_frac_rhs.group(1), m_frac_rhs.group(2), m_frac_rhs.group(3), m_frac_rhs.group(4)
    elif m_comp_eq:
        outer_n, inner_n, var_n, rhs_ltx = m_comp_eq.group(1), m_comp_eq.group(2), m_comp_eq.group(3), m_comp_eq.group(4)
    if not outer_n or not rhs_ltx:
        # Also support symbolic composition simplification: `then g(f(x)) is` / `find g(f(x))`
        m_eval = re.search(
            r"(?:then|find|simplify|evaluate)\s*(?:\\[\(\[]|\$)?\s*([a-zA-Z])\s*\(\s*([a-zA-Z])\s*\(\s*([a-zA-Z])\s*\)\s*\)",
            full_txt,
            re.I,
        )
        if not m_eval:
            return []
        e_out_n, e_in_n, e_var_n = m_eval.group(1), m_eval.group(2), m_eval.group(3)
        fn_map = {fn.name: fn for fn in state.reasoning_ir.functions}
        f_out = fn_map.get(e_out_n)
        f_in = fn_map.get(e_in_n)
        if f_out is None or f_in is None:
            return []
        pm_o = parse_math_expression(f_out.rule_latex)
        pm_i = parse_math_expression(f_in.rule_latex)
        if not (pm_o.parse_ok and pm_i.parse_ok):
            return []
        eo = _rebind_real(pm_o.sympy_obj)
        ei = _rebind_real(pm_i.sympy_obj)
        if _has_uninterpreted(eo) or _has_uninterpreted(ei):
            return []
        vo = next((s for s in eo.free_symbols if s.name == f_out.arg_var), sp.Symbol(f_out.arg_var or e_var_n, real=True))
        comp_expr = sp.expand(sp.simplify(eo.subs(vo, ei)))
        return [
            DerivedFact(
                fact_id=f"comp_eval_{len(state.derived_facts)}",
                theorem_id="THM_FUNCTION_COMPOSITION_CLOSURE",
                part_label=target.part_label,
                kind="expression",
                latex=sp.latex(comp_expr),
                verified=True,
                verification_note=f"Symbolic composition {e_out_n}({e_in_n}({e_var_n})) expanded cleanly",
            )
        ]

    fn_map = {fn.name: fn for fn in state.reasoning_ir.functions}
    f_out = fn_map.get(outer_n)
    f_in = fn_map.get(inner_n)
    if f_out is None or f_in is None:
        return []
    pm_o = parse_math_expression(f_out.rule_latex)
    pm_i = parse_math_expression(f_in.rule_latex)
    pm_r = parse_math_expression(rhs_ltx)
    if not (pm_o.parse_ok and pm_i.parse_ok and pm_r.parse_ok):
        return []

    e_out = _rebind_real(pm_o.sympy_obj)
    e_in = _rebind_real(pm_i.sympy_obj)
    e_rhs = _rebind_real(pm_r.sympy_obj)
    if _has_uninterpreted(e_out) or _has_uninterpreted(e_in):
        return []

    v_out = next((s for s in e_out.free_symbols if s.name == f_out.arg_var), sp.Symbol(f_out.arg_var or var_n, real=True))
    v_in = next((s for s in e_in.free_symbols if s.name == f_in.arg_var), sp.Symbol(f_in.arg_var or var_n, real=True))
    composed = sp.simplify(e_out.subs(v_out, e_in))
    dom_in = _domain_string_to_set(f_in.domain_latex, v_in) or sp.S.Reals
    dom_out = _domain_string_to_set(f_out.domain_latex, v_out) or sp.S.Reals

    sols = sp.solveset(sp.Eq(composed, e_rhs), v_in, domain=dom_in)
    if not isinstance(sols, sp.FiniteSet) or not sols:
        return []
    # Enforce outer domain constraint f_in(x) in dom_out
    allowed = [
        sp.simplify(r) for r in sols
        if dom_out.contains(sp.simplify(e_in.subs(v_in, r))) is not sp.false
        and sp.simplify(composed.subs(v_in, r) - e_rhs) == 0
    ]
    if not allowed:
        return []
    roots_sorted = sorted(allowed, key=lambda v: float(sp.N(v)) if not v.has(sp.I) else 0.0)
    ans = f"{v_in.name} = " + ", ".join(sp.latex(r) for r in roots_sorted)
    exact = sp.latex(roots_sorted[0]) if len(roots_sorted) == 1 else ans
    return [
        DerivedFact(
            fact_id=f"comp_{len(state.derived_facts)}",
            theorem_id="THM_FUNCTION_COMPOSITION_CLOSURE",
            part_label=target.part_label,
            kind="solution_set",
            latex=ans,
            domain_condition=_format_sympy_set_latex(dom_in),
            numeric_approx=float(sp.N(roots_sorted[0])) if len(roots_sorted) == 1 and roots_sorted[0].is_number else None,
            verified=True,
            verification_note=f"Composed {outer_n}({inner_n}({v_in.name})) = {sp.latex(composed)} over {dom_in}; exact={exact}",
            derived_bindings={v_in.name: sp.latex(roots_sorted[0])} if len(roots_sorted) == 1 else {},
        )
    ]


def _theorem_parametric_linear_regime(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Solve 2x2 parametric linear systems for unique/none/infinitely-many solutions regardless of term order."""
    low = (state.problem.stem + "\n" + target.prompt_text).lower()
    if not any(kw in low for kw in ("infinitely many", "no solution", "no real solution", "unique solution", "simultaneous")):
        return []
    eq_strs = list(state.raw_equations)
    if len(eq_strs) < 2:
        # Split comma-separated equations inside one block if needed
        split_eqs: list[str] = []
        for s in eq_strs:
            if "," in s:
                split_eqs.extend(p.strip() for p in s.split(",") if "=" in p)
            else:
                split_eqs.append(s)
        eq_strs = split_eqs
    eq_objs: list[sp.Expr] = []
    for raw in eq_strs:
        pm = parse_math_expression(raw)
        if pm.parse_ok and isinstance(pm.sympy_obj, sp.Equality):
            eq_objs.append(_rebind_real(pm.sympy_obj.lhs - pm.sympy_obj.rhs))
    if len(eq_objs) < 2:
        return []
    eq2 = eq_objs[:2]
    all_names = {s.name for e in eq2 for s in e.free_symbols}
    if "x" not in all_names or "y" not in all_names:
        return []
    xs = next(s for e in eq2 for s in e.free_symbols if s.name == "x")
    ys = next(s for e in eq2 for s in e.free_symbols if s.name == "y")
    p_names = sorted(all_names - {"x", "y"})
    if not p_names:
        return []

    try:
        mat_a, vec_b = sp.linear_eq_to_matrix(eq2, [xs, ys])
    except Exception:
        return []
    det_v = sp.simplify(mat_a.det())
    det_syms = sorted(det_v.free_symbols, key=lambda s: s.name)
    if len(det_syms) != 1:
        return []
    msym = det_syms[0]
    crit_vals = sp.solve(sp.Eq(det_v, 0), msym)
    if not crit_vals:
        return []

    if "unique" in low:
        excl = ", ".join(sp.latex(sp.simplify(v)) for v in crit_vals)
        ans = rf"\mathbb{{R}} \setminus \{{{excl}\}}"
        return [
            DerivedFact(
                fact_id=f"plin_{len(state.derived_facts)}",
                theorem_id="THM_PARAMETRIC_LINEAR_REGIME",
                part_label=target.part_label,
                kind="parameter",
                latex=ans,
                target_symbol=msym.name,
                verified=True,
                verification_note=f"det(A)={sp.latex(det_v)} != 0",
            )
        ]

    # Classify each critical parameter m in crit_vals by parallel/coincident ratio consistency
    extra_syms = sorted((s for s in vec_b.free_symbols if s != msym), key=lambda s: s.name)
    inf_cases: list[tuple[sp.Expr, sp.Expr | None]] = []
    no_sol_vals: list[sp.Expr] = []
    for mv in crit_vals:
        m_sub = sp.simplify(mv)
        a_s = sp.simplify(mat_a.subs(msym, m_sub))
        b_s = sp.simplify(vec_b.subs(msym, m_sub))
        # Cross-ratios for consistency between row 0 and row 1:
        # row_scale * b0 - b1 == 0
        c0 = sp.simplify(a_s[0, 0] * b_s[1, 0] - a_s[1, 0] * b_s[0, 0])
        c1 = sp.simplify(a_s[0, 1] * b_s[1, 0] - a_s[1, 1] * b_s[0, 0])
        cond_expr = c0 if c0 != 0 else c1
        if cond_expr == 0:
            inf_cases.append((m_sub, None))
        elif len(extra_syms) == 1:
            ksym = extra_syms[0]
            k_sol = sp.solve(sp.Eq(cond_expr, 0), ksym)
            if len(k_sol) == 1:
                inf_cases.append((m_sub, sp.simplify(k_sol[0])))
        else:
            no_sol_vals.append(m_sub)

    if "infinitely many" in low and inf_cases:
        if len(inf_cases) == 1 and inf_cases[0][1] is None:
            ans = f"{msym.name} = {sp.latex(inf_cases[0][0])}"
        else:
            ksym_n = extra_syms[0].name if extra_syms else "k"
            parts_s = [
                f"{msym.name} = {sp.latex(mv)} and {ksym_n} = {sp.latex(kv)}" if kv is not None else f"{msym.name} = {sp.latex(mv)}"
                for mv, kv in inf_cases
            ]
            ans = parts_s[0] if len(parts_s) == 1 else " or ".join(parts_s)
        return [
            DerivedFact(
                fact_id=f"plin_{len(state.derived_facts)}",
                theorem_id="THM_PARAMETRIC_LINEAR_REGIME",
                part_label=target.part_label,
                kind="parameter",
                latex=ans,
                target_symbol=msym.name,
                verified=True,
                verification_note=f"det(A)=0 with augmented ratio consistency at {crit_vals}",
            )
        ]

    if ("no solution" in low or "no real solution" in low) and no_sol_vals and not extra_syms:
        val_s = no_sol_vals[0] if len(no_sol_vals) == 1 else no_sol_vals
        ans = sp.latex(no_sol_vals[0]) if len(no_sol_vals) == 1 else ", ".join(sp.latex(v) for v in no_sol_vals)
        return [
            DerivedFact(
                fact_id=f"plin_{len(state.derived_facts)}",
                theorem_id="THM_PARAMETRIC_LINEAR_REGIME",
                part_label=target.part_label,
                kind="parameter",
                latex=ans,
                target_symbol=msym.name,
                numeric_approx=float(sp.N(val_s)) if len(no_sol_vals) == 1 and no_sol_vals[0].is_number else None,
                verified=True,
                verification_note=f"det(A)=0 and inconsistent RHS at {ans}",
            )
        ]
    return []


def _theorem_monotonic_restricted_inverse(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Analyze derivative sign zeros to discover maximal monotonic intervals where `f^{-1}` exists."""
    low = (state.problem.stem + "\n" + target.prompt_text).lower()
    if not ("inverse" in low or "f^{-1}" in state.problem.stem or "f^-1" in state.problem.stem):
        return []
    if not state.reasoning_ir.functions:
        return []
    fn = state.reasoning_ir.functions[-1]
    pm = parse_math_expression(fn.rule_latex)
    if not pm.parse_ok or not isinstance(pm.sympy_obj, sp.Expr) or _has_uninterpreted(pm.sympy_obj):
        return []
    expr = _rebind_real(pm.sympy_obj)
    x = next((s for s in expr.free_symbols if s.name == (fn.arg_var or "x")), None)
    if x is None or expr.free_symbols != {x}:
        return []
    deriv = sp.diff(expr, x)
    crit = sp.solveset(sp.Eq(deriv, 0), x, domain=sp.S.Reals)
    if not isinstance(crit, sp.FiniteSet) or not crit:
        return []
    pts = sorted(crit, key=lambda v: float(sp.N(v)))
    # Maximal one-to-one intervals on R are (-oo, pts[0]], [pts[0], pts[1]], ..., [pts[-1], oo)
    cand_intervals: list[sp.Interval] = [sp.Interval(-sp.oo, pts[0])]
    for i in range(len(pts) - 1):
        cand_intervals.append(sp.Interval(pts[i], pts[i + 1]))
    cand_intervals.append(sp.Interval(pts[-1], sp.oo))

    # If MC options exist, verify which option `D = ...` contains ZERO critical points in its interior,
    # or handle scalar boundary parameter `[a, \infty)` / `(-\infty, a]` questions cleanly.
    if target.mc_options:
        valid_opts: list[int] = []
        for idx, opt_raw in enumerate(target.mc_options[:5]):
            opt_c = _strip_tex_wrappers(opt_raw)
            opt_c = re.sub(r"^[A-E]\s*[\.\):]\s*", "", opt_c).strip()
            if "=" in opt_c:
                opt_c = opt_c.split("=", 1)[1].strip()
            dom_o = _domain_string_to_set(opt_c)
            if dom_o is None and opt_c in ("R", r"\mathbb{R}"):
                dom_o = sp.S.Reals
            if dom_o is None:
                continue
            # Strictly monotonic iff NO stationary point lies strictly in the interior of dom_o
            # For intervals (a, b) or [a, b), any stationary point strictly between inf & sup breaks 1-1!
            interior_pts = [
                p for p in pts
                if isinstance(dom_o, sp.Interval) and (p > dom_o.start and p < dom_o.end)
            ]
            if dom_o is sp.S.Reals:
                interior_pts = pts
            if not interior_pts:
                valid_opts.append(idx)
        if len(valid_opts) == 1:
            letter = ("A", "B", "C", "D", "E")[valid_opts[0]]
            return [
                DerivedFact(
                    fact_id=f"mono_{len(state.derived_facts)}",
                    theorem_id="THM_MONOTONIC_RESTRICTED_INVERSE",
                    part_label=target.part_label,
                    kind="mc_choice",
                    latex=letter,
                    domain_condition=_strip_tex_wrappers(target.mc_options[valid_opts[0]]),
                    verified=True,
                    verification_note=f"Unique monotonic domain free of interior f'(x)=0 roots {pts}",
                )
            ]
        # Fallback for scalar MC options asking for boundary endpoint `a` in `[a, \infty)` or `(-\infty, a]`
        if re.search(r"\[\s*[a-zA-Z]\s*,\s*(?:\\infty|oo|infty)\s*[\)\]]", state.problem.stem + target.prompt_text):
            crit_val = sp.simplify(pts[-1])
            return [
                DerivedFact(
                    fact_id=f"mono_crit_{len(state.derived_facts)}",
                    theorem_id="THM_MONOTONIC_RESTRICTED_INVERSE",
                    part_label=target.part_label,
                    kind="parameter",
                    latex=sp.latex(crit_val),
                    numeric_approx=float(sp.N(crit_val)) if crit_val.is_number else None,
                    verified=True,
                    verification_note=f"Rightmost turning point from f'(x)=0 is {sp.latex(crit_val)}",
                )
            ]
        if re.search(r"[\(\[]\s*-\s*(?:\\infty|oo|infty)\s*,\s*[a-zA-Z]\s*[\)\]]", state.problem.stem + target.prompt_text):
            crit_val = sp.simplify(pts[0])
            return [
                DerivedFact(
                    fact_id=f"mono_crit_{len(state.derived_facts)}",
                    theorem_id="THM_MONOTONIC_RESTRICTED_INVERSE",
                    part_label=target.part_label,
                    kind="parameter",
                    latex=sp.latex(crit_val),
                    numeric_approx=float(sp.N(crit_val)) if crit_val.is_number else None,
                    verified=True,
                    verification_note=f"Leftmost turning point from f'(x)=0 is {sp.latex(crit_val)}",
                )
            ]

    # Otherwise emit largest right-hand monotonic interval [pts[-1], oo) as domain fact
    right_ltx = _format_sympy_set_latex(cand_intervals[-1])
    if "domain" in low or "largest" in low or "greatest" in low:
        return [
            DerivedFact(
                fact_id=f"mono_{len(state.derived_facts)}",
                theorem_id="THM_MONOTONIC_RESTRICTED_INVERSE",
                part_label=target.part_label,
                kind="domain",
                latex=right_ltx,
                domain_condition=right_ltx,
                verified=True,
                verification_note=f"f'(x)=0 stationary points at {pts}",
            )
        ]
    return []


def _theorem_second_order_ivp(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Integrate 1st or 2nd order IVPs `f''(x)=...` / `f'(x)=...` using explicit boundary conditions."""
    full_txt = state.problem.stem + "\n" + target.prompt_text
    if not ("f''" in full_txt or "f'" in full_txt or r"\frac{d^2" in full_txt or r"\frac{dy}{dx}" in full_txt):
        return []
    m_d2 = re.search(r"f\s*''\s*\(\s*([a-zA-Z])\s*\)\s*=\s*([^$,;]+)", full_txt)
    m_d1 = re.search(r"(?<![a-zA-Z])f\s*'\s*\(\s*(x|t|u)\s*\)\s*=\s*([^$,;]+)", full_txt)
    ics_d1 = re.findall(r"(?<![a-zA-Z])f'\s*\(\s*([^)=]+?)\s*\)\s*=\s*([^$,;\s]+)", full_txt)
    ics_f = re.findall(r"(?<![a-zA-Z'])f\s*\(\s*([^)=]+?)\s*\)\s*=\s*([^$,;\s]+)", full_txt)
    ics_d1 = [(x0, y0) for x0, y0 in ics_d1 if not re.fullmatch(r"[xtuz]", x0.strip())]
    ics_f = [(x0, y0) for x0, y0 in ics_f if not re.fullmatch(r"[xtuz]", x0.strip())]

    if m_d2 and ics_d1 and ics_f:
        vname = m_d2.group(1)
        pm2 = parse_math_expression(m_d2.group(2))
        px1 = parse_math_expression(ics_d1[0][0])
        py1 = parse_math_expression(ics_d1[0][1])
        px0 = parse_math_expression(ics_f[0][0])
        py0 = parse_math_expression(ics_f[0][1])
        if all(p.parse_ok for p in (pm2, px1, py1, px0, py0)):
            x = sp.Symbol(vname, real=True)
            f2 = _rebind_real(pm2.sympy_obj)
            anti1 = sp.integrate(f2, x)
            c1 = sp.simplify(py1.sympy_obj - anti1.subs(x, px1.sympy_obj))
            f1 = sp.simplify(anti1 + c1)
            anti0 = sp.integrate(f1, x)
            c0 = sp.simplify(py0.sympy_obj - anti0.subs(x, px0.sympy_obj))
            fx = sp.simplify(anti0 + c0)
            if (
                sp.simplify(sp.diff(fx, x, 2) - f2) == 0
                and sp.simplify(sp.diff(fx, x).subs(x, px1.sympy_obj) - py1.sympy_obj) == 0
                and sp.simplify(fx.subs(x, px0.sympy_obj) - py0.sympy_obj) == 0
            ):
                ans = sp.latex(fx)
                return [
                    DerivedFact(
                        fact_id=f"ivp2_{len(state.derived_facts)}",
                        theorem_id="THM_IVP_ANTIDERIVATIVE_RECONSTRUCTION",
                        part_label=target.part_label,
                        kind="expression",
                        latex=ans,
                        verified=True,
                        verification_note="2nd-order IVP exact differentiation + both boundary conditions verified",
                    )
                ]

    if m_d1 and ics_f and not ("tangent" in full_txt.lower() or "normal" in full_txt.lower()):
        vname = m_d1.group(1)
        pm1 = parse_math_expression(m_d1.group(2))
        px0 = parse_math_expression(ics_f[0][0])
        py0 = parse_math_expression(ics_f[0][1])
        if all(p.parse_ok for p in (pm1, px0, py0)):
            x = sp.Symbol(vname, real=True)
            f1 = _rebind_real(pm1.sympy_obj)
            anti = sp.integrate(f1, x)
            c0 = sp.simplify(py0.sympy_obj - anti.subs(x, px0.sympy_obj))
            fx = sp.simplify(anti + c0)
            if sp.simplify(sp.diff(fx, x) - f1) == 0 and sp.simplify(fx.subs(x, px0.sympy_obj) - py0.sympy_obj) == 0:
                ans = sp.latex(fx)
                return [
                    DerivedFact(
                        fact_id=f"ivp1_{len(state.derived_facts)}",
                        theorem_id="THM_IVP_ANTIDERIVATIVE_RECONSTRUCTION",
                        part_label=target.part_label,
                        kind="expression",
                        latex=ans,
                        verified=True,
                        verification_note="1st-order IVP exact derivative + initial condition verified",
                    )
                ]
    return []


def _theorem_visual_evidence_constraints(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Transform upstream VisualMathEvidence into exact algebraic/integral/probability constraints."""
    ve = state.problem.visual_evidence
    if ve is None or not ve.source_verified:
        return []
    low = (state.problem.stem + "\n" + target.prompt_text).lower()

    # 1. Discrete probability table from diagram/figure table
    if ve.discrete_table:
        pairs: list[tuple[sp.Expr, sp.Expr]] = []
        param_syms: set[sp.Symbol] = set()
        for xv_s, pv_s in ve.discrete_table:
            px = parse_math_expression(xv_s)
            pp = parse_math_expression(pv_s)
            if px.parse_ok and pp.parse_ok and isinstance(px.sympy_obj, sp.Expr) and isinstance(pp.sympy_obj, sp.Expr):
                pe = _rebind_real(pp.sympy_obj)
                pairs.append((_rebind_real(px.sympy_obj), pe))
                param_syms.update(pe.free_symbols)
        if pairs and len(param_syms) == 1:
            ksym = next(iter(param_syms))
            sol = sp.solve(sp.Eq(sum(p for _, p in pairs), 1), ksym)
            if len(sol) == 1:
                kv = sp.simplify(sol[0])
                pairs = [(xv, sp.simplify(pv.subs(ksym, kv))) for xv, pv in pairs]
                state.bindings[ksym.name] = sp.latex(kv)
                if "expected value" in low or "mean" in low or "e(" in low:
                    ev = sp.simplify(sum(xv * pv for xv, pv in pairs))
                    return [
                        DerivedFact(
                            fact_id=f"vis_pmf_{len(state.derived_facts)}",
                            theorem_id="THM_VISUAL_EVIDENCE_CONSTRAINTS",
                            part_label=target.part_label,
                            kind="expression",
                            latex=sp.latex(ev),
                            numeric_approx=float(sp.N(ev)),
                            verified=True,
                            verification_note="Visual discrete PMF normalized to 1 and expected value computed",
                        )
                    ]
                return [
                    DerivedFact(
                        fact_id=f"vis_pmf_{len(state.derived_facts)}",
                        theorem_id="THM_VISUAL_EVIDENCE_CONSTRAINTS",
                        part_label=target.part_label,
                        kind="parameter",
                        latex=sp.latex(kv),
                        target_symbol=ksym.name,
                        numeric_approx=float(sp.N(kv)),
                        verified=True,
                        verification_note="Visual discrete PMF normalized sum=1",
                        derived_bindings={ksym.name: sp.latex(kv)},
                    )
                ]

    # 2. Shaded region area between visual bounds with known function rule
    if ve.shaded_intervals and state.reasoning_ir.functions and "area" in low:
        lo_s, hi_s = ve.shaded_intervals[0]
        plo, phi = parse_math_expression(lo_s), parse_math_expression(hi_s)
        fn = state.reasoning_ir.functions[-1]
        p_fn = parse_math_expression(fn.rule_latex)
        if plo.parse_ok and phi.parse_ok and p_fn.parse_ok:
            expr = _apply_bindings(_rebind_real(p_fn.sympy_obj), _current_bindings(state))
            x = next((s for s in expr.free_symbols if s.name == (fn.arg_var or "x")), sp.Symbol("x", real=True))
            val = sp.simplify(sp.integrate(sp.Abs(expr), (x, plo.sympy_obj, phi.sympy_obj)))
            if not val.has(sp.Integral):
                return [
                    DerivedFact(
                        fact_id=f"vis_area_{len(state.derived_facts)}",
                        theorem_id="THM_VISUAL_EVIDENCE_CONSTRAINTS",
                        part_label=target.part_label,
                        kind="expression",
                        latex=sp.latex(val),
                        numeric_approx=float(sp.N(val)) if val.is_number else None,
                        verified=True,
                        verification_note=f"Visual shaded interval [{lo_s}, {hi_s}] exact definite integral",
                    )
                ]

    # 3. Unknown parameter fit from plotted curve points + x_intercepts + y_intercept
    pts_all: list[tuple[str, str]] = list(ve.points)
    for xi in ve.x_intercepts:
        pts_all.append((xi, "0"))
    if ve.y_intercept:
        pts_all.append(("0", ve.y_intercept))
    if pts_all and state.reasoning_ir.functions:
        fn = state.reasoning_ir.functions[-1]
        p_fn = parse_math_expression(fn.rule_latex)
        if p_fn.parse_ok and isinstance(p_fn.sympy_obj, sp.Expr):
            expr = _rebind_real(p_fn.sympy_obj)
            x = sp.Symbol(fn.arg_var or "x", real=True)
            params = sorted((s for s in expr.free_symbols if s.name != x.name), key=lambda s: s.name)
            if params and len(pts_all) >= len(params):
                fit_eqs: list[sp.Eq] = []
                for px_s, py_s in pts_all:
                    px_p, py_p = parse_math_expression(px_s), parse_math_expression(py_s)
                    if px_p.parse_ok and py_p.parse_ok:
                        fit_eqs.append(sp.Eq(expr.subs(x, px_p.sympy_obj), py_p.sympy_obj))
                sol_list = sp.solve(fit_eqs, params, dict=True)
                if len(sol_list) == 1:
                    sdict = sol_list[0]
                    bindings_out = {k.name: sp.latex(sp.simplify(v)) for k, v in sdict.items()}
                    fitted = sp.simplify(expr.subs(sdict))
                    ans = ", ".join(f"{k} = {v}" for k, v in sorted(bindings_out.items())) if "value" in low else sp.latex(fitted)
                    return [
                        DerivedFact(
                            fact_id=f"vis_fit_{len(state.derived_facts)}",
                            theorem_id="THM_VISUAL_EVIDENCE_CONSTRAINTS",
                            part_label=target.part_label,
                            kind="expression",
                            latex=ans,
                            verified=True,
                            verification_note=f"Solved {len(params)} curve parameters from {len(fit_eqs)} visual constraints",
                            derived_bindings=bindings_out,
                        )
                    ]
    return []


def _theorem_mc_counterexample_elimination(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Verify & uniquely select an MC option by direct substitution + falsifying all other options."""
    if not target.mc_options or len(target.mc_options) < 4:
        return []
    low = (state.problem.stem + "\n" + target.prompt_text).lower()
    # Focus on MC problems asking which value/root solves a concrete extracted single-variable equation
    if not ("solve" in low or "solution" in low or "root" in low or "value of x" in low or "satisf" in low):
        return []
    eq_ltx = next((e for e in state.raw_equations if "x" in e), "")
    if not eq_ltx or "=" not in eq_ltx:
        return []
    pm_e = parse_math_expression(eq_ltx)
    if not pm_e.parse_ok or not isinstance(pm_e.sympy_obj, sp.Equality):
        return []
    diff = _rebind_real(pm_e.sympy_obj.lhs - pm_e.sympy_obj.rhs)
    if len(diff.free_symbols) != 1:
        return []
    var = next(iter(diff.free_symbols))
    ir_eq = parse_to_canonical_ir(eq_ltx)
    verifier = MathVerificationEngine()
    dom = verifier._effective_domain_from_constraints(ir_eq.constraints, var, sp.S.Reals) or sp.S.Reals

    surviving: list[int] = []
    refuted = 0
    for idx, opt_raw in enumerate(target.mc_options[:5]):
        opt_c = _strip_tex_wrappers(opt_raw)
        opt_c = re.sub(r"^[A-E]\s*[\.\):]\s*", "", opt_c).strip()
        if "=" in opt_c:
            opt_c = opt_c.split("=", 1)[1].strip()
        cand_strs = [c.strip() for c in opt_c.split(",") if c.strip()]
        if not cand_strs:
            continue
        all_ok = True
        any_bad = False
        for cs in cand_strs:
            pm_c = parse_math_expression(cs)
            if not pm_c.parse_ok or not isinstance(pm_c.sympy_obj, sp.Expr) or pm_c.sympy_obj.free_symbols - {sp.Symbol("pi")}:
                all_ok = False
                break
            val = _rebind_real(pm_c.sympy_obj)
            if dom.contains(val) is sp.false:
                any_bad = True
                all_ok = False
                break
            res = sp.simplify(diff.subs(var, val))
            if res != 0 and (not getattr(res, "is_number", False) or abs(complex(sp.N(res))) > 1e-8):
                any_bad = True
                all_ok = False
                break
        if all_ok:
            surviving.append(idx)
        elif any_bad:
            refuted += 1

    if len(surviving) == 1 and refuted == len(target.mc_options[:5]) - 1:
        letter = ("A", "B", "C", "D", "E")[surviving[0]]
        return [
            DerivedFact(
                fact_id=f"elim_{len(state.derived_facts)}",
                theorem_id="THM_MC_COUNTEREXAMPLE_ELIMINATION",
                part_label=target.part_label,
                kind="mc_choice",
                latex=letter,
                verified=True,
                verification_note=f"Falsified {refuted} options by back-substitution into `{eq_ltx}`; {letter} uniquely verified",
            )
        ]
    return []


def _theorem_domain_from_operators(state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
    """Compute exact maximal real domain from log, even-root, and denominator operator constraints."""
    low = (state.problem.stem + "\n" + target.prompt_text).lower()
    if "domain" not in low:
        return []
    if "[a," in low.replace(" ", "") or "(-\\infty,a]" in low.replace(" ", "") or "inverse" in low:
        return []

    rule_ltx = ""
    var_name = "x"
    if state.reasoning_ir.functions:
        fn = state.reasoning_ir.functions[-1]
        rule_ltx = fn.rule_latex
        var_name = fn.arg_var or "x"
    else:
        m_map = re.search(r"([a-zA-Z])\s*(?:↦|\\mapsto)\s*(.+?)(?:\$|\\\)|\\\]|\n|$)", state.problem.stem)
        if m_map:
            var_name = m_map.group(1)
            rule_ltx = m_map.group(2).strip()
        else:
            for eq_s in state.raw_equations:
                lhs, rhs = eq_s.split("=", 1)
                if re.fullmatch(r"(?:[a-zA-Z]\([a-zA-Z]\)|[yf])", lhs.strip()):
                    rule_ltx = rhs.strip()
                    break
    if not rule_ltx:
        return []
    pm = parse_math_expression(rule_ltx)
    if not pm.parse_ok or not isinstance(pm.sympy_obj, sp.Expr) or _has_uninterpreted(pm.sympy_obj):
        return []
    expr = _rebind_real(pm.sympy_obj)
    x = next((s for s in expr.free_symbols if s.name == var_name), None)
    if x is None or expr.free_symbols != {x}:
        return []

    dom: sp.Set = sp.S.Reals
    saw_constraint = False
    for node in sp.preorder_traversal(expr):
        if isinstance(node, sp.log):
            saw_constraint = True
            arg = node.args[0]
            sol = sp.solveset(arg > 0, x, domain=sp.S.Reals)
            dom = sp.Intersection(dom, sol)
        elif isinstance(node, sp.Pow):
            base, exp = node.args
            if exp.is_Rational and not exp.is_Integer and exp.q % 2 == 0:
                saw_constraint = True
                cond = (base >= 0) if exp > 0 else (base > 0)
                sol = sp.solveset(cond, x, domain=sp.S.Reals)
                dom = sp.Intersection(dom, sol)
            elif exp.is_number and exp < 0:
                saw_constraint = True
                zeros = sp.solveset(sp.Eq(base, 0), x, domain=sp.S.Reals)
                dom = sp.Complement(dom, zeros)
    if not saw_constraint or isinstance(dom, (sp.ConditionSet, sp.Intersection, sp.Complement)):
        return []
    dom_ltx = _format_sympy_set_latex(dom)
    return [
        DerivedFact(
            fact_id=f"dom_op_{len(state.derived_facts)}",
            theorem_id="THM_DOMAIN_FROM_OPERATORS",
            part_label=target.part_label,
            kind="domain",
            latex=dom_ltx,
            domain_condition=dom_ltx,
            verified=True,
            verification_note=f"Exact maximal real domain over {sp.latex(expr)} yielded {dom_ltx}",
        )
    ]


class TheoremLibrary:
    """Registry & dispatcher for Phase VI SAPIENCE executable mathematical theorems."""

    def __init__(
        self,
        *,
        verifier: MathVerificationEngine | None = None,
        orchestrator: WholeQuestionSolverOrchestrator | None = None,
        disabled_theorems: set[str] | None = None,
    ) -> None:
        self.verifier = verifier or MathVerificationEngine()
        self.orchestrator = orchestrator or WholeQuestionSolverOrchestrator(verifier=self.verifier)
        self.disabled_theorems: set[str] = set(disabled_theorems or ())
        self.theorems: list[ExecutableTheorem] = self._build_theorems()

    def _orchestrated_fallback_apply(self, state: MathProblemState, target: ProblemTarget) -> list[DerivedFact]:
        """Execute verified deterministic VCE domain/calculus/probability/algebra solver as composable base theorems."""
        matching_goal: SolveGoal | None = next(
            (g for g in state.reasoning_ir.goals if g.part_label == target.part_label and g.raw_prompt == target.prompt_text),
            None,
        )
        if matching_goal is None:
            return []
        raw_all = (state.problem.stem + "\n" + target.prompt_text).replace(" ", "")
        if matching_goal.goal_kind == GoalKind.ODE_SOLVE and (
            "''" in raw_all or r"\frac{d^2" in raw_all or r"\frac{d^{2}" in raw_all
        ):
            # Base ODE solver handles first-order IVPs only; avoid false 1st-order collision on 2nd-order IVPs.
            return []
        if (
            matching_goal.goal_kind == GoalKind.SOLVE_INEQUALITY
            and "function_composition" in target.intent_tags
            and "=" in (state.problem.stem or "")
        ):
            return []
        # Build symbolic bindings from current state
        sym_bindings = _current_bindings(state)
        part_res: SolvedPartResult = self.orchestrator._solve_goal(
            state.problem.to_solver_input(),
            state.reasoning_ir,
            matching_goal,
            sym_bindings,
        )
        if part_res.status != "solved_verified":
            return []
        # Guard against blind \mathbb{R} emission when log/radical/rational syntax exists
        if (
            matching_goal.goal_kind == GoalKind.MAXIMAL_DOMAIN
            and part_res.answer_latex == r"\mathbb{R}"
            and any(tok in raw_all for tok in (r"\ln", r"\log", r"\sqrt", r"\frac"))
        ):
            return []
        sel_mc = part_res.selected_mc_option
        if sel_mc is None and state.problem.question_type == QuestionType.MULTIPLE_CHOICE and target.mc_options:
            sel_mc = self.orchestrator._match_mc_option(part_res, target.mc_options)
            if sel_mc is None:
                return []
        final_ltx = sel_mc if sel_mc is not None else part_res.answer_latex
        return [
            DerivedFact(
                fact_id=f"orch_{len(state.derived_facts)}",
                theorem_id=f"THM_BASE_{matching_goal.goal_kind.value.upper()}",
                part_label=target.part_label,
                kind="mc_choice" if sel_mc is not None else "expression",
                latex=final_ltx,
                numeric_approx=part_res.numeric_approx,
                domain_condition=part_res.domain_condition,
                units=part_res.units,
                verified=part_res.self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT,
                verification_note="; ".join(s.operation for s in part_res.steps),
                derived_bindings=dict(part_res.derived_bindings),
            )
        ]

    def _build_theorems(self) -> list[ExecutableTheorem]:
        return [
            ExecutableTheorem(
                theorem_id="THM_VISUAL_EVIDENCE_CONSTRAINTS",
                name="Visual Evidence to Symbolic Constraints",
                category="visual_intelligence",
                description="Translates verified curve points, shaded intervals, and discrete tables into equations/integrals.",
                apply=_theorem_visual_evidence_constraints,
                priority=10,
            ),
            ExecutableTheorem(
                theorem_id="THM_FACTOR_REMAINDER",
                name="Polynomial Factor & Remainder Theorem",
                category="algebra",
                description="Extracts linear divisor root, enforces P(r)=0, and filters forbidden parameters.",
                apply=_theorem_factor_remainder,
                priority=15,
            ),
            ExecutableTheorem(
                theorem_id="THM_EQUATION_INVERSION_FILTERED",
                name="Domain-Filtered Equation Inversion",
                category="algebra_domains",
                description="Solves symbolic equations for target variables while discarding branches violating log/radical domains.",
                apply=_theorem_equation_inversion_filtered,
                priority=20,
            ),
            ExecutableTheorem(
                theorem_id="THM_FUNCTION_COMPOSITION_CLOSURE",
                name="Function Composition & Restricted Preimage Closure",
                category="functions",
                description="Evaluates nested compositions f(g(x)) = c and enforces both inner and outer domains.",
                apply=_theorem_function_composition_closure,
                priority=22,
            ),
            ExecutableTheorem(
                theorem_id="THM_PARAMETRIC_LINEAR_REGIME",
                name="Parametric 2x2 Linear Regime Classifier",
                category="linear_algebra",
                description="Classifies unique/none/infinite linear solution regimes independent of variable ordering.",
                apply=_theorem_parametric_linear_regime,
                priority=25,
            ),
            ExecutableTheorem(
                theorem_id="THM_DOMAIN_FROM_OPERATORS",
                name="Operator-Driven Maximal Real Domain Analyzer",
                category="domains",
                description="Computes maximal real domains by intersecting log positivity, even-root, and denominator constraints.",
                apply=_theorem_domain_from_operators,
                priority=26,
            ),
            ExecutableTheorem(
                theorem_id="THM_IVP_ANTIDERIVATIVE_RECONSTRUCTION",
                name="First & Second Order IVP Reconstruction",
                category="calculus",
                description="Integrates f'(x) and f''(x) boundary value problems with exact differentiation verification.",
                apply=_theorem_second_order_ivp,
                priority=28,
            ),
            ExecutableTheorem(
                theorem_id="THM_MONOTONIC_RESTRICTED_INVERSE",
                name="Monotonic Critical-Point Restricted Inverse Analysis",
                category="calculus_functions",
                description="Determines maximal 1-1 intervals via f'(x)=0 zeros to admit/refute inverse domains.",
                apply=_theorem_monotonic_restricted_inverse,
                priority=32,
            ),
            ExecutableTheorem(
                theorem_id="THM_ORCHESTRATED_BASE_THEOREMS",
                name="Symbolic Calculus, Probability & Algebra Verification Suite",
                category="foundational",
                description="Applies verified calculus, domain intersection, binomial/normal, vector, matrix & pseudocode theorems.",
                apply=self._orchestrated_fallback_apply,
                priority=60,
            ),
            ExecutableTheorem(
                theorem_id="THM_MC_COUNTEREXAMPLE_ELIMINATION",
                name="Multiple-Choice Counterexample Falsification",
                category="verification",
                description="Falsifies distractors by substitution and domain checks until one exact candidate survives.",
                apply=_theorem_mc_counterexample_elimination,
                priority=80,
            ),
        ]

    def active_theorems(self) -> list[ExecutableTheorem]:
        return sorted(
            (t for t in self.theorems if t.theorem_id not in self.disabled_theorems),
            key=lambda t: t.priority,
        )

    def match_fact_to_mc(self, fact: DerivedFact, options: list[str]) -> str | None:
        """Strictly verify whether a derived fact uniquely identifies one MC option A..E."""
        if fact.kind == "mc_choice" and fact.latex in ("A", "B", "C", "D", "E"):
            return fact.latex
        clean_opts = [re.sub(r"^[A-E]\s*[\.\):]\s*", "", str(o).strip()).strip() for o in options]
        pr = SolvedPartResult(
            label=fact.part_label or "MC",
            goal_kind=GoalKind.EVAL_EXPRESSION,
            status="solved_verified",
            answer_latex=fact.latex,
            exact_latex=fact.latex,
            numeric_approx=fact.numeric_approx,
        )
        try:
            return self.orchestrator._match_mc_option(pr, clean_opts)
        except Exception:
            return None

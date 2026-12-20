"""Student-Facing Semantic Reconstruction Bridge -> PROJECT ARCHIMEDES Kernel.

Strictly consumes ONLY anonymous student-facing text, options, and sub-parts.
NEVER reads teacher answers, keys, solutions, or question-ID lookup tables.

Pipeline:
  1. Strip generic exam cover-page/instruction boilerplate before the problem statement.
  2. Normalize PDF-extracted Unicode math spacing (`x ^3`, `5e -3x`, `4 ln 6`, `x∈R`).
  3. Reconstruct general mathematical objects (functions, equations, integrals, inverses)
     into AST-safe SymPy expressions.
  4. Solve independently using `sympy.solveset` / `integrate` / `diff` and select unique
     matching MCQ option when present.
  5. Honestly abstain (`requires_visual` / `abstained`) when evidence is insufficient.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

import sympy as sp

from mie.archimedes.kernel import CanonicalDomain, ObligationBundle, solve_and_verify

X = sp.Symbol("x", real=True)
T = sp.Symbol("t", real=True)
Y = sp.Symbol("y", real=True)

SolveStatus = Literal["solved", "abstained", "requires_visual", "failed"]


@dataclass(frozen=True)
class IndependentStudentSolution:
    problem_id: str
    status: SolveStatus
    category: str
    reconstructed_problem: str
    computed_answer: str
    selected_option: str | None = None
    reason: str = ""
    obligation_id: str = ""
    parts_solved: list[dict[str, Any]] = field(default_factory=list)


def strip_exam_cover_boilerplate(raw: str) -> str:
    """Remove standard printed cover-page headers/instructions prepended by PDF extractors."""
    if not raw:
        return ""
    s = " ".join(raw.split())
    # Common cover-page footer right before Question 1 / stem begins
    m = re.search(r"Independent practice paper\s*·\s*\d+\s*marks(?:\s+\d+\s*marks)?\s+", s, re.I)
    if m:
        s = s[m.end():]
    else:
        m2 = re.search(r"Diagrams with numbered axes are drawn to scale\.\s*", s, re.I)
        if m2:
            s = s[m2.end():]
    return s.strip()


def normalize_pdf_math(raw: str) -> str:
    """Normalize PDF-extracted Unicode math notation into parseable SymPy syntax."""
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
        .replace("√(", "sqrt(")
        .replace("√", "sqrt")
        .replace("ln(", "log(")
        .replace("∞", "oo")
    )
    # Collapse spaces around exponent caret: `x ^3` -> `x**3`
    s = re.sub(r"\s*\^\s*", "**", s)
    # Handle `e -3x`, `5e -3x`, `t^3 e -t` -> `exp(-3*x)`, `5*exp(-3*x)`, `t^3*exp(-t)`
    s = re.sub(r"(?<![a-zA-Z])e\s*([+-]?\d*\.?\d*)\s*([xt])\b", lambda m: f"exp({(m.group(1) or '1')}*{m.group(2)})", s)
    s = re.sub(r"\be\*\*\(([^)]+)\)", r"exp(\1)", s)
    # Handle `4 ln 6` / `4 log 6` -> `4*log(6)`
    s = re.sub(r"\bln\s+(\d+(?:\.\d+)?)\b", r"log(\1)", s)
    s = re.sub(r"\blog\s+(\d+(?:\.\d+)?)\b", r"log(\1)", s)
    # Implicit multiplication: `5x` -> `5*x`, `4log(` -> `4*log(`, `5exp(` -> `5*exp(`
    s = re.sub(r"(\d)\s*([a-zA-Z(])", r"\1*\2", s)
    s = re.sub(r"(\))\s*([\d(a-zA-Z])", r"\1*\2", s)
    s = re.sub(r"\b(pi|x|t)\s*\(", r"\1*(", s)
    for fn in ("sin", "cos", "tan", "exp", "log", "sqrt", "Abs"):
        s = s.replace(f"{fn}*(", f"{fn}(")
    s = s.replace("p*i", "pi")
    return s.strip()


def _to_sympy(raw: str) -> sp.Expr:
    norm = normalize_pdf_math(raw)
    locals_map: dict[str, Any] = {
        "x": X, "t": T, "y": Y, "e": sp.E, "pi": sp.pi, "oo": sp.oo,
        "sin": sp.sin, "cos": sp.cos, "tan": sp.tan,
        "exp": sp.exp, "log": sp.log, "sqrt": sp.sqrt, "Abs": sp.Abs,
    }
    return sp.sympify(norm, locals=locals_map)


def _match_mcq_option(value: sp.Expr, options: list[str]) -> tuple[str | None, str]:
    """Strict MCQ option matching: enforces 5 pairwise-distinct options & unique match."""
    if not options:
        return None, ""
    if len(options) != 5:
        return None, f"MCQ requires 5 options, got {len(options)}."
    parsed: list[sp.Expr | None] = []
    for opt_raw in options:
        try:
            parsed.append(_to_sympy(opt_raw))
        except Exception:
            parsed.append(None)
    # Pairwise uniqueness check across ALL options (never accept duplicate correct or distractor options!)
    for i in range(5):
        for j in range(i + 1, 5):
            if parsed[i] is not None and parsed[j] is not None:
                diff = sp.simplify(parsed[i] - parsed[j])
                if diff == 0 or (not diff.free_symbols and abs(complex(diff.evalf())) < 1e-6):
                    return None, f"Duplicate mathematically equivalent MCQ options: {options[i]!r} and {options[j]!r}."
            elif options[i].strip() == options[j].strip():
                return None, f"Duplicate MCQ options: {options[i]!r}."
    matches: list[str] = []
    for idx, opt_expr in enumerate(parsed):
        if opt_expr is None:
            continue
        diff = sp.simplify(value - opt_expr)
        if diff == 0 or (not diff.free_symbols and abs(complex(diff.evalf())) < 1e-6):
            matches.append("ABCDE"[idx])
    if len(matches) == 1:
        return matches[0], ""
    if len(matches) > 1:
        return None, f"Multiple MCQ options match computed value: {matches}."
    return None, "No MCQ option matches computed value."


def solve_anonymous_student_problem(
    *,
    problem_id: str,
    student_text: str,
    options: list[str] | None = None,
    parts: list[dict[str, Any]] | None = None,
    has_figure: bool = False,
) -> IndependentStudentSolution:
    """Independently reconstruct & solve a student-facing math problem (NO teacher answers!)."""
    opts = options or []
    clean = strip_exam_cover_boilerplate(student_text)

    # 1. Explicit visual dependency check: only abstain if figure is required and missing
    if has_figure and not any(tok in clean.lower() for tok in ("f(x) =", "g(x) =", "h(t) =")):
        return IndependentStudentSolution(
            problem_id=problem_id, status="requires_visual", category="visual_missing",
            reconstructed_problem=clean[:200], computed_answer="",
            reason="Question requires visual/diagram evidence not supplied.",
        )

    # 2. Composition evaluation: "For f(x) = ... and g(x) = ..., the value of f(g(a)) is"
    m_comp = re.search(
        r"f\(x\)\s*=\s*([^,]+?)\s+and\s+g\(x\)\s*=\s*([^,]+?)\s*,\s*(?:the\s+value\s+of\s+)?f\(g\(([−-]?\d+(?:/\d+|\.\d+)?)\)\)",
        clean, re.I,
    )
    if m_comp:
        try:
            fx = _to_sympy(m_comp.group(1))
            gx = _to_sympy(m_comp.group(2))
            pt = _to_sympy(m_comp.group(3))
            composed = sp.simplify(fx.subs(X, gx))
            val = sp.simplify(composed.subs(X, pt))
            sel, mc_err = _match_mcq_option(val, opts)
            if mc_err:
                return IndependentStudentSolution(problem_id, "failed", "composition_eval", f"f(g({pt}))={val}", str(val), reason=mc_err)
            proof = solve_and_verify(ObligationBundle(
                question_id=problem_id, part_id="a", context=clean, expr=composed, var=X,
                goal="evaluate", params={"at": pt}, options=tuple(opts), key=sel, claimed_answer=val,
            ))
            st: SolveStatus = "solved" if proof.status == "verified" else "failed"
            return IndependentStudentSolution(
                problem_id=problem_id, status=st, category="composition_eval",
                reconstructed_problem=f"f(x)={fx}, g(x)={gx}, eval f(g({pt}))",
                computed_answer=str(val), selected_option=sel,
                reason=proof.detail, obligation_id=proof.obligation_id,
            )
        except Exception as exc:
            return IndependentStudentSolution(problem_id, "abstained", "composition_eval", clean[:160], "", reason=str(exc))

    # 3. Equation solving: "The solution of <lhs> = <rhs> is"
    m_eq = re.search(r"solution\s+of\s+([^=]+?)\s*=\s*(.+?)\s+is\b", clean, re.I)
    if m_eq:
        try:
            lhs = _to_sympy(m_eq.group(1))
            rhs = _to_sympy(m_eq.group(2))
            sset = sp.solveset(lhs - rhs, X, domain=sp.S.Reals)
            if isinstance(sset, sp.FiniteSet) and len(sset) == 1:
                val = sp.simplify(next(iter(sset)))
                sel, mc_err = _match_mcq_option(val, opts)
                if mc_err:
                    return IndependentStudentSolution(problem_id, "failed", "solve_equation", f"Solve {lhs}={rhs}", str(val), reason=mc_err)
                proof = solve_and_verify(ObligationBundle(
                    question_id=problem_id, part_id="a", context=clean, expr=lhs - rhs, var=X,
                    goal="solve_equation", params={"rhs": 0}, options=tuple(opts), key=sel, claimed_answer=(val,),
                ))
                st = "solved" if proof.status == "verified" else "failed"
                return IndependentStudentSolution(
                    problem_id=problem_id, status=st, category="solve_equation",
                    reconstructed_problem=f"Solve {lhs} = {rhs} over R",
                    computed_answer=str(val), selected_option=sel,
                    reason=proof.detail, obligation_id=proof.obligation_id,
                )
        except Exception as exc:
            return IndependentStudentSolution(problem_id, "abstained", "solve_equation", clean[:160], "", reason=str(exc))

    # 4. Area under curve / definite integral: "area under the graph of f(x) = ... on [a, b]"
    m_area = re.search(
        r"area\s+under\s+(?:the\s+graph\s+of\s+)?(?:f\(x\)\s*=\s*|y\s*=\s*)?([^,]+?)\s+on\s*\[\s*([^,\]]+)\s*,\s*([^\]]+)\s*\]",
        clean, re.I,
    )
    if m_area:
        try:
            fx = _to_sympy(m_area.group(1))
            lo = _to_sympy(m_area.group(2))
            hi = _to_sympy(m_area.group(3))
            min_v = sp.calculus.util.minimum(fx, X, sp.Interval(lo, hi))
            if min_v is not None and min_v.is_real and float(min_v.evalf()) >= -1e-12:
                val = sp.simplify(sp.integrate(fx, (X, lo, hi)))
                sel, mc_err = _match_mcq_option(val, opts)
                if mc_err:
                    return IndependentStudentSolution(problem_id, "failed", "area_integral", f"Area {fx} on [{lo},{hi}]", str(val), reason=mc_err)
                proof = solve_and_verify(ObligationBundle(
                    question_id=problem_id, part_id="a", context=clean, expr=fx, var=X,
                    domain=CanonicalDomain("closed", lo, hi), goal="definite_integral",
                    options=tuple(opts), key=sel, claimed_answer=val,
                ))
                st = "solved" if proof.status == "verified" else "failed"
                return IndependentStudentSolution(
                    problem_id=problem_id, status=st, category="area_integral",
                    reconstructed_problem=f"∫_[{lo},{hi}] ({fx}) dx (symbolic min >= 0 verified)",
                    computed_answer=str(val), selected_option=sel,
                    reason=proof.detail, obligation_id=proof.obligation_id,
                )
        except Exception as exc:
            return IndependentStudentSolution(problem_id, "abstained", "area_integral", clean[:160], "", reason=str(exc))

    # 5. Derivative at a point: "gradient of f(x) = ... at x = a" / "f'(a) where f(x) = ..."
    m_grad = re.search(
        r"(?:gradient|derivative)\s+(?:of\s+)?(?:f\(x\)\s*=\s*|y\s*=\s*)?([^,]+?)\s+at\s+x\s*=\s*([−-]?\d+(?:/\d+|\.\d+)?)",
        clean, re.I,
    )
    if m_grad:
        try:
            fx = _to_sympy(m_grad.group(1))
            pt = _to_sympy(m_grad.group(2))
            val = sp.simplify(sp.diff(fx, X).subs(X, pt))
            sel, mc_err = _match_mcq_option(val, opts)
            if mc_err:
                return IndependentStudentSolution(problem_id, "failed", "tangent_gradient", f"f'({pt}) for {fx}", str(val), reason=mc_err)
            proof = solve_and_verify(ObligationBundle(
                question_id=problem_id, part_id="a", context=clean, expr=fx, var=X,
                goal="tangent_gradient", params={"at": pt}, options=tuple(opts), key=sel, claimed_answer=val,
            ))
            st = "solved" if proof.status == "verified" else "failed"
            return IndependentStudentSolution(
                problem_id=problem_id, status=st, category="tangent_gradient",
                reconstructed_problem=f"f'({pt}) for f(x)={fx}",
                computed_answer=str(val), selected_option=sel,
                reason=proof.detail, obligation_id=proof.obligation_id,
            )
        except Exception as exc:
            return IndependentStudentSolution(problem_id, "abstained", "tangent_gradient", clean[:160], "", reason=str(exc))

    # 6. Multi-part defined function: "define f(x) = <expr>" (e.g., I4 range, asymptote, inverse, inverse gradient)
    m_def = re.search(r"define\s+f\(x\)\s*=\s*([^.,]+?)(?:\s*\.\s*|\s+a\.)", clean, re.I)
    if m_def and parts:
        try:
            fx = _to_sympy(m_def.group(1))
            solved_parts: list[dict[str, Any]] = []
            inv_expr = None
            sols_inv = sp.solve(sp.Eq(fx, Y), X)
            if len(sols_inv) == 1:
                inv_expr = sp.simplify(sols_inv[0].subs(Y, X))
            for pt in parts:
                plabel = str(pt.get("label", ""))
                ptxt = str(pt.get("text", "")).lower()
                if "inverse function" in ptxt and "gradient" not in ptxt and inv_expr is not None:
                    dom_rng = sp.calculus.util.function_range(fx, X, sp.S.Reals)
                    solved_parts.append({"label": plabel, "status": "solved", "answer": f"f⁻¹(x) = {inv_expr}, domain {dom_rng}"})
                elif "range of f" in ptxt and "asymptote" in ptxt:
                    rng_f = sp.calculus.util.function_range(fx, X, sp.S.Reals)
                    asym = sp.limit(fx, X, sp.oo)
                    solved_parts.append({"label": plabel, "status": "solved", "answer": f"range {rng_f}, y = {asym}"})
                elif "gradient of the inverse" in ptxt and "crosses the horizontal axis" in ptxt and inv_expr is not None:
                    # f⁻¹(x0) = 0 <=> x0 = f(0)
                    x0 = sp.simplify(fx.subs(X, 0))
                    grad0 = sp.simplify(sp.diff(inv_expr, X).subs(X, x0))
                    solved_parts.append({"label": plabel, "status": "solved", "answer": str(grad0)})
                else:
                    solved_parts.append({"label": plabel, "status": "abstained", "answer": ""})
            if any(p["status"] == "solved" for p in solved_parts):
                all_ok = all(p["status"] == "solved" for p in solved_parts)
                return IndependentStudentSolution(
                    problem_id=problem_id,
                    status="solved" if all_ok else "abstained",
                    category="function_analysis_multipart",
                    reconstructed_problem=f"f(x) = {fx}",
                    computed_answer="; ".join(f"({p['label']}) {p['answer']}" for p in solved_parts),
                    reason=f"Solved {sum(p['status'] == 'solved' for p in solved_parts)}/{len(solved_parts)} parts from student text.",
                    parts_solved=solved_parts,
                )
        except Exception as exc:
            return IndependentStudentSolution(problem_id, "abstained", "function_analysis_multipart", clean[:160], "", reason=str(exc))

    return IndependentStudentSolution(
        problem_id=problem_id, status="abstained", category="unparsed_general_math",
        reconstructed_problem=clean[:200], computed_answer="",
        reason="Student problem structure outside current symbolic reconstruction coverage.",
    )

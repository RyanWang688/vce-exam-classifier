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

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import sympy as sp

from mie.archimedes.graph_verifier import verify_graph_spec
from mie.archimedes.kernel import CanonicalDomain, ObligationBundle, solve_and_verify
from mie.archimedes.student_contract import SeparatedStudentProblem, VisualEvidenceInput

X = sp.Symbol("x", real=True)
T = sp.Symbol("t", real=True)
Y = sp.Symbol("y", real=True)

SolveStatus = Literal["solved", "abstained", "requires_visual", "failed"]


def parse_domain_qualifier(raw: str) -> tuple[CanonicalDomain | None, bool, str]:
    """Parse an explicit natural-language domain qualifier for variable `x`.

    Returns `(domain, has_qualifier, reason)`.
    - If NO explicit domain qualifier is present, returns `(CanonicalDomain("reals"), False, "")`.
    - If an explicit domain qualifier IS present and parses cleanly, returns `(domain, True, "")`.
    - If an explicit domain qualifier IS present and CANNOT be parsed, returns `(None, True, reason)`
      so callers MUST fail closed (abstain) rather than silently falling back to all reals `R`.
    """
    s = raw.replace("∈", " in ").replace("ℝ", "R").replace("−", "-").replace("–", "-")
    s = s.replace("≤", "<=").replace("≥", ">=").replace("∞", "oo")

    # 1. Explicit interval notation: `x in [a, b]`, `x in (a, b)`, `[a, b)`, `(a, b]`
    m_int = re.search(
        r"\bx\s+in\s*([\[\(])\s*([^,\]\)]+?)\s*,\s*([^\]\)]+?)\s*([\]\)])",
        s,
        re.I,
    )
    if m_int:
        left_br, lo_raw, hi_raw, right_br = m_int.groups()
        try:
            lo = _to_sympy(lo_raw)
            hi = _to_sympy(hi_raw)
            if left_br == "[" and right_br == "]":
                return CanonicalDomain("closed", lo, hi), True, ""
            if left_br == "(" and right_br == ")":
                return CanonicalDomain("open", lo, hi), True, ""
            if left_br == "(" and right_br == "]":
                return CanonicalDomain("half_open_left", lo, hi), True, ""
            if left_br == "[" and right_br == ")":
                return CanonicalDomain("half_open_right", lo, hi), True, ""
        except Exception as exc:
            return None, True, f"Failed to parse interval domain {m_int.group(0)!r}: {exc}"

    # 2. Explicit named real sets: `x in R`, `x in R+`, `x in R-`, `x in R \ {0}`
    m_rset = re.search(r"\bx\s+in\s+R(\s*[\+\-]|(?:\s*\\\s*\{[^}]+\}))?", s)
    if m_rset:
        suffix = (m_rset.group(1) or "").strip()
        if not suffix:
            return CanonicalDomain("reals"), True, ""
        if suffix == "+":
            return CanonicalDomain("open", 0, sp.oo), True, ""
        if suffix == "-":
            return CanonicalDomain("open", -sp.oo, 0), True, ""
        # Excluded finite points like R \ {0} cannot be represented as a single interval
        return None, True, f"Punctured real domain {m_rset.group(0)!r} not yet representable as single CanonicalDomain."

    # 3. Chained inequality: `a <= x <= b`, `a < x < b`, etc.
    m_chain = re.search(
        r"(-?\d+(?:/\d+|\.\d+)?|-?oo)\s*(<=|<)\s*x\s*(<=|<)\s*(-?\d+(?:/\d+|\.\d+)?|oo)",
        s,
        re.I,
    )
    if m_chain:
        lo_raw, op1, op2, hi_raw = m_chain.groups()
        try:
            lo = _to_sympy(lo_raw)
            hi = _to_sympy(hi_raw)
            if op1 == "<=" and op2 == "<=":
                kind = "closed"
            elif op1 == "<" and op2 == "<":
                kind = "open"
            elif op1 == "<" and op2 == "<=":
                kind = "half_open_left"
            else:
                kind = "half_open_right"
            return CanonicalDomain(kind, lo, hi), True, ""
        except Exception as exc:
            return None, True, f"Failed to parse chained inequality {m_chain.group(0)!r}: {exc}"

    # 4. Single-sided inequality: `x >= a`, `x > a`, `x <= b`, `x < b`
    m_ineq = re.search(r"\bx\s*(>=|<=|>|<)\s*(-?\d+(?:/\d+|\.\d+)?|-?oo)\b", s, re.I)
    if m_ineq:
        op, val_raw = m_ineq.groups()
        try:
            val = _to_sympy(val_raw)
            if op == ">=":
                return CanonicalDomain("half_open_right", val, sp.oo), True, ""
            if op == ">":
                return CanonicalDomain("open", val, sp.oo), True, ""
            if op == "<=":
                return CanonicalDomain("half_open_left", -sp.oo, val), True, ""
            return CanonicalDomain("open", -sp.oo, val), True, ""
        except Exception as exc:
            return None, True, f"Failed to parse inequality domain {m_ineq.group(0)!r}: {exc}"

    # 5. Fail-closed check: if a domain qualifier phrase is present but unparsed, DO NOT default to R!
    if re.search(r"\b(?:for|where|given)\s+x\s+(?:in|is|not|satisf|such|belongs|lies)\b|\bx\s+in\s+|\bdomain\s*:", s, re.I):
        return None, True, "Explicit domain qualifier detected but could not be parsed cleanly — refusing silent fallback to R."

    return CanonicalDomain("reals"), False, ""


def combine_domains(
    d1: CanonicalDomain, d2: CanonicalDomain
) -> tuple[CanonicalDomain | None, str]:
    """Intersect two CanonicalDomains cleanly. Returns `(None, reason)` if empty/disjoint."""
    if d1.kind == "reals":
        return d2, ""
    if d2.kind == "reals":
        return d1, ""
    s = sp.Intersection(d1.to_sympy_set(), d2.to_sympy_set())
    if s == sp.S.EmptySet:
        return None, f"Conflicting domain constraints: {d1.to_sympy_set()} ∩ {d2.to_sympy_set()} = ∅."
    if isinstance(s, sp.Interval):
        if s.left_open and s.right_open:
            kind: Literal["reals", "open", "closed", "half_open_left", "half_open_right", "finite"] = "open"
        elif not s.left_open and not s.right_open:
            kind = "closed"
        elif s.left_open and not s.right_open:
            kind = "half_open_left"
        else:
            kind = "half_open_right"
        return CanonicalDomain(kind, s.start, s.end), ""
    if isinstance(s, sp.FiniteSet):
        return CanonicalDomain("finite", elements=tuple(s)), ""
    return None, f"Domain intersection {s} cannot be represented as a single CanonicalDomain."


def hash_visual_evidence(visual_evidence: list[VisualEvidenceInput]) -> str:
    """Deterministic SHA-256 hash over all visual evidence fields for proof binding."""
    if not visual_evidence:
        return ""
    payload = [v.model_dump() for v in visual_evidence]
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return "vis_" + hashlib.sha256(raw).hexdigest()[:20]


def _check_visual_against_expr(
    fx: sp.Expr,
    visual_evidence: list[VisualEvidenceInput],
) -> tuple[bool, str]:
    """Verify any supplied `to_scale` curve trace points against reconstructed SymPy `fx`.

    Never treats `not_to_scale` diagrams as exact numerical proof.
    """
    if not visual_evidence:
        return True, ""
    notes: list[str] = []
    for v in visual_evidence:
        if not v.trace_points:
            continue
        if v.scale_status == "not_to_scale":
            notes.append(f"figure {v.figure_id}: not_to_scale (coordinates excluded from exact proof)")
            continue
        if v.scale_status == "unknown":
            notes.append(f"figure {v.figure_id}: scale_status=unknown (coordinates treated as unverified hint)")
            continue
        res = verify_graph_spec(
            expr=fx,
            var=X,
            trace_points=tuple(v.trace_points),
            claimed_y_intercept=v.claimed_y_intercept,
        )
        if res.status == "failed":
            return False, f"Visual evidence contradiction on figure {v.figure_id}: {res.detail}"
        if res.status == "verified":
            notes.append(f"figure {v.figure_id}: trace verified ({res.points_checked} pts, max_rel_err={res.max_rel_error})")
        else:
            notes.append(f"figure {v.figure_id}: {res.detail}")
    return True, "; ".join(notes)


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


def solve_separated_student_problem(
    problem: SeparatedStudentProblem,
) -> IndependentStudentSolution:
    """Official `student-problem-input/v2` solving entry point.

    Explicitly consumes all 8 separated fields without reading teacher answers,
    keys, solutions, or internal generator state:
      - exam_instructions (global precision/domain constraints; never cover boilerplate)
      - question_context
      - student_stem
      - mathematical_expressions
      - question_parts (validated for mark-sum consistency against `problem.marks`)
      - options (5-option pairwise-distinct uniqueness enforcement)
      - visual_evidence
      - marks
    """
    if not problem.student_stem or not problem.student_stem.strip():
        return IndependentStudentSolution(
            problem_id=problem.problem_id,
            status="abstained",
            category="incomplete_input",
            reconstructed_problem="",
            computed_answer="",
            reason="Missing required student_stem in student-problem-input/v2 payload.",
        )

    if problem.question_parts:
        part_sum = sum(p.marks for p in problem.question_parts)
        if part_sum != problem.marks:
            return IndependentStudentSolution(
                problem_id=problem.problem_id,
                status="failed",
                category="contradictory_marks",
                reconstructed_problem=problem.student_stem[:160],
                computed_answer="",
                reason=f"Sum of question_parts marks ({part_sum}) != declared marks ({problem.marks}).",
            )

    # Parse and intersect domain constraints from ALL THREE student-visible sources:
    # 1. exam_instructions  2. question_context  3. student_stem
    active_dom = CanonicalDomain("reals")
    for source_name, source_text in (
        ("exam_instructions", problem.exam_instructions),
        ("question_context", problem.question_context),
        ("student_stem", problem.student_stem),
    ):
        if not source_text or not source_text.strip():
            continue
        parsed_d, _has_q, d_err = parse_domain_qualifier(source_text)
        if parsed_d is None:
            return IndependentStudentSolution(
                problem_id=problem.problem_id,
                status="abstained",
                category="domain_unparsed",
                reconstructed_problem=problem.student_stem[:160],
                computed_answer="",
                reason=f"In {source_name}: {d_err}",
            )
        merged, m_err = combine_domains(active_dom, parsed_d)
        if merged is None:
            return IndependentStudentSolution(
                problem_id=problem.problem_id,
                status="failed",
                category="domain_conflict",
                reconstructed_problem=problem.student_stem[:160],
                computed_answer="",
                reason=f"In {source_name}: {m_err}",
            )
        active_dom = merged

    # Combine context + stem (exam_instructions kept out of regex matching body,
    # yet its domain constraint IS enforced above AND bound into content hash!)
    combined_parts = [p.strip() for p in (problem.question_context, problem.student_stem) if p and p.strip()]
    if problem.mathematical_expressions:
        expr_hint = " ".join(e.strip() for e in problem.mathematical_expressions if e.strip())
        if expr_hint and expr_hint not in " ".join(combined_parts):
            combined_parts.append(expr_hint)
    combined_text = " ".join(combined_parts)

    # Check if visual evidence is required by wording but missing structured trace points
    refers_to_figure = bool(
        re.search(r"\b(?:diagram|figure|graph shown|shown below|pictured)\b", combined_text, re.I)
    )
    has_missing_visual = refers_to_figure and not any(
        bool(v.trace_points) for v in problem.visual_evidence
    )

    parts_dicts = [
        {"label": p.label, "text": p.text, "marks": p.marks, "uses": list(p.uses)}
        for p in problem.question_parts
    ]

    return solve_anonymous_student_problem(
        problem_id=problem.problem_id,
        student_text=combined_text,
        options=list(problem.options),
        parts=parts_dicts,
        has_figure=has_missing_visual,
        domain_override=active_dom,
        visual_evidence=list(problem.visual_evidence),
        instructions_context=problem.exam_instructions.strip(),
    )


def solve_anonymous_student_problem(
    *,
    problem_id: str,
    student_text: str,
    options: list[str] | None = None,
    parts: list[dict[str, Any]] | None = None,
    has_figure: bool = False,
    domain_override: CanonicalDomain | None = None,
    visual_evidence: list[VisualEvidenceInput] | None = None,
    instructions_context: str = "",
) -> IndependentStudentSolution:
    """Independently reconstruct & solve a student-facing math problem (NO teacher answers!)."""
    opts = options or []
    vis_list = visual_evidence or []
    graph_hash = hash_visual_evidence(vis_list)
    clean = strip_exam_cover_boilerplate(student_text)
    bound_context = f"{instructions_context}\n{clean}".strip() if instructions_context else clean

    # 0. Explicit natural-language domain qualifier extraction (fail-closed if unparsed!)
    parsed_domain, _has_dom_qualifier, dom_err = parse_domain_qualifier(clean)
    if parsed_domain is None:
        return IndependentStudentSolution(
            problem_id=problem_id,
            status="abstained",
            category="domain_unparsed",
            reconstructed_problem=clean[:200],
            computed_answer="",
            reason=dom_err,
        )
    if domain_override is not None:
        active_domain_opt, merge_err = combine_domains(domain_override, parsed_domain)
        if active_domain_opt is None:
            return IndependentStudentSolution(
                problem_id=problem_id,
                status="failed",
                category="domain_conflict",
                reconstructed_problem=clean[:200],
                computed_answer="",
                reason=merge_err,
            )
        active_domain: CanonicalDomain = active_domain_opt
    else:
        active_domain = parsed_domain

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
                question_id=problem_id, part_id="a", context=bound_context, expr=composed, var=X,
                domain=active_domain, graph_hash=graph_hash,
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
            dom_set = active_domain.to_sympy_set()
            sset = sp.solveset(lhs - rhs, X, domain=dom_set)
            if sset == sp.S.EmptySet:
                return IndependentStudentSolution(
                    problem_id=problem_id,
                    status="failed",
                    category="solve_equation",
                    reconstructed_problem=f"Solve {lhs} = {rhs} on {dom_set}",
                    computed_answer="∅",
                    reason=f"No solution exists within declared domain {dom_set}.",
                )
            if isinstance(sset, sp.FiniteSet) and len(sset) == 1:
                val = sp.simplify(next(iter(sset)))
                sel, mc_err = _match_mcq_option(val, opts)
                if mc_err:
                    return IndependentStudentSolution(problem_id, "failed", "solve_equation", f"Solve {lhs}={rhs} on {dom_set}", str(val), reason=mc_err)
                proof = solve_and_verify(ObligationBundle(
                    question_id=problem_id, part_id="a", context=bound_context, expr=lhs - rhs, var=X,
                    domain=active_domain, graph_hash=graph_hash, goal="solve_equation", params={"rhs": 0}, options=tuple(opts), key=sel, claimed_answer=(val,),
                ))
                st = "solved" if proof.status == "verified" else "failed"
                return IndependentStudentSolution(
                    problem_id=problem_id, status=st, category="solve_equation",
                    reconstructed_problem=f"Solve {lhs} = {rhs} over {dom_set}",
                    computed_answer=str(val), selected_option=sel,
                    reason=proof.detail, obligation_id=proof.obligation_id,
                )
            return IndependentStudentSolution(
                problem_id=problem_id,
                status="abstained",
                category="solve_equation",
                reconstructed_problem=f"Solve {lhs} = {rhs} on {dom_set}",
                computed_answer=str(sset),
                reason=f"Solution set on {dom_set} is non-unique or non-finite: {sset}.",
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
            vis_ok, vis_note = _check_visual_against_expr(fx, vis_list)
            if not vis_ok:
                return IndependentStudentSolution(problem_id, "failed", "visual_contradiction", f"Area {fx} on [{lo},{hi}]", "", reason=vis_note)
            min_v = sp.calculus.util.minimum(fx, X, sp.Interval(lo, hi))
            if min_v is not None and min_v.is_real and float(min_v.evalf()) >= -1e-12:
                val = sp.simplify(sp.integrate(fx, (X, lo, hi)))
                sel, mc_err = _match_mcq_option(val, opts)
                if mc_err:
                    return IndependentStudentSolution(problem_id, "failed", "area_integral", f"Area {fx} on [{lo},{hi}]", str(val), reason=mc_err)
                area_dom = CanonicalDomain("closed", lo, hi)
                if active_domain.kind != "reals":
                    dom_set = active_domain.to_sympy_set()
                    if dom_set.contains(lo) is sp.S.false or dom_set.contains(hi) is sp.S.false:
                        return IndependentStudentSolution(
                            problem_id, "failed", "area_integral",
                            f"Area {fx} on [{lo},{hi}] vs domain {dom_set}", "OUT_OF_DOMAIN",
                            reason=f"Integration bounds [{lo}, {hi}] extend outside declared domain {dom_set}.",
                        )
                proof = solve_and_verify(ObligationBundle(
                    question_id=problem_id, part_id="a", context=bound_context, expr=fx, var=X,
                    domain=active_domain if active_domain.kind != "reals" else area_dom,
                    graph_hash=graph_hash, goal="definite_integral",
                    params={"lo": lo, "hi": hi},
                    options=tuple(opts), key=sel, claimed_answer=val,
                ))
                st = "solved" if proof.status == "verified" else "failed"
                reason = f"{proof.detail}; {vis_note}" if vis_note else proof.detail
                return IndependentStudentSolution(
                    problem_id=problem_id, status=st, category="area_integral",
                    reconstructed_problem=f"∫_[{lo},{hi}] ({fx}) dx (symbolic min >= 0 verified)",
                    computed_answer=str(val), selected_option=sel,
                    reason=reason, obligation_id=proof.obligation_id,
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
            vis_ok, vis_note = _check_visual_against_expr(fx, vis_list)
            if not vis_ok:
                return IndependentStudentSolution(problem_id, "failed", "visual_contradiction", f"f'({pt}) for {fx}", "", reason=vis_note)
            val = sp.simplify(sp.diff(fx, X).subs(X, pt))
            sel, mc_err = _match_mcq_option(val, opts)
            if mc_err:
                return IndependentStudentSolution(problem_id, "failed", "tangent_gradient", f"f'({pt}) for {fx}", str(val), reason=mc_err)
            proof = solve_and_verify(ObligationBundle(
                question_id=problem_id, part_id="a", context=bound_context, expr=fx, var=X,
                domain=active_domain, graph_hash=graph_hash,
                goal="tangent_gradient", params={"at": pt}, options=tuple(opts), key=sel, claimed_answer=val,
            ))
            st = "solved" if proof.status == "verified" else "failed"
            reason = f"{proof.detail}; {vis_note}" if vis_note else proof.detail
            return IndependentStudentSolution(
                problem_id=problem_id, status=st, category="tangent_gradient",
                reconstructed_problem=f"f'({pt}) for f(x)={fx} over {active_domain.to_sympy_set()}",
                computed_answer="" if st == "failed" and proof.computed == "OUT_OF_DOMAIN" else str(val),
                selected_option=sel if st == "solved" else None,
                reason=reason, obligation_id=proof.obligation_id,
            )
        except Exception as exc:
            return IndependentStudentSolution(problem_id, "abstained", "tangent_gradient", clean[:160], "", reason=str(exc))

    # 6. Multi-part defined function: "define f(x) = <expr>" (e.g., I4 range, asymptote, inverse, inverse gradient)
    m_def = re.search(r"define\s+f\(x\)\s*=\s*([^.,]+?)(?:\s*\.\s*|\s+a\.)", clean, re.I)
    if m_def and parts:
        try:
            fx = _to_sympy(m_def.group(1))
            vis_ok, vis_note = _check_visual_against_expr(fx, vis_list)
            if not vis_ok:
                return IndependentStudentSolution(problem_id, "failed", "visual_contradiction", f"f(x) = {fx}", "", reason=vis_note)
            dom_set = active_domain.to_sympy_set()
            solved_parts: list[dict[str, Any]] = []
            inv_expr = None
            sols_inv = sp.solve(sp.Eq(fx, Y), X)
            if len(sols_inv) == 1:
                inv_expr = sp.simplify(sols_inv[0].subs(Y, X))
            for pt in parts:
                plabel = str(pt.get("label", ""))
                ptxt = str(pt.get("text", "")).lower()
                # D2: a domain qualifier stated inside a part restricts that part (and only that part);
                # it is intersected with the inherited question domain and fails closed like the stem.
                part_dom, _has_pq, part_err = parse_domain_qualifier(str(pt.get("text", "")))
                if part_dom is None:
                    solved_parts.append({"label": plabel, "status": "abstained", "answer": "", "category": "domain_unparsed",
                                         "reason": part_err})
                    continue
                merged_dom, merge_err = combine_domains(active_domain, part_dom)
                if merged_dom is None:
                    solved_parts.append({"label": plabel, "status": "failed", "answer": "", "category": "domain_conflict",
                                         "reason": merge_err})
                    continue
                dom_set = merged_dom.to_sympy_set()
                if "inverse function" in ptxt and "gradient" not in ptxt and inv_expr is not None:
                    dom_rng = sp.calculus.util.function_range(fx, X, dom_set)
                    solved_parts.append({"label": plabel, "status": "solved", "answer": f"f⁻¹(x) = {inv_expr}, domain {dom_rng}"})
                elif "range of f" in ptxt and "asymptote" in ptxt:
                    rng_f = sp.calculus.util.function_range(fx, X, dom_set)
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

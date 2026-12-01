"""Unified parser & normalizer lowering LaTeX/text into CanonicalMathIR with 17 math object kinds."""

from __future__ import annotations

import re
from typing import Any

import sympy as sp
from sympy.core.function import AppliedUndef
from sympy.core.relational import Relational

from mie.data.schemas import CanonicalQuestion
from mie.math_engine.latex_parser import (
    UnsafeMathInputError,
    _unwrap_tex_wrappers,
    extract_latex_blocks,
    parse_math_expression,
)
from mie.math_semantic.diagnostics import classify_input_corruption_or_artifact
from mie.math_semantic.ir import (
    AssumptionOrigin,
    CanonicalMathIR,
    MathASTNode,
    MathObjectKind,
    MathValueType,
    ParseDiagnosticCategory,
    VariableBinding,
    compute_structural_hash,
)


def sympy_to_math_ast(obj: Any, *, depth: int = 0) -> MathASTNode:
    """Convert any SymPy expression, relational, set, matrix, or tuple into a typed MathASTNode tree."""
    if depth > 24:
        return MathASTNode(op="Truncated", value=str(obj)[:64])
    if isinstance(obj, sp.MatrixBase):
        rows = [
            MathASTNode(op="Row", args=[sympy_to_math_ast(obj[r, c], depth=depth + 1) for c in range(obj.cols)])
            for r in range(obj.rows)
        ]
        return MathASTNode(op="Matrix", value=f"{obj.rows}x{obj.cols}", args=rows)
    if isinstance(obj, tuple):
        return MathASTNode(op="Tuple", args=[sympy_to_math_ast(it, depth=depth + 1) for it in obj])
    if isinstance(obj, sp.Piecewise):
        branches = [
            MathASTNode(
                op="Branch",
                args=[
                    sympy_to_math_ast(expr, depth=depth + 1),
                    MathASTNode(op="Otherwise") if cond is True else sympy_to_math_ast(cond, depth=depth + 1),
                ],
            )
            for expr, cond in obj.args
        ]
        return MathASTNode(op="Piecewise", args=branches)
    if isinstance(obj, sp.Interval):
        return MathASTNode(
            op="Interval",
            value=f"{'(' if obj.left_open else '['},{')' if obj.right_open else ']'}",
            args=[sympy_to_math_ast(obj.start, depth=depth + 1), sympy_to_math_ast(obj.end, depth=depth + 1)],
        )
    if isinstance(obj, sp.FiniteSet):
        return MathASTNode(op="FiniteSet", args=[sympy_to_math_ast(x, depth=depth + 1) for x in obj.args])
    if isinstance(obj, (sp.Union, sp.Complement, sp.Intersection)):
        return MathASTNode(op=type(obj).__name__, args=[sympy_to_math_ast(x, depth=depth + 1) for x in obj.args])
    if isinstance(obj, sp.Integer):
        if int(obj) < 0:
            return MathASTNode(op="Neg", args=[MathASTNode(op="Num", value=str(-int(obj)))])
        return MathASTNode(op="Num", value=str(int(obj)))
    if isinstance(obj, sp.Rational):
        if obj < 0:
            return MathASTNode(op="Neg", args=[MathASTNode(op="Rat", value=f"{-obj.p}/{obj.q}")])
        return MathASTNode(op="Rat", value=f"{obj.p}/{obj.q}")
    if isinstance(obj, sp.Float):
        v = float(obj)
        if v < 0:
            return MathASTNode(op="Neg", args=[MathASTNode(op="Num", value=f"{-v:g}")])
        return MathASTNode(op="Num", value=f"{v:g}")
    if obj is sp.E:
        return MathASTNode(op="Const", value="E")
    if obj is sp.pi:
        return MathASTNode(op="Const", value="pi")
    if obj is sp.I:
        return MathASTNode(op="Const", value="I")
    if obj is sp.oo:
        return MathASTNode(op="Const", value="oo")
    if obj is sp.S.NegativeInfinity:
        return MathASTNode(op="Neg", args=[MathASTNode(op="Const", value="oo")])
    if obj is sp.S.Reals:
        return MathASTNode(op="Const", value="Reals")
    if obj is sp.S.Integers:
        return MathASTNode(op="Const", value="Integers")
    if obj is sp.S.Naturals:
        return MathASTNode(op="Const", value="Naturals")
    if obj is sp.S.Complexes:
        return MathASTNode(op="Const", value="Complexes")
    if isinstance(obj, sp.ConditionSet):
        return MathASTNode(
            op="SetBuilder",
            args=[
                sympy_to_math_ast(obj.sym, depth=depth + 1),
                sympy_to_math_ast(obj.condition, depth=depth + 1),
                sympy_to_math_ast(obj.base_set, depth=depth + 1),
            ],
        )
    if isinstance(obj, sp.Contains):
        return MathASTNode(
            op="SetIn",
            args=[sympy_to_math_ast(obj.args[0], depth=depth + 1), sympy_to_math_ast(obj.args[1], depth=depth + 1)],
        )
    if isinstance(obj, sp.Symbol):
        return MathASTNode(op="Sym", value=obj.name)
    if isinstance(obj, AppliedUndef):
        fname = obj.func.__name__
        return MathASTNode(op="App", value=fname, args=[sympy_to_math_ast(a, depth=depth + 1) for a in obj.args])
    if isinstance(obj, sp.Mul):
        # Preserve leading negative sign explicitly so exp(-x) vs exp(2x) never collapse
        coeff, rest = obj.as_coeff_Mul()
        if coeff == -1:
            return MathASTNode(op="Neg", args=[sympy_to_math_ast(rest, depth=depth + 1)])
        if getattr(coeff, "is_number", False) and coeff.is_real and coeff < 0:
            return MathASTNode(op="Neg", args=[sympy_to_math_ast(-obj, depth=depth + 1)])
        args = [sympy_to_math_ast(a, depth=depth + 1) for a in obj.args]
        return MathASTNode(op="Mul", args=args)
    if isinstance(obj, sp.Basic) and obj.args:
        op_name = type(obj).__name__
        if isinstance(obj, sp.Derivative):
            op_name = "Diff"
        elif isinstance(obj, sp.Integral):
            op_name = "Int"
        elif isinstance(obj, sp.Limit):
            op_name = "Lim"
        elif isinstance(obj, sp.Sum):
            op_name = "Sum"
        elif isinstance(obj, sp.And):
            op_name = "ChainedAnd"
        elif isinstance(obj, sp.Or):
            op_name = "LogicOr"
        elif isinstance(obj, sp.conjugate):
            op_name = "Conjugate"
        elif isinstance(obj, sp.arg):
            op_name = "arg"
        elif isinstance(obj, sp.re):
            op_name = "re"
        elif isinstance(obj, sp.im):
            op_name = "im"
        return MathASTNode(op=op_name, args=[sympy_to_math_ast(a, depth=depth + 1) for a in obj.args])
    return MathASTNode(op="Atom", value=str(obj))


def _infer_kind(raw: str, obj: Any) -> MathObjectKind:
    low = raw.lower()
    if any(k in low for k in ("prove that", "show that", "verify that", "by induction", "hence show")):
        return MathObjectKind.PROOF_OBLIGATION
    if re.search(r"\\sim\s*\\(?:mathrm|text)?\{?(?:bi|binomial|n|normal)\}?|\\pr\(|\\mathrm\{e\}\(|\\mathrm\{var\}\(|\\mu\s*=|\\sigma\s*=", low):
        return MathObjectKind.PROBABILITY_STAT_OBJ
    if re.search(r"[uv]_\{\s*n\s*\+\s*1\s*\}|recurrence", low):
        return MathObjectKind.SEQUENCE_RECURRENCE
    if re.search(r"x\s*\(t\).*y\s*\(t\)|\\circ", low):
        return MathObjectKind.PARAMETRIC_GEOMETRIC_OBJ
    if obj is None:
        return MathObjectKind.ALGEBRAIC_EXPR
    if isinstance(obj, sp.And):
        return MathObjectKind.CHAINED_COMPARISON
    if isinstance(obj, sp.Piecewise):
        return MathObjectKind.PIECEWISE_FUNCTION
    if isinstance(obj, sp.MatrixBase) or r"\vec" in low or r"\mathbf{i}" in low:
        return MathObjectKind.MATRIX_VECTOR_OBJ
    if isinstance(obj, sp.Basic):
        if obj.has(sp.Derivative) and isinstance(obj, Relational):
            return MathObjectKind.DIFFERENTIAL_EQUATION
        if obj.has(sp.Derivative, sp.Integral, sp.Limit):
            return MathObjectKind.CALCULUS_OBJ
        if obj.has(sp.I, sp.conjugate, sp.arg, sp.re, sp.im) or r"\mathbb{c}" in low or r"\overline" in low or "cis" in low:
            return MathObjectKind.COMPLEX_EXPR
        if isinstance(obj, sp.Eq) and any(isinstance(a, AppliedUndef) for a in (obj.lhs, obj.rhs)):
            return MathObjectKind.FUNCTION_SIGNATURE_AND_RULE
        if isinstance(obj, (sp.Lt, sp.Le, sp.Gt, sp.Ge)):
            return MathObjectKind.INEQUALITY
        if isinstance(obj, Relational):
            return MathObjectKind.EQUATION_OR_SYSTEM
        if obj.has(sp.sin, sp.cos, sp.tan, sp.asin, sp.acos, sp.atan, sp.sec, sp.csc, sp.cot):
            return MathObjectKind.TRIG_EXPR
        if obj.has(sp.exp, sp.log) or "e^" in low:
            return MathObjectKind.EXP_LOG_EXPR
    if isinstance(obj, tuple) and all(isinstance(x, Relational) for x in obj):
        return MathObjectKind.EQUATION_OR_SYSTEM
    if isinstance(obj, tuple):
        return MathObjectKind.PARAMETRIC_GEOMETRIC_OBJ
    return MathObjectKind.ALGEBRAIC_EXPR


def _infer_value_type(kind: MathObjectKind, obj: Any, is_continuation: bool = False) -> MathValueType:
    if is_continuation:
        return MathValueType.DERIVATION_CONTINUATION
    if isinstance(obj, sp.MatrixBase):
        return MathValueType.VECTOR if (obj.rows == 1 or obj.cols == 1) else MathValueType.MATRIX
    if isinstance(obj, sp.Interval):
        return MathValueType.INTERVAL
    if isinstance(obj, (sp.Set, sp.ConditionSet)):
        return MathValueType.SET
    if isinstance(obj, sp.Contains):
        return MathValueType.LOGICAL_PROPOSITION
    if isinstance(obj, (sp.Lt, sp.Le, sp.Gt, sp.Ge, sp.And, sp.Or)):
        return MathValueType.INEQUALITY
    if kind == MathObjectKind.COMPLEX_EXPR:
        return MathValueType.COMPLEX_SCALAR
    if kind == MathObjectKind.FUNCTION_SIGNATURE_AND_RULE:
        return MathValueType.FUNCTION_RULE
    if isinstance(obj, sp.Eq):
        return MathValueType.EQUATION
    if isinstance(obj, tuple):
        return MathValueType.TUPLE_COORDS
    if kind == MathObjectKind.PROBABILITY_STAT_OBJ:
        return MathValueType.PROBABILITY_EXPR
    return MathValueType.SCALAR


def _extract_domain_and_units(raw: str) -> tuple[str, str, str]:
    """Extract VCE function mapping signature (`f: D -> C, rule`), trailing domain/quad constraints, and units."""
    s = raw.strip()
    for dl, dr in [(r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")]:
        if s.startswith(dl) and s.endswith(dr):
            s = s[len(dl) : len(s) - len(dr)].strip()
            break
    s = _unwrap_tex_wrappers(s)
    s = re.sub(r"^(?:\\displaystyle|\\textstyle|\\scriptstyle)\s*", "", s).strip()

    units = ""
    if re.search(r"\^\{\s*\\circ\s*\}\s*(?:\\mathrm\{)?C\}?", s):
        units = "degC"
    elif re.search(r"\^\{\s*\\circ\s*\}", s):
        units = "deg"

    domain_str = ""
    # Match function mapping e.g. `f: [0, \infty) \to R, f(x) = ...` or `g: (0, \infty) \to R^+ ; g(x)=...`
    sig_m = re.match(
        r"^([A-Za-z](?:_[A-Za-z0-9]+)?)\s*:\s*(.+?)\s*(?:\\to|\\rightarrow|->)\s*(?:\\mathbb\{[RCZNQ]\}|[RCZNQ])(?:\s*\^\{?[+\-]?\}?)?\s*[,;]\s*(.+)$",
        s,
    )
    if sig_m:
        domain_str = sig_m.group(2).strip()
        s = sig_m.group(3).strip()
    # Extract inline `\quad domain` or trailing glued inequality `... 0\le x\le 2\pi` after an equation (leave comma clauses intact)
    q_dom = re.match(
        r"^(.+?=[^\\]+?[^,\s])\s*(?:\\quad|\\qquad|\s+(?=(?:[-+\d\\]|\\?[A-Za-z]\s*(?:<=|>=|\\le|\\ge|\\in\b|<|>))))\s*([-+0-9A-Za-z\\{}\(\)\[\]\s]*(?:<=|>=|\\le|\\ge|\\in\b|<|>).*)$",
        s,
    )
    if q_dom and "=" in q_dom.group(1) and not re.search(r"\\begin\{|\\to\b", s):
        g1 = q_dom.group(1).strip()
        d_tail = q_dom.group(2).strip()
        if "," not in g1 and "," not in d_tail and re.search(r"<=|>=|\\le|\\ge|\\in\b|<|>", d_tail):
            s = g1
            domain_str = f"{domain_str}; {d_tail}".strip("; ") if domain_str else d_tail
    return s, domain_str, units


def _try_structured_sig_or_mapping(cleaned: str, raw: str, provenance: str, domain_str: str, units: str) -> CanonicalMathIR | None:
    """Parse standalone function signatures (`f: D -> C`) and coordinate/rule mappings (`(x,y) -> (x',y')`, `a \\mapsto b`)."""
    if r"\mapsto" in cleaned:
        lhs_m, rhs_m = cleaned.split(r"\mapsto", 1)
        p_l = parse_math_expression(lhs_m.strip(), real_vars=False)
        p_r = parse_math_expression(rhs_m.strip(), real_vars=False)
        if p_l.parse_ok and p_r.parse_ok and p_l.sympy_obj is not None and p_r.sympy_obj is not None:
            ast_node = MathASTNode(
                op="MappingTransform",
                args=[sympy_to_math_ast(p_l.sympy_obj), sympy_to_math_ast(p_r.sympy_obj)],
            )
            return CanonicalMathIR(
                raw_input=raw,
                cleaned_latex=cleaned,
                kind=MathObjectKind.FUNCTION_SIGNATURE_AND_RULE,
                value_type=MathValueType.MAPPING_TRANSFORM,
                ast_root=ast_node,
                canonical_sexpr=ast_node.to_sexpr(),
                structural_hash=compute_structural_hash(ast_node),
                operator_signature=["MappingTransform"],
                variables=sorted(set(p_l.variables + p_r.variables)),
                assumptions=["unconstrained"],
                assumption_origin=AssumptionOrigin.UNKNOWN,
                domain_str=domain_str,
                units=units,
                provenance=provenance,
                parse_confidence=0.95,
                diagnostic=ParseDiagnosticCategory.VALID_PARSED,
                parse_ok=True,
                sympy_obj_repr=ast_node.to_sexpr(),
            )
    sig_only = re.match(
        r"^([A-Za-z](?:_[A-Za-z0-9]+)?)\s*:\s*(.+?)\s*(?:\\to|\\rightarrow|->)\s*(.+)$",
        cleaned,
    )
    if sig_only and "=" not in cleaned and "," not in sig_only.group(3):
        fn_name, dom_s, codom_s = sig_only.groups()
        ast_node = MathASTNode(
            op="FunctionSignature",
            value=fn_name.strip(),
            args=[MathASTNode(op="Atom", value=dom_s.strip()), MathASTNode(op="Atom", value=codom_s.strip())],
        )
        return CanonicalMathIR(
            raw_input=raw,
            cleaned_latex=cleaned,
            kind=MathObjectKind.FUNCTION_SIGNATURE_AND_RULE,
            value_type=MathValueType.FUNCTION_SIGNATURE,
            ast_root=ast_node,
            canonical_sexpr=ast_node.to_sexpr(),
            structural_hash=compute_structural_hash(ast_node),
            operator_signature=["FunctionSignature"],
            defined_symbols=[fn_name.strip()],
            assumptions=["real"] if "R" in codom_s else ["complex" if "C" in codom_s else "unconstrained"],
            assumption_origin=AssumptionOrigin.EXPLICIT,
            domain_str=dom_s.strip(),
            units=units,
            provenance=provenance,
            parse_confidence=0.96,
            diagnostic=ParseDiagnosticCategory.VALID_PARSED,
            parse_ok=True,
            sympy_obj_repr=f"{fn_name}: {dom_s} -> {codom_s}",
        )
    if r"\to" in cleaned or r"\rightarrow" in cleaned:
        parts_to = re.split(r"\\to|\\rightarrow", cleaned, maxsplit=1)
        if len(parts_to) == 2 and not re.search(r"\\lim\b", cleaned):
            p_l = parse_math_expression(parts_to[0].strip(), real_vars=False)
            p_r = parse_math_expression(parts_to[1].strip(), real_vars=False)
            if p_l.parse_ok and p_r.parse_ok and p_l.sympy_obj is not None and p_r.sympy_obj is not None:
                ast_node = MathASTNode(
                    op="MappingTransform",
                    args=[sympy_to_math_ast(p_l.sympy_obj), sympy_to_math_ast(p_r.sympy_obj)],
                )
                return CanonicalMathIR(
                    raw_input=raw,
                    cleaned_latex=cleaned,
                    kind=MathObjectKind.PARAMETRIC_GEOMETRIC_OBJ,
                    value_type=MathValueType.MAPPING_TRANSFORM,
                    ast_root=ast_node,
                    canonical_sexpr=ast_node.to_sexpr(),
                    structural_hash=compute_structural_hash(ast_node),
                    operator_signature=["MappingTransform"],
                    variables=sorted(set(p_l.variables + p_r.variables)),
                    assumptions=["unconstrained"],
                    assumption_origin=AssumptionOrigin.UNKNOWN,
                    domain_str=domain_str,
                    units=units,
                    provenance=provenance,
                    parse_confidence=0.94,
                    diagnostic=ParseDiagnosticCategory.VALID_PARSED,
                    parse_ok=True,
                    sympy_obj_repr=ast_node.to_sexpr(),
                )
    return None


def _try_structured_prob_or_proof(cleaned: str, raw: str, provenance: str, domain_str: str, units: str) -> CanonicalMathIR | None:
    """Handle domain-specific VCE probability distributions/events & proof goals cleanly as semantic IR."""
    # Binomial or Normal distribution assignment: X \sim Bi(n, p) or N(\mu, \sigma^2)
    m_dist = re.search(
        r"([A-Za-z])\s*(?:\\sim|~)\s*(?:\\mathrm\{)?(Bi|Bin|Binomial|N|Normal)\}?\s*\(([^,]+),\s*([^)]+)\)",
        cleaned,
    )
    if m_dist:
        var_name, dist_name, p1_s, p2_s = m_dist.groups()
        p1 = parse_math_expression(p1_s)
        p2 = parse_math_expression(p2_s)
        if p1.parse_ok and p2.parse_ok:
            ast_node = MathASTNode(
                op="Distribution",
                value=dist_name,
                args=[MathASTNode(op="Sym", value=var_name), sympy_to_math_ast(p1.sympy_obj), sympy_to_math_ast(p2.sympy_obj)],
            )
            return CanonicalMathIR(
                raw_input=raw,
                cleaned_latex=cleaned,
                kind=MathObjectKind.PROBABILITY_STAT_OBJ,
                ast_root=ast_node,
                canonical_sexpr=ast_node.to_sexpr(),
                structural_hash=compute_structural_hash(ast_node),
                operator_signature=["Distribution", dist_name],
                variables=[var_name],
                defined_symbols=[var_name],
                domain_str=domain_str,
                units=units,
                provenance=provenance,
                parse_confidence=0.98,
                diagnostic=ParseDiagnosticCategory.VALID_PARSED,
                parse_ok=True,
                sympy_obj_repr=f"Dist({var_name}~{dist_name}({p1.sympy_obj},{p2.sympy_obj}))",
            )

    # Probability expressions / equations (including compound \Pr(P \cap Q') + \Pr(...) = 2/5)
    m_pr = re.search(r"\\?(?:Pr|P)\s*\(\s*(.+?)\s*\)\s*(?:=\s*([^,]+))?$", cleaned)
    if m_pr and cleaned.count("Pr(") + cleaned.count("P(") == 1 and re.match(r"^(?:\\?(?:Pr|P))\s*\(", cleaned):
        inside = m_pr.group(1).strip()
        rhs_eq = m_pr.group(2).strip() if m_pr.group(2) else None
        cond_split = re.split(r"\\mid|\|", inside, maxsplit=1)
        if len(cond_split) == 2:
            ev = parse_math_expression(cond_split[0].strip(), real_vars=False)
            giv = parse_math_expression(cond_split[1].strip(), real_vars=False)
            pr_node = MathASTNode(
                op="ProbGiven",
                args=[
                    sympy_to_math_ast(ev.sympy_obj) if ev.parse_ok else MathASTNode(op="Event", value=cond_split[0].strip()),
                    sympy_to_math_ast(giv.sympy_obj) if giv.parse_ok else MathASTNode(op="Event", value=cond_split[1].strip()),
                ],
            )
        else:
            ev = parse_math_expression(inside, real_vars=False)
            pr_node = MathASTNode(
                op="Prob",
                args=[sympy_to_math_ast(ev.sympy_obj) if ev.parse_ok else MathASTNode(op="Event", value=inside)],
            )
        ast_node = pr_node
        if rhs_eq:
            rp = parse_math_expression(rhs_eq, real_vars=False)
            r_node = sympy_to_math_ast(rp.sympy_obj) if rp.parse_ok else MathASTNode(op="Atom", value=rhs_eq)
            ast_node = MathASTNode(op="Eq", args=[pr_node, r_node])
        return CanonicalMathIR(
            raw_input=raw,
            cleaned_latex=cleaned,
            kind=MathObjectKind.PROBABILITY_STAT_OBJ,
            value_type=MathValueType.PROBABILITY_EXPR,
            ast_root=ast_node,
            canonical_sexpr=ast_node.to_sexpr(),
            structural_hash=compute_structural_hash(ast_node),
            operator_signature=["Prob", pr_node.op],
            variables=ev.variables if ev.parse_ok else ["X"],
            assumptions=["real"],
            assumption_origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
            domain_str=domain_str,
            units=units,
            provenance=provenance,
            parse_confidence=0.95,
            diagnostic=ParseDiagnosticCategory.VALID_PARSED,
            parse_ok=True,
            sympy_obj_repr=ast_node.to_sexpr(),
        )
    if re.search(r"\bPr\s*\(", cleaned):
        pr_terms = re.findall(r"\bPr\s*\([^()]+\)", cleaned)
        if pr_terms:
            args_ast = [MathASTNode(op="Prob", args=[MathASTNode(op="Event", value=t)]) for t in pr_terms]
            ast_node = MathASTNode(op="ProbExpr", args=args_ast)
            return CanonicalMathIR(
                raw_input=raw,
                cleaned_latex=cleaned,
                kind=MathObjectKind.PROBABILITY_STAT_OBJ,
                value_type=MathValueType.PROBABILITY_EXPR,
                ast_root=ast_node,
                canonical_sexpr=ast_node.to_sexpr(),
                structural_hash=compute_structural_hash(ast_node),
                operator_signature=["Prob", "ProbExpr"],
                variables=["X"],
                assumptions=["real"],
                assumption_origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                domain_str=domain_str,
                units=units,
                provenance=provenance,
                parse_confidence=0.90,
                diagnostic=ParseDiagnosticCategory.VALID_PARSED,
                parse_ok=True,
                sympy_obj_repr=ast_node.to_sexpr(),
            )
    return None


def _split_top_level_comma_clauses(s: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(s):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(s[start:idx].strip())
            start = idx + 1
    tail = s[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _try_structured_hyp_or_table(cleaned: str, raw: str, provenance: str, domain_str: str, units: str) -> CanonicalMathIR | None:
    """Parse VCE statistical hypothesis pairs (H_0/H_1) and discrete Pr(X=x) tables cleanly."""
    m_hyp = re.search(
        r"H\s*_?\s*\{?\s*0\s*\}?\s*:\s*(.+?)\s*(?:\\quad|,|;|\s)\s*H\s*_?\s*\{?\s*1\s*\}?\s*:\s*(.+)$",
        cleaned,
    )
    if m_hyp:
        h0_s, h1_s = m_hyp.groups()
        p0 = parse_math_expression(h0_s.strip())
        p1 = parse_math_expression(h1_s.strip())
        if p0.parse_ok and p1.parse_ok and p0.sympy_obj is not None and p1.sympy_obj is not None:
            ast_node = MathASTNode(
                op="HypothesisPair",
                args=[sympy_to_math_ast(p0.sympy_obj), sympy_to_math_ast(p1.sympy_obj)],
            )
            return CanonicalMathIR(
                raw_input=raw,
                cleaned_latex=cleaned,
                kind=MathObjectKind.PROBABILITY_STAT_OBJ,
                ast_root=ast_node,
                canonical_sexpr=ast_node.to_sexpr(),
                structural_hash=compute_structural_hash(ast_node),
                operator_signature=["HypothesisPair"],
                variables=sorted(set(p0.variables + p1.variables)),
                domain_str=domain_str,
                units=units,
                provenance=provenance,
                parse_confidence=0.94,
                diagnostic=ParseDiagnosticCategory.VALID_PARSED,
                parse_ok=True,
                sympy_obj_repr=ast_node.to_sexpr(),
            )
    if r"\begin{array}" in cleaned and re.search(r"\\Pr\s*\(|\\mathrm\{Pr\}|\bP\s*\(", cleaned):
        rows = [r.strip() for r in cleaned.split(r"\\") if "&" in r]
        if rows:
            ast_node = MathASTNode(op="ProbTable", value=f"{len(rows)}rows", args=[MathASTNode(op="Atom", value=f"rows:{len(rows)}")])
            return CanonicalMathIR(
                raw_input=raw,
                cleaned_latex=cleaned,
                kind=MathObjectKind.PROBABILITY_STAT_OBJ,
                ast_root=ast_node,
                canonical_sexpr=ast_node.to_sexpr(),
                structural_hash=compute_structural_hash(ast_node),
                operator_signature=["ProbTable"],
                variables=["X"],
                domain_str=domain_str,
                units=units,
                provenance=provenance,
                parse_confidence=0.88,
                diagnostic=ParseDiagnosticCategory.VALID_PARSED,
                parse_ok=True,
                sympy_obj_repr=f"ProbTable({len(rows)})",
            )
    return None


def _collect_bindings_and_assumptions(
    raw: str,
    domain_str: str,
    constraint_nodes: list[MathASTNode],
    sympy_obj: Any,
    ast_root: MathASTNode,
    pm_vars: list[str],
    explicit_real_hint: bool | None,
) -> tuple[list[str], AssumptionOrigin, list[str], list[VariableBinding]]:
    """Compute honest variable bindings and evidenced assumptions (never ungrounded real=True)."""
    bound_roles: dict[str, str] = {}
    if isinstance(sympy_obj, sp.Basic):
        for int_node in sympy_obj.atoms(sp.Integral):
            for lim in int_node.limits:
                if lim and isinstance(lim[0], sp.Symbol):
                    bound_roles[lim[0].name] = "bound_integral"
        for sum_node in sympy_obj.atoms(sp.Sum):
            for lim in sum_node.limits:
                if lim and isinstance(lim[0], sp.Symbol):
                    bound_roles[lim[0].name] = "bound_sum"
        for lim_node in sympy_obj.atoms(sp.Limit):
            if len(lim_node.args) >= 2 and isinstance(lim_node.args[1], sp.Symbol):
                bound_roles[lim_node.args[1].name] = "bound_limit"
        for cs_node in sympy_obj.atoms(sp.ConditionSet):
            if isinstance(cs_node.sym, sp.Symbol):
                bound_roles[cs_node.sym.name] = "bound_set_builder"

    sexpr = ast_root.to_sexpr()
    has_complex = (
        r"\mathbb{c}" in domain_str.lower()
        or r"\mathbb{c}" in raw.lower()
        or r"\overline" in raw
        or "Conjugate" in sexpr
        or "(Const:I)" in sexpr
    )
    has_explicit_real = (
        bool(domain_str)
        or bool(constraint_nodes)
        or "SetIn" in sexpr
        or "Interval" in sexpr
        or bool(re.search(r"\\to\s*(?:\\mathbb\{)?R", raw))
    )
    has_order_rel = any(op in sexpr for op in ("(Lt ", "(Le ", "(Gt ", "(Ge ", "(Piecewise ", "(ConditionSet "))
    if has_complex:
        assumptions = ["complex"]
        origin = AssumptionOrigin.EXPLICIT if (r"\mathbb{c}" in raw.lower() or r"\overline" in raw) else AssumptionOrigin.INFERRED_FROM_OPERATOR
    elif explicit_real_hint is True and (has_explicit_real or has_order_rel):
        assumptions = ["real"]
        origin = AssumptionOrigin.EXPLICIT if has_explicit_real else AssumptionOrigin.INFERRED_FROM_OPERATOR
    elif has_explicit_real:
        assumptions = ["integer"] if (r"\mathbb{Z}" in domain_str or "Integers" in sexpr) else ["real"]
        origin = AssumptionOrigin.EXPLICIT
    elif has_order_rel:
        assumptions = ["real"]
        origin = AssumptionOrigin.INFERRED_FROM_OPERATOR
    elif explicit_real_hint is True:
        assumptions = ["real"]
        origin = AssumptionOrigin.UNKNOWN
    else:
        assumptions = ["unconstrained"]
        origin = AssumptionOrigin.UNKNOWN

    default_vtype = (
        MathValueType.COMPLEX_SCALAR
        if "complex" in assumptions
        else (MathValueType.INTEGER_SCALAR if "integer" in assumptions else (MathValueType.REAL_SCALAR if "real" in assumptions else MathValueType.SCALAR))
    )
    bindings = [
        VariableBinding(
            name=v,
            role=bound_roles.get(v, "free"),
            value_type=default_vtype,
            domain_constraint=domain_str,
            assumption_origin=origin,
        )
        for v in pm_vars
    ]
    return assumptions, origin, sorted(bound_roles), bindings


def parse_to_canonical_ir(
    raw: str,
    *,
    provenance: str = "unknown",
    source_format: str = "latex",
    real_vars: bool | None = None,
) -> CanonicalMathIR:
    """Convert raw mathematical input into typed CanonicalMathIR with root-cause diagnostics on failure."""
    pre_diag = classify_input_corruption_or_artifact(raw)
    cleaned_body, domain_str, units = _extract_domain_and_units(raw)

    if pre_diag is not None:
        cat, detail = pre_diag
        return CanonicalMathIR(
            raw_input=raw,
            source_format=source_format,
            cleaned_latex=cleaned_body,
            provenance=provenance,
            domain_str=domain_str,
            units=units,
            parse_confidence=0.0,
            diagnostic=cat,
            diagnostic_detail=detail,
            parse_ok=False,
        )

    try:
        hyp_ir = _try_structured_hyp_or_table(cleaned_body, raw, provenance, domain_str, units)
        if hyp_ir is not None:
            return hyp_ir

        has_complex_cue = bool(
            r"\overline" in raw
            or r"\mathbb{C}" in raw
            or r"\mathbb{c}" in raw.lower()
            or re.search(r"\\arg\b|\\?cis\b|\\?Re\(|\\?Im\(", raw)
        )
        has_order_or_real = bool(
            domain_str
            or re.search(r"<=|>=|\\le|\\ge|\\begin\{cases\}|<|>", raw)
            or (real_vars is True)
        )
        eff_real = False if (real_vars is False or has_complex_cue or not has_order_or_real) else True

        # Extract trailing side-constraints (`expr, z \in \mathbb{C}` / `expr, x > 0` / `expr, k \in J`)
        constraint_nodes: list[MathASTNode] = []
        parse_target = cleaned_body
        clauses = _split_top_level_comma_clauses(cleaned_body)
        is_cond_re = re.compile(r"\\in\b|<=|>=|!=|\\le|\\ge|\\ne|\\neq|<|>")
        if len(clauses) >= 2 and all(is_cond_re.search(c) for c in clauses[1:]):
            cand_constraints: list[MathASTNode] = []
            all_c_ok = True
            c_strs: list[str] = []
            for cond_clause in clauses[1:]:
                p_cond = parse_math_expression(cond_clause, real_vars=eff_real)
                if p_cond.parse_ok and p_cond.sympy_obj is not None:
                    cand_constraints.append(sympy_to_math_ast(p_cond.sympy_obj))
                    c_strs.append(cond_clause)
                else:
                    all_c_ok = False
                    break
            if all_c_ok and cand_constraints:
                parse_target = clauses[0]
                constraint_nodes = cand_constraints
                joined_c = ", ".join(c_strs)
                domain_str = f"{domain_str}; {joined_c}".strip("; ") if domain_str else joined_c

        # Handle multi-line derivation steps starting with `= rhs`
        is_continuation = False
        if parse_target.startswith("="):
            rhs_only = parse_target[1:].strip()
            if rhs_only and not rhs_only.startswith("="):
                is_continuation = True
                parse_target = rhs_only

        # Normalize \approx to = while flagging numeric precision as approximate_relation
        is_approx = r"\approx" in parse_target
        parse_target_norm = parse_target.replace(r"\approx", "=") if is_approx else parse_target

        # Standalone signatures / mappings & VCE probability / distribution patterns
        sig_ir = _try_structured_sig_or_mapping(parse_target_norm, raw, provenance, domain_str, units)
        if sig_ir is not None:
            if constraint_nodes:
                sig_ir.domain_constraints = constraint_nodes
            return sig_ir

        prob_ir = _try_structured_prob_or_proof(parse_target_norm, raw, provenance, domain_str, units)
        if prob_ir is not None:
            if constraint_nodes:
                prob_ir.domain_constraints = constraint_nodes
            return prob_ir

        pm = parse_math_expression(parse_target_norm, real_vars=eff_real)
    except UnsafeMathInputError as exc:
        return CanonicalMathIR(
            raw_input=raw,
            source_format=source_format,
            cleaned_latex=cleaned_body,
            provenance=provenance,
            domain_str=domain_str,
            units=units,
            parse_confidence=0.0,
            diagnostic=ParseDiagnosticCategory.SANDBOX_SAFETY_BLOCK,
            diagnostic_detail=str(exc),
            parse_ok=False,
        )

    if not pm.parse_ok or pm.sympy_obj is None:
        err_l = (pm.error or "").lower()
        if "syntax" in err_l or "eof" in err_l or "bracket" in err_l:
            cat = ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX
        else:
            cat = ParseDiagnosticCategory.SEMANTIC_LOWERING_ERROR
        return CanonicalMathIR(
            raw_input=raw,
            source_format=source_format,
            cleaned_latex=cleaned_body,
            provenance=provenance,
            domain_str=domain_str,
            units=units,
            parse_confidence=0.0,
            diagnostic=cat,
            diagnostic_detail=pm.error or "lowering_failed",
            parse_ok=False,
            metadata={"sympy_input_expr": pm.normalized_expr},
        )

    ast_root = sympy_to_math_ast(pm.sympy_obj)
    if is_continuation:
        ast_root = MathASTNode(op="ContinuationEq", args=[ast_root])
    elif is_approx and ast_root.op in ("Eq", "Equality"):
        ast_root = MathASTNode(op="ApproxEq", args=ast_root.args)
    kind = _infer_kind(raw, pm.sympy_obj)
    vtype = _infer_value_type(kind, pm.sympy_obj, is_continuation=is_continuation)
    defined_syms: list[str] = []
    if isinstance(pm.sympy_obj, sp.Eq) and isinstance(pm.sympy_obj.lhs, (sp.Symbol, AppliedUndef)):
        defined_syms.append(str(pm.sympy_obj.lhs))
    assumptions, a_origin, bound_vars, v_bindings = _collect_bindings_and_assumptions(
        raw, domain_str, constraint_nodes, pm.sympy_obj, ast_root, pm.variables, real_vars
    )
    num_prec = "approximate_relation" if is_approx else (
        "mixed_decimal" if re.search(r"\d+\.\d+", parse_target) else "exact_symbolic"
    )
    meta: dict[str, Any] = {"sympy_input_expr": pm.normalized_expr}
    if is_continuation:
        meta["continuation_fragment"] = True

    return CanonicalMathIR(
        raw_input=raw,
        source_format=source_format,
        cleaned_latex=cleaned_body,
        kind=kind,
        value_type=vtype,
        ast_root=ast_root,
        canonical_sexpr=ast_root.to_sexpr(),
        structural_hash=compute_structural_hash(ast_root),
        operator_signature=pm.operator_signature,
        variables=pm.variables,
        defined_symbols=defined_syms,
        assumptions=assumptions,
        assumption_origin=a_origin,
        bound_variables=bound_vars,
        variable_bindings=v_bindings,
        numeric_precision=num_prec,
        domain_str=domain_str,
        domain_constraints=constraint_nodes,
        units=units,
        provenance=provenance,
        parse_confidence=0.98 if kind != MathObjectKind.PARAMETRIC_GEOMETRIC_OBJ else 0.92,
        diagnostic=ParseDiagnosticCategory.VALID_PARSED,
        parse_ok=True,
        sympy_obj_repr=str(pm.sympy_obj),
        metadata=meta,
    )


def extract_multipart_dependencies(q: CanonicalQuestion) -> CanonicalMathIR:
    """Analyze symbol & 'hence' causal dependencies across stem and ordered SubParts (a)->(b)->(c)."""
    stem_blocks = extract_latex_blocks(q.stem)
    stem_irs = [parse_to_canonical_ir(b, provenance=q.source_id) for b in stem_blocks]
    part_nodes: list[MathASTNode] = []
    seen_defs: set[str] = {d for ir in stem_irs for d in ir.defined_symbols}
    seen_vars: set[str] = {v for ir in stem_irs for v in ir.variables}
    deps: list[dict[str, Any]] = []

    for pt in q.parts:
        p_blocks = extract_latex_blocks(pt.text)
        p_irs = [parse_to_canonical_ir(b, provenance=f"{q.source_id}:{pt.label}") for b in p_blocks]
        p_vars = {v for ir in p_irs for v in ir.variables}
        ref_prev = "hence" in pt.text.lower() or "using part" in pt.text.lower() or bool(p_vars & seen_vars)
        deps.append(
            {
                "part": pt.label,
                "references_prior": ref_prev,
                "shared_symbols": sorted(p_vars & seen_vars),
                "sub_ir_hashes": [ir.structural_hash for ir in p_irs if ir.parse_ok],
            }
        )
        seen_vars.update(p_vars)
        part_nodes.append(
            MathASTNode(
                op="SubPart",
                value=pt.label,
                args=[ir.ast_root for ir in p_irs if ir.ast_root is not None],
            )
        )

    root = MathASTNode(op="MultipartQuestion", value=q.source_id, args=part_nodes)
    return CanonicalMathIR(
        raw_input=q.stem,
        cleaned_latex=" | ".join(p.text for p in q.parts[:6]),
        kind=MathObjectKind.MULTIPART_DEPENDENCY,
        ast_root=root,
        canonical_sexpr=root.to_sexpr(),
        structural_hash=compute_structural_hash(root),
        variables=sorted(seen_vars),
        defined_symbols=sorted(seen_defs),
        provenance=q.source_id,
        parse_confidence=0.95,
        diagnostic=ParseDiagnosticCategory.VALID_PARSED,
        parse_ok=True,
        metadata={"part_dependencies": deps},
    )

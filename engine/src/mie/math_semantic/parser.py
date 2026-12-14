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
    _extract_balanced_group,
    _piecewise_source_with_params,
    _unwrap_tex_wrappers,
    expand_grouped_condition_clauses,
    extract_latex_blocks,
    parse_math_expression,
)
from mie.math_semantic.diagnostics import classify_input_corruption_or_artifact
from mie.math_semantic.ir import (
    AssumptionOrigin,
    CanonicalMathIR,
    ConstraintKind,
    MathASTNode,
    MathConstraint,
    MathObjectKind,
    MathValueType,
    ParseDiagnosticCategory,
    QuantitySpec,
    VariableBinding,
    compute_structural_hash,
)
from mie.math_semantic.layers import (
    compute_layer_status_ledger,
    run_layer1_source_evidence,
    run_layer2_lossless_tokenization,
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
    if isinstance(obj, tuple) and obj and all(isinstance(x, Relational) for x in obj):
        return MathValueType.EQUATION_SYSTEM
    if isinstance(obj, tuple):
        return MathValueType.TUPLE_COORDS
    if kind == MathObjectKind.PROBABILITY_STAT_OBJ:
        return MathValueType.PROBABILITY_EXPR
    return MathValueType.SCALAR


def _extract_signature_domain_codomain_units(
    raw: str,
    *,
    pre_normalized: str | None = None,
    pre_units: str = "",
) -> tuple[str, str, str, str, str, str]:
    """Extract mapping signature (`f`, `h_1`, `f'`, `f^{-1}: D -> C, rule`), inline domain tail, codomain, and physical units."""
    if pre_normalized is not None:
        s = pre_normalized.strip()
        units = pre_units
    else:
        l1 = run_layer1_source_evidence(raw)
        l2 = run_layer2_lossless_tokenization(l1.unwrapped_latex)
        s = l2.normalized_latex.strip()
        units = l2.units

    s = _unwrap_tex_wrappers(s)
    s = re.sub(r"^(?:\\displaystyle|\\textstyle|\\scriptstyle)\s*", "", s).strip()

    sig_domain_str = ""
    codomain_str = ""
    # Match function mapping e.g. `f: [0, \infty) \to R, f(x) = ...`, `h_{1}: [-5, 3] \to R, ...`, `T: R^2 \to R^2, ...`
    sig_m = re.match(
        r"^([A-Za-z](?:_(?:\{[^{}]+\}|[A-Za-z0-9]+))?(?:'{1,2}|\^\{\s*-1\s*\}|\^-1)?)\s*:\s*(.+?)\s*(?:\\to|\\rightarrow|->)\s*"
        r"((?:\\mathbb\{[RCZNQ]\}|[RCZNQ])(?:\s*\^\{?[+\-23]?\}?)?(?:\s*(?:\\setminus|\\backslash)\s*(?:\\\{[^}]+\\\}|\[[^\]]+\]|\([^)]+\)))?)"
        r"\s*(?:[,;]|\\quad|\\qquad)\s*(.+)$",
        s,
    )
    if sig_m:
        sig_domain_str = sig_m.group(2).strip()
        codomain_str = sig_m.group(3).strip()
        s = sig_m.group(4).strip()

    inline_domain_str = ""
    # Extract inline `\quad domain` or trailing glued inequality `... 0\le x\le 2\pi` after an equation
    if "=" in s and not re.search(r"\\begin\{|\\to\b", s):
        m_glued_chain = re.match(
            r"^(.+?=[^,]+?[)\]}])\s*((-?(?:\d+(?:\.\d+)?|\\pi|\\frac\{[^{}]+\}\{[^{}]+\}))\s*(?:<=|>=|\\le|\\ge|\\leq|\\geq|<|>)\s*[A-Za-z]\s*(?:<=|>=|\\le|\\ge|\\leq|\\geq|<|>)\s*[^=]+)$",
            s,
        )
        if m_glued_chain:
            s = m_glued_chain.group(1).strip()
            inline_domain_str = m_glued_chain.group(2).strip()
        else:
            q_dom = re.match(
                r"^(.+?=[^\\]*?[^,\s])\s*(?:\\quad|\\qquad|\s+(?=(?:[-+\d\\]|\\?[A-Za-z]\s*(?:<=|>=|\\le|\\ge|\\in\b|<|>))))\s*([-+0-9A-Za-z\\{}\(\)\[\]\s]*(?:<=|>=|\\le|\\ge|\\in\b|<|>).*)$",
                s,
            )
            if q_dom:
                g1 = q_dom.group(1).strip()
                d_tail = q_dom.group(2).strip()
                if "," not in g1 and "," not in d_tail and "=" not in d_tail and re.search(r"<=|>=|\\le|\\ge|\\in\b|<|>", d_tail):
                    s = g1
                    inline_domain_str = d_tail

    domain_str = f"{sig_domain_str}; {inline_domain_str}".strip("; ") if (sig_domain_str and inline_domain_str) else (sig_domain_str or inline_domain_str)
    return s, domain_str, sig_domain_str, inline_domain_str, codomain_str, units  # type: ignore[return-value]


def _extract_domain_and_units(raw: str) -> tuple[str, str, str]:
    """Backwards-compatible 3-tuple wrapper returning `(cleaned_body, domain_str, units)`."""
    s, domain_str, _sig_d, _inl_d, _codom, units = _extract_signature_domain_codomain_units(raw)
    return s, domain_str, units


def _try_structured_sig_or_mapping(cleaned: str, raw: str, provenance: str, domain_str: str, units: str) -> CanonicalMathIR | None:
    """Parse standalone function signatures (`f: D -> C`, `f^{-1}: D -> C`) and coordinate/rule mappings."""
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
        r"^([A-Za-z](?:_(?:\{[^{}]+\}|[A-Za-z0-9]+))?(?:'{1,2}|\^\{\s*-1\s*\}|\^-1)?)\s*:\s*(.+?)\s*(?:\\to|\\rightarrow|->)\s*(.+)$",
        cleaned,
    )
    if sig_only and "=" not in cleaned and "," not in sig_only.group(3):
        fn_name, dom_s, codom_s = sig_only.groups()
        ast_node = MathASTNode(
            op="FunctionSignature",
            value=fn_name.strip(),
            args=[MathASTNode(op="Atom", value=dom_s.strip()), MathASTNode(op="Atom", value=codom_s.strip())],
        )
        sig_constraint = MathConstraint(
            kind=ConstraintKind.EXPLICIT_DOMAIN,
            origin=AssumptionOrigin.EXPLICIT,
            condition_latex=dom_s.strip(),
            canonical_sexpr=f"(SignatureDomain {dom_s.strip()} -> {codom_s.strip()})",
            variables=[],
            preserved_in_lowering=True,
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
            constraints=[sig_constraint],
            units=units,
            provenance=provenance,
            parse_confidence=0.96,
            diagnostic=ParseDiagnosticCategory.VALID_PARSED,
            parse_ok=True,
            sympy_obj_repr=f"{fn_name}: {dom_s} -> {codom_s}",
            metadata={"codomain_str": codom_s.strip()},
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
    # Unparenthesized VCE probability relation e.g. `Pr -2 <= Z <= 2 = 0.95`
    m_pr_noparen = re.match(r"^(?:\\?Pr)\s+([^=]+?)(?:\s*=\s*(.+))?$", cleaned)
    if m_pr_noparen:
        ev_s = m_pr_noparen.group(1).strip()
        rhs_s = m_pr_noparen.group(2).strip() if m_pr_noparen.group(2) else None
        ev_p = parse_math_expression(ev_s, real_vars=True)
        if ev_p.parse_ok and ev_p.sympy_obj is not None:
            pr_node = MathASTNode(op="Prob", args=[sympy_to_math_ast(ev_p.sympy_obj)])
            ast_node = pr_node
            if rhs_s:
                rp = parse_math_expression(rhs_s, real_vars=True)
                r_node = sympy_to_math_ast(rp.sympy_obj) if rp.parse_ok and rp.sympy_obj is not None else MathASTNode(op="Atom", value=rhs_s)
                ast_node = MathASTNode(op="Eq", args=[pr_node, r_node])
            return CanonicalMathIR(
                raw_input=raw,
                cleaned_latex=cleaned,
                kind=MathObjectKind.PROBABILITY_STAT_OBJ,
                value_type=MathValueType.PROBABILITY_EXPR,
                ast_root=ast_node,
                canonical_sexpr=ast_node.to_sexpr(),
                structural_hash=compute_structural_hash(ast_node),
                operator_signature=["Prob", ast_node.op],
                variables=ev_p.variables or ["Z"],
                assumptions=["real"],
                assumption_origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                domain_str=domain_str,
                units=units,
                provenance=provenance,
                parse_confidence=0.92,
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
        elif ch == "," and depth == 0 and (idx == 0 or s[idx - 1] != "\\"):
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
    if r"\begin{array}" in cleaned and re.search(r"\\?Pr\s*\(|\\mathrm\{Pr\}|\bP\s*\(|Probability", cleaned, re.I):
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


def _extract_operator_arg(s: str, pos_after_op: int) -> tuple[str, int] | None:
    """Extract balanced `{...}`, `(...)`, `[...]`, or single bare token argument after a unary math operator."""
    i = pos_after_op
    while i < len(s) and s[i].isspace():
        i += 1
    if i >= len(s):
        return None
    for op_c, cl_c in (("{", "}"), ("(", ")"), ("[", "]")):
        if s[i] == op_c:
            return _extract_balanced_group(s, i, op_c, cl_c)
    m_tok = re.match(r"([A-Za-z0-9_]+(?:\^\s*(?:\{[^{}]+\}|[A-Za-z0-9]+))?)", s[i:])
    if m_tok:
        return m_tok.group(1), i + m_tok.end()
    return None


def _extract_prelowering_operator_constraints(
    parse_target: str,
    sympy_obj: Any,
    *,
    eff_real: bool,
    has_complex_cue: bool,
) -> list[MathConstraint]:
    """Scan raw pre-simplification expression for implicit operator preconditions before SymPy cancels them."""
    parse_target = parse_target.replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac")
    if not any(
        tok in parse_target
        for tok in ("\\frac", "/", "ln", "log", "\\sqrt", "arcsin", "arccos", "\\sin^", "\\cos^", "\\tan", "\\sec", "\\cot", "\\csc")
    ):
        return []

    out: list[MathConstraint] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add(c: MathConstraint) -> None:
        k = (c.kind.value, c.canonical_sexpr or c.condition_latex)
        if k not in seen_keys:
            seen_keys.add(k)
            out.append(c)

    # Compute lowered denominator for algebraic cancellation / removable singularity detection
    low_den: Any = sp.Integer(1)
    if isinstance(sympy_obj, Relational):
        try:
            _, low_den = sp.fraction(sp.together(sympy_obj.lhs - sympy_obj.rhs))
        except Exception:
            low_den = sp.Integer(1)
    elif isinstance(sympy_obj, sp.Expr):
        try:
            _, low_den = sp.fraction(sp.together(sympy_obj))
        except Exception:
            low_den = sp.Integer(1)

    # 1. \frac{num}{den} and inline / denominators
    den_candidates: list[str] = []
    pos = 0
    while True:
        idx_f = parse_target.find(r"\frac", pos)
        if idx_f == -1:
            break
        g_num = _extract_balanced_group(parse_target, idx_f + 5)
        if g_num is None:
            pos = idx_f + 5
            continue
        num_s, p_after_num = g_num
        g_den = _extract_balanced_group(parse_target, p_after_num)
        if g_den is None:
            pos = p_after_num
            continue
        den_s, _ = g_den
        # Continue inside both operands so an inner cancelled fraction keeps its guard.
        pos = idx_f + 5
        # Skip Leibniz derivative notation \frac{d...}{dx...}
        if re.fullmatch(r"\s*\{?d\}?(?:\^\d+)?\s*[A-Za-z]*\s*", num_s) and re.match(r"^\s*\{?d\}?\s*[A-Za-z]", den_s):
            continue
        den_candidates.append(den_s.strip())

    if "/" in parse_target:
        for m_sl in re.finditer(r"/", parse_target):
            j = m_sl.end()
            while j < len(parse_target) and parse_target[j].isspace():
                j += 1
            if j < len(parse_target) and parse_target[j] == "(":
                g_sl = _extract_balanced_group(parse_target, j, "(", ")")
                if g_sl is not None:
                    den_candidates.append(g_sl[0].strip())
            else:
                m_sym = re.match(r"([A-Za-z][A-Za-z0-9_]*(?:\^\s*(?:\{[^{}]+\}|[0-9]+))?)", parse_target[j:])
                if m_sym:
                    den_candidates.append(m_sym.group(1).strip())

    for den_s in den_candidates:
        pm_d = parse_math_expression(den_s, real_vars=eff_real)
        if pm_d.parse_ok and isinstance(pm_d.sympy_obj, sp.Expr) and pm_d.sympy_obj.free_symbols:
            den_obj = pm_d.sympy_obj
            preserved = True
            try:
                cancelled_den = sp.fraction(sp.cancel(low_den / den_obj))[1]
                if cancelled_den.free_symbols:
                    preserved = False
            except Exception:
                preserved = bool(den_obj.free_symbols <= getattr(low_den, "free_symbols", set()))
            c_kind = ConstraintKind.DENOMINATOR_NONZERO if preserved else ConstraintKind.REMOVABLE_SINGULARITY
            ne_ast = sympy_to_math_ast(sp.Ne(den_obj, 0, evaluate=False))
            _add(
                MathConstraint(
                    kind=c_kind,
                    origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                    condition_latex=f"{den_s} \\ne 0",
                    canonical_sexpr=ne_ast.to_sexpr(),
                    variables=sorted(s.name for s in den_obj.free_symbols),
                    preserved_in_lowering=preserved,
                )
            )

    # 2. Logarithms: \ln(u), \log_{b}(u), \log(u) -> u > 0 (and symbolic base b > 0, b != 1)
    low_logs = list(sympy_obj.atoms(sp.log)) if isinstance(sympy_obj, sp.Basic) else []
    for m_lg in re.finditer(r"(?<![A-Za-z])(?:\\)?(ln|log)(?=[^A-Za-z]|$)", parse_target):
        p_cur = m_lg.end()
        while p_cur < len(parse_target) and parse_target[p_cur].isspace():
            p_cur += 1
        # Optional base _{b}
        if m_lg.group(1) == "log" and p_cur < len(parse_target) and parse_target[p_cur] == "_":
            p_cur += 1
            g_base = _extract_balanced_group(parse_target, p_cur)
            if g_base is not None:
                base_s, p_cur = g_base
            else:
                m_bt = re.match(r"\s*([A-Za-z0-9]+)", parse_target[p_cur:])
                base_s = m_bt.group(1) if m_bt else ""
                p_cur += m_bt.end() if m_bt else 0
            if base_s:
                pm_b = parse_math_expression(base_s, real_vars=eff_real)
                if pm_b.parse_ok and isinstance(pm_b.sympy_obj, sp.Expr) and pm_b.sympy_obj.free_symbols:
                    b_ast = sympy_to_math_ast(pm_b.sympy_obj)
                    _add(
                        MathConstraint(
                            kind=ConstraintKind.LOG_BASE_VALID,
                            origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                            condition_latex=f"{base_s.strip()} > 0, {base_s.strip()} \\ne 1",
                            canonical_sexpr=f"(LogBaseValid {b_ast.to_sexpr()})",
                            variables=sorted(s.name for s in pm_b.sympy_obj.free_symbols),
                            preserved_in_lowering=bool(low_logs),
                        )
                    )
        # Skip exponent like \ln^2(x)
        while p_cur < len(parse_target) and parse_target[p_cur].isspace():
            p_cur += 1
        if p_cur < len(parse_target) and parse_target[p_cur] == "^":
            g_exp = _extract_operator_arg(parse_target, p_cur + 1)
            if g_exp is not None:
                p_cur = g_exp[1]
        g_arg = _extract_operator_arg(parse_target, p_cur)
        if g_arg is not None:
            arg_s, _ = g_arg
            pm_a = parse_math_expression(arg_s, real_vars=eff_real)
            if pm_a.parse_ok and isinstance(pm_a.sympy_obj, sp.Expr) and pm_a.sympy_obj.free_symbols and not has_complex_cue:
                arg_obj = pm_a.sympy_obj
                kept_lg = False
                for lg_node in low_logs:
                    if lg_node.args:
                        try:
                            if sp.simplify(lg_node.args[0] - arg_obj) == 0:
                                kept_lg = True
                                break
                        except Exception:
                            pass
                gt_ast = sympy_to_math_ast(sp.Gt(arg_obj, 0, evaluate=False))
                _add(
                    MathConstraint(
                        kind=ConstraintKind.LOG_POSITIVE,
                        origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                        condition_latex=f"{arg_s.strip()} > 0",
                        canonical_sexpr=gt_ast.to_sexpr(),
                        variables=sorted(s.name for s in arg_obj.free_symbols),
                        preserved_in_lowering=kept_lg,
                    )
                )

    # 3. Even roots: \sqrt{u} or \sqrt[2k]{u} -> u >= 0 (unless explicitly complex)
    if not has_complex_cue and r"\sqrt" in parse_target:
        has_even_pow_in_low = bool(
            isinstance(sympy_obj, sp.Basic)
            and any(isinstance(pw.exp, sp.Rational) and pw.exp.q % 2 == 0 for pw in sympy_obj.atoms(sp.Pow))
        )
        for m_sq in re.finditer(r"\\sqrt\b", parse_target):
            p_sq = m_sq.end()
            while p_sq < len(parse_target) and parse_target[p_sq].isspace():
                p_sq += 1
            is_even_root = True
            if p_sq < len(parse_target) and parse_target[p_sq] == "[":
                g_deg = _extract_balanced_group(parse_target, p_sq, "[", "]")
                if g_deg is not None:
                    deg_s, p_sq = g_deg
                    if deg_s.strip().isdigit():
                        is_even_root = int(deg_s.strip()) % 2 == 0
                    else:
                        is_even_root = False
            if not is_even_root:
                continue
            g_rad = _extract_operator_arg(parse_target, p_sq)
            if g_rad is not None:
                rad_s, _ = g_rad
                pm_r = parse_math_expression(rad_s, real_vars=eff_real)
                if pm_r.parse_ok and isinstance(pm_r.sympy_obj, sp.Expr) and pm_r.sympy_obj.free_symbols:
                    ge_ast = sympy_to_math_ast(sp.Ge(pm_r.sympy_obj, 0, evaluate=False))
                    _add(
                        MathConstraint(
                            kind=ConstraintKind.EVEN_ROOT_NONNEGATIVE,
                            origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                            condition_latex=f"{rad_s.strip()} \\ge 0",
                            canonical_sexpr=ge_ast.to_sexpr(),
                            variables=sorted(s.name for s in pm_r.sympy_obj.free_symbols),
                            preserved_in_lowering=has_even_pow_in_low,
                        )
                    )

    # 4. Inverse trig bounds: \arcsin(u), \arccos(u), \sin^{-1}(u), \cos^{-1}(u) -> -1 <= u <= 1
    if not has_complex_cue:
        has_inv_trig_low = bool(isinstance(sympy_obj, sp.Basic) and sympy_obj.has(sp.asin, sp.acos))
        for m_it in re.finditer(r"(?:\\)?(?:arcsin|arccos)\b|\\(?:sin|cos)\s*\^\s*\{\s*-1\s*\}", parse_target):
            g_it = _extract_operator_arg(parse_target, m_it.end())
            if g_it is not None:
                it_s, _ = g_it
                pm_it = parse_math_expression(it_s, real_vars=eff_real)
                if pm_it.parse_ok and isinstance(pm_it.sympy_obj, sp.Expr) and pm_it.sympy_obj.free_symbols:
                    u_obj = pm_it.sympy_obj
                    bnd_ast = MathASTNode(
                        op="ChainedAnd",
                        args=[
                            sympy_to_math_ast(sp.Ge(u_obj, -1, evaluate=False)),
                            sympy_to_math_ast(sp.Le(u_obj, 1, evaluate=False)),
                        ],
                    )
                    _add(
                        MathConstraint(
                            kind=ConstraintKind.INVERSE_TRIG_BOUNDS,
                            origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                            condition_latex=f"-1 \\le {it_s.strip()} \\le 1",
                            canonical_sexpr=bnd_ast.to_sexpr(),
                            variables=sorted(s.name for s in u_obj.free_symbols),
                            preserved_in_lowering=has_inv_trig_low,
                        )
                    )

    # 5. Trig poles: \tan(u), \sec(u) -> \cos(u) != 0 ; \cot(u), \csc(u) -> \sin(u) != 0
    has_pole_trig_low = bool(isinstance(sympy_obj, sp.Basic) and sympy_obj.has(sp.tan, sp.sec, sp.cot, sp.csc))
    for m_tp in re.finditer(r"\\(tan|sec|cot|csc|cosec)\b", parse_target):
        fn_tp = m_tp.group(1)
        p_tp = m_tp.end()
        while p_tp < len(parse_target) and parse_target[p_tp].isspace():
            p_tp += 1
        # Skip inverse trig \tan^{-1} (domain is all reals!)
        if p_tp < len(parse_target) and parse_target[p_tp] == "^":
            g_pw = _extract_operator_arg(parse_target, p_tp + 1)
            if g_pw is not None and g_pw[0].strip() == "-1":
                continue
            if g_pw is not None:
                p_tp = g_pw[1]
        g_tp = _extract_operator_arg(parse_target, p_tp)
        if g_tp is not None:
            tp_s, _ = g_tp
            pm_tp = parse_math_expression(tp_s, real_vars=eff_real)
            if pm_tp.parse_ok and isinstance(pm_tp.sympy_obj, sp.Expr) and pm_tp.sympy_obj.free_symbols:
                guard_fn = sp.cos if fn_tp in ("tan", "sec") else sp.sin
                guard_ltx = rf"\cos({tp_s.strip()}) \ne 0" if fn_tp in ("tan", "sec") else rf"\sin({tp_s.strip()}) \ne 0"
                pole_ast = sympy_to_math_ast(sp.Ne(guard_fn(pm_tp.sympy_obj), 0, evaluate=False))
                _add(
                    MathConstraint(
                        kind=ConstraintKind.TRIG_POLE_EXCLUSION,
                        origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                        condition_latex=guard_ltx,
                        canonical_sexpr=pole_ast.to_sexpr(),
                        variables=sorted(s.name for s in pm_tp.sympy_obj.free_symbols),
                        preserved_in_lowering=has_pole_trig_low,
                    )
                )

    return out


def _extract_all_math_constraints(
    *,
    parse_target: str,
    sig_domain_str: str,
    inline_domain_str: str,
    side_cond_pairs: list[tuple[str, Any, MathASTNode]],
    sympy_obj: Any,
    ast_root: MathASTNode,
    pm_vars: list[str],
    eff_real: bool,
    has_complex_cue: bool,
) -> list[MathConstraint]:
    """Assemble unified explicit + pre-lowering operator MathConstraint ledger on CanonicalMathIR."""
    constraints: list[MathConstraint] = []

    if sig_domain_str:
        constraints.append(
            MathConstraint(
                kind=ConstraintKind.EXPLICIT_DOMAIN,
                origin=AssumptionOrigin.EXPLICIT,
                condition_latex=sig_domain_str,
                canonical_sexpr=f"(ExplicitDomain {sig_domain_str})",
                variables=list(pm_vars[:1]) if pm_vars else [],
                preserved_in_lowering=True,
            )
        )
    if inline_domain_str:
        p_inl = parse_math_expression(inline_domain_str, real_vars=eff_real)
        inl_sexpr = sympy_to_math_ast(p_inl.sympy_obj).to_sexpr() if (p_inl.parse_ok and p_inl.sympy_obj is not None) else f"(InlineDomain {inline_domain_str})"
        inl_vars = p_inl.variables if p_inl.parse_ok else list(pm_vars[:1])
        constraints.append(
            MathConstraint(
                kind=ConstraintKind.SIDE_CONDITION,
                origin=AssumptionOrigin.EXPLICIT,
                condition_latex=inline_domain_str,
                canonical_sexpr=inl_sexpr,
                variables=inl_vars,
                preserved_in_lowering=True,
            )
        )
    for c_ltx, c_sym, c_ast in side_cond_pairs:
        c_kind = ConstraintKind.NUMBER_SET_MEMBERSHIP if isinstance(c_sym, sp.Contains) else ConstraintKind.SIDE_CONDITION
        c_vars = sorted(s.name for s in c_sym.free_symbols) if isinstance(c_sym, sp.Basic) else []
        constraints.append(
            MathConstraint(
                kind=c_kind,
                origin=AssumptionOrigin.EXPLICIT,
                condition_latex=c_ltx,
                canonical_sexpr=c_ast.to_sexpr(),
                variables=c_vars,
                preserved_in_lowering=True,
            )
        )

    if isinstance(sympy_obj, sp.Piecewise):
        for _br_expr, br_cond in sympy_obj.args:
            if br_cond is not True and isinstance(br_cond, sp.Basic):
                b_ast = sympy_to_math_ast(br_cond)
                constraints.append(
                    MathConstraint(
                        kind=ConstraintKind.PIECEWISE_BRANCH_GUARD,
                        origin=AssumptionOrigin.EXPLICIT,
                        condition_latex=str(br_cond),
                        canonical_sexpr=b_ast.to_sexpr(),
                        variables=sorted(s.name for s in br_cond.free_symbols),
                        preserved_in_lowering=True,
                    )
                )
    elif isinstance(sympy_obj, sp.Interval) or (
        isinstance(sympy_obj, (sp.Union, sp.Complement, sp.Intersection)) and isinstance(sympy_obj, sp.Set)
    ):
        constraints.append(
            MathConstraint(
                kind=ConstraintKind.INTERVAL_BOUNDS,
                origin=AssumptionOrigin.EXPLICIT,
                condition_latex=parse_target.strip(),
                canonical_sexpr=ast_root.to_sexpr(),
                variables=list(pm_vars),
                preserved_in_lowering=True,
            )
        )
    elif isinstance(sympy_obj, sp.ConditionSet):
        cs_ast = sympy_to_math_ast(sympy_obj.condition)
        constraints.append(
            MathConstraint(
                kind=ConstraintKind.RELATIONAL_PROPOSITION,
                origin=AssumptionOrigin.EXPLICIT,
                condition_latex=str(sympy_obj.condition),
                canonical_sexpr=cs_ast.to_sexpr(),
                variables=sorted(s.name for s in sympy_obj.condition.free_symbols),
                preserved_in_lowering=True,
            )
        )
    elif isinstance(sympy_obj, (sp.Lt, sp.Le, sp.Gt, sp.Ge, sp.Ne, sp.And, sp.Or, sp.Contains)):
        rk = ConstraintKind.NUMBER_SET_MEMBERSHIP if isinstance(sympy_obj, sp.Contains) else ConstraintKind.RELATIONAL_PROPOSITION
        constraints.append(
            MathConstraint(
                kind=rk,
                origin=AssumptionOrigin.EXPLICIT,
                condition_latex=parse_target.strip(),
                canonical_sexpr=ast_root.to_sexpr(),
                variables=list(pm_vars),
                preserved_in_lowering=True,
            )
        )
    elif isinstance(sympy_obj, tuple):
        for tup_el in sympy_obj:
            if isinstance(tup_el, (sp.Lt, sp.Le, sp.Gt, sp.Ge, sp.Ne, sp.And, sp.Or, sp.Contains)):
                t_ast = sympy_to_math_ast(tup_el)
                rk = ConstraintKind.NUMBER_SET_MEMBERSHIP if isinstance(tup_el, sp.Contains) else ConstraintKind.SIDE_CONDITION
                constraints.append(
                    MathConstraint(
                        kind=rk,
                        origin=AssumptionOrigin.EXPLICIT,
                        condition_latex=str(tup_el),
                        canonical_sexpr=t_ast.to_sexpr(),
                        variables=sorted(s.name for s in tup_el.free_symbols),
                        preserved_in_lowering=True,
                    )
                )

    op_constraints = _extract_prelowering_operator_constraints(
        parse_target,
        sympy_obj,
        eff_real=eff_real,
        has_complex_cue=has_complex_cue,
    )
    constraints.extend(op_constraints)
    return constraints


def _collect_bindings_and_assumptions(
    raw: str,
    domain_str: str,
    constraint_nodes: list[MathASTNode],
    constraints: list[MathConstraint],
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
    has_order_rel = any(
        op in sexpr
        for op in (
            "(Lt ",
            "(Le ",
            "(Gt ",
            "(Ge ",
            "(LessThan ",
            "(StrictLessThan ",
            "(GreaterThan ",
            "(StrictGreaterThan ",
            "(ChainedAnd ",
            "(Piecewise ",
            "(ConditionSet ",
            "(SetBuilder ",
        )
    ) or any(
        c.kind in (ConstraintKind.LOG_POSITIVE, ConstraintKind.EVEN_ROOT_NONNEGATIVE, ConstraintKind.INVERSE_TRIG_BOUNDS)
        for c in constraints
    )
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
    bindings: list[VariableBinding] = []
    for v in pm_vars:
        v_conds = [c for c in constraints if v in c.variables or (not c.variables and c.kind == ConstraintKind.EXPLICIT_DOMAIN)]
        v_dom = "; ".join(dict.fromkeys(c.condition_latex for c in v_conds if c.condition_latex)) or domain_str
        v_type = default_vtype
        v_origin = origin
        for vc in v_conds:
            cl_low = vc.condition_latex.lower()
            if r"\mathbb{c}" in cl_low or "(Const:Complexes)" in vc.canonical_sexpr:
                v_type = MathValueType.COMPLEX_SCALAR
                v_origin = AssumptionOrigin.EXPLICIT
            elif r"\mathbb{z}" in cl_low or r"\mathbb{n}" in cl_low or "(Const:Integers)" in vc.canonical_sexpr or "(Const:Naturals)" in vc.canonical_sexpr:
                v_type = MathValueType.INTEGER_SCALAR
                v_origin = AssumptionOrigin.EXPLICIT
            elif r"\mathbb{r}" in cl_low or "(Const:Reals)" in vc.canonical_sexpr:
                v_type = MathValueType.REAL_SCALAR
                v_origin = AssumptionOrigin.EXPLICIT
        bindings.append(
            VariableBinding(
                name=v,
                role=bound_roles.get(v, "free"),
                value_type=v_type,
                domain_constraint=v_dom,
                assumption_origin=v_origin,
            )
        )
    return assumptions, origin, sorted(bound_roles), bindings


def _finalize_ir(
    ir: CanonicalMathIR,
    *,
    warnings: list[str],
    conf_cap: float = 1.0,
    quantity: QuantitySpec | None = None,
) -> CanonicalMathIR:
    """Layer 8 finalizer attaching warnings, QuantitySpec, evidence confidence cap, and 8-layer status."""
    if warnings:
        ir.conversion_warnings = list(dict.fromkeys([*ir.conversion_warnings, *warnings]))
    if ir.parse_ok and conf_cap < ir.parse_confidence:
        ir.parse_confidence = conf_cap
    if quantity is not None and ir.quantity is None:
        mag_s = ir.canonical_sexpr if ir.canonical_sexpr else quantity.magnitude_sexpr
        ir.quantity = QuantitySpec(
            magnitude_sexpr=mag_s,
            unit_raw=quantity.unit_raw,
            canonical_unit=quantity.canonical_unit,
            dimensions=dict(quantity.dimensions),
            si_scale_factor=quantity.si_scale_factor,
        )
        if ir.parse_ok and ir.value_type == MathValueType.SCALAR and ir.units:
            ir.value_type = MathValueType.QUANTITY_WITH_UNIT
    ir.layer_status = compute_layer_status_ledger(ir)
    return ir


def parse_to_canonical_ir(
    raw: str,
    *,
    provenance: str = "unknown",
    source_format: str = "latex",
    real_vars: bool | None = None,
    upstream_metadata: dict[str, Any] | None = None,
) -> CanonicalMathIR:
    """Execute the 8-layer mathematical semantic parsing pipeline into typed CanonicalMathIR."""
    # Layer 1: Source evidence inspection & clean presentation wrapper unwrapping
    l1 = run_layer1_source_evidence(raw, upstream_metadata=upstream_metadata)
    if l1.rejected_category is not None:
        return _finalize_ir(
            CanonicalMathIR(
                raw_input=raw,
                source_format=source_format,
                cleaned_latex=l1.unwrapped_latex,
                provenance=provenance,
                parse_confidence=0.0,
                diagnostic=l1.rejected_category,
                diagnostic_detail=l1.rejected_detail,
                parse_ok=False,
            ),
            warnings=l1.warnings,
            conf_cap=0.0,
        )

    # Layer 2: Lossless Unicode math canonicalization & physical unit/quantity extraction
    l2 = run_layer2_lossless_tokenization(l1.unwrapped_latex)
    all_warnings = [*l1.warnings, *l2.warnings]

    # Standalone physical unit specification (e.g. `\text{ms}^{-1}`, `\text{cm}^3`, `\mathrm{L}/\min`)
    if l2.is_standalone_unit and l2.quantity is not None:
        # Check raw C0/C1 corruption first
        raw_corrupt = classify_input_corruption_or_artifact(l1.unwrapped_latex)
        if raw_corrupt is None:
            unit_ast = MathASTNode(op="UnitSpec", value=l2.quantity.canonical_unit)
            return _finalize_ir(
                CanonicalMathIR(
                    raw_input=raw,
                    source_format=source_format,
                    cleaned_latex=l1.unwrapped_latex,
                    kind=MathObjectKind.ALGEBRAIC_EXPR,
                    value_type=MathValueType.UNIT_SPEC,
                    ast_root=unit_ast,
                    canonical_sexpr=unit_ast.to_sexpr(),
                    structural_hash=compute_structural_hash(unit_ast),
                    operator_signature=["UnitSpec"],
                    assumptions=["real"],
                    assumption_origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                    units=l2.units,
                    quantity=l2.quantity,
                    provenance=provenance,
                    parse_confidence=0.96,
                    diagnostic=ParseDiagnosticCategory.VALID_PARSED,
                    parse_ok=True,
                    sympy_obj_repr=unit_ast.to_sexpr(),
                ),
                warnings=all_warnings,
                conf_cap=l1.evidence_confidence_cap,
                quantity=l2.quantity,
            )

    # Pre-diagnostic corruption / truncation check on Layer-1 unwrapped payload
    pre_diag = classify_input_corruption_or_artifact(l1.unwrapped_latex)
    cleaned_body, domain_str, sig_domain_str, inline_domain_str, codomain_str, units = (
        _extract_signature_domain_codomain_units(
            raw,
            pre_normalized=l2.normalized_latex,
            pre_units=l2.units,
        )
    )

    if pre_diag is not None:
        cat, detail = pre_diag
        return _finalize_ir(
            CanonicalMathIR(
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
            ),
            warnings=all_warnings,
            conf_cap=0.0,
            quantity=l2.quantity,
        )

    try:
        hyp_ir = _try_structured_hyp_or_table(cleaned_body, raw, provenance, domain_str, units)
        if hyp_ir is not None:
            return _finalize_ir(hyp_ir, warnings=all_warnings, conf_cap=l1.evidence_confidence_cap, quantity=l2.quantity)

        has_complex_cue = bool(
            r"\overline" in raw
            or r"\mathbb{C}" in raw
            or r"\mathbb{c}" in raw.lower()
            or re.search(r"\\arg\b|\\?cis\b|\\?Re\(|\\?Im\(", raw)
        )
        has_order_or_real = bool(
            domain_str
            or re.search(r"<=|>=|\\le|\\ge|\\begin\{cases\}|<|>", l1.unwrapped_latex)
            or (real_vars is True)
        )
        eff_real = False if (real_vars is False or has_complex_cue or not has_order_or_real) else True

        # Extract trailing side-constraints (`expr, z_1, z_2 \in \mathbb{C}` / `expr, x > 0` / `rule, R\setminus\{0\}, R^+`)
        constraint_nodes: list[MathASTNode] = []
        side_cond_pairs: list[tuple[str, Any, MathASTNode]] = []
        parse_target = cleaned_body
        clauses = expand_grouped_condition_clauses(_split_top_level_comma_clauses(cleaned_body))
        is_cond_re = re.compile(r"\\in\b|<=|>=|!=|\\le|\\ge|\\ne|\\neq|<|>")
        if len(clauses) >= 2 and all(is_cond_re.search(c) for c in clauses[1:]):
            cand_constraints: list[MathASTNode] = []
            cand_pairs: list[tuple[str, Any, MathASTNode]] = []
            all_c_ok = True
            c_strs: list[str] = []
            for cond_clause in clauses[1:]:
                p_cond = parse_math_expression(cond_clause, real_vars=eff_real)
                if p_cond.parse_ok and p_cond.sympy_obj is not None:
                    c_ast = sympy_to_math_ast(p_cond.sympy_obj)
                    cand_constraints.append(c_ast)
                    cand_pairs.append((cond_clause, p_cond.sympy_obj, c_ast))
                    c_strs.append(cond_clause)
                else:
                    all_c_ok = False
                    break
            if all_c_ok and cand_constraints:
                parse_target = clauses[0]
                constraint_nodes = cand_constraints
                side_cond_pairs = cand_pairs
                joined_c = ", ".join(c_strs)
                domain_str = f"{domain_str}; {joined_c}".strip("; ") if domain_str else joined_c
        elif len(clauses) >= 2 and "=" in clauses[0] and r"\begin{cases}" not in cleaned_body:
            # Rule followed by explicit domain/codomain sets e.g. `f(g(x)) = |x^3|, R \setminus \{0\}, R^+`
            set_cands = [parse_math_expression(c, real_vars=eff_real) for c in clauses[1:]]
            if all(sc.parse_ok and isinstance(sc.sympy_obj, sp.Set) for sc in set_cands):
                parse_target = clauses[0]
                for c_str, sc in zip(clauses[1:], set_cands, strict=True):
                    c_ast = sympy_to_math_ast(sc.sympy_obj)
                    constraint_nodes.append(c_ast)
                    side_cond_pairs.append((c_str, sc.sympy_obj, c_ast))
                joined_c = ", ".join(clauses[1:])
                domain_str = f"{domain_str}; {joined_c}".strip("; ") if domain_str else joined_c

        # Also harvest piecewise `where a, b \in R` parameter side-rows into side_cond_pairs
        if r"\begin{cases}" in parse_target:
            pw_meta = _piecewise_source_with_params(parse_target)
            if pw_meta is not None and pw_meta[2]:
                for raw_pc in pw_meta[2]:
                    for sub_pc in expand_grouped_condition_clauses(["_dummy_", *_split_top_level_comma_clauses(raw_pc)])[1:]:
                        p_pc = parse_math_expression(sub_pc, real_vars=eff_real)
                        if p_pc.parse_ok and p_pc.sympy_obj is not None:
                            pc_ast = sympy_to_math_ast(p_pc.sympy_obj)
                            constraint_nodes.append(pc_ast)
                            side_cond_pairs.append((sub_pc, p_pc.sympy_obj, pc_ast))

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
            if side_cond_pairs:
                sig_ir.constraints.extend(
                    MathConstraint(
                        kind=ConstraintKind.NUMBER_SET_MEMBERSHIP if isinstance(cs, sp.Contains) else ConstraintKind.SIDE_CONDITION,
                        origin=AssumptionOrigin.EXPLICIT,
                        condition_latex=cl,
                        canonical_sexpr=ca.to_sexpr(),
                        variables=sorted(s.name for s in cs.free_symbols) if isinstance(cs, sp.Basic) else [],
                        preserved_in_lowering=True,
                    )
                    for cl, cs, ca in side_cond_pairs
                )
            return _finalize_ir(sig_ir, warnings=all_warnings, conf_cap=l1.evidence_confidence_cap, quantity=l2.quantity)

        prob_ir = _try_structured_prob_or_proof(parse_target_norm, raw, provenance, domain_str, units)
        if prob_ir is not None:
            if constraint_nodes:
                prob_ir.domain_constraints = constraint_nodes
            return _finalize_ir(prob_ir, warnings=all_warnings, conf_cap=l1.evidence_confidence_cap, quantity=l2.quantity)

        if re.search(r"\\(?:ldots|dots|cdots)\b", parse_target_norm):
            m_ell = re.match(
                r"^(.+?)\s*\+\s*\\(?:ldots|dots|cdots)\s*\+\s*([^=]+?)(?:\s*=\s*(.+))?$",
                parse_target_norm,
            )
            if m_ell:
                head_s, tail_s, rhs_s = m_ell.group(1).strip(), m_ell.group(2).strip(), m_ell.group(3)
                head_terms = [t.strip() for t in head_s.split("+") if t.strip()]
                p_head = [parse_math_expression(ht, real_vars=eff_real) for ht in head_terms[:3]]
                p_tail = parse_math_expression(tail_s, real_vars=eff_real)
                p_rhs = parse_math_expression(rhs_s.strip(), real_vars=eff_real) if rhs_s else None
                if (
                    p_head
                    and all(ph.parse_ok and ph.sympy_obj is not None for ph in p_head)
                    and p_tail.parse_ok
                    and p_tail.sympy_obj is not None
                    and (p_rhs is None or (p_rhs.parse_ok and p_rhs.sympy_obj is not None))
                ):
                    ser_node = MathASTNode(
                        op="EllipsisSeries",
                        args=[
                            *(sympy_to_math_ast(ph.sympy_obj) for ph in p_head),
                            sympy_to_math_ast(p_tail.sympy_obj),
                        ],
                    )
                    ast_root = (
                        MathASTNode(op="Eq", args=[ser_node, sympy_to_math_ast(p_rhs.sympy_obj)])
                        if p_rhs is not None
                        else ser_node
                    )
                    all_v = sorted({*p_tail.variables, *(v for ph in p_head for v in ph.variables), *(p_rhs.variables if p_rhs else [])})
                    return _finalize_ir(
                        CanonicalMathIR(
                            raw_input=raw,
                            source_format=source_format,
                            cleaned_latex=cleaned_body,
                            kind=MathObjectKind.SEQUENCE_RECURRENCE,
                            value_type=MathValueType.EQUATION if p_rhs is not None else MathValueType.SCALAR,
                            ast_root=ast_root,
                            canonical_sexpr=ast_root.to_sexpr(),
                            structural_hash=compute_structural_hash(ast_root),
                            operator_signature=["EllipsisSeries", *(p_tail.operator_signature[:6])],
                            variables=all_v,
                            assumptions=["integer"] if "n" in all_v else ["real"],
                            assumption_origin=AssumptionOrigin.INFERRED_FROM_OPERATOR,
                            domain_str=domain_str,
                            units=units,
                            provenance=provenance,
                            parse_confidence=0.92,
                            diagnostic=ParseDiagnosticCategory.VALID_PARSED,
                            parse_ok=True,
                            sympy_obj_repr=ast_root.to_sexpr(),
                            metadata={"series_ellipsis": True},
                        ),
                        warnings=all_warnings,
                        conf_cap=l1.evidence_confidence_cap,
                        quantity=l2.quantity,
                    )

        pm = parse_math_expression(parse_target_norm, real_vars=eff_real)
    except UnsafeMathInputError as exc:
        return _finalize_ir(
            CanonicalMathIR(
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
            ),
            warnings=all_warnings,
            conf_cap=0.0,
            quantity=l2.quantity,
        )

    if not pm.parse_ok or pm.sympy_obj is None:
        err_l = (pm.error or "").lower()
        if "syntax" in err_l or "eof" in err_l or "bracket" in err_l:
            cat = ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX
        else:
            cat = ParseDiagnosticCategory.SEMANTIC_LOWERING_ERROR
        return _finalize_ir(
            CanonicalMathIR(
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
            ),
            warnings=all_warnings,
            conf_cap=0.0,
            quantity=l2.quantity,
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

    all_vars = sorted(set(pm.variables) | {s.name for _, cs, _ in side_cond_pairs if isinstance(cs, sp.Basic) for s in cs.free_symbols})
    constraints = _extract_all_math_constraints(
        parse_target=parse_target_norm,
        sig_domain_str=sig_domain_str,
        inline_domain_str=inline_domain_str,
        side_cond_pairs=side_cond_pairs,
        sympy_obj=pm.sympy_obj,
        ast_root=ast_root,
        pm_vars=all_vars,
        eff_real=eff_real,
        has_complex_cue=has_complex_cue,
    )
    all_vars = sorted(set(all_vars) | {name for c in constraints for name in c.variables})
    assumptions, a_origin, bound_vars, v_bindings = _collect_bindings_and_assumptions(
        raw, domain_str, constraint_nodes, constraints, pm.sympy_obj, ast_root, all_vars, real_vars
    )
    num_prec = "approximate_relation" if is_approx else (
        "mixed_decimal" if re.search(r"\d+\.\d+", parse_target) else "exact_symbolic"
    )
    meta: dict[str, Any] = {"sympy_input_expr": pm.normalized_expr}
    if codomain_str:
        meta["codomain_str"] = codomain_str
    if is_continuation:
        meta["continuation_fragment"] = True
    if any(not c.preserved_in_lowering for c in constraints):
        meta["has_cancelled_prelowering_constraints"] = True

    if side_cond_pairs:
        meta["constrained_body_latex"] = parse_target_norm
    try:
        sympy_repr_val = str(pm.sympy_obj)
    except Exception:
        try:
            sympy_repr_val = sp.sstr(pm.sympy_obj, order="none")
        except Exception:
            sympy_repr_val = ast_root.to_sexpr()
    return _finalize_ir(
        CanonicalMathIR(
            raw_input=raw,
            source_format=source_format,
            cleaned_latex=cleaned_body,
            kind=kind,
            value_type=vtype,
            ast_root=ast_root,
            canonical_sexpr=ast_root.to_sexpr(),
            structural_hash=compute_structural_hash(ast_root),
            operator_signature=pm.operator_signature,
            variables=all_vars,
            defined_symbols=defined_syms,
            assumptions=assumptions,
            assumption_origin=a_origin,
            bound_variables=bound_vars,
            variable_bindings=v_bindings,
            numeric_precision=num_prec,
            domain_str=domain_str,
            domain_constraints=constraint_nodes,
            constraints=constraints,
            units=units,
            provenance=provenance,
            parse_confidence=0.98 if kind != MathObjectKind.PARAMETRIC_GEOMETRIC_OBJ else 0.92,
            diagnostic=ParseDiagnosticCategory.VALID_PARSED,
            parse_ok=True,
            sympy_obj_repr=sympy_repr_val,
            metadata=meta,
        ),
        warnings=all_warnings,
        conf_cap=l1.evidence_confidence_cap,
        quantity=l2.quantity,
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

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
    extract_latex_blocks,
    parse_math_expression,
)
from mie.math_semantic.diagnostics import classify_input_corruption_or_artifact
from mie.math_semantic.ir import (
    CanonicalMathIR,
    MathASTNode,
    MathObjectKind,
    ParseDiagnosticCategory,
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
        if obj.has(sp.I):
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


def _extract_domain_and_units(raw: str) -> tuple[str, str, str]:
    """Extract VCE function mapping signature (`f: D -> R, rule`), trailing domain, and units cleanly."""
    s = raw.strip()
    for dl, dr in [(r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")]:
        if s.startswith(dl) and s.endswith(dr):
            s = s[len(dl) : len(s) - len(dr)].strip()
            break

    units = ""
    if re.search(r"\^\{\s*\\circ\s*\}\s*(?:\\mathrm\{)?C\}?", s):
        units = "degC"
    elif re.search(r"\^\{\s*\\circ\s*\}", s):
        units = "deg"

    domain_str = ""
    # Match function mapping e.g. `f: [0, \infty) \to R, f(x) = ...`
    sig_m = re.match(
        r"^([A-Za-z])\s*:\s*(.+?)\s*(?:\\to|\\rightarrow|->)\s*(?:\\mathbb\{R\}(?:\^\{?[+\-]?\}?)?|R)\s*[,;]\s*(.+)$",
        s,
    )
    if sig_m:
        domain_str = sig_m.group(2).strip()
        s = sig_m.group(3).strip()
    return s, domain_str, units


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

    # Probability event Pr(A | B) or Pr(X >= 2)
    m_pr = re.search(r"\\?(?:Pr|P)\s*\(\s*(.+?)\s*\)\s*(?:=\s*([^,]+))?$", cleaned)
    if m_pr:
        inside = m_pr.group(1).strip()
        cond_split = re.split(r"\\mid|\|", inside, maxsplit=1)
        if len(cond_split) == 2:
            ev = parse_math_expression(cond_split[0].strip())
            giv = parse_math_expression(cond_split[1].strip())
            ast_node = MathASTNode(
                op="ProbGiven",
                args=[
                    sympy_to_math_ast(ev.sympy_obj) if ev.parse_ok else MathASTNode(op="Event", value=cond_split[0].strip()),
                    sympy_to_math_ast(giv.sympy_obj) if giv.parse_ok else MathASTNode(op="Event", value=cond_split[1].strip()),
                ],
            )
        else:
            ev = parse_math_expression(inside)
            ast_node = MathASTNode(
                op="Prob",
                args=[sympy_to_math_ast(ev.sympy_obj) if ev.parse_ok else MathASTNode(op="Event", value=inside)],
            )
        return CanonicalMathIR(
            raw_input=raw,
            cleaned_latex=cleaned,
            kind=MathObjectKind.PROBABILITY_STAT_OBJ,
            ast_root=ast_node,
            canonical_sexpr=ast_node.to_sexpr(),
            structural_hash=compute_structural_hash(ast_node),
            operator_signature=["Prob", ast_node.op],
            variables=ev.variables if ev.parse_ok else ["X"],
            domain_str=domain_str,
            units=units,
            provenance=provenance,
            parse_confidence=0.95,
            diagnostic=ParseDiagnosticCategory.VALID_PARSED,
            parse_ok=True,
            sympy_obj_repr=ast_node.to_sexpr(),
        )
    return None


def parse_to_canonical_ir(
    raw: str,
    *,
    provenance: str = "unknown",
    source_format: str = "latex",
    real_vars: bool = True,
) -> CanonicalMathIR:
    """Convert raw mathematical input into CanonicalMathIR with root-cause diagnostics on failure."""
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
        # Try specialized VCE probability / distribution patterns first
        prob_ir = _try_structured_prob_or_proof(cleaned_body, raw, provenance, domain_str, units)
        if prob_ir is not None:
            return prob_ir

        pm = parse_math_expression(cleaned_body, real_vars=real_vars)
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
            cleaned_latex=pm.normalized_expr or cleaned_body,
            provenance=provenance,
            domain_str=domain_str,
            units=units,
            parse_confidence=0.0,
            diagnostic=cat,
            diagnostic_detail=pm.error or "lowering_failed",
            parse_ok=False,
        )

    ast_root = sympy_to_math_ast(pm.sympy_obj)
    kind = _infer_kind(raw, pm.sympy_obj)
    defined_syms: list[str] = []
    if isinstance(pm.sympy_obj, sp.Eq) and isinstance(pm.sympy_obj.lhs, (sp.Symbol, AppliedUndef)):
        defined_syms.append(str(pm.sympy_obj.lhs))

    return CanonicalMathIR(
        raw_input=raw,
        source_format=source_format,
        cleaned_latex=pm.normalized_expr,
        kind=kind,
        ast_root=ast_root,
        canonical_sexpr=ast_root.to_sexpr(),
        structural_hash=compute_structural_hash(ast_root),
        operator_signature=pm.operator_signature,
        variables=pm.variables,
        defined_symbols=defined_syms,
        assumptions=["real" if real_vars else "complex"],
        domain_str=domain_str,
        units=units,
        provenance=provenance,
        parse_confidence=0.98 if kind != MathObjectKind.PARAMETRIC_GEOMETRIC_OBJ else 0.92,
        diagnostic=ParseDiagnosticCategory.VALID_PARSED,
        parse_ok=True,
        sympy_obj_repr=str(pm.sympy_obj),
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

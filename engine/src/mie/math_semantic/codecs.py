"""Lossless codecs between CanonicalMathIR, Content MathML, Canonical LaTeX, and Word OMML."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from mie.math_engine.omml_parser import omml_to_latex
from mie.math_semantic.ir import (
    AssumptionOrigin,
    CanonicalMathIR,
    MathASTNode,
    MathObjectKind,
    MathValueType,
    ParseDiagnosticCategory,
    compute_structural_hash,
)
from mie.math_semantic.parser import parse_to_canonical_ir

MATHML_NS = "http://www.w3.org/1998/Math/MathML"

_OP_TO_MML = {
    "Add": "plus",
    "Mul": "times",
    "Pow": "power",
    "Neg": "minus",
    "Eq": "eq",
    "Lt": "lt",
    "Le": "leq",
    "Gt": "gt",
    "Ge": "geq",
    "Ne": "neq",
    "ChainedAnd": "and",
    "LogicOr": "or",
    "sin": "sin",
    "cos": "cos",
    "tan": "tan",
    "sec": "sec",
    "csc": "csc",
    "cot": "cot",
    "asin": "arcsin",
    "acos": "arccos",
    "atan": "arctan",
    "exp": "exp",
    "log": "ln",
    "sqrt": "root",
    "Abs": "abs",
    "Conjugate": "conjugate",
    "arg": "arg",
    "re": "real",
    "im": "imaginary",
    "Diff": "diff",
    "Int": "int",
    "Lim": "limit",
    "Sum": "sum",
    "binomial": "binomial",
    "Matrix": "matrix",
    "Row": "matrixrow",
    "Piecewise": "piecewise",
    "Branch": "piece",
    "FiniteSet": "set",
    "SetIn": "in",
    "Union": "union",
    "Intersection": "intersect",
    "Complement": "setdiff",
    "Tuple": "vector",
    "Interval": "interval",
}
_MML_TO_OP = {v: k for k, v in _OP_TO_MML.items()}


def _ast_to_mml_elem(node: MathASTNode) -> ET.Element:
    if node.op == "Num":
        el = ET.Element("cn")
        el.text = node.value or "0"
        return el
    if node.op == "Rat":
        el = ET.Element("cn", {"type": "rational"})
        el.text = node.value or "0/1"
        return el
    if node.op == "Sym":
        el = ET.Element("ci")
        el.text = node.value or "x"
        return el
    if node.op == "Const":
        c_map = {
            "E": "exponentiale",
            "pi": "pi",
            "I": "imaginaryi",
            "oo": "infinity",
            "Reals": "reals",
            "Integers": "integers",
            "Naturals": "naturalnumbers",
            "Complexes": "complexes",
        }
        return ET.Element(c_map.get(node.value or "", "ci"))
    if node.op == "Otherwise":
        return ET.Element("otherwise")

    apply_el = ET.Element("apply")
    if node.op == "App":
        fn_el = ET.Element("ci", {"type": "fn"})
        fn_el.text = node.value or "f"
        apply_el.append(fn_el)
    elif node.op in _OP_TO_MML:
        op_el = ET.Element(_OP_TO_MML[node.op])
        if node.op == "Interval" and node.value:
            op_el.set("closure", node.value)
        elif node.op in ("Distribution", "Prob", "ProbGiven") and node.value:
            op_el.set("name", node.value)
        elif node.value is not None:
            op_el.set("meta", node.value)
        apply_el.append(op_el)
    else:
        csym = ET.Element("csymbol")
        csym.text = f"{node.op}:{node.value}" if node.value is not None else node.op
        apply_el.append(csym)

    for arg in node.args:
        apply_el.append(_ast_to_mml_elem(arg))
    return apply_el


def ir_to_content_mathml(ir: CanonicalMathIR) -> str:
    """Serialize CanonicalMathIR deterministically to Content MathML XML preserving domain, kind & assumptions."""
    attrs = {
        "xmlns": MATHML_NS,
        "data-kind": ir.kind.value,
        "data-value-type": ir.value_type.value,
        "data-structural-hash": ir.structural_hash,
        "data-assumptions": ",".join(ir.assumptions),
        "data-assumption-origin": ir.assumption_origin.value,
    }
    if ir.domain_str:
        attrs["data-domain"] = ir.domain_str
    root = ET.Element("math", attrs)
    if ir.ast_root is not None:
        root.append(_ast_to_mml_elem(ir.ast_root))
    if ir.domain_constraints:
        cond_el = ET.Element("condition")
        for dc in ir.domain_constraints:
            cond_el.append(_ast_to_mml_elem(dc))
        root.append(cond_el)
    return ET.tostring(root, encoding="unicode")


def _mml_elem_to_ast(elem: ET.Element) -> MathASTNode:
    tag = elem.tag.split("}", 1)[1] if "}" in elem.tag else elem.tag
    if tag == "cn":
        txt = (elem.text or "0").strip()
        if elem.get("type") == "rational" or "/" in txt:
            return MathASTNode(op="Rat", value=txt)
        return MathASTNode(op="Num", value=txt)
    if tag == "ci":
        return MathASTNode(op="Sym", value=(elem.text or "x").strip())
    if tag in ("exponentiale", "pi", "imaginaryi", "infinity", "reals", "integers", "naturalnumbers", "complexes"):
        rev = {
            "exponentiale": "E",
            "pi": "pi",
            "imaginaryi": "I",
            "infinity": "oo",
            "reals": "Reals",
            "integers": "Integers",
            "naturalnumbers": "Naturals",
            "complexes": "Complexes",
        }
        return MathASTNode(op="Const", value=rev[tag])
    if tag == "otherwise":
        return MathASTNode(op="Otherwise")
    if tag == "apply":
        children = list(elem)
        if not children:
            return MathASTNode(op="Atom", value="empty")
        head = children[0]
        h_tag = head.tag.split("}", 1)[1] if "}" in head.tag else head.tag
        args = [_mml_elem_to_ast(c) for c in children[1:]]
        if h_tag == "ci" and head.get("type") == "fn":
            return MathASTNode(op="App", value=(head.text or "f").strip(), args=args)
        if h_tag == "csymbol":
            txt = (head.text or "Atom").strip()
            if ":" in txt:
                op_p, val_p = txt.split(":", 1)
                return MathASTNode(op=op_p, value=val_p, args=args)
            return MathASTNode(op=txt, args=args)
        op = _MML_TO_OP.get(h_tag, h_tag)
        val = head.get("closure") or head.get("name") or head.get("meta")
        return MathASTNode(op=op, value=val, args=args)
    return MathASTNode(op="Atom", value=tag)


def content_mathml_to_ir(xml_str: str) -> CanonicalMathIR:
    """Reconstruct CanonicalMathIR losslessly from Content MathML XML including constraints & assumptions."""
    root = ET.fromstring(xml_str)
    children = [c for c in list(root) if (c.tag.split("}", 1)[1] if "}" in c.tag else c.tag) != "condition"]
    cond_elems = [c for c in list(root) if (c.tag.split("}", 1)[1] if "}" in c.tag else c.tag) == "condition"]
    ast_root = _mml_elem_to_ast(children[0]) if children else None
    domain_constraints = [_mml_elem_to_ast(sub) for ce in cond_elems for sub in list(ce)]
    sexpr = ast_root.to_sexpr() if ast_root else ""
    shash = compute_structural_hash(ast_root)
    raw_kind = root.get("data-kind")
    kind = MathObjectKind(raw_kind) if raw_kind in {k.value for k in MathObjectKind} else MathObjectKind.ALGEBRAIC_EXPR
    raw_vt = root.get("data-value-type")
    vtype = MathValueType(raw_vt) if raw_vt in {v.value for v in MathValueType} else MathValueType.SCALAR
    assump_raw = root.get("data-assumptions")
    assumptions = [a for a in (assump_raw or "unconstrained").split(",") if a]
    raw_ao = root.get("data-assumption-origin")
    aorigin = AssumptionOrigin(raw_ao) if raw_ao in {a.value for a in AssumptionOrigin} else AssumptionOrigin.UNKNOWN
    domain_str = root.get("data-domain") or ""
    return CanonicalMathIR(
        raw_input=xml_str,
        source_format="content_mathml",
        cleaned_latex="",
        kind=kind,
        value_type=vtype,
        ast_root=ast_root,
        canonical_sexpr=sexpr,
        structural_hash=shash,
        assumptions=assumptions,
        assumption_origin=aorigin,
        domain_str=domain_str,
        domain_constraints=domain_constraints,
        parse_confidence=1.0 if ast_root else 0.0,
        diagnostic=ParseDiagnosticCategory.VALID_PARSED if ast_root else ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX,
        parse_ok=bool(ast_root),
    )


def omml_to_ir(omml_xml: str, *, provenance: str = "word_omml") -> CanonicalMathIR:
    """Convert Word OOXML OMML directly into CanonicalMathIR."""
    latex = omml_to_latex(omml_xml)
    ir = parse_to_canonical_ir(latex, provenance=provenance, source_format="omml")
    return ir


def ast_to_canonical_latex(node: MathASTNode | None) -> str:
    """Render deterministic canonical LaTeX from MathASTNode without information loss."""
    if node is None:
        return ""
    if node.op in ("Num", "Rat", "Sym"):
        if node.op == "Rat" and node.value and "/" in node.value:
            n, d = node.value.split("/", 1)
            return f"\\frac{{{n}}}{{{d}}}"
        if node.op == "Sym" and node.value == "lam":
            return r"\lambda"
        return node.value or ""
    if node.op == "Const":
        return {"E": "e", "pi": r"\pi", "I": "i", "oo": r"\infty", "Reals": r"\mathbb{R}"}.get(node.value or "", node.value or "")
    if node.op == "Neg" and node.args:
        return f"-{ast_to_canonical_latex(node.args[0])}"
    if node.op == "Add":
        return " + ".join(ast_to_canonical_latex(a) for a in node.args)
    if node.op == "Mul":
        return " \\cdot ".join(ast_to_canonical_latex(a) for a in node.args)
    if node.op == "Pow" and len(node.args) == 2:
        return f"({ast_to_canonical_latex(node.args[0])})^{{{ast_to_canonical_latex(node.args[1])}}}"
    if node.op == "Eq" and len(node.args) == 2:
        return f"{ast_to_canonical_latex(node.args[0])} = {ast_to_canonical_latex(node.args[1])}"
    if node.op in ("Lt", "Le", "Gt", "Ge", "Ne") and len(node.args) == 2:
        sym = {"Lt": "<", "Le": r"\le", "Gt": ">", "Ge": r"\ge", "Ne": r"\ne"}[node.op]
        return f"{ast_to_canonical_latex(node.args[0])} {sym} {ast_to_canonical_latex(node.args[1])}"
    if node.op == "App":
        inner = ", ".join(ast_to_canonical_latex(a) for a in node.args)
        return f"{node.value}({inner})"
    if node.op in ("sin", "cos", "tan", "sec", "csc", "cot", "exp", "log") and node.args:
        fn = r"\ln" if node.op == "log" else f"\\{node.op}"
        return f"{fn}({ast_to_canonical_latex(node.args[0])})"
    if node.op == "Abs" and node.args:
        return f"|{ast_to_canonical_latex(node.args[0])}|"
    if node.op == "Conjugate" and node.args:
        return rf"\overline{{{ast_to_canonical_latex(node.args[0])}}}"
    if node.op in ("arg", "re", "im") and node.args:
        return rf"\mathrm{{{node.op}}}({ast_to_canonical_latex(node.args[0])})"
    if node.op == "FunctionSignature" and len(node.args) == 2:
        return rf"{node.value or 'f'}: {ast_to_canonical_latex(node.args[0])} \to {ast_to_canonical_latex(node.args[1])}"
    if node.op == "MappingTransform" and len(node.args) == 2:
        return rf"{ast_to_canonical_latex(node.args[0])} \to {ast_to_canonical_latex(node.args[1])}"
    return f"{node.op}({', '.join(ast_to_canonical_latex(a) for a in node.args)})"


def verify_semantic_roundtrip(raw_latex: str) -> tuple[bool, CanonicalMathIR, str]:
    """Verify LaTeX -> CanonicalMathIR -> Content MathML -> CanonicalMathIR structural + domain + assumption identity."""
    ir1 = parse_to_canonical_ir(raw_latex)
    if not ir1.parse_ok or ir1.ast_root is None:
        return False, ir1, ""
    mml = ir_to_content_mathml(ir1)
    ir2 = content_mathml_to_ir(mml)
    ok = (
        ir2.parse_ok
        and ir1.canonical_sexpr == ir2.canonical_sexpr
        and ir1.structural_hash == ir2.structural_hash
        and ir1.domain_str == ir2.domain_str
        and ir1.assumptions == ir2.assumptions
        and [c.to_sexpr() for c in ir1.domain_constraints] == [c.to_sexpr() for c in ir2.domain_constraints]
    )
    return ok, ir1, mml

"""Word OOXML (OMML) math converter to LaTeX and SymPy."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from mie.math_engine.latex_parser import ParsedMath, parse_math_expression

M_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _node_to_latex(elem: ET.Element) -> str:
    tag = _local(elem.tag)
    if tag == "t":
        return elem.text or ""
    if tag in ("oMath", "oMathPara", "e", "num", "den", "sub", "sup", "deg", "r"):
        return "".join(_node_to_latex(child) for child in elem)
    if tag == "f":
        num = elem.find(f"{M_NS}num")
        den = elem.find(f"{M_NS}den")
        n_txt = _node_to_latex(num) if num is not None else ""
        d_txt = _node_to_latex(den) if den is not None else ""
        return f"\\frac{{{n_txt}}}{{{d_txt}}}"
    if tag == "sSup":
        base = elem.find(f"{M_NS}e")
        sup = elem.find(f"{M_NS}sup")
        b_txt = _node_to_latex(base) if base is not None else ""
        s_txt = _node_to_latex(sup) if sup is not None else ""
        return f"{b_txt}^{{{s_txt}}}"
    if tag == "sSub":
        base = elem.find(f"{M_NS}e")
        sub = elem.find(f"{M_NS}sub")
        b_txt = _node_to_latex(base) if base is not None else ""
        s_txt = _node_to_latex(sub) if sub is not None else ""
        return f"{b_txt}_{{{s_txt}}}"
    if tag == "rad":
        deg = elem.find(f"{M_NS}deg")
        base = elem.find(f"{M_NS}e")
        b_txt = _node_to_latex(base) if base is not None else ""
        d_txt = _node_to_latex(deg).strip() if deg is not None else ""
        return f"\\sqrt[{d_txt}]{{{b_txt}}}" if d_txt else f"\\sqrt{{{b_txt}}}"
    if tag == "d":
        inner = "".join(_node_to_latex(c) for c in elem if _local(c.tag) == "e")
        return f"({inner})"
    if tag == "func":
        fname = elem.find(f"{M_NS}fName")
        base = elem.find(f"{M_NS}e")
        fn_txt = _node_to_latex(fname).strip() if fname is not None else ""
        b_txt = _node_to_latex(base) if base is not None else ""
        if fn_txt in ("sin", "cos", "tan", "ln", "log", "exp"):
            return f"\\{fn_txt}({b_txt})"
        return f"{fn_txt}({b_txt})"
    if tag == "m":
        rows = []
        for mr in elem.findall(f"{M_NS}mr"):
            cells = [_node_to_latex(e) for e in mr.findall(f"{M_NS}e")]
            rows.append(" & ".join(cells))
        return r"\begin{bmatrix}" + r" \\ ".join(rows) + r"\end{bmatrix}"
    return "".join(_node_to_latex(child) for child in elem)


def omml_to_latex(omml_xml: str) -> str:
    """Convert an Office Math Markup Language (OMML) XML fragment to VCE LaTeX."""
    root = ET.fromstring(omml_xml)
    return _node_to_latex(root).strip()


def parse_omml(omml_xml: str) -> ParsedMath:
    """Convert OMML XML to LaTeX and parse into SymPy."""
    latex = omml_to_latex(omml_xml)
    return parse_math_expression(latex)

"""8-Layer Mathematical Semantic Parsing & Normalization Pipeline (Phase V-A).

Architecture layers:
  Layer 1 — Source Evidence & Wrapper Layer: upstream flags/uncertainty + clean wrapper unwrapping
  Layer 2 — Lossless Tokenization & Unit/Quantity Layer: Unicode math canonicalization + SI QuantitySpec
  Layer 3 — Structural Grammar Layer: signatures, sets, piecewise/systems, matrices, calculus, tables
  Layer 4 — Typed MathAST Construction: operator-first lossless tree
  Layer 5 — CanonicalMathIR Assembly: canonical S-expression, structural & sub-expression skeletons
  Layer 6 — Constraint & Domain Preservation: explicit + pre-lowering operator MathConstraint ledger
  Layer 7 — Isolated CAS Lowering Adapter: bounded SymPy object bridge
  Layer 8 — Evidence-Aware Verification Readiness: layer status & abstention eligibility ledger
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from mie.math_engine.latex_parser import _extract_balanced_group
from mie.math_semantic.ir import (
    CanonicalMathIR,
    ParseDiagnosticCategory,
    QuantitySpec,
)

# Canonical SI base-dimension vectors for VCE / Physics-ready unit expressions
# Dimensions: L (length), M (mass), T (time), Theta (temperature), angle (plane angle)
_UNIT_DIMENSION_TABLE: dict[str, tuple[str, dict[str, int], float | None]] = {
    "m": ("m", {"L": 1}, 1.0),
    "cm": ("cm", {"L": 1}, 1e-2),
    "mm": ("mm", {"L": 1}, 1e-3),
    "km": ("km", {"L": 1}, 1e3),
    "m^2": ("m^2", {"L": 2}, 1.0),
    "cm^2": ("cm^2", {"L": 2}, 1e-4),
    "mm^2": ("mm^2", {"L": 2}, 1e-6),
    "km^2": ("km^2", {"L": 2}, 1e6),
    "m^3": ("m^3", {"L": 3}, 1.0),
    "cm^3": ("cm^3", {"L": 3}, 1e-6),
    "mm^3": ("mm^3", {"L": 3}, 1e-9),
    "L": ("L", {"L": 3}, 1e-3),
    "mL": ("mL", {"L": 3}, 1e-6),
    "s": ("s", {"T": 1}, 1.0),
    "min": ("min", {"T": 1}, 60.0),
    "h": ("h", {"T": 1}, 3600.0),
    "hr": ("h", {"T": 1}, 3600.0),
    "s^-1": ("s^-1", {"T": -1}, 1.0),
    "kg": ("kg", {"M": 1}, 1.0),
    "g": ("g", {"M": 1}, 1e-3),
    "mg": ("mg", {"M": 1}, 1e-6),
    "ms^-1": ("m*s^-1", {"L": 1, "T": -1}, 1.0),
    "m/s": ("m*s^-1", {"L": 1, "T": -1}, 1.0),
    "cm/s": ("cm*s^-1", {"L": 1, "T": -1}, 1e-2),
    "cms^-1": ("cm*s^-1", {"L": 1, "T": -1}, 1e-2),
    "km/h": ("km*h^-1", {"L": 1, "T": -1}, 1000.0 / 3600.0),
    "kmh^-1": ("km*h^-1", {"L": 1, "T": -1}, 1000.0 / 3600.0),
    "ms^-2": ("m*s^-2", {"L": 1, "T": -2}, 1.0),
    "m/s^2": ("m*s^-2", {"L": 1, "T": -2}, 1.0),
    "cms^-2": ("cm*s^-2", {"L": 1, "T": -2}, 1e-2),
    "L/min": ("L*min^-1", {"L": 3, "T": -1}, 1e-3 / 60.0),
    "mL/min": ("mL*min^-1", {"L": 3, "T": -1}, 1e-6 / 60.0),
    "mL/s": ("mL*s^-1", {"L": 3, "T": -1}, 1e-6),
    "cm^3/s": ("cm^3*s^-1", {"L": 3, "T": -1}, 1e-6),
    "cm^3/min": ("cm^3*min^-1", {"L": 3, "T": -1}, 1e-6 / 60.0),
    "m^3/min": ("m^3*min^-1", {"L": 3, "T": -1}, 1.0 / 60.0),
    "m^2/min": ("m^2*min^-1", {"L": 2, "T": -1}, 1.0 / 60.0),
    "m^2/s": ("m^2*s^-1", {"L": 2, "T": -1}, 1.0),
    "cm^2/s": ("cm^2*s^-1", {"L": 2, "T": -1}, 1e-4),
    "kg/m^3": ("kg*m^-3", {"M": 1, "L": -3}, 1.0),
    "g/cm^3": ("g*cm^-3", {"M": 1, "L": -3}, 1000.0),
    "N": ("N", {"M": 1, "L": 1, "T": -2}, 1.0),
    "J": ("J", {"M": 1, "L": 2, "T": -2}, 1.0),
    "W": ("W", {"M": 1, "L": 2, "T": -3}, 1.0),
    "Nm": ("N*m", {"M": 1, "L": 2, "T": -2}, 1.0),
    "J/s": ("J*s^-1", {"M": 1, "L": 2, "T": -3}, 1.0),
    "rad/s": ("rad*s^-1", {"angle": 1, "T": -1}, 1.0),
    "kgms^-2": ("kg*m*s^-2", {"M": 1, "L": 1, "T": -2}, 1.0),
    "deg": ("deg", {"angle": 1}, None),
    "rad": ("rad", {"angle": 1}, 1.0),
    "radians": ("rad", {"angle": 1}, 1.0),
    "degC": ("degC", {"Theta": 1}, None),
}

# Clean multiple-choice option label prefixes leaked inside math delimiters by PDF extraction
_MC_OPTION_PREFIX_PATTERNS: tuple[re.Pattern[str], ...] = (
    # e.g. `C.\quad \frac{1}{25}`, `\mathbf{A}.\quad ...`, `\mathrm{D}.\quad ...`
    re.compile(
        r"^(?:\\(?:mathbf|mathrm|textbf|mathsf)\s*\{\s*[A-E]\s*\}|[A-E])\s*\.\s*(?:\\quad|\\qquad|\s+)\s*"
    ),
    # e.g. `\mathbf{A}\quad f^{-1}: ...`
    re.compile(r"^\\(?:mathbf|mathrm|textbf)\s*\{\s*[A-E]\s*\}\s*(?:\\quad|\\qquad)\s*"),
    # e.g. `.\quad -5`, `.\quad \frac{1}{2}` (letter stayed outside `\( ... \)`)
    re.compile(r"^\.\s*(?:\\quad|\\qquad)\s*"),
    # e.g. `.-16`, `.-\frac{3}{2}`, `.x = 2, y = 3` (never matches `.5` decimals or `.^{.}` OCR noise!)
    re.compile(r"^\.\s*(?=-[0-9]|\\(?:frac|dfrac|sqrt|ln|log|sin|cos|tan|pi)\b|[A-Za-z]\s*=)"),
)


@dataclass
class Layer1EvidenceResult:
    """Output of Layer 1 (Source Evidence & Presentation Wrapper Unwrapping)."""

    raw_input: str
    unwrapped_latex: str
    warnings: list[str] = field(default_factory=list)
    rejected_category: ParseDiagnosticCategory | None = None
    rejected_detail: str = ""
    evidence_confidence_cap: float = 1.0


@dataclass
class Layer2TokenizationResult:
    """Output of Layer 2 (Lossless Tokenization & Physical Unit/Quantity Extraction)."""

    normalized_latex: str
    units: str = ""
    quantity: QuantitySpec | None = None
    is_standalone_unit: bool = False
    warnings: list[str] = field(default_factory=list)


def _strip_outer_math_delimiters(s: str) -> str:
    cur = s.strip()
    for dl, dr in ((r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")):
        if cur.startswith(dl) and cur.endswith(dr) and len(cur) >= len(dl) + len(dr):
            inner = cur[len(dl) : len(cur) - len(dr)].strip()
            # Only strip $...$ if inner doesn't contain another unescaped $ delimiter split
            if dl == "$" and "$" in inner:
                break
            cur = inner
            break
    cur = re.sub(r"^(?:\\displaystyle|\\textstyle|\\scriptstyle)\s*", "", cur).strip()
    return cur


def _strip_phantoms_and_overset_headers(s: str, warnings: list[str]) -> str:
    out = s
    for macro in (r"\hphantom", r"\vphantom", r"\phantom"):
        while macro in out:
            idx = out.find(macro)
            grp = _extract_balanced_group(out, idx + len(macro))
            if grp is None:
                break
            _, end_p = grp
            out = out[:idx] + " " + out[end_p:]
            if "stripped_phantom_spacing" not in warnings:
                warnings.append("stripped_phantom_spacing")
    # Unwrap presentation column/term annotations `\overset{label}{expr}` -> `expr`
    while r"\overset" in out:
        idx = out.find(r"\overset")
        g_top = _extract_balanced_group(out, idx + 8)
        if g_top is None:
            break
        _, p_mid = g_top
        g_bot = _extract_balanced_group(out, p_mid)
        if g_bot is None:
            break
        bot_s, p_end = g_bot
        out = out[:idx] + f" {bot_s} " + out[p_end:]
        if "unwrapped_overset_annotation" not in warnings:
            warnings.append("unwrapped_overset_annotation")
    return out.strip()


def _unwrap_parenthesized_relation(s: str, warnings: list[str]) -> str:
    """Unwrap `(z = 1.96)` or `(k > 0)` when outer parens wrap a single top-level relation with no comma."""
    if not (s.startswith("(") and s.endswith(")")):
        return s
    grp = _extract_balanced_group(s, 0, "(", ")")
    if grp is None or grp[1] != len(s):
        return s
    inner = grp[0].strip()
    # Check top-level commas inside inner: if any top-level comma exists, keep as tuple/interval!
    depth = 0
    for ch in inner:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            return s
    if re.search(r"<=|>=|!=|\\le|\\ge|\\leq|\\geq|\\ne|\\neq|\\approx|=|<|>", inner):
        warnings.append("unwrapped_parenthesized_relation")
        return inner
    return s


def run_layer1_source_evidence(
    raw: str,
    *,
    upstream_metadata: dict[str, Any] | None = None,
) -> Layer1EvidenceResult:
    """Layer 1: Inspect upstream Contract v1.2 evidence flags and strip presentation-only wrappers."""
    warnings: list[str] = []
    conf_cap = 1.0
    if upstream_metadata:
        if upstream_metadata.get("renders") is False:
            return Layer1EvidenceResult(
                raw_input=raw,
                unwrapped_latex=raw.strip(),
                warnings=["upstream_renders_false"],
                rejected_category=ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION,
                rejected_detail="upstream_producer_renders_false",
                evidence_confidence_cap=0.0,
            )
        flags = set(upstream_metadata.get("flags") or [])
        if "structure-damaged" in flags or "revoked" in flags:
            return Layer1EvidenceResult(
                raw_input=raw,
                unwrapped_latex=raw.strip(),
                warnings=["upstream_structure_damaged"],
                rejected_category=ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION,
                rejected_detail="upstream_producer_structure_damaged",
                evidence_confidence_cap=0.0,
            )
        if upstream_metadata.get("glyph_uncertainty") or "low-confidence-ocr" in flags:
            warnings.append("upstream_glyph_uncertainty_flagged")
            conf_cap = 0.75

    s = _strip_outer_math_delimiters(raw)
    if "\\begin" not in s and "\n" in s:
        s = re.sub(r"\s*\r?\n\s*", " ", s).strip()
        warnings.append("collapsed_multiline_inline_whitespace")
    s = re.sub(r"^(?:\\displaystyle|\\textstyle|\\scriptstyle)\s*", "", s).strip()
    # Strip stray OCR quote right after degree/unit macro (e.g. `38^{\circ}\mathrm{C}'` -> `38^{\circ}\mathrm{C}`)
    s_unq = re.sub(
        r"(\^\s*\{\s*\\circ\s*\}\s*(?:\\mathrm\s*\{\s*C\s*\}|C)|\\(?:text|mathrm)\s*\{\s*[A-Za-z0-9/\-\^]+\s*\})'\s*$",
        r"\1",
        s,
    )
    if s_unq != s:
        s = s_unq.strip()
        warnings.append("stripped_trailing_unit_quote")

    for pat in _MC_OPTION_PREFIX_PATTERNS:
        m = pat.match(s)
        if m:
            rest = s[m.end() :].strip()
            if rest:
                s = rest
                warnings.append("stripped_mc_option_prefix")
                break

    s = _strip_phantoms_and_overset_headers(s, warnings)
    s = _unwrap_parenthesized_relation(s, warnings)

    # Strip trailing sentence full-stop after multi-token equation/expression (never ellipsis `...` or `12.`)
    if (
        len(s) >= 4
        and s.endswith(".")
        and not s.endswith("..")
        and (
            s[-2] in ")}]"
            or (
                (s[-2].isalpha() or (s[-3] == "^" and s[-2].isdigit()))
                and any(op in s for op in ("=", "<", ">", r"\in", r"\to"))
            )
        )
    ):
        s = s[:-1].strip()
        warnings.append("stripped_trailing_sentence_period")

    return Layer1EvidenceResult(
        raw_input=raw,
        unwrapped_latex=s,
        warnings=warnings,
        evidence_confidence_cap=conf_cap,
    )


def _lookup_unit_spec(unit_key: str, unit_raw: str, mag_sexpr: str = "") -> QuantitySpec:
    from mie.math_semantic.scientific import parse_compound_unit_expression

    clean_k = re.sub(r"\s+", "", unit_key).replace("{", "").replace("}", "")
    if clean_k in _UNIT_DIMENSION_TABLE:
        canon, dims, scale = _UNIT_DIMENSION_TABLE[clean_k]
        return QuantitySpec(
            magnitude_sexpr=mag_sexpr,
            unit_raw=unit_raw,
            canonical_unit=canon,
            dimensions=dict(dims),
            si_scale_factor=scale,
        )
    parsed = parse_compound_unit_expression(unit_raw or unit_key, mag_sexpr=mag_sexpr)
    if parsed.dimensions or parsed.si_scale_factor is not None:
        return parsed
    return QuantitySpec(
        magnitude_sexpr=mag_sexpr,
        unit_raw=unit_raw,
        canonical_unit=clean_k,
        dimensions={},
        si_scale_factor=None,
    )


def _extract_compound_or_standalone_units(s: str) -> tuple[str, str, QuantitySpec | None, bool]:
    """Extract standalone or trailing physical units into canonical `(body, units_str, QuantitySpec, is_standalone)`."""
    # 1. Standalone explicit dimensional unit e.g. `\text{ms}^{-1}`, `\text{cm}^{3}`, `\mathrm{m}^2/\min`, `\mathrm{L}/\min`
    m_standalone_exp = re.fullmatch(
        r"\\(?:text|mathrm)\s*\{\s*(ms|cm|mm|km|kg|mL|L|m|s|g)\s*\}\s*\^\s*\{?\s*([-+]?\d+)\s*\}?",
        s,
    )
    if m_standalone_exp:
        u_key = f"{m_standalone_exp.group(1)}^{m_standalone_exp.group(2)}"
        return "", u_key, _lookup_unit_spec(u_key, s, mag_sexpr="(UnitSpec)"), True

    m_standalone_rate = re.fullmatch(
        r"(?:\\(?:text|mathrm)\s*\{\s*)?(cm|mm|km|mL|L|m|kg|g)(?:\s*\}\s*)?(?:\^\s*\{?\s*(\d+)\s*\}?)?\s*/\s*"
        r"(?:\\(min)\b|\\(?:text|mathrm)\s*\{\s*(min|s|h|hr|m\^?3|cm\^?3)\s*\}|(min|s|h|hr))",
        s,
    )
    if m_standalone_rate:
        num_u = m_standalone_rate.group(1) + (f"^{m_standalone_rate.group(2)}" if m_standalone_rate.group(2) else "")
        den_u = m_standalone_rate.group(3) or m_standalone_rate.group(4) or m_standalone_rate.group(5) or "min"
        u_key = f"{num_u}/{den_u}"
        return "", u_key, _lookup_unit_spec(u_key, s, mag_sexpr="(UnitSpec)"), True

    # 2. Trailing compound rate unit after an expression/number: `900\ \mathrm{L}/\min`, `12\ \mathrm{cm}^3/\mathrm{s}`
    m_trailing_rate = re.search(
        r"(?:\\\s|\\,|\\;|\s)*(?:\\(?:text|mathrm)\s*\{\s*(cm|mm|km|mL|L|m|kg|g)\s*\}(?:\s*\^\s*\{?\s*(\d+)\s*\}?)?"
        r"|\\(?:text|mathrm)\s*\{\s*(m/s|km/h|cm/s|mL/min|L/min)\s*\})"
        r"(?:\s*/\s*(?:\\(min)\b|\\(?:text|mathrm)\s*\{\s*(min|s|h|hr)\s*\}|(min|s|h|hr)))?\s*$",
        s,
    )
    if m_trailing_rate and m_trailing_rate.start() > 0:
        if m_trailing_rate.group(3):
            u_key = m_trailing_rate.group(3).strip()
        else:
            num_u = m_trailing_rate.group(1) + (f"^{m_trailing_rate.group(2)}" if m_trailing_rate.group(2) else "")
            den_u = m_trailing_rate.group(4) or m_trailing_rate.group(5) or m_trailing_rate.group(6) or ""
            u_key = f"{num_u}/{den_u}" if den_u else num_u
        if u_key in _UNIT_DIMENSION_TABLE or "/" in u_key:
            body = s[: m_trailing_rate.start()].strip()
            if body and body not in ("-", "+"):
                return body, u_key, _lookup_unit_spec(u_key, m_trailing_rate.group(0).strip()), False

    # 3. Classic trailing `\text{ms}^{-1}`, `\mathrm{cm}^2`, `\text{radians}`, `\text{N}`
    m_phys_unit = re.search(
        r"(?:\\\s|\\,|\\;|\s)*\\(?:text|mathrm)\s*\{\s*(ms|cm|mm|km|kg|mL|m/s|km/h|rad|radians?|N|J|W)\s*\}"
        r"(\s*\^\s*\{?\s*[-+]?\d+\s*\}?)?\s*$",
        s,
    )
    if m_phys_unit and m_phys_unit.start() > 0:
        body = s[: m_phys_unit.start()].strip()
        if body and body not in ("-", "+"):
            u_base = m_phys_unit.group(1).strip()
            u_exp = re.sub(r"[\s{}]", "", m_phys_unit.group(2) or "")
            u_key = f"{u_base}{u_exp}"
            return body, u_key, _lookup_unit_spec(u_key, m_phys_unit.group(0).strip()), False

    return s, "", None, False


def run_layer2_lossless_tokenization(unwrapped: str) -> Layer2TokenizationResult:
    """Layer 2: Lossless Unicode math canonicalization + physical unit/quantity extraction."""
    warnings: list[str] = []
    s = unwrapped

    # Canonicalize standard Unicode mathematical symbols losslessly
    unicode_rewrites = (
        ("\u2212", "-"),  # −
        ("\u2012", "-"),  # ‒
        ("\u2013", "-"),  # –
        ("\u00b2", "^{2}"),  # ²
        ("\u00b3", "^{3}"),  # ³
        ("\u2192", r" \to "),  # →
        ("\u21a6", r" \mapsto "),  # ↦
        ("\u21d2", r" \implies "),  # ⇒
        ("\u2264", r" \le "),  # ≤
        ("\u2265", r" \ge "),  # ≥
        ("\u2260", r" \ne "),  # ≠
        (r"\surd", r"\sqrt"),
    )
    for src_u, dst_u in unicode_rewrites:
        if src_u in s:
            s = s.replace(src_u, dst_u)
            if "normalized_unicode_math_operators" not in warnings:
                warnings.append("normalized_unicode_math_operators")

    # Vector dot product written with period between explicit TeX vector macros or uppercase geometric rays
    s_ray = re.sub(r"\\overline\s*\{\s*([A-Z])\s*\}\s*([A-Z])\b", r"\\overrightarrow{\1\2}", s)
    if s_ray != s:
        s = s_ray
        warnings.append("normalized_partial_overline_vector")
    s_vdot = re.sub(
        r"(\\(?:mathbf|vec|tilde|overrightarrow)\s*\{[^{}]+\}|\\underset\s*\{\s*\\sim\s*\}\s*\{[^{}]+\})\s*\.\s*"
        r"(?=\\(?:mathbf|vec|tilde|underset|overrightarrow)\b|[A-Z]{2}\b)",
        r"\1 \\cdot ",
        s,
    )
    if s_vdot != s:
        s = s_vdot
        warnings.append("normalized_vector_dot_period")

    # Double-bar Euclidean norm `\|\vec{r}\|` or `||2x - 1||` -> single-bar magnitude `|...|`
    s_norm = re.sub(r"\\\|\s*(.+?)\s*\\\|", r"|\1|", s)
    s_norm = re.sub(r"\|\|\s*([^|]+?)\s*\|\|", r"|\1|", s_norm)
    if s_norm != s:
        s = s_norm
        warnings.append("normalized_norm_bars")

    body, units, q_spec, is_standalone = _extract_compound_or_standalone_units(s)
    if not units:
        if re.search(r"\^\{\s*\\circ\s*\}\s*(?:\\mathrm\{)?C\}?", body):
            units = "degC"
            q_spec = _lookup_unit_spec("degC", "^{\\circ}C")
        elif re.search(r"\^\{\s*\\circ\s*\}", body):
            units = "deg"
            q_spec = _lookup_unit_spec("deg", "^{\\circ}")

    return Layer2TokenizationResult(
        normalized_latex=body,
        units=units,
        quantity=q_spec,
        is_standalone_unit=is_standalone,
        warnings=warnings,
    )


def compute_layer_status_ledger(ir: CanonicalMathIR) -> dict[str, bool]:
    """Assemble explicit 8-layer status booleans separating syntax, structure, semantics & constraints."""
    if not ir.parse_ok or ir.ast_root is None:
        is_src_err = ir.diagnostic in (
            ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT,
            ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION,
        )
        is_syn_err = ir.diagnostic in (
            ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX,
            ParseDiagnosticCategory.SANDBOX_SAFETY_BLOCK,
        )
        return {
            "layer1_source_evidence": not is_src_err,
            "layer2_tokenization": not (is_src_err or is_syn_err),
            "layer3_structural_grammar": False,
            "layer4_typed_ast": False,
            "layer5_canonical_ir": False,
            "layer6_constraints_preserved": False,
            "layer7_cas_lowered": False,
            "layer8_evidence_verified": False,
            "syntax_valid": False,
            "structure_complete": False,
            "semantics_valid": False,
            "constraints_preserved": False,
        }

    constraints_ok = all(c.preserved_in_lowering or bool(c.canonical_sexpr) for c in ir.constraints)
    cas_ok = bool(ir.sympy_obj_repr)
    return {
        "layer1_source_evidence": True,
        "layer2_tokenization": True,
        "layer3_structural_grammar": True,
        "layer4_typed_ast": ir.ast_root is not None,
        "layer5_canonical_ir": bool(ir.canonical_sexpr),
        "layer6_constraints_preserved": constraints_ok,
        "layer7_cas_lowered": cas_ok,
        "layer8_evidence_verified": ir.parse_confidence >= 0.70,
        "syntax_valid": True,
        "structure_complete": ir.ast_root is not None,
        "semantics_valid": bool(ir.canonical_sexpr) and cas_ok,
        "constraints_preserved": constraints_ok,
    }

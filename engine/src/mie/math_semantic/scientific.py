"""Scientific & Physical Quantity Dimensional Reasoning Core (Operation NEXUS P5).

Provides subject-independent compound SI unit algebra, dimensional homogeneity checks,
transcendental dimensionless guards, scalar-vs-vector sort discrimination, and
unit-vs-variable ambiguity detection without building a speculative Physics curriculum KB.
"""

from __future__ import annotations

import re

from pydantic import Field

from mie.data.schemas import StrictModel, VerificationEpistemicStatus
from mie.math_semantic.ir import CanonicalMathIR, MathValueType, QuantitySpec

# Canonical SI base exponents:
#   L (length), M (mass), T (time), I (current), Theta (temperature), N (amount), angle (plane angle)
_BASE_DIM_ORDER = ("L", "M", "T", "I", "Theta", "N", "angle")

# Prefix multiplier table applied cleanly to atomic base units
_SI_PREFIXES: dict[str, tuple[str, float]] = {
    "k": ("k", 1e3),
    "c": ("c", 1e-2),
    "m": ("m", 1e-3),
    "u": ("u", 1e-6),
    "mu": ("u", 1e-6),
}

# Atomic SI / VCE physical units -> (dimensions, si_scale_factor)
_ATOMIC_UNIT_MAP: dict[str, tuple[dict[str, int], float | None]] = {
    "m": ({"L": 1}, 1.0),
    "L": ({"L": 3}, 1e-3),
    "s": ({"T": 1}, 1.0),
    "min": ({"T": 1}, 60.0),
    "h": ({"T": 1}, 3600.0),
    "hr": ({"T": 1}, 3600.0),
    "g": ({"M": 1}, 1e-3),
    "kg": ({"M": 1}, 1.0),
    "A": ({"I": 1}, 1.0),
    "K": ({"Theta": 1}, 1.0),
    "degC": ({"Theta": 1}, None),
    "mol": ({"N": 1}, 1.0),
    "rad": ({"angle": 1}, 1.0),
    "radians": ({"angle": 1}, 1.0),
    "deg": ({"angle": 1}, None),
    "N": ({"M": 1, "L": 1, "T": -2}, 1.0),
    "J": ({"M": 1, "L": 2, "T": -2}, 1.0),
    "W": ({"M": 1, "L": 2, "T": -3}, 1.0),
    "Pa": ({"M": 1, "L": -1, "T": -2}, 1.0),
    "Hz": ({"T": -1}, 1.0),
    "C": ({"I": 1, "T": 1}, 1.0),
    "V": ({"M": 1, "L": 2, "T": -3, "I": -1}, 1.0),
    "1": ({}, 1.0),
    "%": ({}, 0.01),
}

_UNIT_ALIASES: dict[str, str] = {
    "cm": "cm",
    "mm": "mm",
    "km": "km",
    "mL": "mL",
    "mg": "mg",
    "ms": "m*s",  # Note: only when standalone compound e.g. ms^-1 -> m*s^-1
}


class DimensionalAuditResult(StrictModel):
    """Structured audit report for dimensional consistency and unit/variable disambiguation."""

    consistent: bool
    status: VerificationEpistemicStatus
    dimensions: dict[str, int] = Field(default_factory=dict)
    is_dimensionless: bool = True
    unit_variable_ambiguities: list[str] = Field(default_factory=list)
    defects: list[str] = Field(default_factory=list)


def _lookup_atom(atom: str) -> tuple[dict[str, int], float | None] | None:
    if atom in _ATOMIC_UNIT_MAP:
        dims, scale = _ATOMIC_UNIT_MAP[atom]
        return dict(dims), scale
    # Compound prefix + known single-letter base unit (e.g. cm, mm, km, mL, mg)
    if len(atom) >= 2 and atom[0] in _SI_PREFIXES:
        pref_scale = _SI_PREFIXES[atom[0]][1]
        base = atom[1:]
        if base in ("m", "L", "s", "g", "N", "J", "W", "Hz", "V", "A"):
            b_dims, b_scale = _ATOMIC_UNIT_MAP[base]
            eff_scale = (pref_scale * b_scale) if b_scale is not None else None
            return dict(b_dims), eff_scale
    return None


def _clean_unit_tokens(unit_text: str) -> str:
    s = (unit_text or "").strip()
    s = re.sub(r"\\(?:text|mathrm|mathsf|textbf)\s*\{([^{}]*)\}", r"\1", s)
    s = s.replace(r"\cdot", "*").replace(r"\times", "*").replace("·", "*")
    s = s.replace("{", "").replace("}", "")
    s = re.sub(r"\^\s*\{\s*\\circ\s*\}\s*C", "degC", s)
    s = re.sub(r"\^\s*\\circ\b", "deg", s)
    s = s.replace(r"\min", "min")
    # Disambiguate VCE shorthand `ms^-1`, `cms^-2`, `kmh^-1` vs millisecond
    s = re.sub(r"\bcms(?=\^|\b)", "cm*s", s)
    s = re.sub(r"\bkmh(?=\^|\b)", "km*h", s)
    s = re.sub(r"\bms(?=\^\s*-?\d+)", "m*s", s)
    return s.strip()


def parse_compound_unit_expression(unit_text: str, *, mag_sexpr: str = "") -> QuantitySpec:
    """Parse an arbitrary compound SI product/quotient/exponent unit expression into `QuantitySpec`."""
    cleaned = _clean_unit_tokens(unit_text)
    if not cleaned:
        return QuantitySpec(magnitude_sexpr=mag_sexpr, unit_raw=unit_text, canonical_unit="", dimensions={}, si_scale_factor=None)

    # Split numerator / denominator on single '/'
    if "/" in cleaned:
        parts = cleaned.split("/")
        num_str = parts[0].strip()
        den_parts = parts[1:]
    else:
        num_str = cleaned
        den_parts = []

    def _tokenize_side(expr_s: str, sign: int) -> list[tuple[str, int]]:
        if not expr_s:
            return []
        # Normalize spaces between unit tokens as '*' while preserving `^-1` exponents
        norm = re.sub(r"\^\s*([-+]?\d+)", r"^\1", expr_s)
        raw_parts = [p.strip() for p in re.split(r"[\s*]+", norm) if p.strip()]
        out: list[tuple[str, int]] = []
        for tok in raw_parts:
            m = re.fullmatch(r"([A-Za-z%]+|\d+)(?:\^([-+]?\d+))?", tok)
            if not m:
                out.append((tok, sign))
                continue
            sym = m.group(1)
            exp = int(m.group(2)) if m.group(2) is not None else 1
            out.append((sym, sign * exp))
        return out

    tokens = _tokenize_side(num_str, 1)
    for dp in den_parts:
        tokens.extend(_tokenize_side(dp, -1))

    dims: dict[str, int] = {}
    scale: float | None = 1.0
    canon_terms: list[str] = []
    unknown = False

    for sym, exp in tokens:
        if sym == "1":
            continue
        atom = _lookup_atom(sym)
        if atom is None:
            unknown = True
            canon_terms.append(f"{sym}^{exp}" if exp != 1 else sym)
            scale = None
            continue
        a_dims, a_scale = atom
        for dk, dv in a_dims.items():
            dims[dk] = dims.get(dk, 0) + dv * exp
        if a_scale is None or scale is None:
            scale = None
        else:
            scale *= a_scale ** exp
        canon_terms.append(f"{sym}^{exp}" if exp != 1 else sym)

    # Zero-exponent dimensions vanish (e.g. `m/m` -> `{}` dimensionless)
    dims = {k: dims[k] for k in _BASE_DIM_ORDER if dims.get(k, 0) != 0}
    canon = "*".join(canon_terms) if canon_terms else ("1" if not unknown else cleaned)
    return QuantitySpec(
        magnitude_sexpr=mag_sexpr,
        unit_raw=unit_text,
        canonical_unit=canon,
        dimensions=dims,
        si_scale_factor=round(scale, 15) if (scale is not None and not unknown) else None,
    )


def _detect_unit_variable_ambiguities(raw: str, ir: CanonicalMathIR) -> list[str]:
    """Detect ambiguous bare scalar unit letters next to numbers without upright markup."""
    ambig: list[str] = []
    # Check bare trailing/inline number followed by bare italic unit token (`12 m`, `5 s`, `10 N`) without `\text`/`\mathrm`
    for m in re.finditer(r"(?<![A-Za-z_])\d+(?:\.\d+)?\s+(m|s|g|L|N|J|W|K)\b(?!\s*[(\^_])", raw):
        tok = m.group(1)
        if not ir.units:
            ambig.append(f"ambiguous_bare_unit_or_variable:{m.group(0).strip()}({tok})")
    return list(dict.fromkeys(ambig))


def verify_dimensional_consistency(ir_or_latex: CanonicalMathIR | str) -> DimensionalAuditResult:
    """Audit dimensional consistency of a parsed expression, additive/relational terms, or transcendental args."""
    from mie.math_semantic.parser import parse_to_canonical_ir

    if isinstance(ir_or_latex, CanonicalMathIR):
        ir = ir_or_latex
    else:
        ir = parse_to_canonical_ir(ir_or_latex, provenance="dimensional_audit")

    raw = ir.raw_input or ir.cleaned_latex or ""
    ambig = _detect_unit_variable_ambiguities(raw, ir)
    defects: list[str] = []

    if not ir.parse_ok:
        return DimensionalAuditResult(
            consistent=False,
            status=VerificationEpistemicStatus.UNVERIFIABLE,
            dimensions={},
            is_dimensionless=True,
            unit_variable_ambiguities=ambig,
            defects=[f"Unparseable expression: {ir.diagnostic.value}"],
        )

    # 1. Scalar vs Vector sort incompatibility on relations (`vec_v = 5` or `vec_a + 3`)
    if ir.ast_root is not None:
        has_vec = "vec_" in raw or r"\vec" in raw or r"\underset{\sim}" in raw or ir.value_type == MathValueType.VECTOR
        if has_vec and re.search(r"^(?:Eq|Equality|Le|Ge|Lt|Gt)\b", ir.ast_root.op):
            if len(ir.ast_root.args) == 2:
                s0 = ir.ast_root.args[0].to_sexpr()
                s1 = ir.ast_root.args[1].to_sexpr()
                # Dot product is scalar; pure vector variable vs pure number is sort mismatch!
                has_v0 = "(Sym:vec_" in s0 or "(Var:vec_" in s0
                has_v1 = "(Sym:vec_" in s1 or "(Var:vec_" in s1
                if (has_v0 and "(Mul" not in s0 and "(Abs" not in s0 and "vec_" not in s1 and re.search(r"\(Num|\(Rat", s1)) or (
                    has_v1 and "(Mul" not in s1 and "(Abs" not in s1 and "vec_" not in s0 and re.search(r"\(Num|\(Rat", s0)
                ):
                    defects.append("Type sort mismatch: vector quantity cannot equal a scalar number")

    # 2. Check compound unit expressions attached directly via upright macros inside equations/sums
    # e.g. `10\ \mathrm{m} + 5\ \mathrm{s}` or `20\ \text{m/s} = 20\ \text{m/s}^2` or `\sin(5\ \mathrm{m})`
    unit_spans = [
        (m.group(0), m.group(1) or m.group(2))
        for m in re.finditer(
            r"\\(?:text|mathrm)\s*\{\s*([A-Za-z]+(?:\s*\^\s*\{?-?\d+\}?)?(?:\s*/\s*[A-Za-z]+(?:\s*\^\s*\{?-?\d+\}?)?)?)\s*\}"
            r"(?:\s*\^\s*\{?\s*([-+]?\d+)\s*\}?)?",
            raw,
        )
    ]
    parsed_unit_dims: list[tuple[str, dict[str, int]]] = []
    for full_u, _ in unit_spans:
        if _ in ("e", "Bi", "N", "Pr", "P", "Var", "Re", "Im", "Arg", "cis", "i", "j", "k", "r", "dx", "dt"):
            # Skip non-unit upright notation unless standalone N force context
            if not (full_u.strip().endswith("{N}") and re.search(r"\d\s*\\(?:text|mathrm)\s*\{\s*N\s*\}", raw)):
                continue
        q_u = parse_compound_unit_expression(full_u)
        if q_u.dimensions or q_u.si_scale_factor is not None:
            parsed_unit_dims.append((full_u, q_u.dimensions))

    if parsed_unit_dims:
        # Transcendental function with dimensional unit inside argument: `\sin(5\ \mathrm{m})`
        for fn in ("sin", "cos", "tan", "exp", "ln", "log"):
            m_tr = re.search(rf"\\{fn}\s*\(([^()]*)\)", raw)
            if m_tr and re.search(r"\\(?:text|mathrm)\s*\{\s*(m|kg|s|cm|km|m/s|N|J|W)\s*\}", m_tr.group(1)):
                defects.append(f"Transcendental function \\{fn}(...) requires dimensionless argument")

        # Additive or top-level relational comparison between distinct non-empty unit dimensions
        unique_dim_sets: list[dict[str, int]] = []
        for _, dm in parsed_unit_dims:
            if dm and dm not in unique_dim_sets:
                unique_dim_sets.append(dm)
        if len(unique_dim_sets) >= 2 and ("+" in raw or "-" in raw or "=" in raw or "<" in raw or ">" in raw):
            # Ignore pure ratio quotient like `10 m / 2 s` when no additive/relational separator splits terms
            if re.search(r"(?:[+\-=<>]|\\le|\\ge)", raw):
                defects.append(f"Dimensional mismatch across terms: {unique_dim_sets}")

    eff_dims = dict(ir.quantity.dimensions) if ir.quantity else (parsed_unit_dims[0][1] if parsed_unit_dims else {})
    is_dimless = not bool(eff_dims)

    if defects:
        return DimensionalAuditResult(
            consistent=False,
            status=VerificationEpistemicStatus.PROVED_INCORRECT,
            dimensions=eff_dims,
            is_dimensionless=is_dimless,
            unit_variable_ambiguities=ambig,
            defects=defects,
        )
    if ambig and not ir.units:
        return DimensionalAuditResult(
            consistent=False,
            status=VerificationEpistemicStatus.UNVERIFIABLE,
            dimensions=eff_dims,
            is_dimensionless=is_dimless,
            unit_variable_ambiguities=ambig,
            defects=["Ambiguous bare symbol could represent a physical unit or an algebraic variable"],
        )
    return DimensionalAuditResult(
        consistent=True,
        status=VerificationEpistemicStatus.PROVED_CORRECT,
        dimensions=eff_dims,
        is_dimensionless=is_dimless,
        unit_variable_ambiguities=ambig,
        defects=[],
    )

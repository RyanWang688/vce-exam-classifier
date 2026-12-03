"""Root-cause pre-parse & post-parse diagnostic classifier for real VCE mathematical strings."""

from __future__ import annotations

import re

from mie.math_semantic.ir import ParseDiagnosticCategory

# C0/C1 control characters, replacement char, and Latin-1/MacRoman symbol-font mojibake (¥¦´¶ŒÆ...) common in PDF OCR
_OCR_CORRUPTION_RE = re.compile(
    r"[\ufffd\x00-\x08\x0b-\x1f\x7f-\x9f\u00a1-\u00af\u00b1-\u00b4\u00b6-\u00bf\u00c6\u00e6\u0152\u0153\u2190-\u21ff\u0399\u039f]|\[OCR_ERROR\]"
)
_SYMBOL_FONT_MOJIBAKE_RE = re.compile(
    r'(?:[A-Za-z]\s*:\s*[^"]*\"|[0-9A-Za-z]\s*\\?#\s*[A-Za-z0-9\\]|\\#\s*(?:\\quad|[-,0-9\\])|![0-9]+-[A-Za-z]|(?:^|[=+\-*/(\[{])!\s*(?:\\frac|\\log|\\ln|\\sqrt|[A-Za-z]))'
)
_TALL_BRACKET_GLYPH_RE = re.compile(r"[\u239b-\u23ad]")
_DIGIT_DOT_GREEK_RE = re.compile(r"\d\.\s*\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|theta|sigma|mu)")
_NON_MATH_ARTIFACT_RE = re.compile(
    r"(?:\\textit\{continued\}|\(e\.g\b|\bp\.m\b|\ba\.m\b|\bcontinued\b|19\d\d\\?s\b|\\mathrm\{[A-Z]\}\.\\mathrm\{[A-Z]\})",
    re.I,
)


def classify_input_corruption_or_artifact(raw: str) -> tuple[ParseDiagnosticCategory, str] | None:
    """Detect genuine OCR font corruption, extraction non-math noise, or clear LaTeX truncation BEFORE lowering."""
    if not raw or not raw.strip():
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "empty_block")

    # 1. Genuine OCR / PDF Symbol-font corruption (never conflated with grammar issues)
    if _OCR_CORRUPTION_RE.search(raw) or _DIGIT_DOT_GREEK_RE.search(raw):
        return (ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION, "ocr_replacement_or_c1_font_glyph")
    if _SYMBOL_FONT_MOJIBAKE_RE.search(raw):
        return (ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION, "symbol_font_encoding_corruption")

    # 2. Non-mathematical text / table / section-label / tall Unicode glyph fragments
    s = raw.strip()
    for delim_l, delim_r in [(r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")]:
        if s.startswith(delim_l) and s.endswith(delim_r):
            s = s[len(delim_l) : len(s) - len(delim_r)].strip()
            break

    if _TALL_BRACKET_GLYPH_RE.search(s):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "unicode_stacked_bracket_glyph_fragment")
    if re.match(r"^(?:\\displaystyle\s*)?(?:[A-E])?\.\s*\\quad\b", s):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "leaked_mc_option_label_prefix")
    if _NON_MATH_ARTIFACT_RE.search(s) or (
        r"\begin{array}" in s and not re.search(r"\\Pr\s*\(|\\mathrm\{Pr\}|\bP\s*\(", s)
    ):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "prose_time_table_or_section_artifact")
    stripped_rm = re.sub(r"\\(?:mathrm|text|textbf|textit)\{([^}]*)\}", r"\1", s)
    if re.fullmatch(r"\(?[a-dvi]+\)?(?:\s*,\s*\(?[a-dvi]+\)?)*", stripped_rm, re.I) and stripped_rm.lower() not in ("x", "y", "a", "b", "c", "i"):
        # e.g. "(a),(b)", "(d)", "(v)", "4(c)(ii)"
        if "(" in stripped_rm:
            return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "part_label_fragment")
    if re.fullmatch(r"\d+\([a-z]+\)(?:\([ivx]+\))?.*", s, re.I):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "question_part_label")
    if re.fullmatch(r"\\mathrm\{(?:[a-zA-Z]{2,4})\}\)?", s):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "dangling_unit_or_label")
    if re.fullmatch(r"(?:[A-Z]\.){2,}[A-Z]?", re.sub(r"\\mathrm\{([^}]*)\}", r"\1", s)):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "acronym_label")

    # 3. Clear structural LaTeX syntax truncation or unbalanced delimiters
    # Strip valid leading function mapping domain headers and embedded half-open intervals [a, b) / (a, b]
    s_syntax = re.sub(
        r"^[A-Za-z](?:_[A-Za-z0-9]+)?(?:\^\{\s*-1\s*\}|\^-1)?\s*:\s*.+?\s*(?:\\to|\\rightarrow|->)\s*(?:\\mathbb\{[RCZNQ]\}(?:\^\{?[+\-]?\}?)?|[RCZNQ](?:\^\{?[+\-]?\}?)?)\s*[,;]\s*",
        "",
        s,
    )
    s_syntax_no_iv = re.sub(r"(?:\[|\()\s*[^,\[\]()]+,\s*[^,\[\]()]+(?:\]|\))", "", s_syntax)
    if s_syntax_no_iv.count("(") != s_syntax_no_iv.count(")"):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "unbalanced_parentheses")
    if s_syntax_no_iv.count("[") != s_syntax_no_iv.count("]"):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "unbalanced_square_brackets")
    if s.count("{") != s.count("}"):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "unbalanced_curly_braces")
    if re.search(r"[+\-*/]\s*$", s):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "dangling_trailing_operator")
    if re.search(r"^\s*(?:\\cdot|\\times|\*|/)\s", s):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "dangling_leading_binary_operator")
    if s.startswith("{}") or re.search(r"\\(?:frac|sqrt)\s*\{\s*\}", s):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "empty_latex_base_or_arg")
    if "..." in s or r"\dots" in s or r"\cdots" in s or r"\ldots" in s:
        # Ellipsis sequences cannot be evaluated symbolically without closed-form summation pattern
        if not s.startswith(r"\sum"):
            return (ParseDiagnosticCategory.UNSUPPORTED_MATH_SYNTAX, "ellipsis_sequence")
    # Extracted layout spacing (\quad) between disconnected numbers/terms caused by dropped PDF operators (`1 \quad -2 \quad 0`, `-32.55p^2 \quad 59.45p`)
    if re.search(r"\d\s*\\quad\s*[-+]?\d", s) and not re.search(r"\\begin\{(?:cases|[pb]?matrix)\}", s):
        return (ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION, "dropped_operator_quad_spacing")

    return None

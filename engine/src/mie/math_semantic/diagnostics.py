"""Root-cause pre-parse & post-parse diagnostic classifier for real VCE mathematical strings."""

from __future__ import annotations

import re

from mie.math_semantic.ir import ParseDiagnosticCategory

# Genuine C0/C1 control characters, replacement char, and Latin-1/MacRoman symbol-font mojibake (¥¦´¶ŒÆ...).
# Standard Unicode math symbols (±, ², ³, →, ↦, ⇒, ≤, ≥, ≠) are handled losslessly in Layer 2!
_OCR_CORRUPTION_RE = re.compile(
    r"[\ufffd\x00-\x08\x0b-\x1f\x7f-\x9f\u00a1-\u00af\u00b4\u00b6-\u00bf\u00c6\u00e6\u0152\u0153"
    r"\u2190\u2191\u2193-\u21a5\u21a7-\u21d1\u21d3\u21d5-\u21ff\u0399\u039f]|\[OCR_ERROR\]"
)
_SYMBOL_FONT_MOJIBAKE_RE = re.compile(
    r'(?:[A-Za-z]\s*:\s*[^"]*\"|[0-9A-Za-z]\s*\\?#\s*[A-Za-z0-9\\]|\\#\s*(?:\\quad|[-,0-9\\])'
    r"|![0-9]+-[A-Za-z]|(?:^|[=+\-*/(\[{])!\s*(?:\\frac|\\log|\\ln|\\sqrt|[A-Za-z])"
    r"|[A-Za-z]+![a-z]{2,}![A-Za-z']+)"
)
_TALL_BRACKET_GLYPH_RE = re.compile(r"[\u239b-\u23ad]")
_DIGIT_DOT_GREEK_RE = re.compile(r"\d\.\s*\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|theta|sigma|mu)")
_NON_MATH_ARTIFACT_RE = re.compile(
    r"(?:\\textit\{continued\}|\(e\.g\b|\bp\.m\b|\ba\.m\b|\bcontinued\b|19\d\d\\?s\b"
    r"|\\mathrm\{[A-Z]\}\.\\mathrm\{[A-Z]\}|\[EQUATION OR OBJECT:\s*unreadable\]|(?:\\_){2,})",
    re.I,
)
_ENGLISH_POSSESSIVE_RE = re.compile(
    r"^(?:\\(?:mathrm|text|textbf)\{[A-Za-z]+\}|[A-Z])\s*(?:'|\^\{\\prime\}|\^\{'\})\s*(?:\\(?:mathrm|text)\{s\}|s)$"
)
_MISSING_MAGNITUDE_UNIT_RE = re.compile(
    r"^[+\-]\s*\\(?:text|mathrm)\s*\{\s*(?:ms|cm|mm|km|kg|mL|L|m|s|g|min|h)\s*\}(?:\s*\^\s*\{?\s*[-+]?\d+\s*\}?)?\s*$"
)


def _check_balanced_delimiters_with_intervals(s: str) -> str | None:
    """Stack-based delimiter balance validator supporting mathematical half-open intervals `[a, b)` & `(a, b]`."""
    # Strip escaped literal set braces `\{` and `\}` before structural brace/bracket stack check
    s_clean = s.replace(r"\{", "  ").replace(r"\}", "  ")
    if s.count(r"\{") != s.count(r"\}"):
        return "unbalanced_escaped_set_braces"

    # Strip leading function signature header `fn: domain -> codomain,` so interval domains don't collide with rules
    s_clean = re.sub(
        r"^[A-Za-z](?:_(?:\{[^{}]+\}|[A-Za-z0-9]+))?(?:'{1,2}|\^\{\s*-1\s*\}|\^-1)?\s*:\s*.+?\s*"
        r"(?:\\to|\\rightarrow|->|\u2192)\s*"
        r"(?:\\mathbb\{[RCZNQ]\}|[RCZNQ])(?:\s*\^\{?[+\-23]?\}?)?(?:\s*\\setminus\s*\\\{[^}]+\\\})?\s*[,;]\s*",
        "",
        s_clean,
    )

    stack: list[list[object]] = []  # [open_char, saw_top_level_comma]
    for ch in s_clean:
        if ch in "([{":
            stack.append([ch, False])
        elif ch == "," and stack:
            stack[-1][1] = True
        elif ch in ")]}":
            if not stack:
                if ch == ")":
                    return "unbalanced_parentheses"
                if ch == "]":
                    return "unbalanced_square_brackets"
                return "unbalanced_curly_braces"
            open_ch, saw_comma = stack.pop()
            if (open_ch, ch) in (("(", ")"), ("[", "]"), ("{", "}")):
                continue
            # Mathematical half-open interval `[a, b)` or `(a, b]` MUST have a comma at its own bracket depth
            if (open_ch, ch) in (("[", ")"), ("(", "]")) and saw_comma:
                continue
            if ch in ")]" and open_ch in "([":
                return "unbalanced_square_brackets" if "[" in (open_ch, ch) else "unbalanced_parentheses"
            return "unbalanced_curly_braces"

    if stack:
        unclosed = stack[-1][0]
        if unclosed == "(":
            return "unbalanced_parentheses"
        if unclosed == "[":
            return "unbalanced_square_brackets"
        return "unbalanced_curly_braces"
    return None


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
    if _ENGLISH_POSSESSIVE_RE.match(s):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "english_possessive_artifact")
    if _MISSING_MAGNITUDE_UNIT_RE.match(s):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "missing_magnitude_before_unit")
    if _NON_MATH_ARTIFACT_RE.search(s) or (
        r"\begin{array}" in s
        and not re.search(r"\\?Pr\s*\(|\\mathrm\{Pr\}|\bP\s*\(|Probability", s, re.I)
    ):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "prose_time_table_or_section_artifact")

    stripped_rm = re.sub(r"\\(?:mathrm|text|textbf|textit)\{([^}]*)\}", r"\1", s)
    # Exam sub-part labels: `(a)`, `(iv)`, `(a), (b)` — each label is individually parenthesized (never `(a, b)` coord tuple!)
    if (
        re.fullmatch(r"\([a-dvi]+\)(?:\s*,\s*\([a-dvi]+\))*", stripped_rm, re.I)
        and stripped_rm.lower() not in ("(x)", "(y)")
    ):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "part_label_fragment")
    if re.fullmatch(r"\d+\([a-z]+\)(?:\([ivx]+\))?.*", s, re.I):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "question_part_label")
    # Bare prose word/unit without exponent or rate slash (e.g. `\mathrm{cm}`, `\mathrm{and}`), while allowing `\text{cm}^3`
    if re.fullmatch(r"\\(?:mathrm|text)\{(?:[a-zA-Z]{2,4})\}\)?", s):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "dangling_unit_or_label")
    if re.fullmatch(r"(?:[A-Z]\.){2,}[A-Z]?", re.sub(r"\\mathrm\{([^}]*)\}", r"\1", s)):
        return (ParseDiagnosticCategory.SOURCE_EXTRACTION_NON_MATH_ARTIFACT, "acronym_label")

    # 3. Clear structural LaTeX syntax truncation or unbalanced delimiters
    delim_err = _check_balanced_delimiters_with_intervals(s)
    if delim_err is not None:
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, delim_err)
    if re.search(r"[+\-*/]\s*$", s) and not re.search(r"\^\s*\{?\s*[+\-]\s*\}?\s*$", s):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "dangling_trailing_operator")
    if re.search(r"^\s*(?:\\cdot|\\times|\*|/)\s", s):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "dangling_leading_binary_operator")
    # Allow `{}^{n}C_{r}` prefix combinatorics while rejecting broken `{}` bases or empty `\frac{}{...}` / `\sqrt{}`
    if (s.startswith("{}") and not re.match(r"^\{\s*\}\s*\^", s)) or re.search(r"\\(?:frac|sqrt)\s*\{\s*\}", s):
        return (ParseDiagnosticCategory.MALFORMED_LATEX_SYNTAX, "empty_latex_base_or_arg")
    if "..." in s or r"\dots" in s or r"\cdots" in s or r"\ldots" in s:
        if not s.startswith(r"\sum") and not re.match(r"^.+?\+\s*\\(?:ldots|dots|cdots)\s*\+\s*[^=]+", s):
            return (ParseDiagnosticCategory.UNSUPPORTED_MATH_SYNTAX, "ellipsis_sequence")
    if re.search(r"\d\s*\\quad\s*[-+]?\d", s) and not re.search(r"\\begin\{(?:cases|[pb]?matrix|array)\}", s):
        return (ParseDiagnosticCategory.OCR_OR_FONT_ENCODING_CORRUPTION, "dropped_operator_quad_spacing")

    return None

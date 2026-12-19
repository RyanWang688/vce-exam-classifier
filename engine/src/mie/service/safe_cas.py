"""Safe Expression Sanitizer & Trusted Server-Side Verified Question Registry.

Security guarantees:
1. NO untrusted student input or raw string is ever passed to an external CAS (`Maxima`, etc.)
   or `eval`/`exec`. Expressions are tokenized & AST-validated against a strict pure-math whitelist.
2. Student submission grading (`grade_from_trusted_registry`) ALWAYS reads the reference answer
   and mark value from the server-side verified registry keyed by `(question_id, content_version, part_id)`
   — NEVER trusting caller-supplied `gold_latex` or `marks_possible`.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass
from typing import Any

import sympy as sp

_FORBIDDEN_SUBSTRINGS = (
    ";", "`", "$", "\\", "system", "eval", "exec", "open", "load", "lisp",
    "import", "__", "plot", "file", "save", "read", "write", "run", "shell",
    "batch", "stringout", "grind", "quit", "exit", "lambda", "def ",
)

_ALLOWED_FUNCS = frozenset({
    "sin", "cos", "tan", "exp", "log", "ln", "sqrt", "cbrt", "abs", "Abs",
})
_ALLOWED_NAMES = frozenset({"x", "t", "y", "k", "e", "pi", "I"}) | _ALLOWED_FUNCS

_ALLOWED_AST_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Call,
    ast.Name,
    ast.Constant,
    ast.Load,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Pow,
    ast.UAdd,
    ast.USub,
)


class UnsafeExpressionError(ValueError):
    """Raised when an expression fails the pure-mathematics whitelist check."""


def sanitize_math_expr(raw: str, *, max_len: int = 200) -> str:
    """Validate and normalize a pure math expression string using Python's `ast` whitelist."""
    if not isinstance(raw, str) or not raw.strip():
        raise UnsafeExpressionError("Empty expression.")
    if len(raw) > max_len:
        raise UnsafeExpressionError(f"Expression exceeds max length ({max_len}).")
    low = raw.lower()
    for bad in _FORBIDDEN_SUBSTRINGS:
        if bad in low:
            raise UnsafeExpressionError(f"Forbidden token {bad!r} in math expression.")
    norm = (
        raw.strip()
        .replace("−", "-")
        .replace("–", "-")
        .replace("·", "*")
        .replace("×", "*")
        .replace("²", "**2")
        .replace("³", "**3")
        .replace("π", "pi")
        .replace("^", "**")
    )
    try:
        tree = ast.parse(norm, mode="eval")
    except SyntaxError as exc:
        raise UnsafeExpressionError(f"Invalid math syntax: {exc}") from exc

    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_AST_NODES):
            raise UnsafeExpressionError(f"Disallowed syntax node: {type(node).__name__}")
        if isinstance(node, ast.Name) and node.id not in _ALLOWED_NAMES:
            raise UnsafeExpressionError(f"Disallowed identifier: {node.id!r}")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise UnsafeExpressionError(f"Disallowed constant type: {type(node.value).__name__}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS:
                raise UnsafeExpressionError("Disallowed function call.")
            if node.keywords:
                raise UnsafeExpressionError("Keyword arguments are disallowed.")
    return norm


def safe_parse_sympy(raw: str) -> sp.Expr:
    """Parse an expression safely into SymPy ONLY after AST whitelist validation."""
    norm = sanitize_math_expr(raw)
    locals_map: dict[str, Any] = {
        "x": sp.Symbol("x", real=True),
        "t": sp.Symbol("t", real=True),
        "y": sp.Symbol("y", real=True),
        "k": sp.Symbol("k", real=True),
        "e": sp.E,
        "pi": sp.pi,
        "I": sp.I,
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
        "exp": sp.exp,
        "log": sp.log,
        "ln": sp.log,
        "sqrt": sp.sqrt,
        "cbrt": sp.cbrt,
        "abs": sp.Abs,
        "Abs": sp.Abs,
    }
    return sp.sympify(norm, locals=locals_map, evaluate=True)


def safe_to_maxima(raw: str) -> str:
    """Convert an AST-validated math expression to safe Maxima syntax (no command injection possible)."""
    norm = sanitize_math_expr(raw)
    return re.sub(r"\bln\(", "log(", norm).replace("**", "^").replace("pi", "%pi").replace("I", "%i")


def compute_versioned_obligation_id(
    *,
    question_id: str,
    part_id: str,
    content_version: int,
    op: str,
    canonical_spec: str,
    claimed_answer: str,
    marks: int,
) -> str:
    payload = f"{question_id}|{part_id}|v{content_version}|{op}|{marks}|{canonical_spec}|{claimed_answer}".encode()
    return "obl2_" + hashlib.sha256(payload).hexdigest()[:20]


@dataclass(frozen=True)
class TrustedPartRecord:
    question_id: str
    content_version: int
    part_id: str
    obligation_id: str
    verified_answer_expr: str
    verified_marks: int
    status: str


class VerifiedQuestionRegistry:
    """Server-side trusted store of independently verified answers & marks."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, int, str], TrustedPartRecord] = {}

    def register(self, rec: TrustedPartRecord) -> None:
        if rec.status != "verified":
            raise ValueError(f"Cannot register non-verified part {rec.part_id} (status={rec.status}).")
        key = (rec.question_id, rec.content_version, rec.part_id)
        if key in self._records:
            raise ValueError(
                f"Immutable version violation: ({rec.question_id}, v{rec.content_version}, {rec.part_id}) "
                "is already registered and cannot be overwritten. Bump content_version instead."
            )
        self._records[key] = rec

    def lookup(self, question_id: str, content_version: int, part_id: str) -> TrustedPartRecord | None:
        return self._records.get((question_id, content_version, part_id))

    def grade_submission(
        self,
        *,
        question_id: str,
        content_version: int,
        part_id: str,
        student_expr_raw: str,
    ) -> dict[str, Any]:
        """Grade a student submission STRICTLY against the trusted server-side record."""
        rec = self.lookup(question_id, content_version, part_id)
        if rec is None:
            return {
                "status": "unverified",
                "marks_awarded": 0,
                "marks_possible": 0,
                "feedback": "No trusted verified reference registered for this question version.",
            }
        try:
            stud_expr = safe_parse_sympy(student_expr_raw)
            gold_expr = safe_parse_sympy(rec.verified_answer_expr)
            diff = sp.simplify(stud_expr - gold_expr)
            ok = diff == 0 or (not diff.free_symbols and abs(complex(diff.evalf())) < 1e-7)
        except UnsafeExpressionError as exc:
            return {
                "status": "failed",
                "marks_awarded": 0,
                "marks_possible": rec.verified_marks,
                "feedback": f"Rejected unsafe expression: {exc}",
            }
        except Exception as exc:
            return {
                "status": "unverified",
                "marks_awarded": 0,
                "marks_possible": rec.verified_marks,
                "feedback": f"Could not evaluate equivalence: {exc}",
            }
        return {
            "status": "verified" if ok else "failed",
            "marks_awarded": rec.verified_marks if ok else 0,
            "marks_possible": rec.verified_marks,
            "obligation_id": rec.obligation_id,
            "feedback": "Equivalent to trusted verified reference." if ok else "Not equivalent to trusted reference.",
        }

"""Teacher-side adjudication: compare an independent solver result with a stated key (olympus-adjudicate/1).

The solver never sees the key; this module sees both. Agreement requires our symbolic equivalence. Math-Verify
is run as a second opinion and recorded; if it positively disagrees, the key is not trusted.
"""

from __future__ import annotations

import logging
import re

import sympy as sp

from olympus_platform.grading.answers import equivalent, parse_answer
from olympus_platform.solver.typmath import Unsupported, to_sympy

logging.getLogger("math_verify").setLevel(logging.ERROR)  # it warns on every call when its own timeouts are off


def _key_value(key: str) -> str:
    k = re.sub(r"\bquad\b", " ", key).strip()
    m = re.match(r"^\s*[^=<>]*\([^=<>]*\)\s*=(?!=)(.+)$", k)  # 'Pr(X>t)=...', "F'(x)=..." -> right-hand side
    return m.group(1).strip() if m else k


def _sym_equal(a: str, b: str) -> bool | None:
    try:
        ea = to_sympy(a) if not isinstance(a, sp.Basic) else a
        eb = sp.sympify(b) if "Derivative" in b or "**" in b else to_sympy(b)
    except (Unsupported, sp.SympifyError, TypeError):
        return None
    try:
        return sp.simplify(ea - eb) == 0
    except (TypeError, ValueError):
        return None


def _math_verify(a: str, b: str) -> str:
    try:
        from math_verify import ExprExtractionConfig, parse, verify
    except ImportError:
        return "unavailable"

    def mv(x: str):
        # Plain expressions; timeouts off (Math-Verify's timeout spawns processes, which fail under Windows services).
        x = re.sub(r"^\s*[A-Za-z]\w*\s*=\s*", "", x).replace("^", "**").replace(";", ",")
        return parse(x, extraction_config=[ExprExtractionConfig()], parsing_timeout=None)
    try:
        pa, pb = mv(a), mv(b)
        if not pa or not pb:
            return "unparsed"
        return "agree" if verify(pa, pb, timeout_seconds=None) else "disagree"
    except Exception:  # noqa: BLE001 - third-party parser; any failure means "no opinion"
        return "error"


def compare(result, key: str) -> dict:
    if result.status != "solved":
        return {"verdict": "no_solution", "reason": result.reason}
    kv = _key_value(key)
    cands = [c for vals in result.components.values() for c in vals] or [result.answer]
    cands.append(result.answer)
    pk = parse_answer(kv)
    tried = False
    for c in cands:
        pc = parse_answer(c)
        same = None
        if pk is not None and pc is not None:
            tried = True
            same = equivalent(pc, pk)
        if not same:
            alt = _sym_equal(kv, c)
            if alt is not None:
                tried = True
                same = alt
        if same:
            mv = _math_verify(kv, c)
            if mv == "disagree":
                return {"verdict": "conflict", "solver": c, "key": kv, "math_verify": mv,
                        "reason": "our check agrees but Math-Verify disagrees"}
            return {"verdict": "agree", "solver": c, "key": kv, "math_verify": mv}
    if not tried:
        return {"verdict": "incomparable", "solver": result.answer, "key": kv}
    return {"verdict": "conflict", "solver": result.answer, "key": kv, "reason": "independent result differs from the stated key"}


def student_view(q) -> dict:
    """Exactly what a student is served (same field list as the store's student view)."""
    from olympus_platform.learner.store import (
        STUDENT_HIDDEN_PART_FIELDS,
        STUDENT_HIDDEN_QUESTION_FIELDS,
    )

    d = q.model_dump(mode="json")
    for f in STUDENT_HIDDEN_QUESTION_FIELDS:
        d.pop(f, None)
    for prt in d["parts"]:
        for f in STUDENT_HIDDEN_PART_FIELDS:
            prt.pop(f, None)
    return d


def adjudicate_questions(questions: list) -> tuple[list, dict]:
    """Run the independent solver on each written question's student view; trust a stated final key only when the
    independent result agrees. Returns (questions with updated keys, report)."""
    from olympus_platform.solver.independent import SOLVER, solve_question

    out, rows = [], []
    for q in questions:
        if q.kind == "multiple_choice":
            out.append(q)
            continue
        res = {r.part_id: r for r in solve_question(student_view(q))}
        parts = []
        for prt in q.parts:
            r = res[prt.id]
            fk = next((k for k in prt.answer_keys if k.role == "final"), None)
            row = {"part": prt.id, "marks": prt.marks, "solver": r.status, "solver_answer": r.answer, "solver_reason": r.reason,
                   "key_before": None if fk is None else ("trusted" if fk.verified else "untrusted")}
            if fk is not None:
                cmp = compare(r, fk.answer)
                row["verdict"] = cmp["verdict"]
                row["math_verify"] = cmp.get("math_verify")
                if cmp["verdict"] == "agree" and not fk.verified:
                    keys = tuple(k.model_copy(update={"verified": True, "engine": f"{SOLVER}+olympus-adjudicate/1"}) if k is fk else k
                                 for k in prt.answer_keys)
                    prt = prt.model_copy(update={"answer_keys": keys})
                    row["key_after"] = "trusted"
                else:
                    row["key_after"] = row["key_before"]
            parts.append(prt)
            rows.append(row)
        out.append(q.model_copy(update={"parts": tuple(parts)}))
    summary = {
        "solver": SOLVER,
        "parts": len(rows),
        "solved": sum(r["solver"] == "solved" for r in rows),
        "solved_marks": sum(r["marks"] for r in rows if r["solver"] == "solved"),
        "agree": sum(r.get("verdict") == "agree" for r in rows),
        "conflicts": [r["part"] for r in rows if r.get("verdict") == "conflict"],
        "newly_trusted_marks": sum(r["marks"] for r in rows if r.get("key_before") == "untrusted" and r.get("key_after") == "trusted"),
        "rows": rows,
    }
    return out, summary

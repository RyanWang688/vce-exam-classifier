"""Teacher-side adjudication: compare an independent solver result with a stated key (olympus-adjudicate/1).

The solver never sees the key; this module sees both. Agreement requires our symbolic equivalence. Math-Verify
is run as a second opinion and recorded; if it positively disagrees, the key is not trusted.
"""

from __future__ import annotations

import logging
import re

import sympy as sp

from olympus_platform.grading.answers import equivalent, parse_answer
from olympus_platform.grading.grader import pure_judgement
from olympus_platform.solver.typmath import Unsupported, to_sympy

logging.getLogger("math_verify").setLevel(logging.ERROR)  # it warns on every call when its own timeouts are off


def _key_value(key: str) -> str:
    k = re.sub(r"\bquad\b", " ", key).strip()
    m = re.match(r"^\s*(?:Pr\([^()]*\)|[^=<>]*\([^=<>]*\))\s*=(?!=)(.+)$", k)  # 'Pr(X>t)=...', "F'(x)=..." -> right-hand side
    return m.group(1).strip() if m else k


def _sym_equal(a: str, b: str) -> bool | None:
    a, b = _rhs(a), _rhs(b)
    try:
        ea = to_sympy(a) if not isinstance(a, sp.Basic) else a
        eb = sp.sympify(b) if "Derivative" in b or "**" in b else to_sympy(b)
    except (Unsupported, sp.SympifyError, TypeError):
        return None
    try:
        return sp.simplify(ea - eb) == 0
    except (TypeError, ValueError):
        return None


def _rhs(x: str) -> str:
    """Drop a named left-hand side ('t=', 'F(x)=', "u_2'(x)=") so only the value is compared."""
    return re.sub(r"^\s*(?:Pr\([^()]*\)|[A-Za-z]\w*(?:'?\([^=<>]*\))?)\s*=(?!=)\s*", "", x)


def _math_verify(a: str, b: str) -> str:
    """Second opinion. Both sides are given to Math-Verify as standard LaTeX (from the same typst reading the grader
    uses), because Math-Verify cannot read the paper's typst notation (implicit products, 'cos^3 (x)')."""
    try:
        from math_verify import (
            ExprExtractionConfig,
            LatexExtractionConfig,
            parse,
            verify,
        )
    except ImportError:
        return "unavailable"

    def mv(x: str):
        # timeouts off: Math-Verify's timeout spawns processes, which fail under Windows services
        x = _rhs(x)
        if "," in x or ";" in x or re.search(r"[<>{}\[\]]|\bor\b|\bin\b", x):
            return parse(x.replace("^", "**").replace(";", ","), extraction_config=[ExprExtractionConfig()], parsing_timeout=None)
        try:
            tex = sp.latex(sp.sympify(x.replace("^", "**")) if "**" in x or "*" in x else to_sympy(x))
        except (Unsupported, sp.SympifyError, TypeError, SyntaxError):
            return parse(x.replace("^", "**"), extraction_config=[ExprExtractionConfig()], parsing_timeout=None)
        return parse(f"${tex}$", extraction_config=[LatexExtractionConfig()], parsing_timeout=None)
    if any(re.search(r"\w'\(|Derivative\(", x) for x in (a, b)):
        return "out_of_scope"  # derivatives of unspecified functions: outside what Math-Verify parses reliably
    sa, sb = parse_answer(a), parse_answer(b)
    if sa is not None and sb is not None and sa.kind == sb.kind == "set":
        # a set of values in any spelling ('k in {-2, 1}', '1, -2', 'k=2 or k=-1'): Math-Verify reads 'k in {..}' and
        # "or" unreliably, so each side is given as its own values, in its own order, as one LaTeX set
        # (its plain-expression reader keeps only the last element of '{1, -2}'; its LaTeX reader reads sets)
        try:
            ta, tb = (parse(r"$\{" + ", ".join(sp.latex(v) for v in x.value) + r"\}$", extraction_config=[LatexExtractionConfig()],
                            parsing_timeout=None) for x in (sa, sb))
            if not ta or not tb:
                return "unparsed"
            return "agree" if verify(ta, tb, timeout_seconds=None) else "disagree"
        except Exception:  # noqa: BLE001 - third-party parser; any failure means "no opinion"
            return "error"
    try:
        pa, pb = mv(a), mv(b)
        if not pa or not pb:
            return "unparsed"
        return "agree" if verify(pa, pb, timeout_seconds=None) else "disagree"
    except Exception:  # noqa: BLE001 - third-party parser; any failure means "no opinion"
        return "error"


def _norm_label(s: str) -> str:
    return re.sub(r"[\s_]|quad", "", s).replace("'", "")


def _key_checks(key: str, context: str) -> str | None:
    """Reasons a key cannot be trusted whatever its final value: a chain of working that does not hold, or a label
    (event or function) that is not the one the question is about."""
    k = re.sub(r"\bquad\b", " ", key)
    sides = re.split(r"(?<![<>!=])=(?!=)", k)
    if len(sides) >= 3 or (len(sides) == 2 and not re.match(r"^\s*[A-Za-z]\w*('?\([^=<>]*\))?\s*$", sides[0])):
        vals = []
        for sd in sides:
            try:
                vals.append(to_sympy(sd))
            except Unsupported:
                vals = []
                break  # not a numeric chain (e.g. 'Pr(X=1)=...'); the label checks below still apply
        if vals and all(v.is_number for v in vals) and any(sp.simplify(v - vals[-1]) != 0 for v in vals):
            return "the key's own working does not hold (its sides are not equal)"
    m = re.match(r"^\s*(Pr\([^=]*?[=<>][^)]*\))\s*=", k)
    asked = re.findall(r"Pr\([^$]*?\)", context)
    if m and asked and _norm_label(m.group(1)) not in {_norm_label(a) for a in asked}:
        return f"key is labelled {m.group(1)} but the question asks for {asked[0]}"
    m = re.match(r"^\s*([A-Za-z](?:_?\d)?)'?\s*\(", k)
    if m and "'" in k.split("=")[0] and _norm_label(m.group(1)) not in _norm_label(context):
        return f"key is about {m.group(1)}, which the question does not define"
    return None


def compare(result, key: str, context: str = "") -> dict:
    if result.status != "solved":
        return {"verdict": "no_solution", "reason": result.reason}
    bad = _key_checks(key, context)
    if bad:
        return {"verdict": "key_rejected", "key": key, "reason": bad}
    kv = _key_value(key)
    named = {n: v.strip() for n, v in re.findall(r"\b([A-Za-z]|lambda)\s*=\s*([^,;]+?)(?=\s*(?:,|;|$|quad))", re.sub(r"\bquad\b", ",", key))}
    solved_names = {n for n in result.components if re.fullmatch(r"[A-Za-z]|lambda", n)}
    if named and set(named) <= solved_names and set(named) != solved_names:
        return {"verdict": "key_incomplete", "key": key, "reason": f"key gives {sorted(named)} but the part determines {sorted(solved_names)}"}
    comps = {n: v for n, v in result.components.items() if not result.primary or n in result.primary}
    cands = [c for vals in comps.values() for c in vals] or [result.answer]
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


def _adjudicate_mc(q, r):
    """Confirm an MC key only when the independently chosen option is the keyed option AND that option equals the
    author's value key (when one exists). Anything else is disputed or unchecked, and is not auto-graded."""
    marks = sum(p.marks for p in q.parts)
    row = {"part": q.parts[0].id, "marks": marks, "solver": r.status, "solver_answer": f"{r.choice} ({r.value})" if r.choice else r.value,
           "solver_reason": r.reason, "key_before": "unchecked", "mc": True}
    fk = next((k for p in q.parts for k in p.answer_keys if k.role == "final"), None)
    keyed = next((o for o in q.options if o.strip().upper().startswith(f"{q.mc_key}.")), None) if q.mc_key else None
    status, verdict, why = "unchecked", "no_solution", r.reason
    if r.status == "solved" and q.mc_key:
        if r.choice != q.mc_key:
            status, verdict, why = "disputed", "conflict", f"independent choice {r.choice}, key {q.mc_key}"
        elif fk is not None and keyed and not _sym_equal(keyed.split(".", 1)[1], fk.answer):
            status, verdict, why = "disputed", "key_rejected", "keyed option differs from the author's value key"
        else:
            status, verdict, why = "confirmed", "agree", ""
    row.update(verdict=verdict, verdict_reason=why, key_after="trusted" if status == "confirmed" else "untrusted")
    parts = q.parts
    if status == "confirmed" and fk is not None:
        parts = tuple(p.model_copy(update={"answer_keys": tuple(
            k.model_copy(update={"verified": True, "engine": "olympus-solver/1+olympus-adjudicate/1"}) if k is fk else k
            for k in p.answer_keys)}) for p in q.parts)
    return q.model_copy(update={"mc_key_status": status, "parts": parts}), row


def second_demand_key(part, result, fk, solver: str):
    """A part asking for exactly two values ('the range and the asymptote') whose stated key covers one of them: when
    the independent solver gives both, one equal to the confirmed key and the other equal to a value the marking
    criteria state, the second value is verified by the same two-source rule and keyed for grading."""
    from olympus_platform.grading.answers import parse_answer
    from olympus_platform.grading.grader import (
        _safe_equiv,
        rubric_values,
        value_pair_request,
    )
    from olympus_platform.learner import models as M

    if result.status != "solved" or not value_pair_request(part.text) or len(result.components) != 2 \
            or (result.primary and len(result.primary) != 2):  # a component the solver marks as working is not asked for
        return None
    if any(k.params.get("demand") for k in part.answer_keys):
        return None
    kv = parse_answer(fk.answer)
    rv = rubric_values(part)
    comps = [(n, v[0], parse_answer(v[0])) for n, v in result.components.items() if len(v) == 1]
    if kv is None or len(comps) != 2 or any(a is None for _n, _v, a in comps):
        return None
    keyed = [c for c in comps if _safe_equiv(c[2], kv)]
    other = [c for c in comps if not _safe_equiv(c[2], kv)]
    if len(keyed) != 1 or len(other) != 1 or not any(_safe_equiv(other[0][2], v) for v in rv):
        return None
    name, value, _a = other[0]
    return M.AnswerKey(operation=f"demand:{name}", answer=value, role="intermediate", source="rubric", verified=True,
                       engine=f"{solver}+olympus-adjudicate/1", params={"demand": name})


def adjudicate_questions(questions: list) -> tuple[list, dict]:
    """Run the independent solver on each written question's student view; trust a stated final key only when the
    independent result agrees. Returns (questions with updated keys, report)."""
    from olympus_platform.solver.independent import SOLVER, solve_question
    from olympus_platform.solver.mc import solve_mc

    out, rows = [], []
    for q in questions:
        if q.kind == "multiple_choice":
            q2, row = _adjudicate_mc(q, solve_mc(student_view(q)))
            out.append(q2)
            rows.append(row)
            continue
        res = {r.part_id: r for r in solve_question(student_view(q))}
        parts = []
        for prt in q.parts:
            r = res[prt.id]
            fk = next((k for k in prt.answer_keys if k.role == "final"), None)
            row = {"part": prt.id, "marks": prt.marks, "solver": r.status, "solver_answer": r.answer, "solver_reason": r.reason,
                   "key_before": None if fk is None else ("trusted" if fk.verified else "untrusted")}
            if fk is not None and pure_judgement(prt.text):
                # 'Assess this claim': the answer is a conclusion, and the stated value may be the quantity the
                # conclusion rejects. Agreement on that value confirms nothing, so the key stays as it was.
                row.update(verdict="judgement", verdict_reason="the part asks for a judgement; a value cannot confirm it",
                           key_after=row["key_before"])
            elif fk is not None:
                cmp = compare(r, fk.answer, q.context_text + " " + prt.text)
                row["verdict"] = cmp["verdict"]
                row["verdict_reason"] = cmp.get("reason", "")
                row["math_verify"] = cmp.get("math_verify")
                if cmp["verdict"] == "agree" and not fk.verified:
                    keys = tuple(k.model_copy(update={"verified": True, "engine": f"{SOLVER}+olympus-adjudicate/1"}) if k is fk else k
                                 for k in prt.answer_keys)
                    prt = prt.model_copy(update={"answer_keys": keys})
                    row["key_after"] = "trusted"
                else:
                    row["key_after"] = row["key_before"]
                if cmp["verdict"] == "agree" and (dk := second_demand_key(prt, r, fk, SOLVER)) is not None:
                    prt = prt.model_copy(update={"answer_keys": (*prt.answer_keys, dk)})
                    row["second_demand"] = {dk.params["demand"]: dk.answer}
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
        "verdicts": {v: sum(r.get("verdict") == v for r in rows) for v in ("agree", "conflict", "key_rejected", "key_incomplete", "judgement",
                                                                           "incomparable", "no_solution")},
        # what the teacher must look at, with the independent result as a suggestion (never applied automatically)
        "teacher_review": [{"part": r["part"], "verdict": r["verdict"], "solver_suggests": r["solver_answer"],
                            "why": r.get("verdict_reason", "")} for r in rows
                           if r.get("verdict") in ("conflict", "key_rejected", "key_incomplete", "judgement")],
        "newly_trusted_marks": sum(r["marks"] for r in rows if r.get("key_before") in ("untrusted", "unchecked")
                                   and r.get("key_after") == "trusted"),
        "mc": {s: sum(1 for r in rows if r.get("mc") and r.get("verdict") == v) for s, v in
               (("confirmed", "agree"), ("disputed", "conflict"), ("value_key_mismatch", "key_rejected"), ("unchecked", "no_solution"))},
        "rows": rows,
    }
    return out, summary

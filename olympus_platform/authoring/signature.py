"""Structure signatures and diversity measures (frozen in protocol/frozen-2026-12-22.json).

signature = (function families of the hidden mathematics, ordered task chain of the parts)
- function families are classified by the CAS from the definitions (never from the author's own description);
- the task chain is tagged by an independent model from the student text only.
Two items are a duplicate structure when both components are equal.
"""

from __future__ import annotations

import itertools
import json

import sympy as sp

from olympus_platform.authoring import safe_math as SM
from olympus_platform.authoring.schema import TAG_SCHEMA
from olympus_platform.gateway.tasks import run_task


def families(expr) -> set[str]:
    """CAS classification of one expression into Methods function families."""
    out = set()
    if expr is None:
        return out
    if isinstance(expr, sp.Lambda):
        expr = expr.expr
    if not isinstance(expr, sp.Basic):
        return out
    if expr.has(sp.Piecewise):
        out.add("piecewise")
    if expr.has(sp.exp) or any(isinstance(a, sp.Pow) and a.base == sp.E for a in sp.preorder_traversal(expr)):
        out.add("exponential")
    if expr.has(sp.log):
        out.add("logarithmic")
    if expr.has(sp.sin) or expr.has(sp.cos) or expr.has(sp.tan):
        out.add("circular")
    for a in sp.preorder_traversal(expr):
        if isinstance(a, sp.Pow) and a.exp.is_Rational and not a.exp.is_Integer and a.base.free_symbols:
            out.add("root_power")
        if isinstance(a, sp.Pow) and a.exp.is_negative and a.base.free_symbols:
            out.add("rational")
    if not out and expr.free_symbols:
        sym = next(iter(expr.free_symbols))
        try:
            d = sp.degree(sp.Poly(expr, sym))
            out.add("linear" if d <= 1 else "quadratic" if d == 2 else "cubic" if d == 3 else "polynomial_high")
        except (sp.PolynomialError, sp.GeneratorsNeeded):
            out.add("other")
    if len([f for f in out if f != "piecewise"]) > 1:
        out.add("combined")
    return out


def item_families(item: dict) -> set[str]:
    fams = set()
    try:
        names = SM.define(item.get("definitions", []))
    except Exception:  # noqa: BLE001
        return {"unparsed"}
    for d in item.get("definitions", []):
        fams |= families(names.get(d["name"] + "_expr"))
    if any(n.startswith("VCE.MM.U34.AOS4") for n in item.get("nodes", [])) and not fams:
        fams.add("discrete_probability")
    return fams or {"constant_only"}


TAG_SYSTEM = """You classify VCE Mathematical Methods questions for a structure study. For each question, from its
student-visible text only, list the function families involved, the context domain, and for every part the single
task type that best describes what the student must do, and whether the part uses the result of an earlier part.
Also name the overall solution strategy in a short phrase."""


def tag(gw, items: list[tuple[str, str]], school_id="olympus-dev") -> dict:
    """items: [(id, student text)] -> {id: tag}. One call for up to ~12 items."""
    prompt = "\n\n".join(f"### {iid}\n{text}" for iid, text in items)
    r = run_task(gw, "task_tagging", school_id=school_id, prompt=prompt, system=TAG_SYSTEM, schema=TAG_SCHEMA,
                 prompt_version="tag-v1")
    return {t["id"]: t for t in r.data["items"]}, (r.cost_usd or 0.0)


def signature(fams: set[str], tagged: dict) -> tuple:
    return (tuple(sorted(fams)), tuple(p["task_type"] for p in tagged.get("parts", [])))


def jaccard_distance(a, b) -> float:
    A, B = set(a), set(b)
    return 1.0 - (len(A & B) / len(A | B) if A | B else 1.0)


def group_diversity(sigs: list[tuple]) -> dict:
    pairs = list(itertools.combinations(range(len(sigs)), 2))
    dup = [(i, j) for i, j in pairs if sigs[i] == sigs[j]]
    same_tasks = [(i, j) for i, j in pairs if sigs[i][1] == sigs[j][1]]
    same_fams = [(i, j) for i, j in pairs if sigs[i][0] == sigs[j][0]]
    jd = [jaccard_distance(sigs[i][1], sigs[j][1]) for i, j in pairs]
    return {"items": len(sigs), "pairs": len(pairs), "duplicate_pairs": len(dup), "same_task_chain_pairs": len(same_tasks),
            "same_family_pairs": len(same_fams), "mean_task_jaccard_distance": round(sum(jd) / len(jd), 3) if jd else None,
            "distinct_signatures": len(set(sigs)),
            "pass": len(dup) <= 1 and (sum(jd) / len(jd) if jd else 0) >= 0.5}


def dumps(sig) -> str:
    return json.dumps(sig)

"""Bring curriculum (TITAN) and generated assessments (OLYMPUS sealed bundles) into the learner store."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import models as M


def curriculum_nodes(subject: str = "MM"):
    """U3/4 + U1/2 nodes from TITAN get_curriculum (official Study Design structure)."""
    from titan_ki import service

    env = service.call("get_curriculum", {"subject": subject})
    if env.get("status") != "ok":
        raise RuntimeError(f"TITAN get_curriculum failed: {env.get('error')}")
    r = env["result"]
    version = r.get("study_design", {}).get("version") if isinstance(r.get("study_design"), dict) else str(r.get("study_design"))
    out = []
    for n in r["nodes"]:
        out.append(M.CurriculumNode(
            id=n["id"], subject=subject, type=n["type"], name=n["name"],
            area_of_study=n.get("area_of_study") or (n["id"] if n["type"] == "area_of_study" else None),
            unit=n.get("unit") or (n["id"].split(".")[2] if n["id"].count(".") >= 2 else None),
            math_objects=tuple(n.get("math_objects") or ()),
            curriculum_version=version or "vcaa-mathematics-sd-2023-2027",
            source_sha256=(n.get("source_locator") or {}).get("sha256"),
        ))
    return out


BIN = {"add": " + ", "sub": " - ", "mul": "*", "div": "/", "pow": "^"}


def expr_text(e) -> str:
    """Plain text for an OLYMPUS expression tree (student-visible MC options)."""
    op, args = e.get("op"), e.get("args") or []
    if op in ("integer", "rational", "real", "decimal", "symbol"):
        return str(e.get("value"))
    if op == "neg" and len(args) == 1:
        return "-" + _wrap(args[0])
    if op in BIN and args:
        return BIN[op].join(_wrap(a) for a in args).replace("+ -", "- ")
    if op == "function" or op == "call":
        return f"{e.get('value')}({', '.join(expr_text(a) for a in args)})"
    if args:
        return f"{op}({', '.join(expr_text(a) for a in args)})"
    return str(e.get("value", op))


def _wrap(e) -> str:
    t = expr_text(e)
    return f"({t})" if e.get("op") in ("add", "sub") or (t.startswith("-") and e.get("op") != "integer") else t


def _norm(pid: str) -> str:
    return pid.replace(".", "")


def _verification(qual: dict) -> dict:
    """Independent-solve decision per part from the sealed paper's qualification.json."""
    out = {}
    for p in qual.get("parts", []):
        d = p.get("decision")
        out[_norm(p["id"])] = "verified" if d == "MATCH" else "manual" if d == "MANUAL" else "unverified"
    return out


def classify(subject, context, parts):
    from titan_ki import service

    env = service.call("classify_item", {"subject": subject, "stem": context,
                                         "parts": [{"label": p["id"], "text": p.get("text", ""), "marks": p.get("marks")} for p in parts]})
    if env.get("status") != "ok":
        return {}
    return {p["label"]: p for p in env["result"]["parts"]}


def assessments_from_bundle(paper_dir: str | Path, school_id: str, created_by: str, subject: str = "MM"):
    """One Assessment per exam paper in a sealed OLYMPUS bundle. Status DRAFT, production HOLD."""
    paper_dir = Path(paper_dir)
    raw = (paper_dir / "bundle.json").read_bytes()
    bundle = json.loads(raw)
    if bundle.get("production") != "HOLD":
        raise ValueError("bundle is not on HOLD")
    qual = json.loads((paper_dir / "qualification.json").read_bytes()) if (paper_dir / "qualification.json").exists() else {}
    ver = _verification(qual)
    bsha = hashlib.sha256(raw).hexdigest()
    result = []
    for paper in bundle["papers"]:
        exam = paper["exam"]
        aid = f"{exam['paper_id']}-{bsha[:12]}"
        questions = []
        for q in exam["questions"]:
            ctx = q["context"].get("text", "")
            labels = classify(subject, ctx, q["parts"])
            prereq = (q.get("dependencies") or {}).get("prerequisites") or {}
            parts = []
            for p in q["parts"]:
                lab = labels.get(p["id"], {})
                v = ver.get(_norm(p["id"])) or (ver.get(q["id"]) if len(q["parts"]) == 1 else None) or "unverified"
                parts.append(M.QuestionPart(
                    id=f"{aid}:{p['id']}", question_id=f"{aid}:{q['id']}", marks=int(p["marks"]), text=p.get("text", ""),
                    curriculum_nodes=tuple(c["node"] for c in lab.get("curriculum_nodes", [])[:2]),
                    skills=tuple(lab.get("skills", ())),
                    depends_on=tuple(f"{aid}:{d}" for d in prereq.get(p["id"], [])),
                    rubric=tuple(M.Rubric(description=r["description"], marks=int(r["marks"])) for r in p.get("rubric", [])),
                    solution=tuple(s.get("working", "") for s in p.get("solution", [])),
                    verification=v,
                ))
            opts = tuple(f"{o.get('label', '?')}. {expr_text(o['expression'])}" for o in q.get("options") or ())
            questions.append(M.Question(
                id=f"{aid}:{q['id']}", assessment_id=aid, number=q["id"],
                kind="multiple_choice" if q.get("options") else ("extended_response" if len(parts) > 1 else "short_answer"),
                context_text=ctx, options=opts,
                curriculum_area=(q.get("curriculum") or {}).get("area"),
                difficulty_target=(q.get("difficulty") or {}).get("target"),
                parts=tuple(parts),
            ))
        bp = exam["blueprint"]
        a = M.Assessment(
            id=aid, school_id=school_id, title=f"Mathematical Methods {exam['paper_id']}", subject=subject, kind="exam",
            total_marks=sum(p.marks for q in questions for p in q.parts), minutes=bp.get("minutes"),
            technology="CAS" if bp.get("technology") else "none",
            source={"bundle_sha256": bsha, "protocol": bundle["protocol"], "engines": bundle.get("edition", {}).get("engines")
                    if isinstance(bundle.get("edition"), dict) else None, "paper_version": exam.get("version")},
            created_by=created_by,
        )
        result.append((a, questions))
    return result

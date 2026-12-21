"""Adaptive quiz assembly (olympus-adaptive/1).

Builds quizzes from the school's item bank: questions of assessments a teacher has REVIEWED or
PUBLISHED. Whole questions are taken so their context and part dependencies stay intact.

- Common block: the same questions for the whole class, picked for the nodes where the class is
  weakest. They are analysed separately from personal work so class trends stay comparable.
- Personal block: picked per student by need = sum over the question's nodes of (1 - mastery
  estimate). Nodes with insufficient evidence count as 0.6, so unexplored skills get probed. Seen
  questions are excluded, auto-markable items (trusted keys) are preferred, and difficulty follows
  the node's level (not_yet -> short, emerging/developing -> standard, secure -> stretch).
- Diagnostic quiz for a new student: at least one short question per area of study, balanced by
  marks.

Nothing is assigned here. The result is a DRAFT Assessment that goes through the same teacher
review and publish gate as any exam (ADR-0002). Where the bank has no unseen item for a needed
node, a generation request is returned for the teacher to approve.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict

from olympus_platform.learner import models as M

ENGINE = "olympus-adaptive/1"
UNKNOWN_NEED = 0.6
DIFF_FOR_LEVEL = {"not_yet": "short", "emerging": "standard", "developing": "standard", "secure": "stretch",
                  "insufficient_evidence": "standard"}


def _tiebreak(seed: str, qid: str) -> str:
    return hashlib.sha256(f"{seed}:{qid}".encode()).hexdigest()


def q_nodes(q: M.Question):
    out = []
    for p in q.parts:
        for n in p.curriculum_nodes[:1]:
            if n not in out:
                out.append(n)
    return out


def q_marks(q: M.Question) -> int:
    return sum(p.marks for p in q.parts)


def auto_markable(q: M.Question) -> float:
    if q.kind == "multiple_choice":
        return 1.0
    tot = q_marks(q)
    ok = sum(p.marks for p in q.parts if any(k.role == "final" and k.verified for k in p.answer_keys))
    return ok / tot if tot else 0.0


def need(q: M.Question, mastery: dict[str, dict]) -> float:
    total = 0.0
    for n in q_nodes(q):
        m = mastery.get(n)
        total += UNKNOWN_NEED if (m is None or m["level"] == "insufficient_evidence") else (1 - m["estimate"])
    return total


def _diff_fit(q: M.Question, mastery: dict[str, dict]) -> float:
    levels = [mastery.get(n, {}).get("level", "insufficient_evidence") for n in q_nodes(q)]
    want = {DIFF_FOR_LEVEL[x] for x in levels}
    return 1.0 if (q.difficulty_target in want) else 0.0


MIN_NEED = 0.25


def pick(bank, score, target_marks, seed, exclude=(), max_per_node=2, min_need=None):
    chosen, marks, per_node = [], 0, defaultdict(int)
    ranked = sorted((q for q in bank if q.id not in exclude), key=lambda q: (-score(q), _tiebreak(seed, q.id)))
    for q in ranked:
        qm = q_marks(q)
        if marks + qm > target_marks or score(q) <= 0:
            continue
        if min_need is not None and min_need(q) < MIN_NEED:
            continue
        nodes = q_nodes(q)
        if any(per_node[n] >= max_per_node for n in nodes):
            continue
        chosen.append(q)
        marks += qm
        for n in nodes:
            per_node[n] += 1
        if marks >= target_marks:
            break
    return chosen, marks


def class_mastery(per_student: dict[str, dict[str, dict]]) -> dict[str, dict]:
    acc = defaultdict(list)
    for m in per_student.values():
        for n, s in m.items():
            if s["level"] != "insufficient_evidence":
                acc[n].append(s["estimate"])
    return {n: {"estimate": sum(v) / len(v), "level": "developing"} for n, v in acc.items()}


def _qkey(q: M.Question) -> str:
    return f"{q.number}-{hashlib.sha256(q.id.encode()).hexdigest()[:6]}"


def _copy(q: M.Question, aid: str, block: str) -> M.Question:
    nid = f"{aid}:{block}:{_qkey(q)}"
    parts = tuple(p.model_copy(update={"id": f"{nid}:{p.id.split(':')[-1]}", "question_id": nid,
                                       "depends_on": tuple(f"{nid}:{d.split(':')[-1]}" for d in p.depends_on)})
                  for p in q.parts)
    return q.model_copy(update={"id": nid, "assessment_id": aid, "parts": parts})


def build_quizzes(*, quiz_id: str, school_id: str, created_by: str, bank, per_student_mastery: dict, seen: dict,
                  common_marks: int = 6, personal_marks: int = 10, seed: str = "olympus", subject: str = "MM"):
    """One DRAFT quiz per student: an identical common block (same bank items for the class, tagged
    with one `common_block` id) plus that student's personal block. Returns [(student_id, Assessment,
    questions, plan)]."""
    cm = class_mastery(per_student_mastery)
    all_seen = set().union(*seen.values()) if seen else set()
    common, cmarks = pick(bank, lambda q: need(q, cm) * (0.5 + auto_markable(q)), common_marks, seed + ":common", all_seen,
                          max_per_node=1, min_need=lambda q: need(q, cm))
    common_ids = [q.id for q in common]
    block = hashlib.sha256(("|".join(sorted(common_ids)) + seed).encode()).hexdigest()[:16]
    out = []
    for sid, m in sorted(per_student_mastery.items()):
        ex = set(seen.get(sid, ())) | set(common_ids)

        def sc(q, m=m):
            return need(q, m) * (0.5 + auto_markable(q)) * (1.0 + 0.3 * _diff_fit(q, m))

        mine, pmarks = pick(bank, sc, personal_marks, f"{seed}:{sid}", ex, min_need=lambda q, m=m: need(q, m))
        weak = [n for n, st in sorted(m.items(), key=lambda kv: kv[1]["estimate"]) if st["level"] in ("not_yet", "emerging")]
        covered = {n for q in mine for n in q_nodes(q)}
        gen = [{"node": n, "reason": "no unseen reviewed item in the bank", "difficulty": DIFF_FOR_LEVEL[m[n]["level"]]}
               for n in weak if n not in covered][:3]
        aid = f"{quiz_id}-{sid}"
        qs = [_copy(q, aid, "C") for q in common] + [_copy(q, aid, "P") for q in mine]
        blocks = {c.id: ("common" if c.id.split(":")[1] == "C" else "personal") for c in qs}
        origin = {c.id: q.id for c, q in zip(qs, list(common) + list(mine), strict=True)}
        plan = {"personal": [q.id for q in mine], "personal_marks": pmarks, "generation_requests": gen,
                "need": round(sum(need(q, m) for q in mine), 3)}
        a = M.Assessment(id=aid, school_id=school_id, title="Adaptive quiz", subject=subject, kind="quiz",
                         total_marks=sum(q_marks(q) for q in qs),
                         source={"engine": ENGINE, "seed": seed, "student": sid, "common_block": block, "common_marks": cmarks,
                                 "blocks": blocks, "bank_origin": origin, "plan": plan},
                         created_by=created_by)
        out.append((sid, a, qs, plan))
    return out


def build_diagnostic(*, quiz_id: str, school_id: str, created_by: str, bank, node_area: dict[str, str],
                     per_area: int = 1, max_marks: int = 16, seed: str = "olympus", subject: str = "MM"):
    by_area = defaultdict(list)
    for q in bank:
        areas = {node_area.get(n) for n in q_nodes(q)} - {None}
        for a in areas:
            by_area[a].append(q)
    chosen, used, marks = [], set(), 0
    for area in sorted(by_area):
        cands = sorted((q for q in by_area[area] if q.id not in used),
                       key=lambda q: (q.difficulty_target != "short", q_marks(q), -auto_markable(q), _tiebreak(seed, q.id)))
        for q in cands[:per_area]:
            if marks + q_marks(q) <= max_marks:
                chosen.append(q)
                used.add(q.id)
                marks += q_marks(q)
    questions = [_copy(q, quiz_id, "D") for q in chosen]
    a = M.Assessment(id=quiz_id, school_id=school_id, title="Diagnostic quiz", subject=subject, kind="diagnostic",
                     total_marks=marks, source={"engine": ENGINE, "seed": seed, "areas": sorted(by_area),
                                                "bank_origin": {c.id: q.id for c, q in zip(questions, chosen, strict=True)}},
                     created_by=created_by)
    return a, questions

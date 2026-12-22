"""Adaptive Assessment Builder (olympus-builder/1): one service for daily practice, class quizzes, weekly, monthly,
term, annual and mock examinations.

A teacher sets the plan: which chapter nodes, how many common questions for the whole class and how many personal
questions per student. For each student the personal targets come from evidence:
  1. nodes in state needs_reinforcement or regressed (worst first), then learning nodes with recurring error types;
  2. nodes in insufficient_evidence or pending_grading are probed, never treated as weak.
Personal questions are taken from the reviewed original bank when an item exists whose *structure* the student has
not met (so success shows transfer, not template repetition); otherwise a new item is authored by AI and must pass
CAS verification, independent solving and review before it is used. Common and personal results are kept apart
(blocks), so class comparisons use only the common block. The result is a DRAFT for teacher review.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from olympus_platform.adaptive.assemble import _copy, auto_markable, q_marks, q_nodes
from olympus_platform.learner import models as M

BUILDER = "olympus-builder/1"
PERIODS = {
    "daily": {"window_days": 7, "new": 1.0, "review": 0.0},
    "class_quiz": {"window_days": 14, "new": 0.8, "review": 0.2},
    "weekly": {"window_days": 7, "new": 0.6, "review": 0.4},
    "monthly": {"window_days": 31, "new": 0.4, "review": 0.6},
    "term": {"window_days": 92, "new": 0.3, "review": 0.7},
    "annual": {"window_days": 366, "new": 0.2, "review": 0.8},
    "mock_exam": {"window_days": 366, "new": 0.0, "review": 1.0},
}
WEAK = ("needs_reinforcement", "regressed")


@dataclass
class Plan:
    period: str
    chapter_nodes: list[str]
    n_common: int = 8
    n_personal: int = 2
    seed: str = "olympus"
    allow_generation: bool = True
    title: str = ""
    teacher_targets: dict = field(default_factory=dict)  # student -> nodes the teacher wants targeted next (overrides)


def structure_key(q: M.Question) -> str:
    """The question's mathematical structure: its task chain and node set (not its numbers or wording)."""
    chain = "->".join(s for p in q.parts for s in p.skills) or q.kind
    return hashlib.sha256(f"{chain}|{','.join(sorted(q_nodes(q)))}".encode()).hexdigest()[:12]


def targets_for(states: dict[str, dict], diagnoses: list[str], plan: Plan, student: str) -> list[dict]:
    if plan.teacher_targets.get(student):
        return [{"node": n, "reason": "teacher target", "errors": []} for n in plan.teacher_targets[student]]
    weak = sorted((s for s in states.values() if s["state"] in WEAK), key=lambda s: (s["state"] != "regressed", s["estimate"] or 0))
    out = [{"node": s["node"], "reason": s["state"], "errors": list(s["misconceptions"])} for s in weak]
    learning = sorted((s for s in states.values() if s["state"] == "learning" and s["misconceptions"]), key=lambda s: s["estimate"] or 0)
    out += [{"node": s["node"], "reason": "learning, recurring errors", "errors": list(s["misconceptions"])} for s in learning]
    # not enough graded evidence to judge: probe (lost marks first), never treated as weak
    probe = sorted((s for s in states.values() if s["state"] in ("insufficient_evidence", "pending_grading")),
                   key=lambda s: (-(len(s["misconceptions"])), s["recent_rate"] if s["recent_rate"] is not None else 1.0, s["node"]))
    out += [{"node": s["node"], "reason": f"probe: {s['state'].replace('_', ' ')}", "errors": list(s["misconceptions"])} for s in probe]
    return out


def choose_common(bank: list[M.Question], plan: Plan, class_states: dict[str, dict], seen_any: set[str]) -> list[M.Question]:
    def score(q):
        nodes = q_nodes(q)
        in_chapter = any(n in plan.chapter_nodes for n in nodes)
        need = sum(1 - (class_states.get(n, {}).get("estimate") or 0.4) for n in nodes)
        mix = PERIODS[plan.period]
        return (in_chapter * mix["new"] + (not in_chapter) * mix["review"] + 0.01) * (0.5 + need) * (0.5 + auto_markable(q))

    cands = [q for q in bank if q.id not in seen_any and q.kind != "multiple_choice" or q.kind == "multiple_choice" and q.id not in seen_any]
    cands.sort(key=lambda q: (-score(q), hashlib.sha256(f"{plan.seed}:{q.id}".encode()).hexdigest()))
    out, used_struct = [], set()
    for q in cands:
        k = structure_key(q)
        if k in used_struct:
            continue
        out.append(q)
        used_struct.add(k)
        if len(out) >= plan.n_common:
            break
    return out


def choose_personal(bank, targets, seen_structures: set[str], exclude: set[str], n: int):
    picked, gaps = [], []
    for t in targets:
        if len(picked) >= n:
            break
        cands = [q for q in bank if t["node"] in q_nodes(q) and q.id not in exclude and structure_key(q) not in seen_structures
                 and all(structure_key(q) != structure_key(p) for p, _ in picked)]
        cands.sort(key=lambda q: (-auto_markable(q), q_marks(q)))
        if cands:
            picked.append((cands[0], t))
        else:
            gaps.append(t)
    return picked, gaps


def assemble(*, quiz_id: str, school_id: str, created_by: str, plan: Plan, common, personal_by_student: dict):
    out = []
    block = hashlib.sha256(("|".join(sorted(q.id for q in common)) + plan.seed).encode()).hexdigest()[:16]
    for sid, picks in sorted(personal_by_student.items()):
        aid = f"{quiz_id}-{sid}"
        qs = [_copy(q, aid, "C") for q in common] + [_copy(q, aid, "P") for q, _ in picks]
        blocks = {c.id: ("common" if c.id.split(":")[1] == "C" else "personal") for c in qs}
        origin = {c.id: q.id for c, q in zip(qs, [*common, *(q for q, _ in picks)], strict=True)}
        why = {c.id: t for c, (q, t) in zip(qs[len(common):], picks, strict=True)}
        a = M.Assessment(id=aid, school_id=school_id, title=plan.title or f"{plan.period.replace('_', ' ').title()} assessment",
                         subject="MM", kind="exam" if plan.period in ("term", "annual", "mock_exam") else "quiz",
                         total_marks=sum(q_marks(q) for q in qs),
                         source={"engine": BUILDER, "period": plan.period, "student": sid, "common_block": block, "blocks": blocks,
                                 "bank_origin": origin, "personal_targets": why, "structures": {c.id: structure_key(c) for c in qs}},
                         created_by=created_by)
        out.append((sid, a, qs))
    return out

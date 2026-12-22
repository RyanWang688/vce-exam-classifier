"""Knowledge states for teaching decisions (olympus-knowledge-states/1).

The Beta evidence model (model.py) gives an explainable estimate per node. Teaching needs a state, and a state
must not overclaim:

  pending_grading         the node's recent marks are mostly still waiting for a teacher; no judgement yet
  insufficient_evidence   fewer than MIN_EVIDENCE weighted marks (unanswered / unreadable parts add nothing)
  mastered                estimate >= 0.8, lower bound >= 0.6, AND correct work on at least TRANSFER distinct
                          question structures (repeating one template cannot make a student "mastered")
  regressed               earlier evidence was strong (>= 0.75) but the most recent evidence is weak (< 0.5)
  needs_reinforcement     estimate < 0.5 with enough evidence
  learning                everything in between

BKT and IRT stay off until model.readiness() says the data could support them (simulated learners never count).
"""

from __future__ import annotations

from datetime import UTC, datetime

from olympus_platform.mastery import model

STATES_MODEL = "olympus-knowledge-states/1"
TRANSFER = 2
RECENT_DAYS = 21.0


def _structure(item: model.Item, structure_of: dict) -> str:
    return structure_of.get(item.part_id, item.part_id.rsplit(":", 1)[0])


def node_states(items: list[model.Item], structure_of: dict | None = None, now: datetime | None = None) -> dict[str, dict]:
    """items: mastery items (all evidence, any status); structure_of: part id -> structure key of its source item."""
    now = now or datetime.now(UTC)
    structure_of = structure_of or {}
    summaries = {n: model.summarise(s) for n, s in model.accumulate(items, now).items()}
    by_node: dict[str, list[model.Item]] = {}
    for it in items:
        for n in it.nodes[: len(model.MAP_WEIGHT)]:
            by_node.setdefault(n, []).append(it)
    out = {}
    for node, its in by_node.items():
        s = summaries.get(node)
        pending = sum(it.pending if it.status == "PROVISIONAL" else 0 for it in its) + \
            sum(it.available for it in its if it.method == "abstained" and it.status != "TEACHER_OVERRIDDEN")
        graded = [it for it in its if it.method not in ("abstained", "not_attempted") or it.status == "TEACHER_OVERRIDDEN"]
        structures_right = {_structure(it, structure_of) for it in graded if it.available and it.awarded >= it.available}
        recent = [it for it in graded if model._age_days(it.at, now) <= RECENT_DAYS]
        older = [it for it in graded if model._age_days(it.at, now) > RECENT_DAYS]

        def rate(xs):
            av = sum(i.available - (i.pending if i.status == "PROVISIONAL" else 0) for i in xs)
            return (sum(i.awarded for i in xs) / av) if av > 0 else None

        r_recent, r_old = rate(recent), rate(older)
        if s is None or s["level"] == "insufficient_evidence":
            state = "pending_grading" if pending and pending >= sum(it.available for it in graded) else "insufficient_evidence"
            est = s["estimate"] if s else None
        else:
            est = s["estimate"]
            if r_old is not None and r_old >= 0.75 and r_recent is not None and r_recent < 0.5 and sum(i.available for i in recent) >= 2:
                state = "regressed"
            elif est >= 0.8 and s["lower"] >= 0.6 and len(structures_right) >= TRANSFER:
                state = "mastered"
            elif est < 0.5:
                state = "needs_reinforcement"
            else:
                state = "learning"
        why = [s["explanation"]] if s else ["no graded evidence"]
        if state == "learning" and est is not None and est >= 0.8 and len(structures_right) < TRANSFER:
            why.append(f"high accuracy but shown on only {len(structures_right)} question structure(s); "
                       f"mastery needs correct work on {TRANSFER} different structures")
        if pending:
            why.append(f"{pending:g} mark(s) still waiting for the teacher are not counted")
        out[node] = {"node": node, "state": state, "estimate": est, "lower": s["lower"] if s else None,
                     "upper": s["upper"] if s else None, "structures_correct": sorted(structures_right),
                     "recent_rate": None if r_recent is None else round(r_recent, 3),
                     "earlier_rate": None if r_old is None else round(r_old, 3), "pending_marks": pending,
                     "misconceptions": s["misconceptions"] if s else {}, "evidence": s["evidence"] if s else [],
                     "explanation": "; ".join(why), "model": STATES_MODEL}
    return out

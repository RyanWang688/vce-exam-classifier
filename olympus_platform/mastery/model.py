"""Explainable mastery: Beta evidence accumulation per curriculum node (olympus-mastery-beta/1).

Every estimate can be traced to the marks that produced it:
  successes += w * awarded,  failures += w * (available - awarded)
for each graded part mapped to the node, where
  w = status weight (teacher-confirmed 1.0, machine-provisional 0.5, abstained 0)
    * mapping weight (first curriculum node 1.0, second 0.5)
    * recency (half-life 90 days).
The prior is Beta(1, 1). The estimate is the posterior mean, with an 80% credible interval. With
less than 3 weighted marks of evidence the node is reported as insufficient evidence and no level
is claimed.

BKT/IRT are not fitted here. `readiness()` reports whether the data could support them, and they
stay off until it does.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

from scipy.stats import beta as beta_dist

MODEL = "olympus-mastery-beta/1"
STATUS_WEIGHT = {"TEACHER_CONFIRMED": 1.0, "TEACHER_OVERRIDDEN": 1.0, "PROVISIONAL": 0.5}
MAP_WEIGHT = (1.0, 0.5)
HALF_LIFE_DAYS = 90.0
MIN_EVIDENCE = 3.0
LEVELS = ((0.8, "secure"), (0.6, "developing"), (0.4, "emerging"), (0.0, "not_yet"))


@dataclass
class Item:
    evidence_id: str
    part_id: str
    nodes: tuple[str, ...]
    awarded: float
    available: int
    status: str
    method: str
    at: str
    diagnoses: tuple[str, ...] = ()
    pending: float = 0.0  # marks the machine left to the teacher (provisional only): unassessed, not failed


@dataclass
class NodeState:
    node: str
    s: float = 0.0
    f: float = 0.0
    marks: float = 0.0
    evidence: list = field(default_factory=list)
    diagnoses: dict = field(default_factory=lambda: defaultdict(float))


def _age_days(at: str, now: datetime) -> float:
    try:
        t = datetime.fromisoformat(at)
    except ValueError:
        return 0.0
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return max(0.0, (now - t).total_seconds() / 86400)


def accumulate(items, now: datetime | None = None):
    now = now or datetime.now(UTC)
    states: dict[str, NodeState] = {}
    for it in items:
        # Only valid learning evidence: abstentions and unanswered parts carry no information about mastery, even when a
        # teacher confirms them. Only a teacher override (a mark the teacher entered) turns one into evidence.
        machine_silent = it.method in ("abstained", "not_attempted") and it.status != "TEACHER_OVERRIDDEN"
        sw = 0.0 if machine_silent else STATUS_WEIGHT.get(it.status, 0.0)
        if sw == 0 or it.available <= 0:
            continue
        rec = 0.5 ** (_age_days(it.at, now) / HALF_LIFE_DAYS)
        for i, node in enumerate(it.nodes[: len(MAP_WEIGHT)]):
            w = sw * MAP_WEIGHT[i] * rec
            st = states.setdefault(node, NodeState(node))
            pend = it.pending if it.status == "PROVISIONAL" else 0.0
            st.s += w * it.awarded
            st.f += w * (it.available - it.awarded - pend)
            st.marks += w * (it.available - pend)
            st.evidence.append({"evidence": it.evidence_id, "part": it.part_id, "weight": round(w, 3),
                                "awarded": it.awarded, "available": it.available, "status": it.status})
            for d in it.diagnoses:
                st.diagnoses[d] += w
    return states


def summarise(st: NodeState) -> dict:
    a, b = 1 + st.s, 1 + st.f
    mean = a / (a + b)
    lo, hi = beta_dist.ppf([0.1, 0.9], a, b)
    enough = st.marks >= MIN_EVIDENCE
    level = next(name for cut, name in LEVELS if mean >= cut) if enough else "insufficient_evidence"
    top = sorted(st.diagnoses.items(), key=lambda kv: -kv[1])[:3]
    why = (f"{st.s:.1f} of {st.marks:.1f} weighted marks earned across {len(st.evidence)} graded parts"
           + (f"; recurring errors: {', '.join(k for k, _ in top)}" if top else ""))
    return {"node": st.node, "model": MODEL, "estimate": round(mean, 3), "lower": round(float(lo), 3),
            "upper": round(float(hi), 3), "weighted_marks": round(st.marks, 2), "level": level,
            "evidence": st.evidence, "misconceptions": {k: round(v, 2) for k, v in top}, "explanation": why}


def readiness(responses_per_item: dict, responses_per_student_node: dict) -> dict:
    """Whether BKT/IRT could be fitted defensibly (they stay off until both are true)."""
    items_ok = sum(1 for v in responses_per_item.values() if v >= 200)
    seq_ok = sum(1 for v in responses_per_student_node.values() if v >= 5)
    return {
        "irt_2pl": {"ready": items_ok >= 30, "items_with_200_responses": items_ok, "needed": 30},
        "bkt": {"ready": seq_ok >= 100, "student_node_sequences_with_5_opportunities": seq_ok, "needed": 100},
        "active_model": MODEL,
    }


def rollup(summaries: list[dict], node_area: dict[str, str]) -> dict:
    """Area-of-study view: evidence-weighted mean of node estimates with enough evidence."""
    acc = defaultdict(lambda: [0.0, 0.0, 0])
    for s in summaries:
        area = node_area.get(s["node"])
        if area and s["level"] != "insufficient_evidence":
            acc[area][0] += s["estimate"] * s["weighted_marks"]
            acc[area][1] += s["weighted_marks"]
            acc[area][2] += 1
    return {a: {"estimate": round(v[0] / v[1], 3), "weighted_marks": round(v[1], 2), "nodes": v[2]}
            for a, v in acc.items() if v[1] > 0 and not math.isnan(v[0])}

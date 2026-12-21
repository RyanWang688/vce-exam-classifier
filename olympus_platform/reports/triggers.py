"""Intervention triggers (olympus-triggers/1): several independent signals, not one mastery threshold.

Each signal produces a scored, explained reason. A node or misconception is proposed when its combined
priority clears PROPOSE_AT. A teacher still approves every plan.

Signals
  weak_node        mastery level not_yet/emerging, scaled by how far below 0.6 and by evidence confidence
  recurring_error  the same error category, weighted, on >= 2 distinct parts, even when it is spread
                   across many nodes (catches the "S3" pattern of no single weak node)
  severe_error     a high-severity category confirmed by a teacher or diagnosed with high confidence
  declining        a node's estimate fell by >= 0.15 since its previous estimate (recent vs history)
  thin_evidence    negative signals on a node with insufficient evidence: diagnose first, do not drill

Diagnosis weight = confidence (high 1.0 / medium 0.7 / low 0.4) x status (teacher-confirmed 1.0 /
provisional 0.5 / rejected 0) x recency (half-life 60 days).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

MODEL = "olympus-triggers/1"
PROPOSE_AT = 1.0
SEVERITY = {
    "domain_restriction_ignored": 1.0, "missing_solutions": 1.0, "solution_set_wrong": 1.0, "invalid_step": 1.0,
    "chain_rule_or_factor_omitted": 0.9, "sign_error": 0.8, "interval_wrong": 0.8, "constant_factor_error": 0.7,
    "endpoint_inclusion": 0.6, "exact_answer_required": 0.5, "arithmetic_or_rounding": 0.4,
    "several_options": 0.1,  # an exam-technique slip, not a misconception about the mathematics
}
CONF = {"high": 1.0, "medium": 0.7, "low": 0.4}
STATUS = {"TEACHER_CONFIRMED": 1.0, "PROVISIONAL": 0.5, "REJECTED": 0.0}
HALF_LIFE = 60.0
SATURATE = 4.0  # repeated evidence of one error saturates: 27 sign errors are not 27x the concern of 4
RECENT = 6  # how many latest valid attempts on the affected nodes define the "recent pattern"


def _age(at: str, now: datetime) -> float:
    try:
        t = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return 0.0
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return max(0.0, (now - t).total_seconds() / 86400)


def _recent_rate(cat: str, nodes: set, attempts: list) -> tuple[float, int]:
    """Share of the latest RECENT valid attempts on these nodes that still show this error."""
    mine = [a for a in attempts if nodes & set(a["nodes"])]
    mine.sort(key=lambda a: a["at"])
    last = mine[-RECENT:]
    if not last:
        return 1.0, 0
    return sum(cat in a["categories"] for a in last) / len(last), len(last)


def evaluate(current: dict, history: dict, diagnoses: list, part_nodes: dict, sub_time: dict, now: datetime | None = None,
             attempts: list | None = None) -> dict:
    """current: node -> latest MasteryEstimate; history: node -> previous MasteryEstimate (or absent);
    diagnoses: ErrorDiagnosis list; part_nodes: part_id -> nodes; sub_time: submission_id -> submitted_at;
    attempts: valid graded attempts [{at, nodes, categories}] used for the recent pattern (None = no recency info)."""
    now = now or datetime.now(UTC)
    reasons = defaultdict(list)  # target -> [{signal, score, why}]
    # weak nodes
    for node, m in current.items():
        if m.level in ("not_yet", "emerging"):
            conf = min(1.0, m.weighted_marks / 6.0)
            score = round((1.0 + (0.6 - m.estimate) * 2) * (0.5 + 0.5 * conf), 2)
            reasons[("node", node)].append({"signal": "weak_node", "score": score,
                                            "why": f"estimate {m.estimate} ({m.level}) on {m.weighted_marks} weighted marks"})
    # declining
    for node, m in current.items():
        prev = history.get(node)
        if prev and prev.level != "insufficient_evidence" and m.level != "insufficient_evidence" and prev.estimate - m.estimate >= 0.15:
            reasons[("node", node)].append({"signal": "declining", "score": 1.0,
                                            "why": f"fell from {prev.estimate} to {m.estimate}"})
    # error-category signals
    cat_w, cat_parts, cat_nodes = defaultdict(float), defaultdict(set), defaultdict(lambda: defaultdict(float))
    for d in diagnoses:
        w = CONF.get(d.confidence, 0.4) * STATUS.get(d.status, 0.0) * 0.5 ** (_age(sub_time.get(d.submission_id, ""), now) / HALF_LIFE)
        if w == 0:
            continue
        cat_w[d.category] += w
        cat_parts[d.category].add(d.part_id)
        for n in d.curriculum_nodes or part_nodes.get(d.part_id, ()):
            cat_nodes[d.category][n] += w
        sev = SEVERITY.get(d.category, 0.6)
        if sev >= 0.9 and (d.status == "TEACHER_CONFIRMED" or d.confidence == "high"):
            reasons[("error", d.category)].append({"signal": "severe_error", "score": round(sev * w, 2),
                                                   "why": f"{d.category} on {d.part_id.split(':')[-1]}"})
    for cat, w in cat_w.items():
        if len(cat_parts[cat]) >= 2:
            rate, n = _recent_rate(cat, set(cat_nodes[cat]), attempts) if attempts is not None else (1.0, 0)
            factor = 0.25 + 0.75 * rate
            score = round(min(w, SATURATE) * SEVERITY.get(cat, 0.6) * factor, 2)
            trend = "persisting" if rate >= 0.34 else "historical (recent attempts are clean)" if n else "no recent attempts"
            reasons[("error", cat)].append({"signal": "recurring_error", "score": score,
                                            "why": f"{len(cat_parts[cat])} parts, weight {w:.2f}, across {len(cat_nodes[cat])} nodes; "
                                                   f"in {round(rate * 100)}% of the last {n} attempts on these nodes: {trend}"})
    # thin evidence with negative signals -> diagnose, not drill
    for cat, nodes in cat_nodes.items():
        for n in nodes:
            m = current.get(n)
            if m is None or m.level == "insufficient_evidence":
                reasons[("diagnose", n)].append({"signal": "thin_evidence", "score": 0.5,
                                                 "why": f"{cat} seen but too little graded evidence on this node"})
    targets = []
    for (kind, key), rs in reasons.items():
        total = round(sum(r["score"] for r in rs), 2)
        targets.append({"kind": kind, "target": key, "priority": total, "reasons": rs,
                        "nodes": sorted(cat_nodes[key], key=lambda n: -cat_nodes[key][n])[:3] if kind == "error" else [key],
                        "misconceptions": [c for c, _ in sorted(current[key].misconceptions.items(), key=lambda kv: -kv[1])[:2]]
                        if kind == "node" and key in current else [],
                        "propose": total >= PROPOSE_AT or (kind == "diagnose" and total >= 1.0)})
    targets.sort(key=lambda t: -t["priority"])
    return {"model": MODEL, "targets": targets}

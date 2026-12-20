"""Adjudicated dependency structure of the VCAA Methods reference papers (Study Design 2023).

Reads dep_reference_labels.json (question ids and part labels only, adjudicated by Claude and
PENDING_HUMAN_REVIEW) plus data/questions.json and data/papers.json, and writes
data/dependency_reference.json: per-question leaf edges and per-exam / per-paper statistics.
Unlike the rule-detected edges in questions.json these are full labels, not a lower bound.
"""

import collections
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import DATA, write_json  # noqa: E402

# Measured agreement of automatic detectors with these labels (scored once, after labelling).
DETECTOR_AGREEMENT = {
    "rules_v5": {"precision": 0.518, "recall": 0.254, "f1": 0.341},
    "titan_dep_lr_v1": {"precision": 0.489, "recall": 0.404, "f1": 0.442},
    "adjacent_chain": {"precision": 0.318, "recall": 0.623, "f1": 0.421},
    "questions": 55, "edges": 114,
    "note": "55 newly labelled questions; not pre-registered, reported as supplementary to round 12",
}


def leaves(q):
    labels = [p["label"] for p in q["parts"]]
    return [p for p in q["parts"] if not any(o != p["label"] and o.startswith(p["label"] + ".") for o in labels)]


def longest_chain(labels, edges):
    best = {l: 1 for l in labels}
    for l in labels:
        for a, b in edges:
            if b == l:
                best[l] = max(best[l], best[a] + 1)
    return max(best.values()) if labels else 0


def stats(rows):
    if not rows:
        return None
    n = len(rows)
    lv = sum(r["leaf_parts"] for r in rows)
    ed = [e for r in rows for e in r["edges"]]
    return {
        "questions": n,
        "share_with_dependency": round(sum(1 for r in rows if r["edges"]) / n, 3),
        "mean_edges_per_question": round(len(ed) / n, 2),
        "share_of_leaves_with_prerequisite": round(sum(r["dependent_leaves"] for r in rows) / lv, 3) if lv else None,
        "share_of_edges_adjacent": round(sum(1 for r in rows for e in r["edges"] if e[2]) / len(ed), 3) if ed else None,
        "share_of_leaves_on_fresh_start": round(sum(r["leaf_parts"] - r["dependent_leaves"] for r in rows) / lv, 3) if lv else None,
        "longest_chain_distribution": dict(sorted(collections.Counter(str(r["longest_chain"]) for r in rows).items())),
        "mean_longest_chain": round(statistics.mean(r["longest_chain"] for r in rows), 2),
        "max_fan_out": max((max(collections.Counter(e[0] for e in r["edges"]).values()) for r in rows if r["edges"]), default=0),
    }


def main():
    src = json.load(open(HERE / "dep_reference_labels.json", encoding="utf-8"))
    qs = {q["id"]: q for q in json.load(open(DATA / "questions.json", encoding="utf-8"))["questions"]}
    papers = {p["sha"]: p for p in json.load(open(DATA / "papers.json", encoding="utf-8"))["papers"]}
    rows = []
    for qid, lab in sorted(src["labels"].items()):
        q = qs[qid]
        p = papers[q["paper"]]
        L = [x["label"] for x in leaves(q)]
        edges = [[a, b, L.index(b) - L.index(a) == 1] for a, b in lab["edges"]]
        rows.append({"id": qid, "paper": q["paper"], "exam": p["exam"], "year": p["year"], "sitting": p["sitting"],
                     "marks": q.get("marks"), "leaf_parts": len(L),
                     "dependent_leaves": len({e[1] for e in edges}),
                     "longest_chain": longest_chain(L, [(a, b) for a, b, _ in edges]),
                     "edges": edges})
    by_exam = {}
    for ex in sorted({r["exam"] for r in rows}):
        er = [r for r in rows if r["exam"] == ex]
        per = {}
        for pid in sorted({r["paper"] for r in er}):
            pr = [r for r in er if r["paper"] == pid]
            s = stats(pr)
            per[pid] = {"year": pr[0]["year"], "sitting": pr[0]["sitting"], **s}
        keys = ("share_with_dependency", "mean_edges_per_question", "share_of_leaves_with_prerequisite", "mean_longest_chain")
        by_exam[ex] = {"pooled": stats(er), "per_paper": per,
                       "real_paper_range": {k: [min(v[k] for v in per.values()), max(v[k] for v in per.values())] for k in keys}}
    out = {"schema": "titan-ki/dependency-reference/v1", "scope": src["scope"], "definition": src["definition"],
           "adjudicator": src["adjudicator"], "label_semantics": "full adjudicated labels (absence of an edge is a judgement, not a detector miss)",
           "edge_fields": ["from_leaf", "to_leaf", "adjacent"],
           "detector_agreement": DETECTOR_AGREEMENT, "by_exam": by_exam, "questions": rows}
    print(write_json("dependency_reference.json", out)[:12], len(rows))


if __name__ == "__main__":
    main()

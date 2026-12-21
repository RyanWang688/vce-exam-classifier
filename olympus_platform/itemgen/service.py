"""Teacher-facing item generation: DRAFT practice sets targeted at nodes or misconceptions."""

from __future__ import annotations

import uuid

from olympus_platform.itemgen import generator as G
from olympus_platform.learner import models as M
from olympus_platform.learner.store import Actor, Store


def structures_for(nodes=(), misconceptions=()) -> list[str]:
    picked = []
    for n in nodes:
        picked += G.FOR_NODE.get(n, [])
    for m in misconceptions:
        picked += G.FOR_MISCONCEPTION.get(m, [])
    return list(dict.fromkeys(picked))


def generate_practice(store: Store, teacher: Actor, *, nodes=(), misconceptions=(), count=4, seed=None, title="Practice set"):
    """Creates a DRAFT practice assessment (teacher must review/publish). Returns (assessment id, report)."""
    if teacher.role != "teacher":
        raise PermissionError("teachers request generated practice")
    names = structures_for(nodes, misconceptions)
    unknown = [n for n in nodes if n not in G.FOR_NODE]
    if (nodes or misconceptions) and not names:
        return None, {"engine": G.ENGINE, "kept": [], "rejected": [], "unsupported_nodes": list(nodes),
                      "note": "no verified structure covers these targets yet; request goes to the teacher / future AI generation"}
    avoid = []
    for a in store.assessments_internal(teacher.school_id, statuses=("DRAFT", "REVIEWED", "PUBLISHED")):
        for q in store.questions_internal(a.id):
            avoid.append(q.context_text + " " + " ".join(p.text for p in q.parts))
    aid = f"GEN-{uuid.uuid4().hex[:10]}"
    seed = seed if seed is not None else uuid.uuid4().int % 10**6
    qs, rep = G.generate(aid, count=count, seed=seed, structures=names or None, avoid_texts=avoid)
    rep["unsupported_nodes"] = unknown
    if not qs:
        return None, rep
    a = M.Assessment(id=aid, school_id=teacher.school_id, title=title, subject="MM", kind="practice",
                     total_marks=sum(p.marks for q in qs for p in q.parts),
                     source={"engine": G.ENGINE, "seed": seed, "targets": {"nodes": list(nodes), "misconceptions": list(misconceptions)},
                             "report": rep},
                     created_by=teacher.user_id)
    store.add_assessment(teacher, a, qs)
    return aid, rep

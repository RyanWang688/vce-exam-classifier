"""classify_item: TITAN labels for a NEW question (curriculum nodes, skills, cognitive demand).

Applies exactly the frozen rules that labelled the real-exam corpus (build/vocab.py objects, tasks
and cues; build/corpus.py cognitive flags; knowledge.py object-overlap curriculum mapping), so
platform items and historical evidence share one vocabulary. Labels carry the measured quality
from tei.LABEL_QUALITY. Wording is used in memory only and never echoed (service._redact).
"""

import collections
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "build"))
import corpus
import vocab

from titan_ki import service as S
from titan_ki import tei

RULES = "titan-rules-v9 (corpus.cognitive) + vocab objects/tasks/cues + object-overlap curriculum map"


def _index(subject):
    key = ("item_index", subject)
    if key not in S._cache:
        gi = collections.defaultdict(list)
        names = {}
        for nid, n in S._load("curriculum_graph.json")["nodes"].items():
            if n.get("subject") == subject and n["type"] == "content" and n.get("unit") == "U34" and n.get("math_objects"):
                gi[n["area_of_study"]].append((nid, set(n["math_objects"])))
                names[nid] = n["name"]
        S._cache[key] = (gi, names)
    return S._cache[key]


def _candidates(objs, subject, limit=3):
    gi, names = _index(subject)
    objs = set(objs)
    scored = []
    for aos, nodes in gi.items():
        for nid, nobj in nodes:
            inter = objs & nobj
            if inter:
                scored.append((round(len(inter) / len(nobj | objs), 3), nid, aos, sorted(inter)))
    scored.sort(key=lambda r: (-r[0], r[1]))
    return [{"node": n, "name": names[n], "area_of_study": a, "score": s, "shared_objects": o}
            for s, n, a, o in scored[:limit]]


def classify_item(request):
    subject = S._req(request, "subject", "MM", {"MM", "SM", "GM"})
    stem = request.get("stem") or ""
    parts = request.get("parts") or []
    qtype = request.get("question_type") or ("multiple choice" if request.get("options") else "extended response")
    marks = request.get("marks") or sum(p.get("marks") or 0 for p in parts) or None
    if not stem and not parts:
        raise S.ServiceError("bad_request", "stem or parts required")
    leaves = parts or [{"label": "-", "text": "", "marks": marks}]
    objs_q, tasks_q, cues_q, cog = corpus.cognitive(stem, parts, qtype, marks)
    out_parts = []
    for p in leaves:
        objs = vocab.part_objects(stem, "", p.get("text") or "")
        tasks = vocab.tasks(p.get("text") or "") or (tasks_q if p is leaves[0] and not parts else [])
        cands = _candidates(objs, subject)
        out_parts.append({
            "label": p.get("label"), "marks": p.get("marks"),
            "math_objects": objs, "skills": tasks,
            "curriculum_nodes": cands,
            "area_of_study": cands[0]["area_of_study"] if cands else None,
            "mapping_status": "mapped" if cands else "unmapped_needs_teacher",
        })
    aos = collections.Counter(p["area_of_study"] for p in out_parts if p["area_of_study"])
    result = {
        "subject": subject, "question_type": qtype, "rules": RULES,
        "question": {"math_objects": objs_q, "skills": tasks_q, "cues": cues_q,
                     "cognitive": {k: v for k, v in cog.items() if isinstance(v, bool)},
                     "answer_form": cog.get("exact_vs_approx", []),
                     "areas_of_study": dict(aos)},
        "parts": out_parts,
        "label_quality": {k: tei.LABEL_QUALITY[k] for k in ("math_objects", "tasks", "area_of_study",
                                                           "parameter_analysis", "modelling", "inverse_reasoning")},
        "usage_rules": ["labels are rule-derived (medium/low confidence) and must be shown as such",
                        "unmapped parts need a teacher mapping before they feed mastery evidence",
                        "curriculum node candidates are ranked by object overlap, not a semantic judgement"],
    }
    missing = [{"field": f"parts[{p['label']}].curriculum_nodes", "reason": "no curriculum object recognised"}
               for p in out_parts if not p["curriculum_nodes"]]
    meta = tei.contract_block({"subject": subject}, ["math_objects", "tasks", "area_of_study", "parameter_analysis"],
                              ["rule labels; human confirmation pending"])
    return result, missing, [], meta

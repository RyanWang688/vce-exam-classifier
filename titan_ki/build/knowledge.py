"""Aggregate derived records into blueprint, visual, marking, misconception and
curriculum-profile knowledge. Reads only titan_ki/data; writes titan_ki/data.

Statistics resample papers (not questions) because questions within a paper
are correlated. Every distribution reports n, missing and a 95% interval.
"""

import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, summarise, wilson, write_json  # noqa: E402

EXPECTED = {("MM", "1"): 40, ("MM", "2"): 80, ("SM", "1"): 40, ("SM", "2"): 80, ("GM", "1"): 40, ("GM", "2"): 80}
OFFICIAL = {
    ("MM", "1"): {"total_marks": 40, "writing_minutes": 60, "technology": "technology-free",
                  "format": "short-answer and extended-answer, all compulsory", "outcomes": "Outcome 1, all areas of study"},
    ("MM", "2"): {"total_marks": 80, "writing_minutes": 120, "technology": "CAS assumed",
                  "format": "Section A 20 MC x 1 mark; Section B 60 marks short/extended, multi-stage of increasing complexity",
                  "outcomes": "all outcomes, emphasis on Outcome 2"},
}
OFFICIAL_SOURCE = "VCAA Mathematical Methods examination specifications (from 2023); Study Design 2023-2027 'External assessment'"


def load(name):
    return json.load(open(DATA / name, encoding="utf8"))


def leaf_parts(q):
    labels = [p["label"] for p in q["parts"]]
    return [p for p in q["parts"] if not any(o != p["label"] and o.startswith(p["label"] + ".") for o in labels)]


def map_curriculum(q, graph_index):
    """Rule mapping of a question to U34 content dot points inside its area of study."""
    aos = q.get("area_of_study")
    objs = set(q["math_objects"])
    if not aos or not objs:
        return []
    scored = []
    for nid, nobj in graph_index.get(aos, []):
        inter = objs & nobj
        if inter:
            scored.append((len(inter) / len(nobj | objs), nid, sorted(inter)))
    scored.sort(reverse=True)
    return [{"node": n, "score": round(s, 3), "shared_objects": o} for s, n, o in scored[:3]]


def paper_metrics(p, qs, fac):
    total = sum(q["marks"] or 0 for q in qs if isinstance(q["marks"], (int, float)))
    mc = [q for q in qs if q["question_type"] == "multiple choice"]
    cr = [q for q in qs if q["question_type"] != "multiple choice"]
    leaves = [lp for q in cr for lp in (leaf_parts(q) or [None])]
    aos_marks = collections.Counter()
    part_level = 0
    for q in qs:
        if not isinstance(q["marks"], (int, float)):
            continue
        lps = leaf_parts(q)
        lm = [lp.get("marks") for lp in lps]
        if lps and all(isinstance(x, (int, float)) for x in lm) and sum(lm) == q["marks"]:
            part_level += 1
            for lp in lps:
                aos_marks[lp.get("area_of_study") or q.get("area_of_study") or "unmapped"] += lp["marks"]
        else:
            aos_marks[q.get("area_of_study") or "unmapped"] += q["marks"]
    share = lambda pred: (sum(q["marks"] or 0 for q in qs if pred(q) and isinstance(q["marks"], (int, float))) / total) if total else None
    chains = [q["dependency"]["longest_chain"] for q in cr if q.get("dependency")]
    m = {
        "questions": len(qs), "mc_questions": len(mc), "cr_questions": len(cr), "cr_leaf_parts": len(leaves),
        "total_marks": total,
        "aos_mark_share": {k: round(v / total, 4) for k, v in aos_marks.items()} if total else {},
        "mark_share_with_figure": share(lambda q: q["visual"]["figure_count"] > 0),
        "mark_share_context": share(lambda q: "context" in q["cues"]),
        "mark_share_multi_step": share(lambda q: q["cognitive"]["multi_step"]),
        "mark_share_parameter": share(lambda q: q["cognitive"]["parameter_analysis"]),
        "mark_share_reasoning": share(lambda q: q["cognitive"]["reasoning"]),
        "mark_share_representation_transfer": share(lambda q: q["cognitive"]["representation_transfer"]),
        "mark_share_modelling": share(lambda q: q["cognitive"]["modelling"]),
        "mark_share_cross_aos": share(lambda q: len({o for o in q["math_objects"]}) >= 3),
        "cr_mean_longest_dependency_chain": (sum(chains) / len(chains)) if chains else None,
        "cr_share_with_explicit_dependency": (sum(1 for q in cr if q.get("dependency") and any(e[2] not in ("context", "sub_context") for e in q["dependency"]["edges"])) / len(cr)) if cr else None,
        "cr_mean_marks_per_question": (sum(q["marks"] or 0 for q in cr) / len(cr)) if cr else None,
        "mean_observed_facility": (sum(fac) / len(fac)) if fac else None,
    }
    # Position profile: which area of study occupies each third of the paper (by marks, in paper order).
    order = sorted(qs, key=lambda q: (0 if q["question_type"] == "multiple choice" else 1, _num(q["question_number"])))
    acc, thirds = 0, collections.defaultdict(collections.Counter)
    for q in order:
        mk = q["marks"] if isinstance(q["marks"], (int, float)) else 0
        t = min(2, int(3 * acc / total)) if total else 0
        thirds[("first", "middle", "last")[t]][q.get("area_of_study") or "unmapped"] += mk
        acc += mk
    m["position_aos_marks"] = {k: dict(v) for k, v in thirds.items()}
    return m


def _num(x):
    try:
        return int(re.match(r"\d+", str(x)).group(0))
    except (AttributeError, ValueError):
        return 999


def main():
    papers = {p["sha"]: p for p in load("papers.json")["papers"]}
    qdoc = load("questions.json")
    qs = qdoc["questions"]
    graph = load("curriculum_graph.json")
    diff = load("difficulty_evidence.json")
    mis = load("misconception_evidence.json")

    gi = collections.defaultdict(list)
    for nid, n in graph["nodes"].items():
        if n["type"] == "content" and n["unit"] == "U34" and n.get("math_objects"):
            gi[n["area_of_study"]].append((nid, set(n["math_objects"])))
    for q in qs:
        q["curriculum_candidates"] = map_curriculum(q, gi)

    fac_by_q = collections.defaultdict(list)
    for it in diff["items"]:
        if it["item_id"]:
            fac_by_q[it["item_id"].split(":")[0] + ":" + ":".join(it["item_id"].split(":")[1:4])].append(it["observed_facility"])
    by_paper = collections.defaultdict(list)
    for q in qs:
        by_paper[q["paper"]].append(q)

    # ---------- blueprint priors ----------
    strata = collections.defaultdict(list)
    completeness = collections.defaultdict(lambda: [0, 0])
    for sha, p in papers.items():
        if p["subject"] not in ("MM", "SM", "GM") or p["exam"] not in ("1", "2"):
            continue
        key = (p["subject"], p["exam"], p["stratum"], p["curriculum_era"])
        exp = EXPECTED.get((p["subject"], p["exam"]))
        complete = p["total_marks_parsed"] == exp and p["marks_missing"] == 0
        completeness[key][0] += 1
        completeness[key][1] += complete
        if complete:
            fac = [f for q in by_paper[sha] for f in fac_by_q.get(q["id"], [])]
            strata[key].append(paper_metrics(p, by_paper[sha], fac))
    blueprints = []
    for key in sorted(completeness):
        subj, exam, stratum, era = key
        rows = strata.get(key, [])
        n_all, n_ok = completeness[key]
        metrics = {}
        if rows:
            for f in [k for k, v in rows[0].items() if isinstance(v, (int, float)) or v is None]:
                metrics[f] = summarise([r[f] for r in rows])
            aos = sorted({a for r in rows for a in r["aos_mark_share"]})
            metrics["aos_mark_share"] = {a: summarise([r["aos_mark_share"].get(a, 0.0) for r in rows]) for a in aos}
            pos = collections.defaultdict(collections.Counter)
            for r in rows:
                for t, c in r["position_aos_marks"].items():
                    pos[t].update(c)
            metrics["position_aos_marks_pooled"] = {t: dict(c) for t, c in pos.items()}
        blueprints.append({
            "id": f"bp:{subj}:E{exam}:{stratum}:{era}", "subject": subj, "exam": exam, "source_stratum": stratum,
            "curriculum_era": era, "papers_in_stratum": n_all, "papers_complete": n_ok,
            "missing_rate": round(1 - n_ok / n_all, 4) if n_all else None,
            "official_constraints": OFFICIAL.get((subj, exam)), "metrics": metrics,
            "evidence": "derived from Dev parse features (titan-rules-v1); area shares from TITAN classifier topics",
        })
    write_json("blueprint_priors.json", {
        "schema": "titan-ki/blueprint-priors/v1", "official_source": OFFICIAL_SOURCE,
        "strata_definition": {"vcaa_official": "VCAA examinations (main and NHT sittings)",
                              "commercial_trial": "commercial trial examinations", "school_or_teacher": "school or teacher-made",
                              "unknown": "publisher unresolved"},
        "complete_paper_rule": "parsed total marks equal the specified total and no question lacks marks",
        "blueprints": blueprints,
        "notes": ["Strata are never pooled: commercial trials are not evidence of the VCAA standard.",
                  "CIs are paper-level bootstrap; small n strata are reported, not suppressed.",
                  "mark_share_cross_aos uses >=3 distinct mathematical objects as a proxy (rule), not a verified label."],
    })

    # ---------- difficulty evidence enrichment: link features ----------
    qindex = {q["id"]: q for q in qs}
    feat_rows = []
    for it in diff["items"]:
        if not it["item_id"]:
            continue
        base = ":".join(it["item_id"].split(":")[:4])
        q = qindex.get(base)
        if not q:
            continue
        part = it["item_id"].split(":")[4] if it["item_id"].count(":") >= 4 else None
        pf = next((p for p in q["parts"] if p["label"] == part), None)
        it["features"] = {
            "area_of_study": q.get("area_of_study"), "question_type": q["question_type"],
            "math_objects": (pf or q)["math_objects"], "tasks": (pf or q)["tasks"], "cues": (pf or q)["cues"],
            "question_cognitive": q["cognitive"], "has_figure": q["visual"]["figure_count"] > 0,
            "dependency_in_degree": sum(1 for e in (q.get("dependency") or {}).get("edges", []) if e[1] == part and e[2] not in ("context", "sub_context")) if part else None,
        }
        feat_rows.append(it)
    by_aos = collections.defaultdict(list)
    for it in feat_rows:
        by_aos[(it["exam"], it["features"]["area_of_study"])].append(it["observed_facility"])
    diff["aggregates"] = {
        "facility_by_exam_and_aos": {f"E{e}|{a}": summarise(v, unit="items") for (e, a), v in sorted(by_aos.items(), key=str)},
        "note": "Descriptive only. Item-level facilities within one paper are correlated; these are not difficulty predictions (NEXUS owns prediction).",
    }
    write_json("difficulty_evidence.json", diff)

    # ---------- misconception patterns ----------
    pats = collections.defaultdict(lambda: {"statements": 0, "years": set(), "items": set(), "objects": collections.Counter(), "aos": collections.Counter()})
    for s in mis["statements"]:
        q = qindex.get(":".join((s["item_id"] or "").split(":")[:4]))
        for mech in s["mechanisms"]:
            d = pats[(s["subject"], mech)]
            d["statements"] += 1
            d["years"].add(s["year"])
            if s["item_id"]:
                d["items"].add(s["item_id"])
            if q:
                d["objects"].update(q["math_objects"])
                d["aos"][q.get("area_of_study")] += 1
    mc_items = [it for it in feat_rows if it.get("mc_distractor_shares_desc")]
    attractive = collections.defaultdict(list)
    for it in mc_items:
        attractive[it["features"]["area_of_study"]].append(it["mc_distractor_shares_desc"][0])
    write_json("misconception_patterns.json", {
        "schema": "titan-ki/misconception-patterns/v1",
        "patterns": [{"id": f"mis:{subj}:{mech}", "subject": subj, "mechanism": mech, "statements": d["statements"],
                      "distinct_items": len(d["items"]), "years": sorted(d["years"]),
                      "top_objects": d["objects"].most_common(6), "areas_of_study": dict(d["aos"]),
                      "evidence_source": "vcaa_examination_report", "method": "titan-report-rules-v1",
                      "example_items": sorted(d["items"])[:8]}
                     for (subj, mech), d in sorted(pats.items(), key=lambda x: -x[1]["statements"])],
        "mc_distractor_attraction": {str(a): summarise(v, unit="items") for a, v in attractive.items()},
        "validation": {"sample": 40, "adjudicator": "Claude (not a human gold standard)",
                       "error_statement_precision": 39 / 40, "error_statement_precision_ci95": wilson(39, 40),
                       "mechanism_usable": 30 / 39, "mechanism_usable_ci95": wilson(30, 39),
                       "note": "fresh sample drawn after the last rule change; seed 20261220"},
        "notes": ["Mechanism statistics are counts of report statements, not error rates among students.",
                  "Distractor attraction = share choosing the most popular wrong option (letters not stored)."],
    })

    # ---------- visual priors ----------
    vis = collections.defaultdict(lambda: {"q": 0, "fig": 0, "roles": collections.Counter(), "essential": collections.Counter(), "in_parts": 0})
    for q in qs:
        p = papers.get(q["paper"])
        if not p or p["subject"] not in ("MM", "SM", "GM"):
            continue
        k = (p["subject"], p["exam"], p["stratum"], q.get("area_of_study"))
        v = vis[k]
        v["q"] += 1
        if q["visual"]["figure_count"]:
            v["fig"] += 1
            v["roles"].update(q["visual"]["roles"] or ["unclassified"])
            v["essential"][q["visual"]["essential"]] += 1
            v["in_parts"] += bool(q["visual"]["attached_to_parts"])
    write_json("visual_priors.json", {
        "schema": "titan-ki/visual-priors/v1",
        "priors": [{"subject": s, "exam": e, "source_stratum": st, "area_of_study": a, "questions": v["q"],
                    "questions_with_figure": v["fig"], "figure_rate": round(v["fig"] / v["q"], 4) if v["q"] else None,
                    "figure_rate_ci95": wilson(v["fig"], v["q"]), "roles": dict(v["roles"].most_common()),
                    "essential": dict(v["essential"]), "figures_attached_to_parts": v["in_parts"]}
                   for (s, e, st, a), v in sorted(vis.items(), key=str)],
        "notes": ["Roles are rule labels from question wording near figures (titan-rules-v1); figure images are not stored or reusable.",
                  "Figure detection comes from the parser (figure boxes); undetected figures lower these rates.",
                  "CIs here are per question (Wilson) and understate uncertainty because questions cluster by paper."],
    })

    # ---------- marking patterns ----------
    task_marks = collections.defaultdict(collections.Counter)
    for q in qs:
        p = papers.get(q["paper"])
        if not p or p["subject"] != "MM" or p["stratum"] != "vcaa_official":
            continue
        for lp in leaf_parts(q):
            if isinstance(lp.get("marks"), (int, float)):
                for t in lp["tasks"] or ["none"]:
                    task_marks[t][lp["marks"]] += 1
    shapes = collections.defaultdict(list)
    for it in feat_rows:
        d = it.get("mark_distribution_pct")
        if d and it.get("max_mark", 1) >= 2 and it["subject"] == "MM":
            modal = max(d, key=lambda k: d[k])
            shapes[it["max_mark"]].append(modal)
    write_json("marking_patterns.json", {
        "schema": "titan-ki/marking-patterns/v1",
        "vcaa_mm_marks_by_task": {t: dict(c) for t, c in sorted(task_marks.items())},
        "vcaa_mm_modal_score_by_max_mark": {str(m): dict(collections.Counter(v)) for m, v in sorted(shapes.items())},
        "notes": ["marks_by_task counts leaf parts of VCAA Methods Dev papers by task verb (rule labels).",
                  "modal score shows where partial (method) marks concentrate, from published mark distributions."],
    })

    # ---------- curriculum historical profile ----------
    prof = collections.defaultdict(lambda: {"questions": 0, "marks": 0, "papers": set(), "by_stratum": collections.Counter(),
                                            "question_types": collections.Counter(), "co_objects": collections.Counter()})
    for q in qs:
        p = papers.get(q["paper"])
        for c in q["curriculum_candidates"][:1]:
            d = prof[c["node"]]
            d["questions"] += 1
            d["marks"] += q["marks"] if isinstance(q["marks"], (int, float)) else 0
            d["papers"].add(q["paper"])
            d["by_stratum"][p["stratum"] if p else "unknown"] += 1
            d["question_types"][q["question_type"]] += 1
            d["co_objects"].update(q["math_objects"])
    write_json("curriculum_profile.json", {
        "schema": "titan-ki/curriculum-profile/v1",
        "profiles": {n: {"questions": d["questions"], "marks": d["marks"], "papers": len(d["papers"]),
                         "by_stratum": dict(d["by_stratum"]), "question_types": dict(d["question_types"]),
                         "co_assessed_objects": d["co_objects"].most_common(8),
                         "method": "top-1 rule mapping (titan-rules-v1), confidence low"} for n, d in sorted(prof.items())},
        "notes": ["Historical appearance is descriptive. Low frequency never implies low importance; the Study Design governs scope."],
    })

    # Persist curriculum candidates in questions (compact).
    write_json("questions.json", qdoc)
    print("blueprints", len(blueprints), "difficulty items with features", len(feat_rows), "mis patterns", len(pats))


if __name__ == "__main__":
    main()

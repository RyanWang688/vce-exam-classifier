"""titan-exam-intelligence/v1 — the TITAN knowledge contract for OLYMPUS (read-only, stdlib only).

Seven capabilities, served through titan_ki.service.call like the v1.0 ones:

  get_curriculum               VCAA Study Design nodes, key knowledge/skills, year level, source locators
  get_exam_spec                official examination specification (time, marks, sections, technology)
  get_exam_blueprint           official hard requirements kept apart from historical preferences,
                               with every real paper's profile so variation is visible
  get_difficulty_evidence      (extends the v1.0 capability) real facility + coverage and confidence
  get_question_design_priors   object combinations, cognitive tasks, context, modelling, parameters,
                               part-dependency structure, each with its measured label quality
  check_blueprint_conformance  official violations vs. outside-historical-range findings for a candidate exam
  check_originality_risk       text + structure + solution-path closeness to real items; evidence only

Nothing here returns question text, figures, answers, marking-guide content or report wording.
Label quality numbers come from docs/eval/titan_ki/validation.json (Claude-adjudicated,
PENDING_HUMAN_REVIEW), never from the data itself.
"""

import collections
import hashlib
import json
import statistics

from titan_ki import service as S

CONTRACT = "titan-exam-intelligence/v1"

# ----------------------------------------------------------------------------- data quality
# Measured on fresh samples after rules were frozen (see validation.json keys). Adjudicator: Claude,
# not a human gold standard; every figure is PENDING_HUMAN_REVIEW.
LABEL_QUALITY = {
    "math_objects": {"vcaa": {"precision": 0.795, "recall": 0.742, "round": "round6_objects_test", "parts": 40},
                     "trial": {"precision": 0.768, "recall": 0.729, "round": "round11_trial_objects_test", "parts": 40},
                     "confidence": "medium"},
    "part_dependency_edges": {"precision": 0.545, "recall": 0.2, "round": "round4_independent_test", "questions": 20,
                              "confidence": "low",
                              "semantics": "detected edges are a lower bound; an undetected edge is NOT evidence of independence",
                              "round12_trial_test": {"precision": 0.765, "recall": 0.26, "f1": 0.388, "questions": 20},
                              "reference_set_55": {"precision": 0.518, "recall": 0.254, "f1": 0.341}},
    "dependency_reference": {"confidence": "medium", "adjudicator": "Claude (TITAN); PENDING_HUMAN_REVIEW",
                             "scope": "72 VCAA Methods sd2023 constructed-response questions (all multi-part CR items of the 12 reference papers)",
                             "semantics": "full adjudicated leaf-edge labels: an absent edge is a judgement of independence, not a detector miss"},
    "parameter_analysis": {"precision": 0.625, "recall": 0.556, "round": "round9_cognitive_test", "confidence": "low"},
    "modelling": {"precision": 1.0, "recall": 0.5, "round": "round9_cognitive_test", "confidence": "low",
                  "semantics": "flag present is usually right; absence is weak evidence"},
    "inverse_reasoning": {"precision": 0.5, "recall": 0.5, "round": "round9_cognitive_test", "confidence": "low"},
    "area_of_study": {"confidence": "medium", "note": "TITAN classifier topic mapped to area of study; per-part where marks allow"},
    "tasks": {"confidence": "medium", "note": "command-word rules; not separately validated after titan-rules-v3"},
    "figure_presence": {"confidence": "high", "note": "parser figure count; figure roles are rules"},
    "facility": {"confidence": "high", "note": "published VCAA report statistics; population marginal, no sample size"},
    "misconception_mechanism": {"precision": 0.769, "round": "misconception_mechanism_tagging", "confidence": "medium"},
    "human_confirmed": False,
}


def _code_hashes():
    if "tei_code" not in S._cache:
        S._cache["tei_code"] = {n: hashlib.sha256((S.HERE / n).read_bytes()).hexdigest() for n in ("service.py", "tei.py")}
    return S._cache["tei_code"]


def source_block():
    """Commit identity. The package cannot know its own commit; PIN.json names the code commit and its
    code hashes, and we report whether the running code still matches them."""
    pin = {}
    p = S.HERE / "PIN.json"
    if p.exists():
        pin = json.loads(p.read_text(encoding="utf-8"))
    code = _code_hashes()
    pinned = pin.get("code_sha256") or {}
    return {"commit": pin.get("commit"), "branch": pin.get("branch"),
            "code_sha256": code,
            "code_matches_pinned_commit": bool(pinned) and all(pinned.get(k) == v for k, v in code.items()),
            "note": "pin the commit that contains PIN.json; code_matches_pinned_commit=false means local edits"}


def contract_block(scope, quality_keys, flags=None):
    return {"contract_version": CONTRACT, "source": source_block(), "scope": scope,
            "data_quality": {"labels": {k: LABEL_QUALITY[k] for k in quality_keys if k in LABEL_QUALITY},
                             "human_confirmed": False, "adjudicator": "Claude (TITAN); PENDING_HUMAN_REVIEW",
                             "flags": flags or []}}


# ----------------------------------------------------------------------------- 1 curriculum
YEAR_LEVEL = {"U1": "Year 11 (typical)", "U2": "Year 11 (typical)", "U34": "Year 12 (typical)"}


def get_curriculum(request):
    g = S._load("curriculum_graph.json")
    subj = S._req(request, "subject", "MM", S.SUBJECTS)
    unit = S._req(request, "unit", "U34", {"U1", "U2", "U34"})
    aos = request.get("area_of_study")
    types = set(request.get("types") or ["area_of_study", "outcome", "content", "key_knowledge", "key_skill"])
    nodes = [n for n in g["nodes"].values() if n["subject"] == subj and n["unit"] == unit and n["type"] in types
             and (not aos or n["id"] == aos or n.get("area_of_study") == aos)]
    keep = ("id", "type", "name", "area_of_study", "level", "math_objects", "operations", "technology", "confidence", "evidence")
    out = []
    for n in sorted(nodes, key=lambda n: n["id"]):
        row = {k: n.get(k) for k in keep if k in n}
        row["year_level"] = YEAR_LEVEL[unit]
        row["source_locator"] = {"document": n["source"]["document"], "paragraph": n["source"].get("paragraph"),
                                 "sha256": n["source"]["sha256"], "locator": g["source"]["locator"]}
        out.append(row)
    counts = collections.Counter(n["type"] for n in out)
    result = {"study_design": {"version": g["curriculum_version"], "url": g["source"]["url"], "sha256": g["source"]["sha256"]},
              "subject": subj, "unit": unit, "year_level": YEAR_LEVEL[unit], "node_counts": dict(counts), "nodes": out,
              "names_are_truncated": "node names are short labels for identification; read the Study Design for wording"}
    meta = contract_block({"subject": subj, "unit": unit, "area_of_study": aos},
                          ["math_objects"], ["year_level is the usual school year, not stated by the Study Design",
                                             "math_objects on nodes are TITAN rules over the dot-point wording"])
    return result, g["coverage"]["missing"], [g["source"]], meta


# ----------------------------------------------------------------------------- 2 exam spec
SPEC_SHA = {"MM": "2bfa57f43960e5af74d452642ed077891cad923d1430d0ac0957e88262951e54"}
SPEC_URL = {"MM": "https://www.vcaa.vic.edu.au/sites/default/files/2025-04/mathmethods-specs-w.docx"}
# Facts paraphrased from the public VCAA Mathematical Methods examination specifications (from 2023);
# 'para' is the zero-based paragraph index of word/document.xml in the document with SPEC_SHA.
MM_SPEC = {
    "1": {"reading_minutes": 15, "writing_minutes": 60, "total_marks": 40, "study_score_weight": 0.20,
          "technology": "technology-free (no calculators, software or notes)",
          "formula_sheet": True, "outcomes": ["O1"], "areas_of_study": "all, in relation to Outcome 1",
          "sections": [{"id": "all", "format": "short-answer and extended-answer", "questions": None, "marks": 40,
                        "compulsory": True}],
          "purpose": "knowledge of concepts, carrying out algorithms without technology, applying concepts and skills",
          "para": {"time": 6, "weight": 10, "scope": 15, "format": 20, "marks": 21, "formula_sheet": 22}},
    "2": {"reading_minutes": 15, "writing_minutes": 120, "total_marks": 80, "study_score_weight": 0.40,
          "technology": "approved technology with numerical, graphical, symbolic and statistical functionality (CAS)",
          "formula_sheet": True, "outcomes": ["O1", "O2", "O3"], "areas_of_study": "all, in relation to all three outcomes; emphasis on Outcome 2",
          "sections": [{"id": "A", "format": "multiple choice", "questions": 20, "marks_each": 1, "marks": 20, "compulsory": True},
                       {"id": "B", "format": "short-answer and extended-answer, including multi-stage questions of increasing complexity",
                        "questions": None, "marks": 60, "compulsory": True}],
          "approved_materials_extra": ["protractors, set squares, curve-sketching aids", "one scientific calculator", "one bound reference"],
          "purpose": "understand and communicate ideas; interpret, analyse and solve routine and non-routine problems",
          "para": {"time": 7, "weight": 10, "scope": 16, "sections": [27, 28], "marks": 29, "materials": [38, 43]}},
}


def get_exam_spec(request):
    subj = S._req(request, "subject", "MM", S.SUBJECTS)
    exam = S._req(request, "exam", None, {"1", "2"})
    if subj != "MM":
        g = S._load("curriculum_graph.json")
        return ({"subject": subj, "exam_scope": g["exam_scope"].get(subj, {})},
                [{"field": "examination_specification", "reason": f"{subj} specification not encoded yet; Study Design scope only"}],
                [], contract_block({"subject": subj, "exam": exam}, [], ["partial"]))
    exams = {e: dict(v, minutes_per_mark=round(v["writing_minutes"] / v["total_marks"], 3)) for e, v in MM_SPEC.items()
             if not exam or e == exam}
    result = {"subject": "MM", "specification": "VCAA Mathematical Methods examination specifications (from 2023)",
              "status": "official_hard_requirements", "exams": exams,
              "source": {"url": SPEC_URL["MM"], "sha256": SPEC_SHA["MM"], "locator": "para = zero-based paragraph of word/document.xml"},
              "not_specified_officially": ["mark split across areas of study", "number of Section B / Exam 1 questions",
                                           "figure use", "cognitive mix (beyond outcome emphasis)",
                                           "see get_exam_blueprint for historical evidence on these"]}
    meta = contract_block({"subject": "MM", "exam": exam}, [], [])
    return result, [], [{"report": "MM-spec", "sha256": SPEC_SHA["MM"], "url": SPEC_URL["MM"]}], meta


# ----------------------------------------------------------------------------- shared: real papers as structures
def item_structure(q):
    """A real question as the structure-only record check_blueprint_conformance accepts."""
    parts = [{"label": p["label"], "marks": p.get("marks"), "area_of_study": p.get("area_of_study"),
              "tasks": p.get("tasks", []), "math_objects": p.get("math_objects", [])} for p in q["parts"]]
    dep = q.get("dependency") or {}
    edges = [e for e in dep.get("edges", []) if e[2] not in ("context", "sub_context")]
    cog = q.get("cognitive") or {}
    return {"id": q["id"], "question_type": q["question_type"], "marks": q["marks"], "area_of_study": q.get("area_of_study"),
            "has_figure": q["visual"]["figure_count"] > 0, "context": "context" in q["cues"],
            "multi_step": bool(cog.get("multi_step")), "parts": parts, "dependency_edges": edges,
            "tasks": q.get("tasks", []), "math_objects": q.get("math_objects", []),
            "cognitive": {k: v for k, v in cog.items() if isinstance(v, bool)}}


def reference_papers(subj, exam, stratum="vcaa_official", era="sd2023"):
    key = ("refpapers", subj, exam, stratum, era)
    if key not in S._cache:
        papers = [p for p in S._papers().values() if p["subject"] == subj and p["exam"] == exam
                  and p["stratum"] == stratum and p["curriculum_era"] == era]
        byp = collections.defaultdict(list)
        for q in S._questions():
            byp[q["paper"]].append(q)
        out = []
        total = 40 * int(exam) if subj == "MM" else None
        for p in sorted(papers, key=lambda p: (p.get("year") or 0, p.get("sitting") or "")):
            qs = byp.get(p["sha"], [])
            if total and (sum(q["marks"] or 0 for q in qs) != total or any(q["marks"] is None for q in qs)):
                continue  # same complete-paper rule as blueprint_priors
            out.append({"paper": p["sha"][:12], "year": p.get("year"), "sitting": p.get("sitting"),
                        "items": [item_structure(q) for q in qs]})
        S._cache[key] = out
    return S._cache[key]


def paper_metrics(items):
    from titan_ki.validate.blueprint_conformance import metrics
    m = metrics({"items": items})
    total = m["total_marks"] or 0
    cog = collections.Counter()
    tasks = collections.Counter()
    for i in items:
        for f, v in (i.get("cognitive") or {}).items():
            if v:
                cog[f] += i.get("marks") or 0
        ts = set(i.get("tasks") or []) | {t for p in i.get("parts", []) for t in p.get("tasks", [])}
        for t in ts:
            tasks[t] += 1
    cr = [i for i in items if i.get("question_type") != "multiple choice"]
    leaves = []
    for i in cr:
        labels = [p["label"] for p in i.get("parts", [])]
        leaves.append(sum(1 for l in labels if not any(o != l and o.startswith(l + ".") for o in labels)) or 1)
    m["cognitive_mark_share"] = {f: round(v / total, 4) for f, v in sorted(cog.items())} if total else {}
    m["distinct_tasks"] = len(tasks)
    m["top_task_question_share"] = round(max(tasks.values()) / len(items), 4) if tasks and items else None
    m["cr_mean_leaf_parts"] = round(sum(leaves) / len(leaves), 3) if leaves else None
    m["cr_max_marks_question"] = max((i.get("marks") or 0 for i in cr), default=None)
    m["areas_covered"] = sorted(k for k, v in m["aos_mark_share"].items() if v > 0 and k != "unmapped")
    return m


def _dist(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    s = sorted(vals)
    return {"n": len(s), "min": round(s[0], 4), "max": round(s[-1], 4), "mean": round(statistics.fmean(s), 4),
            "median": round(statistics.median(s), 4)}


def _profiles(subj, exam):
    return [dict(paper=p["paper"], year=p["year"], sitting=p["sitting"], metrics=paper_metrics(p["items"]))
            for p in reference_papers(subj, exam)]


def historical_envelope(profiles):
    keys = ("total_marks", "questions", "mc_questions", "cr_questions", "mark_share_with_figure", "mark_share_context",
            "mark_share_multi_step", "cr_mean_longest_dependency_chain", "cr_mean_leaf_parts", "cr_max_marks_question",
            "distinct_tasks", "top_task_question_share")
    env = {k: _dist([p["metrics"].get(k) for p in profiles]) for k in keys}
    areas = sorted({a for p in profiles for a in p["metrics"]["aos_mark_share"] if a != "unmapped"})
    env["aos_mark_share"] = {a: _dist([p["metrics"]["aos_mark_share"].get(a, 0.0) for p in profiles]) for a in areas}
    feats = sorted({f for p in profiles for f in p["metrics"]["cognitive_mark_share"]})
    env["cognitive_mark_share"] = {f: _dist([p["metrics"]["cognitive_mark_share"].get(f, 0.0) for p in profiles]) for f in feats}
    return env


# ----------------------------------------------------------------------------- 3 blueprint
def _official_requirements(exam):
    s = MM_SPEC[exam]
    req = [{"id": "total_marks", "value": s["total_marks"], "para": s["para"]["marks"]},
           {"id": "writing_minutes", "value": s["writing_minutes"], "para": s["para"]["time"]},
           {"id": "reading_minutes", "value": s["reading_minutes"], "para": s["para"]["time"]},
           {"id": "technology", "value": s["technology"], "para": s["para"]["time"]},
           {"id": "all_questions_compulsory", "value": True, "para": s["para"]["marks"]},
           {"id": "outcomes", "value": s["outcomes"], "para": s["para"]["scope"]},
           {"id": "all_areas_of_study_covered", "value": True, "para": s["para"]["scope"]}]
    if exam == "2":
        req += [{"id": "section_A", "value": {"questions": 20, "marks_each": 1, "marks": 20, "format": "multiple choice"},
                 "para": 27},
                {"id": "section_B", "value": {"marks": 60, "format": "short/extended answer incl. multi-stage of increasing complexity"},
                 "para": 28}]
    else:
        req += [{"id": "format", "value": "short-answer and extended-answer only (no multiple choice)", "para": s["para"]["format"]}]
    return req


def get_exam_blueprint(request):
    subj = S._req(request, "subject", "MM", S.SUBJECTS)
    exam = S._req(request, "exam", "2", {"1", "2"})
    if subj != "MM":
        raise S.ServiceError("bad_request", "get_exam_blueprint covers MM (Methods Units 3&4) first; use get_exam_blueprint_priors for SM/GM")
    profiles = _profiles(subj, exam)
    hist = historical_envelope(profiles)
    s = MM_SPEC[exam]
    cr_marks = 60 if exam == "2" else 40
    burden = {
        "minutes_per_mark": round(s["writing_minutes"] / s["total_marks"], 3),
        "by_section": ([{"section": "A", "marks": 20, "budget_minutes_at_uniform_rate": 30.0,
                         "note": "MC items are 1 mark each; uniform-rate budget is a planning figure, not an official allocation"},
                        {"section": "B", "marks": 60, "budget_minutes_at_uniform_rate": 90.0}] if exam == "2" else
                       [{"section": "all", "marks": 40, "budget_minutes_at_uniform_rate": 60.0}]),
        "constructed_response_marks": cr_marks,
        "cr_questions_range": [hist["cr_questions"]["min"], hist["cr_questions"]["max"]] if hist["cr_questions"] else None,
        "cr_marks_per_question_range": None,
    }
    per_q = [p["metrics"]["total_marks"] and (cr_marks / p["metrics"]["cr_questions"]) for p in profiles if p["metrics"]["cr_questions"]]
    burden["cr_marks_per_question_range"] = [round(min(per_q), 2), round(max(per_q), 2)] if per_q else None
    # cognitive demand by question type, from real items in the stratum
    rows = S._filter_questions({"subject": subj, "exam": exam, "source_stratum": "vcaa_official", "curriculum_era": "sd2023"})
    by_type = {}
    for t in sorted({q["question_type"] for q in rows}):
        rs = [q for q in rows if q["question_type"] == t]
        by_type[t] = {"questions": len(rs), "marks": _dist([q["marks"] for q in rs]),
                      "cognitive_rate": {f: round(sum(1 for q in rs if q["cognitive"].get(f)) / len(rs), 3) for f in
                                         ("procedural", "multi_step", "representation_transfer", "parameter_analysis",
                                          "modelling", "reasoning", "interpretation", "inverse_reasoning")},
                      "figure_rate": round(sum(1 for q in rs if q["visual"]["figure_count"] > 0) / len(rs), 3)}
    cross = [q for q in rows if q["question_type"] != "multiple choice"]
    integ = []
    for q in cross:
        areas = {p.get("area_of_study") for p in q["parts"] if p.get("area_of_study")}
        integ.append(len(areas))
    synthesis = {"cr_questions": len(cross),
                 "share_spanning_2plus_areas": round(sum(1 for k in integ if k >= 2) / len(integ), 3) if integ else None,
                 "share_spanning_3plus_areas": round(sum(1 for k in integ if k >= 3) / len(integ), 3) if integ else None,
                 "share_with_detected_dependency": round(sum(1 for q in cross if any(e[2] not in ("context", "sub_context")
                                                                                   for e in (q.get("dependency") or {}).get("edges", []))) / len(cross), 3) if cross else None,
                 "dependency_note": LABEL_QUALITY["part_dependency_edges"]["semantics"] + " (recall about 0.25); "
                                    "see dependency_structure_reference for adjudicated full labels"}
    result = {
        "subject": "MM", "exam": exam,
        "official_requirements": _official_requirements(exam),
        "historical_preferences": {
            "status": "historical_statistics_not_requirements",
            "reference": "VCAA Mathematical Methods sd2023 papers in the authorised Dev corpus (main and NHT sittings)",
            "papers": len(profiles),
            "envelope": hist,
            "how_to_use": ["treat [min, max] across real papers as the plausible envelope; do not target the mean",
                           "real papers differ: see per_paper; a candidate matching every mean would be atypical",
                           "n is 6 papers; ranges are wide and will widen with more sittings"]},
        "per_paper": profiles,
        "cognitive_by_question_type": by_type,
        "cross_topic_synthesis": synthesis,
        "dependency_structure_reference": dependency_reference(exam),
        "time_and_burden": burden,
    }
    flags = ["historical envelope from 6 papers per exam", "cognitive shares are rule labels (low confidence)",
             "rule-detected dependency metrics are lower bounds; dependency_structure_reference is adjudicated (pending human review)"]
    meta = contract_block({"subject": "MM", "exam": exam, "stratum": "vcaa_official", "curriculum_era": "sd2023"},
                          ["area_of_study", "math_objects", "part_dependency_edges", "dependency_reference", "parameter_analysis", "modelling",
                           "inverse_reasoning", "tasks", "figure_presence"], flags)
    missing = [{"field": "official_area_weights", "reason": "the specification sets no area-of-study mark split"}]
    return result, missing, [{"report": "MM-spec", "sha256": SPEC_SHA["MM"], "url": SPEC_URL["MM"]}], meta


def dependency_reference(exam):
    d = S._load("dependency_reference.json")
    e = d["by_exam"].get(str(exam))
    if not e:
        return None
    return {"pooled": e["pooled"], "real_paper_range": e["real_paper_range"],
            "per_paper": [{"paper": k, **v} for k, v in e["per_paper"].items()],
            "label_semantics": d["label_semantics"], "definition": d["definition"], "adjudicator": d["adjudicator"],
            "automatic_detector_agreement": d["detector_agreement"],
            "how_to_use": ["use these adjudicated figures, not the rule-detected rates, when planning part dependency",
                           "share_of_leaves_with_prerequisite = leaf parts that need an earlier part's result",
                           "real papers vary widely; the per-paper range is the plausible envelope"]}


# ----------------------------------------------------------------------------- 4 difficulty (wraps v1.0)
def get_difficulty_evidence(request):
    result, missing, sources = S.get_difficulty_evidence(request)
    d = S._load("difficulty_evidence.json")
    subj = request.get("subject", "MM")
    items = [it for it in d["items"] if it["subject"] == subj]
    cov = collections.defaultdict(lambda: {"items": 0, "with_facility": 0, "marks": 0, "exact_link": 0})
    for it in items:
        k = f"{it.get('year')}|{it.get('sitting', 'main')}|E{it['exam']}"
        c = cov[k]
        c["items"] += 1
        c["with_facility"] += it.get("observed_facility") is not None
        c["marks"] += it.get("bank_marks") or 0
        c["exact_link"] += it.get("match") == "exact"
    conf = collections.Counter(it.get("confidence") for it in items)
    fields = collections.Counter(k for it in items for k, v in it.items() if v is None)
    result["coverage"] = {"by_year_sitting_exam": dict(sorted(cov.items())), "confidence_counts": dict(conf),
                          "null_field_counts": dict(fields.most_common(12)),
                          "items_total": len(items),
                          "with_facility": sum(1 for it in items if it.get("observed_facility") is not None)}
    result["usage_rules"] = ["population statistics from VCAA examination reports; no student-level data",
                             "match=medium links are approximate (item located by position, not content); exclude for training if precision matters",
                             "MC distractor shares are published option percentages; the keyed letter is not stored",
                             "TITAN does not predict difficulty; prediction belongs to the NEXUS/Gemini engine"]
    meta = contract_block({"subject": subj, "exam": request.get("exam")}, ["facility"],
                          ["NHT reports publish no statistics", "no sample sizes or discrimination indices are published"])
    return result, missing, sources, meta


# ----------------------------------------------------------------------------- 5 design priors
def get_question_design_priors(request):
    subj = S._req(request, "subject", "MM", S.SUBJECTS)
    exam = S._req(request, "exam", None, {"1", "2"})
    stratum = S._req(request, "source_stratum", "vcaa_official", S.STRATA | {"all"})
    era = S._req(request, "curriculum_era", "sd2023", S.ERAS | {"all"})
    rows = S._filter_questions({"subject": subj, "exam": exam, "source_stratum": stratum, "curriculum_era": era,
                                "area_of_study": request.get("area_of_study"), "question_type": request.get("question_type")})
    if not rows:
        return {}, [{"field": "rows", "reason": "no authorised Dev questions match"}], [], contract_block({}, [], [])
    n = len(rows)
    combos = collections.Counter(tuple(sorted(q["math_objects"])) for q in rows if len(q["math_objects"]) >= 2)
    objs = collections.Counter(o for q in rows for o in q["math_objects"])
    cues = collections.Counter(c for q in rows for c in set(q["cues"]))
    cog = {f: round(sum(1 for q in rows if q["cognitive"].get(f)) / n, 4) for f in
           ("direct_recall", "procedural", "multi_step", "representation_transfer", "parameter_analysis", "modelling",
            "reasoning", "hidden_condition", "interpretation", "inverse_reasoning")}
    cr = [q for q in rows if q["question_type"] != "multiple choice" and q["parts"]]
    edge_types = collections.Counter(e[2] for q in cr for e in (q.get("dependency") or {}).get("edges", [])
                                     if e[2] not in ("context", "sub_context"))
    chains = collections.Counter((q.get("dependency") or {}).get("longest_chain", 0) for q in cr)
    detected = sum(1 for q in cr if any(e[2] not in ("context", "sub_context") for e in (q.get("dependency") or {}).get("edges", [])))
    rate = detected / len(cr) if cr else None
    rec = LABEL_QUALITY["part_dependency_edges"]["recall"]
    leaf_marks = collections.Counter()
    task_seq = collections.Counter()
    for q in cr:
        labels = [p["label"] for p in q["parts"]]
        leaves = [p for p in q["parts"] if not any(o != p["label"] and o.startswith(p["label"] + ".") for o in labels)]
        leaf_marks[tuple(p.get("marks") for p in leaves)] += 1
        for a, b in zip(leaves, leaves[1:]):
            for ta in a.get("tasks") or ["unlabelled"]:
                for tb in b.get("tasks") or ["unlabelled"]:
                    task_seq[(ta, tb)] += 1
    # difficulty by cognitive feature (VCAA items with facility), for NEXUS/Gemini features
    fac = {}
    d = S._load("difficulty_evidence.json")["items"]
    for f in cog:
        a = [it["observed_facility"] for it in d if it["subject"] == subj and it.get("observed_facility") is not None
             and (not exam or it["exam"] == exam) and ((it.get("features") or {}).get("question_cognitive") or {}).get(f)]
        b = [it["observed_facility"] for it in d if it["subject"] == subj and it.get("observed_facility") is not None
             and (not exam or it["exam"] == exam) and not ((it.get("features") or {}).get("question_cognitive") or {}).get(f)]
        fac[f] = {"with": _dist(a), "without": _dist(b)}
    result = {
        "questions": n, "papers": len({q["paper"] for q in rows}),
        "object_counts": dict(objs.most_common(30)),
        "object_combinations": [{"objects": list(k), "questions": v} for k, v in combos.most_common(25)],
        "cognitive_task_rates": cog,
        "context_and_cues": {c: round(v / n, 4) for c, v in cues.most_common()},
        "modelling_rate": cog["modelling"], "parameter_analysis_rate": cog["parameter_analysis"],
        "inverse_reasoning_rate": cog["inverse_reasoning"],
        "dependency_structure": {
            "cr_questions": len(cr),
            "detected_dependency_rate": round(rate, 4) if rate is not None else None,
            "rate_is": "lower_bound",
            "recall_adjusted_estimate": (round(min(1.0, rate / rec), 3) if rate is not None else None),
            "recall_adjusted_note": "observed rate / measured recall 0.20 (n=20 questions); very uncertain, capped at 1",
            "edge_type_counts": dict(edge_types.most_common()),
            "longest_chain_distribution": {str(k): v for k, v in sorted(chains.items())},
            "confidence": "low",
            "adjudicated_reference": ({ex: (dependency_reference(ex) or {}).get("pooled") for ex in ([exam] if exam else ["1", "2"])}
                                      if subj == "MM" else None),
            "adjudicated_reference_note": "VCAA Methods sd2023 only; full labels, prefer over the detected rate"},
        "part_mark_sequences": [{"marks": list(k), "questions": v} for k, v in leaf_marks.most_common(15)],
        "task_transitions": [{"from": a, "to": b, "count": v} for (a, b), v in task_seq.most_common(20)],
        "facility_by_cognitive_feature": fac,
        "label_quality": {k: LABEL_QUALITY[k] for k in ("math_objects", "part_dependency_edges", "parameter_analysis",
                                                        "modelling", "inverse_reasoning", "tasks")},
    }
    meta = contract_block({"subject": subj, "exam": exam, "stratum": stratum, "curriculum_era": era},
                          ["math_objects", "part_dependency_edges", "parameter_analysis", "modelling", "inverse_reasoning", "tasks"],
                          ["rates of low-confidence labels are indicative only", "dependency rates are lower bounds"])
    return result, [], [], meta


# ----------------------------------------------------------------------------- 6 conformance
def _inside(v, r):
    return r is not None and v is not None and r["min"] <= v <= r["max"]


def _calibration(exam):
    """Leave-one-out: each real VCAA paper scored against the other five. Gives the warning counts a real paper gets."""
    key = ("conf_cal", exam)
    if key not in S._cache:
        rows = []
        for p in reference_papers("MM", exam):
            r = conformance({"subject": "MM", "exam": exam, "items": p["items"]}, exclude_paper=p["paper"], calibrate=False)
            rows.append({"paper": p["paper"], "year": p["year"], "sitting": p["sitting"],
                         "warnings": r["summary"]["warnings"], "outside_historical_range": r["summary"]["outside_historical_range"],
                         "aos_l1_to_historical_mean": r["summary"]["aos_l1_to_historical_mean"]})
        S._cache[key] = rows
    return S._cache[key]


def conformance(paper, exclude_paper=None, calibrate=True):
    subj = paper.get("subject", "MM")
    exam = str(paper.get("exam"))
    if subj != "MM" or exam not in ("1", "2"):
        raise S.ServiceError("bad_request", "conformance covers MM exam 1 and 2")
    items = paper.get("items") or []
    if not items:
        raise S.ServiceError("bad_request", "paper.items is required (structure only)")
    m = paper_metrics(items)
    profiles = [p for p in _profiles(subj, exam) if p["paper"] != exclude_paper]
    hist = historical_envelope(profiles)
    findings = []

    def add(kind, metric, value, expected, severity, why):
        findings.append({"kind": kind, "metric": metric, "value": value, "expected": expected, "severity": severity, "why": why})

    spec = MM_SPEC[exam]
    if m["total_marks"] != spec["total_marks"]:
        add("official_violation", "total_marks", m["total_marks"], spec["total_marks"], "error", "specification fixes total marks")
    mc = [i for i in items if i.get("question_type") == "multiple choice"]
    if exam == "2":
        if len(mc) != 20 or any(i.get("marks") != 1 for i in mc):
            add("official_violation", "section_A", {"mc_questions": len(mc), "mc_marks": sum(i.get("marks") or 0 for i in mc)},
                {"mc_questions": 20, "marks_each": 1}, "error", "Section A is 20 x 1-mark MC")
        crm = sum(i.get("marks") or 0 for i in items if i.get("question_type") != "multiple choice")
        if crm != 60:
            add("official_violation", "section_B_marks", crm, 60, "error", "Section B is worth 60 marks")
    elif mc:
        add("official_violation", "multiple_choice_in_exam1", len(mc), 0, "error", "Exam 1 is short/extended answer only")
    areas = {f"VCE.MM.U34.AOS{k}" for k in "1234"}
    missing_areas = sorted(areas - set(m["areas_covered"]))
    if missing_areas:
        add("official_check_label_dependent", "areas_of_study_covered", m["areas_covered"], sorted(areas), "warning",
            "the specification examines all areas of study; this check depends on area labels, and TITAN's own labels "
            "miss an area on one real VCAA paper (2026 NHT Exam 1), so confirm before treating it as a violation")
    if paper.get("technology") and exam == "1" and paper["technology"] != "technology-free":
        add("official_violation", "technology", paper["technology"], "technology-free", "error", "Exam 1 is technology-free")
    has_tasks = any(i.get("tasks") or any(p.get("tasks") for p in i.get("parts", [])) for i in items)
    has_cog = any(i.get("cognitive") for i in items)
    not_assessed = []
    if not has_tasks:
        not_assessed += ["distinct_tasks", "top_task_question_share", "cognitive_monotony"]
    if not has_cog:
        not_assessed += ["cognitive_mark_share"]
    for k in ("questions", "cr_questions", "mark_share_with_figure", "mark_share_context", "mark_share_multi_step",
              "cr_mean_longest_dependency_chain", "cr_mean_leaf_parts", "cr_max_marks_question", "distinct_tasks",
              "top_task_question_share"):
        if k in not_assessed:
            continue
        r = hist.get(k)
        v = m.get(k)
        if r and v is not None and not _inside(v, r):
            weak = k in ("cr_mean_longest_dependency_chain", "mark_share_multi_step")
            add("outside_historical_range", k, round(v, 4) if isinstance(v, float) else v, [r["min"], r["max"]],
                "info" if weak else "warning",
                "historical preference, not a rule" + ("; reference uses low-recall labels" if weak else ""))
    for a, r in hist["aos_mark_share"].items():
        v = m["aos_mark_share"].get(a, 0.0)
        if not _inside(v, r):
            add("outside_historical_range", f"aos_mark_share[{a}]", round(v, 4), [r["min"], r["max"]], "warning",
                "knowledge-area imbalance relative to every real paper")
    for f, r in (hist["cognitive_mark_share"].items() if has_cog else []):
        v = m["cognitive_mark_share"].get(f, 0.0)
        if f in ("procedural", "multi_step", "reasoning", "interpretation", "representation_transfer") and not _inside(v, r):
            add("outside_historical_range", f"cognitive_mark_share[{f}]", v, [r["min"], r["max"]], "info",
                "cognitive mix differs from real papers (labels supplied by caller vs TITAN rules on real papers)")
    if has_tasks and m["top_task_question_share"] is not None and hist.get("top_task_question_share") and \
            m["top_task_question_share"] > hist["top_task_question_share"]["max"]:
        add("diagnostic", "cognitive_monotony", m["top_task_question_share"], hist["top_task_question_share"]["max"], "warning",
            "one task type dominates more than in any real paper")
    dep_ref = dependency_reference(exam)
    if paper.get("dependency_labels") == "complete" and dep_ref:
        cr = [i for i in items if i.get("question_type") != "multiple choice" and len(i.get("parts") or []) >= 2]
        if cr:
            lv = sum(len(i["parts"]) for i in cr)
            dep_leaves = sum(len({e[1] for e in i.get("dependency_edges") or []}) for i in cr)
            dm = {"share_of_leaves_with_prerequisite": round(dep_leaves / lv, 3),
                  "mean_edges_per_question": round(sum(len(i.get("dependency_edges") or []) for i in cr) / len(cr), 2)}
            m["dependency_adjudicated_style"] = dm
            for k, v in dm.items():
                lo, hi = dep_ref["real_paper_range"][k]
                if not lo <= v <= hi:
                    add("outside_adjudicated_range", k, v, [lo, hi], "info",
                        "part-dependency density differs from every real paper (reference labels adjudicated, pending human review)")
    else:
        not_assessed.append("dependency_density")
    l1 = round(sum(abs(m["aos_mark_share"].get(a, 0.0) - r["mean"]) for a, r in hist["aos_mark_share"].items()), 4)
    summary = {"official_violations": sum(1 for f in findings if f["kind"] == "official_violation"),
               "outside_historical_range": sum(1 for f in findings if f["kind"] == "outside_historical_range"),
               "warnings": sum(1 for f in findings if f["severity"] == "warning"),
               "aos_l1_to_historical_mean": l1,
               "not_assessed": not_assessed}
    cal = None
    if calibrate:
        cal = _calibration(exam)
        mw = max(r["warnings"] for r in cal)
        ml = max(r["aos_l1_to_historical_mean"] for r in cal)
        summary["verdict"] = ("official_violation" if summary["official_violations"] else
                              "within_real_paper_variation" if summary["warnings"] <= mw and l1 <= ml else
                              "beyond_real_paper_variation")
        summary["real_paper_max_warnings"] = mw
        summary["real_paper_max_aos_l1"] = ml
    return {"metrics": m, "findings": findings,
            "summary": summary,
            "calibration_real_papers_leave_one_out": cal,
            "reference_papers": len(profiles),
            "fields_used": ["question_type", "marks", "area_of_study", "has_figure", "context", "multi_step", "parts[].marks",
                            "parts[].area_of_study", "parts[].tasks", "dependency_edges", "tasks", "cognitive{}"]}


def check_blueprint_conformance(request):
    paper = request.get("paper") or request
    res = conformance(paper)
    meta = contract_block({"subject": paper.get("subject", "MM"), "exam": str(paper.get("exam"))},
                          ["area_of_study", "part_dependency_edges", "tasks"],
                          ["outside_historical_range is evidence for review, not a failure",
                           "calibration: see docs/eval/titan_ki/tei_calibration.json (real papers, leave-one-out)"])
    return res, [], [{"report": "MM-spec", "sha256": SPEC_SHA["MM"]}], meta


# ----------------------------------------------------------------------------- 7 originality
def _seq_sim(a, b):
    """Similarity of two task sequences (per leaf part): LCS / longer length."""
    if not a and not b:
        return 1.0
    la, lb = len(a), len(b)
    dp = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la):
        for j in range(lb):
            dp[i + 1][j + 1] = dp[i][j] + 1 if a[i] == b[j] else max(dp[i][j + 1], dp[i + 1][j])
    return dp[la][lb] / max(la, lb)


def _cand_structure(c):
    parts = c.get("parts") or []
    if parts:
        seq = [tuple(sorted(p.get("tasks") or [])) for p in parts]
        marks = [p.get("marks") for p in parts]
        objs = set(c.get("math_objects") or []) | {o for p in parts for o in p.get("math_objects", [])}
    else:
        seq = [tuple(sorted(c.get("tasks") or []))]
        marks = [c.get("marks")]
        objs = set(c.get("math_objects") or [])
    path = list(c.get("solution_operations") or [])
    return objs, seq, marks, path


def _real_structures():
    if "orig_idx" not in S._cache:
        idx = []
        for q in S._questions():
            if not q["math_objects"]:
                continue
            labels = [p["label"] for p in q["parts"]]
            leaves = [p for p in q["parts"] if not any(o != p["label"] and o.startswith(p["label"] + ".") for o in labels)]
            if leaves:
                seq = [tuple(sorted(p.get("tasks") or [])) for p in leaves]
                marks = [p.get("marks") for p in leaves]
            else:
                seq, marks = [tuple(sorted(q.get("tasks") or []))], [q["marks"]]
            path = [t for p in leaves for t in p.get("tasks", [])] if leaves else list(q.get("tasks") or [])
            idx.append((q["id"], frozenset(q["math_objects"]), seq, marks, path, q["question_type"]))
        freq = collections.Counter((o, tuple(s)) for _, o, s, *_ in idx)
        S._cache["orig_idx"] = (idx, freq)
    return S._cache["orig_idx"]


def originality(c, exclude_ids=()):
    objs, seq, marks, path = _cand_structure(c)
    qtype = c.get("question_type")
    idx, freq = _real_structures()
    scored = []
    for qid, o, s, mk, pth, qt in idx:
        if qid in exclude_ids or (qtype and qt != qtype):
            continue
        oj = S._jac(objs, o)
        if oj < 0.5:
            continue
        ss = _seq_sim(seq, s)
        ms = 1.0 if marks == mk else 0.0
        ps = _seq_sim(path, pth) if path and pth else None
        score = 0.45 * oj + 0.35 * ss + 0.1 * ms + 0.1 * (ps if ps is not None else ss)
        scored.append((round(score, 4), qid, round(oj, 3), round(ss, 3), ms, ps, (o, tuple(s))))
    scored.sort(reverse=True)
    top = scored[: int(c.get("top", 5))]
    text_ev = None
    if isinstance(c.get("text"), str) and c["text"].strip():
        r, _, _ = S.check_source_similarity({"text": c["text"], "top": 3})
        text_ev = {k: r.get(k) for k in ("verdict", "best_shingle_jaccard", "best_word_jaccard", "matches")} if r else {"verdict": "too_short"}
    best = top[0] if top else None
    commonness = freq.get(best[6], 0) if best else 0
    struct_level = "none"
    if best:
        if best[2] == 1.0 and best[3] == 1.0 and best[4] == 1.0 and len(seq) >= 2:
            struct_level = "identical_structure"
        elif best[0] >= 0.85:
            struct_level = "close_structure"
        elif best[0] >= 0.7:
            struct_level = "related_structure"
    risk = "low"
    reasons = []
    tv = (text_ev or {}).get("verdict")
    if tv == "near_duplicate":
        risk = "high"
        reasons.append("wording near-duplicate of a real item")
    elif tv == "similar":
        risk = "medium"
        reasons.append("wording similar to a real item")
    if struct_level == "identical_structure" and commonness <= 2:
        risk = "high" if tv in ("similar", "near_duplicate") else max(risk, "medium", key=["low", "medium", "high"].index)
        reasons.append("same objects, task sequence and part marks as a rarely-attested real item")
    elif struct_level in ("identical_structure", "close_structure") and commonness > 2:
        reasons.append(f"structure shared by {commonness} real items: a common VCE pattern, not by itself a copying signal")
    elif struct_level == "close_structure":
        risk = max(risk, "medium", key=["low", "medium", "high"].index)
        reasons.append("close to one real item's object set and part/task sequence")
    return {"risk": risk, "reasons": reasons, "text_evidence": text_ev,
            "structure_evidence": {"level": struct_level, "pattern_frequency_in_corpus": commonness,
                                   "matches": [{"item_id": q, "score": s, "object_jaccard": oj, "task_sequence_similarity": ss,
                                                "same_part_marks": bool(ms), "solution_path_similarity": ps}
                                               for s, q, oj, ss, ms, ps, _ in top]},
            "policy": "evidence only: item ids and overlap scores; no source wording, figures or answers are returned",
            "method": "objects Jaccard 0.45 + leaf-part task-sequence LCS 0.35 + part marks 0.10 + solution-path LCS 0.10; "
                      "text via " + S.SIG_VERSION}


def check_originality_risk(request):
    c = request.get("candidate") or request
    if not (c.get("math_objects") or c.get("parts") or c.get("text")):
        raise S.ServiceError("bad_request", "candidate needs math_objects/parts (structure) and/or text")
    res = originality(c)
    meta = contract_block({"corpus": "all authorised Dev items (all strata)"}, ["math_objects", "tasks"],
                          ["structure labels of real items are rules; a low risk is not an originality clearance",
                           "candidate text is fingerprinted in memory and never stored or echoed"])
    return res, [], [], meta


CAPABILITIES = {
    "get_curriculum": get_curriculum,
    "get_exam_spec": get_exam_spec,
    "get_exam_blueprint": get_exam_blueprint,
    "get_question_design_priors": get_question_design_priors,
    "check_blueprint_conformance": check_blueprint_conformance,
    "check_originality_risk": check_originality_risk,
    "get_difficulty_evidence": get_difficulty_evidence,
}

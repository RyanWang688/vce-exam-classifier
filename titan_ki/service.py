"""TITAN Exam Knowledge Service (titan-ki) — read-only, versioned, stdlib only.

Library:   from titan_ki.service import call; call("get_exam_blueprint_priors", {...})
CLI:       python -I -B titan_ki/service.py <capability>   (JSON request on stdin, JSON envelope on stdout)
           python -I -B titan_ki/service.py capabilities

Data comes from titan_ki/data (or $TITAN_KI_DATA). Every file is checked
against data/MANIFEST.json before use; any mismatch fails closed. No call
writes anything. Outputs are derived structure and statistics only: no
protected question text, figures, answers or report wording.
"""

import collections
import hashlib
import json
import os
import re
import sys
from pathlib import Path

API_VERSION = "1.1.0"
SERVICE = "titan-ki"
HERE = Path(__file__).resolve().parent
_cache = {}


class ServiceError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _data_dir():
    return Path(os.environ.get("TITAN_KI_DATA") or (HERE / "data"))


def _manifest():
    if "manifest" not in _cache:
        path = _data_dir() / "MANIFEST.json"
        if not path.exists():
            raise ServiceError("integrity", "data MANIFEST.json missing")
        _cache["manifest"] = json.loads(path.read_text(encoding="utf-8"))
    return _cache["manifest"]


def _load(name):
    if name not in _cache:
        m = _manifest()
        entry = m["files"].get(name)
        if not entry:
            raise ServiceError("integrity", f"{name} not in manifest")
        raw = (_data_dir() / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ServiceError("integrity", f"{name} does not match manifest; refusing to serve")
        _cache[name] = json.loads(raw.decode("utf-8"))
    return _cache[name]


def _envelope(capability, request, result, missing=None, sources=None):
    m = _manifest()
    return {
        "service": SERVICE, "api_version": API_VERSION, "data_version": m["data_version"],
        "data_class": m.get("data_class", "real_derived"), "capability": capability, "request": request,
        "status": "ok" if result not in (None, [], {}) else "empty", "result": result,
        "missing": missing or [], "provenance": {"manifest": m["data_version"], "sources": sources or []},
        "read_only": True,
    }


def _req(request, key, default=None, allowed=None):
    v = request.get(key, default)
    if allowed is not None and v is not None and v not in allowed:
        raise ServiceError("bad_request", f"{key} must be one of {sorted(allowed)}")
    return v


SUBJECTS = {"MM", "SM", "GM"}
STRATA = {"vcaa_official", "commercial_trial", "school_or_teacher", "unknown"}
ERAS = {"sd2023", "sd2016", "pre2016", "unknown"}


# ---------------------------------------------------------------- curriculum
def get_curriculum_graph(request):
    g = _load("curriculum_graph.json")
    subj = _req(request, "subject", None, SUBJECTS)
    unit = _req(request, "unit", None, {"U1", "U2", "U34"})
    ids = set(request.get("node_ids") or [])
    nodes = {k: v for k, v in g["nodes"].items()
             if (not subj or v["subject"] == subj) and (not unit or v["unit"] == unit) and (not ids or k in ids)}
    keep = set(nodes)
    out = {"curriculum_version": g["curriculum_version"], "nodes": nodes,
           "edges": [e for e in g["edges"] if e[0] in keep or e[2] in keep]}
    if request.get("include_derived"):
        out["derived_edges"] = [e for e in g["derived_edges"] if e["from"] in keep or e["to"] in keep]
    if request.get("include_profile"):
        prof = _load("curriculum_profile.json")["profiles"]
        out["historical_profile"] = {k: v for k, v in prof.items() if k in keep}
    if request.get("dependencies_of"):
        n = request["dependencies_of"]
        out["dependencies"] = {
            "contained_in": [e[0] for e in g["edges"] if e[2] == n],
            "contains": [e[2] for e in g["edges"] if e[0] == n],
            "prerequisite_candidates": [e for e in g["derived_edges"] if e["to"] == n and e["relation"] == "prerequisite_candidate"],
            "leads_to_candidates": [e for e in g["derived_edges"] if e["from"] == n and e["relation"] == "prerequisite_candidate"],
        }
    return out, g["coverage"]["missing"], [g["source"]]


def get_curriculum_constraints(request):
    g = _load("curriculum_graph.json")
    subj = _req(request, "subject", "MM", SUBJECTS)
    exam = _req(request, "exam", None, {"1", "2"})
    objs = request.get("math_objects") or []
    content = [n for n in g["nodes"].values() if n["subject"] == subj and n["unit"] == "U34" and n["type"] == "content"]
    skills = [n for n in g["nodes"].values() if n["subject"] == subj and n["unit"] == "U34" and n["type"] == "key_skill"]
    out = {
        "subject": subj, "curriculum_version": g["curriculum_version"],
        "areas_of_study": {k: v["name"] for k, v in g["nodes"].items() if v["subject"] == subj and v["unit"] == "U34" and v["type"] == "area_of_study"},
        "exam_scope": g["exam_scope"].get(subj, {}) if not exam else {f"exam{exam}": g["exam_scope"].get(subj, {}).get(f"exam{exam}")},
        "by_hand_skills": [{"id": n["id"], "name": n["name"]} for n in skills if n.get("technology") == "by-hand"],
        "technology_skills": [{"id": n["id"], "name": n["name"]} for n in skills if n.get("technology") == "technology-required"],
    }
    bp = _load("blueprint_priors.json")
    if exam:
        off = next((b["official_constraints"] for b in bp["blueprints"]
                    if b["subject"] == subj and b["exam"] == exam and b["official_constraints"]), None)
        out["examination_specification"] = off
    if objs:
        chk = {}
        for o in objs:
            hits = [n["id"] for n in content if o in n.get("math_objects", [])]
            chk[o] = {"status": "in_study_design" if hits else "not_found_by_rules", "nodes": hits[:10]}
        out["object_scope_check"] = chk
        out["object_scope_note"] = ("not_found_by_rules means TITAN rules found no Units 3-4 dot point naming the object; "
                                    "treat as possibly out of scope and confirm against the Study Design wording.")
    missing = [] if exam or subj != "MM" else []
    if subj != "MM" and exam:
        missing.append({"field": "examination_specification", "reason": f"{subj} specification not yet downloaded (rate-limited); Study Design scope only"})
    return out, missing, [g["source"], bp["official_source"]]


# ---------------------------------------------------------------- blueprints
def get_exam_blueprint_priors(request):
    bp = _load("blueprint_priors.json")
    subj = _req(request, "subject", "MM", SUBJECTS)
    exam = _req(request, "exam", None, {"1", "2"})
    stratum = _req(request, "source_stratum", "vcaa_official", STRATA | {"all"})
    era = _req(request, "curriculum_era", "sd2023", ERAS | {"all"})
    rows = [b for b in bp["blueprints"] if b["subject"] == subj and (not exam or b["exam"] == exam)
            and (stratum == "all" or b["source_stratum"] == stratum) and (era == "all" or b["curriculum_era"] == era)]
    missing = []
    for b in rows:
        if b["papers_complete"] < 5:
            missing.append({"blueprint": b["id"], "reason": f"only {b['papers_complete']} complete papers; treat as weak evidence"})
    return {"blueprints": rows, "strata_definition": bp["strata_definition"], "notes": bp["notes"]}, missing, [bp["official_source"]]


# ---------------------------------------------------------------- questions
def _questions():
    return _load("questions.json")["questions"]


def _papers():
    if "papers_idx" not in _cache:
        _cache["papers_idx"] = {p["sha"]: p for p in _load("papers.json")["papers"]}
    return _cache["papers_idx"]


def _filter_questions(request):
    subj = _req(request, "subject", None, SUBJECTS)
    exam = _req(request, "exam", None, {"1", "2"})
    stratum = _req(request, "source_stratum", "vcaa_official", STRATA | {"all"})
    era = _req(request, "curriculum_era", "all", ERAS | {"all"})
    aos = request.get("area_of_study")
    objs = set(request.get("math_objects") or [])
    qtype = request.get("question_type")
    papers = _papers()
    out = []
    for q in _questions():
        p = papers.get(q["paper"])
        if not p:
            continue
        if subj and p["subject"] != subj or exam and p["exam"] != exam:
            continue
        if stratum != "all" and p["stratum"] != stratum or era != "all" and p["curriculum_era"] != era:
            continue
        if aos and q.get("area_of_study") != aos and not any(pt.get("area_of_study") == aos for pt in q["parts"]):
            continue
        if objs and not objs <= set(q["math_objects"]):
            continue
        if qtype and q["question_type"] != qtype:
            continue
        if request.get("include_unusable_text") is not True and not q["quality"].get("text_usable", True):
            continue
        if request.get("exclude_quality_flags") and (q["quality"]["marks_mismatch"] or q["quality"]["crop_flags"]):
            continue
        out.append(q)
    return out


def _rate(rows, pred):
    n = len(rows)
    return {"k": sum(1 for r in rows if pred(r)), "n": n, "rate": round(sum(1 for r in rows if pred(r)) / n, 4) if n else None}


def get_question_family_features(request):
    rows = _filter_questions(request)
    if not rows:
        return {}, [{"field": "family", "reason": "no authorised Dev questions match the filters"}], []
    from collections import Counter
    marks = Counter(q["marks"] for q in rows)
    tasks = Counter(t for q in rows for t in q["tasks"])
    objs = Counter(o for q in rows for o in q["math_objects"])
    combos = Counter(tuple(sorted(q["math_objects"])) for q in rows if len(q["math_objects"]) >= 2)
    nparts = Counter(len(q["parts"]) for q in rows)
    out = {
        "questions": len(rows), "papers": len({q["paper"] for q in rows}),
        "marks_distribution": {str(k): v for k, v in sorted(marks.items(), key=lambda x: str(x[0]))},
        "parts_distribution": {str(k): v for k, v in sorted(nparts.items())},
        "task_counts": dict(tasks.most_common()), "object_counts": dict(objs.most_common()),
        "object_combinations": [{"objects": list(k), "questions": v} for k, v in combos.most_common(15)],
        "cognitive_rates": {f: _rate(rows, lambda q, f=f: bool(q["cognitive"].get(f))) for f in
                            ("direct_recall", "procedural", "multi_step", "representation_transfer", "parameter_analysis",
                             "modelling", "reasoning", "hidden_condition", "interpretation", "inverse_reasoning")},
        "figure_rate": _rate(rows, lambda q: q["visual"]["figure_count"] > 0),
        "explicit_dependency_rate": _rate([q for q in rows if q.get("dependency")],
                                          lambda q: any(e[2] not in ("context", "sub_context") for e in q["dependency"]["edges"])),
        "example_item_ids": [q["id"] for q in rows[: int(request.get("limit", 20))]],
        "method": "titan-rules-v1 features over parser output; counts per question, papers are clusters",
    }
    return out, [], [{"questions": "papers.json/questions.json manifest", "bank": _load("questions.json")["manifest"]["bank"]}]


def get_cognitive_structure(request):
    ids = request.get("item_ids") or ([request["item_id"]] if request.get("item_id") else None)
    if ids:
        idx = {q["id"]: q for q in _questions()}
        rows = [idx[i] for i in ids if i in idx]
        miss = [{"item_id": i, "reason": "unknown id"} for i in ids if i not in idx]
    else:
        rows = _filter_questions(request)[: int(request.get("limit", 50))]
        miss = []
    keep = ("id", "paper", "question_number", "section", "question_type", "marks", "area_of_study", "math_objects",
            "tasks", "cues", "cognitive", "parts", "dependency", "curriculum_candidates", "quality")
    return {"items": [{k: q.get(k) for k in keep} for q in rows]}, miss, []


# ---------------------------------------------------------------- visual / difficulty / misconceptions / marking
def get_visual_design_priors(request):
    v = _load("visual_priors.json")
    subj = _req(request, "subject", "MM", SUBJECTS)
    exam = request.get("exam")
    stratum = _req(request, "source_stratum", "vcaa_official", STRATA | {"all"})
    aos = request.get("area_of_study")
    rows = [r for r in v["priors"] if r["subject"] == subj and (not exam or r["exam"] == exam)
            and (stratum == "all" or r["source_stratum"] == stratum) and (not aos or r["area_of_study"] == aos)]
    return {"priors": rows, "notes": v["notes"]}, [], []


def get_difficulty_evidence(request):
    d = _load("difficulty_evidence.json")
    subj = request.get("subject", "MM")
    exam = request.get("exam")
    item = request.get("item_id")
    aos = request.get("area_of_study")
    match = _req(request, "match", None, ["exact", "medium", "none"])
    rows = [it for it in d["items"] if it["subject"] == subj and (not exam or it["exam"] == exam)
            and (not item or (it["item_id"] or "").startswith(item))
            and (not match or it.get("match") == match)
            and (not aos or (it.get("features") or {}).get("area_of_study") == aos)]
    missing = [{"field": "observed_discrimination", "reason": "requires student-level responses; not published"},
               {"field": "sample_size", "reason": "not published in VCAA examination reports"}]
    used = [s for s in d["sources"] if s.get("status") == "used" and s["subject"] == subj]
    nht = [s["report"] for s in used if s["sitting"] == "nht" and not s.get("items_parsed")]
    if nht:
        missing.append({"field": "nht_sittings", "reason": "NHT reports publish no score statistics", "reports": nht})
    counts = {k: sum(1 for it in rows if it.get("match") == k) for k in ("exact", "medium", "none")}
    return {"items": rows[: int(request.get("limit", 500))], "total_items": len(rows), "match_counts": counts,
            "aggregates": d.get("aggregates"),
            "evidence_types": {"vcaa_examination_report": "population marginal statistics (real student performance)"},
            "not_included": ["model-predicted difficulty (NEXUS)", "target difficulty (ATHENA)", "teacher ratings"],
            "notes": d["notes"]}, missing, [{"report": s["report"], "sha256": s["sha256"], "url": s["url"]} for s in used]


def get_misconception_patterns(request):
    m = _load("misconception_patterns.json")
    subj = request.get("subject", "MM")
    mech = request.get("mechanism")
    objs = set(request.get("math_objects") or [])
    aos = request.get("area_of_study")
    rows = [p for p in m["patterns"] if p["subject"] == subj and (not mech or p["mechanism"] == mech)
            and (not objs or objs & {o for o, _ in p["top_objects"]}) and (not aos or aos in p["areas_of_study"])]
    attraction = {a: x for a, x in m["mc_distractor_attraction"].items() if a.startswith(f"VCE.{subj}.")}
    return {"patterns": rows, "mc_distractor_attraction": attraction, "validation": m["validation"],
            "notes": m["notes"]}, ([] if rows else [{"field": "patterns", "reason": "no report evidence for these filters"}]), []


def get_marking_patterns(request):
    m = _load("marking_patterns.json")
    if request.get("subject", "MM") != "MM":
        return {}, [{"field": "marking_patterns", "reason": "only Methods VCAA evidence built so far"}], []
    return m, [], []


# ---------------------------------------------------------------- similarity
PRIME = (1 << 61) - 1
PERMS = [((i * 0x9E3779B97F4A7C15 + 0x632BE59BD9B4E019) % PRIME | 1,
          (i * 0xC2B2AE3D27D4EB4F + 0x165667B19E3779F9) % PRIME) for i in range(1, 33)]
STOP = set("the and for with that this then find show hence given are its from into where which what when has have been "
           "using use value values answer correct places decimal give your each other than there their these those such "
           "function functions graph shown below above part question marks mark "
           "displaystyle frac left right mathrm text begin end array hline sqrt log cdot times quad infty "
           "mathbb mathbf operatorname int sum lim tfrac dfrac".split())
SIG_VERSION = "titan-sim-v4: 3-word shingles (numbers->0) + content-word set, 32 perms each; word criterion needs >= 8 content words"
MIN_CONTENT_WORDS = 8


def _mins(items):
    if not items:
        return "0" * 256
    hs = [int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big") for s in items]
    return "".join("%08x" % (min((a * h + b) % PRIME for h in hs) & 0xFFFFFFFF) for a, b in PERMS)


def signature(text):
    toks = [re.sub(r"\d+", "0", t) for t in re.findall(r"[a-z0-9]+", (text or "").lower())]
    if len(toks) < 6:
        return None
    sh = {" ".join(toks[i:i + 3]) for i in range(len(toks) - 2)}
    words = {t for t in toks if len(t) >= 3 and t not in STOP and not t.isdigit()}
    return _mins(sh) + _mins(words)


def _est(a, b, off):
    return sum(1 for i in range(32) if a[off + i * 8: off + i * 8 + 8] == b[off + i * 8: off + i * 8 + 8]) / 32


def _content_words(text):
    toks = [re.sub(r"\d+", "0", t) for t in re.findall(r"[a-z0-9]+", (text or "").lower())]
    return {t for t in toks if len(t) >= 3 and t not in STOP and not t.isdigit()}


def check_source_similarity(request):
    text = request.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ServiceError("bad_request", "text (candidate question wording) is required")
    sig = signature(text)
    if sig is None:
        return {}, [{"field": "text", "reason": "too short to fingerprint"}], []
    idx = _load("similarity_index.json")["signatures"]
    scored = []
    for qid, s in idx.items():
        if not s:
            continue
        j3 = _est(sig, s, 0)
        j1 = _est(sig, s, 256)
        if j3 or j1 >= 0.3:
            scored.append((max(j3, 0.8 * j1), j3, j1, qid))
    scored.sort(reverse=True)
    top = scored[: int(request.get("top", 5))]
    s3 = top[0][1] if top else 0.0
    s1 = top[0][2] if top else 0.0
    # A few generic words cannot establish copying: below the threshold only wording (shingles) counts.
    w = s1 if len(_content_words(text)) >= MIN_CONTENT_WORDS else 0.0
    if s3 >= 0.6 or (w >= 0.8 and s3 >= 0.25):
        verdict = "near_duplicate"
    elif s3 >= float(request.get("threshold", 0.25)) or (w >= 0.7 and s3 >= 0.1):
        verdict = "similar"
    else:
        verdict = "no_close_match"
    return {"verdict": verdict, "best_shingle_jaccard": round(s3, 3), "best_word_jaccard": round(s1, 3),
            "matches": [{"item_id": q, "shingle_jaccard": round(a, 3), "word_jaccard": round(b, 3)} for _, a, b, q in top],
            "method": SIG_VERSION + "; MinHash estimate error about +/-0.09",
            "privacy": "candidate text is fingerprinted in memory and not stored"}, [], []


# ---------------------------------------------------------------- provenance
# ---------------------------------------------------------------- structure retrieval
def _structure(q):
    """Text-free structural description of a real item (what a writer can reuse without copying)."""
    deps = sorted({e[2] for e in (q.get("dependency") or {}).get("edges", []) if e[2] not in ("context", "sub_context")})
    labels = [p["label"] for p in q["parts"]]
    leaves = [p for p in q["parts"] if not any(o != p["label"] and o.startswith(p["label"] + ".") for o in labels)]
    flags = sorted(k for k, v in q["cognitive"].items() if v is True)
    core = {
        "question_type": q["question_type"], "marks": q["marks"],
        "math_objects": sorted(q["math_objects"]),
        "part_sequence": [{"marks": p.get("marks"), "tasks": p.get("tasks", []), "objects": p.get("math_objects", [])} for p in leaves],
        "dependency_types": deps, "cues": sorted(q["cues"]), "figure": q["visual"]["figure_count"] > 0,
        "cognitive_features": flags,
    }
    key = json.dumps([core["question_type"], core["math_objects"], [x["tasks"] for x in core["part_sequence"]],
                      core["dependency_types"], "context" in core["cues"], core["figure"]], sort_keys=True)
    core["structure_id"] = "ts:" + hashlib.sha256(key.encode()).hexdigest()[:12]
    core["combination_id"] = "tc:" + hashlib.sha256(json.dumps([core["math_objects"], "context" in core["cues"],
                                                                core["figure"], q["question_type"] == "multiple choice"]).encode()).hexdigest()[:12]
    return core


def _jac(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def suggest_question_structures(request):
    """Diverse, real (attested) structures for a family, excluding combinations a writer already used."""
    n = int(request.get("n", 8))
    if not 1 <= n <= 50:
        raise ServiceError("bad_request", "n must be 1..50")
    rows = _filter_questions(dict(request, source_stratum=request.get("source_stratum", "all")))
    if request.get("question_type") is None:
        rows = [q for q in rows if q["question_type"] != "multiple choice"] if request.get("constructed_response_only", True) else rows
    rows = [q for q in rows if q["math_objects"] and (q["question_type"] == "multiple choice" or q["parts"])]
    used = set(request.get("exclude_combination_ids") or []) | set(request.get("exclude_structure_ids") or [])
    used_objs = [set(x) for x in (request.get("exclude_object_sets") or [])]
    papers = _papers()
    groups = {}
    for q in rows:
        st = _structure(q)
        g = groups.setdefault(st["combination_id"], {"combination_id": st["combination_id"], "math_objects": st["math_objects"],
                                                     "context": "context" in st["cues"], "figure": st["figure"],
                                                     "attested": collections.Counter(), "years": set(), "structures": {},
                                                     "areas": collections.Counter()})
        p = papers[q["paper"]]
        g["attested"][p["stratum"]] += 1
        if p.get("year"):
            g["years"].add(p["year"])
        g["areas"][q.get("area_of_study") or "unmapped"] += 1
        sv = g["structures"].setdefault(st["structure_id"], dict(st, examples=[]))
        if len(sv["examples"]) < 3:
            sv["examples"].append(q["id"])
    cand = []
    for g in groups.values():
        if g["combination_id"] in used or any(set(g["math_objects"]) == u for u in used_objs):
            continue
        strs = [v for k, v in g["structures"].items() if k not in used]
        if not strs:
            continue
        vcaa = g["attested"].get("vcaa_official", 0)
        cand.append((vcaa, sum(g["attested"].values()), g, strs))
    # Maximal marginal relevance: attestation (VCAA first) traded against object overlap with picks and exclusions.
    picks = []
    pool = sorted(cand, key=lambda c: (-c[0], -c[1], c[2]["combination_id"]))
    lam = float(request.get("diversity", 0.6))
    maxv = max([c[0] + 0.25 * c[1] for c in pool] or [1]) or 1
    while pool and len(picks) < n:
        best, bi = None, None
        for i, c in enumerate(pool):
            rel = (c[0] + 0.25 * c[1]) / maxv
            sim = max([_jac(c[2]["math_objects"], p[2]["math_objects"]) for p in picks] +
                      [_jac(c[2]["math_objects"], u) for u in used_objs] + [0])
            score = (1 - lam) * rel - lam * sim
            if best is None or score > best:
                best, bi = score, i
        picks.append(pool.pop(bi))
    out = []
    for vcaa, tot, g, strs in picks:
        strs.sort(key=lambda v: -len(v["examples"]))
        out.append({"combination_id": g["combination_id"], "math_objects": g["math_objects"], "context": g["context"],
                    "figure": g["figure"], "attested_items": dict(g["attested"]), "vcaa_attested": vcaa > 0,
                    "years": sorted(g["years"]), "areas_of_study": dict(g["areas"]),
                    "structures": [{k: v for k, v in x.items() if k != "combination_id"} for x in strs[:3]],
                    "max_object_overlap_with_exclusions": round(max([_jac(g["math_objects"], u) for u in used_objs] + [0]), 3)})
    missing = [{"field": "labels", "reason": "objects, tasks, dependencies and cues are titan-rules heuristics; see validation"}]
    if not out:
        missing.append({"field": "suggestions", "reason": "no attested structure left after filters and exclusions"})
    return {"suggestions": out, "candidate_combinations": len(cand), "items_considered": len(rows),
            "how_to_use": ["structures describe how real items combine objects, tasks, parts and dependencies; they carry no wording",
                           "pass back combination_id / structure_id of what you used in exclude_* to get different structures next time",
                           "vcaa_attested=false means the combination is seen only in commercial or school papers"],
            "method": "group by object set x context x figure; rank by attestation (VCAA weighted) with maximal marginal relevance on object overlap"}, missing, []


def get_provenance(request):
    m = _manifest()
    ident = request.get("id")
    out = {"data_version": m["data_version"], "built": m.get("built"), "inputs": m["inputs"], "files": m["files"],
           "generator": m.get("generator")}
    if ident:
        if ident.startswith("tq:"):
            q = next((q for q in _questions() if q["id"] == ":".join(ident.split(":")[:4])), None)
            out["item"] = None if not q else {"id": q["id"], "paper": q["paper"], "paper_meta": _papers().get(q["paper"]),
                                              "quality": q["quality"], "parse_bank": _load("questions.json")["manifest"]["bank"]}
        elif ident.startswith("VCE."):
            n = _load("curriculum_graph.json")["nodes"].get(ident)
            out["node"] = None if not n else {"id": ident, "source": n["source"], "evidence": n["evidence"]}
        elif ident.startswith("bp:"):
            out["blueprint"] = next((b for b in _load("blueprint_priors.json")["blueprints"] if b["id"] == ident), None)
    return out, [], []


CAPABILITIES = {
    "get_curriculum_graph": get_curriculum_graph,
    "get_curriculum_constraints": get_curriculum_constraints,
    "get_exam_blueprint_priors": get_exam_blueprint_priors,
    "get_question_family_features": get_question_family_features,
    "get_cognitive_structure": get_cognitive_structure,
    "get_visual_design_priors": get_visual_design_priors,
    "get_difficulty_evidence": get_difficulty_evidence,
    "get_misconception_patterns": get_misconception_patterns,
    "get_marking_patterns": get_marking_patterns,
    "suggest_question_structures": suggest_question_structures,
    "check_source_similarity": check_source_similarity,
    "get_provenance": get_provenance,
}


def _redact(request):
    """Never echo candidate wording (top level or inside candidate/paper items)."""
    def red(v):
        if isinstance(v, dict):
            return {k: (f"<{len(x)} chars, not echoed>" if k in ("text", "student_text", "stem") and isinstance(x, str) else red(x))
                    for k, x in v.items()}
        if isinstance(v, list):
            return [red(x) for x in v]
        return v
    return red(request)


def _log_call(env):
    """Opt-in cross-engine call record: set TITAN_KI_CALL_LOG to a JSONL path. Off by default; no request text."""
    path = os.environ.get("TITAN_KI_CALL_LOG")
    if not path:
        return
    import datetime
    rec = {"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "caller": os.environ.get("TITAN_KI_CALLER", "unknown"), "capability": env["capability"],
           "contract_version": env.get("contract_version"), "data_version": env["data_version"], "status": env["status"],
           "request_sha256": hashlib.sha256(json.dumps(env["request"], sort_keys=True).encode()).hexdigest()[:16],
           "result_sha256": hashlib.sha256(json.dumps(env["result"], sort_keys=True, default=str).encode()).hexdigest()[:16],
           "missing": len(env["missing"])}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def call(capability, request=None):
    from titan_ki import tei
    request = dict(request or {})
    if capability == "capabilities":
        return {"service": SERVICE, "api_version": API_VERSION, "contract_version": tei.CONTRACT,
                "capabilities": sorted(set(CAPABILITIES) | set(tei.CAPABILITIES) | {"classify_item"}),
                "contract_capabilities": sorted(tei.CAPABILITIES),
                "schema": "titan_ki/schemas/titan-ki.v1.schema.json",
                "contract_schema": "titan_ki/schemas/titan-exam-intelligence.v1.schema.json"}
    if capability == "classify_item":
        from titan_ki import item
        result, missing, sources, meta = item.classify_item(request)
    elif capability in tei.CAPABILITIES:
        result, missing, sources, meta = tei.CAPABILITIES[capability](request)
    else:
        fn = CAPABILITIES.get(capability)
        if not fn:
            raise ServiceError("unknown_capability", capability)
        result, missing, sources = fn(request)
        meta = tei.contract_block({}, [], ["v1.0 capability: labels carry the measured quality listed in get_provenance"])
        meta["contract_version"] = "titan-ki/1.0 (served alongside " + tei.CONTRACT + ")"
    env = _envelope(capability, _redact(request), result, missing, sources)
    env.update(meta)
    _log_call(env)
    return env


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(json.dumps(call("capabilities"), indent=1))
        return 0
    try:
        raw = sys.stdin.read() if argv[0] != "capabilities" else ""
        req = json.loads(raw) if raw.strip() else {}
        out = call(argv[0], req)
        code = 0
    except ServiceError as e:
        out, code = {"service": SERVICE, "api_version": API_VERSION, "status": "error", "error": {"code": e.code, "message": str(e)}}, 2
    except json.JSONDecodeError as e:
        out, code = {"service": SERVICE, "api_version": API_VERSION, "status": "error", "error": {"code": "bad_json", "message": str(e)}}, 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, sort_keys=True))
    return code


if __name__ == "__main__":
    # Run as a script (the pinned client does this): delegate to the package module so that
    # titan_ki.tei and titan_ki.service share one module instance and one ServiceError class.
    sys.path.insert(0, str(HERE.parent))
    from titan_ki import service as _pkg
    sys.exit(_pkg.main())

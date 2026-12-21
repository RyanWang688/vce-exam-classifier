"""Evaluate an ATHENA Methods batch against TITAN knowledge (student papers only).

Reads only <batch>/<seed>/exam1-student.typ and exam2-student.typ (student-visible wording).
Never reads teacher, response, reference or edition files (they carry keys and solutions).

Per paper it rebuilds TITAN's question record (objects, tasks, cues, cognitive features,
dependency graph) with the same rule code used for the Dev corpus, assigns areas of study with
TITAN's own topic rules (index.html ruleTopic, the classifier Olympus already pins), and reports:
  1. blueprint conformance against the VCAA sd2023 reference (same rules applied to the reference),
  2. historical similarity to authorised Dev items (check_source_similarity),
  3. internal repetition: within a paper, across the batch, and template reuse across seeds.
Output is metrics only (no item text).

usage: python -I -B titan_ki/validate/athena_eval.py --batch <dir with seed folders> --out <json>
"""

import argparse
import collections
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "titan_ki" / "build"))
import vocab  # noqa: E402
from corpus import TOPIC_AOS, cognitive, dependency_graph  # noqa: E402
from knowledge import paper_metrics  # noqa: E402

from titan_ki.service import _est, call, signature  # noqa: E402

TYPST = [(r"\bintegral\b", r"\\int "), (r"\bdif\s*", "d"), (r"\bsqrt\(", r"\\sqrt("), (r"\bPr\b", "Pr"),
         (r"\binfinity\b", r"\\infty"), (r"\bdot\b", r"\\cdot")]


def _args(s, i):
    """Read consecutive [..] groups starting at s[i] (bracket aware)."""
    out = []
    while i < len(s) and s[i] in "[,":
        if s[i] == ",":
            i += 1
            continue
        depth, j = 0, i
        while j < len(s):
            if s[j] == "[":
                depth += 1
            elif s[j] == "]":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        out.append(s[i + 1:j])
        i = j + 1
    return out, i


def plain(t):
    t = re.sub(r"#(?:v|h)\([^)]*\)", " ", t)
    t = re.sub(r"#(?:text|align|block|grid|place|label|line|circle|polygon|table)\([^\n]*", " ", t)
    t = re.sub(r"[\])\[,]*\][\])\[, ]{2,}", " ", t)
    t = t.replace("*", "")
    for a, b in TYPST:
        t = re.sub(a, b, t)
    return re.sub(r"\s+", " ", t).strip()


def parse_paper(path, exam):
    src = path.read_text(encoding="utf-8")
    items = []
    # Section A multiple choice blocks.
    for m in re.finditer(r"#block\(breakable:false\)\[\*Question (\d+)\*\s*(.*?)#grid\(", src, re.S):
        items.append({"question_number": int(m.group(1)), "question_type": "multiple choice", "marks": 1,
                      "stem": plain(m.group(2)), "parts": [], "figure": False})
    heads = [(m.start(), m.end(), m.group(1), m.group(2)) for m in
             re.finditer(r"#heading\[Question (\d+)(?: continued)?\]\[(\d+ marks?)?\]", src)]
    cur = None
    for k, (st, en, num, mk) in enumerate(heads):
        seg_end = heads[k + 1][0] if k + 1 < len(heads) else len(src)
        seg = src[en:seg_end]
        if mk:
            cur = {"question_number": int(num), "question_type": "extended response" if exam == "2" else "short answer",
                   "marks": int(mk.split()[0]), "stem": "", "parts": [], "figure": False}
            items.append(cur)
        seg = seg.split("#heading[Section")[0]
        cur["figure"] = cur["figure"] or bool(re.search(r"polygon\(|circle\(|#image\(|#align\(center,block\(width", seg))
        pos = 0
        stem_bits = []
        for pm in re.finditer(r"#part\(", seg):
            stem_bits.append(seg[pos:pm.start()])
            a, end = _args(seg, pm.end())
            pos = seg.find("\n", end) if seg.find("\n", end) > 0 else len(seg)
            if len(a) >= 3:
                cur["parts"].append({"label": a[0].strip(" .").lower(), "text": plain(a[1]),
                                     "marks": int(re.match(r"\d+", a[2].strip()).group(0))})
        stem_bits.append(seg[pos:])
        text = plain(" ".join(b for b in stem_bits if not b.strip().startswith("#pagebreak")))
        if text and text not in cur["stem"]:
            cur["stem"] = (cur["stem"] + " " + text).strip()
    return items


def topic_rules():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    return html[html.index("const TOPIC_RULES ="): html.index("function ruleText(text)")]


def classify(texts, rules):
    js = rules + """
const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
const tidy=t=>('\\n'+t.toLowerCase()).replace(/\\n\\s*a\\s*[.,]\\s[\\s\\S]*$/,'').replace(/\\s+/g,' ').trim();
console.log(JSON.stringify(rows.map(t=>ruleTopic('Mathematical Methods','',tidy(t)))));"""
    out = subprocess.run(["node", "-e", js], input=json.dumps(texts).encode(), capture_output=True, timeout=120)
    if out.returncode:
        raise SystemExit(out.stderr.decode()[:500])
    return json.loads(out.stdout)


def aos(topic):
    for key, n in TOPIC_AOS["MM"]:
        if topic and key.lower() in topic.lower():
            return f"VCE.MM.U34.AOS{n}"
    return None


MANUAL = None


def manual_aos(it, exam, label=None):
    if not MANUAL:
        return None
    if it["question_type"] == "multiple choice":
        for rx, area, _ in MANUAL["mc_family_patterns"]:
            if re.search(rx, it["stem"], re.I):
                return area
        return None
    return MANUAL["cr_parts"].get(f"{exam}:{it['question_number']}", {}).get(label)


def record(it, topics, exam=None):
    stem, parts = it["stem"], it["parts"]
    objs, tasks, cues, cog = cognitive(stem, parts, it["question_type"], it["marks"])
    dep = dependency_graph(stem, parts) if parts else None
    q = {"question_number": it["question_number"], "question_type": it["question_type"], "marks": it["marks"],
         "math_objects": objs, "tasks": tasks, "cues": cues, "cognitive": cog, "dependency": dep,
         "visual": {"figure_count": int(it["figure"])},
         "area_of_study": manual_aos(it, exam) or aos(topics[0]),
         "parts": [{"label": p["label"], "marks": p["marks"],
                    "area_of_study": manual_aos(it, exam, p["label"]) or aos(t) or aos(topics[0]),
                    "objects": vocab.objects(stem + " " + p["text"])} for p, t in zip(parts, topics[1:])]}
    return q


def texts_of(it):
    return [it["stem"] + " " + " ".join(p["text"] for p in it["parts"])] + [it["stem"] + " " + p["text"] for p in it["parts"]]


def rng(v):
    v = [x for x in v if x is not None]
    if not v:
        return None
    return {"n": len(v), "mean": round(statistics.mean(v), 4), "min": round(min(v), 4), "max": round(max(v), 4)}


def reference(rules):
    """VCAA sd2023 Methods papers, areas re-assigned with the same topic rules (apples to apples)."""
    sys.path.insert(0, str(ROOT / "titan_ki"))
    data = ROOT / "titan_ki" / "data"
    papers = [p for p in json.load(open(data / "papers.json", encoding="utf8"))["papers"]
              if p["subject"] == "MM" and p["stratum"] == "vcaa_official" and p["curriculum_era"] == "sd2023"
              and p.get("total_marks_parsed") in (40, 80)]
    return papers


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--manual-aos", help="position-level area labels (overrides rule labels where given)")
    ap.add_argument("--bank", help="Dev parse bank, to re-label the VCAA reference with the same topic rules")
    a = ap.parse_args()
    rules = topic_rules()
    global MANUAL
    if a.manual_aos:
        MANUAL = json.loads(Path(a.manual_aos).read_text(encoding="utf-8"))
    batch = Path(a.batch)
    seeds = sorted(d.name for d in batch.iterdir() if d.is_dir() and (d / "exam1-student.typ").exists())
    papers = {}
    for s in seeds:
        for e in ("1", "2"):
            items = parse_paper(batch / s / f"exam{e}-student.typ", e)
            flat = [t for it in items for t in texts_of(it)]
            tops = classify(flat, rules)
            k, recs = 0, []
            for it in items:
                n = 1 + len(it["parts"])
                recs.append(record(it, tops[k:k + n], e))
                k += n
            papers[(s, e)] = (items, recs)

    out = {"batch": batch.name, "seeds": seeds, "reads": "exam1-student.typ and exam2-student.typ only",
           "area_rules": ("manual position-level labels (" + a.manual_aos.replace("\\", "/").split("/")[-1] + "), rule fallback"
                          if a.manual_aos else "TITAN index.html ruleTopic (Mathematical Methods), mapped to Study Design areas"),
           "feature_rules": vocab.RULES_VERSION + " / titan-dependency-rules-v2 (same code as the Dev corpus)"}

    # ---- 1. blueprint conformance
    ref_env = {e: call("get_exam_blueprint_priors", {"subject": "MM", "exam": e, "source_stratum": "vcaa_official",
                                                     "curriculum_era": "sd2023"})["result"]["blueprints"][0] for e in ("1", "2")}
    ref_relabel = {}
    if a.bank:
        qs = json.load(open(ROOT / "titan_ki/data/questions.json", encoding="utf8"))["questions"]
        refp = {p["sha"]: p for p in reference(rules)}
        agree, tot = 0, 0
        per = collections.defaultdict(list)
        for p in refp.values():
            bank = json.load(open(Path(a.bank) / f"{p['sha'][:12]}.bank.json", encoding="utf8"))["questions"]
            mine = [q for q in qs if q["paper"] == p["sha"]]
            for q in mine:
                bq = [x for x in bank if str(x["question_number"]) == str(q["question_number"])
                      and (x.get("section") or "-").replace(" ", "") == q["id"].split(":")[2]]
                if not bq:
                    continue
                bq = bq[0]
                it = {"stem": bq.get("text") or "", "parts": [{"text": sp.get("text") or ""} for sp in bq.get("sub_parts", [])]}
                tops = classify(texts_of(it), rules)
                q2 = json.loads(json.dumps(q))
                q2["area_of_study"] = aos(tops[0])
                for lp, t in zip(q2["parts"], tops[1:]):
                    lp["area_of_study"] = aos(t) or q2["area_of_study"]
                tot += 1
                agree += q2["area_of_study"] == q["area_of_study"]
                per[p["sha"]].append(q2)
        for e in ("1", "2"):
            ms = [paper_metrics(refp[s], per[s], []) for s in per if refp[s]["exam"] == e]
            ref_relabel[e] = {"papers": len(ms), "aos_mark_share": {f"VCE.MM.U34.AOS{n}": rng([m["aos_mark_share"].get(f"VCE.MM.U34.AOS{n}", 0) for m in ms]) for n in (1, 2, 3, 4)},
                              "unmapped": rng([m["aos_mark_share"].get("unmapped", 0) for m in ms])}
        out["reference_relabel"] = {"question_area_agreement_with_corpus_labels": round(agree / tot, 4) if tot else None,
                                    "questions": tot, "by_exam": ref_relabel}

    if MANUAL:
        agree = tot = 0
        for (s, e), (items, recs) in papers.items():
            flat = [t for it in items for t in texts_of(it)]
            tops = classify(flat, rules)
            k = 0
            for it in items:
                n = 1 + len(it["parts"])
                labs = [manual_aos(it, e)] if not it["parts"] else [manual_aos(it, e, p["label"]) for p in it["parts"]]
                rl = [aos(tops[k])] if not it["parts"] else [aos(t) for t in tops[k + 1:k + n]]
                for x, y in zip(labs, rl):
                    if x:
                        tot += 1
                        agree += x == y
                k += n
        out["rule_vs_manual_area_agreement"] = {"leaf_items": tot, "agree": agree, "rate": round(agree / tot, 4) if tot else None,
                                                "unlabelled_manual": None}
    conf = {}
    for (s, e), (items, recs) in papers.items():
        m = paper_metrics({}, recs, [])
        ref = ref_env[e]["metrics"]
        rows = {}
        for k in ("total_marks", "questions", "mc_questions", "cr_questions", "cr_leaf_parts", "mark_share_with_figure",
                  "mark_share_context", "mark_share_multi_step", "mark_share_parameter", "mark_share_reasoning",
                  "cr_mean_longest_dependency_chain"):
            r = ref.get(k)
            v = m.get(k)
            rows[k] = {"value": None if v is None else round(v, 4),
                       "vcaa_range": None if not r or not r.get("n") else [r["min"], r["max"]],
                       "inside": None if not r or not r.get("n") or v is None else r["min"] - 1e-9 <= v <= r["max"] + 1e-9}
        rr = ({k: v for k, v in ref["aos_mark_share"].items()} if MANUAL
              else ref_relabel.get(e, {}).get("aos_mark_share") or {k: v for k, v in ref["aos_mark_share"].items()})
        for n in (1, 2, 3, 4):
            key = f"VCE.MM.U34.AOS{n}"
            r = rr.get(key)
            v = m["aos_mark_share"].get(key, 0.0)
            rows[f"aos_share[{key}]"] = {"value": round(v, 4), "vcaa_range": None if not r else [r["min"], r["max"]],
                                         "inside": None if not r else r["min"] - 1e-9 <= v <= r["max"] + 1e-9}
        rows["aos_share[unmapped]"] = {"value": round(m["aos_mark_share"].get("unmapped", 0.0), 4)}
        conf[f"{s}/E{e}"] = {"outside": [k for k, x in rows.items() if x.get("inside") is False], "metrics": rows}
    out["blueprint_conformance"] = {"reference": {e: ref_env[e]["id"] for e in ref_env},
                                    "reference_area_labels": "corpus labels (TITAN classifier on LaTeX text)" if MANUAL or not ref_relabel
                                    else "re-labelled with the same rules",
                                    "papers": conf,
                                    "outside_count_by_metric": collections.Counter(k for c in conf.values() for k in c["outside"])}

    # ---- 2. historical similarity
    hist = collections.Counter()
    worst = []
    for (s, e), (items, _) in papers.items():
        for it in items:
            t = texts_of(it)[0]
            env = call("check_source_similarity", {"text": t, "top": 1})
            v = env["result"].get("verdict", "too_short")
            hist[v] += 1
            if v != "no_close_match":
                worst.append({"paper": f"{s}/E{e}", "question": it["question_number"], "verdict": v,
                              "shingle": env["result"].get("best_shingle_jaccard"), "word": env["result"].get("best_word_jaccard"),
                              "dev_item": (env["result"].get("matches") or [{}])[0].get("item_id")})
    out["historical_similarity"] = {"items": sum(hist.values()), "verdicts": dict(hist),
                                    "flagged": sorted(worst, key=lambda x: -(x["shingle"] or 0))[:25],
                                    "note": "Typst wording vs LaTeX-parsed Dev text: notation differences lower scores; verdicts are a screen, not a clearance"}

    # ---- 3. internal repetition
    sigs = {}
    templ = collections.defaultdict(set)
    for (s, e), (items, _) in papers.items():
        for it in items:
            t = texts_of(it)[0]
            sigs[(s, e, ("A" if it["question_type"] == "multiple choice" else "B") + str(it["question_number"]))] = signature(t)
            templ[re.sub(r"\d+", "0", re.sub(r"\s+", " ", t.lower()))].add(s)
    keys = list(sigs)
    within, across = [], []
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a1, b1 = sigs[keys[i]], sigs[keys[j]]
            if not a1 or not b1:
                continue
            s3 = _est(a1, b1, 0)
            (within if keys[i][:2] == keys[j][:2] else across).append(s3)
    n_items = len(keys)
    by_seeds = collections.Counter(len(v) for v in templ.values())
    same_pos = []
    for e in ("1", "2"):
        nums = sorted({k[2] for k in keys if k[1] == e})
        for q in nums:
            vals = [_est(sigs[(seeds[x], e, q)], sigs[(seeds[y], e, q)], 0) for x in range(len(seeds)) for y in range(x + 1, len(seeds))
                    if sigs.get((seeds[x], e, q)) and sigs.get((seeds[y], e, q))]
            if vals:
                same_pos.append({"exam": e, "question": q, "mean_shingle_jaccard_across_seeds": round(statistics.mean(vals), 3)})
    out["internal_repetition"] = {
        "items": n_items,
        "within_paper_pairs_near_duplicate(>=0.6)": sum(x >= 0.6 for x in within), "within_paper_pairs": len(within),
        "cross_paper_pairs_near_duplicate(>=0.6)": sum(x >= 0.6 for x in across), "cross_paper_pairs": len(across),
        "number_normalised_templates": len(templ),
        "templates_by_number_of_seeds_using_them": dict(sorted(by_seeds.items())),
        "share_of_items_whose_template_recurs_in_all_seeds": round(sum(len(v) for v in templ.values() if len(v) == len(seeds)) / n_items, 4),
        "same_position_similarity": same_pos,
    }
    # structure-level repetition: object set x task set x marks per question position
    struct = collections.defaultdict(set)
    for (s, e), (_, recs) in papers.items():
        for q in recs:
            struct[(e, q["question_number"])].add((tuple(q["math_objects"]), tuple(q["tasks"]), q["marks"],
                                                    tuple(p["marks"] for p in q["parts"])))
    out["internal_repetition"]["distinct_structures_per_position"] = {
        f"E{e}Q{n}": len(v) for (e, n), v in sorted(struct.items())}
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False, default=dict) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("historical_similarity",)}, default=dict)[:600])
    print(json.dumps(out["blueprint_conformance"]["outside_count_by_metric"]))
    ir = out["internal_repetition"]
    print({k: v for k, v in ir.items() if k not in ("same_position_similarity", "distinct_structures_per_position")})


if __name__ == "__main__":
    main()

"""A/B/C: does TITAN input change what ATHENA's pinned Methods author produces?

Runs ATHENA's own Section A builder (pie/olympus/choices.py:build, extracted read-only from a pinned
Olympus commit with `git archive`) with three knowledge inputs, same ten seeds as batch methods-01:
  A  no TITAN knowledge (uniform topic weights; the builder refuses empty weights)
  A0 the TITAN v0 topic counts Olympus actually used (edition.json knowledge.topics; no keys read)
  B  titan-ki v1 VCAA sd2023 Exam 2 area-of-study mark shares
  C  B with one controlled change: Calculus weight halved
Measures per arm: family multiset, area-of-study mark share of Section A, mean position of each area,
distance to the VCAA Section A profile. The long-form papers (Exam 1, Exam 2 Section B) take no
TITAN input in the pinned code (pipeline.py passes topics only to choices.build), so they are
identical across arms by construction; that is reported, not simulated.

usage: python -I -B titan_ki/validate/abc_experiment.py --olympus <extracted dir> --edition <edition.json> --out <json>
"""

import argparse
import collections
import json
import random
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from titan_ki.service import call  # noqa: E402

SEEDS = [401, 479, 523, 607, 641, 709, 787, 829, 887, 953]
MANUAL = json.loads((Path(__file__).with_name("athena_methods01_manual_aos.json")).read_text(encoding="utf-8"))


def area(stem):
    for rx, a, _ in MANUAL["mc_family_patterns"]:
        if re.search(rx, stem.replace("\\", ""), re.I):
            return a
    return "unmapped"


def topics_from_shares(sh, scale=1000):
    a4 = sh.get("VCE.MM.U34.AOS4", 0)
    return {"Functions, relations and graphs": round(scale * sh.get("VCE.MM.U34.AOS1", 0)),
            "Algebra, number and structure": round(scale * sh.get("VCE.MM.U34.AOS2", 0)),
            "Calculus": round(scale * sh.get("VCE.MM.U34.AOS3", 0)),
            "Probability": round(scale * a4 * 0.75), "Statistics": round(scale * a4 * 0.25)}


def run_arm(build, topics):
    papers = []
    for s in SEEDS:
        rows = build(random.Random(s), topics)
        papers.append([{"family": r["family"], "area": area(r["stem"]), "position": i + 1} for i, r in enumerate(rows)])
    return papers


def summarise(papers, ref):
    fam = collections.Counter(tuple(sorted(r["family"] for r in p)) for p in papers)
    shares = collections.defaultdict(list)
    pos = collections.defaultdict(list)
    for p in papers:
        c = collections.Counter(r["area"] for r in p)
        for a in ("VCE.MM.U34.AOS1", "VCE.MM.U34.AOS2", "VCE.MM.U34.AOS3", "VCE.MM.U34.AOS4"):
            shares[a].append(c.get(a, 0) / len(p))
        for r in p:
            pos[r["area"]].append(r["position"])
    mean_sh = {a: round(statistics.mean(v), 4) for a, v in shares.items()}
    l1 = round(sum(abs(mean_sh[a] - ref.get(a, 0)) for a in mean_sh), 4)
    return {"distinct_family_sets": len(fam), "items_per_paper": len(papers[0]),
            "area_share_mean": mean_sh, "l1_to_vcaa_section_a": l1,
            "mean_position_by_area": {a: round(statistics.mean(v), 2) for a, v in sorted(pos.items())}}


def vcaa_section_a():
    q = json.load(open(ROOT / "titan_ki/data/questions.json", encoding="utf8"))["questions"]
    p = {x["sha"]: x for x in json.load(open(ROOT / "titan_ki/data/papers.json", encoding="utf8"))["papers"]}
    rows = [x for x in q if p[x["paper"]]["subject"] == "MM" and p[x["paper"]]["exam"] == "2"
            and p[x["paper"]]["stratum"] == "vcaa_official" and p[x["paper"]]["curriculum_era"] == "sd2023"
            and x["question_type"] == "multiple choice"]
    c = collections.Counter(x.get("area_of_study") or "unmapped" for x in rows)
    return {a: round(n / len(rows), 4) for a, n in c.items()}, len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--olympus", required=True)
    ap.add_argument("--edition", required=True)
    ap.add_argument("--extra-path", action="append", help="read-only runtime folders the pinned ATHENA code needs (typst)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    base = Path(a.olympus)
    sys.path[:0] = [str(base / "pie/olympus"), str(base / "pie/src")] + list(a.extra_path or [])
    from choices import build  # ATHENA code, pinned

    knowledge = json.loads(Path(a.edition).read_text(encoding="utf-8"))["knowledge"]
    bp = call("get_exam_blueprint_priors", {"subject": "MM", "exam": "2", "source_stratum": "vcaa_official",
                                            "curriculum_era": "sd2023"})
    shares = {k: v["mean"] for k, v in bp["result"]["blueprints"][0]["metrics"]["aos_mark_share"].items()}
    arms = {
        "A_no_titan": {k: 1 for k in ["Functions", "Algebra", "Calculus", "Probability", "Statistics"]},
        "A0_titan_v0_counts": knowledge["topics"],
        "B_titan_ki_v1_blueprint": topics_from_shares(shares),
    }
    c = dict(shares)
    c["VCE.MM.U34.AOS3"] = c["VCE.MM.U34.AOS3"] / 2
    arms["C_calculus_halved"] = topics_from_shares(c)
    ref, n_ref = vcaa_section_a()
    out = {"athena_code": str(base.name), "seeds": SEEDS, "titan_data_version": bp["data_version"],
           "vcaa_section_a_area_share": ref, "vcaa_section_a_items": n_ref, "inputs": arms, "arms": {}}
    fams = {}
    for name, topics in arms.items():
        papers = run_arm(build, topics)
        fams[name] = papers
        out["arms"][name] = summarise(papers, ref)
    same = {name: all(sorted(r["family"] for r in p) == sorted(r["family"] for r in q)
                      for p, q in zip(fams[name], fams["A_no_titan"])) for name in fams}
    out["family_set_identical_to_A"] = same
    out["finding"] = ("Section A always contains each of the 20 families exactly once; TITAN weights only reorder items "
                      "(choices.build sorts the schedule by weight). Area shares cannot move with TITAN input in the pinned code."
                      if all(same.values()) else "family sets differ across arms")
    out["long_form"] = "Exam 1 and Exam 2 Section B take no TITAN input in pipeline.py/press.py at the pinned commit"
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: out["arms"][k] for k in out["arms"]}, indent=1))
    print(out["finding"])


if __name__ == "__main__":
    main()

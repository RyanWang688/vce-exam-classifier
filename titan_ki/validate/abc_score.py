"""Joint A/B/C experiment, TITAN side: what each arm may consume, and how TITAN scores the exams.

Arms (generation is Codex's unified system; same budget, seeds and teacher-review conditions):
  A  curriculum + fixed exam specification only           get_curriculum, get_exam_spec
  B  A + TITAN historical structure and cognitive priors  + get_exam_blueprint, get_question_design_priors
  C  B + real facility + Gemini difficulty prediction     + get_difficulty_evidence (Gemini predicts from it)

Input: one JSON file per arm, {"arm": "A", "exams": [{"seed": 401, "paper": <paper>, "items": [<candidate>...]}]}
where <paper> follows $defs.paper of titan-exam-intelligence.v1.schema.json (structure only) and each item
may add "predicted_facility" (Gemini) and, for MC, "distractor_mechanisms" (list of mechanism ids).

Metrics per exam (TITAN computes; nothing reads question text):
  coverage        conformance verdict, official violations, area-share L1 to the real-paper mean, areas covered
  diversity       distinct math objects, distinct object combinations, mean pairwise object-set Jaccard (lower = more diverse)
  dependency      CR mean longest chain, edges per CR question
  difficulty      |mean predicted facility - VCAA mean facility for that exam| (needs predicted_facility)
  distractors     share of MC distractors tagged with a mechanism attested in VCAA reports
  originality     counts of low/medium/high from check_originality_risk
Decision change (the integration test): mean per-slot plan distance (area, object set, marks) between arms at
the same seed, compared with the distance between two seeds within arm A.
TITAN input changes decisions only if B-vs-A change exceeds A-vs-A seed noise.

usage: python -I -B titan_ki/validate/abc_score.py --arm A.json --arm B.json --arm C.json --out result.json
"""

import argparse
import itertools
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from titan_ki import service as S  # noqa: E402
from titan_ki import tei  # noqa: E402

ARM_CAPABILITIES = {
    "A": ["get_curriculum", "get_exam_spec"],
    "B": ["get_curriculum", "get_exam_spec", "get_exam_blueprint", "get_question_design_priors"],
    "C": ["get_curriculum", "get_exam_spec", "get_exam_blueprint", "get_question_design_priors", "get_difficulty_evidence"],
}


def vcaa_mean_facility(exam):
    d = S._load("difficulty_evidence.json")["items"]
    v = [it["observed_facility"] for it in d if it["subject"] == "MM" and it["exam"] == exam
         and it.get("observed_facility") is not None and str(it.get("year")) >= "2023"]
    return statistics.fmean(v) if v else None


def mechanisms():
    return {p["mechanism"] for p in S._load("misconception_patterns.json")["patterns"] if p["subject"] == "MM"} - {"unspecified"}


def plan(item):
    return (item.get("area_of_study"), tuple(sorted(item.get("math_objects") or [])), item.get("marks"))


def score_exam(ex):
    paper = ex["paper"]
    items = paper["items"]
    conf = tei.conformance(paper)
    objs = [frozenset(i.get("math_objects") or []) for i in items if i.get("math_objects")]
    pair = [S._jac(a, b) for a, b in itertools.combinations(objs, 2)]
    cr = [i for i in items if i.get("question_type") != "multiple choice"]
    edges = [len([e for e in i.get("dependency_edges", []) if e[2] not in ("context", "sub_context")]) for i in cr]
    pf = [i["predicted_facility"] for i in items if isinstance(i.get("predicted_facility"), (int, float))]
    ref = vcaa_mean_facility(str(paper["exam"]))
    mc = [i for i in items if i.get("question_type") == "multiple choice"]
    known = mechanisms()
    dist = [m for i in mc for m in (i.get("distractor_mechanisms") or [])]
    risks = {"low": 0, "medium": 0, "high": 0}
    for c in ex.get("items") or items:
        if c.get("math_objects") or c.get("parts"):
            risks[tei.originality(c)["risk"]] += 1
    return {
        "coverage": {"verdict": conf["summary"].get("verdict"), "official_violations": conf["summary"]["official_violations"],
                     "aos_l1": conf["summary"]["aos_l1_to_historical_mean"], "areas_covered": len(conf["metrics"]["areas_covered"])},
        "diversity": {"distinct_objects": len(set().union(*objs)) if objs else 0, "distinct_object_sets": len(set(objs)),
                      "mean_pairwise_object_jaccard": round(statistics.fmean(pair), 4) if pair else None},
        "dependency": {"cr_mean_longest_chain": conf["metrics"]["cr_mean_longest_dependency_chain"],
                       "edges_per_cr_question": round(sum(edges) / len(edges), 3) if edges else None},
        "difficulty": {"predicted_mean": round(statistics.fmean(pf), 4) if pf else None, "vcaa_mean": round(ref, 4) if ref else None,
                       "abs_gap": round(abs(statistics.fmean(pf) - ref), 4) if pf and ref else None},
        "distractors": {"tagged": len(dist), "attested_mechanism_share": round(sum(1 for m in dist if m in known) / len(dist), 4) if dist else None},
        "originality": risks,
    }


def change_rate(a, b):
    """Mean per-slot plan distance at aligned positions: 1 - (0.4 same area + 0.4 object Jaccard + 0.2 same marks)."""
    pa = [plan(i) for i in a["paper"]["items"]]
    pb = [plan(i) for i in b["paper"]["items"]]
    n = max(len(pa), len(pb))
    if not n:
        return None
    sim = sum(0.4 * (x[0] == y[0]) + 0.4 * S._jac(x[1], y[1]) + 0.2 * (x[2] == y[2]) for x, y in zip(pa, pb))
    return round(1 - sim / n, 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", action="append", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    arms = {}
    for f in a.arm:
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        arms[d["arm"]] = d
    out = {"contract": tei.CONTRACT, "data_version": S._manifest()["data_version"], "arm_capabilities": ARM_CAPABILITIES,
           "per_exam": {}, "decision_change": {}}
    for k, d in arms.items():
        out["per_exam"][k] = [dict(seed=ex["seed"], exam=str(ex["paper"]["exam"]), **score_exam(ex)) for ex in d["exams"]]
    if "A" in arms:
        by = {k: {(ex["seed"], str(ex["paper"]["exam"])): ex for ex in d["exams"]} for k, d in arms.items()}
        noise = []
        for e in ("1", "2"):
            ex = [v for (s, x), v in sorted(by["A"].items()) if x == e]
            noise += [change_rate(p, q) for p, q in itertools.combinations(ex, 2)]
        out["decision_change"]["A_vs_A_across_seeds"] = round(statistics.fmean(noise), 4) if noise else None
        for k in arms:
            if k == "A":
                continue
            rates = [change_rate(by["A"][key], by[k][key]) for key in by[k] if key in by["A"]]
            out["decision_change"][f"A_vs_{k}_same_seed"] = round(statistics.fmean(rates), 4) if rates else None
        out["decision_change"]["reading"] = ("TITAN input changes generation decisions only if A_vs_B_same_seed exceeds "
                                             "A_vs_A_across_seeds; equal values mean the arms differ only by noise")
    Path(a.out).write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(out["decision_change"]))


if __name__ == "__main__":
    main()

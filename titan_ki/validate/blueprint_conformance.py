"""Score a paper's structure against TITAN's VCAA reference distributions.

Input: a structure-only description of one paper (no text needed):
  {"subject": "MM", "exam": "2",
   "items": [{"id": "...", "question_type": "multiple choice|short answer|extended response",
              "marks": 1, "area_of_study": "VCE.MM.U34.AOS3", "has_figure": false, "context": false,
              "multi_step": false, "parts": [{"label": "a", "marks": 2, "area_of_study": "..."}],
              "dependency_edges": [["a", "b", "hence"]]}]}
Output: per-metric value, the VCAA reference mean and 95% interval (paper-level
bootstrap), and whether the value is inside the observed VCAA range.
This judges structural conformance only; mathematical quality belongs to NEXUS
and pedagogical design to ATHENA.

usage: python -I -B titan_ki/validate/blueprint_conformance.py paper.json [--stratum vcaa_official --era sd2023]
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from titan_ki.service import call  # noqa: E402


def metrics(paper):
    items = paper["items"]
    total = sum(i.get("marks", 0) for i in items)
    share = lambda f: (sum(i.get("marks", 0) for i in items if f(i)) / total) if total else None
    aos = {}
    for i in items:
        parts = [p for p in i.get("parts", []) if isinstance(p.get("marks"), (int, float))]
        if parts and sum(p["marks"] for p in parts) == i.get("marks"):
            for p in parts:
                k = p.get("area_of_study") or i.get("area_of_study") or "unmapped"
                aos[k] = aos.get(k, 0) + p["marks"]
        else:
            k = i.get("area_of_study") or "unmapped"
            aos[k] = aos.get(k, 0) + i.get("marks", 0)
    cr = [i for i in items if i.get("question_type") != "multiple choice"]
    chains = []
    for i in cr:
        depth = {}
        for a, b, t in i.get("dependency_edges", []):
            if t not in ("context", "sub_context"):
                depth[b] = max(depth.get(b, 0), depth.get(a, 0) + 1)
        chains.append(max(depth.values()) if depth else 0)
    return {
        "total_marks": total,
        "questions": len(items),
        "mc_questions": sum(1 for i in items if i.get("question_type") == "multiple choice"),
        "cr_questions": len(cr),
        "mark_share_with_figure": share(lambda i: i.get("has_figure")),
        "mark_share_context": share(lambda i: i.get("context")),
        "mark_share_multi_step": share(lambda i: i.get("multi_step")),
        "cr_mean_longest_dependency_chain": (sum(chains) / len(chains)) if chains else None,
        "aos_mark_share": {k: v / total for k, v in aos.items()} if total else {},
    }


def compare(paper, stratum="vcaa_official", era="sd2023"):
    env = call("get_exam_blueprint_priors", {"subject": paper["subject"], "exam": paper["exam"],
                                             "source_stratum": stratum, "curriculum_era": era})
    bps = env["result"]["blueprints"]
    if not bps:
        raise SystemExit("no reference blueprint for this subject/exam/stratum/era")
    ref = bps[0]["metrics"]
    m = metrics(paper)
    rows = []

    def check(name, val, r):
        if not r or val is None or r.get("n", 0) == 0:
            rows.append({"metric": name, "value": val, "reference": None, "verdict": "no_reference"})
            return
        inside_range = r["min"] <= val <= r["max"]
        rows.append({"metric": name, "value": round(val, 4), "reference_mean": r["mean"], "reference_ci95_mean": r.get("ci95_mean"),
                     "reference_range": [r["min"], r["max"]], "reference_papers": r["n"],
                     "verdict": "within_observed_range" if inside_range else "outside_observed_range"})

    for k in ("total_marks", "questions", "mc_questions", "cr_questions", "mark_share_with_figure", "mark_share_context",
              "mark_share_multi_step", "cr_mean_longest_dependency_chain"):
        check(k, m[k], ref.get(k))
    for a, r in ref.get("aos_mark_share", {}).items():
        check(f"aos_mark_share[{a}]", m["aos_mark_share"].get(a, 0.0), r)
    l1 = sum(abs(m["aos_mark_share"].get(a, 0.0) - r["mean"]) for a, r in ref.get("aos_mark_share", {}).items())
    return {"reference_blueprint": bps[0]["id"], "data_version": env["data_version"], "rows": rows,
            "aos_l1_distance_to_reference_mean": round(l1, 4),
            "outside_count": sum(1 for r in rows if r["verdict"] == "outside_observed_range"),
            "note": "Structural conformance only. Small reference samples (n papers shown) limit what 'outside' means."}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paper")
    ap.add_argument("--stratum", default="vcaa_official")
    ap.add_argument("--era", default="sd2023")
    a = ap.parse_args()
    paper = json.loads(Path(a.paper).read_text(encoding="utf-8"))
    print(json.dumps(compare(paper, a.stratum, a.era), indent=1))


if __name__ == "__main__":
    main()

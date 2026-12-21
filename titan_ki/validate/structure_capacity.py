"""How many papers can suggest_question_structures serve before attested structures run out?

Simulates ATHENA's intended loop: for each seed and each area of study, ask for the questions that area needs,
passing back every combination already used in earlier seeds. Reports, per seed, how many suggestions were VCAA
attested, how many came only from other strata, and how similar consecutive picks are (object-set Jaccard).

usage: python -I -B titan_ki/validate/structure_capacity.py --out docs/eval/titan_ki/structure_capacity.json
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from titan_ki.service import call  # noqa: E402

# Questions per area for one Methods Exam 2 Section B + Exam 1 (rounded from the VCAA sd2023 blueprint shares).
PLAN = {("2", "VCE.MM.U34.AOS1"): 2, ("2", "VCE.MM.U34.AOS3"): 2, ("2", "VCE.MM.U34.AOS4"): 1,
        ("1", "VCE.MM.U34.AOS1"): 2, ("1", "VCE.MM.U34.AOS2"): 1, ("1", "VCE.MM.U34.AOS3"): 3, ("1", "VCE.MM.U34.AOS4"): 2}


def jacc(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--stratum", default="all")
    a = ap.parse_args()
    used = {k: [] for k in PLAN}
    objs = {}
    rows, data_version = [], None
    for seed in range(1, a.seeds + 1):
        rec = {"seed": seed, "suggested": 0, "short": 0, "vcaa_attested": 0, "max_jaccard_to_earlier": []}
        for (exam, aos), need in PLAN.items():
            env = call("suggest_question_structures", {"subject": "MM", "exam": exam, "area_of_study": aos, "n": need,
                                                       "source_stratum": a.stratum, "exclude_combination_ids": used[(exam, aos)]})
            data_version = env["data_version"]
            sug = env["result"]["suggestions"]
            rec["suggested"] += len(sug)
            rec["short"] += need - len(sug)
            rec["vcaa_attested"] += sum(s["vcaa_attested"] for s in sug)
            for s in sug:
                earlier = [jacc(s["math_objects"], o) for o in objs.get((exam, aos), [])]
                rec["max_jaccard_to_earlier"].append(max(earlier) if earlier else 0.0)
                objs.setdefault((exam, aos), []).append(s["math_objects"])
            used[(exam, aos)] += [s["combination_id"] for s in sug]
        mj = rec.pop("max_jaccard_to_earlier")
        rec["mean_max_jaccard_to_earlier"] = round(sum(mj) / len(mj), 3) if mj else None
        rows.append(rec)
    out = {"data_version": data_version, "plan_questions_per_seed": sum(PLAN.values()), "stratum": a.stratum, "seeds": rows,
           "note": "combination = object set x context x figure; a VCAA-attested combination occurred in at least one VCAA paper. "
                   "Jaccard compares each new combination's objects with every combination already used in the same exam and area."}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()

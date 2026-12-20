"""Calibrate the titan-exam-intelligence/v1 checks on real papers and export the Methods blueprints.

Writes (structure and statistics only, no question text):
  docs/eval/titan_ki/tei_calibration.json      conformance leave-one-out on VCAA papers, verdicts on commercial
                                               trials, originality base rates on held-out VCAA items
  docs/eval/titan_ki/methods_blueprint_E1.json full get_exam_blueprint + get_exam_spec envelopes
  docs/eval/titan_ki/methods_blueprint_E2.json

usage: python -I -B titan_ki/validate/tei_calibration.py --out-dir docs/eval/titan_ki
"""

import argparse
import collections
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from titan_ki import service as S  # noqa: E402
from titan_ki import tei  # noqa: E402

SEED = 20261221


def trial_verdicts():
    byp = collections.defaultdict(list)
    for q in S._questions():
        byp[q["paper"]].append(q)
    out = collections.defaultdict(collections.Counter)
    for p in S._papers().values():
        if p["subject"] != "MM" or p["stratum"] != "commercial_trial" or p["curriculum_era"] != "sd2023":
            continue
        qs = byp[p["sha"]]
        if sum(q["marks"] or 0 for q in qs) != 40 * int(p["exam"]) or any(q["marks"] is None for q in qs):
            continue
        r = tei.conformance({"subject": "MM", "exam": p["exam"], "items": [tei.item_structure(q) for q in qs]})
        out["E" + p["exam"]][r["summary"]["verdict"]] += 1
    return {k: dict(v) for k, v in out.items()}


def originality_base_rates(n=60):
    pool = [q for q in S._questions() if S._papers()[q["paper"]]["stratum"] == "vcaa_official"
            and S._papers()[q["paper"]]["subject"] == "MM" and q["math_objects"] and q["parts"]]
    sample = random.Random(SEED).sample(pool, n)
    held, levels, self_top1 = collections.Counter(), collections.Counter(), 0
    for q in sample:
        st = tei.item_structure(q)
        labels = [p["label"] for p in st["parts"]]
        leaves = [p for p in st["parts"] if not any(o != p["label"] and o.startswith(p["label"] + ".") for o in labels)]
        cand = {"question_type": q["question_type"], "math_objects": q["math_objects"], "parts": leaves}
        r = tei.originality(cand, exclude_ids={q["id"]})
        held[r["risk"]] += 1
        levels[r["structure_evidence"]["level"]] += 1
        m = tei.originality(cand)["structure_evidence"]["matches"]
        self_top1 += bool(m) and m[0]["item_id"] == q["id"]
    return {"sample": n, "seed": SEED, "population": "VCAA Methods constructed-response items with parts",
            "copy_retrieved_top1": f"{self_top1}/{n}",
            "held_out_real_item_risk": dict(held), "held_out_structure_level": dict(levels),
            "reading": "a genuine VCAA item scored against the rest of the corpus is 'medium' this often from structure alone; "
                       "this is the false-alarm base rate. Text evidence is calibrated separately (similarity_eval.json)."}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    out = Path(a.out_dir)
    cal = {"contract": tei.CONTRACT, "data_version": S._manifest()["data_version"],
           "conformance": {"vcaa_leave_one_out": {"E1": tei._calibration("1"), "E2": tei._calibration("2")},
                           "commercial_trials_sd2023": trial_verdicts(),
                           "reading": ["each real VCAA paper is scored against the other five; its warning count shows what "
                                       "'normal' variation looks like, and a candidate is 'within_real_paper_variation' when it "
                                       "has no more warnings and no larger area-share distance than the worst real paper",
                                       "Exam 1 threshold is loose: one real paper (2026 NHT) has six warnings, partly from area labels",
                                       "commercial trials are not the VCAA standard; their verdicts show the check has some, "
                                       "limited, discriminating power"]},
           "originality": originality_base_rates()}
    (out / "tei_calibration.json").write_text(json.dumps(cal, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    for e in ("1", "2"):
        doc = {"get_exam_spec": S.call("get_exam_spec", {"subject": "MM", "exam": e}),
               "get_exam_blueprint": S.call("get_exam_blueprint", {"subject": "MM", "exam": e})}
        (out / f"methods_blueprint_E{e}.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"conformance": cal["conformance"]["commercial_trials_sd2023"], "originality": cal["originality"]["held_out_real_item_risk"]}))


if __name__ == "__main__":
    main()

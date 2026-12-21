"""Draw a pre-registered validation sample and write the Dev wording for adjudication to a LOCAL work file.

The wording file stays outside the repository (authorised Dev text is never committed); only ids are used in
reports. Rule output is written to a separate file so the adjudicator can write truth before looking at it.

usage: python -I -B titan_ki/validate/sample_round.py --bank <apex3-dev> --seed 6101 --dep 10 --garble 40
          --exclude work/val2-tuning-ids.json work/val2-test-ids.json --out work/val3-tuning
"""

import argparse
import glob
import json
import os
import random
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


def leaf_labels(parts):
    labels = [p["label"] for p in parts]
    return [x for x in labels if not any(y.startswith(x + ".") for y in labels)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--dep", type=int, required=True)
    ap.add_argument("--garble", type=int, required=True)
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--out", required=True, help="prefix for <out>-ids.json, <out>-text.json, <out>-rules.json")
    a = ap.parse_args()
    papers = {p["sha"]: p for p in json.load(open(DATA / "papers.json", encoding="utf8"))["papers"]}
    qs = json.load(open(DATA / "questions.json", encoding="utf8"))["questions"]
    excl = set()
    for f in a.exclude:
        for v in json.load(open(f, encoding="utf8")).values():
            if isinstance(v, list):
                excl.update(v)
    excl_q = excl | {":".join(x.split(":")[:4]) for x in excl}

    def in_frame(q):
        p = papers.get(q["paper"], {})
        return (p.get("subject") in ("MM", "SM") and p.get("stratum") == "vcaa_official"
                and p.get("curriculum_era") in ("sd2016", "sd2023") and q["question_type"] != "multiple choice"
                and len(q.get("parts") or []) >= 2)

    frame = sorted(q["id"] for q in qs if in_frame(q) and q["quality"]["text_usable"] and q["id"] not in excl_q)
    gframe = sorted(f"{q['id']}:{lab}" for q in qs if in_frame(q) for lab in leaf_labels(q["parts"])
                    if f"{q['id']}:{lab}" not in excl)
    rng = random.Random(a.seed)
    dep = rng.sample(frame, a.dep)
    gar = rng.sample(gframe, a.garble)
    ids = {"seed": a.seed, "frame_sizes": {"dep": len(frame), "garble": len(gframe)}, "dep": dep, "garble": gar}

    byid = {q["id"]: q for q in qs}
    want = {x.split("#")[0] for x in dep} | {":".join(x.split(":")[:4]).split("#")[0] for x in gar}
    bank = {}
    for f in glob.glob(os.path.join(a.bank, "*.bank.json")):
        sha12 = os.path.basename(f)[:12]
        if not any(w.startswith(f"tq:{sha12}:") for w in want):
            continue
        d = json.load(open(f, encoding="utf8"))
        for q in d["questions"]:
            bank[f"tq:{sha12}:{(q.get('section') or '-').replace(' ', '')}:{q.get('question_number')}"] = q
    text, rules = {"dep": {}, "garble": {}}, {"dep": {}, "garble": {}}
    for x in dep:
        q = bank[x.split("#")[0]]
        text["dep"][x] = {"stem": q.get("text"), "parts": [[p["label"], p.get("marks"), p.get("text")] for p in q.get("sub_parts") or []]}
        g = byid[x]["dependency"]
        rules["dep"][x] = sorted([e[0], e[1]] for e in g["edges"] if e[2] not in ("context", "sub_context", "segment_context"))
    for x in gar:
        qid, lab = ":".join(x.split(":")[:4]), x.split(":")[4]
        q = bank[qid.split("#")[0]]
        part = next(p for p in q.get("sub_parts") or [] if p["label"] == lab)
        text["garble"][x] = part.get("text")
        rules["garble"][x] = {"text_usable": byid[qid]["quality"]["text_usable"],
                              "question_garble_per_100_chars": byid[qid]["quality"]["text_garble_per_100_chars"]}
    for suffix, obj in (("ids", ids), ("text", text), ("rules", rules)):
        Path(f"{a.out}-{suffix}.json").write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(ids["frame_sizes"], len(dep), len(gar))


if __name__ == "__main__":
    main()

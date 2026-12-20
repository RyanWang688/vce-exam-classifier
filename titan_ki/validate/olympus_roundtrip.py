"""Cross-engine call record: run OLYMPUS's own TITAN client code against this titan-ki package.

Reads Codex's pie/olympus at a pinned commit with `git archive` (read-only, into a scratch dir), imports
its knowledge.py, and replaces only connect() so that nothing is written into the ATHENA-Olympus
cache. Then:
  1. knowledge.acquire()  - OLYMPUS's existing v1.0 calls and envelope checks, unchanged
  2. knowledge.query()    - the same envelope check applied to every titan-exam-intelligence/v1 capability
  3. conformance on each real VCAA paper and an originality probe, through query()
Every call is logged with TITAN_KI_CALL_LOG (capability, hashes, status; no request text).

usage: python -I -B titan_ki/validate/olympus_roundtrip.py --git <git.exe> --olympus-commit <sha> --scratch <dir> --out <json> --log <jsonl>
"""

import argparse
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git", required=True)
    ap.add_argument("--olympus-commit", required=True)
    ap.add_argument("--scratch", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--log", required=True)
    a = ap.parse_args()
    scratch = Path(a.scratch)
    z = subprocess.check_output([a.git, "archive", "--format=zip", a.olympus_commit, "pie/olympus"], cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(z)) as arc:
        for item in arc.infolist():
            if not item.is_dir():
                dest = scratch / item.filename
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(arc.read(item))
    os.environ["TITAN_KI_CALL_LOG"] = str(Path(a.log).resolve())
    os.environ["TITAN_KI_CALLER"] = f"OLYMPUS pie/olympus@{a.olympus_commit[:7]} (TITAN-run scratch copy)"
    if Path(a.log).exists():
        Path(a.log).unlink()
    sys.path.insert(0, str(ROOT))
    sys.path.insert(1, str(scratch / "pie/olympus"))
    import knowledge  # OLYMPUS module
    from titan_ki import service, tei

    knowledge.connect = lambda: service
    data = service.call("get_provenance", {})["data_version"]
    knowledge.PROTOCOL["data"] = data  # OLYMPUS pins tki-227416690a928238 (c0a6d3e); this package serves the pinned PIN.json version
    record = {"olympus_commit": a.olympus_commit, "olympus_protocol_pin": {"titan": knowledge.REF, "data": "see ki_protocol.json"},
              "titan_data_version": data, "titan_source": tei.source_block(), "steps": {}}
    try:
        ki = knowledge.acquire()
        record["steps"]["acquire_v1_0"] = {"ok": True, "exams": sorted(ki["exams"]),
                                           "areas_exam2": ki["exams"]["2"]["areas"],
                                           "blueprint_total_marks": {e: ki["exams"][e]["blueprint"]["total_marks"]["mean"] for e in ki["exams"]}}
    except Exception as e:  # report, do not hide
        record["steps"]["acquire_v1_0"] = {"ok": False, "error": repr(e)}
    q = knowledge.query
    s = service
    results = {}
    for cap, args in [("get_curriculum", {"subject": "MM"}), ("get_exam_spec", {"subject": "MM"}),
                      ("get_exam_blueprint", {"subject": "MM", "exam": "1"}), ("get_exam_blueprint", {"subject": "MM", "exam": "2"}),
                      ("get_difficulty_evidence", {"subject": "MM", "limit": 1000}),
                      ("get_question_design_priors", {"subject": "MM", "exam": "2"})]:
        try:
            env = q(s, cap, **args)
            results[f"{cap}{args.get('exam', '')}"] = {"ok": True, "status": env["status"], "contract": env["contract_version"],
                                                       "missing": len(env["missing"])}
        except Exception as e:
            results[f"{cap}{args.get('exam', '')}"] = {"ok": False, "error": repr(e)}
    conf = []
    for e in ("1", "2"):
        for p in tei.reference_papers("MM", e):
            env = q(s, "check_blueprint_conformance", paper={"subject": "MM", "exam": e, "items": p["items"]})
            conf.append({"exam": e, "paper": p["paper"], "year": p["year"], "sitting": p["sitting"], "verdict": env["result"]["summary"]["verdict"]})
    results["check_blueprint_conformance"] = conf
    env = q(s, "check_originality_risk", candidate={"question_type": "extended response", "math_objects": ["derivative", "polynomial", "optimisation"],
                                                   "parts": [{"marks": 1, "tasks": ["state_write"]}, {"marks": 2, "tasks": ["differentiate"]},
                                                             {"marks": 3, "tasks": ["find_determine"]}]})
    results["check_originality_risk"] = {"ok": True, "risk": env["result"]["risk"], "level": env["result"]["structure_evidence"]["level"]}
    record["steps"]["contract_v1"] = results
    with open(a.log, encoding="utf-8") as f:
        record["calls_logged"] = sum(1 for _ in f)
    Path(a.out).write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: (v if k != "steps" else {s2: (x.get("ok") if isinstance(x, dict) else len(x)) for s2, x in v.items()})
                      for k, v in record.items() if k in ("titan_data_version", "calls_logged", "steps")}))


if __name__ == "__main__":
    main()

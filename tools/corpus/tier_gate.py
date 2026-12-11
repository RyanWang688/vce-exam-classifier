"""P8 three-tier validation gate.

Tier 1  local minimal reproduction + module tests: tests/regression.js (and paper-check, bank-check), headless,
        served from a frozen checkout of the candidate.
Tier 2  stratified risk sample (tools/corpus/tier2-sample-v1.json: dev only, publisher x era x math font x route x
        math structure), run frozen and diffed question by question against the reference full run.
Tier 3  frozen full run (dev + val, val counted only) + original-page diff verification. headless-run.mjs refuses a
        full run unless the gate record shows tier 1 and tier 2 PASS for that commit.

    python -I -X utf8 tools/corpus/tier_gate.py tier1  --commit C --log <regression log>
    python -I -X utf8 tools/corpus/tier_gate.py tier2  --commit C --run <tier-2 output dir> --ref <reference snapshot>
                                                         [--review <review.json>]
    python -I -X utf8 tools/corpus/tier_gate.py tier3  --commit C --run <full output dir> --ref <reference snapshot>
                                                         [--review <review.json>]
    python -I -X utf8 tools/corpus/tier_gate.py status --commit C

Records: docs/eval/gates/<commit>.json. They hold counts, file names and verdicts only (no exam text). The per-question
diffs (which do hold exam text) go next to the run output, outside the repository.

Tier 2 / tier 3 page review is risk-layered, not "look at everything or nothing":
  * high risk (severe, loss, question added / removed): every one must have a page verdict;
  * low risk (symbol / structure only): a seeded random sample of LOW_RISK_REVIEW (or all, if fewer) must.
  PASS = run integrity ok, no paper errors, every required verdict present, zero `regressed`.
  BLOCKED = integrity / error / any `regressed` / a required high-risk verdict missing.
  REVIEW_PENDING = only low-risk verdicts missing.
Verdicts (review.json: {"<rel>|<section>|<number>|<occ>": "improved|neutral|both_wrong|regressed"}) come from looking
at the original page; this tool never decides correctness itself.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
GATES = REPO / "docs" / "eval" / "gates"
sys.path.insert(0, str(HERE))
import whole_question_diff as wqd  # noqa: E402

LOW_RISK_REVIEW = 30
# the only fixtures known to be missing (P0/P1 audit). Anything else missing means the checkout is set up wrong.
KNOWN_MISSING = {"mocksac.pdf", "AURORA1.pdf", "AURORA2.pdf", "mocksac.docx"}
HIGH = {"severe", "loss", "added", "removed"}
VERDICTS = {"improved", "neutral", "both_wrong", "regressed"}


def _no_path(c):
    """Gate records are committed: keep counts, drop the local cache path."""
    if isinstance(c, dict) and c.get("dir"):
        c = dict(c, dir=c["dir"].replace("\\", "/").rstrip("/").split("/")[-1])
    return c


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_record(commit: str) -> dict:
    f = GATES / f"{commit}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"commit": commit}


def save_record(rec: dict) -> Path:
    GATES.mkdir(parents=True, exist_ok=True)
    f = GATES / f"{rec['commit']}.json"
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return f


def tier1(a) -> dict:
    log = Path(a.log).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"regression: (\d+) / (\d+) run cases passed; (\d+) MISSING", log)
    m2 = re.search(r"paper-check failures: (\d+); bank-check failures: (\d+)", log)
    if not m or not m2:
        return {"status": "BLOCKED", "reason": "log incomplete (no summary line)", "log_sha256": sha256(Path(a.log))}
    passed, ran, missing = map(int, m.groups())
    pc, bc = map(int, m2.groups())
    failed = [l.split(" ", 1)[1][:120] for l in log.splitlines() if l.startswith("FAIL ")]
    missing_names = [l.split()[1] for l in log.splitlines() if l.startswith("MISSING ")]
    unexpected = sorted(set(missing_names) - KNOWN_MISSING)
    ok = passed == ran and pc == 0 and bc == 0 and not unexpected
    return {"status": "PASS" if ok else "BLOCKED", "unexpected_missing": unexpected, "cases_run": ran, "cases_passed": passed, "failed": failed,
            "missing_not_run": missing_names, "paper_check_failures": pc, "bank_check_failures": bc,
            "note": "missing fixtures are neither run nor passed", "log_sha256": sha256(Path(a.log))}


def compare(run: Path, ref: Path, review: dict, tier: str) -> tuple[dict, list]:
    """Whole-question diff restricted to the papers in `run`; dev listed, other sets counted only."""
    sets = {p["rel"]: p.get("set") for p in json.loads(wqd.SPLIT.read_text(encoding="utf-8"))["papers"]}
    rj = json.loads((run / "_run.json").read_text(encoding="utf-8"))
    rels = {p.get("rel") for p in rj.get("per_paper") or []} or None
    B = wqd.load(run)
    rels = rels or {k[0] for k in B}
    A = {k: v for k, v in wqd.load(ref).items() if k[0] in rels}
    rows, counts = [], collections.Counter()
    for key in sorted(set(A) | set(B), key=lambda k: tuple(str(x) for x in k)):
        s = sets.get(key[0], "?")
        if key not in A or key not in B:
            sev = "added" if key not in A else "removed"
            counts[f"{s}:{sev}"] += 1
            if s == "dev":
                rows.append({"id": "|".join(map(str, key)), "rel": key[0], "severity": sev, "diff": []})
            continue
        ta, tb = wqd.full(A[key]), wqd.full(B[key])
        if ta == tb:
            continue
        c = wqd.classify(ta, tb)
        if c["severity"] == "same":  # same glyphs and structure counts, different order / spacing
            c["severity"] = "order"
        counts[f"{s}:{c['severity']}"] += 1
        if s == "dev":
            import difflib
            diff = [l for l in difflib.unified_diff(ta.splitlines(), tb.splitlines(), lineterm="", n=0) if not l.startswith(("---", "+++", "@@"))]
            rows.append({"id": "|".join(map(str, key)), "rel": key[0], "page": B[key].get("page"), **c, "diff": diff})
    # inventory: question count / numbering per paper against the reference
    ref_res = {json.loads(f.read_text(encoding="utf-8"))["rel"]: json.loads(f.read_text(encoding="utf-8")) for f in ref.glob("*.result.json")}
    inv = collections.Counter()
    absent_ref = set()  # the reference produced no questions for this paper (e.g. its input was missing then)
    run_res = {json.loads(f.read_text(encoding="utf-8"))["rel"]: json.loads(f.read_text(encoding="utf-8")) for f in run.glob("*.result.json")}
    for p in rj.get("per_paper") or []:
        r0, r1 = ref_res.get(p.get("rel")), run_res.get(p.get("rel"))
        if not r0 or not r1:
            inv["no_reference" if not r0 else "no_result"] += 1
            continue
        inv["same_numbers" if r1.get("numbers") == r0.get("numbers") else "numbers_changed"] += 1
        inv["marks_changed"] += r1.get("marks") != r0.get("marks")
        inv["errors"] += bool(r1.get("error"))
        inv["errors_new"] += bool(r1.get("error")) and not r0.get("error")
        inv["errors_fixed"] += bool(r0.get("error")) and not r1.get("error")
        if not r0.get("n") and r1.get("n"):
            absent_ref.add(p.get("rel"))
    # risk-layered review requirement. Questions of a paper the reference never produced cannot be diffed: they are
    # counted (reference_absent) and need a separate whole-paper measurement, not a per-question diff verdict.
    for r in rows:
        r["reference_absent"] = r["rel"] in absent_ref
    rows_absent = [r for r in rows if r["reference_absent"]]
    rows = [r for r in rows if not r["reference_absent"]]
    high = [r for r in rows if r["severity"] in HIGH]
    low = [r for r in rows if r["severity"] not in HIGH]
    rng = random.Random(f"p8-{tier}-review|{ref.name}")  # same change set -> same sample, whatever the run folder is called
    low_req = low if len(low) <= LOW_RISK_REVIEW else rng.sample(low, LOW_RISK_REVIEW)
    req_ids = {r["id"] for r in high} | {r["id"] for r in low_req}
    for r in rows:
        r["review_required"] = r["id"] in req_ids
        r["verdict"] = review.get(r["id"])
    bad = [k for k, v in review.items() if v not in VERDICTS]
    verdicts = collections.Counter(r["verdict"] or ("missing" if r["review_required"] else "not_required") for r in rows)
    missing_high = sum(1 for r in high if not r["verdict"])
    missing_low = sum(1 for r in low_req if not r["verdict"])
    reasons = []
    if rj.get("integrity") != "ok":
        reasons.append(f"run integrity: {rj.get('integrity')}")
    failed = rj.get("runner_failed")
    failed = len(failed) if isinstance(failed, list) else int(failed or 0)
    if inv["errors_new"] or failed:
        reasons.append(f"new paper errors {inv['errors_new']}, runner failures {failed}")
    if verdicts["regressed"]:
        reasons.append(f"{verdicts['regressed']} regressed")
    if missing_high:
        reasons.append(f"{missing_high} high-risk changes without a page verdict")
    if bad:
        reasons.append(f"invalid verdict values: {bad[:3]}")
    status = "BLOCKED" if reasons else "REVIEW_PENDING" if missing_low else "PASS"
    if status == "REVIEW_PENDING":
        reasons.append(f"{missing_low} sampled low-risk changes without a page verdict")
    summary = {
        "status": status, "reasons": reasons, "run_id": rj.get("run_id"), "integrity": rj.get("integrity"),
        "served_commit": rj.get("served_commit"), "papers": len(rj.get("per_paper") or []),
        "wall_seconds": rj.get("wall_seconds"), "workers": rj.get("workers"), "inputs_verified": rj.get("inputs_verified"),
        "ocr_cache": _no_path(rj.get("ocr_cache")), "reference": ref.name, "split_sha256": rj.get("split_sha256"),
        "inventory": dict(inv), "changes": dict(sorted(counts.items())),
        "review": {"required_high": len(high), "required_low_sampled": len(low_req), "low_total": len(low),
                   "verdicts": dict(verdicts)},
        "changed_dev_papers": sorted({r["rel"] for r in rows}),
        "reference_absent": {"papers": sorted(absent_ref), "dev_questions": len(rows_absent)},
    }
    return summary, rows + rows_absent


def tier23(a, tier: str) -> dict:
    run, ref = Path(a.run), Path(a.ref)
    review = json.loads(Path(a.review).read_text(encoding="utf-8")) if a.review else {}
    summary, rows = compare(run, ref, review, tier)
    # the detailed rows hold exam text: next to the run output, never in the repository
    detail = run / f"_{tier}_diff.json"
    detail.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    summary["detail_sha256"] = sha256(detail)
    if a.review:
        summary["review_sha256"] = sha256(Path(a.review))
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tier", choices=["tier1", "tier2", "tier3", "status"])
    ap.add_argument("--commit", required=True)
    ap.add_argument("--log")
    ap.add_argument("--run")
    ap.add_argument("--ref")
    ap.add_argument("--review")
    a = ap.parse_args()
    for p in (a.run, a.ref, a.review, a.log):
        if p and (Path(p).resolve().as_posix().lower() + "/").startswith(REPO.as_posix().lower() + "/") and p != a.log:
            print(f"{p}: run outputs and reviews live outside the repository", file=sys.stderr)
            return 2
    rec = load_record(a.commit)
    if a.tier == "status":
        print(json.dumps({k: (v.get("status") if isinstance(v, dict) else v) for k, v in rec.items()}, ensure_ascii=False))
        return 0
    if a.tier == "tier1":
        rec["tier1"] = tier1(a)
    elif a.tier == "tier2":
        if (rec.get("tier1") or {}).get("status") != "PASS":
            print("tier 2 needs tier 1 PASS first", file=sys.stderr)
            return 2
        rec["tier2"] = tier23(a, "tier2")
    else:
        if (rec.get("tier1") or {}).get("status") != "PASS" or (rec.get("tier2") or {}).get("status") != "PASS":
            print("tier 3 needs tier 1 and tier 2 PASS first", file=sys.stderr)
            return 2
        rec["tier3"] = tier23(a, "tier3")
    f = save_record(rec)
    t = rec[a.tier]
    print(json.dumps({"record": f.name, "status": t["status"], "reasons": t.get("reasons"), "changes": t.get("changes"),
                      "review": t.get("review"), "inventory": t.get("inventory")}, ensure_ascii=False))
    return 0 if t["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

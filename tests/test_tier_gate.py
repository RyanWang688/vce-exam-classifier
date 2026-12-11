"""P8 gate logic on synthetic snapshots (no exam files needed).

    python -I -X utf8 tests/test_tier_gate.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "corpus"))
import tier_gate  # noqa: E402

SPLIT = json.loads(tier_gate.wqd.SPLIT.read_text(encoding="utf-8"))["papers"]
DEV = next(p for p in SPLIT if p["set"] == "dev")
VAL = next(p for p in SPLIT if p["set"] == "val")


def snap(root: Path, name: str, texts: dict, integrity="ok", error="") -> Path:
    d = root / name
    d.mkdir()
    per = []
    for which, qs in texts.items():
        p = DEV if which == "dev" else VAL
        key = p["sha"][:12]
        (d / f"{key}.result.json").write_text(json.dumps({"rel": p["rel"], "sha": p["sha"], "numbers": ",".join(str(i) for i in range(len(qs))), "marks": 10, "error": error}), encoding="utf-8")
        (d / f"{key}.bank.json").write_text(json.dumps({"questions": [{"section": "", "question_number": str(i), "text": t, "page": 1} for i, t in enumerate(qs)]}), encoding="utf-8")
        per.append({"rel": p["rel"], "sha": p["sha"]})
    (d / "_run.json").write_text(json.dumps({"integrity": integrity, "per_paper": per, "run_id": name}), encoding="utf-8")
    return d


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    return cond


def main() -> int:
    ok = True
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        ref = snap(t, "ref", {"dev": [r"\(x^{2}\)", "plain"], "val": ["v"]})
        same = snap(t, "same", {"dev": [r"\(x^{2}\)", "plain"], "val": ["v"]})
        s, rows = tier_gate.compare(same, ref, {}, "tier2")
        ok &= check("identical run passes", s["status"] == "PASS" and not rows)
        sev = snap(t, "sev", {"dev": [r"\(x^{}\)", "plain"], "val": ["changed"]})
        s, rows = tier_gate.compare(sev, ref, {}, "tier2")
        ok &= check("unreviewed severe change blocks", s["status"] == "BLOCKED" and rows and rows[0]["severity"] == "severe")
        ok &= check("val change counted, never listed", s["changes"].get("val:symbol") == 1 and all(r["rel"] == DEV["rel"] for r in rows))
        rid = rows[0]["id"]
        s, _ = tier_gate.compare(sev, ref, {rid: "improved"}, "tier2")
        ok &= check("reviewed severe change passes", s["status"] == "PASS")
        s, _ = tier_gate.compare(sev, ref, {rid: "regressed"}, "tier2")
        ok &= check("regressed verdict blocks", s["status"] == "BLOCKED")
        low = snap(t, "low", {"dev": [r"\(x^{3}\)", "plain"], "val": ["v"]})
        s, rows = tier_gate.compare(low, ref, {}, "tier2")
        ok &= check("unreviewed low-risk change is REVIEW_PENDING", s["status"] == "REVIEW_PENDING" and rows[0]["severity"] == "symbol")
        bad = snap(t, "bad", {"dev": [r"\(x^{2}\)", "plain"], "val": ["v"]}, integrity="unverified")
        ok &= check("integrity failure blocks", tier_gate.compare(bad, ref, {}, "tier2")[0]["status"] == "BLOCKED")
        err = snap(t, "err", {"dev": [r"\(x^{2}\)", "plain"], "val": ["v"]}, error="boom")
        ok &= check("paper error blocks", tier_gate.compare(err, ref, {}, "tier2")[0]["status"] == "BLOCKED")
        lost = snap(t, "lost", {"dev": [r"\(x^{2}\)"], "val": ["v"]})
        s, rows = tier_gate.compare(lost, ref, {}, "tier2")
        ok &= check("removed question is high risk", s["status"] == "BLOCKED" and rows[0]["severity"] == "removed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

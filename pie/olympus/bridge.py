"""Additional frozen shadow evaluation. Do not modify an earlier prediction."""

import json
import re
import sys
from base64 import b64encode
from collections import Counter
from fractions import Fraction

import pymupdf
from engines import (
    BRIDGE,
    HERE,
    HOME,
    LIVE,
    NATIVE,
    canonical,
    digest,
    prepare,
    require,
    run,
    service,
)
from press import put


def freeze(root, edition, commit=BRIDGE):
    require(commit in (BRIDGE, NATIVE), "solver version")
    docs = []
    for n in (1, 2):
        name = f"exam{n}-student"
        b = (root / (name + ".pdf")).read_bytes()
        require(digest(b) == edition["publications"][name]["pdf"], "paper drift")
        docs.append(b64encode(b).decode())
    return json.loads(
        run(
            [
                sys.executable,
                "-I",
                "-B",
                str(HERE / "student_v2.py"),
                *(["unified"] if LIVE else ["native"] if commit == NATIVE else []),
            ],
            HOME / commit,
            canonical(docs),
            120,
        )
    )


def compare_shadow(root, shadow, edition, report):
    with pymupdf.open(root / "exam2-teacher.pdf") as doc:
        text = "\n".join(p.get_text() for p in doc).split("Teacher marking guide\n")[-1]
        key = dict(re.findall(r"(?m)^(\d+) ([A-E]) ", text))
    require(len(key) == 20, "teacher keys")
    by_id = {q["id"]: q for q in edition["mc"]}
    proofs = {q["question_id"]: q for q in report["archimedes"]["proofs"]}
    ids = [
        [q["id"] for q in edition["questions"] if q["id"].startswith("I")],
        list(by_id)
        + [q["id"] for q in edition["questions"] if q["id"].startswith("B")],
    ]
    ledger = []
    for tags, pack in zip(ids, shadow, strict=True):
        for uid, v in zip(tags, pack, strict=True):
            r = v["result"]
            q = v["input"]
            require(q["problem_id"] == r["problem_id"], "wrong ID")
            award = 0
            status = "MANUAL"
            if uid in by_id:
                a = by_id[uid]
                require(
                    q["options"] == a["choices"]
                    and a["key"] == key[uid[1:]]
                    and q["marks"] == 1,
                    "option drift",
                )
                if (
                    r["status"] == "solved"
                    and r["obligation_id"]
                    and proofs[uid]["status"] == "verified"
                ):
                    option = r["selected_option"]
                    if option != a["key"]:
                        status = "CONFLICT"
                    elif re.fullmatch(
                        r"-?\d+(?:/[1-9]\d*)?", r["computed_answer"]
                    ) and Fraction(r["computed_answer"]) == Fraction(
                        q["options"]["ABCDE".index(option)]
                    ):
                        status = "MATCH"
                        award = 1
            if r["status"] != "solved":
                status = r["status"]
            ledger.append(
                {
                    "id": uid,
                    "marks": q["marks"],
                    "credit": award,
                    "decision": status,
                    "category": r["category"],
                    "visuals": len(q["visual_evidence"]),
                    "part_responses": len(
                        [p for p in r["parts_solved"] if p["status"] == "solved"]
                    ),
                }
            )
    require(sum(t["marks"] for t in ledger) == 120, "denominator")
    return {
        "commit": BRIDGE,
        "binding": digest(edition),
        "response": digest(shadow),
        "verified_marks": sum(t["credit"] for t in ledger),
        "counts": Counter(t["decision"] for t in ledger),
        "items": ledger,
    }


def shadow(root, edition, report, commit=BRIDGE):
    require(digest(edition) == report["binding"], "unbound input")
    pred = freeze(root, edition, commit)
    tag = "native2" if commit == NATIVE else "v2"
    put(root / (tag + "-first.json"), pred)
    grade = compare_shadow(root, pred, edition, report)
    grade["commit"] = commit
    put(root / (tag + "-review.json"), grade)
    return grade


def replay(base, commit=BRIDGE):
    from audit import inspect, read

    prepare(commit)
    risk = service("risk", [], commit)
    put(
        base
        / ("native2-controls.json" if commit == NATIVE else "arch-v2-controls.json"),
        risk,
    )
    require(len(risk) == 13 and all(t["status"] == "failed" for t in risk), "unsafe")
    for arm in "ABC":
        for run_info in read(base / arm, "summary"):
            p = base / arm / str(run_info["seed"])
            edition, report = inspect(p, run_info["report"])
            out = shadow(p, edition, report, commit)
            print(arm, p.name, out["verified_marks"], out["counts"], flush=True)


if __name__ == "__main__":
    replay(HOME / "KI-01")

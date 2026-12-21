"""Batch and local workbench share this implementation. No production path."""

import json
import re
import subprocess
import sys
import time
import traceback

import pymupdf
from engines import (
    HERE,
    HOME,
    LIVE,
    LOCK,
    author,
    canonical,
    digest,
    prepare,
    require,
    run,
    service,
)
from press import publish, put


def code_id():
    return digest({p.name: digest(p.read_bytes()) for p in sorted(HERE.glob("*.py"))})


def open_batch(root, *, integrated=False, studio=False):
    root.mkdir(parents=True, exist_ok=False)
    from engines import ARCH

    if LIVE:
        from qualify import preflight

        return preflight(root, integrated, studio)
    package = prepare()
    update = prepare(ARCH)
    from engines import BRIDGE
    from knowledge import knowledge

    if integrated:
        prepare(BRIDGE)

    source = {**knowledge(), "backend": ARCH} if integrated else author()
    meta = {
        "lock": LOCK,
        "package": package,
        "structured_commit": ARCH,
        "structured_archive": update,
        "code": code_id(),
        "checkout": run(["git", "rev-parse", "HEAD"]).decode().strip(),
        "source": source,
    }
    if studio:
        from recommend import suggestions

        require(integrated, "studio requires KI")
        meta["studio"] = meta["shadow"] = True
        source.update(avoid=[], advice=suggestions())
    put(root / "inputs.json", meta)
    raw = service("risk", [])
    put(root / "negative.json", raw)
    current = service("risk", [], ARCH)
    put(root / "negative-v2.json", current)
    if integrated:
        newest = service("risk", [], BRIDGE)
        put(root / "student-v2-controls.json", newest)
        require(
            len(newest) == 13 and all(q["status"] == "failed" for q in newest),
            "unsafe bridge controls",
        )
    require(
        len(current) == 13 and all(r["status"] == "failed" for r in current),
        "unsafe kernel",
    )
    return meta


def compare(edition, requests, records, root):
    # Open the marking PDF only after the first output has been sealed.
    with pymupdf.open(root / "exam2-teacher.pdf") as doc:
        txt = "\n".join(p.get_text() for p in doc).split("Teacher marking guide\n")[-1]
        keys = re.findall(r"(?m)^(\d+) ([A-E]) ", txt)
    require([int(i) for i, _ in keys] == list(range(1, 21)), "key order")
    answers = dict(keys)
    rows = []
    for (qid, req), rec in zip(requests.items(), records, strict=True):
        require(rec["problem_id"] == req["problem_id"], "identity drift")
        result = rec.get("solve_result", {})
        states = {p["label"]: p for p in result.get("part_results", [])}
        for part in req["parts"] or [{"label": "main", "marks": 1}]:
            got = states.get(part["label"], {})
            flag = (
                "MISSING"
                if not got
                else "ABSTAIN"
                if got["status"] == "abstained"
                else "HUMAN_REVIEW"
            )
            if req["has_figure"] and not req.get("visual_evidence"):
                flag = "VISUAL_NOT_TRANSMITTED"
            if qid.startswith("A"):
                item = edition["mc"][int(qid[1:]) - 1]
                require(
                    item["key"] == answers[qid[1:]]
                    and req["options"] == item["choices"],
                    "PDF choice mismatch",
                )
                if (
                    got.get("selected_mc_option") in list("ABCDE")
                    and got["status"] != "abstained"
                ):
                    flag = (
                        "MATCH"
                        if got["selected_mc_option"] == answers[qid[1:]]
                        else "CONFLICT"
                    )
            rows.append(
                {
                    "id": qid + ("." + part["label"] if req["parts"] else ""),
                    "marks": part["marks"],
                    "comparison": flag,
                    "raw": got.get("status"),
                    "exact": got.get("exact_latex") or got.get("answer_latex", ""),
                    "units": got.get("units", ""),
                    "proved": got.get("status") == "solved_verified"
                    and got.get("self_verification_status") == "proved_correct"
                    and bool(got.get("steps"))
                    and result.get("constraint_fidelity_verified") is True
                    and result.get("overall_status") == "solved_verified",
                    "reason": got.get("abstention_reason")
                    or result.get("abstention_reason")
                    or rec.get("error", ""),
                }
            )
    require(sum(r["marks"] for r in rows) == 120, "denominator")
    return rows


def verify_files(root):
    raw = (root / "edition.json").read_bytes()
    edition = json.loads(raw)
    for name, row in edition["publications"].items():
        for ext, field in [("pdf", "pdf"), ("typ", "source")]:
            require(
                digest((root / (name + "." + ext)).read_bytes()) == row[field],
                "changed publication",
            )
    return digest(raw)


def stage(root, meta, seed, domain="rates", variant=0):
    root.mkdir(exist_ok=False)
    now = time.monotonic()
    previous = digest(meta)

    def log(name, engine, payload):
        nonlocal previous, now
        mark = time.monotonic()
        obj = {
            "step": name,
            "engine": engine,
            "sha": meta["structured_commit"]
            if name == "canonical"
            else meta["source"].get("ki", {}).get("commit", LOCK[engine])
            if engine == "TITAN"
            else meta["structured_commit"]
            if name == "first response"
            else LOCK[engine]
            if engine != "ATHENA"
            else meta["checkout"],
            "code": meta["code"],
            "input": previous,
            "output": digest(payload),
            "utc": time.time(),
            "seconds": mark - now,
            "retry": 0,
        }
        with (root / "events.jsonl").open("ab") as f:
            f.write(canonical(obj) + b"\n")
        previous = digest(obj)
        now = mark

    log("curriculum", "TITAN", meta["source"])
    import random

    from longform import investigations

    w = investigations(random.Random(seed + 101))[1]["root"]
    # Check the availability of a feasible sample proportion for the designed cohort.
    from choices import build

    sample = next(
        x
        for x in build(random.Random(seed), meta["source"]["topics"])
        if x["family"] == "sample"
    )
    task = sample["task"]
    check = service(
        "feasible",
        [
            {
                "n": task["expr"][2],
                "p_num": task["params"]["at"],
                "p_den": task["expr"][2],
            }
        ],
    )
    require(len(check) == 1 and check[0]["status"] == "verified", "sample infeasible")
    log("feasibility", "NEXUS", check)
    edition, binding = publish(root, seed, meta["source"], domain, variant)
    require(
        binding == verify_files(root) and edition["figures"]["B1"]["root"] == w,
        "edition drift",
    )
    if LIVE:
        from qualify import author_checks

        author_checks(root, edition, meta)
    if meta.get("arm") == "A":
        require(
            binding == verify_files(HOME / "methods-01" / str(seed)),
            "historical A mismatch",
        )
    log("publication", "ATHENA", binding)
    from base64 import b64encode

    from engines import ARCH

    documents = [
        b64encode((root / f"exam{i}-student.pdf").read_bytes()).decode() for i in (1, 2)
    ]
    requests, records = service("pdf", documents, ARCH)
    require(
        set(requests) == {q["id"] for q in edition["questions"] + edition["mc"]},
        "question mapping",
    )
    for q in edition["questions"]:
        require(
            [(p["id"][-1], p["marks"]) for p in q["parts"]]
            == [(p["label"], p["marks"]) for p in requests[q["id"]]["parts"]],
            "part mismatch",
        )
    inputs = put(root / "requests.json", requests)
    log("student-only reconstruction", "ATHENA", inputs)

    freeze = put(root / "first.json", records)
    log("first response", "NEXUS", freeze)
    require(
        all(
            rec.get("engine_commit") == ARCH
            and rec.get("isolation_attestation", {}).get("isolation_breach_detected")
            is False
            for rec in records
        ),
        "missing prediction or isolation failure",
    )
    require(binding == verify_files(root), "edition changed")
    rows = compare(edition, requests, records, root)
    from exchange import migrate, structured_tasks

    provisional = migrate(edition, {"state": "pending"}, 2)
    checks = service("structured", structured_tasks(provisional, edition))
    require(
        [x["question_id"] for x in checks] == [x["id"] for x in edition["mc"]],
        "proof count",
    )
    log("structured claims", "NEXUS", checks)
    evidence = {
        "binding": binding,
        "inputs": inputs,
        "freeze": freeze,
        "feasibility": check,
        "structured": checks,
        "parts": rows,
        "state": "REQUIRES_HUMAN_REVIEW",
        "held": True,
    }
    from archimedes import postcheck

    arch = postcheck(root, edition, evidence)
    checks = arch["proofs"]
    require(
        [q["question_id"] for q in checks] == [q["id"] for q in edition["mc"]],
        "canonical count",
    )
    require(
        all(
            x["status"] != "verified"
            or (x["roundtrip"] == 1 and x["stale"] == "requires_human_review")
            for x in checks
        ),
        "registry inconsistency",
    )
    evidence["archimedes"] = arch
    from transfer import extend

    extend(root, edition, evidence, requests, records)
    log("canonical", "NEXUS", arch)
    if "ki" in meta["source"] or meta.get("arm") == "A":
        from conformance import score

        evidence["conformance"] = score(root, edition, evidence, requests)
    if meta.get("shadow"):
        from bridge import shadow
        from engines import BRIDGE, NATIVE

        version = NATIVE if meta.get("studio") else BRIDGE
        prepare(version)
        controls = service("risk", [], version)
        put(
            root
            / ("native2-controls.json" if version == NATIVE else "v2-controls.json"),
            controls,
        )
        require(
            len(controls) == 13 and all(q["status"] == "failed" for q in controls),
            "native kernel control",
        )

        second = shadow(root, edition, evidence, version)
        evidence["secondary"] = second
    if LIVE:
        from qualify import adjudicate

        adjudicate(root, edition, evidence, requests)
    report = put(root / "review.json", evidence)
    log("review", "ATHENA", report)
    return {
        "seed": seed,
        "binding": binding,
        "report": report,
        "structured": sum(q["status"] == "verified" for q in checks),
        "blind": {
            v: sum(q["marks"] for q in rows if q["comparison"] == v)
            for v in sorted({q["comparison"] for q in rows})
        },
    }


def batch(folder):
    batch = HOME / folder
    meta = open_batch(batch)
    results = []
    for seed in LOCK["seeds"]:
        start = time.monotonic()
        root = batch / str(seed)
        try:
            result = stage(root, meta, seed)
        except (
            ValueError,
            RuntimeError,
            KeyError,
            TypeError,
            ArithmeticError,
            IndexError,
            OSError,
            AssertionError,
            ImportError,
            subprocess.SubprocessError,
        ) as e:
            traceback.print_exc()
            result = {"seed": seed, "error": str(e), "type": type(e).__name__}
            put(root / "failure.json", result)
        result["seconds"] = time.monotonic() - start
        results.append(result)
        print(result, flush=True)
        with (batch / "progress.jsonl").open("ab") as f:
            f.write(canonical(result) + b"\n")
    put(batch / "summary.json", results)
    if any("error" in row for row in results):
        raise SystemExit(1)


if __name__ == "__main__":
    if not re.fullmatch("[a-zA-Z0-9_-]+", sys.argv[1]):
        raise ValueError("folder")
    batch(sys.argv[1])

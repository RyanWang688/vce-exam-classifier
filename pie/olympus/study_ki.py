"""Paired A/B/C. Preserve failures, every seed and each initial frozen response."""

import re
import sys
import time
from collections import Counter

from audit import inspect, read
from engines import HOME, LOCK, digest, require
from exchange import migrate
from knowledge import PROTOCOL
from pipeline import open_batch, stage
from press import put


def result(root, info, prior):
    item, report = inspect(root, info["report"])
    signs = read(root, "patterns")
    keys = {digest(p) for p in signs.values()}
    repeated = sum(digest(p) in prior for p in signs.values())
    prior.update(keys)
    for n in (1, 2):
        put(root / f"exchange{n}.json", migrate(item, report, n).model_dump())
    ledger = Counter()
    for p in report["written"]:
        ledger[p["status"]] += p["marks"]
    reasons = Counter()
    for p in read(root, "first"):
        r = p["solve_result"]
        if r["overall_status"] != "abstained":
            reasons[r["overall_status"]] += 1
        else:
            reason = r.get("abstention_reason", "")
            reasons[
                "visual"
                if "visual/diagram" in reason
                else "theorem"
                if "theorem" in reason
                else "open"
                if "open-ended" in reason
                else "other"
            ] += 1
    return {
        **info,
        **report["conformance"],
        "repeat": repeated,
        "written": ledger,
        "diagnosis": reasons,
        "verified": report["verified_marks"],
        "rejected": item["figures"]["B1"].get("rejected", []),
    }


def experiment(name):
    require(re.fullmatch("[a-zA-Z0-9_-]+", name), "batch name")
    base = HOME / name
    meta = open_batch(base, integrated=True)
    control = read(HOME / "methods-01", "inputs")
    require(
        control["lock"] == LOCK and LOCK["TITAN"] == PROTOCOL["legacy"],
        "wrong baseline",
    )
    # The pre-existing no-KI arm is rescored, with the same local NEXUS build as B/C.
    arms = {}
    for arm in "ABC":
        info = {
            **meta,
            "arm": arm,
            "source": control["source"]
            if arm == "A"
            else {**meta["source"], "arm": arm},
        }
        folder = base / arm
        folder.mkdir()
        put(folder / "inputs.json", info)
        arms[arm] = []
        prior = set()
        for seed in PROTOCOL["seeds"]:
            start = time.monotonic()
            root = folder / str(seed)
            try:
                run = stage(root, info, seed)
                record = result(root, run, prior)
            except (
                OSError,
                TypeError,
                ValueError,
                RuntimeError,
                KeyError,
                IndexError,
                ArithmeticError,
            ) as exc:
                record = {"seed": seed, "error": str(exc)}
                put(root / "failure.json", record)
            record["seconds"] = time.monotonic() - start
            arms[arm].append(record)
            put(root / "result.json", record)
            print(
                arm,
                seed,
                record.get("papers"),
                record.get("written"),
                record.get("error"),
                flush=True,
            )
        put(folder / "summary.json", arms[arm])
    put(base / "comparison.json", arms)
    require(
        all("error" not in x for row in arms.values() for x in row),
        "incomplete comparison",
    )


if __name__ == "__main__":
    experiment(sys.argv[1])

"""Offline reviewer. No access to protected material. Never mutates first predictions."""

import json
import re
from collections import Counter
from difflib import SequenceMatcher

from engines import HOME, digest, prepare, require, service
from exchange import migrate
from pipeline import verify_files
from press import put


def read(root, key):
    return json.loads((root / (key + ".json")).read_bytes())


def inspect(root, review_sha):
    edition, report = read(root, "edition"), read(root, "review")
    require(
        digest(report) == review_sha and verify_files(root) == report["binding"],
        "broken chain",
    )
    for name, field in [("first", "freeze"), ("requests", "inputs")]:
        require(
            digest((root / (name + ".json")).read_bytes()) == report[field],
            "changed evidence",
        )
    return edition, report


def profile(root, review_sha):
    edition, _report = inspect(root, review_sha)
    req = read(root, "requests")
    items = {m["id"]: m for m in edition["questions"] + edition["mc"]}
    args = [
        {
            "text": q["student_text"]
            .split("Independent practice paper", 1)[-1]
            .split(" marks ", 1)[-1],
            "marks": q["marks"],
            "has_plot": q["has_figure"],
            "is_mc": bool(q["options"]),
            "sub_part_count": max(1, len(q["parts"])),
        }
        for q in req.values()
    ]
    vectors = service("features", args)
    evidence = {}
    for (uid, q), v in zip(req.items(), vectors, strict=True):
        item = items[uid]
        fam = item["family"]
        if fam in (
            "sample",
            "variance",
            "normal",
            "independent",
            "binomial",
            "conditional",
            "density",
            "distribution",
            "probability",
        ):
            area = "Data analysis, probability and statistics"
        elif fam in (
            "slope",
            "normal line",
            "integral",
            "average",
            "calculus",
            "motion",
            "geometry",
        ):
            area = "Calculus"
        elif fam in ("log", "iteration", "parameter", "vertex"):
            area = "Algebra, number and structure"
        else:
            area = "Functions, relations and graphs"
        procedure = [p["marks"] for p in q["parts"]] or [1]
        pattern = re.sub(r"\d+", "N", args[len(evidence)]["text"])
        structure = {
            "family": fam,
            "marks": procedure,
            "visual": q["has_figure"],
            "operation": item.get("task", {}).get("op"),
            "option_count": len(q["options"]),
        }
        evidence[uid] = {
            "structure": structure,
            "words": pattern,
            "area": area,
            "complexity_features": v,
            "observed": None,
            "teacher": None,
            "discrimination": None,
            "prediction": None,
            "time_budget_minutes": 1.5 * q["marks"],
        }
    return evidence


def export(folder):
    prepare()
    base = HOME / folder
    destination = base / "review-pack"
    destination.mkdir(exist_ok=False)
    history = []
    summary = []
    for row in read(base, "summary"):
        root = base / str(row["seed"])
        if row.get("error"):
            summary.append(row)
            continue
        data, report = inspect(root, row["report"])
        profile_data = profile(root, row["report"])
        for i in (1, 2):
            packet = migrate(data, report, i)
            put(destination / f"{row['seed']}-{i}.json", packet.model_dump())
        for q in profile_data.values():
            prior = [
                t
                for t in history
                if t["structure"]["family"] == q["structure"]["family"]
            ]
            q["same_structure"] = sum(q["structure"] == p["structure"] for p in prior)
            q["closest_normalised"] = max(
                (
                    SequenceMatcher(
                        None, q["words"], t["words"], autojunk=False
                    ).ratio()
                    for t in prior
                ),
                default=0,
            )
        history.extend(profile_data.values())
        put(destination / f"{row['seed']}-features.json", profile_data)
        summary.append(
            {
                "seed": row["seed"],
                "same": sum(v["same_structure"] > 0 for v in profile_data.values()),
                "near": sum(
                    v["closest_normalised"] > 0.9 for v in profile_data.values()
                ),
                "areas": dict(Counter(q["area"] for q in profile_data.values())),
                "first": Counter(
                    r.get("solve_result", {}).get("overall_status", "unavailable")
                    for r in read(root, "first")
                ),
            }
        )
    put(destination / "summary.json", summary)
    print(summary)


if __name__ == "__main__":
    import sys

    export(sys.argv[1])

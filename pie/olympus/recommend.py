"""Optional recommendation channel, separate from the frozen conformance reference."""

import importlib.util
import os

from engines import HERE, HOME, LIVE, QUAL, require, run

PIN = QUAL["titan"] if LIVE else "289f67e351a1ec3c037f9f76fa8128d77ffd6078"
VERSION = QUAL["data"] if LIVE else "tki-a9e80586751da787"


def client():
    require(not os.environ.get("TITAN_KI_DATA"), "no data override")
    src = run(["git", "show", PIN + ":titan_ki/client.py"])
    path = HOME / ("client-" + PIN + ".py")
    if not path.exists():
        with path.open("xb") as f:
            f.write(src)
    require(path.read_bytes() == src, "client mismatch")
    spec = importlib.util.spec_from_file_location("titan_pinned", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TitanKI(
        repo=HERE.parents[1],
        commit=PIN,
        data_version=VERSION,
        cache=HOME / "tki-advice",
    )


def suggestions(exclude=()):
    c = client()
    data = {}
    for exam in ("1", "2"):
        env = c.call(
            "suggest_question_structures",
            {
                "subject": "MM",
                "exam": exam,
                "source_stratum": "vcaa_official",
                "curriculum_era": "sd2023",
                "exclude_combination_ids": list(exclude),
                "n": 35,
            },
        )
        require(
            env["data_class"] == "real_derived"
            and env["data_version"] == VERSION
            and env["read_only"],
            "advice mismatch",
        )
        rows = []
        for item in env["result"]["suggestions"]:
            for st in item["structures"]:
                rows.append(
                    {
                        "id": item["combination_id"],
                        "objects": item["math_objects"],
                        "figure": item["figure"],
                        "dependency": st["dependency_types"],
                        "marks": [p.get("marks") for p in st["part_sequence"]],
                    }
                )
        data[exam] = rows
    return {"commit": PIN, "version": VERSION, "examples": data}


def allocate(weights, rng):
    # Apportion the full-paper prior to 20 items, retaining distinct topic families.
    raw = [
        20
        * weights[f"VCE.MM.U34.AOS{i}"]["mean"]
        / sum(t["mean"] for t in weights.values())
        for i in range(1, 5)
    ]
    counts = list(map(int, raw))
    for i in sorted(range(4), key=lambda i: counts[i] - raw[i])[: 20 - sum(counts)]:
        counts[i] += 1
    f, a, c, p = counts
    keep = {"period", "shift", "inverse", "sample"}
    keep.update(rng.sample(["log", "parameter", "iteration", "vertex"], a))
    keep.update(
        rng.sample(
            ["variance", "normal", "binomial", "independent", "density", "conditional"],
            p - 1,
        )
    )
    keep.update(
        rng.sample(["slope", "secant", "average", "integral", "normal line"], 4)
    )
    ops = ["evaluate"] * (f - 3) + rng.choices(
        ["tangent_gradient", "average_value", "definite_integral"], k=c - 4
    )
    rng.shuffle(ops)
    require(len(keep) + len(ops) == 20, "unsupported allocation")
    return keep, ops


def align(advice, visual):
    # Keep only suggestions supported by the calibration model and its available evidence.
    core = {"derivative", "antiderivative_integral", "polynomial"}
    rows = [
        s
        for s in advice["examples"]["2"]
        if s["figure"] == visual and core <= set(s["objects"]) and s["dependency"]
    ]
    require(bool(rows), "no compatible structure")
    return min(
        rows, key=lambda s: (len(set(s["objects"]) - core), abs(len(s["marks"]) - 5))
    )

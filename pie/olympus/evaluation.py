"""Post-freeze measurements. No student results or claims of calibrated difficulty."""

import importlib.util
import json
import re
from collections import Counter
from difflib import SequenceMatcher

from engines import BRIDGE, HOME, digest, require, run
from knowledge import PROTOCOL, connect, query
from press import put


def read(p):
    return json.loads(p.read_bytes())


def fit():
    path = HOME / "ki-ridge-f7cced1.py"
    src = run(
        ["git", "show", BRIDGE + ":engine/benchmarks/bench_titan_ki_loyo_difficulty.py"]
    )
    if not path.exists():
        with path.open("xb") as f:
            f.write(src)
    require(path.read_bytes() == src, "benchmark drift")
    spec = importlib.util.spec_from_file_location("ki_bench", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    response = query(connect(), "get_difficulty_evidence", subject="MM", limit=1000)[
        "result"
    ]
    training = []
    for r in response["items"]:
        y = r.get("observed_facility")
        f = r.get("features") or {}
        if (
            r["year"] < 2023
            or r["link"] != "exact"
            or not isinstance(y, (int, float))
            or not 0 <= y <= 1
            or not f.get("area_of_study")
            or not r.get("max_mark")
        ):
            continue
        training.append(
            {
                "year": r["year"],
                "target": y,
                "area": f["area_of_study"],
                "exam": str(r["exam"]),
                "marks": r["max_mark"],
                "mc": f["question_type"] == "multiple choice",
                "visual": f["has_figure"],
            }
        )

    def features(r):
        return [
            1.0,
            float(r["exam"] == "2"),
            float(r["mc"]),
            float(bool(r["visual"])),
            float(r["marks"]),
            *[float(r["area"] == "VCE.MM.U34.AOS" + a) for a in "1234"],
        ]

    score, years = module._run_loyo(training, features)
    benchmark, _ = module._run_loyo(training, lambda r: [1.0])
    validation = {
        "source": PROTOCOL["data"],
        "available": response["total_items"],
        "training": len(training),
        "year_holdout": years,
        "metrics": score,
        "mean_only": benchmark,
    }

    def predict(items):
        train, trial = module._standardize_fold(
            [features(r) for r in training], [features(r) for r in items]
        )
        weights = module._solve_ridge(train, [r["target"] for r in training])
        scores = [
            min(0.95, max(0.05, sum(a * b for a, b in zip(row, weights, strict=True))))
            for row in trial
        ]
        return round(
            sum(r["marks"] * s for r, s in zip(items, scores, strict=True))
            / sum(r["marks"] for r in items),
            4,
        )

    return validation, predict


def analyse(base):
    stats, predict = fit()
    arms = {}
    for arm in "ABC":
        earlier = []
        normalized = []
        rows = []
        for seed in PROTOCOL["seeds"]:
            root = base / arm / str(seed)
            result = read(root / "result.json")
            require("error" not in result, "incomplete")
            tasks = read(root / "requests.json")
            plans = read(root / "patterns.json")
            groups = Counter()
            forecasts = {}
            for n in (1, 2):
                structure = read(root / f"structure-{n}.json")
                samples = []
                for q in structure["items"]:
                    for p in q["parts"] or [q]:
                        groups[p["area_of_study"]] += p["marks"]
                        samples.append(
                            {
                                "marks": p["marks"],
                                "exam": str(n),
                                "visual": q["has_figure"],
                                "mc": not q["parts"],
                                "area": p["area_of_study"],
                            }
                        )
                forecasts[str(n)] = predict(samples)
            require(sum(groups.values()) == 120, "missing marks")
            templates = []
            texts = []
            for k, t in tasks.items():
                f, _areas, marks, visual, op, _ = plans[k]
                templates.append(digest([f, marks, visual, op, len(t["options"])]))
                body = t["student_text"].split("drawn to scale.")[-1]
                texts.append(re.sub(r"\d+", "N", body))
            near = sum(
                any(
                    SequenceMatcher(None, t, p, autojunk=False).ratio() > 0.9
                    for p in normalized
                    if abs(len(t) - len(p)) < 0.25 * len(t)
                )
                for t in texts
            )
            figures = [
                t["visual_evidence"] for t in tasks.values() if t["visual_evidence"]
            ]
            summary = {
                "seed": seed,
                "legacy_repeat": sum(t in earlier for t in templates),
                "near_text": near,
                "areas": dict(groups),
                "predicted_facility": forecasts,
                "observed": None,
                "discrimination": None,
                "figures": [
                    len(t.get("points", [])) or len(t["discrete_table"])
                    for t in figures
                ],
                "claims": result["written"],
                "similarity": result["similarity"],
            }
            earlier.extend(templates)
            normalized.extend(texts)
            rows.append(summary)
        arms[arm] = rows
    out = {"model": stats, "arms": arms}
    put(base / "secondary.json", out)
    return out


if __name__ == "__main__":
    print(analyse(HOME / "KI-01"))

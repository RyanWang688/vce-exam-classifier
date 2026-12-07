"""Prometheus protocols, independent coverage accounting, and research ladders."""

from collections import Counter
from itertools import accumulate
import json
from pathlib import Path

from .construction import construct, plan
from .model import OutsideScope, Request
from .verification import review


# These are intended research bands, never teacher-calibrated difficulty scores.
BANDS = (1, 3, 5, 7, 9, 10)
LADDERS = {
    "Domain-preserving composition": ("compose", "domain", "roots", "sign", "range", "parameter"),
    "Find and interpret extreme values": ("derivative", "stationary", "extrema", "range", "tangent", "parameter"),
    "Accumulate signed and geometric quantities": ("integral", "roots", "sign", "partition", "area", "balance"),
    "Characterise the preimages of a target": ("roots", "compose", "sign", "stationary", "range", "parameter"),
    "Interpret and control a rate model": ("derivative", "tangent", "integral", "stationary", "area", "balance"),
    "Reason about a binomial distribution": ("weights", "probability", "conditional", "variance", "conditional-variance", "threshold"),
}
DECISIONS = {
    "domain": "admissibility",
    "roots": "complete root set",
    "sign": "sign partition",
    "stationary": "interior critical points",
    "extrema": "endpoint comparison",
    "parameter": "parameter bands and equality boundaries",
    "area": "separate signed contributions",
    "balance": "inverse accumulation",
    "conditional": "conditioned sample space",
    "conditional-variance": "conditional moments",
    "threshold": "minimal discrete threshold",
}


def ladder_requests():
    for i, (title, goals) in enumerate(LADDERS.items()):
        for band, stage in zip(BANDS, accumulate((goal,) for goal in goals)):
            yield title, band, Request(stage, 1000+i, alternatives=2 if "parameter" in stage else 0)


def advanced_requests():
    known = set()
    for i, (title, goals) in enumerate(LADDERS.items()):
        accepted = 0
        for j in range(100):
            spec = Request(goals, 1729+i*1009+j*41, 3, 2 if "parameter" in goals else 0)
            item = construct(spec)
            if item.digest not in known:
                known.add(item.digest)
                yield title, spec
                accepted += 1
            if accepted == 10:
                break
        else:
            raise OutsideScope("The advanced exploration could not find ten distinct student copies.")


def demand_signature(solution):
    return tuple(DECISIONS[step.operation] for step in solution.steps if step.operation in DECISIONS)


def c1_metrics(path):
    benchmark = json.loads(Path(path).read_text(encoding="utf-8"))
    if benchmark["protocol"] != "PROMETHEUS-C1":
        raise ValueError("Unexpected evaluation protocol.")
    results = {}
    failures = Counter()
    structures = set()
    for case in benchmark["cases"]:
        group = results.setdefault(case["group"], Counter())
        group["requests"] += 1
        request = Request(tuple(case["goals"]), case["seed"], case["min_steps"], case["alternatives"])
        try:
            plan(request)
        except OutsideScope as exc:
            failures[str(exc)] += 1
            continue
        group["planner_supported"] += 1
        item = construct(request)
        group["constructed"] += 1
        result = review(item, item.text)
        group["semantics"] += result.semantics == "EQUIVALENT"
        if result.mathematics != "LOCALLY VERIFIED":
            failures[result.reason] += 1
            continue
        group["math"] += 1
        inferred = result.solution.problem.graph
        if set(request.goals) <= set(inferred.operations) and inferred.depth >= request.min_steps and (
            request.alternatives < 2 or "parameter" in inferred.operations
        ):
            group["engineering_delivery"] += 1
            structures.add(tuple((part.operation, part.uses) for part in inferred.parts))
    return {
        "protocol": benchmark["protocol"],
        "by_request_group": {name: dict(counts) for name, counts in results.items()},
        "engineering_structures": len(structures),
        "failure_reasons": dict(failures),
        "teacher_approved": 0,
        "production": "HOLD",
    }

"""Synthetic response policies. No learner inference or hidden generator input."""

from collections import Counter

from .inquiry import solve


def predictions(d, facts, target):
    r = solve(d, facts, target)
    if r["state"] == "conflict":
        raise ValueError("Inconsistent evidence")
    value = r["base"]["target"]
    result = {
        "justify": value if r["state"] == "unique" else "insufficient",
        "complete": value if r["rank"] == d + 1 else "insufficient",
        "free_zero": value,
    }
    for x in (0, 1):
        constrained = solve(d, [*facts, (f"f({x})", 0)], target)
        result[f"assume_zero_at_{x}"] = constrained.get("base", r["base"])["target"]
    return result


def propose(d, facts, target, answer):
    active = [
        name for name, value in predictions(d, facts, target).items() if value == answer
    ]
    if len(active) < 2:
        return {"compatible": active, "action": "review working"}

    def score(goal):
        table = predictions(d, facts, goal)
        possible = {k: table[k] for k in active}
        return {
            "goal": goal,
            "worst": max(Counter(possible.values()).values()),
            "predictions": possible,
        }

    goals = [f"{op}({x})" for x in (-2, -1, 0, 1, 2) for op in ("f", "f'")] + [
        "I(-2, 2)"
    ]
    candidates = [
        score(goal) for goal in goals if goal != target and goal not in dict(facts)
    ]
    best = min(candidates, key=lambda r: r["worst"])
    if best["worst"] == len(active):
        return {"compatible": active, "action": "review working"}
    return {
        "compatible": active,
        "action": f"Using only the original facts, is {best['goal']} determined? Give its value or two counterexamples.",
        "repeat": score(target)["worst"],
        "first": candidates[0]["worst"],
        "selected": best,
        "certificate": solve(d, facts, best["goal"]),
    }


def reduce_evidence(d, facts, record):
    # Change the null space, retain policies compatible with the FIRST response.
    active = record["compatible"]
    goal = record["selected"]["goal"]

    def trial(i):
        remaining = facts[:i] + facts[i + 1 :]
        table = predictions(d, remaining, goal)
        return {
            "removed": facts[i],
            "worst": max(Counter(table[k] for k in active).values()),
            "predictions": {k: table[k] for k in active},
            "certificate": solve(d, remaining, goal),
        }

    return min(
        [
            {"removed": None, "worst": record["selected"]["worst"]},
            *(trial(i) for i in range(len(facts))),
        ],
        key=lambda t: t["worst"],
    )

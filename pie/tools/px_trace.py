"""Internal simulated responses, drawn from the previous visible-page study."""

import json
from collections import Counter
from fractions import Fraction
from math import prod
from pathlib import Path

from vce_pie.oracle.trace_space import infer, orbit, subtotal, weights


def study():
    jobs = json.loads(Path("docs/pie/reports/PX-design.json").read_text())["rows"]
    rows = []
    for i, j in enumerate(jobs, 1):
        design = j["inverse"]
        if design["state"] != "survives":
            continue
        k, replace = j["k"], j["replace"]
        counts = design["models"][0]
        answer = str(Fraction(design["values"][2], design["den"]))
        op, key = design["actions"][2].split(" = ")

        def simulate(word, op=op, key=key):
            x = list(map(int, word))
            return {"S": sum(x), "P": prod(x), "R": max(x) - min(x)}[op] == int(key)

        observed = []
        history = []
        while True:
            r = infer(counts, k, replace, answer, observed)
            history.append(r)
            if not r["candidates"]:
                raise ArithmeticError("Lost a consistent event")
            if r["candidates"] == 1:
                break
            w = r["ask"]
            observed.append((w, simulate(w)))
        args = (counts, k, replace, answer)
        splits = {b: subtotal(*args, b) for b in "123"}
        if any(
            sum(group.values()) != history[0]["candidates"] for group in splits.values()
        ):
            raise ArithmeticError("Broken partition")
        branch = min(splits, key=lambda b: max(splits[b].values()))
        masses = weights(counts, k, replace)
        written = sum(
            v
            for word, v in masses.items()
            if word.startswith(branch) and simulate(word)
        )
        rows.append(
            {
                "id": i,
                "orbit": orbit(k, design["actions"]),
                "k": k,
                "replace": replace,
                "counts": counts,
                "answer": answer,
                "observed": observed,
                "branch": branch,
                "subtotal": written,
                "left": splits[branch][written],
                "outcomes": len(splits[branch]),
                "worst": max(splits[branch].values()),
                "history": history,
            }
        )
    ambiguous = [r for r in rows if r["observed"]]
    return {
        "total": len(jobs),
        "subtotal_better": sum(
            r["worst"] < max(r["history"][0]["split"]) for r in ambiguous
        ),
        "subtotal_unique": sum(r["left"] == 1 for r in ambiguous),
        "membership_unique": sum(len(r["observed"]) == 1 for r in ambiguous),
        "tested": len(rows),
        "ambiguous": len(ambiguous),
        "better": sum(
            max(r["history"][0]["split"]) < r["history"][0]["first"] for r in ambiguous
        ),
        "questions": Counter(len(r["observed"]) for r in rows),
        "distinct_actions": len(
            {
                tuple(j["inverse"]["actions"])
                for j in jobs
                if j["inverse"]["state"] == "survives"
            }
        ),
        "mechanisms": len({(r["k"], r["replace"], r["orbit"]) for r in rows}),
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(study(), indent=2))

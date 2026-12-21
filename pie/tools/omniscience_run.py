"""Aggregate only. No learned lexical state, words or question locators leave memory."""

import json
from time import perf_counter, process_time

from vce_pie.oracle.exam_learning import (
    VERSION,
    authorised,
    dataset,
    experiment,
    fingerprint,
)


def run():
    start = perf_counter()
    cpu = process_time()
    client = authorised()
    training, a = dataset(client, False)
    evaluation, b = dataset(client, True)
    if (
        len(a) != 20
        or len(b) != 16
        or set(a) & set(b)
        or fingerprint(a)
        != "c273f4d69863486ef61b35f71e37ffb54ddc132fb390787bd6c07c43d213743d"
    ):
        raise ValueError("Population drift")
    metrics, gains = experiment(training, evaluation)
    wins = sum(d > 0 for d in gains)
    passed = wins * 2 > len(gains) and all(
        metrics["full"]["all"]["brier"] < metrics[k]["all"]["brier"]
        for k in ("form", "position", "shuffled")
    )

    def stats(ids, rows):
        return {
            "papers": len(ids),
            "digest": fingerprint(ids),
            "zero": len(set(ids) - {r.source for r in rows}),
            "tasks": len(rows),
        }

    return {
        "version": VERSION,
        "training": stats(a, training),
        "evaluation": stats(b, evaluation),
        "metrics": metrics,
        "winning_papers": wins,
        "eligible_papers": len(gains),
        "worst_gain": min(gains),
        "mean_paper_gain": sum(gains) / len(gains),
        "primary_pass": passed,
        "seconds": round(perf_counter() - start, 3),
        "cpu": round(process_time() - cpu, 3),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

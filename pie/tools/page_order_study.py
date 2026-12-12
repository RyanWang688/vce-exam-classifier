"""Exploratory follow-up, same disclosed CC1 split. No promotion by test score."""

import json
from collections import Counter

from vce_pie.oracle.exam_learning import authorised, dataset, shuffled
from vce_pie.oracle.page_order import fit_order, pages, rank_scores


def run():
    c = authorised()
    train, _ = dataset(c, False)
    test, _ = dataset(c, True)
    models = {
        "joint": fit_order(train),
        "sequence": fit_order(train, language=False),
        "lexical": fit_order(train, sequence=False),
        "shuffle": fit_order(shuffled(train)),
    }
    stats = Counter()
    for group in pages(test):
        target = {i for i, r in enumerate(group) if r.marks > 1}
        k = len(target)
        if not 0 < k < len(group):
            continue
        stats["pages"] += 1
        tail = set(range(len(group) - k, len(group)))
        stats["last_exact"] += int(tail == target)
        for key, m in models.items():
            scores = rank_scores(group, m)
            top = set(
                sorted(range(len(group)), key=lambda i, s=scores: s[i], reverse=True)[
                    :k
                ]
            )
            stats[key + "_exact"] += int(top == target)
            stats[key + "_right_slots"] += len(top & target)
            stats[key + "_rescued"] += int(top == target and tail != target)
            stats[key + "_lost"] += int(top != target and tail == target)
    return stats


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

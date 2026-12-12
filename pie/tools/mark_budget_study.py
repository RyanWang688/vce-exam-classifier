"""Post hoc allocation test on the already disclosed temporal Dev slice."""

import json
from collections import Counter, defaultdict
from math import comb

from vce_pie.oracle.exam_learning import authorised, dataset, fit, shuffled


def run():
    c = authorised()
    train, _ = dataset(c, False)
    test, _ = dataset(c, True)
    models = {key: fit(train, key) for key in ("full", "position", "words")}
    models["shuffled"] = fit(shuffled(train))
    known = {t.words for t in train}
    groups = defaultdict(list)
    for t in test:
        groups[t.source, t.page].append(t)

    def evaluate(novel):
        result = Counter()
        for rows in groups.values():
            if novel and any(r.words in known for r in rows):
                result["exact_word_sequence_overlap_pages"] += 1
                continue
            n = len(rows)
            target = {i for i, t in enumerate(rows) if t.marks > 1}
            k = len(target)
            if not 0 < k < n:
                result["no_choice_pages"] += 1
                continue
            result["pages"] += 1
            result["tasks"] += n
            result["slots"] += k
            result["expected_random_exact"] += 1 / comb(n, k)
            order = {"last": list(reversed(range(n))), "first": list(range(n))}
            for name, m in models.items():
                order[name] = sorted(
                    range(n),
                    key=lambda i, m=m, rows=rows: m.predict(rows[i]),
                    reverse=True,
                )
            for name, indices in order.items():
                chosen = set(indices[:k])
                result[name + "_exact"] += int(chosen == target)
                result[name + "_right_slots"] += len(chosen & target)
        return result

    return {"all_pages": evaluate(False), "no_exact_prompt_match": evaluate(True)}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

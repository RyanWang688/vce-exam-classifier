"""CC1 authoring only. Aggregate co-occurring mathematical objects within extracted tasks."""

from collections import Counter
from itertools import combinations

from vce_pie.oracle.exam_learning import authorised, extract

CUES = {
    "slope": "tangent gradient derivative stationary normal",
    "value": "point points passes intersects intersection coordinates value values",
    "integral": "area integral antidifferentiation antiderivative average",
    "event": "probability likely chance",
    "map": "function functions domain range graph inverse",
}


def fit():
    client = authorised()
    counts = [Counter(), Counter()]
    for row in client.catalog():
        out = counts[int(row["year"] > 2021)]
        for task in extract(client.read(row["sha"]), str(row["exam"]), row["sha"]):
            labels = [
                tag
                for tag, words in CUES.items()
                if set(words.split()).intersection(task.words)
            ]
            out["tasks"] += 1
            # Explicit inverse cardinality requests. Keep counts, never text or identifiers.
            if {"value", "values", "range"}.intersection(task.words):
                for j, word in enumerate(task.words):
                    if word in {
                        "solutions",
                        "solution",
                        "roots",
                        "intersections",
                        "points",
                    }:
                        window = task.words[max(0, j - 3) : j]
                        if (
                            "distinct" in window
                            or "exactly" in window
                            or "only" in window
                            or word != "points"
                        ):
                            nums = [
                                w
                                for w in window
                                if w
                                in (
                                    "one",
                                    "two",
                                    "three",
                                    "four",
                                    "five",
                                    "six",
                                    "unique",
                                    "single",
                                )
                            ]
                            if len(nums) == 1:
                                out["inverse count " + nums[0]] += 1
            out.update(labels)
            out.update("-".join(sorted(pair)) for pair in combinations(labels, 2))
    return list(map(dict, counts))


if __name__ == "__main__":
    print(fit())

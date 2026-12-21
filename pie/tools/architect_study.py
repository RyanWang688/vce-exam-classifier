"""Learn task sequencing only at author time. No raw content or document identifiers exported."""

import json
from collections import Counter

from vce_pie.oracle.exam_learning import authorised, extract


def intent(words):
    w = set(words)
    if w.intersection({"hence", "using", "previous", "therefore"}):
        return "link"
    if w.intersection({"justify", "explain", "show", "verify", "why", "prove"}):
        return "reason"
    if w.intersection({"state", "write", "sketch", "draw", "label", "identify"}):
        return "read"
    return "compute"


def fit():
    client = authorised()
    train = Counter()
    test = Counter()
    for r in client.catalog():
        last = None
        form = str(r["exam"])
        for q in extract(client.read(r["sha"]), form, r["sha"]):
            kind = intent(q.words)
            if q.early:
                last = None
            if last and q.page - last[0] <= 1:
                key = " ".join([form, last[1], kind])
                (train if r["year"] <= 2021 else test)[key] += 1
            last = q.page, kind
    # Adjacent extracted parts are a proxy. No true question boundary annotation.
    print(json.dumps(dict(sorted(train.items()))))
    from math import log

    for form in ["1", "2"]:
        for depth in [0, 1]:
            loss = 0
            n = 0
            for k, v in test.items():
                f, prev, y = k.split()
                if f != form:
                    continue
                ids = [
                    z
                    for z in train
                    if z.split()[0] == form and (not depth or z.split()[1] == prev)
                ]
                loss -= v * log(
                    (1 + sum(train[z] for z in ids if z.split()[2] == y))
                    / (4 + sum(train[z] for z in ids))
                )
                n += v
            print(form, depth, n, round(loss / n, 5))


if __name__ == "__main__":
    fit()

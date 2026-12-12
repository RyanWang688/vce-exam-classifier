"""Within-page contrasts. Train on competing steps, conditioning out the page intercept."""

from collections import Counter, defaultdict
from itertools import product

from .exam_learning import features, logistic


def pages(rows):
    out = defaultdict(list)
    for r in rows:
        out[r.source, r.page].append(r)
    return list(out.values())


def fields(t, i, n):
    z = {f: 1 for f in features(t) if not f.startswith(("exam", "early", "late"))}
    z.update(rank=i / (n - 1), first=int(i == 0), last=int(i == n - 1))
    return z


def fit_order(rows, sequence=True, language=True):
    freq = Counter(f for r in rows for f in features(r))
    pairs = []
    for sheet in pages(rows):
        if len(sheet) < 2:
            continue
        items = [fields(t, i, len(sheet)) for i, t in enumerate(sheet)]
        for a, b in product(range(len(sheet)), repeat=2):
            if sheet[a].marks <= 1 or sheet[b].marks != 1:
                continue
            keys = [
                k
                for k in sorted(items[a].keys() | items[b].keys())
                if (sequence and k in ("rank", "first", "last"))
                or (language and freq[k] >= 5)
            ]
            delta = {k: items[a].get(k, 0) - items[b].get(k, 0) for k in keys}
            pairs.append({k: v for k, v in delta.items() if v})
    if not pairs:
        raise ValueError("No within-page contrasts")
    coeff = Counter()
    for _ in range(160):
        gradient = Counter()
        for pair in pairs:
            residual = logistic(-sum(v * coeff[k] for k, v in pair.items()))
            for k, x in pair.items():
                gradient[k] += residual * x
        for k, g in gradient.items():
            coeff[k] += 0.5 * (g - 2 * coeff[k]) / len(pairs)
    return dict(coeff)


def rank_scores(sheet, coeff):
    return [
        sum(x * coeff.get(k, 0) for k, x in fields(t, i, len(sheet)).items())
        for i, t in enumerate(sheet)
    ]

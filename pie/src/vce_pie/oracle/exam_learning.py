"""Learn from approved student pages. All lexical state stays in memory."""

import json
import math
import random
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

VERSION = "cc1-d7190edc0269-40731c7fc171"
GATE = Path("D:/workshop/vce-corpus.cmd")


def authorised():
    raw = subprocess.check_output([str(GATE), "ATHENA", "verify"], timeout=90)
    expected = {
        "role": "ATHENA",
        "version": VERSION,
        "available": 36,
        "verified_bytes": 28840670,
    }
    if json.loads(raw) != expected:
        raise PermissionError("Unexpected CC1 status")
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "cc1_reader", GATE.parent / "vce-central/bin/access.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.project("ATHENA")


def tokens(text):
    return tuple(re.findall("[a-z]{3,}", text.lower()))


@dataclass(frozen=True)
class Task:
    form: str
    early: bool
    words: tuple
    marks: int
    source: str
    page: int


def extract(data, form, source):
    """Use only explicit alphabetic or Roman subparts with one right-margin mark."""
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            spans = [
                (s["origin"][1], s["origin"][0], s["text"].strip())
                for b in page.get_text("dict", flags=0)["blocks"]
                for line in b.get("lines", [])
                for s in line["spans"]
                if s["text"].strip()
            ]
            edges = sorted(
                (y, x, t)
                for y, x, t in spans
                if (
                    x < 99
                    and (re.fullmatch(r"[a-h]\.", t) or re.match(r"Question\s+\d+", t))
                )
                or (56 <= x < 123 and re.fullmatch(r"i{1,3}\.|iv\.|v\.", t))
            )
            letter = None
            for j, (y, x, t) in enumerate(edges):
                if t.startswith("Question"):
                    letter = None
                    continue
                if re.fullmatch(r"[a-h]\.", t):
                    letter = t
                end = edges[j + 1][0] if j + 1 < len(edges) else page.rect.height - 25
                if end - y < 6:
                    continue
                region = [(v, u, w) for v, u, w in spans if y - 3 <= v < end - 3]
                marks = [
                    int(w[0])
                    for v, u, w in region
                    if u > 430 and re.fullmatch(r"[1-9]\s*marks?", w)
                ]
                if len(marks) != 1:
                    continue
                # Read the prompt only through the last line of the mark. Drop response space, headers and numeric tokens.
                stop = next(
                    v
                    for v, u, w in region
                    if u > 430 and re.fullmatch(r"[1-9]\s*marks?", w)
                )
                body = " ".join(
                    w
                    for v, u, w in sorted(region)
                    if v <= stop + 3
                    and u < 430
                    and not re.search(r"(?i)\bmarks?\b|SECTION|continued|turn over", w)
                )
                words = tokens(body)
                if not words or any(w in words for w in ("mark", "marks")):
                    continue
                yield Task(
                    form,
                    letter == "a." or (letter is None and t == "i."),
                    words,
                    marks[0],
                    source,
                    page.number + 1,
                )


def dataset(client, later):
    rows = []
    papers = []
    for r in sorted(client.catalog(), key=lambda x: x["sha"]):
        if (r["year"] > 2021) != later:
            continue
        h = r["sha"]
        papers.append(h)
        rows.extend(extract(client.read(h), str(r["exam"]), h))
    return rows, papers


def features(t):
    yield "exam" + t.form
    yield "early" if t.early else "late"
    yield "length" + str(min(4, int(math.log2(len(t.words)))))
    yield from sorted({"word_" + w for w in t.words})
    yield from sorted({"pair_" + a + "_" + b for a, b in zip(t.words, t.words[1:])})


def logistic(x):
    return 1 / (1 + math.exp(-max(-30, min(30, x))))


@dataclass
class Model:
    bias: float
    weights: dict

    def predict(self, t):
        return logistic(self.bias + sum(self.weights.get(k, 0) for k in features(t)))


def fit(rows, mode="full"):
    if not rows:
        raise ValueError("No usable training evidence")

    def keep(f):
        if mode == "form":
            return f.startswith("exam")
        if mode == "position":
            return not f.startswith(("word_", "pair_"))
        if mode == "words":
            return f.startswith(("word_", "pair_", "exam"))
        return True

    xs = [tuple(k for k in features(t) if keep(k)) for t in rows]
    freq = Counter(k for x in xs for k in x)
    xs = [tuple(k for k in x if freq[k] >= 5) for x in xs]
    weights = dict.fromkeys(sorted(k for k, n in freq.items() if n >= 5), 0.0)
    bias = 0.0
    for _ in range(250):
        grad = Counter()
        err = 0.0
        for t, x in zip(rows, xs, strict=True):
            delta = (t.marks > 1) - logistic(bias + sum(weights[k] for k in x))
            err += delta
            for k in x:
                grad[k] += delta
        bias += 0.45 * err / len(rows)
        for k in weights:
            weights[k] += 0.45 * (grad[k] - 2 * weights[k]) / len(rows)
    return Model(bias, weights)


def shuffled(rows):
    from dataclasses import replace

    rng = random.Random(1031)
    bag = {}
    for r in rows:
        bag.setdefault(r.source, []).append(r.marks)
    for ys in bag.values():
        rng.shuffle(ys)
    return [replace(r, marks=bag[r.source].pop()) for r in rows]


def scores(rows, pred):
    p = list(pred)
    y = [int(t.marks > 1) for t in rows]
    if not y:
        return {"n": 0}
    return {
        "n": len(y),
        "multi": sum(y),
        "brier": sum((a - b) ** 2 for a, b in zip(y, p, strict=True)) / len(y),
        "correct": sum((b >= 0.5) == a for a, b in zip(y, p, strict=True)),
    }


def experiment(train, test):
    models = {m: fit(train, m) for m in ("form", "position", "words", "full")}
    models["shuffled"] = fit(shuffled(train))

    def nearest(t):
        s = set(t.words)
        best = max(
            train,
            key=lambda other: (
                len(s.intersection(other.words)) / len(s.union(other.words)),
                other.form == t.form,
            ),
        )
        return 0.75 if best.marks > 1 else 0.25

    metrics = {}
    for name, fn in [
        *((k, v.predict) for k, v in models.items()),
        ("nearest", nearest),
        ("neutral", lambda _: 0.5),
    ]:
        metrics[name] = {}
        for form in ("all", "1", "2"):
            sub = [r for r in test if form == "all" or r.form == form]
            metrics[name][form] = scores(sub, map(fn, sub))
    gains = []
    for h in sorted({t.source for t in test}):
        sub = [t for t in test if t.source == h]
        gains.append(
            scores(sub, map(models["position"].predict, sub))["brier"]
            - scores(sub, map(models["full"].predict, sub))["brier"]
        )
    return metrics, gains


def fingerprint(ids):
    return sha256("\n".join(sorted(ids)).encode()).hexdigest()


@lru_cache(maxsize=1)
def _fit_release():
    train, ids = dataset(authorised(), False)
    key = fingerprint(ids)
    if (
        key != "c273f4d69863486ef61b35f71e37ffb54ddc132fb390787bd6c07c43d213743d"
        or len(train) != 400
    ):
        raise ValueError("Unexpected training population")
    return fit(train), key


def trained():
    try:
        if _fit_release.cache_info().currsize:
            authorised()
        return _fit_release()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("CC1 版本、权限或学习样本校验未通过，已停止生成。") from exc

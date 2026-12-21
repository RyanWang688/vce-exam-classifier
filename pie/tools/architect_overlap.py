"""CC1 development screen only. No text, neighbours, identifiers or per-source results leave memory."""

from collections import Counter

from architect_study import intent
from vce_pie.oracle.architect import PRIOR, stem, tasks
from vce_pie.oracle.architect_books import full
from vce_pie.oracle.exam_learning import authorised, extract, tokens
from vce_pie.oracle.mixture_design import exercise

# Deliberately coarse. An overlap flags a mechanism to inspect, never plagiarism.
CUES = [
    {"speed", "velocity", "particle", "acceleration"},
    {"distance", "displacement", "travelled", "travels"},
    {"direction", "changes", "reverse", "rest", "stationary"},
    {"range", "maximum", "minimum", "furthest", "least"},
    {"probability", "given", "conditional", "random"},
    {"distribution", "mean", "expected", "standard"},
    {"fraction", "percentage", "proportion", "percent"},
    {"times", "solutions", "number", "exactly"},
    {"values", "possible", "interval", "all"},
    {"graph", "shown", "diagram", "sketch", "marked"},
    {"claim", "explain", "justify", "reason", "show"},
    {"integral", "area", "enclosed", "bounded"},
]


def signals(words):
    return frozenset(i for i, g in enumerate(CUES) if g.intersection(words))


def grams(words):
    return set(zip(words, words[1:], words[2:], words[3:], words[4:]))


def screen():
    # Read only generated prompts, not answers or blueprint labels.
    candidates = []
    for target in ("level", "offset"):
        _, plans, mix = full(target, 2027)
        for a in plans:
            atoms = {t.name: t.part for t in tasks(a.w)}
            words = tokens(
                stem(a.w).split("#align")[0]
                + " "
                + (
                    "The total distance travelled, in metres, is"
                    if a.request.form == "A"
                    else " ".join(atoms[k].prompt for k in a.path)
                )
            )
            candidates.append((signals(words), grams(words)))
        q = exercise(mix)
        words = tokens(
            q.stem.split("#align")[0]
            + " "
            + q.stem.split("\n\n")[-1]
            + " "
            + q.continuation
            + " "
            + " ".join(t.prompt for t in q.parts)
        )
        candidates.append((signals(words), grams(words)))
    client = authorised()
    max_sim = [0.0] * len(candidates)
    exact = [False] * len(candidates)
    partial = [False] * len(candidates)
    train = Counter()
    windows = 0
    for doc in client.catalog():
        prior = None
        rows = []
        form = str(doc["exam"])
        for q in extract(client.read(doc["sha"]), form, doc["sha"]):
            if q.early or prior and q.page - prior[0] > 1:
                prior = None
                rows = []
            if prior and doc["year"] <= 2021:
                train[" ".join((form, prior[1], intent(q.words)))] += 1
            prior = q.page, intent(q.words)
            rows = (rows + [q.words])[-6:]
            for i in range(len(rows)):
                terms = sum(rows[i:], ())
                flags = signals(terms)
                chunks = grams(terms)
                windows += 1
                for j, (want, shingles) in enumerate(candidates):
                    if want == flags:
                        exact[j] = True
                    if len(want & flags) >= 3:
                        partial[j] = True
                    max_sim[j] = max(
                        max_sim[j], len(chunks & shingles) / max(1, len(shingles))
                    )
    if dict(train) != PRIOR:
        raise ValueError("fitted policy drift")
    print(
        {
            "candidate_slots": len(candidates),
            "windows": windows,
            "same_cues": sum(exact),
            "three_common": sum(partial),
            "max_five_token_containment": max(max_sim),
        }
    )


if __name__ == "__main__":
    screen()

"""Reconcile identities before comparing new base106 signals to legacy drafts."""

import json
import re
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from vce_pie.oracle.corpus import Atlas106
from vce_pie.oracle.examiner_items import EXAM_ONE_EXTRAS, FLAGSHIP, SUPPLEMENT
from vce_pie.oracle.examiner_originality import polynomial_shapes
from vce_pie.oracle.study import FORMULA, LINK, text_of

GROUPS = {
    "law": r"\b(?:log|ln|cos|sin|tan|sqrt|exp)(?![a-z])|\^\{?[234]|begin\{cases\}|binomial",
    "constraint": r"at least|at most|maximum|minimum|positive|negative|nonnegative|strictly|greater|less|<=|>=|<|>|\\le|\\ge",
    "scenario": r"rate|distance|time|speed|height|cost|population|volume|mass|sample|trial|random|probability|temperature|area",
    "visual": r"intersect|turning|stationary|tangent|asymptote|intercept|inflection|shaded",
    "goal": r"average|gradient|derivative|integral|range|domain|equation|probability|maximum|minimum|expected|sketch|solve",
}


def features(text, parts, marks, figure_count, dependencies):
    fields = [text, *parts]
    result = {
        k: tuple(sorted(set(re.findall(regex, " ".join(fields).lower()))))
        for k, regex in GROUPS.items()
    }
    result.update(
        marks=tuple(marks), figures=figure_count, dependencies=tuple(dependencies)
    )
    return result


def audit(bank, cache):
    root = Path(__file__).resolve().parents[2]
    corpus = Atlas106(root / "tools/corpus/split-2026-12-01-v4.json", bank)
    raw = cache.read_bytes()
    if (
        sha256(raw).hexdigest()
        != "dce81199ca4eaeb4d155c960cc20c1205f9ac246e049394373605246362b28b2"
    ):
        raise ValueError("Unverified base74 historical signatures")
    baseline = json.loads(raw)["rows"]
    history, unavailable = [], 0
    for paper in corpus.allowed.values():
        qs = corpus.open_paper(paper)["questions"]
        counts = Counter(q["source_id"] for q in qs)
        mapped = {q["source_id"]: q for q in qs}
        for old in baseline:
            if old["paper"] != paper.sha:
                continue
            if counts[old["question"]] != 1:
                unavailable += 1
                continue
            q = mapped[old["question"]]
            parts = q.get("sub_parts") or []
            labels = [p.get("label") for p in parts]
            links = [
                (j, labels.index(a or b))
                for j, p in enumerate(parts)
                for a, b in LINK.findall(text_of(p))
                if (a or b) in labels[:j]
            ]
            marks = [p["marks"] for p in parts if p.get("marks")] or [q["marks"]]
            fields = [text_of(q), *map(text_of, parts)]
            sig = features(
                fields[0], fields[1:], marks, len(q.get("figures") or []), links
            )
            sig["polynomial"] = polynomial_shapes(
                (a or b for f in fields for a, b in FORMULA.findall(f)), True
            )
            history.append(sig)
    if len(history) + unavailable != 617:
        raise ValueError("Denominator mismatch")
    cases = []
    for i, q in enumerate((*FLAGSHIP, *EXAM_ONE_EXTRAS, *SUPPLEMENT), 1):
        parts = q.assessment.parts
        lines = [c.statement for c in q.model.conditions]
        sig = features(
            " ".join([q.context, *lines]),
            [p.text for p in parts],
            [p.marks for p in parts],
            int(bool(q.model.figure)),
            [(j, k) for j, p in enumerate(parts) for k in p.uses],
        )
        sig["polynomial"] = polynomial_shapes(lines)
        hits = Counter()
        for row in history:
            matched = {k for k, v in sig.items() if v and v == row[k]}
            hits.update(matched)
            if (
                "marks" in matched
                and matched & {"law", "polynomial"}
                and matched & {"goal", "dependencies", "scenario"}
            ):
                hits["review"] += 1
        cases.append(
            {
                "code": f"E{i:02}",
                "signals": sig,
                "nonempty_equalities": hits,
                "stage": "DEVELOPMENT",
                "missing": "complete historical constraints, topology, reasoning and scenario graph",
            }
        )
    return {
        "base106": corpus.parser,
        "matched": len(history),
        "unavailable": unavailable,
        "coverage": {k: sum(bool(r[k]) for r in history) for k in sig},
        "pairs": len(history) * len(cases),
        "cases": cases,
    }


if __name__ == "__main__":
    print(json.dumps(audit(*map(Path, sys.argv[1:])), indent=2))

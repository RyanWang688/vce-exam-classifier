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


def audit(bank, cache, private=None):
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
    identities = []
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
            sig["mean_type"] = tuple(
                sorted(
                    set(
                        re.findall(
                            r"average (?:rate|value|velocity|gradient)",
                            " ".join(fields).lower(),
                        )
                    )
                )
            )
            history.append(sig)
            identities.append((paper.sha, old["question"]))
    if len(history) + unavailable != 617:
        raise ValueError("Denominator mismatch")
    if private is not None:
        private = private.resolve()
        if any((p / ".git").exists() for p in (private, *private.parents)):
            raise ValueError("Private signatures must be outside Git")
        private.mkdir(parents=True, exist_ok=True)
        data = json.dumps(
            list(zip(identities, history, strict=True)), sort_keys=True
        ).encode()
        local = private / (sha256(data).hexdigest() + ".json")
        if not local.exists():
            local.write_bytes(data)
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
        sig["mean_type"] = tuple(
            sorted(
                set(
                    re.findall(
                        r"average (?:rate|value|velocity|gradient)",
                        " ".join(p.text for p in parts).lower(),
                    )
                )
            )
        )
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
                if sig["mean_type"] and row["mean_type"]:
                    hits[
                        "same_mean_type"
                        if sig["mean_type"] == row["mean_type"]
                        else "different_mean_type"
                    ] += 1
        cases.append(
            {
                "code": f"E{i:02}",
                "signals": sig,
                "nonempty_equalities": hits,
                "stage": "DEVELOPMENT",
                "missing": "complete historical constraints, topology, reasoning and scenario graph",
            }
        )
    from daedalus_run import drafts
    from vce_pie.oracle.choices import Choice
    from vce_pie.oracle.local_law import Contact

    cohort = []
    for form, batch in drafts().items():
        for j, q in enumerate(batch, 1):
            if isinstance(q, Choice):
                sig = features(
                    q.stem,
                    [],
                    [1],
                    int(bool(q.scale or isinstance(q.options[0], tuple))),
                    [],
                )
            elif isinstance(q, Contact):
                sig = features(q.context, q.prompts, q.marks, int(bool(q.line)), [])
            else:
                parts = q.assessment.parts
                sig = features(
                    q.context,
                    [p.text for p in parts],
                    [p.marks for p in parts],
                    int(bool(q.model.figure)),
                    [(i, d) for i, p in enumerate(parts) for d in p.uses],
                )
            equal = Counter()
            for row in history:
                matches = {k for k, v in sig.items() if v and row[k] == v}
                equal.update(matches)
                if (
                    "marks" in matches
                    and "law" in matches
                    and matches & {"constraint", "scenario", "goal", "dependencies"}
                ):
                    equal["review"] += 1
            cohort.append(
                {
                    "code": f"{form}-{j:02}",
                    "signals": sig,
                    "nonempty_equalities": equal,
                    "stage": "DEVELOPMENT",
                    "full_history": "BLOCKED",
                }
            )
    return {
        "base106": corpus.parser,
        "development_pairs": len(history) * len(cohort),
        "new_editions": cohort,
        "matched": len(history),
        "unavailable": unavailable,
        "coverage": {k: sum(bool(r[k]) for r in history) for k in history[0]},
        "pairs": len(history) * len(cases),
        "cases": cases,
    }


if __name__ == "__main__":
    print(json.dumps(audit(*map(Path, sys.argv[1:])), indent=2, sort_keys=True))

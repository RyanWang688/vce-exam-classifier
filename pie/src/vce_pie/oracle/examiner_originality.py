"""Incremental, similarity-only comparison against the authorised Dev index."""

import json
import re
from collections import Counter
from hashlib import sha256

import sympy as s

from .corpus import SPLIT_SHA, TITAN_COMMIT, DevCorpus
from .examiner_verify import Visible, maths
from .modelling import Unresolved
from .study import FORMULA, text_of

VERSION = "examiner-structure/v1"
DEFERRED = (
    "historical exact visual topology",
    "historical full solving graph",
    "historical context relation graph",
)
RULE = re.compile(r"\b([a-zA-Z])\(([a-zA-Z])\)\s*=\s*(.+)")
FRACTION = re.compile(r"\\(?:dfrac|frac)\{(-?\d+)\}\{(-?\d+)\}")


def polynomial_shapes(fields, latex=False):
    out = set()
    for field in fields:
        printed = field.removeprefix("Let ").strip().removesuffix(".")
        if latex:
            printed = FRACTION.sub(r"(\1/\2)", printed)
            printed = (
                printed.replace(r"\displaystyle", "")
                .replace(r"\left", "")
                .replace(r"\right", "")
            )
            printed = re.sub(r"\^\{(-?\d+)\}", r"^\1", printed)
        hit = RULE.search(printed)
        if not hit:
            continue
        _, var, rule = hit.groups()
        visible = Visible()
        x = visible.symbol(var)
        try:
            p = s.Poly(maths(rule, visible), x, domain=s.QQ)
        except (
            Unresolved,
            s.PolynomialError,
            s.polys.polyerrors.CoercionFailed,
            TypeError,
        ):
            continue
        degree = p.degree()
        if not 1 <= degree <= 5:
            continue
        monic = p.monic()
        centre = -monic.nth(degree - 1) / degree
        shifted = s.Poly(monic.as_expr().subs(x, x + centre), x)
        # Preserve relative non-constant coefficients. Pure translation and vertical
        # rescaling do not create novelty. A quadratic family alone is not a collision.
        relative = tuple(str(shifted.nth(i)) for i in range(degree, 0, -1))
        out.add((str(degree), *relative))
    return tuple(sorted(out))


def historical(corpus, ledger):
    canonical = {(p.sha, p.year): p for p in corpus.allowed.values()}
    by_paper = {}
    data = tuple(
        json.loads(line)
        for line in ledger.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    identities = Counter((r["paper"], r["question"]) for r in data)
    if len(data) != 619 or len(identities) != 618:
        raise ValueError(
            "The frozen Dev ledger identity or denominator is inconsistent."
        )
    for r in data:
        paper = canonical.get((r["paper"], r["year"]))
        if paper is None or r["exam"] != paper.exam:
            raise ValueError(
                "A structure record lies outside the authenticated Dev set."
            )
        if identities[(r["paper"], r["question"])] == 1:
            by_paper.setdefault(paper, []).append(r)
    for paper, rows in by_paper.items():
        bank = corpus.open_paper(paper)
        qs = {q["source_id"]: q for q in bank["questions"]}
        for row in rows:
            question = qs[row["question"]]
            fields = (question, *(question.get("sub_parts") or ()))
            spans = (
                a or b for item in fields for a, b in FORMULA.findall(text_of(item))
            )
            marks = tuple(
                n for n in row["part_marks"] if isinstance(n, int) and n > 0
            ) or ((row["marks"],) if row["marks"] else ())
            yield {
                "paper": paper.sha,
                "question": row["question"],
                "marks": marks,
                "polynomials": polynomial_shapes(spans, latex=True),
                "explicit_dependency_count": len(row["subquestion_dependencies"]),
                "count_visual_regions": row["linked_visual_regions"],
                "context_unit_signals": bool(row["context_evidence"]),
            }


def index(split, bank, ledger, folder):
    folder = folder.resolve()
    if any((p / ".git").exists() for p in (folder, *folder.parents)):
        raise ValueError("Historical structural signatures are local-only.")
    corpus = DevCorpus(split, bank)
    identity = sha256(
        (VERSION + SPLIT_SHA + TITAN_COMMIT).encode() + ledger.read_bytes()
    ).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{identity}.json"
    if path.exists():
        content = json.loads(path.read_bytes())
        if (
            content.get("index_id") != identity
            or content.get("schema") != VERSION
            or len(content.get("rows", [])) != 617
        ):
            raise ValueError("The cached historical structure index is invalid.")
        allow = set(corpus.allowed)
        if any(row.get("paper") not in allow for row in content["rows"]):
            raise ValueError("The cached index contains a non-Dev identity.")
        return identity, content["rows"], True
    records = list(historical(corpus, ledger))
    raw = json.dumps(
        {"index_id": identity, "schema": VERSION, "rows": records},
        separators=(",", ":"),
    )
    tmp = path.with_suffix(".tmp")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(path)
    return identity, json.loads(raw)["rows"], False


def preflight(questions, rows):
    by_group = Counter()
    cases = []
    for code, question in enumerate(questions, 1):
        by_group[question.intent.category] += 1
        shape = polynomial_shapes(c.statement for c in question.model.conditions)
        shapes = {tuple(v) for v in shape}
        marks = tuple(p.marks for p in question.assessment.parts)
        links = sum(len(p.uses) for p in question.assessment.parts)
        authored_plot = bool(question.model.figure)
        prefilter = Counter()
        for row in rows:
            poly = bool(shapes.intersection(tuple(x) for x in row["polynomials"]))
            order = marks == tuple(row["marks"])
            if poly:
                prefilter["polynomial_family"] += 1
            if order:
                prefilter["same_mark_layout"] += 1
            if links and links == row["explicit_dependency_count"]:
                prefilter["same_explicit_reference_count"] += 1
            if authored_plot and row["count_visual_regions"]:
                prefilter["both_have_linked_visual_regions"] += 1
            if poly and order and links and links == row["explicit_dependency_count"]:
                prefilter["combined_manual_review_candidates"] += 1
        cases.append(
            {
                "case": f"E{code:02}",
                "group": question.intent.category,
                "planned_link_count": links,
                "mark_layout": marks,
                "tested_polynomial_families": len(shapes),
                "screen_matches": prefilter,
                "stage": "DEVELOPMENT",
            }
        )
    return {
        "historic_questions": len(rows),
        "compared_pairs": len(questions) * len(rows),
        "frozen_source_rows": 619,
        "excluded_ambiguous_source_rows": 2,
        "historic_coverage": {
            "strict_normalised_polynomial_rule": sum(
                bool(r["polynomials"]) for r in rows
            ),
            "known_mark_layout": sum(bool(r["marks"]) for r in rows),
            "explicit_part_references": sum(
                r["explicit_dependency_count"] > 0 for r in rows
            ),
            "linked_visual_regions": sum(r["count_visual_regions"] > 0 for r in rows),
            "context_unit_signals": sum(r["context_unit_signals"] for r in rows),
        },
        "prototype_groups": by_group,
        "research_verified": 0,
        "production_eligible": 0,
        "missing_comparability_dimensions": DEFERRED,
        "cases": cases,
    }

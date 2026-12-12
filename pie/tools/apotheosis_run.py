"""Controlled development experiment. No protected exams or real learner responses."""

import json
from collections import Counter
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from time import perf_counter, process_time

from vce_pie.oracle.assessment import compare, notes, pool, render
from vce_pie.oracle.assessment_read import read
from vce_pie.oracle.portfolio import bridge, controls, gaps, interpret, plan, twin
from vce_pie.oracle.portfolio_pdf import build

ROOT = Path(__file__).resolve().parents[2]
REQUEST = "让学生区分个例和普遍规律，跨主题，两题读图，46分，75分钟"


def competition(rows, intent):
    totals = Counter()
    misses = Counter()
    for group in combinations(rows, 3):
        gaps_found = gaps(group, intent)
        misses.update(gaps_found)
        totals["all"] += 1
        totals["both_topics"] += int("transfer" not in gaps_found)
        totals["feasible"] += int(not gaps_found)
        if not gaps_found:
            q = next(v for v in group if v.status == "exception")
            totals["matched"] += int(any(v in controls(q) for v in group))
    return {**totals, "overlapping_failures": misses}


def cue(rows):
    counts = Counter()
    for q in rows:
        predict = set(q.data) == {"16/49", "24/49"}
        counts[
            ("T" if predict == (q.status == "exception") else "F")
            + ("P" if predict else "N")
        ] += 1
    return counts


def identity_audit(rows):
    from vce_pie.oracle.task_identity import relation, signature

    signatures = {
        i: signature(render(q)) for i, q in enumerate(rows) if q.family == "cards"
    }
    pairs = Counter()
    examples = {}
    for i, j in combinations(signatures, 2):
        same = rows[i].identity() == rows[j].identity()
        tag = ("same_profile/" if same else "distinct_profile/") + relation(
            signatures[i], signatures[j]
        )
        pairs[tag] += 1
        examples.setdefault(tag, [i, j])
    return {"cards": len(signatures), "pairs": pairs, "example_indices": examples}


def run():
    start = perf_counter()
    cpu = process_time()
    intent = interpret(REQUEST)
    base = pool(7)
    special = [q for q in base if q.status == "exception"]
    changed = [twin(q) for q in special]
    foils = [controls(q)[0] for q in special]
    extended = list(dict.fromkeys([*base, *(v for q in special for v in controls(q))]))
    full = [*extended, bridge(7)]
    folder = ROOT / "output/pdf/apotheosis"
    folder.mkdir(exist_ok=True, parents=True)
    records = []
    items = list(dict.fromkeys([*full, *changed]))
    for q in items:
        data = render(q)
        r = read(data)
        compare(q, r)
        notes(q, r)
        records.append(
            {
                "domain": q.family,
                "labels": q.labels,
                "pair": r["pair"],
                "values": q.data,
                "status": q.status,
                "structure": q.identity(),
                "minimal": list(r["minimal"]),
                "answer": r["value"],
            }
        )
    cases, *_ = plan(intent, 7)
    paper, guide, reports, total, minutes = build(intent, 7)
    (folder / "student.pdf").write_bytes(paper)
    (folder / "teacher.pdf").write_bytes(guide)
    isolated = folder / "student-only"
    isolated.mkdir(exist_ok=True)
    published = {}
    for i, q in enumerate([special[0], changed[0], foils[0]]):
        data = render(q)
        name = f"{i + 1:02}.pdf"
        (isolated / name).write_bytes(data)
        published[name] = sha256(data).hexdigest()
        (folder / f"notes-{name}").write_bytes(notes(q, read(data)))
    return {
        "seed": 7,
        "request": REQUEST,
        "minutes": minutes,
        "marks": total,
        "student_only_sha256": published,
        "stages": {
            name: competition(rows, intent)
            for name, rows in (
                ("initial", base),
                ("controls", extended),
                ("with_plane", full),
            )
        },
        "shortcut": {
            "initial": cue(base),
            "numbers_changed": cue(special + changed),
            "matched_readings": cue(special + foils),
            "only_target_changed": sum(
                q.labels[:3] == v.labels[:3]
                for q, v in zip(special, foils, strict=True)
            ),
        },
        "identity": identity_audit(items),
        "selected": [full.index(q) for q in cases],
        "responses": reports,
        "rows": records,
        "seconds": round(perf_counter() - start, 3),
        "cpu_seconds": round(process_time() - cpu, 3),
    }


if __name__ == "__main__":
    result = run()
    (ROOT / "docs/pie/reports/IX-assembly.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    print({k: v for k, v in result.items() if k not in ("responses", "rows")})

"""Internal development challenge. No trials are independent or sealed."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from vce_pie.oracle.architect import (
    Brief,
    edition,
    options,
    search,
    tasks,
    worlds,
)
from vce_pie.oracle.architect_books import full, save
from vce_pie.oracle.mixture_design import infer


def challenge():
    for graph in (False, True):
        for turns in (1, 2, 3):
            yield Brief("1", ("return",), 6, 3, graph, turns)
            yield Brief("1", ("balance",), 6, 3, graph, turns)
            yield Brief("A", ("distance",), 1, 1, graph, turns)
            yield Brief("B", ("level",), 12, 5, graph, turns)
            yield Brief("B", ("offset",), 12, 5, graph, turns)
            yield Brief("B", ("sample", "level"), 12, 5, graph, turns)
    yield Brief("B", ("balance",), 6, 3, True, 1, conditions=("closed",))
    yield Brief("B", ("peak",), 6, 3, True, 2, conditions=("repeat_peak",))
    yield Brief("B", ("return",), 6, 3, False, 1, conditions=("touch",))
    yield Brief("B", ("sample", "offset"), 12, 5, True, 2, conditions=("both_sides",))


def evaluate():
    rows = []
    for b in challenge():
        p, c = search(b)
        blind, _ = search(b, learn=False)
        first, _ = search(b, first=True)
        # One-shot picks the first world meeting turn count and form. Apply the same request gates.
        raw = next(w for w in worlds(b.graph) if len(w.turns) == b.turns)
        from vce_pie.oracle.architect import routes

        possible = (
            bool(options(raw))
            if b.form == "A"
            else bool(
                routes(
                    tuple((t.name, t.needs, len(t.part.criteria)) for t in tasks(raw)),
                    b,
                )
            )
        )
        valid = (
            possible
            and all(raw.features[k] for k in b.conditions)
            and (b.form != "1" or max(v.denominator for v in raw.changes) <= 6)
        )
        row = {
            "one_world_feasible": valid,
            "brief": asdict(b),
            "search": dict(c),
            "state": "abstain",
        }
        if p:
            row.update(
                shape=p.identity,
                ranked=p.path,
                unweighted=blind.path,
                first=first.path,
                score=p.score,
                first_score=first.score,
            )
            try:
                docs = edition(p)
                row.update(
                    state="preflight", pages=sum(len(v[2]) for v in docs.values())
                )
            except ValueError as exc:
                row.update(state="reject", reason=str(exc))
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--year", type=int, choices=[2026, 2027], default=2027)
    a = ap.parse_args()
    root = a.folder
    root.mkdir(parents=True, exist_ok=False)
    for target in ("level", "offset"):
        books, plans, z = full(target, a.year)
        save(root / target, books)
        print(target, [p.identity for p in plans], z)
        with (root / target / "design.json").open("x") as f:
            json.dump(
                {"motion": [asdict(p) for p in plans], "comparison": asdict(z)},
                f,
                default=str,
                indent=2,
            )
    # Publish a wholly generated investigation, outside the hybrid book.
    brief = Brief("B", ("sample", "level"), 12, 5, True, 2, a.year)
    chosen, _ = search(brief)
    if not chosen:
        raise ValueError("no joint design")
    save(root / "joint", edition(chosen))
    # Alter one visible observation while retaining the graph's sign pattern.
    from dataclasses import replace

    from vce_pie.oracle.architect_visible import read_rates

    for world in worlds(True):
        if (
            len(world.knots) != len(chosen.w.knots)
            or world.roots != chosen.w.roots
            or world.turns != chosen.w.turns
        ):
            continue
        if sum(a != b for a, b in zip(world.knots, chosen.w.knots)) != 1:
            continue
        if not set(chosen.path) <= {t.name for t in tasks(world)}:
            continue
        if (
            tasks(world)[-1].part.prompt != tasks(chosen.w)[-1].part.prompt
            or tasks(world)[-1].part.criteria[-1]
            == tasks(chosen.w)[-1].part.criteria[-1]
        ):
            continue
        altered = replace(chosen, w=world)
        old = read_rates(edition(chosen)["student"][1])
        new = read_rates(edition(altered)["student"][1])
        if old[0][-1] != new[0][-1] and old[0][1] != new[0][1]:
            save(root / "counterfactual", edition(altered))
            print("counterfactual", old, new)
            break
    else:
        raise ValueError("counterfactual unavailable")
    rows = evaluate()
    with (root / "trials.json").open("x") as f:
        json.dump(rows, f, indent=2)
    for state in ("preflight", "abstain", "reject"):
        print(state, sum(r["state"] == state for r in rows))
    hits = [r for r in rows if r["state"] == "preflight"]
    print(
        "shapes",
        len({r["shape"][0] for r in hits}),
        "designs",
        len({r["shape"] for r in hits}),
        "prior changed path",
        sum(r["ranked"] != r["unweighted"] for r in hits),
        "score exceeds first",
        sum(r["score"] > r["first_score"] for r in hits),
    )
    for g in (False, True):
        ws = worlds(g)
        print(g, len(ws), len({w.shape for w in ws}))
    print("incompatible mix", infer(("reverse", "tie")))


if __name__ == "__main__":
    main()

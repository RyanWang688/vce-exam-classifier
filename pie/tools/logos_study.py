"""Aggregate internal controls and generate only new teaching material."""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from time import perf_counter, process_time

import pymupdf as pdf
import sympy as sp
from vce_pie.oracle.logos import Rules, authorised, learn, read_table
from vce_pie.oracle.logos_design import apply, c, publish, s
from vce_pie.oracle.logos_verify import assess


def attacks(client):
    totals = Counter()
    for h in client.ids():
        with pdf.open(stream=client.read(h), filetype="pdf") as d:
            pages = [p.number for p in d if p.search_for("product rule")]
            if len(pages) != 1:
                continue
            p = d[pages[0]]
            try:
                read_table(p).audit()
            except (KeyError, StopIteration, ValueError):
                continue
            # Occlude the operator between two terms. No writes to any source.
            spans = [
                z
                for b in p.get_text("dict", flags=0)["blocks"]
                for line in b["lines"]
                for z in line["spans"]
            ]
            uv = next(z for z in spans if z["text"].strip() == "uv")
            y = uv["origin"][1]
            a = next(
                z["bbox"][2]
                for z in spans
                if z["text"].strip() == "dv" and abs(z["origin"][1] - y) < 10
            )
            b = next(
                z["bbox"][0]
                for z in spans
                if z["text"].strip() == "v"
                and z["bbox"][0] > a
                and abs(z["origin"][1] - y) < 3
            )
            p.draw_rect(
                pdf.Rect(a, y - 8, b, y + 2), fill=(1,), color=None, overlay=True
            )
            for flag in (True, False):
                try:
                    read_table(p, flag).audit()
                except (KeyError, StopIteration, ValueError):
                    totals["ink_reject" if flag else "text_reject"] += 1
                else:
                    totals["ink_miss" if flag else "text_miss"] += 1
    return totals


def transfer(rules):
    x = sp.Symbol("x", real=True)
    tasks = (
        s,
        c,
        2 * s - 3 * c,
        s * c,
        (2 * s - c) * (s + 3 * c),
        s**2 + c**2,
        s**3 - 2 * s * c**2,
        (s - c) ** 4,
    )
    counts = {
        key: Counter()
        for key in (
            "empty",
            "atom_copy",
            "no_product",
            "compiled",
            "unverified_flip",
            "cas",
        )
    }
    flip = Rules(rules.unary, (*rules.product[:1], ("v", "u", -1)))
    try:
        flip.audit()
    except ValueError:
        pass
    else:
        raise AssertionError("Corrupt rule admitted")
    for k in (1, 2, 5):
        mapping = {s: sp.sin(k * x), c: sp.cos(k * x)}
        for f in tasks:
            truth = sp.diff(f.subs(mapping), x)
            for name, stat in counts.items():
                try:
                    if name == "cas":
                        out = sp.diff(sp.expand(f).subs(mapping), x)
                    else:
                        local = {
                            "empty": None,
                            "no_product": replace(rules, product=()),
                            "unverified_flip": flip,
                        }.get(name, rules)
                        if name == "atom_copy" and f not in (s, c):
                            raise ValueError("No exact atomic example")
                        out = apply(local, f, k).subs(mapping)
                    stat["correct" if sp.expand(out - truth) == 0 else "wrong"] += 1
                except ValueError:
                    stat["abstain"] += 1
    return counts


def grading(data, proof):
    (a, b), (e, f) = proof["factors"]
    k = proof["k"]
    r, h = proof["slope"]

    def pack(*v):
        return ",".join(map(str, v))

    ans = pack(r, h)
    pair = pack(*proof["pair"])
    direct = pack(a * e, a * f + b * e, b * f)
    first = (-k * b * e, k * (a * e - b * f), k * a * f)
    second = (-k * f * a, k * (e * a - f * b), k * e * b)
    result = {}
    for name, args in {
        "expand": ("expand", direct, ans, pair),
        "product": ("product", pack(*first, *second), ans, pair),
        "reverse": ("product", pack(*second, *first), ans, pair),
        "bad_work": ("expand", pack(a * e + 1, a * f + b * e, b * f), ans, pair),
        "unsupported": ("other", "", ans, pair),
        "carried": (
            "expand",
            direct,
            pack(r + 2 * k, h),
            pack(proof["pair"][0] + 1, proof["pair"][1]),
        ),
        "inconsistent": (
            "expand",
            direct,
            ans,
            pack(proof["pair"][0] + 1, proof["pair"][1]),
        ),
    }.items():
        r0 = assess(data, *args)
        result[name] = [r0[t] for t in ("setup", "right", "consistent", "follow")]
    return result


def run():
    start = perf_counter()
    cpu = process_time()
    client = authorised()
    votes, stats = learn(client)
    if len(votes) != 1 or stats["ink_accepted"] < 2:
        raise ValueError("Conflict")
    rules = next(iter(votes))
    counts = transfer(rules)
    masked = attacks(client)
    folder = Path(__file__).resolve().parents[2] / "output/pdf/logos"
    isolated = folder / "student-only"
    isolated.mkdir(parents=True, exist_ok=True)
    records = []
    for i, (seed, k) in enumerate(((19, 2), (7, 3), (42, 4), (791, 5)), 1):
        data, key, proof = publish(rules, seed, k)
        with pdf.open(stream=key, filetype="pdf") as d:
            if d[0].get_text().count("[1]") != 11:
                raise ArithmeticError("Mark total")
        (isolated / f"{i:02}.pdf").write_bytes(data)
        (folder / f"guide-{i:02}.pdf").write_bytes(key)
        records.append(grade := grading(data, proof))
        if grade != records[0]:
            raise ArithmeticError("Unstable judgement")
    return {
        "acquisition": stats,
        "mask": masked,
        "transfer": counts,
        "structured_checks": records[0],
        "examples": len(records),
        "seconds": round(perf_counter() - start, 3),
        "cpu": round(process_time() - cpu, 3),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

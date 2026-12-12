"""A missing disc can leave enough information to recover an answer."""

import json
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pymupdf
from vce_pie.oracle.draw_page import publish
from vce_pie.oracle.witness import enumerate_bags, read


def attack(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        p = doc[0]
        lines = p.get_text().splitlines()
        n = int(lines[1].split()[3])
        k = int(lines[2].split()[1])
        bags = enumerate_bags(n, k, "without" not in lines[2])
        vals = list(map(Fraction, lines[6:12]))
        rows, cols = vals[::2], vals[1::2]
        extra = Fraction(lines[-1].split(") = ")[1].split(".")[0])
        # Remove the real mark stream. Never pass teacher material to read.
        streams = p.get_contents()
        circles = [
            x
            for x in streams
            if b" c" in doc.xref_stream(x) and b"BT" not in doc.xref_stream(x)
        ]
        if len(circles) != 1:
            raise ValueError("Disc not isolated")
        doc.update_stream(circles[0], b"")
        try:
            read(doc.tobytes())
        except ValueError:
            rejected = True
        else:
            rejected = False
    r = read(data)
    a, b, t, e, u = r["events"]
    target = Fraction(r["answers"][0])
    grid = [
        w
        for w, row in bags.items()
        if row.get(a, 0) in rows and row.get(b, 0) in cols and row.get(t, 0) != target
    ]
    late = [w for w in grid if bags[w].get(e, 0) == extra]
    credible = []
    for w in late:
        same = [
            v
            for v in bags.values()
            if all(v.get(f, 0) == bags[w].get(f, 0) for f in (a, b))
        ]
        if (
            len({v.get(t, 0) for v in same}) == 1
            and len({v.get(u, 0) for v in same if v.get(e, 0) == extra}) == 1
        ):
            credible.append(w)
    return {
        "rejected": rejected,
        "other": len(grid),
        "after_update": len(late),
        "credible": credible,
        "sha256": sha256(data).hexdigest(),
    }


def run():
    rows = []
    for i, job in enumerate(
        json.loads(Path("docs/pie/reports/PX-design.json").read_text())["rows"]
    ):
        row = {"id": i + 1, "state": "abstain"}
        if job["inverse"]["state"] == "survives":
            args = [job[key] for key in ("n", "k", "replace", "goal")]
            try:
                data, _, evidence = publish(*args, 13, 2 + i % 3, True)
                row.update(
                    attack(data), state="checked", drops=len(evidence["deletions"])
                )
            except (ValueError, ArithmeticError) as exc:
                row.update(state="failed", reason=str(exc))
        rows.append(row)
    return {
        "counts": Counter(r["state"] for r in rows),
        "totals": {
            k: sum(bool(r.get(k)) for r in rows)
            for k in ("rejected", "other", "after_update", "credible")
        },
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

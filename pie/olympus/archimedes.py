"""Post-freeze Archimedes lane. Never replaces a first response."""

import uuid

import pymupdf
from audit import inspect, read
from engines import ARCH, HOME, digest, prepare, require, service
from exchange import migrate, structured_tasks
from press import put


def curve(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        page = next(
            p
            for p in doc
            if any(t["type"] == "s" and len(t["items"]) > 100 for t in p.get_drawings())
        )
        paths = page.get_drawings()
        lines = [p["rect"] for p in paths if p["type"] == "s" and len(p["items"]) == 2]
        x = max(lines, key=lambda r: r.height).x0
        y = max(lines, key=lambda r: r.width).y0
        scale = min(
            r.x0 - x
            for r in lines
            if r.width < 0.1 and 2 < r.height < 9 and r.y0 < y < r.y1 and r.x0 > x
        )
        (trace,) = [p for p in paths if p["type"] == "s" and len(p["items"]) > 100]
        points = sorted(
            {((pt.x - x) / scale, (y - pt.y) / scale) for _, pt, _ in trace["items"]}
        )
        require(len(points) >= 150, "incomplete curve")
        return points


def postcheck(root, edition, report):
    packet = migrate(edition, report, 2)
    specs = structured_tasks(packet, edition)
    for spec, q in zip(specs, edition["mc"], strict=True):
        spec.update(prompt=q["stem"], notes=q["notes"])
    shape = edition["figures"]["B1"]
    graph = {
        "points": curve((root / "exam2-student.pdf").read_bytes()),
        "expression": shape["expression"],
        "height": shape["vertex"][1],
    }
    answer = service(
        "arch", {"tasks": specs, "binding": packet.binding, "graph": graph}, ARCH
    )
    answer.update(commit=ARCH, edition=digest(edition), packet=packet.binding)
    put(root / ("arch-" + uuid.uuid4().hex + ".json"), answer)
    require(
        answer["graph"]["status"] == "verified"
        and answer["graph"]["points_checked"] == len(graph["points"])
        and answer["negative"]["status"] == "failed",
        "plot mismatch",
    )
    return answer


if __name__ == "__main__":
    prepare(ARCH)
    root = HOME / "methods-01"
    risk = service("risk", [], ARCH)
    put(root / ("risk-" + uuid.uuid4().hex + ".json"), risk)
    require(all(q["status"] == "failed" for q in risk), "counterexample")
    for row in read(root, "summary"):
        path = root / str(row["seed"])
        result = postcheck(path, *inspect(path, row["report"]))
        print(
            row["seed"],
            result["graph"],
            sum(q["status"] == "verified" for q in result["proofs"]),
            sum(q.get("roundtrip", 0) for q in result["proofs"]),
            flush=True,
        )

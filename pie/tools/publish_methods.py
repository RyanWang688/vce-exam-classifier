"""Offline practice edition. The student directory contains visible PDFs only."""

import argparse
import hashlib
import json
import re
from pathlib import Path

import pymupdf as pdf
from vce_pie.oracle.print_review import check_book, preflight, require
from vce_pie.oracle.virtuoso import assemble, render


def compose(focus, capacity, seed):
    books = assemble(seed, focus, capacity)
    manifest = {"state": "HOLD", "review": "internal", "edition": {}}
    files = {}
    for name, source in books.items():
        data = render(source)
        pages = preflight(data)
        curves = [c for p in pages for c in p["curves"]]
        if name == "exam-1":
            require(curves == [[1, -4, 3]], "derivative diagram")
        if name == "exam-2":
            require(curves == ["sine period four", [-0.25, 0, 4]], "model diagrams")
        check_book(name, data)
        digest = hashlib.sha256(data).hexdigest()
        manifest["edition"][name] = {
            "pdf": digest,
            "source": hashlib.sha256(source.encode()).hexdigest(),
            "pages": pages,
        }
        files[
            ("teacher" if name.startswith("marking") else "student")
            + "/"
            + name
            + ".pdf"
        ] = data
        files["editable/" + name + ".typ"] = source.encode()
    return files, manifest


def original_files(payload):

    if (
        set(payload) != {"focus", "capacity", "seed"}
        or payload["focus"] not in ("area", "inverse", "level")
        or not re.fullmatch("[0-9]{1,5}", payload["seed"])
        or not re.fullmatch("2[789]|3[01]", payload["capacity"])
    ):
        raise ValueError("请检查教学目标、版本号和水箱容量。")
    return compose(payload["focus"], int(payload["capacity"]), int(payload["seed"]))[0]


def synthesize(payload):
    from vce_pie.oracle.architect import Brief, edition, search
    from vce_pie.oracle.architect_books import full

    if payload.get("year") not in ("2026", "2027"):
        raise ValueError("请选择已登记年份。")
    year = int(payload["year"])
    if payload.get("mode") == "olympus":
        from vce_pie.oracle.olympus_books import edition as build_olympus
        if (set(payload) != {"mode", "year", "seed", "transfer", "depth"}
            or payload["transfer"] not in ("auto", "value", "slope", "integral")
            or payload["depth"] not in ("2", "3")
            or not re.fullmatch("[0-9]{1,5}", payload["seed"])):
            raise ValueError("请检查版本、条件数和目标。")
        books = build_olympus(int(payload["seed"]), payload["transfer"], year, int(payload["depth"]))[0]
    elif set(payload) == {"mode", "year"} and payload["mode"] in ("level", "offset"):
        books = full(payload["mode"], year)[0]
    else:
        fields = {
            "mode",
            "year",
            "goal",
            "secondary",
            "conditions",
            "marks",
            "parts",
            "turns",
            "graph",
        }
        if (
            set(payload) != fields
            or payload["mode"] != "task"
            or payload["graph"] not in ("yes", "no")
        ):
            raise ValueError("请核对教学约束。")
        if not all(
            re.fullmatch("[0-9]{1,2}", payload[k]) for k in ("marks", "parts", "turns")
        ):
            raise ValueError("请检查数字。")
        goals = tuple(filter(None, (payload["secondary"], payload["goal"])))
        if len(set(goals)) != len(goals) or not payload["goal"]:
            raise ValueError("请选择不同的目标。")
        marks, parts, turns = (int(payload[k]) for k in ("marks", "parts", "turns"))
        if not (2 <= parts <= 5 and 3 <= marks <= 14 and 1 <= turns <= 3):
            raise ValueError("超出支持范围。")
        b = Brief(
            "B",
            goals,
            marks,
            parts,
            payload["graph"] == "yes",
            turns,
            year,
            (payload["conditions"],) if payload["conditions"] else (),
        )
        plan, _ = search(b)
        if not plan:
            raise ValueError("在当前搜索范围内无解。请调整分值、小问数或条件。")
        books = edition(plan)
    files = {}
    for key, (source, data, _) in books.items():
        files[key + ".pdf"] = data
        files["editable/" + key + ".typ"] = source.encode()
    return files


def preview_edition(payload):
    import base64

    trace = None
    if payload.get("mode") in ("assessment", "written"):
        from vce_pie.oracle.assessment_author import teacher
        books, trace = teacher(payload)
        files = {}
        for name, (source, data, _) in books.items():
            files[name + ".pdf"] = data
            files["editable/" + name + ".typ"] = source.encode()
    else:
        files = synthesize(payload) if "mode" in payload else original_files(payload)

    def enc(raw):
        return base64.b64encode(raw).decode("ascii")

    result = {}
    for path, data in files.items():
        if path.endswith(".pdf"):
            name = Path(path).stem
            with pdf.open(stream=data, filetype="pdf") as d:
                result[name] = {
                    "pdf": enc(data),
                    "typ": enc(files["editable/" + name + ".typ"]),
                    "images": [
                        enc(page.get_pixmap(matrix=pdf.Matrix(1.7, 1.7)).tobytes("png"))
                        for page in d
                    ],
                }
    if trace is not None:
        result["plan"] = {"items": trace["provenance"], "cases": len(trace.get("contrast", {}).get("cases", []))}
    return result


def build(folder, focus, capacity, seed):
    files, manifest = compose(focus, capacity, seed)
    folder.mkdir(parents=True, exist_ok=False)
    for rel, data in files.items():
        path = folder / rel
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
        require(path.read_bytes() == data, "storage mismatch")
    with (folder / "review.json").open("x") as f:
        json.dump(manifest, f, indent=2)
    print(
        folder.resolve(), {k: len(v["pages"]) for k, v in manifest["edition"].items()}
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path)
    ap.add_argument(
        "--focus",
        choices=["area", "inverse", "level"],
        default="area",
        help="Target skill for examination 1 question 2",
    )
    ap.add_argument("--capacity", type=int, choices=range(27, 32), default=30)
    ap.add_argument("--seed", type=int, default=17)
    a = ap.parse_args()
    build(a.output, a.focus, a.capacity, a.seed)

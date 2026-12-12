"""Offline practice edition. The student directory contains visible PDFs only."""

import argparse
import hashlib
import json
import re
from pathlib import Path

import pymupdf as pdf
from vce_pie.oracle.print_review import preflight, require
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
        with pdf.open(stream=data, filetype="pdf") as d:
            text = "\n".join(p.get_text() for p in d)
            if name.startswith("exam"):
                numbers = [int(n) for n in re.findall(r"Question (\d+)\n", text)]
                require(
                    numbers
                    == (
                        list(range(1, 9))
                        if name == "exam-1"
                        else list(range(1, 21)) + list(range(1, 6))
                    ),
                    "question sequence",
                )
                if name == "exam-2":
                    for letter in "ABCDE":
                        require(
                            text.split("Section B")[-2].count("\n" + letter + ".\n")
                            == 20,
                            "option labels",
                        )
            if name.startswith("marking"):
                require(
                    text.count("\n1 mark\n") == (40 if name == "marking-1" else 60),
                    "mark rows",
                )
            for p in d:
                require(
                    not any(
                        48.5 < r["rect"].y0 < 793 and r["rect"].y1 > 784
                        for r in p.get_drawings()
                    ),
                    "footer collision",
                )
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


def preview_edition(payload):
    import base64

    if (
        set(payload) != {"focus", "capacity", "seed"}
        or payload["focus"] not in ("area", "inverse", "level")
        or not re.fullmatch("[0-9]{1,5}", payload["seed"])
        or not re.fullmatch("2[789]|3[01]", payload["capacity"])
    ):
        raise ValueError("请检查教学目标、版本号和水箱容量。")
    files, _ = compose(payload["focus"], int(payload["capacity"]), int(payload["seed"]))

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

"""Check the six saved PDFs and the outbound boundary without loading author objects."""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf as pdf
from vce_pie.oracle.student_read import read


def inspect(folder):
    result = {}
    for kind, count in (("A", 20), ("B", 10), ("E1", 6)):
        for role in ("student", "teacher"):
            path = folder / f"{kind}-{role}.pdf"
            data = path.read_bytes()
            if role == "student":
                values = read(data)
                if len(values) != count:
                    raise ValueError("Wrong student page count")
            with (
                pdf.open(stream=data, filetype="pdf") as doc,
                TemporaryDirectory() as tmp,
            ):
                if len(doc) != count or doc.embfile_count():
                    raise ValueError("Unexpected pages or attachments")
                for i, page in enumerate(doc, 1):
                    text = " ".join(page.get_text().split())
                    if not (f"Question {i} " in text and role.upper() in text):
                        raise ValueError("Wrong page identity")
                    if role == "student" and any(
                        t in text for t in ("Alternative:", "Key ", "TEACHER")
                    ):
                        raise ValueError("Teacher material crossed the boundary")
                    if any(
                        not pdf.Rect(22, 15, 569, 833).contains(w[:4])
                        for w in page.get_text("words")
                    ):
                        raise ValueError("Text outside print margins")
                    if page.get_links() or list(page.annots()) or list(page.widgets()):
                        raise ValueError("Non-print data")
                subprocess.run(
                    [
                        "pdftoppm",
                        "-mono",
                        "-r",
                        "120",
                        str(path),
                        str(Path(tmp) / "ink"),
                    ],
                    check=True,
                )
                pages = sorted(Path(tmp).glob("ink*.pbm"))
                if len(pages) != count:
                    raise ValueError("Incomplete Poppler render")
                hashes = []
                for mono in pages:
                    pix = pdf.Pixmap(str(mono))
                    ink = pix.samples
                    if ink.count(0) < 1000 or ink.count(255) < len(ink) * 0.6:
                        raise ValueError("Suspect monochrome page")
                    hashes.append(sha256(ink).hexdigest())
                if len(set(hashes)) != count:
                    raise ValueError("Duplicate print")
                result[path.stem] = {"pages": count, "mono_120dpi": hashes}
    blind = folder / "student-only"
    if {x.name for x in blind.iterdir()} != {f"{j:02}.pdf" for j in range(1, 11)}:
        raise ValueError("Only the ten standalone questions may be present")
    with pdf.open(folder / "B-student.pdf") as doc:
        for j, page in enumerate(doc, 1):
            data = (blind / f"{j:02}.pdf").read_bytes()
            with pdf.open(stream=data, filetype="pdf") as one:
                if (
                    len(one) != 1
                    or one.embfile_count()
                    or list(one[0].annots())
                    or one[0].get_links()
                    or list(one[0].widgets())
                ):
                    raise ValueError("Unexpected content in handoff")
                if (
                    " ".join(one[0].get_text().split())
                    .split(" marks ", 1)[1]
                    .split("ATHENA")[0]
                    != " ".join(page.get_text().split())
                    .split(" marks ", 1)[1]
                    .split("ATHENA")[0]
                ):
                    raise ValueError("Standalone wording mismatch")
            read(data)
    result["standalone_checked"] = 10
    return result


if __name__ == "__main__":
    print(json.dumps(inspect(Path(sys.argv[1])), indent=2))

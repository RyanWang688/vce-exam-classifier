"""Freeze only visible pages for a future custodian. Does not start any solver."""

import hashlib
import sys
from pathlib import Path

import pymupdf as pdf


def freeze(source, target):
    target.mkdir(parents=True, exist_ok=False)
    for n, (name, expected) in enumerate(
        [("exam-1", 9), ("exam-2", 18), ("reference", 1), ("response", 1)], 1
    ):
        path = source / (name + ".pdf")
        with pdf.open(path) as doc:
            if len(doc) != expected:
                raise ValueError("review pagination first")
            for i, page in enumerate(doc, 1):
                pix = page.get_pixmap(
                    matrix=pdf.Matrix(3, 3), colorspace=pdf.csGRAY, annots=False
                )
                data = pix.tobytes("png")
                image = target / f"{n}-{i:02}.png"
                with image.open("xb") as out:
                    out.write(data)
                check = pdf.Pixmap(image)
                if check.samples != pix.samples:
                    raise ValueError("changed rendering")
                print(image.name, hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    freeze(Path(sys.argv[1]), Path(sys.argv[2]))

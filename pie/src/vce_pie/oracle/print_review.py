"""Local print preflight. PDF bytes only. No author data, answers or retrieval."""

import hashlib
import math
import re
import unicodedata

import pymupdf as pdf


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def inspect_page(page):
    pix = page.get_pixmap(matrix=pdf.Matrix(2, 2), colorspace=pdf.csGRAY)
    ink = pix.samples
    width = pix.width

    def dark(x, y):
        return (
            min(
                ink[
                    int(y * 2) * width + int(x * 2) : int(y * 2) * width
                    + int(x * 2)
                    + 2
                ]
            )
            < 160
        )

    require(abs(page.rect.width - 595) < 1 and abs(page.rect.height - 842) < 1, "paper")
    require(
        not page.first_annot and not page.get_images(), "unexpected overlay or image"
    )
    require(
        not re.search(
            r"(?i)\bsqrt\b|\bpi\b|<=|>=|\\[A-Za-z]|\^|[/�□]", page.get_text()
        ),
        "uncomposed notation",
    )
    require(
        all(page.parent.extract_font(f[0])[3] for f in page.get_fonts()),
        "unembedded font",
    )
    glyphs = 0
    for span in page.get_texttrace():
        require(
            span["type"] == 0 and span["opacity"] == 1 and max(span["color"]) < 0.7,
            "non-visible text",
        )
        for code, gid, _, box in span["chars"]:
            if chr(code).isspace():
                continue
            x, y, u, v = box
            require(
                gid > 0 and 38 < x <= u < 559 and 12 < y < v < 831, "glyph or margin"
            )
            # Cross-check extracted glyphs against the flattened print, including overlays.
            require(
                any(
                    min(ink[i * width + int(2 * x) - 1 : i * width + int(2 * u) + 2])
                    < 190
                    for i in range(int(y * 2) - 2, int(v * 2) + 3)
                ),
                "blank glyph",
            )
            glyphs += 1
    require(glyphs > 75, "sparse page")
    paths = page.get_drawings()
    for path in paths:
        require(
            pdf.Rect(35, 12, 560, 831).contains(path["rect"])
            or (path["rect"].is_empty and all(25 < v < 820 for v in path["rect"])),
            "vector margin",
        )
    curves = [p for p in paths if p["type"] == "s" and len(p["items"]) > 100]
    evidence = []
    for curve in curves:
        segments = [
            p["rect"] for p in paths if p["type"] == "s" and len(p["items"]) == 2
        ]
        axis = max(segments, key=lambda r: r.width)
        vertical = max(segments, key=lambda r: r.height)
        x0, y0 = vertical.x0, axis.y0
        ticks = sorted(
            r.x0
            for r in segments
            if r.width < 0.1 and 2 < r.height < 9 and r.y0 < y0 < r.y1 and r.x0 > x0
        )
        if not ticks:
            continue
        step = ticks[0] - x0
        require(step > 10, "scale")
        labels = page.get_text("words")
        for i, t in enumerate(ticks, 1):
            require(
                abs(t - x0 - i * step) < 0.3
                and any(
                    w[4] == str(i) and abs(w[0] - t) < 10 and 0 < w[1] - y0 < 15
                    for w in labels
                ),
                "horizontal tick",
            )
        for r in segments:
            if r.height < 0.1 and 2 < r.width < 9 and r.x0 < x0 < r.x1:
                val = (y0 - r.y0) / step
                require(
                    abs(val - round(val)) < 0.01
                    and any(
                        w[4].replace("−", "-") == str(round(val))
                        and abs(w[0] - x0) < 24
                        and abs(w[1] - r.y0) < 10
                        for w in labels
                    ),
                    "vertical tick",
                )
        xy = []
        for _, pt, _end in curve["items"]:
            require(
                dark(pt.x, pt.y) or dark(pt.x - 0.5, pt.y - 0.5), "missing curve ink"
            )
            xy.append(((pt.x - x0) / step, (y0 - pt.y) / step))
        # Fit from printed coordinates only. Check every segment, not just the roots.
        by_x = sorted(set(xy))
        a, b, c = [by_x[i] for i in (0, len(by_x) // 2, -1)]
        q = ((c[1] - b[1]) / (c[0] - b[0]) - (b[1] - a[1]) / (b[0] - a[0])) / (
            c[0] - a[0]
        )
        m = (b[1] - a[1]) / (b[0] - a[0]) - q * (b[0] + a[0])
        k = a[1] - m * a[0] - q * a[0] ** 2
        if max(abs(q * x * x + m * x + k - y) for x, y in xy) < 0.002:
            evidence.append([round(v, 4) for v in (q, m, k)])
        else:
            require(
                max(abs(math.sin(x * math.pi / 2) - y) for x, y in xy) < 0.002,
                "unsupported curve",
            )
            evidence.append("sine period four")
    return {
        "page": page.number + 1,
        "glyphs": glyphs,
        "curves": evidence,
        "gray144": hashlib.sha256(ink).hexdigest(),
    }


def preflight(data):
    with pdf.open(stream=data, filetype="pdf") as doc:
        require(
            not doc.embfile_names() and not doc.get_ocgs(),
            "attachments or optional layers",
        )
        return [inspect_page(p) for p in doc]


def check_book(name, data):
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
                        text.split("Section B")[-2].count("\n" + letter + ".\n") == 20,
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


def solve_area(data):
    """Recover the printed quadratic and integrate between its roots using Simpson's rule."""
    with pdf.open(stream=data, filetype="pdf") as d:
        for page in d:
            s = unicodedata.normalize("NFKC", page.get_text()).replace("−", "-")
            if "area enclosed" not in s:
                continue
            inspect_page(page)
            chars = [
                (unicodedata.normalize("NFKC", chr(c)), x, y)
                for t in page.get_texttrace()
                for c, _, (x, y), _ in t["chars"]
                if not chr(c).isspace()
            ]
            line = "".join(c for c, x, y in chars).replace("−", "-")
            mo = re.search(r"f\(x\)=(\d*)x(2)-(\d+)x\+(\d+)\.", line)
            require(mo, "quadratic")
            i = mo.start(2)
            require(
                chars[i][2] < chars[i - 1][2] - 2
                and abs(chars[i - 1][2] - chars[i + 1][2]) < 1,
                "superscript",
            )
            a, b, c = int(mo[1] or 1), -int(mo[3]), int(mo[4])
            h = -b / (2 * a)
            r = math.sqrt(h * h - c / a)
            return h - r, h + r, -4 * r * (a * h * h + b * h + c) / 3
    raise ValueError("unsupported question")

"""Check the canonical SVG against an independently rendered page."""

from collections import Counter
from math import hypot

from .modelling import require
from .vector import content, path_points, pos


def inspect(svg):
    import pymupdf

    visual = content(svg)
    with pymupdf.open(stream=svg, filetype="svg") as document:
        page = document[0]
        raster = page.get_pixmap(alpha=False)
        spans = [
            span
            for block in page.get_text("dict")["blocks"]
            if "lines" in block
            for line in block["lines"]
            for span in line["spans"]
        ]
        expected = Counter(el.text for el in visual["text"])
        actual = Counter(span["text"] for span in spans)
        require(
            actual == expected,
            "A visible SVG label is missing or changed in the rendered page.",
        )
        boxes = [pymupdf.Rect(span["bbox"]) for span in spans]
        require(
            all(page.rect.contains(box) for box in boxes),
            "A rendered label is clipped.",
        )
        for i, box in enumerate(boxes):
            for other in boxes[i + 1 :]:
                overlap = (box & other).get_area()
                require(
                    overlap <= 0.12 * min(box.get_area(), other.get_area()),
                    "Rendered mathematical labels overlap.",
                )

        px = raster.samples
        width, height = raster.width, raster.height
        markers = [pos(e, "cx", "cy", "r") for e in visual["circle"]]
        for element, (x, y, radius) in zip(visual["circle"], markers, strict=True):
            require(
                radius < x < width - radius and radius < y < height - radius,
                "A rendered endpoint is clipped.",
            )
            colour = element.attrib["fill"]
            rgb = tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))
            offset = 3 * (y * width + x)
            require(
                sum(
                    abs(a - b)
                    for a, b in zip(px[offset : offset + 3], rgb, strict=True)
                )
                <= 90,
                "The rendered endpoint open/closed cue is hidden.",
            )

        def matches(x, y, rgb):
            for yy in range(max(0, y - 2), min(height, y + 3)):
                for xx in range(max(0, x - 2), min(width, x + 3)):
                    j = 3 * (yy * width + xx)
                    if (
                        sum(abs(a - b) for a, b in zip(px[j : j + 3], rgb, strict=True))
                        <= 110
                    ):
                        return True
            return False

        for element in (*visual["path"], *visual["line"]):
            colour = element.attrib["stroke"]
            rgb = tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))
            if element.tag.endswith("line"):
                x, y, a, b = pos(element, "x1", "y1", "x2", "y2")
                check = (
                    (round(x + (a - x) * k / 8), round(y + (b - y) * k / 8))
                    for k in range(1, 8)
                )
                check = (
                    (xx, yy)
                    for xx, yy in check
                    if not any(
                        hypot(xx - mx, yy - my) <= r + 2 for mx, my, r in markers
                    )
                )
            else:
                start, *segments = path_points(element)
                points = []
                for c, p, d, q, a, b in segments:
                    x, y = start
                    steps = max(4, min(90, round(hypot(a - x, b - y) / 8)))
                    for k in range(1, steps):
                        u = k / steps
                        v = 1 - u
                        xx = round(
                            x * v**3 + 3 * c * u * v * v + 3 * d * u * u * v + a * u**3
                        )
                        yy = round(
                            y * v**3 + 3 * p * u * v * v + 3 * q * u * u * v + b * u**3
                        )
                        points.append((xx, yy))
                    start = (a, b)
                check = iter(points)
            points = tuple(check)
            missing = tuple((x, y) for x, y in points if not matches(x, y, rgb))
            require(
                len(missing) <= len(points) // 30,
                f"Rendered ink does not follow the SVG geometry at {missing[:3]}.",
            )
        return raster.tobytes("png")

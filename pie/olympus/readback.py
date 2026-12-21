"""Only reads final student bytes. No author modules, keys, templates or retrieval."""

import re
import unicodedata
import uuid
from fractions import Fraction

import pymupdf


def norm(text):
    return unicodedata.normalize("NFKC", text).replace("−", "-")


def text(page):
    spans = [
        s
        for b in page.get_text("dict")["blocks"]
        for l in b.get("lines", [])
        for s in l["spans"]
        if 50 < s["origin"][1] < 790 and s["text"].strip()
    ]
    out = []
    skip = 0
    for i, s in enumerate(spans):
        if skip:
            skip -= 1
            continue
        t = norm(s["text"])
        if t.endswith("∫") and i + 2 < len(spans):
            top, low = spans[i + 1 : i + 3]
            y = s["origin"][1]
            if top["size"] < 7 and low["size"] < 7 and i + 3 < len(spans):
                bottom = spans[i + 3]
                if (
                    top["origin"][1] < low["origin"][1] < y < bottom["origin"][1]
                    and bottom["size"] < 10
                ):
                    out.append(
                        t
                        + "_("
                        + norm(bottom["text"])
                        + ")^("
                        + norm(top["text"])
                        + "/"
                        + norm(low["text"])
                        + ")"
                    )
                    skip = 3
                    continue
            if (
                top["size"] < 10
                and low["size"] < 10
                and top["origin"][1] < y < low["origin"][1]
            ):
                out.append(
                    t + "_(" + norm(low["text"]) + ")^(" + norm(top["text"]) + ")"
                )
                skip = 2
                continue
        if s["size"] < 10 and t.strip() not in ("′", "″"):
            u = spans[i + 1] if i + 1 < len(spans) else None
            if (
                u
                and u["size"] < 10
                and u["text"].strip() not in ("′", "″")
                and abs(u["origin"][0] - s["origin"][0]) < 16
                and 7 < u["origin"][1] - s["origin"][1] < 11
            ):
                t = t + "/" + norm(u["text"])
                skip = True
            elif i and spans[i - 1]["origin"][1] - s["origin"][1] > 2:
                t = "^(" + t + ")"
            elif (
                i
                and s["origin"][1] - spans[i - 1]["origin"][1] > 2
                and t.strip().isdigit()
            ):
                t = "_(" + t + ")"
        out.append(t)
    return "\n".join(out)


def chart(page):
    paths = page.get_drawings()
    lines = [p["rect"] for p in paths if p["type"] == "s" and len(p["items"]) == 2]
    traces = [p for p in paths if p["type"] == "s" and len(p["items"]) > 100]
    dots = [r["rect"] for r in paths if r["type"] == "f" and 4 < r["rect"].width < 5]
    if dots and not traces:
        if len(dots) != 12:
            raise ValueError("incomplete point plot")
        axes = sorted(
            [l for l in lines if l.height > 80 and l.width < 0.1], key=lambda x: x.x0
        )
        if len(axes) != 2:
            raise ValueError("paired axes")
        values = []
        for axis in axes:
            (line,) = [
                l
                for l in lines
                if l.height < 0.1
                and abs(l.width - axis.height) < 0.1
                and l.x0 < axis.x0 < l.x1
            ]
            step = min(
                l.x0 - axis.x0
                for l in lines
                if 2 < l.height < 6
                and l.width < 0.1
                and axis.x0 < l.x0 < line.x1
                and l.y0 < line.y0 < l.y1
            )
            pts = [
                (
                    (d.x0 + d.x1 - 2 * axis.x0) / (2 * step),
                    (2 * line.y0 - d.y0 - d.y1) / (2 * step),
                )
                for d in dots
                if line.x0 < d.x0 < line.x1
            ]
            if sorted(round(u) for u, _ in pts) != list(range(1, 7)) or any(
                abs(z - round(z)) > 0.03 or not 1 <= round(z) <= 6
                for pair in pts
                for z in pair
            ):
                raise ValueError("point scale")
            values.append([str(round(v)) for u, v in sorted(pts)])
        return {
            "discrete_table": [
                [str(i + 1), v] for row in values for i, v in enumerate(row)
            ],
            "notes": [
                "Left panel: " + str(values[0]),
                "Right panel: " + str(values[1]),
                "Both horizontal scales run from 1 through 6.",
            ],
            "source_verified": True,
            "extraction_method": "PDF vector centres and axis ticks",
        }
    if not traces:
        if page.get_images() or any(l.height > 75 and l.width < 0.1 for l in lines):
            raise ValueError("unrecognised visual")
        return None
    (trace,) = traces
    x0 = max(lines, key=lambda l: l.height).x0
    y0 = max(lines, key=lambda l: l.width).y0
    step = min(
        l.x0 - x0
        for l in lines
        if 2 < l.height < 9 and l.width < 0.1 and l.x0 > x0 and l.y0 < y0 < l.y1
    )
    pts = sorted(
        {
            (round((p.x - x0) / step, 4), round((y0 - p.y) / step, 4))
            for _, p, _ in trace["items"]
        }
    )
    if len(pts) < 150 or step < 10:
        raise ValueError("missing trace")
    shade = any(p["type"] == "f" and len(p["items"]) > 100 for p in paths)
    return {
        "points": [[str(x), str(y)] for x, y in pts],
        "x_intercepts": [str(x) for x, y in pts if y == 0],
        "y_intercept": next((str(y) for x, y in pts if x == 0), None),
        "shaded_intervals": [[str(pts[0][0]), str(pts[-1][0])]] if shade else [],
        "source_verified": True,
        "uncertainty_notes": ["Sampled ink, not exact symbolic values."],
        "extraction_method": "vector vertices relative to numbered unit ticks",
    }


def extract(data):
    entries = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        instructions = text(doc[0]).split("Instructions")[-1].split("Name")[0]
        tech = "examination 2" in doc[1].get_text()
        section = "I"
        for page in list(doc)[1:]:
            body = text(page)
            if "Section A" in body:
                section = "A"
            if "Section B" in body:
                section = "B"
            evidence = chart(page)
            if "continued" in body:
                if evidence:
                    raise ValueError("second visual on continuation")
                entries[-1][2] += "\n" + body.split("continued", 1)[1]
                continue
            pieces = re.split(r"Question (\d+)\n", body)
            for n, chunk in zip(pieces[1::2], pieces[2::2], strict=True):
                entries.append([section, n, chunk, evidence])
    requests = {}
    for section, n, chunk, evidence in entries:
        uid = section + n
        options = []
        parts = []
        marks = 1
        if section == "A":
            fields = re.split(r"\n([A-E])\.\n", chunk)
            if fields[1::2] != list("ABCDE"):
                raise ValueError("choice labels")
            options = [str(Fraction("".join(v.split()))) for v in fields[2::2]]
            if len(set(options)) != 5:
                raise ValueError("choice collision")
            chunk = fields[0]
        else:
            marks = int(chunk.split()[0])
            fields = re.split(r"\n([a-f])\.\n", chunk)
            for k, body in zip(fields[1::2], fields[2::2], strict=True):
                amount = re.search(r"\n(\d+) marks?", body)
                if not amount:
                    raise ValueError("lost mark")
                parts.append(
                    {
                        "label": k,
                        "marks": int(amount[1]),
                        "text": " ".join(body[: amount.start()].split()),
                    }
                )
            if sum(q["marks"] for q in parts) != marks:
                raise ValueError("part total " + uid)
        visual = evidence is not None
        requests[uid] = {
            "problem_id": uuid.uuid4().hex,
            "question_type": {
                "A": "multiple choice",
                "I": "short answer",
                "B": "extended response",
            }[section],
            "student_text": " ".join((instructions + "\n" + chunk).split()),
            "options": options,
            "parts": parts,
            "marks": marks,
            "has_figure": visual,
            "visual_evidence": evidence,
        }
    if sum(r["marks"] for r in requests.values()) != (80 if tech else 40):
        raise ValueError("incomplete exam")
    return requests

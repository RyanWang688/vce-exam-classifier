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
    skip = False
    for i, s in enumerate(spans):
        if skip:
            skip = False
            continue
        t = norm(s["text"])
        if s["size"] < 10 and t.strip().isdigit():
            u = spans[i + 1] if i + 1 < len(spans) else None
            if (
                u
                and u["size"] < 10
                and u["text"].strip().isdigit()
                and abs(u["origin"][0] - s["origin"][0]) < 16
                and 7 < u["origin"][1] - s["origin"][1] < 11
            ):
                t = t + "/" + u["text"]
                skip = True
            elif i and spans[i - 1]["origin"][1] - s["origin"][1] > 2:
                t = "^" + t
        out.append(t)
    return "\n".join(out)


def extract(data):
    entries = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        instructions = text(doc[0])
        tech = "examination 2" in doc[1].get_text()
        section = "I"
        for page in list(doc)[1:]:
            body = text(page)
            if "Section A" in body:
                section = "A"
            if "Section B" in body:
                section = "B"
            if "continued" in body:
                entries[-1][2] += "\n" + body.split("continued", 1)[1]
                continue
            pieces = re.split(r"Question (\d+)\n", body)
            for n, chunk in zip(pieces[1::2], pieces[2::2], strict=True):
                entries.append([section, n, chunk])
    requests = {}
    for section, n, chunk in entries:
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
        visual = "shaded sheet" in chunk or "graphs show two functions" in chunk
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
        }
    if sum(r["marks"] for r in requests.values()) != (80 if tech else 40):
        raise ValueError("incomplete exam")
    return requests

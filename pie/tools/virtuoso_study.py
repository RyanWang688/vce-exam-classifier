"""Page structure measurements only. CC1 authoring process, never run in evaluation."""

import re
from collections import Counter, defaultdict
from statistics import median

import pymupdf
from vce_pie.oracle.exam_learning import authorised, extract


def measure():
    c = authorised()
    totals = defaultdict(Counter)
    spaces = defaultdict(list)
    for r in c.catalog():
        data = c.read(r["sha"])
        form = str(r["exam"])
        t = totals[form]
        t["papers"] += 1
        for q in extract(data, form, r["sha"]):
            t["early" if q.early else "later"] += 1
            if set(q.words) & {
                "hence",
                "explain",
                "justify",
                "show",
                "verify",
                "state",
            }:
                t["reason_early" if q.early else "reason_later"] += 1
        with pymupdf.open(stream=data, filetype="pdf") as d:
            for p in d:
                t["pages"] += 1
                s = p.get_text()
                if not re.search(r"(?i)question|\bmarks?\b", s):
                    continue
                t["task_pages"] += 1
                paths = p.get_drawings()
                if any(
                    len(x["items"]) >= 4
                    and x["rect"].height > 24
                    and x["rect"].width > 25
                    for x in paths
                ):
                    t["vector_candidate"] += 1
                if re.search(
                    r"(?i)\b(minutes?|metres?|hours?|seconds?|litres?|dollars?)\b", s
                ):
                    t["context"] += 1
                if re.search(r"(?i)\b(graph|curve|diagram|shown|sketch)\b", s):
                    t["visual"] += 1
                if all(re.search(r"(?m)^" + a + r"\.", s) for a in "ABCDE"):
                    t["ABCDE"] += 1
                w = p.get_text("words")
                for x, y, _, _, word, *rest in w:
                    if x > 420 and word in ("mark", "marks"):
                        stops = [
                            b
                            for a, b, _, _, z, *_ in w
                            if a < 115
                            and b > y + 9
                            and re.fullmatch(r"[a-h]\.|Question|i{1,3}\.", z)
                        ]
                        if stops:
                            spaces[form].append(round(min(stops) - y))
    for k, v in totals.items():
        print(k, v, len(spaces[k]), median(spaces[k]) if spaces[k] else None)


if __name__ == "__main__":
    measure()

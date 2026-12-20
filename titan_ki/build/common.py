"""Shared helpers for TITAN knowledge builds.

Builds read local sources (paths given on the command line, never hard-coded)
and write derived, text-free artefacts into titan_ki/data. Nothing here writes
to the corpus store, the bank or any other engine's tree.
"""

import hashlib
import json
import math
import random
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

DATA = Path(__file__).resolve().parents[1] / "data"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def write_json(name, obj):
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / name
    compact = name in ("questions.json", "similarity_index.json", "curriculum_graph.json")
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, **({"separators": (",", ":")} if compact else {"indent": 1}))
    path.write_text(text + "\n", encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def docx_blocks(path):
    """Yield (index, kind, style, payload) for top-level body children.

    kind 'p' -> payload is text, kind 'tbl' -> payload is list of rows of cell text.
    """
    body = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml")).find(W + "body")
    for i, node in enumerate(body):
        if node.tag == W + "p":
            s = node.find(f"{W}pPr/{W}pStyle")
            style = s.get(W + "val") if s is not None else ""
            text = "".join(n.text or "" for n in node.iter() if n.tag in (W + "t", M + "t"))
            yield i, "p", style, text.replace("\u2061", "").strip()
        elif node.tag == W + "tbl":
            rows = []
            for r in node.findall(W + "tr"):
                rows.append(["".join(t.text or "" for t in c.iter(W + "t")).strip() for c in r.findall(W + "tc")])
            yield i, "tbl", "", rows


def label_of(text, words=9):
    """A short locator label: the first words of an official dot point.

    Kept short on purpose; the full official wording stays in the local source.
    """
    t = re.sub(r"\s+", " ", text).strip().rstrip(":;,.")
    parts = t.split(" ")
    return " ".join(parts[:words]) + (" …" if len(parts) > words else "")


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def summarise(values, seed=0, reps=2000, unit="papers"):
    """Mean, sd, median, quartiles and a bootstrap 95% CI of the mean over the given unit."""
    v = [x for x in values if x is not None]
    n = len(v)
    if n == 0:
        return {"n": 0}
    v.sort()
    mean = sum(v) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in v) / (n - 1)) if n > 1 else None
    q = lambda p: v[min(n - 1, max(0, int(round(p * (n - 1)))))]
    out = {"n": n, "mean": round(mean, 4), "sd": None if sd is None else round(sd, 4),
           "median": q(0.5), "q1": q(0.25), "q3": q(0.75), "min": v[0], "max": v[-1]}
    if n >= 3:
        rng = random.Random(seed)
        means = sorted(sum(rng.choice(v) for _ in range(n)) / n for _ in range(reps))
        out["ci95_mean"] = [round(means[int(0.025 * reps)], 4), round(means[int(0.975 * reps) - 1], 4)]
        out["ci_method"] = ("bootstrap over papers (papers are the resampling unit)" if unit == "papers"
                            else "bootstrap over items; ignores within-paper correlation, so the interval is too narrow")
    return out

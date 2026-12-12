"""SRCA — Source–Render Conservation Audit (TITAN, research prototype, read-only).

Question: can we find silent losses, invented characters and mis-attached structure in the pipeline's
output WITHOUT a human reference, by comparing two independent views of the same question?

  * source view  : the PDF's own character layer inside the question's crop regions (pdfplumber),
                   with position, size and baseline of every glyph.
  * output view  : the question text the pipeline produced, with every math segment rendered by KaTeX
                   (tools/corpus/render_layout.mjs) so each output character also has a size and position.

The pipeline's internal bookkeeping (ATLAS L0 fates, L1–L3 shadows) is deliberately NOT used, so the
audit can disagree with the pipeline's opinion of itself.

Three checks per question:
  C1 conservation : multiset of content characters, source vs output -> missing / extra.
  C2 routing      : evidence the source view cannot see -> bitmaps inside text lines, pages without a
                    text layer, Word input. These questions are 'unmeasured', never 'clean'.
  C3 relation     : characters aligned between the two views; for consecutive aligned pairs inside one
                    output math segment, the vertical relation (raised / level / lowered) and size relation
                    (smaller / same / larger) must agree; characters that sit side by side on the page must
                    not be split onto different output lines.

Usage:
  python tools/corpus/srca.py extract --run <snapshot> --split <split.json> --set dev --out <dir> [--papers list.json]
  node   tools/corpus/render_layout.mjs <dir>/render-in.json <dir>/render-out.json
  python tools/corpus/srca.py audit --dir <dir>
Outputs stay outside the repo (they contain exam text).
"""
from __future__ import annotations

import argparse
import collections
import difflib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import whole_question_diff as wqd  # noqa: E402

# ---------------------------------------------------------------- character classes
FOLD = {"\\": "∖", "µ": "μ", "−": "-", "–": "-", "—": "-", "‐": "-", "‒": "-", "∗": "*", "′": "'", "’": "'", "‘": "'", "“": '"', "”": '"',
        "ˆ": "^", "ℓ": "l", "ϕ": "φ", "ϑ": "θ", "ε": "ϵ", "∶": ":", "⋅": "·", "∙": "·", "•": "·", "ℝ": "R", "ℤ": "Z",
        "ℕ": "N", "ℚ": "Q", "ℂ": "C", "≦": "≤", "≧": "≥", "⩽": "≤", "⩾": "≥", " ": " "}
# Not content for conservation: brackets (often drawn as vector pieces or SVG), radicals, bars, punctuation, spacing.
IGNORE = set("()[]{}|⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎧⎨⎩⎪⎫⎬⎭⎮⌠⌡√∣‖,.;:'\"`!?·…_~​﻿ ") | {"�"}
ZERO_WIDTH = {"​", "‌", "‍", "﻿"}


# Adobe Symbol encoding for glyphs exposed in the private use area (U+F020-F0FF) by Symbol-type fonts.
_SYM_L = dict(zip("abcdefghijklmnopqrstuvwxyz", "αβχδεφγηιϕκλμνοπθρστυϖωξψζ"))
_SYM_U = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ"))
_SYM_X = {0x2D: "−", 0x22: "∀", 0x24: "∃", 0x27: "∋", 0x2A: "∗", 0x40: "≅", 0x5E: "⊥", 0x60: "‾", 0x7E: "∼",
          0xA1: "ϒ", 0xA2: "′", 0xA3: "≤", 0xA5: "∞", 0xAB: "↔", 0xAC: "←", 0xAD: "↑", 0xAE: "→", 0xAF: "↓", 0xB0: "°",
          0xB1: "±", 0xB2: "″", 0xB3: "≥", 0xB4: "×", 0xB5: "∝", 0xB6: "∂", 0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBA: "≡",
          0xBB: "≈", 0xBC: "…", 0xC6: "∅", 0xC7: "∩", 0xC8: "∪", 0xC9: "⊃", 0xCA: "⊇", 0xCC: "⊂", 0xCD: "⊆", 0xCE: "∈",
          0xCF: "∉", 0xD0: "∠", 0xD5: "∏", 0xD6: "√", 0xD7: "⋅", 0xD8: "¬", 0xD9: "∧", 0xDA: "∨", 0xDB: "⇔", 0xDE: "⇒",
          0xE5: "∑", 0xF2: "∫"}


def symbol_char(ch: str, font: str) -> str:
    """Raw PDF character -> what it shows. Unidentifiable glyphs become U+FFFD (counted, never guessed)."""
    if ch.startswith("(cid:"):
        return "\ufffd"
    o = ord(ch[0]) if len(ch) == 1 else 0
    if 0xF8E5 <= o <= 0xF8FF:  # bracket / brace extension pieces
        return "("
    if 0xF020 <= o <= 0xF0FF:
        if "symbol" not in (font or "").lower():
            return "\ufffd"
        c = o - 0xF000
        if 0xE6 <= c <= 0xFE and c != 0xF2:  # bracket / brace pieces
            return "("
        if c in _SYM_X:
            return _SYM_X[c]
        a = chr(c)
        return _SYM_L.get(a) or _SYM_U.get(a) or a
    if 0xE000 <= o <= 0xF8FF or o < 0x20:
        return "\ufffd"
    if "symbol" in (font or "").lower() and 0xA0 <= o <= 0xFF:  # Symbol font addressed with Latin-1 codes
        if 0xE6 <= o <= 0xFE and o not in (0xF2,):  # bracket / brace / integral pieces
            return "("
        # other Latin-1 code points in Symbol-named fonts usually carry a correct ToUnicode (µ, °, ±): keep them
    return ch


def norm(ch: str) -> str:
    ch = FOLD.get(ch, ch)
    if len(ch) == 1 and ord(ch) >= 0x1D400:  # mathematical alphanumerics -> plain letter / digit
        ch = unicodedata.normalize("NFKC", ch)
    return ch


def content(ch: str) -> bool:
    return bool(ch) and ch not in IGNORE and not ch.isspace()


# ---------------------------------------------------------------- output side
SEG = re.compile(r"\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)


def segments(text: str):
    """[(kind, payload)] with kind 'prose' or 'math'; math payload is the TeX inside \\( \\) / \\[ \\]."""
    out, pos = [], 0
    for m in SEG.finditer(text):
        if m.start() > pos:
            out.append(("prose", text[pos:m.start()]))
        out.append(("math", m.group(1) if m.group(1) is not None else m.group(2), m.group(2) is not None))
        pos = m.end()
    if pos < len(text):
        out.append(("prose", text[pos:]))
    return out


# ---------------------------------------------------------------- source side
def page_repeats(pdf) -> set:
    """Running headers / footers: the same text at the same height on >= 3 pages (or half the pages)."""
    seen = collections.Counter()
    for pg in pdf.pages:
        lines = collections.defaultdict(str)
        for c in pg.chars:
            lines[round(c["top"] / 4)] += c["text"]
        for k, v in lines.items():
            v = re.sub(r"\d+", "#", v.strip())
            if len(v) >= 3:
                seen[(k, v)] += 1
    need = 3
    return {k for k, n in seen.items() if n >= need}


HEAD = re.compile(r"^(question|section|q)\s*\d", re.I)


def windows(questions, npages):
    """Independent reading window per question: from its own start to the next question's start.
    The pipeline's crop regions are NOT used as the boundary (they can be narrower than the text it emits)."""
    starts = []
    for i, q in enumerate(questions):
        regs = ((q.get("crop") or {}).get("regions")) or []
        if regs and regs[0].get("page"):
            starts.append((regs[0]["page"], regs[0].get("topRatio") or 0, i))
    starts.sort()
    win = {}
    for k, (p, t, i) in enumerate(starts):
        p2, t2 = (starts[k + 1][0], starts[k + 1][1]) if k + 1 < len(starts) else (npages, 1.0)
        spans = []
        for pg in range(p, p2 + 1):
            a = t if pg == p else 0.0
            b = t2 if pg == p2 else 1.0
            if pg == p2 and k + 1 < len(starts) and b <= a:
                continue
            spans.append({"page": pg, "topRatio": a, "cutBottom": b})
        win[i] = spans
    return win


def source_chars(pdf, q: dict, repeats: set, spans=None, figs_by_page=None):
    regs = spans if spans is not None else (((q.get("crop") or {}).get("regions")) or [])
    figs = q.get("figures") or []
    heading = (q.get("crop") or {}).get("heading") or None
    chars, routing = [], collections.Counter()
    for g in regs:
        pno = g.get("page")
        if not pno or pno > len(pdf.pages):
            routing["bad_region"] += 1
            continue
        pg = pdf.pages[pno - 1]
        W, H = float(pg.width), float(pg.height)
        y0, y1 = (g.get("topRatio") or 0) * H, (g.get("cutBottom") or 1) * H
        fig_boxes = (figs_by_page or {}).get(pno) or [f["box_2d"] for f in figs if f.get("page") == pno and f.get("box_2d")]
        if not pg.chars:
            routing["no_text_layer_page"] += 1
        inside = [c for c in pg.chars if c["top"] >= y0 - 1 and c["bottom"] <= y1 + 1]
        # a page covered by one picture whose text layer is an OCR overlay: the 'source' is itself a guess
        if pg.chars and any((im["x1"] - im["x0"]) * (im["bottom"] - im["top"]) >= 0.6 * W * H for im in pg.images):
            routing["scan_ocr_layer"] += 1
        # glyph-sized curve clusters: text set as vector outlines, invisible to the character layer
        med = sorted(c["size"] for c in inside)[len(inside) // 2] if inside else 10.0
        glyphish = [cv for cv in pg.curves if cv["top"] >= y0 and cv["bottom"] <= y1 and (cv["x1"] - cv["x0"]) < 2 * med and (cv["bottom"] - cv["top"]) < 2 * med]
        if len(glyphish) >= 5:
            routing["outline_glyphs"] += len(glyphish)
        # tall drawn marks: integral signs, brackets and bars drawn as paths (identity unknown: weak evidence)
        for cv in list(pg.curves) + [l for l in pg.lines if (l["bottom"] - l["top"]) > (l["x1"] - l["x0"])]:
            h, w = cv["bottom"] - cv["top"], cv["x1"] - cv["x0"]
            if not (cv["top"] >= y0 and cv["bottom"] <= y1 and 1.2 * med <= h <= 6 * med and w <= 0.8 * h):
                continue
            cx = (cv["x0"] + cv["x1"]) / 2 / W * 1000
            cyy = (cv["top"] + cv["bottom"]) / 2 / H * 1000
            if any(b[0] <= cyy <= b[2] and b[1] <= cx <= b[3] for b in fig_boxes):
                continue
            chars.append({"ch": "⟨tall⟩", "raw": "", "drawn": True, "infig": False, "font": "", "x0": cv["x0"], "x1": cv["x1"], "top": cv["top"],
                          "bottom": cv["bottom"], "base": cv["bottom"], "size": med, "page": pno})
        # minus signs drawn as short rules: visual evidence of '-' (fraction bars have glyphs both above and below)
        cand = [rl for rl in list(pg.rects) + list(pg.lines) if rl["bottom"] - rl["top"] <= 1.5]
        col = collections.Counter((round(rl["x0"]), round(rl["x1"] - rl["x0"])) for rl in cand)
        seen_r = set()
        for rl in cand:
            h, w = rl["bottom"] - rl["top"], rl["x1"] - rl["x0"]
            if col[(round(rl["x0"]), round(w))] >= 3:  # a column of equal short rules: axis ticks, not minus signs
                continue
            kk = (round(rl["x0"]), round(rl["top"]))
            if kk in seen_r:
                continue
            seen_r.add(kk)
            cx = (rl["x0"] + rl["x1"]) / 2 / W * 1000
            cyy = (rl["top"] + rl["bottom"]) / 2 / H * 1000
            if any(b[0] <= cyy <= b[2] and b[1] <= cx <= b[3] for b in fig_boxes):
                continue
            if not (rl["top"] >= y0 and rl["bottom"] <= y1 and h <= 1.5 and 0.25 * med <= w <= 1.1 * med):
                continue
            mid = (rl["top"] + rl["bottom"]) / 2
            over = [c for c in inside if c["x1"] > rl["x0"] + 0.5 and c["x0"] < rl["x1"] - 0.5]
            above = any(mid - 1.2 * med < c["bottom"] <= mid + 0.5 for c in over)
            below = any(mid - 0.5 <= c["top"] < mid + 1.2 * med for c in over)
            if above and below:
                continue
            chars.append({"ch": "-", "raw": "-", "drawn": True, "infig": False, "font": "", "x0": rl["x0"], "x1": rl["x1"], "top": mid - 0.35 * med, "bottom": mid + 0.1 * med,
                          "base": mid + 0.25 * med, "size": med, "page": pno})
        # bitmaps that sit inside a text line: formulas set as pictures (Q2 class)
        for im in pg.images:
            if im["top"] < y0 or im["bottom"] > y1:
                continue
            h = im["bottom"] - im["top"]
            if h <= 0 or h > 40:
                continue
            same_line = [c for c in inside if c["top"] < im["bottom"] and c["bottom"] > im["top"] and (abs(c["x1"] - im["x0"]) < 30 or abs(c["x0"] - im["x1"]) < 30)]
            if same_line:
                routing["bitmap_in_text_line"] += 1
        for im in pg.images:
            if im["top"] >= y0 and im["bottom"] <= y1 and 0 < im["bottom"] - im["top"] < 80:
                cx = (im["x0"] + im["x1"]) / 2 / W * 1000
                cyi = (im["top"] + im["bottom"]) / 2 / H * 1000
                if not any(b[0] <= cyi <= b[2] and b[1] <= cx <= b[3] for b in fig_boxes):
                    routing["small_image"] += 1
        # line keys for running headers / footers
        lines = collections.defaultdict(str)
        for c in inside:
            lines[round(c["top"] / 4)] += c["text"]
        drop_lines = {k for k, v in lines.items() if (k, re.sub(r"\d+", "#", v.strip())) in repeats}
        for c in inside:
            if round(c["top"] / 4) in drop_lines:
                continue
            cx, cy = (c["x0"] + c["x1"]) / 2 / W * 1000, (c["top"] + c["bottom"]) / 2 / H * 1000
            infig = any(b[0] <= cy <= b[2] and b[1] <= cx <= b[3] for b in fig_boxes)
            if heading and heading.get("page") == pno and heading["top"] * H - 2 <= c["top"] and c["bottom"] <= heading["bottom"] * H + 2 \
                    and heading["left"] * W - 2 <= c["x0"] and c["x1"] <= heading["right"] * W + 2:
                continue
            base = c["matrix"][5] if c.get("matrix") else c["bottom"]
            # pdfplumber matrix is in PDF space (origin bottom-left); convert to top-down
            base = H - base if c.get("matrix") else base
            if not c.get("upright", True):  # vertical margin text ('do not write in this area')
                continue
            t = symbol_char(c["text"], c.get("fontname"))
            for ch in (unicodedata.normalize("NFKC", t) if t in ("ﬁ", "ﬂ", "ﬀ", "ﬃ", "ﬄ") else t):
                chars.append({"ch": norm(ch), "raw": ch, "drawn": False, "infig": infig, "font": (c.get("fontname") or "").split("+")[-1], "x0": c["x0"], "x1": c["x1"], "top": c["top"], "bottom": c["bottom"],
                              "base": base, "size": float(c.get("size") or (c["bottom"] - c["top"])), "page": pno})
    return chars, routing


# ---------------------------------------------------------------- C5: layout roles (v4)
# Conservation cannot see text that is really on the page but is not part of the question (axis labels, diagram
# labels, running headers, 'continued' markers). C5 gives every page line a role from page evidence alone - never
# from the pipeline's own figure boxes - and asks whether an output line is made only of non-body text.
FURNITURE = re.compile(r"\b(cont(inued|['’]?d)|turn\s*over|working\s*space|end\s*of\s*(section|question|booklet|core|paper)|"
                       r"do\s*not\s*write|extra\s*space|this\s*page\s*is\s*blank)\b", re.I)


def graphic_regions(pg):
    """Boxes of drawn graphics on a page: connected clusters of drawing objects that contain curves, diagonal lines or
    a picture, and are big enough to be a figure (not a drawn integral sign or bracket)."""
    W, H = float(pg.width), float(pg.height)
    objs = []
    for cv in pg.curves:
        objs.append((cv["x0"], cv["top"], cv["x1"], cv["bottom"], True))
    for l in pg.lines:
        diag = abs(l["x1"] - l["x0"]) > 2 and abs(l["bottom"] - l["top"]) > 2
        objs.append((l["x0"], l["top"], l["x1"], l["bottom"], diag))
    for r in pg.rects:
        objs.append((r["x0"], r["top"], r["x1"], r["bottom"], False))
    for im in pg.images:
        if (im["x1"] - im["x0"]) * (im["bottom"] - im["top"]) < 0.6 * W * H and im["bottom"] - im["top"] >= 40:
            objs.append((im["x0"], im["top"], im["x1"], im["bottom"], True))
    pad = 12
    boxes = []  # union-find by repeated merging of padded boxes
    for o in objs:
        b = [o[0], o[1], o[2], o[3], o[4], 1]
        merged = True
        while merged:
            merged = False
            for k, c in enumerate(boxes):
                if b[0] - pad <= c[2] and c[0] - pad <= b[2] and b[1] - pad <= c[3] and c[1] - pad <= b[3]:
                    b = [min(b[0], c[0]), min(b[1], c[1]), max(b[2], c[2]), max(b[3], c[3]), b[4] or c[4], b[5] + c[5]]
                    boxes.pop(k)
                    merged = True
                    break
        boxes.append(b)
    return [b[:4] for b in boxes if b[4] and b[2] - b[0] >= 80 and b[3] - b[1] >= 60 and b[3] - b[1] < 0.9 * H]


def role_lines(pdf, spans, repeats):
    """Every visual line in the question's reading window, with a role: body / figure / header / furniture."""
    out = []
    for g in spans or []:
        pno = g.get("page")
        if not pno or pno > len(pdf.pages):
            continue
        pg = pdf.pages[pno - 1]
        W, H = float(pg.width), float(pg.height)
        y0, y1 = (g.get("topRatio") or 0) * H, (g.get("cutBottom") or 1) * H
        regions = graphic_regions(pg)
        cs = sorted((c for c in pg.chars if c["top"] >= y0 - 1 and c["bottom"] <= y1 + 1 and c.get("upright", True)), key=lambda c: (c["bottom"], c["x0"]))
        lines = []
        for c in cs:
            if lines and abs(c["bottom"] - lines[-1][-1]["bottom"]) <= 0.4 * float(c.get("size") or 10):
                lines[-1].append(c)
            else:
                lines.append([c])
        for ln in lines:
            ln.sort(key=lambda c: c["x0"])
            # split a visual line into runs at wide gaps: a label beside a graph shares the baseline of body text
            runs, cur = [], [ln[0]]
            for a, b in zip(ln, ln[1:]):
                if b["x0"] - a["x1"] > 3 * float(a.get("size") or 10):
                    runs.append(cur)
                    cur = []
                cur.append(b)
            runs.append(cur)
            key_text = "".join(c["text"] for c in ln)
            header = (round(ln[0]["top"] / 4), re.sub(r"\d+", "#", key_text.strip())) in repeats
            for run in runs:
                text, prev = "", None
                for c in run:
                    if prev is not None and c["x0"] - prev["x1"] > 0.2 * float(c.get("size") or 10):
                        text += " "
                    text += symbol_char(c["text"], c.get("fontname"))
                    prev = c
                text = re.sub(r"[\ufffd\u00a0]+", " ", text)  # placeholder glyphs used as word spaces
                x0, x1 = run[0]["x0"], run[-1]["x1"]
                top, bot = min(c["top"] for c in run), max(c["bottom"] for c in run)
                size = float(run[0].get("size") or 10)
                cx, cy = (x0 + x1) / 2, (top + bot) / 2
                if header:
                    role = "header"
                elif FURNITURE.search(text):
                    role = "furniture"
                elif label_like(text) and any(r[0] - 1.5 * size <= cx <= r[2] + 1.5 * size and r[1] - 1.5 * size <= cy <= r[3] + 1.5 * size for r in regions):
                    role = "figure"
                else:
                    role = "body"
                out.append({"text": text.strip(), "role": role, "page": pno})
    return out


def label_like(text):
    """Figure labels are short (a few words) or mostly numbers (tick rows); sentences are body text even beside a graph."""
    words = text.split()
    nums = sum(1 for w in words if re.fullmatch(r"[-−(]?\d+([.:]\d+)?[)%]?", w))
    return len(words) <= 4 or nums >= 0.6 * len(words)


TOKEN = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)?")


def plain_lines(text):
    for raw in (text or "").split("\n"):
        t = re.sub(r"^\s*\[[a-z0-9.]+\]\s*", "", raw)
        t = re.sub(r"\\(operatorname|mathrm|text|textbf|mathbf|displaystyle|left|right|quad|qquad)\b", " ", t)
        t = re.sub(r"\\[a-zA-Z]+", " ", t)
        t = re.sub(r"\\[()\[\]]", " ", t)
        t = re.sub(r"[(\[]?\s*\d+\s*marks?\s*[\])]?|\(?\[?\d+\s*marks?\]?\)?|Total\s*\d+\s*marks?", " ", t, flags=re.I)  # mark counts are kept by convention
        if t.strip():
            yield raw, t


def c5_question(rec):
    roles = rec.get("roles") or []
    body, other = set(), collections.defaultdict(set)
    for ln in roles:
        for tk in TOKEN.findall(ln["text"]):
            (body.add(tk) if ln["role"] == "body" else other[tk].add(ln["role"]))
    hits = []
    for raw, t in plain_lines(rec["text"]):
        tks = TOKEN.findall(t)
        if not tks or not all(tk in other for tk in tks):
            continue
        foreign = [tk for tk in tks if tk not in body and (len(tk) >= 2 or tk[0].isdigit())]
        if foreign:
            hits.append({"line": raw.strip()[:80], "roles": sorted({r for tk in tks for r in other[tk]})})
    return hits


# ---------------------------------------------------------------- C6: structured graphics (v5)
# A separate pass over the same page lines: C5 (v4) roles are left exactly as frozen.
PART_LABEL = re.compile(r"^\(?([a-h]|i{1,3}|iv|vi{0,3}|ix|x)[.)](\s|$)")
ROMAN = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"}
PIECES = set("⎡⎢⎣⎤⎥⎦⎛⎜⎝⎞⎟⎠")


def strokes(pg):
    """Straight strokes on a page: lines plus the thin rectangles some producers use for rules."""
    out = [(float(l["x0"]), float(l["top"]), float(l["x1"]), float(l["bottom"])) for l in pg.lines]
    out += [(float(r["x0"]), float(r["top"]), float(r["x1"]), float(r["bottom"])) for r in pg.rects if min(r["width"], r["height"]) <= 1.5]
    return out


def answer_box_rows(pg):
    """Rows of two or more small boxes on one line (answer boxes such as [ ] x [ ]): (x0, top, x1, bottom)."""
    sq = sorted(((float(r["x0"]), float(r["top"]), float(r["x1"]), float(r["bottom"])) for r in pg.rects
                 if 12 <= r["width"] <= 90 and 12 <= r["height"] <= 60 and 0.6 <= r["width"] / r["height"] <= 3.5),
                key=lambda b: (round(b[1]), b[0]))
    rows = []
    for b in sq:
        for row in rows:
            last = row[-1]
            if abs(b[1] - last[1]) < 3 and abs(b[3] - last[3]) < 3 and 0 < b[0] - last[2] < 60:
                row.append(b)
                break
        else:
            rows.append([b])
    return [(r[0][0], min(b[1] for b in r), r[-1][2], max(b[3] for b in r)) for r in rows if len(r) >= 2]


def is_piece(c):
    """A glyph that is a piece of a tall bracket: Symbol-font extension pieces (often unmapped cids) or bracket chars."""
    t, f = c["text"], (c.get("fontname") or "").lower()
    if t.startswith("(cid:") and "symbol" in f:
        return True
    return symbol_char(t, c.get("fontname")) == "(" and t not in "(" or t in PIECES


def matrices(pg):
    """Boxes of matrices: pairs of tall brackets, drawn either as strokes (a vertical stroke with short ticks at both
    ends) or as a vertical stack of bracket-piece glyphs spanning two or more text rows."""
    cols = []
    S = strokes(pg)
    hori = [s for s in S if s[3] - s[1] <= 1.5 and 1.5 <= s[2] - s[0] <= 12]
    for v in S:
        if v[2] - v[0] <= 1.5 and v[3] - v[1] >= 18:
            x = (v[0] + v[2]) / 2
            ends = [h for h in hori if (abs(h[0] - x) <= 2 or abs(h[2] - x) <= 2)
                    and min(abs((h[1] + h[3]) / 2 - v[1]), abs((h[1] + h[3]) / 2 - v[3])) <= 2]
            if len(ends) >= 2:
                cols.append([x - 1, v[1], x + 1, v[3]])
    pcs = sorted((c for c in pg.chars if is_piece(c)), key=lambda c: (round(float(c["x0"])), float(c["top"])))
    for c in pcs:
        size = float(c.get("size") or 10)
        for col in cols:
            if abs(col[0] - float(c["x0"])) <= 1.5 and -0.5 * size <= float(c["top"]) - col[3] <= 0.5 * size:
                col[3] = max(col[3], float(c["bottom"]))
                col[2] = max(col[2], float(c["x1"]))
                col.append(size)
                break
        else:
            cols.append([float(c["x0"]), float(c["top"]), float(c["x1"]), float(c["bottom"]), size])
    cols = [c[:4] for c in cols if c[3] - c[1] >= 1.8 * (c[4] if len(c) > 4 else 10)]
    cols.sort(key=lambda c: c[0])
    out, used = [], set()
    for i, l in enumerate(cols):
        if i in used:
            continue
        for j in range(i + 1, len(cols)):
            r = cols[j]
            if j not in used and r[0] > l[2] + 4 and abs(r[1] - l[1]) <= 4 and abs(r[3] - l[3]) <= 4:
                out.append((l[0], l[1], r[2], r[3]))
                used |= {i, j}
                break
    return out


def struct_lines(pdf, spans):
    """Runs of the question window that belong to answer boxes or label a matrix, with the part (a, a.i, ...) they sit in."""
    out = []
    part = [None, None]
    for g in spans or []:
        pno = g.get("page")
        if not pno or pno > len(pdf.pages):
            continue
        pg = pdf.pages[pno - 1]
        W, H = float(pg.width), float(pg.height)
        y0, y1 = (g.get("topRatio") or 0) * H, (g.get("cutBottom") or 1) * H
        bands, mats = answer_box_rows(pg), matrices(pg)
        cs = sorted((c for c in pg.chars if c["top"] >= y0 - 1 and c["bottom"] <= y1 + 1 and c.get("upright", True)),
                    key=lambda c: (c["bottom"], c["x0"]))
        lines = []
        for c in cs:
            if lines and abs(c["bottom"] - lines[-1][-1]["bottom"]) <= 0.4 * float(c.get("size") or 10):
                lines[-1].append(c)
            else:
                lines.append([c])
        for ln in lines:
            ln.sort(key=lambda c: c["x0"])
            runs, cur = [], []
            for c in ln:
                if is_piece(c) and any(m[0] - 2 <= float(c["x0"]) <= m[2] + 2 and m[1] - 2 <= float(c["top"]) <= m[3] + 2 for m in mats):
                    if cur:
                        runs.append(cur)
                    cur = []
                    continue
                if cur and c["x0"] - cur[-1]["x1"] > 3 * float(cur[-1].get("size") or 10):
                    runs.append(cur)
                    cur = []
                cur.append(c)
            if cur:
                runs.append(cur)
            if not runs:
                continue
            lab = PART_LABEL.match("".join(c["text"] for c in runs[0]).strip())
            if lab and runs[0][0]["x0"] < 0.3 * W:
                tag = lab.group(1)
                if tag in ROMAN and part[0] and not (tag == "i" and part[1] is None and part[0] == "h"):
                    part[1] = tag
                else:
                    part[0], part[1] = tag, None
            for run in runs:
                text, prev = "", None
                for c in run:
                    if prev is not None and c["x0"] - prev["x1"] > 0.2 * float(c.get("size") or 10):
                        text += " "
                    text += symbol_char(c["text"], c.get("fontname"))
                    prev = c
                text = re.sub(r"[\ufffd\u00a0]+", " ", text).strip()
                if not text:
                    continue
                x0, x1 = run[0]["x0"], run[-1]["x1"]
                top, bot = min(c["top"] for c in run), max(c["bottom"] for c in run)
                size = float(run[0].get("size") or 10)
                cx, cy = (x0 + x1) / 2, (top + bot) / 2
                role = None
                if any(b[0] - 2 <= cx <= b[2] + 2 and b[1] - 2 <= cy <= b[3] + 2 for b in bands) and not re.search(r"[A-Za-z]{3}", text):
                    role = "box"
                elif matrix_label_like(text) and any((m[2] - 2 <= x0 <= m[2] + 4 * size and m[1] - size <= cy <= m[3] + size)   # row labels
                                              or (m[0] - size <= cx <= m[2] + size and m[1] - 2.5 * size <= cy < m[1])  # column labels
                                              for m in mats):
                    role = "matrix-label"
                if role:
                    out.append({"text": text, "role": role, "page": pno, "part": ".".join(x for x in part if x) or None})
    return out


def matrix_label_like(text):
    """Row / column labels of a matrix: at most three short words or letters. Not multiple-choice option letters
    (A. B. C.), not equations or limits next to an evaluation bracket."""
    if re.fullmatch(r"(\s*[A-E][.)])+\s*", text) or re.search(r"[=+<>≤≥∫]|\d", text):
        return False
    return 1 <= len(text.split()) <= 3


def out_parts(text):
    """Output lines with the part each sits in ([a], [a.i] labels; unlabelled lines inherit the last label)."""
    part = None
    for raw in (text or "").split("\n"):
        m = re.match(r"^\s*\[([a-z0-9.]+)\]", raw)
        if m:
            part = m.group(1)
        yield raw, part


def same_part(p, q):
    return p == q or bool(p and q and (p.startswith(q + ".") or q.startswith(p + ".")))


BOX_TEX = {r"\times": "×", r"\div": "÷", r"\cdot": "·", r"\pm": "±"}


def c6_question(rec):
    """Structured graphics. (1) Symbols printed between answer boxes must stay in the part whose boxes they sit in.
    (2) Labels written beside a drawn matrix must come out attached to a matrix, not as stray text lines."""
    st = rec.get("struct") or []
    hits = []
    box_part = collections.defaultdict(set)
    for ln in st:
        if ln["role"] == "box":
            for ch in re.sub(r"\s", "", ln["text"]):
                box_part[ch].add(ln["part"])
    if box_part:
        for raw, part in out_parts(rec["text"]):
            t = re.sub(r"^\s*\[[a-z0-9.]+\]\s*", "", raw)
            for k, v in BOX_TEX.items():
                t = t.replace(k, v)
            t = re.sub(r"\\[()\[\]]|\\(quad|qquad|,|;)|[{}\s]", "", t)
            if t and all(ch in box_part for ch in t):
                pages = set().union(*(box_part[ch] for ch in t))
                if part and None not in pages and not any(same_part(part, p) for p in pages):
                    hits.append({"line": raw.strip()[:80], "kind": "box-part", "page_parts": sorted(pages), "out_part": part})
    labels = {tk for ln in st if ln["role"] == "matrix-label" for tk in TOKEN.findall(ln["text"])}
    if labels:
        for raw, t in plain_lines(rec["text"]):
            tks = TOKEN.findall(t)
            # short row/column labels (letters, codes) printed again on their own line, detached from the matrix;
            # axis titles such as "this month" above a matrix are a legitimate line of their own and are not flagged
            if tks and len(tks) <= 4 and all(tk in labels and len(tk) <= 2 for tk in tks) and not re.search(r"matrix|array", raw):
                hits.append({"line": raw.strip()[:80], "kind": "matrix-label"})
    return hits


# ---------------------------------------------------------------- C7: line-level part placement (v6)
def part_lines(pdf, spans):
    """Every visual line of the question window with the part it sits in on the page, the next part label that
    follows it, and whether it holds answer boxes. Same line grouping and part tracking as C6; C6 is untouched."""
    out = []
    part = [None, None]
    closed = False  # the current part's mark count or answer lines have been printed
    for g in spans or []:
        pno = g.get("page")
        if not pno or pno > len(pdf.pages):
            continue
        pg = pdf.pages[pno - 1]
        W, H = float(pg.width), float(pg.height)
        y0, y1 = (g.get("topRatio") or 0) * H, (g.get("cutBottom") or 1) * H
        bands = answer_box_rows(pg)
        cs = sorted((c for c in pg.chars if c["top"] >= y0 - 1 and c["bottom"] <= y1 + 1 and c.get("upright", True)),
                    key=lambda c: (c["bottom"], c["x0"]))
        lines = []
        for c in cs:
            if lines and abs(c["bottom"] - lines[-1][-1]["bottom"]) <= 0.4 * float(c.get("size") or 10):
                lines[-1].append(c)
            else:
                lines.append([c])
        for ln in lines:
            ln.sort(key=lambda c: c["x0"])
            first = []
            for c in ln:  # the first run, for the part label
                if first and c["x0"] - first[-1]["x1"] > 3 * float(first[-1].get("size") or 10):
                    break
                first.append(c)
            labelled = False
            before = closed
            lab = PART_LABEL.match("".join(c["text"] for c in first).strip())
            if lab and first[0]["x0"] < 0.3 * W:
                labelled = True
                tag = lab.group(1)
                if tag in ROMAN and part[0] and not (tag == "i" and part[1] is None and part[0] == "h"):
                    part[1] = tag
                elif tag in ROMAN and not part[0]:
                    part[0], part[1] = None, None  # a sub-part with no letter part seen: the page's labels are not readable
                    labelled = False
                else:
                    part[0], part[1] = tag, None
                closed = before = False
            text, prev = "", None
            for c in ln:
                if prev is not None and c["x0"] - prev["x1"] > 0.2 * float(c.get("size") or 10):
                    text += " "
                text += symbol_char(c["text"], c.get("fontname"))
                prev = c
            text = re.sub(r"[\ufffd\u00a0]+", " ", text).strip()
            top, bot = min(float(c["top"]) for c in ln), max(float(c["bottom"]) for c in ln)
            boxed = any(b[1] - 2 <= (top + bot) / 2 <= b[3] + 2 for b in bands)
            out.append({"text": text, "part": ".".join(x for x in part if x) or None, "labelled": labelled, "boxed": boxed,
                        "closed": before})
            if re.search(r"\b\d+\s*marks?\b|_{5,}", text, re.I):
                closed = True
    nxt = None
    for ln in reversed(out):  # the next part label after each line
        ln["next"] = nxt
        if ln["labelled"]:
            nxt = ln["part"]
    return out


def c7_question(rec, min_tokens=4, cover=0.6, margin=0.2):
    """An output line is matched to the one source line that carries most of its words. Lines that start a part on
    the page, or hold answer boxes, must come out in that same part. A line printed after its part was closed (the
    mark count or answer lines) may also come out under the part that follows it: shared context printed between parts
    belongs to the next part."""
    src = [(ln, set(TOKEN.findall(ln["text"]))) for ln in rec.get("plines") or []]
    src = [(ln, t) for ln, t in src if t]
    if not src:
        return []
    hits = []
    seen = {ln["part"] for ln, _ in src if ln["labelled"]}  # part labels actually read on the page
    for raw, out_part in out_parts(rec["text"]):
        t = next((pt for _, pt in plain_lines(raw)), "")
        tks = set(TOKEN.findall(t))
        if out_part is None or len(tks) < min_tokens or out_part not in seen:
            continue  # a part the page labels were not read for cannot be checked
        scored = sorted(((len(tks & st) / len(tks), len(tks & st) / len(st), ln) for ln, st in src), key=lambda x: -x[0])
        best = scored[0]
        if best[0] < cover or best[1] < 0.5 or best[2]["part"] is None:
            continue
        rival = next((s for s in scored[1:] if not same_part(s[2]["part"], best[2]["part"])), None)
        if rival and rival[0] > best[0] - margin:
            continue  # the words occur in more than one part: no unique source line
        ln = best[2]
        ok = same_part(out_part, ln["part"]) or (not ln["labelled"] and not ln["boxed"] and ln["closed"] and ln["next"] and same_part(out_part, ln["next"]))
        # words of a formula can be spread over several page lines: if the output part itself carries most of the
        # line's words on the page, the line is where it belongs
        own = set().union(*(st for l2, st in src if same_part(out_part, l2["part"])
                            or (not l2["labelled"] and not l2["boxed"] and l2["closed"] and l2["next"] and same_part(out_part, l2["next"]))))
        # words found in most parts of the page ("Find", "the", "value") say nothing about where a line belongs
        dist = {tk for tk in tks if len({l2["part"] for l2, st in src if tk in st}) < max(2, len(seen) / 2)}
        if not ok and dist and len(dist & own) / len(dist) < cover:
            hits.append({"line": raw.strip()[:80], "out_part": out_part, "page_part": ln["part"], "next": ln["next"]})
    return hits


def drop_marks_words(chars):
    """'2 marks' / '(3 marks)' margin notes are not part of the question text the pipeline keeps.
    Matched per visual line in x order: in reading order the margin note interleaves with the body text."""
    kill_ids = set()
    lines = []
    for c in sorted((c for c in chars if not c.get("drawn")), key=lambda c: (c["page"], c["base"])):
        if lines and lines[-1][-1]["page"] == c["page"] and abs(c["base"] - lines[-1][-1]["base"]) <= 0.4 * c["size"]:
            lines[-1].append(c)
        else:
            lines.append([c])
    for ln in lines:
        ln.sort(key=lambda c: c["x0"])
        t = "".join(c["raw"] for c in ln)
        for m in re.finditer(r"\(?\d+[\s\ufffd\u00a0]*marks?\)?|Total[\s\ufffd\u00a0]*\d+[\s\ufffd\u00a0]*marks?|\bmarks?\b", t, re.I):
            kill_ids.update(id(ln[i]) for i in range(m.start(), m.end()))
        # boxed mark counts (VCAA style): a lone 1-2 digit token closing the line, far from the text before it
        tail = [c for c in ln if c["raw"].strip() and c["raw"].isprintable() and c["ch"] != "\ufffd" and id(c) not in kill_ids]
        k = len(tail)
        while k > 0 and tail[k - 1]["raw"].isdigit() and len(tail) - k < 2:
            k -= 1
        if 0 < k < len(tail) and tail[k]["x0"] - tail[k - 1]["x1"] >= 4 * tail[k]["size"]:
            kill_ids.update(id(c) for c in tail[k:])
    chars = [c for c in chars if id(c) not in kill_ids]
    s = "".join(c["raw"] for c in chars)
    kill = set()
    for m in re.finditer(r"\(?\d+\s*marks?\)?|Total\s*\d+\s*marks?", s, re.I):
        kill.update(range(m.start(), m.end()))
    # 'Question 3' headings (heading box sometimes missing)
    for m in re.finditer(r"Question\s*\d+", s):
        kill.update(range(m.start(), m.end()))
    return [c for i, c in enumerate(chars) if i not in kill]


# ---------------------------------------------------------------- extract
def cmd_extract(a):
    import pdfplumber
    run = Path(a.run)
    split = {p["rel"]: p for p in json.load(open(a.split, encoding="utf8"))["papers"]}
    sets = set(a.set.split(","))
    want = set(json.load(open(a.papers, encoding="utf8"))) if a.papers else None
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    render, records = [], []
    for res in sorted(run.glob("*.result.json")):
        r = json.load(open(res, encoding="utf8"))
        rel = r["rel"]
        meta = split.get(rel)
        if not meta or meta.get("set") not in sets or (want is not None and rel not in want):
            continue
        if "val" in sets and meta.get("set") == "val":
            raise SystemExit("val is counted only: SRCA does not read val questions")
        bank = json.load(open(str(res).replace(".result.json", ".bank.json"), encoding="utf8"))
        src = ROOT / "tmp-fixtures" / meta.get("base", "corpus") / rel
        fmt = (meta.get("format") or src.suffix.lstrip(".")).lower()
        occ = collections.Counter()
        pdf = repeats = None
        qs = bank.get("questions", [])
        if fmt == "pdf" and src.exists():
            try:
                pdf = pdfplumber.open(src)
                repeats = page_repeats(pdf)
                win = windows(qs, len(pdf.pages))
                figs_by_page = collections.defaultdict(list)
                for qq in qs:
                    for f in qq.get("figures") or []:
                        if f.get("page") and f.get("box_2d"):
                            figs_by_page[f["page"]].append(f["box_2d"])
            except Exception as e:  # unreadable input: unmeasured, not clean
                pdf = None
                print("open failed", rel, e, file=sys.stderr)
        for qi, q in enumerate(qs):
            sec, num = q.get("section") or "", str(q.get("question_number"))
            occ[(sec, num)] += 1
            key = f"{rel}|{sec}|{num}|{occ[(sec, num)]}"
            text = wqd.full(q)
            rec = {"key": key, "rel": rel, "text": text, "routing": {}, "source": None}
            if pdf is None:
                rec["routing"] = {"unmeasured_format": fmt if fmt != "pdf" else "pdf_unreadable"}
            else:
                chars, routing = source_chars(pdf, q, repeats, win.get(qi), figs_by_page)
                rec["routing"] = dict(routing)
                rec["source"] = drop_marks_words(chars)
                rec["roles"] = role_lines(pdf, win.get(qi), repeats)
                rec["struct"] = struct_lines(pdf, win.get(qi))
                rec["plines"] = part_lines(pdf, win.get(qi))
            for i, seg in enumerate(segments(text)):
                if seg[0] == "math":
                    render.append({"key": f"{key}#{i}", "tex": seg[1], "display": bool(seg[2])})
            records.append(rec)
        if pdf is not None:
            pdf.close()
    json.dump(records, open(out / "records.json", "w", encoding="utf8"), ensure_ascii=False)
    json.dump(render, open(out / "render-in.json", "w", encoding="utf8"), ensure_ascii=False)
    print(f"questions {len(records)}, math segments {len(render)}")


# ---------------------------------------------------------------- audit
def rel_v(dy: float, size_changes: bool = False) -> str:
    # across a size change (base <-> script) only the direction is comparable: renderers drop subscripts by as
    # little as 0.15 em; between equal sizes a real raise or drop is at least ~0.3 of the size
    t = 0.08 if size_changes else 0.28
    return "up" if dy < -t else "down" if dy > t else "level"


def rel_s(r: float) -> str:
    return "smaller" if r < 0.82 else "larger" if r > 1.22 else "same"


MARKS = re.compile(r"\(?\b\d+\s*marks?\b\)?|Total\s*\d+\s*marks?", re.I)


def output_chars(text: str, rendered: dict, key: str):
    """Output characters in logical order: (ch, seg_index, line_index, render_info|None)."""
    seq, line = [], 0
    text = MARKS.sub(lambda m: " " * len(m.group(0)), text)
    for i, seg in enumerate(segments(text)):
        if seg[0] == "prose":
            for ch in seg[1]:
                if ch == "\n":
                    line += 1
                    continue
                seq.append({"ch": norm(ch), "seg": i, "line": line, "r": None})
        else:
            got = rendered.get(f"{key}#{i}")
            if not got or not got["ok"]:
                # unparseable TeX: fall back to the raw characters, no geometry
                for ch in wqd.CMD.sub(" ", seg[1]):
                    seq.append({"ch": norm(ch), "seg": i, "line": line, "r": None, "texfail": True})
                continue
            NEG = {"=": "≠", "∈": "∉", "<": "≮", ">": "≯", "≤": "≰", "≥": "≱", "⊂": "⊄", "≡": "≢"}
            chars = [c for c in got["chars"] if c[0] not in ZERO_WIDTH and not (c[0] == "√" and c[4] - c[2] < 1)]
            k = 0
            while k < len(chars):
                ch, x0, y0, x1, y1, size = chars[k]
                nxt = chars[k + 1] if k + 1 < len(chars) else None
                # KaTeX draws \not as a separate glyph laid over the relation: compose it back
                if ch == "\ue020" and nxt and nxt[0] in NEG and abs(nxt[1] - x0) < 0.5 * size:
                    ch, x0, y0, x1, y1, size = (NEG[nxt[0]],) + tuple(nxt[1:])
                    k += 1
                elif ch in NEG and nxt and nxt[0] == "/" and nxt[1] < x1:
                    ch = NEG[ch]
                    k += 1
                seq.append({"ch": norm(ch), "seg": i, "line": line, "r": (x0, y0, x1, y1, size, got["em"])})
                k += 1
    return seq


def source_order(chars):
    """Reading order of source glyphs: cluster into visual lines by baseline, then left to right."""
    if not chars:
        return []
    cs = sorted(chars, key=lambda c: (c["page"], c["base"]))
    lines, cur = [], [cs[0]]
    for c in cs[1:]:
        ref = cur[-1]
        if c["page"] == ref["page"] and abs(c["base"] - ref["base"]) <= 0.35 * max(c["size"], ref["size"]):
            cur.append(c)
        else:
            lines.append(cur)
            cur = [c]
    lines.append(cur)
    out = []
    for li, ln in enumerate(lines):
        for c in sorted(ln, key=lambda c: c["x0"]):
            c["sline"] = li
            out.append(c)
    return out


EVIDENCE_GAP_MAX = float(os.environ.get("SRCA_GAP_MAX", "0.2"))  # v3: > 20% of compared characters unjudged -> unmeasured; 1.0 = rule off (v2)


def audit_question(rec, rendered, bad_fonts=None):
    res = {"key": rec["key"], "routing": rec["routing"], "missing": [], "extra": [], "relation": [], "split": [], "texfail": 0}
    seq = output_chars(rec["text"], rendered, rec["key"])
    res["texfail"] = sum(1 for o in seq if o.get("texfail"))
    if rec["source"] is None:
        res["status"] = "unmeasured"
        return res
    src = source_order(rec["source"])
    S = [c for c in src if content(c["ch"]) and c["ch"] != "⟨tall⟩" and c.get("font", "") not in (bad_fonts or ())]
    res["unjudged_font_chars"] = sum(1 for c in src if content(c["ch"]) and c.get("font", "") in (bad_fonts or ()))
    unknown_glyphs = sum(1 for c in src if c["ch"] == "\ufffd" and not c.get("infig"))
    O = [o for o in seq if content(o["ch"])]
    # alignment (identity-preserving, order-preserving): difflib on the two sequences
    sm = difflib.SequenceMatcher(a=[c["ch"] for c in S], b=[o["ch"] for o in O], autojunk=False)
    pairs, mS, mO = [], set(), set()
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            pairs.append((S[blk.a + k], O[blk.b + k]))
            mS.add(blk.a + k)
            mO.add(blk.b + k)
    # C1 conservation, interior only: an unmatched run counts when matched characters of the SAME question sit on
    # both sides of it. Runs at the window edges (instructions, neighbouring questions) are not judged.
    # Characters unmatched on both sides with the same identity are moves (reordering), not losses.
    def interior(n, matched):
        if not matched:
            return []
        lo, hi = min(matched), max(matched)
        return [i for i in range(lo + 1, hi) if i not in matched]
    uS = collections.Counter(S[i]["ch"] for i in range(len(S)) if i not in mS)
    uO = collections.Counter(O[i]["ch"] for i in range(len(O)) if i not in mO)
    # drawn short rules are weak evidence (underlines, bullets, answer blanks look the same): they may excuse an
    # output '-' but never prove a loss
    iS = collections.Counter(S[i]["ch"] for i in interior(len(S), mS) if not S[i].get("infig") and not S[i].get("drawn"))
    iO = collections.Counter(O[i]["ch"] for i in interior(len(O), mO))
    res["missing"] = sorted((iS - uO).elements())
    extra = iO - uS
    # large operators are often drawn as vector paths: if the character layer has none at all, it cannot judge them
    tall = sum(1 for c in src if c["ch"] == "⟨tall⟩")
    for op in ("∫", "∑", "∏", "∮"):
        if op in extra and (not any(c["ch"] == op for c in S) or tall):
            res.setdefault("unjudged_ops", 0)
            res["unjudged_ops"] += extra.pop(op)
    # operators and symbols are often drawn as vector paths, so their absence from the character layer is weak
    # evidence; only letters and digits (always in the character layer when the page has one) prove an extra
    weak = collections.Counter({k: v for k, v in extra.items() if not k.isalnum()})
    # unmapped source glyphs (mostly ligatures fi / ff / fl) may stand for up to two output letters each
    budget = 2 * unknown_glyphs
    for k in sorted((extra - weak), key=lambda k: -extra[k]):
        take = min(budget, (extra - weak)[k])
        if take:
            weak[k] += take
            budget -= take
    res["ligature_absorbed"] = 2 * unknown_glyphs - budget
    res["extra_unjudged_symbols"] = sum(weak.values())
    res["extra"] = sorted((extra - weak).elements())
    res["moved"] = sum((uS & uO).values())
    res["aligned"] = len(pairs)
    res["font_aligned"] = dict(collections.Counter(sc.get("font", "") for sc, _ in pairs))
    res["n_source"], res["n_output"] = len(S), len(O)
    # C3 relation: consecutive aligned pairs inside one rendered math segment
    for (s1, o1), (s2, o2) in zip(pairs, pairs[1:]):
        if o1["r"] is None or o2["r"] is None or o1["seg"] != o2["seg"] or s1["page"] != s2["page"]:
            continue
        # drawn minus signs have no font baseline; large operators change size by display style, not by role
        if s1.get("drawn") or s2.get("drawn") or {s1["ch"], s2["ch"]} & {"∫", "∑", "∏", "∮"}:
            continue
        if abs(s2["x0"] - s1["x1"]) > 3 * max(s1["size"], s2["size"]):  # not neighbours on the page: alignment unreliable
            continue
        ssz = (s2["size"] / s1["size"]) if s1["size"] else 1
        sdy = (s2["base"] - s1["base"]) / max(s1["size"], 1)
        r1, r2 = o1["r"], o2["r"]
        # judge only pairs that are also side by side in the rendering (matrix rows, table cells, fraction
        # numerator->denominator are consecutive in logical order but not neighbours on either page)
        if not (-0.15 * r1[5] <= r2[0] - r1[2] <= 1.0 * r1[5]):
            continue
        if not (-0.15 * max(s1["size"], 1) <= s2["x0"] - s1["x1"] <= 1.2 * max(s1["size"], 1)):
            continue
        osz = r2[4] / r1[4] if r1[4] else 1
        ob1, ob2 = r1[3] - 0.3 * r1[4], r2[3] - 0.3 * r2[4]  # baselines from KaTeX line boxes (bottom - 0.3 size)
        ody = (ob2 - ob1) / max(r1[4], 1)
        a = (rel_v(sdy, rel_s(ssz) != "same"), rel_s(ssz))
        b = (rel_v(ody, rel_s(osz) != "same"), rel_s(osz))
        if a != b:
            res["relation"].append({"pair": s1["raw"] + s2["raw"], "source": a, "output": b})
    # split: page neighbours (same visual line, gap < 1 size) whose output lands on different output lines
    for (s1, o1), (s2, o2) in zip(pairs, pairs[1:]):
        if s1["page"] == s2["page"] and s1.get("sline") == s2.get("sline") and 0 <= s2["x0"] - s1["x1"] < s1["size"] and o1["line"] != o2["line"]:
            res["split"].append(s1["raw"] + s2["raw"])
    unmeasured = {k for k in res["routing"] if k in ("no_text_layer_page", "unmeasured_format", "bad_region", "scan_ocr_layer")}
    if res["routing"].get("outline_glyphs") or res["routing"].get("small_image") or res.get("unjudged_font_chars"):  # part of the text is invisible to the character layer: 'extra' is not evidence
        res["extra_unjudged"] = len(res["extra"])
        res["extra_unjudged_chars"] = list(res["extra"])
        res["extra"] = []
    # v3: evidence that was set aside is not evidence of correctness. When the characters left unjudged (unreliable
    # fonts, unmapped glyphs used to excuse output letters, letters 'extra' could not judge) are a large share of what
    # was compared, the question is unmeasured, never clean.
    gap = res.get("unjudged_font_chars", 0) + res["ligature_absorbed"] + sum(1 for ch in (res.get("extra_unjudged_chars") or []) if ch.isalnum())
    res["evidence_gap"] = round(gap / max(1, len(pairs) + gap), 3)
    empty = len(S) >= 20 and not any(content(o["ch"]) for o in O)  # page has text, output has none: a loss, not a gap
    if res["evidence_gap"] > EVIDENCE_GAP_MAX and not empty:
        unmeasured.add("insufficient_evidence")
    res["status"] = "unmeasured" if unmeasured or not S else "measured"
    res["ownership"] = c5_question(rec) if rec.get("roles") is not None else []
    res["structure"] = c6_question(rec) if rec.get("struct") is not None else []
    res["placement"] = c7_question(rec) if rec.get("plines") is not None else []
    res["empty_output"] = empty
    res["flags"] = {
        "ownership": len(res["ownership"]) >= 1,
        "structure": len(res["structure"]) >= 1,
        "placement": len(res["placement"]) >= 1,
        "loss": len(res["missing"]) >= 1 or res["empty_output"],
        "extra": len(res["extra"]) >= 1,
        "relation": len(res["relation"]) >= 1,
        "split": len(res["split"]) >= 1,
        "bitmap": res["routing"].get("bitmap_in_text_line", 0) > 0,
    }
    return res


def cmd_audit(a):
    d = Path(a.dir)
    recs = json.load(open(d / "records.json", encoding="utf8"))
    rendered = {r["key"]: r for r in json.load(open(d / "render-out.json", encoding="utf8"))}
    # font reliability: a font whose glyphs almost never align with the output, across the whole paper, has a
    # character layer that cannot be trusted (custom encodings): its glyphs are not judged, and this is reported
    first = [audit_question(r, rendered) for r in recs]
    tot, hit = collections.Counter(), collections.Counter()
    for r, a in zip(recs, first):
        if not r["source"]:
            continue
        for f, n in (a.get("font_aligned") or {}).items():
            hit[(r["rel"], f)] += n
        for c in r["source"]:
            if content(c["ch"]) and c.get("font"):
                tot[(r["rel"], c["font"])] += 1
    bad = collections.defaultdict(set)
    for (rel, f), n in tot.items():
        if n >= 30 and hit[(rel, f)] / n < 0.4:
            bad[rel].add(f)
    out = [audit_question(r, rendered, bad.get(r["rel"])) for r in recs]
    json.dump({rel: sorted(v) for rel, v in bad.items()}, open(d / "unreliable-fonts.json", "w", encoding="utf8"), ensure_ascii=False)
    json.dump(out, open(d / "audit.json", "w", encoding="utf8"), ensure_ascii=False)
    st = collections.Counter(o["status"] for o in out)
    fl = collections.Counter(k for o in out if o["status"] == "measured" for k, v in o["flags"].items() if v)
    print(json.dumps({"questions": len(out), "status": st, "flags_on_measured": fl}, ensure_ascii=False))


def main(argv=None):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--run", required=True)
    e.add_argument("--split", required=True)
    e.add_argument("--set", default="dev")
    e.add_argument("--out", required=True)
    e.add_argument("--papers")
    u = sub.add_parser("audit")
    u.add_argument("--dir", required=True)
    c = sub.add_parser("c4")
    c.add_argument("--dir", required=True)
    a = p.parse_args(argv)
    {"extract": cmd_extract, "audit": cmd_audit, "c4": lambda a: cmd_c4(a)}[a.cmd](a)



# ---------------------------------------------------------------- C4: 2-D registration (hypothesis H2, added after
# the frozen C1-C3 test). Linear alignment loses the second dimension, so attachment errors (a limit's minus on its
# own line, a base pushed out of a denominator) keep every character and pass C1-C3. C4 registers each rendered
# formula onto the page glyphs with a uniform scale + translation found by RANSAC over same-identity glyphs, then
# asks which page glyphs inside the formula's footprint no rendered glyph claims.
def register_segment(R, src_by_ch, rng, tries=80):
    """R: [(ch, cx, cy, size)] rendered; src_by_ch: ch -> [source glyph dicts]. Returns (scale, tx, ty, matches)."""
    import math
    cands = [i for i, r in enumerate(R) if src_by_ch.get(r[0])]
    if len(cands) < 3:
        return None
    best = None
    for _ in range(tries):
        i, j = rng.sample(cands, 2)
        ri, rj = R[i], R[j]
        dr = math.hypot(rj[1] - ri[1], rj[2] - ri[2])
        if dr < 1e-3:
            continue
        for si in src_by_ch[ri[0]][:12]:
            for sj in src_by_ch[rj[0]][:12]:
                if si is sj or si["page"] != sj["page"]:
                    continue
                ds = math.hypot(sj["cx"] - si["cx"], sj["cy"] - si["cy"])
                s = ds / dr
                if not (0.15 <= s <= 2.5):
                    continue
                tx, ty = si["cx"] - s * ri[1], si["cy"] - s * ri[2]
                used, m = set(), {}
                for k, r in enumerate(R):
                    x, y = s * r[1] + tx, s * r[2] + ty
                    bestd, pick = None, None
                    for c in src_by_ch.get(r[0], ()):
                        if c["page"] != si["page"] or id(c) in used:
                            continue
                        d = math.hypot(c["cx"] - x, c["cy"] - y)
                        if d <= 0.45 * c["size"] and (bestd is None or d < bestd):
                            bestd, pick = d, c
                    if pick is not None:
                        used.add(id(pick))
                        m[k] = pick
                if best is None or len(m) > len(best[3]):
                    best = (s, tx, ty, m, si["page"])
    return best


def c4_question(rec, rendered, seed=0, bad_fonts=None):
    import random
    rng = random.Random(f"c4|{rec['key']}|{seed}")
    out = {"segments": 0, "registered": 0, "unclaimed": [], "unplaced": []}
    if rec["source"] is None:
        return out
    src = [dict(c, cx=(c["x0"] + c["x1"]) / 2, cy=(c["top"] + c["bottom"]) / 2) for c in rec["source"]
           if (content(c["ch"]) or c["ch"] == "⟨tall⟩") and not c.get("infig") and c.get("font", "") not in (bad_fonts or ())]
    by = collections.defaultdict(list)
    for c in src:
        by[c["ch"]].append(c)
    for op in ("∫", "∑", "∏"):
        by[op] = by[op] + by["⟨tall⟩"]
    claimed = set()
    regs = []
    for i, seg in enumerate(segments(rec["text"])):
        if seg[0] != "math":
            continue
        got = rendered.get(f"{rec['key']}#{i}")
        if not got or not got["ok"]:
            continue
        R = [(norm(ch), (x0 + x1) / 2, (y0 + y1) / 2 + 0.2 * size, size) for ch, x0, y0, x1, y1, size in got["chars"]
             if ch not in ZERO_WIDTH and content(norm(ch)) and not (ch == "√")]
        if len(R) < 3:
            continue
        out["segments"] += 1
        best = register_segment(R, by, rng)
        if not best or len(best[3]) < max(3, 0.6 * len(R)):
            continue
        out["registered"] += 1
        s, tx, ty, m, page = best
        claimed.update(id(c) for c in m.values())
        xs = [s * r[1] + tx for r in R]
        ys = [s * r[2] + ty for r in R]
        regs.append((page, min(xs), max(xs), min(ys), max(ys), s * max(r[3] for r in R)))
        for k, r in enumerate(R):
            if k not in m:
                out["unplaced"].append(r[0])
    for page, x0, x1, y0, y1, sz in regs:
        pad = 0.3 * sz
        for c in src:
            if c["page"] == page and id(c) not in claimed and x0 - pad <= c["cx"] <= x1 + pad and y0 - pad <= c["cy"] <= y1 + pad:
                claimed.add(id(c))  # report each page glyph once
                if c.get("drawn"):  # weak evidence: reported, never flags
                    out.setdefault("unclaimed_weak", []).append(c["ch"])
                else:
                    out["unclaimed"].append(c["ch"])
    return out


def cmd_c4(a):
    d = Path(a.dir)
    recs = json.load(open(d / "records.json", encoding="utf8"))
    rendered = {r["key"]: r for r in json.load(open(d / "render-out.json", encoding="utf8"))}
    bad = json.load(open(d / "unreliable-fonts.json", encoding="utf8")) if (d / "unreliable-fonts.json").exists() else {}
    out = {r["key"]: c4_question(r, rendered, bad_fonts=set(bad.get(r["rel"], []))) for r in recs}
    json.dump(out, open(d / "c4.json", "w", encoding="utf8"), ensure_ascii=False)
    M = [v for v in out.values() if v["segments"]]
    print(json.dumps({"questions_with_math": len(M), "segments": sum(v["segments"] for v in M), "registered": sum(v["registered"] for v in M),
                      "q_unclaimed": sum(1 for v in M if v["unclaimed"]), "q_unplaced": sum(1 for v in M if v["unplaced"])}))


if __name__ == "__main__":
    main()

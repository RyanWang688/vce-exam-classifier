"""Pixel evidence for FONTKEY: compare the rendered ink of an unknown glyph with trusted glyphs of the same document.

The source page is rendered (pypdfium2, 288 dpi). Each glyph is cropped by its own box from the text layer
(advance width x font ascent..descent), so the crop keeps the glyph's vertical position in the em box. Crops are
resized to a fixed grid and averaged over up to five occurrences. References are the trusted glyphs of the same
PDF (another subset or style of the same font program draws the same outline), never a guess.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from fontkey import family, is_bad, norm_text

SCALE = 4.0  # 288 dpi
GRID = (32, 20)  # rows x cols


def _style(fontname):
    f = family(fontname).lower()
    return ('bold' in f or ',b' in f or 'bd' in f, 'italic' in f or 'oblique' in f or ',i' in f or 'it' in f[-3:])


class PageCache:
    def __init__(self, pdf_path):
        import pypdfium2 as pdfium
        self.doc = pdfium.PdfDocument(pdf_path)
        self.pages = {}

    def get(self, i):
        if i not in self.pages:
            if len(self.pages) > 6:
                self.pages.pop(next(iter(self.pages)))
            pg = self.doc[i]
            h = pg.get_height()
            img = pg.render(scale=SCALE, grayscale=True).to_numpy()
            if img.ndim == 3:
                img = img[..., 0]
            self.pages[i] = (img.astype(np.float32) / 255.0, h)
        return self.pages[i]


def crop_feature(cache, page, x0, x1, y0, y1):
    img, h = cache.get(page)
    r0, r1 = int((h - y1) * SCALE), int((h - y0) * SCALE) + 1
    c0, c1 = int(x0 * SCALE), int(x1 * SCALE) + 1
    r0, c0 = max(0, r0), max(0, c0)
    r1, c1 = min(img.shape[0], r1), min(img.shape[1], c1)
    if r1 - r0 < 4 or c1 - c0 < 2:
        return None
    ink = 1.0 - img[r0:r1, c0:c1]
    rows = np.linspace(0, ink.shape[0] - 1, GRID[0]).astype(int)
    cols = np.linspace(0, ink.shape[1] - 1, GRID[1]).astype(int)
    f = ink[np.ix_(rows, cols)]
    return f


def mean_feature(cache, occs, k=5):
    fs = [crop_feature(cache, *o) for o in occs[:k]]
    fs = [f for f in fs if f is not None]
    return np.mean(fs, axis=0) if fs else None


def distance(a, b):
    """Mean absolute ink difference, after allowing a +-1 cell horizontal shift (kerning / italic overhang)."""
    best = 1e9
    for dx in (-1, 0, 1):
        bb = np.roll(b, dx, axis=1)
        best = min(best, float(np.abs(a - bb).mean()))
    ink = max(1e-3, float(max(a.mean(), b.mean())))
    return best / ink  # relative to the amount of ink, so thin glyphs are not always "close"


def shape_evidence(pdf_path, recs, variables, cipher_fonts, cands_by_var):
    """For each variable (font, cid) return {char: distance} for every candidate char that has a trusted
    reference glyph in the same document. Prefers references from the same family and style."""
    occ = defaultdict(list)
    refs = defaultdict(lambda: defaultdict(list))  # text -> family-match-level -> occurrences
    want = set()
    for cs in cands_by_var.values():
        want.update(cs)
    for r in recs:
        page, font, cid, text, x0, x1, y0, y1, size, upright = r
        if not upright or size <= 0:
            continue
        if font in cipher_fonts:
            v = (font, cid if cid is not None else text)
            if v in variables and len(occ[v]) < 5:
                occ[v].append((page, x0, x1, y0, y1))
        elif not is_bad(text):
            t = norm_text(text)
            if t in want and t != ' ':
                refs[t][(family(font), _style(font))].append((page, x0, x1, y0, y1))
    cache = PageCache(pdf_path)
    ref_feat = {}
    out = {}
    for v in variables:
        fv = mean_feature(cache, occ.get(v, []))
        if fv is None:
            continue
        core = fv[:, GRID[1] // 5: GRID[1] - GRID[1] // 5]  # neighbours' ink can bleed into the box edges
        if float(core.max()) < 0.25:  # no ink in the glyph box: only a space (or an invisible glyph) can explain it
            out[v] = {'__blank__': (0.0, 1)}
            continue
        sty = _style(v[0])
        fam = family(v[0])
        res = {}
        for c in cands_by_var[v]:
            if c not in refs:
                continue
            groups = refs[c]
            # same family and style first, then same style, then anything in the document
            order = sorted(groups, key=lambda g: (g[0] != fam or g[1] != sty, g[1] != sty))
            g = order[0]
            k = (c, g)
            if k not in ref_feat:
                ref_feat[k] = mean_feature(cache, groups[g])
            if ref_feat[k] is not None:
                res[c] = (distance(fv, ref_feat[k]), int(g[0] == fam and g[1] == sty))
        out[v] = res
    return out

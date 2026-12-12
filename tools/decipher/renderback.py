"""Render-back check: is a glyph's canonical drawing (outline.py) what the original page actually prints?

For one recorded occurrence of each glyph type, the page is rendered and the glyph's own box is cut out. The canonical
drawing is cut to the same advance window. Both are reduced to their tight ink box and compared:

  status 'blank'     neither shows ink
  status 'mismatch'  exactly one shows ink
  status 'ink'       both show ink: dist (0 identical .. ~1 disjoint) and size ratio (em-normalised ink heights)

A canonical drawing is only evidence when it is confirmed by the page (checkpoint 8 finding: PDFium can draw a
different glyph than the page shows, e.g. large CID fonts). Thresholds are not set here.
"""
import ctypes
import hashlib
import math

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as R
from PIL import Image

import outline

S = 3.0          # page render scale (216 dpi)
THR = 64         # ink threshold on 0..255 (ink = dark)
N = 16           # feature grid


def _dilate(m):
    d = m.copy()
    d[1:] |= m[:-1]; d[:-1] |= m[1:]
    d[:, 1:] |= m[:, :-1]; d[:, :-1] |= m[:, 1:]
    return d


def aligned_distance(c, p, dy_max, dx_max=2):
    """c, p: same-scale windows of equal width (ink high). Binarise; slide c over p; return the smallest
    (|C outside dilate(P)| + |P outside dilate(C)|) / (|C| + |P|): 0 = same shape within 1 px, 1 = disjoint."""
    C = c > THR
    P = p > THR
    h = min(C.shape[0], P.shape[0])
    C, P = C[:h], P[:h]
    dP = _dilate(P)
    nP = P.sum()
    best = 2.0
    for dy in range(-dy_max, dy_max + 1):
        for dx in range(-dx_max, dx_max + 1):
            cs = np.roll(C, (dy, dx), axis=(0, 1))
            den = cs.sum() + nP
            if den:
                best = min(best, ((cs & ~dP).sum() + (P & ~_dilate(cs)).sum()) / den)
    return float(best)


def compare(canon_win, page_win, em_px):
    """Both windows cover the glyph's own advance box, 2 em tall, at em_px pixels per em (ink = high)."""
    ci, pi = canon_win.max() > THR, page_win.max() > THR
    if not ci and not pi:
        return {'status': 'blank'}
    if ci != pi:
        return {'status': 'mismatch', 'canon_ink': bool(ci)}
    return {'status': 'ink', 'dist': round(aligned_distance(canon_win, page_win, int(0.35 * em_px)), 4)}


def draw_cells(doc, font, codes):
    """Same drawing procedure and key as outline._draw, also returning each cell (ink = high values)."""
    rows = (len(codes) + outline.COLS - 1) // outline.COLS
    w, h = outline.COLS * outline.CELL, rows * outline.CELL
    page = doc.new_page(w, h)
    for j, c in enumerate(codes):
        t = R.FPDFPageObj_CreateTextObj(doc.raw, font, ctypes.c_float(outline.EM))
        R.FPDFText_SetCharcodes(t, (ctypes.c_uint32 * 1)(c), 1)
        col, row = j % outline.COLS, j // outline.COLS
        R.FPDFPageObj_Transform(t, 1, 0, 0, 1, col * outline.CELL + outline.OX, h - (row + 1) * outline.CELL + outline.OY)
        R.FPDFPage_InsertObject(page.raw, t)
    page.gen_content()
    img = 255 - np.asarray(page.render(scale=1, draw_annots=False, grayscale=True).to_pil().convert('L'), dtype=np.uint8)
    page.close()
    out = {}
    for j, c in enumerate(codes):
        col, row = j % outline.COLS, j // outline.COLS
        cell = img[row * outline.CELL:(row + 1) * outline.CELL, col * outline.CELL:(col + 1) * outline.CELL]
        if float(cell.sum()) / 255.0 < 1.0:
            key = 'EMPTY'
        else:
            key = 'g:' + hashlib.sha1((cell >> 6).astype(np.uint8).tobytes()).hexdigest()[:16]
        out[c] = (key, cell)
    return out


def check_types(pdf_path, wanted, samples, positions, canon=None):
    """wanted/samples as outline.canonical; positions: {(font, cid): (page, x0, y0, x1, y1, size)}.

    Returns {(font, cid): {'key': ..., 'rb': compare-result or {'status': 'nopos'}}}.
    """
    cells = {}
    orig = outline._draw
    outline._draw = lambda doc, font, codes: {c: {'key': k, 'feat': None, 'ink': 0, 'cell': cell}
                                              for c, (k, cell) in draw_cells(doc, font, codes).items()}
    try:
        got = (canon or outline.canonical)(pdf_path, wanted, samples)
    finally:
        outline._draw = orig
    out = {}
    doc = pdfium.PdfDocument(pdf_path)
    try:
        by_page = {}
        for k, pos in positions.items():
            if k in got:
                by_page.setdefault(pos[0], []).append(k)
        for pi, ks in by_page.items():
            if pi >= len(doc):
                continue
            page = doc[pi]
            left, bottom, right, top = page.get_cropbox()
            img = 255 - np.asarray(page.render(scale=S, draw_annots=False, grayscale=True).to_pil().convert('L'), dtype=np.uint8)
            page.close()
            for k in ks:
                _, x0, y0, x1, y1, size = positions[k]
                if size <= 0 or x1 <= x0:
                    continue
                adv = (x1 - x0) / size
                # page: advance box horizontally, 2 em tall centred on the pdfminer box, resampled to EM px/em
                yc = (y0 + y1) / 2
                px0, px1 = (x0 - left) * S, (x1 - left) * S
                py0, py1 = (top - (yc + size)) * S, (top - (yc - size)) * S
                if px0 < 0 or py0 < 0 or px1 > img.shape[1] or py1 > img.shape[0] or px1 - px0 < 1:
                    continue
                crop = Image.fromarray(img[int(py0):int(math.ceil(py1)), int(px0):int(math.ceil(px1))])
                wpx = max(1, int(round(adv * outline.EM)))
                pwin = np.asarray(crop.resize((wpx, outline.CELL), Image.BILINEAR), dtype=np.uint8)
                cell = got[k]['cell']
                cwin = cell[:, outline.OX:outline.OX + wpx]
                if cwin.shape[1] < wpx:
                    cwin = np.pad(cwin, ((0, 0), (0, wpx - cwin.shape[1])))
                # the canonical baseline sits OY above the cell bottom; the page window is centred on the box centre,
                # so the vertical offset is unknown up to the font's descent: searched by aligned_distance (+-0.35 em)
                out[k] = {'key': got[k]['key'], 'rb': compare(cwin, pwin, outline.EM)}
        for k, v in got.items():
            out.setdefault(k, {'key': v['key'], 'rb': {'status': 'nopos'}})
    finally:
        doc.close()
    return out

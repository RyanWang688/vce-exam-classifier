"""Glyph-program identity: draw each glyph from the font program embedded in the PDF, by its char code, on a blank
in-memory page, at a fixed size and a fixed pixel origin.

The drawing is what the printer puts on paper. The ToUnicode mapping is a separate annotation that can be missing
or wrong. Two glyphs whose canonical drawings are identical are the same picture, whatever their text layer says.
(PDFium's FPDFFont_GetGlyphPath cannot be used: it looks glyphs up by Unicode, which broken fonts do not have.)

  canonical(pdf_path, wanted, samples) -> {(fontname, cid): {'key': str, 'feat': uint8[20,20], 'ink': float}}
    wanted: {fontname: {cid, ...}}  (pdfminer fontname = PDF BaseFont; cid = the char code pdfminer decoded)
    key: 'EMPTY' if nothing is drawn, else 'g:' + sha1 of the 2-em cell quantised to 4 grey levels.
  Fonts PDFium does not find on any page are absent from the result.

The source file is opened read-only; the added page lives only in memory and is never saved.
"""
import ctypes
import hashlib

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as R

EM = 48           # px per em (scale 1 at 48 pt)
CELL = 2 * EM     # each glyph gets a 2 x 2 em cell
COLS = 16
OX, OY = EM // 2, int(EM * 0.7)   # glyph origin inside its cell (from the cell's left / bottom)


def _name(font):
    n = R.FPDFFont_GetBaseFontName(font, None, 0)
    if n <= 0:
        return None
    buf = ctypes.create_string_buffer(n)
    R.FPDFFont_GetBaseFontName(font, buf, n)
    return buf.value.decode('latin-1')


def _text_objects(container, count, get):
    for k in range(count(container)):
        o = get(container, k)
        t = R.FPDFPageObj_GetType(o)
        if t == R.FPDF_PAGEOBJ_TEXT:
            yield o
        elif t == R.FPDF_PAGEOBJ_FORM:
            yield from _text_objects(o, R.FPDFFormObj_CountObjects, R.FPDFFormObj_GetObject)


def _draw(doc, font, codes):
    rows = (len(codes) + COLS - 1) // COLS
    w, h = COLS * CELL, rows * CELL
    page = doc.new_page(w, h)
    for j, c in enumerate(codes):
        t = R.FPDFPageObj_CreateTextObj(doc.raw, font, ctypes.c_float(EM))
        R.FPDFText_SetCharcodes(t, (ctypes.c_uint32 * 1)(c), 1)
        col, row = j % COLS, j // COLS
        R.FPDFPageObj_Transform(t, 1, 0, 0, 1, col * CELL + OX, h - (row + 1) * CELL + OY)
        R.FPDFPage_InsertObject(page.raw, t)
    page.gen_content()
    img = 255 - np.asarray(page.render(scale=1, draw_annots=False, grayscale=True).to_pil().convert('L'), dtype=np.uint8)
    page.close()
    out = {}
    for j, c in enumerate(codes):
        col, row = j % COLS, j // COLS
        cell = img[row * CELL:(row + 1) * CELL, col * CELL:(col + 1) * CELL]
        ink = float(cell.sum()) / 255.0
        if ink < 1.0:
            out[c] = {'key': 'EMPTY', 'feat': None, 'ink': 0.0}
            continue
        q = (cell >> 6).astype(np.uint8)
        small = np.asarray(_resize(cell, 20), dtype=np.uint8)
        out[c] = {'key': 'g:' + hashlib.sha1(q.tobytes()).hexdigest()[:16], 'feat': small, 'ink': ink}
    return out


def _resize(cell, n):
    from PIL import Image
    return Image.fromarray(cell).resize((n, n), Image.BOX)


def _bounds(o):
    l, b, r, t = ctypes.c_float(), ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
    if not R.FPDFPageObj_GetBounds(o, ctypes.byref(l), ctypes.byref(b), ctypes.byref(r), ctypes.byref(t)):
        return None
    return l.value, b.value, r.value, t.value


def _base(name):
    return name.split('+', 1)[1] if len(name) > 7 and name[6] == '+' else name


def canonical(pdf_path, wanted, samples):
    """wanted: {fontname: {cid}}; samples: {fontname: [(page, cx, cy), ...]} glyph centres in PDF page space.

    PDFium reports BaseFont without the subset tag, so a font is identified on a page by a text object with the
    same base name whose bounds contain one of the font's glyph centres (or by being the only such base name there).
    """
    todo = {f: sorted(c for c in cs if isinstance(c, int) and c >= 0) for f, cs in wanted.items()}
    todo = {f: c for f, c in todo.items() if c}
    by_page = {}
    for f in todo:
        for pg, cx, cy in samples.get(f, [])[:12]:
            by_page.setdefault(pg, []).append((f, cx, cy))
    out = {}
    doc = pdfium.PdfDocument(pdf_path)
    pages = []
    try:
        fonts = {}
        for i in sorted(by_page):
            if len(fonts) == len(todo):
                break
            need = [x for x in by_page[i] if x[0] not in fonts]
            if not need or i >= len(doc):
                continue
            page = doc[i]
            pages.append(page)
            objs = []
            for o in _text_objects(page.raw, R.FPDFPage_CountObjects, R.FPDFPage_GetObject):
                font = R.FPDFTextObj_GetFont(o)
                if font:
                    objs.append((_name(font), font, _bounds(o)))
            for f, cx, cy in need:
                if f in fonts:
                    continue
                cand = [(fo, bb) for nm, fo, bb in objs if nm == f or (nm == _base(f) and nm != f)]
                exact = [(fo, bb) for fo, bb in cand if _name(fo) == f]
                cand = exact or cand
                hit = [fo for fo, bb in cand if bb and bb[0] - 0.5 <= cx <= bb[2] + 0.5 and bb[1] - 0.5 <= cy <= bb[3] + 0.5]
                ids = {ctypes.cast(fo, ctypes.c_void_p).value: fo for fo in hit}
                if len(ids) == 1:
                    fonts[f] = next(iter(ids.values()))
                elif not hit:
                    only = {ctypes.cast(fo, ctypes.c_void_p).value: fo for fo, _ in cand}
                    if len(only) == 1:
                        fonts[f] = next(iter(only.values()))
        for nm, font in fonts.items():
            for c, v in _draw(doc, font, todo[nm]).items():
                out[(nm, c)] = v
    finally:
        for p in reversed(pages):
            p.close()
        doc.close()
    return out

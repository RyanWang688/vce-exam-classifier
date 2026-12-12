"""Review sheets for GLYPH WITNESS: each glyph's canonical drawing (enlarged) next to the character proposed for it.

  python tools/decipher/witness_sheet.py ITEMS_JSON OUT_DIR [--per 40]

ITEMS_JSON: list of {rel, base, font, cid, label} (label = the proposed character, shown under the drawing).
Drawings use the same procedure as tools/decipher/outline.py at 2x size. Sheets contain exam glyphs: OUT_DIR must be
outside the repository.
"""
import json
import os
import sys
from collections import defaultdict

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
import outline  # noqa: E402
from dump_outlines import CidAggregator, REPO  # noqa: E402
from pdfminer.layout import LTChar  # noqa: E402
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager  # noqa: E402
from pdfminer.pdfpage import PDFPage  # noqa: E402

_cells = {}


def _draw_keep(doc, font, codes):
    """outline._draw, but also keep each cell image (key computation unchanged)."""
    rows = (len(codes) + outline.COLS - 1) // outline.COLS
    w, h = outline.COLS * outline.CELL, rows * outline.CELL
    page = doc.new_page(w, h)
    import ctypes
    import pypdfium2.raw as R
    for j, c in enumerate(codes):
        t = R.FPDFPageObj_CreateTextObj(doc.raw, font, ctypes.c_float(outline.EM))
        R.FPDFText_SetCharcodes(t, (ctypes.c_uint32 * 1)(c), 1)
        col, row = j % outline.COLS, j // outline.COLS
        R.FPDFPageObj_Transform(t, 1, 0, 0, 1, col * outline.CELL + outline.OX, h - (row + 1) * outline.CELL + outline.OY)
        R.FPDFPage_InsertObject(page.raw, t)
    page.gen_content()
    img = np.asarray(page.render(scale=1, draw_annots=False, grayscale=True).to_pil().convert('L'), dtype=np.uint8)
    page.close()
    out = {}
    for j, c in enumerate(codes):
        col, row = j % outline.COLS, j // outline.COLS
        out[c] = {'key': None, 'feat': None, 'ink': 0, 'cell': img[row * outline.CELL:(row + 1) * outline.CELL, col * outline.CELL:(col + 1) * outline.CELL]}
    return out


def samples_for(path, fonts):
    rm = PDFResourceManager()
    dev = CidAggregator(rm, laparams=None)
    it = PDFPageInterpreter(rm, dev)
    sm = defaultdict(list)
    with open(path, 'rb') as fh:
        for pi, page in enumerate(PDFPage.get_pages(fh)):
            it.process_page(page)
            for o in dev.get_result():
                if isinstance(o, LTChar) and o.fontname in fonts and len(sm[o.fontname]) < 12:
                    sm[o.fontname].append((pi, (o.x0 + o.x1) / 2, (o.y0 + o.y1) / 2))
            if all(len(sm[f]) >= 12 for f in fonts):
                break
    return sm


def main():
    items = json.load(open(sys.argv[1], encoding='utf8'))
    out = sys.argv[2]
    per = int(sys.argv[sys.argv.index('--per') + 1]) if '--per' in sys.argv else 40
    if os.path.abspath(out).lower().startswith(REPO.lower()):
        sys.exit('OUT_DIR must be outside the repository')
    os.makedirs(out, exist_ok=True)
    outline.EM, outline.CELL = 64, 128
    outline.OX, outline.OY = 32, int(64 * 0.7)
    outline._draw = _draw_keep
    by_paper = defaultdict(list)
    for i, it in enumerate(items):
        by_paper[(it['base'], it['rel'])].append(i)
    cells = {}
    for (base, rel), idx in by_paper.items():
        path = os.path.join(REPO, 'tmp-fixtures', base, rel)
        fonts = {items[i]['font'] for i in idx}
        want = defaultdict(set)
        for i in idx:
            want[items[i]['font']].add(items[i]['cid'])
        got = outline.canonical(path, want, samples_for(path, fonts))
        for i in idx:
            v = got.get((items[i]['font'], items[i]['cid']))
            cells[i] = v['cell'] if v else None
    try:
        fnt = ImageFont.truetype('arial.ttf', 26)
        small = ImageFont.truetype('arial.ttf', 13)
    except OSError:
        fnt = small = ImageFont.load_default()
    W, H, COLS = 150, 200, 8
    for s in range(0, len(items), per):
        chunk = list(range(s, min(s + per, len(items))))
        rows = (len(chunk) + COLS - 1) // COLS
        sheet = Image.new('L', (COLS * W, rows * H), 255)
        dr = ImageDraw.Draw(sheet)
        for j, i in enumerate(chunk):
            x, y = (j % COLS) * W, (j // COLS) * H
            if cells.get(i) is not None:
                sheet.paste(Image.fromarray(cells[i]), (x + 11, y + 4))
            else:
                dr.text((x + 30, y + 50), 'NO DRAWING', fill=0, font=small)
            dr.rectangle([x + 11, y + 4, x + 11 + 128, y + 4 + 128], outline=170)
            lab = items[i].get('label', '')
            dr.text((x + 14, y + 136), f'[{i}]', fill=0, font=small)
            dr.text((x + 60, y + 150), repr(lab)[1:-1] if lab.strip() else 'SPACE', fill=0, font=fnt)
        sheet.save(os.path.join(out, f'sheet{s // per:02d}.png'))
    print('sheets', (len(items) + per - 1) // per, 'items', len(items), 'no drawing', sum(1 for i in range(len(items)) if cells.get(i) is None))


if __name__ == '__main__':
    main()

"""Review sheets judged against the printed page: for each sampled glyph type, the original page around its recorded
occurrence (red box = the glyph), with the witness character and the text layer's string underneath.

  python tools/decipher/page_sheet.py SAMPLE_JSON OUT_DIR [--per 30]

SAMPLE_JSON: witness.py sample output (rows need 'pos' = (page, x0, y0, x1, y1, size) in PDF space).
Sheets contain exam pages: OUT_DIR must be outside the repository.
"""
import json
import os
import sys

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
from dump_outlines import REPO  # noqa: E402

S = 4.0
TW, TH = 360, 150   # tile crop size in px


def tile(doc, pos):
    pi, x0, y0, x1, y1, size = pos
    page = doc[pi]
    left, bottom, right, top = page.get_cropbox()
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    half_w, half_h = TW / 2 / S, TH / 2 / S
    crop = (max(left, cx - half_w), max(bottom, cy - half_h), min(right, cx + half_w), min(top, cy + half_h))
    img = page.render(scale=S, crop=(crop[0] - left, crop[1] - bottom, right - crop[2], top - crop[3])).to_pil().convert('RGB')
    page.close()
    d = ImageDraw.Draw(img)
    bx0, bx1 = (x0 - crop[0]) * S, (x1 - crop[0]) * S
    by0, by1 = (crop[3] - y1) * S, (crop[3] - y0) * S
    d.rectangle([bx0 - 2, by0 - 2, bx1 + 2, by1 + 2], outline=(220, 0, 0), width=2)
    return img


def main():
    items = json.load(open(sys.argv[1], encoding='utf8'))
    out = sys.argv[2]
    per = int(sys.argv[sys.argv.index('--per') + 1]) if '--per' in sys.argv else 30
    if os.path.abspath(out).lower().startswith(REPO.lower()):
        sys.exit('OUT_DIR must be outside the repository')
    os.makedirs(out, exist_ok=True)
    try:
        fnt = ImageFont.truetype('seguisym.ttf', 22)
    except OSError:
        fnt = ImageFont.load_default()
    cols = 4
    for s in range(0, len(items), per):
        chunk = items[s:s + per]
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new('RGB', (cols * (TW + 10), rows * (TH + 70)), 'white')
        d = ImageDraw.Draw(sheet)
        for j, it in enumerate(chunk):
            x, y = (j % cols) * (TW + 10), (j // cols) * (TH + 70)
            try:
                doc = pdfium.PdfDocument(os.path.join(REPO, 'tmp-fixtures', it['base'], it['rel']))
                im = tile(doc, it['pos'])
                doc.close()
                sheet.paste(im, (x, y))
            except Exception as e:  # shown on the sheet, never hidden
                d.text((x + 4, y + 4), 'ERR ' + repr(e)[:40], fill=(200, 0, 0), font=fnt)
            d.text((x + 4, y + TH + 4), f"#{s + j}  witness: {it['witness']}", fill=(0, 0, 160), font=fnt)
            d.text((x + 4, y + TH + 34), f"text: {it['text']!r}"[:34], fill=(90, 90, 90), font=fnt)
        sheet.save(os.path.join(out, f'sheet{s // per:02d}.png'))
    print('sheets', (len(items) + per - 1) // per)


if __name__ == '__main__':
    main()

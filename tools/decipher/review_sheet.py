"""Review sheets for FONTKEY on real broken fonts: each row is the source line image with the decoded text under it.

  python tools/decipher/review_sheet.py --real OUT/real.json --dump DUMP --out OUT/review --rule B [params] [--n 60]

Accepted characters are printed; abstained glyphs print as a box; glyphs of other fonts keep their own text.
Lines are sampled (seed 11) from lines that contain at least one accepted decoded glyph, stratified by paper.
Sheets contain exam text: --out must be outside the repository.
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import random
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from fontkey import build_lines, is_bad, norm_text  # noqa: E402
from score import decide  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--real', required=True)
    ap.add_argument('--dump', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rule', default='B')
    ap.add_argument('--tau', type=float, required=True)
    ap.add_argument('--delta', type=float, required=True)
    ap.add_argument('--dmax', type=float, required=True)
    ap.add_argument('--gap', type=float, default=0.0)
    ap.add_argument('--n', type=int, default=60)
    a = ap.parse_args()
    if os.path.abspath(a.out).lower().startswith(REPO.lower()):
        sys.exit('--out must be outside the repository')
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw, ImageFont
    rows = json.load(open(a.real, encoding='utf8'))['rows']
    key = defaultdict(dict)
    for r in rows:
        out = decide(r, a.rule, a.tau, a.delta, a.dmax, a.gap)
        key[r['rel']][(r['font'], r['cid'])] = out
    rng = random.Random(11)
    cands = []
    for rel, k in key.items():
        if not any(v is not None for v in k.values()):
            continue
        d = pickle.load(open(os.path.join(a.dump, rel.replace('/', '__') + '.pkl'), 'rb'))
        lines = [ln for ln in build_lines(d['recs']) if any(g['font'] and (g['font'], str(g['cid'] if g['cid'] is not None else g['text'])) in k and k[(g['font'], str(g['cid'] if g['cid'] is not None else g['text']))] is not None for g in ln)]
        rng.shuffle(lines)
        cands.append((rel, d, lines[:3]))
    rng.shuffle(cands)
    picked = []
    i = 0
    while len(picked) < a.n and any(c[2] for c in cands):
        rel, d, ls = cands[i % len(cands)]
        if ls:
            picked.append((rel, d, ls.pop()))
        i += 1
    font = ImageFont.truetype('C:/Windows/Fonts/seguisym.ttf', 22)
    os.makedirs(a.out, exist_ok=True)
    manifest, sheet, sheet_no, y = [], None, 0, 0
    W, H = 1600, 2200
    docs = {}

    def flush():
        nonlocal sheet, sheet_no, y
        if sheet is not None:
            sheet.save(os.path.join(a.out, f'sheet{sheet_no:02d}.png'))
            sheet_no += 1
        sheet, y = Image.new('RGB', (W, H), 'white'), 0

    flush()
    for idx, (rel, d, ln) in enumerate(picked):
        k = key[rel]
        pdf = os.path.join(REPO, 'tmp-fixtures', d['base'], rel)
        if pdf not in docs:
            docs[pdf] = pdfium.PdfDocument(pdf)
        gl = [g for g in ln if g['font']]
        page = gl[0]['page']
        pg = docs[pdf][page]
        h = pg.get_height()
        x0, x1 = min(g['x0'] for g in gl) - 2, max(g['x1'] for g in gl) + 2
        top = max(g['y0'] + g['size'] for g in gl) + 2
        bot = min(g['y0'] for g in gl) - 3
        sc = 3
        img = pg.render(scale=sc, crop=(max(0, x0), max(0, bot), max(0, pg.get_width() - x1), max(0, h - top))).to_pil()
        if img.width > W - 20:
            img = img.resize((W - 20, int(img.height * (W - 20) / img.width)))
        text = []
        n_dec = 0
        for g in ln:
            if g['font'] is None:
                text.append(' ')
                continue
            v = (g['font'], str(g['cid'] if g['cid'] is not None else g['text']))
            if v in k:
                out = k[v]
                text.append(out if out is not None else '\u25a1')
                n_dec += out is not None
            else:
                text.append(norm_text(g['text']) if not is_bad(g['text']) else '\u25a1')
        line_text = ''.join(text)
        need = img.height + 40
        if y + need > H:
            flush()
        sheet.paste(img, (10, y + 4))
        ImageDraw.Draw(sheet).text((10, y + img.height + 8), f'[{idx}] ' + line_text, fill=(180, 0, 0), font=font)
        y += need + 10
        manifest.append({'idx': idx, 'rel': rel, 'page': page, 'decoded_glyphs': n_dec, 'sheet': sheet_no})
    flush()
    json.dump(manifest, open(os.path.join(a.out, 'manifest.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print('lines', len(picked), 'sheets', sheet_no)


if __name__ == '__main__':
    main()

"""Review images for PA-C1 flags: the question's page area (red boxes = source characters PA-C1 rewrote) plus the
pipeline's output text and the characters PA-C1 reports missing.

  python tools/decipher/pa_review.py --out O --keys KEYS_JSON --dest D

O is a pa_audit.py output directory (O/base, O/pa). Images contain exam pages: D must be outside the repository.
"""
import argparse
import json
import os
import sys
import textwrap

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
from dump_outlines import REPO, SPLIT  # noqa: E402

S = 2.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--keys', required=True)
    ap.add_argument('--dest', required=True)
    a = ap.parse_args()
    if os.path.abspath(a.dest).lower().startswith(REPO.lower()):
        sys.exit('--dest must be outside the repository')
    os.makedirs(a.dest, exist_ok=True)
    meta = {p['rel']: p for p in json.load(open(SPLIT, encoding='utf8'))['papers']}
    base = {r['key']: r for r in json.load(open(os.path.join(a.out, 'base', 'records.json'), encoding='utf8'))}
    pa = {r['key']: r for r in json.load(open(os.path.join(a.out, 'pa', 'records.json'), encoding='utf8'))}
    aud = {x['key']: x for x in json.load(open(os.path.join(a.out, 'pa', 'audit.json'), encoding='utf8'))}
    keys = json.load(open(a.keys, encoding='utf8'))
    try:
        fnt = ImageFont.truetype('seguisym.ttf', 18)
    except OSError:
        fnt = ImageFont.load_default()
    for n, k in enumerate(keys):
        rb, rp = base[k], pa[k]
        m = meta[rp['rel']]
        pdf = pdfium.PdfDocument(os.path.join(REPO, 'tmp-fixtures', m['base'], rp['rel']))
        src = [c for c in rp['source'] if 'top' in c]
        changed = [c2 for c1, c2 in zip(rb['source'], rp['source']) if c1.get('ch') != c2.get('ch')]
        off = 1  # SRCA pages are 1-based (checked in pa_audit prepare on every run used here)
        panels = []
        for pg in sorted({c['page'] for c in src}):
            cs = [c for c in src if c['page'] == pg]
            top, bot = max(0, min(c['top'] for c in cs) - 6), max(c['bottom'] for c in cs) + 6
            page = pdf[pg - off]
            img = page.render(scale=S).to_pil().convert('RGB')
            page.close()
            dr = ImageDraw.Draw(img)
            for c in changed:
                if c['page'] == pg:
                    dr.rectangle([c['x0'] * S - 2, c['top'] * S - 2, c['x1'] * S + 2, c['bottom'] * S + 2], outline=(220, 0, 0), width=2)
            panels.append(img.crop((0, int(top * S), img.width, int(bot * S))))
        pdf.close()
        txt = 'OUTPUT: ' + rp['text'].strip()
        miss = 'PA-C1 MISSING: ' + ' '.join(aud[k]['missing']) + '   | rewritten: ' + ' '.join(f"{c1.get('ch')!r}->{c2.get('ch')!r}" for c1, c2 in zip(rb['source'], rp['source']) if c1.get('ch') != c2.get('ch'))[:600]
        lines = sum((textwrap.wrap(t, 150) for t in (miss, txt)), [])[:40]
        W = max(p.width for p in panels)
        H = sum(p.height for p in panels) + 24 * len(lines) + 10
        sheet = Image.new('RGB', (W, H), 'white')
        y = 0
        for p in panels:
            sheet.paste(p, (0, y))
            y += p.height
        d = ImageDraw.Draw(sheet)
        for ln in lines:
            d.text((6, y + 4), ln, fill=(0, 0, 160), font=fnt)
            y += 24
        if sheet.height > 2400:
            sheet = sheet.crop((0, 0, W, 2400))
        sheet.save(os.path.join(a.dest, f'{n:02d}.png'))
    print('images', len(keys))


if __name__ == '__main__':
    main()

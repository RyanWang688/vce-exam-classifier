r"""HYPERION: reference-free silent-error detector by conservation of evidence.

For every question of a bank run, compare the letters and digits the PDF text layer holds inside the question's own
page regions (crop.regions) with the letters and digits of the engine's output (stem + parts). Anything the page holds
that the output lacks is a candidate silent loss; anything the output holds that the page lacks is a candidate
invention. No reference answer is used, so this can run on material nobody has transcribed.

What it cannot see (by construction): wrong structure with the same characters (a broken cases array, a fraction
read as two lines), lost spaces, and lies in the PDF's own Unicode labels (the text layer repeats the lie).

Usage: python -I -X utf8 tools/hyperion/conservation.py --run DIR --split SPLIT.json --root FIXTURE_DIR --out OUT.json
Output: per-question flags and counts only (no exam text).
"""
import argparse
import collections
import glob
import json
import os
import re
import unicodedata

import pypdfium2 as pdfium

OPS = r'Pr|sin|cos|tan|log|ln|exp|det|lim|max|min|cis|sec|cosec|cot|arcsin|arccos|arctan|Var|SD|sd|var|E'


def norm(t):
    return unicodedata.normalize('NFKC', t)


def out_alnum(q):
    # part labels (a. b. / i ii) are on the page but stored apart from the part text
    t = '\n'.join([q.get('text') or ''] + [f"{p.get('label') or ''} {p.get('text') or ''}" for p in q.get('sub_parts') or []])
    t = norm(t)
    t = re.sub(r'\\(' + OPS + r')(?![A-Za-z])', r' \1 ', t)
    t = re.sub(r'\\(?:begin|end)\{[A-Za-z*]+\}', '', t)
    t = re.sub(r'\\[A-Za-z]+', '', t)
    t = re.sub(r'\(?\b\d+\s*marks?\b\)?', '', t)
    return collections.Counter(re.sub(r'[^0-9A-Za-z]', '', t))


def page_alnum(pdf, q):
    regions = ((q.get('crop') or {}).get('regions')) or []
    text = []
    for r in regions:
        # papers assembled from several files number pages past the first PDF: not located, not judged
        if not 1 <= r.get('page', 0) <= len(pdf):
            return collections.Counter(), False
        page = pdf[r['page'] - 1]
        w, h = page.get_size()
        top, bottom = r.get('topRatio', 0), r.get('cutBottom', 1)
        tp = page.get_textpage()
        text.append(tp.get_text_bounded(left=0, bottom=h * (1 - bottom), right=w, top=h * (1 - top)))
    t = norm('\n'.join(text))
    t = re.sub(r'Question\s*\d+(\s*\(continued\))?', '', t)
    t = re.sub(r'\(?\b\d+\s*marks?\b\)?', '', t)
    return collections.Counter(re.sub(r'[^0-9A-Za-z]', '', t)), bool(regions)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True)
    ap.add_argument('--split', required=True)
    ap.add_argument('--root', required=True, help='directory the split rels are relative to')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    papers = {p['sha'][:12]: p['rel'] for p in json.load(open(a.split, encoding='utf-8'))['papers']}
    rows = []
    for f in sorted(glob.glob(os.path.join(a.run, '*.bank.json'))):
        sha = os.path.basename(f)[:12]
        rel = papers.get(sha)
        if not rel or not rel.lower().endswith('.pdf'):
            continue
        try:
            pdf = pdfium.PdfDocument(os.path.join(a.root, rel))
        except Exception:
            continue
        seen = collections.Counter()
        for q in json.load(open(f, encoding='utf-8')).get('questions') or []:
            k = (q.get('section') or '-', str(q.get('question_number')))
            seen[k] += 1
            pg, located = page_alnum(pdf, q)
            out = out_alnum(q)
            lost, extra = pg - out, out - pg
            rows.append({'rel': rel, 'section': k[0], 'number': k[1], 'occurrence': seen[k], 'located': located,
                         'lost': sum(lost.values()), 'invented': sum(extra.values()), 'page_chars': sum(pg.values())})
    flagged = [r for r in rows if r['located'] and (r['lost'] or r['invented'])]
    summary = {'questions': len(rows), 'located': sum(r['located'] for r in rows), 'flagged': len(flagged),
               'flagged_lost': sum(1 for r in flagged if r['lost']), 'flagged_invented': sum(1 for r in flagged if r['invented'])}
    json.dump({'summary': summary, 'rows': rows}, open(a.out, 'w', encoding='utf-8'), indent=1)
    print(json.dumps(summary))


if __name__ == '__main__':
    main()

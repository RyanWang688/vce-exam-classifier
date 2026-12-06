"""TITAN P0: root-cause panorama of every severe formula error recorded in the four fidelity reviews (dev only).

Usage: python -I titan_panorama.py <census json from census of a run> [<census json of a later run>]

Each record has exactly one primary cause (R1..R7, as assigned by the reviewer), so the primary classes are
mutually exclusive. A secondary mechanism is derived from the error kind and source (text layer / docx / OCR)
and from whether the paper draws its formulas as filled outlines (no text layer for letters).
Status: open = question text identical to the reviewed text (error certainly still present);
changed = text differs (needs re-review); missing = question not found.
"""
import collections, json, sys

sys.stdout.reconfigure(encoding='utf-8')
CAUSES = {
    'R1': 'OCR / scanned-page route',
    'R2': 'spatial assembly (fraction / script / matrix / bracket roles)',
    'R3': 'glyph identity (font decoding, outline-drawn glyphs)',
    'R4': 'reading order / spacing',
    'R6': 'sub-part segmentation',
    'R7': 'stem content lost',
}
OUTLINE_PAPERS = ('2009 MAV Trial', '2010 MAV Trial')


def secondary(r):
    if any(p in r['rel'] for p in OUTLINE_PAPERS):
        return 'outline-drawn formula'
    return f"{r['source'] or '?'}:{r['kind'] or '?'}"


def summary(rows):
    sev = [r for r in rows if r['severe']]
    out = {'severe': len(sev), 'by_status': dict(collections.Counter(r['status'] for r in sev))}
    open_ = [r for r in sev if r['status'] == 'open']
    out['open_by_primary'] = collections.Counter(r['cause'] for r in open_).most_common()
    out['open_by_secondary'] = collections.Counter(secondary(r) for r in open_).most_common(12)
    out['open_questions'] = len({(r['round'], r['id']) for r in open_})
    out['open_by_paper'] = collections.Counter(r['rel'] for r in open_).most_common(10)
    cum, total, pareto = 0, len(open_), []
    for cause, n in out['open_by_primary']:
        cum += n
        pareto.append((cause, CAUSES.get(cause, cause), n, round(100 * cum / max(total, 1), 1)))
    out['pareto'] = pareto
    return out


before = json.load(open(sys.argv[1], encoding='utf-8'))
print(json.dumps(summary(before), ensure_ascii=False, indent=1))
if len(sys.argv) > 2:
    after = json.load(open(sys.argv[2], encoding='utf-8'))
    print(json.dumps(summary(after), ensure_ascii=False, indent=1))

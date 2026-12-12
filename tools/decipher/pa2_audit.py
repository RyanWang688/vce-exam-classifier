"""PA-C2: SRCA v6 conservation with the source view corrected by page-confirmed, object-keyed glyph identity
(docs/eval/AEGIS_PAC2_PROTOCOL.md). Only broken-text glyphs and whitespace-over-ink glyphs are rewritten, with
single-character witnesses accepted by WITNESS-V + rule L + rule X (leave own family out).

  python tools/decipher/pa2_audit.py prepare --run-dir R --dump OBJKEY_DUMP --out O
  python tools/corpus/srca.py audit --dir O/base ; python tools/corpus/srca.py audit --dir O/pa
  python tools/decipher/pa_audit.py compare --out O [--labels ...]      (compare is unchanged)

R, OBJKEY_DUMP and O hold exam text: all must be outside the repository.
"""
import argparse
import bisect
import json
import os
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'corpus'))
import witness as W  # noqa: E402
from objkey import ObjAggregator  # noqa: E402
from dump_outlines import REPO, SPLIT  # noqa: E402
from fontkey import is_bad  # noqa: E402
import srca  # noqa: E402
from pdfminer.layout import LTChar  # noqa: E402
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager  # noqa: E402
from pdfminer.pdfpage import PDFPage  # noqa: E402

TOL = 0.6


def occurrences(path):
    """{page: {fontname: sorted [(x0, top, fkey, cid)]}} with fkey = '<name>#<objid>' as in objkey.py."""
    rm = PDFResourceManager()
    dev = ObjAggregator(rm, laparams=None)
    it = PDFPageInterpreter(rm, dev)
    occ = {}
    with open(path, 'rb') as fh:
        for pi, page in enumerate(PDFPage.get_pages(fh)):
            it.process_page(page)
            ids = {id(v): k for k, v in rm._cached_fonts.items()}
            lt = dev.get_result()
            by = defaultdict(list)
            for o in lt:
                if isinstance(o, LTChar):
                    fk = '%s#%s' % (o.fontname, ids.get(id(getattr(o, 'fobj', None)), '?'))
                    by[o.fontname].append((o.x0, lt.y1 - o.y1, fk, getattr(o, 'cid', None)))
            occ[pi] = {}
            for f, v in by.items():
                v.sort(key=lambda x: x[0])
                occ[pi][f] = ([x[0] for x in v], v)
    return occ


def find(occ, page, font, x0, top):
    names = list(occ.get(page, {}))
    fonts = [f for f in names if f == font or f.split('+', 1)[-1] == font] if font else names
    for f in fonts:
        xs, lst = occ[page][f]
        i = bisect.bisect_left(xs, x0 - TOL)
        while i < len(lst) and lst[i][0] <= x0 + TOL:
            if abs(lst[i][1] - top) <= TOL:
                return lst[i][2], lst[i][3]
            i += 1
    return None


def target(c):
    new = srca.norm(c)
    k = unicodedata.normalize('NFKC', new)
    if len(k) == 1 and k.isalnum():
        new = k
    return new


def cmd_prepare(a):
    for p in (a.run_dir, a.dump, a.out):
        if os.path.abspath(p).lower().startswith(REPO.lower()):
            sys.exit('all directories must be outside the repository')
    meta = {p['rel']: p for p in json.load(open(SPLIT, encoding='utf8'))['papers']}
    recs = json.load(open(os.path.join(a.run_dir, 'records.json'), encoding='utf8'))
    docs = W.load(a.dump)

    class V:
        verified = True
        selfcheck = True
        lib_folds = [0, 1]
    W.setup_v(docs, V)
    lib = W.build_library(docs, {0, 1})
    vdoc = {d['rel']: d for d in docs}
    changes = defaultdict(list)
    stats = Counter()
    out = []
    by_rel = defaultdict(list)
    for r in recs:
        by_rel[r['rel']].append(r)
    for rel, rs in by_rel.items():
        m = meta.get(rel)
        d = vdoc.get(rel)
        if not m or m['set'] != 'dev' or d is None:
            stats['papers_without_dump'] += 1
            out += rs
            continue
        occ = occurrences(os.path.join(REPO, 'tmp-fixtures', m['base'], rel))
        sample = [c for r in rs for c in (r['source'] or [])[:200] if not c.get('drawn') and 'x0' in c][:2000]
        off = max((1, 0), key=lambda o: sum(find(occ, c['page'] - o, c.get('font', ''), c['x0'], c['top']) is not None for c in sample))
        for r in rs:
            r = json.loads(json.dumps(r))
            for c in (r['source'] or []):
                if c.get('drawn') or 'x0' not in c:
                    continue
                stats['source_chars'] += 1
                hit = find(occ, c['page'] - off, c.get('font', ''), c['x0'], c['top'])
                if hit is None:
                    stats['unmatched'] += 1
                    continue
                t = d['types'].get(hit)
                if t is None or not W.verified(t):
                    stats['not_page_confirmed'] += 1
                    continue
                stats['page_confirmed'] += 1
                if W.broken(t):
                    kind = 'pa2:broken'
                elif W.ink_lie(t):
                    kind = 'pa2:ink'
                else:
                    continue
                got, why = W.rule_L(lib, t['key'], exclude_family=d['family'])
                if got is not None and kind == 'pa2:broken' and W.self_conflict(t, got):
                    got, why = None, 'self_conflict'
                if got is None or not got.strip():
                    stats[kind + '_abstain'] += 1
                    continue
                if len(got) != 1:
                    stats[kind + '_multichar_skipped'] += 1
                    continue
                new = target(got)
                if new == c['ch']:
                    stats[kind + '_same'] += 1
                    continue
                changes[r['key']].append({'raw': c.get('raw'), 'old': c['ch'], 'new': new, 'kind': kind,
                                          'font': hit[0], 'cid': hit[1], 'drawing': t['key']})
                stats[kind] += 1
                c['ch'] = new
            out.append(r)
    for sub, rs in (('base', recs), ('pa', out)):
        o = os.path.join(a.out, sub)
        os.makedirs(o, exist_ok=True)
        json.dump(rs, open(os.path.join(o, 'records.json'), 'w', encoding='utf8'), ensure_ascii=False)
        for f in ('render-in.json', 'render-out.json'):
            shutil.copyfile(os.path.join(a.run_dir, f), os.path.join(o, f))
    json.dump(changes, open(os.path.join(a.out, 'pa-changes.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=0)
    stats['questions_changed'] = len(changes)
    stats['papers_changed'] = len({k.split('|')[0] for k in changes})
    print(json.dumps(stats, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['prepare'])
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--dump', required=True)
    ap.add_argument('--out', required=True)
    cmd_prepare(ap.parse_args())


if __name__ == '__main__':
    main()

"""FONTKEY experiments (AEGIS checkpoint 7). Dev only; output with exam text goes to --out (outside the repo).

  python tools/decipher/experiment.py census  --dump DIR --out OUT
  python tools/decipher/experiment.py simulate --dump DIR --out OUT --fold tune|test [--tau T]
  python tools/decipher/experiment.py real     --dump DIR --out OUT --tau T

Folds: Dev papers are split by exam family (sha1 of the split-v4 `family` field mod 4): 0-1 train the language and
width models, 2 tunes the abstention margin, 3 is the frozen test fold. Val, holdout and blind sets are never read.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import pickle
import random
import re
import sys
import time
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from fontkey import CharLM, Solver, WidthModel, build_lines, is_bad, norm_text, family, shape_terms  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SPLIT = os.path.join(REPO, 'tools', 'corpus', 'split-2026-12-01-v4.json')


def load_meta():
    s = json.load(open(SPLIT, encoding='utf8'))
    return {p['rel']: p for p in s['papers'] if p['set'] == 'dev'}


def fold_of(meta):
    return int(hashlib.sha1(meta['family'].encode('utf8')).hexdigest(), 16) % 4


def load_papers(dump):
    meta = load_meta()
    out = []
    for f in sorted(glob.glob(os.path.join(dump, '*.pkl'))):
        d = pickle.load(open(f, 'rb'))
        m = meta.get(d['rel'])
        if not m:  # not Dev under split v4: never used
            continue
        d['fold'] = fold_of(m)
        d['family_key'] = m['family']
        d['path'] = f
        out.append(d)
    return out


def font_stats(recs):
    st = defaultdict(lambda: {'n': 0, 'bad': 0, 'texts': Counter()})
    for r in recs:
        s = st[r[1]]
        s['n'] += 1
        if is_bad(r[3]):
            s['bad'] += 1
        s['texts'][r[3]] += 1
    return st


def train_models(papers, order=5):
    lm, wm = CharLM(order), WidthModel()
    nlines = 0
    for d in papers:
        st = font_stats(d['recs'])
        bad_fonts = {f for f, s in st.items() if s['bad']}
        for line in build_lines(d['recs']):
            if any(g['font'] in bad_fonts for g in line if g['font']):
                continue
            s = ''.join(SPACE_OR(g) for g in line)
            s = ' '.join(s.split(' '))
            if len(s.strip()) >= 3:
                lm.train_line(s)
                nlines += 1
            for g in line:
                if g['font'] and g['size'] > 0:
                    wm.add(g['font'], norm_text(g['text']), (g['x1'] - g['x0']) / g['size'])
    lm.finish()
    wm.finish()
    return lm, wm, nlines


def SPACE_OR(g):
    return ' ' if g['font'] is None else norm_text(g['text'])


def alphabet_from(lm, min_count=30):
    return [c for c, n in lm.vocab.items() if n >= min_count and c not in '\x02\x03']


def cmd_census(a):
    papers = load_papers(a.dump)
    rows = []
    for d in papers:
        for f, s in font_stats(d['recs']).items():
            rows.append({'rel': d['rel'], 'publisher': d['publisher'], 'fold': d['fold'], 'font': f, 'family': family(f),
                         'n': s['n'], 'bad': s['bad'], 'distinct': len(s['texts'])})
    os.makedirs(a.out, exist_ok=True)
    json.dump(rows, open(os.path.join(a.out, 'census.json'), 'w', encoding='utf8'))
    tot = sum(r['n'] for r in rows)
    bad = sum(r['bad'] for r in rows)
    badp = {r['rel'] for r in rows if r['bad']}
    print(f'papers {len(papers)}  glyphs {tot}  bad {bad} ({bad / tot:.2%})  papers with bad glyphs {len(badp)}')
    byfam = Counter()
    for r in rows:
        byfam[r['family']] += r['bad']
    print('bad by family', byfam.most_common(15))
    big = [r for r in rows if r['bad'] >= 10 and r['bad'] / r['n'] >= 0.3]
    print('fonts with >=10 bad and >=30% bad:', len(big), 'covering', sum(r['bad'] for r in big), 'bad glyphs')


NON_TEXT = re.compile(r'symbol|euclid|mt-extra|wingding|dingbat|math|mtsy|mtex|cmsy|cmex|msbm|msam', re.I)


def is_text_font(fontname, s):
    """Simulation targets must be fonts whose own mapping is trustworthy ground truth: text fonts whose glyphs
    are mostly ASCII letters, digits, spaces and punctuation (symbol fonts can carry a lying Latin-1 mapping)."""
    if NON_TEXT.search(fontname):
        return False
    asc = sum(n for t, n in s['texts'].items() if len(t) == 1 and (t.isascii() and (t.isalnum() or t in ' .,;:()-?!\'\t')))
    return asc >= 0.8 * s['n']


def pick_targets(d, rng, min_n=30, min_distinct=6, per_paper=2):
    st = font_stats(d['recs'])
    ok = [f for f, s in st.items() if not s['bad'] and s['n'] >= min_n and len(s['texts']) >= min_distinct and is_text_font(f, s)]
    rng.shuffle(ok)
    return ok[:per_paper]


def truth_for(d, font):
    t = defaultdict(Counter)
    for r in d['recs']:
        if r[1] == font:
            t[r[2] if r[2] is not None else r[3]][norm_text(r[3])] += 1
    return {(font, k): c.most_common(1)[0][0] for k, c in t.items() if len(c) == 1}


_W = {}
FOLD = {rel: fold_of(m) for rel, m in load_meta().items()}


def _init_worker(model_path, use_shape=True):
    m = pickle.load(open(model_path, 'rb'))
    _W.update(m)
    _W['shape'] = use_shape


def get_models(papers, out):
    path = os.path.join(out, 'models.pkl')
    if os.path.exists(path):
        return path
    lm, wm, nl = train_models([d for d in papers if d['fold'] in (0, 1)])
    wm.fam = wm.pool = None
    lm.cache = {}
    os.makedirs(out, exist_ok=True)
    pickle.dump({'lm': lm, 'wm': wm, 'alpha': alphabet_from(lm), 'lm_lines': nl}, open(path, 'wb'))
    return path


def _solve_job(job):
    path, fonts, truth_mode = job
    d = pickle.load(open(path, 'rb'))
    lines = build_lines(d['recs'])
    t0 = time.time()
    fonts = set(fonts)
    variables = {(r[1], r[2] if r[2] is not None else r[3]) for r in d['recs'] if r[1] in fonts}
    evidence, shape_err = {}, None
    if _W.get('shape', True):
        from glyphshape import shape_evidence
        pdf = os.path.join(REPO, 'tmp-fixtures', d['base'], d['rel'])
        try:
            evidence = shape_evidence(pdf, d['recs'], variables, fonts, {v: _W['alpha'] for v in variables})
        except Exception as e:  # rendering failure: no pixel evidence, recorded as such
            shape_err = repr(e)[:120]
    terms, default = shape_terms(evidence, _W['alpha'], **_W.get('shape_params', {}))
    solver = Solver(_W['lm'], _W['wm'], _W['alpha'], seed=1)
    sol = solver.solve(lines, fonts, shape=terms, shape_default=default)
    orig = {}
    for r in d['recs']:
        if r[1] in fonts:
            orig.setdefault((r[1], r[2] if r[2] is not None else r[3]), Counter())[norm_text(r[3])] += 1
    key = {v: r['char'] for v, r in sol.items()}
    lids = {li for v in sol for li, _ in solver.occ[v]}
    strs = [''.join(solver._line_string(lines[li], key)) for li in lids]
    nchar = sum(len(x) + 1 for x in strs)
    font_ll = sum(_W['lm'].score(x) for x in strs) / max(1, nchar)
    shape = evidence
    rows = []
    for v, r in sol.items():
        o = orig.get(v, Counter())
        rows.append({'rel': d['rel'], 'publisher': d['publisher'], 'fold': FOLD.get(d['rel']), 'font': v[0], 'family': family(v[0]),
                     'cid': str(v[1]), 'truth': o.most_common(1)[0][0] if truth_mode and len(o) == 1 else None,
                     'orig': o.most_common(1)[0][0] if o else None,
                     'pred': r['char'], 'margin': round(r['margin'], 3), 'count': r['count'], 'alt': r['alt'],
                     'width_ll': round(r['width_ll'], 2), 'font_ll': round(font_ll, 4), 'secs': round(time.time() - t0, 1),
                     'cands': r['cands'], 'shape_term': r['shape_term'],
                     'shape': {c: [round(x[0], 4), x[1]] for c, x in shape.get(v, {}).items()},
                     'shape_error': shape_err})
    return rows


def run_jobs(jobs, model_path, workers, use_shape=True):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    rows, t0 = [], time.time()
    with ProcessPoolExecutor(workers, initializer=_init_worker, initargs=(model_path, use_shape)) as ex:
        futs = [ex.submit(_solve_job, j) for j in jobs]
        for i, f in enumerate(as_completed(futs)):
            rows.extend(f.result())
            if i % 20 == 0:
                print(i, '/', len(jobs), f'{time.time() - t0:.0f}s', flush=True)
    return rows


def cmd_simulate(a):
    papers = load_papers(a.dump)
    model_path = get_models(papers, a.out)
    want = {'tune': 2, 'test': 3}[a.fold]
    rng = random.Random(7)
    jobs = []
    for d in [p for p in papers if p['fold'] == want]:
        for font in pick_targets(d, rng):
            jobs.append((d['path'], [font], True))
    rows = run_jobs(jobs, model_path, a.workers, not a.no_shape)
    json.dump({'fold': a.fold, 'shape': not a.no_shape, 'targets': len(jobs), 'rows': rows}, open(os.path.join(a.out, f'sim-{a.fold}{"-noshape" if a.no_shape else ""}.json'), 'w', encoding='utf8'))
    print('targets', len(jobs), 'rows', len(rows))


def cmd_real(a):
    papers = load_papers(a.dump)
    model_path = get_models(papers, a.out)
    jobs = []
    for d in [p for p in papers if p['fold'] in (2, 3)]:
        st = font_stats(d['recs'])
        broken = [f for f, s in st.items() if s['bad'] >= a.min_bad and s['bad'] / s['n'] >= 0.3]
        if broken:
            jobs.append((d['path'], broken, False))
    rows = run_jobs(jobs, model_path, a.workers)
    json.dump({'papers': len(jobs), 'rows': rows}, open(os.path.join(a.out, 'real.json'), 'w', encoding='utf8'))
    print('papers', len(jobs), 'rows', len(rows))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['census', 'simulate', 'real'])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--fold', default='tune')
    ap.add_argument('--tau', type=float, default=8.0)
    ap.add_argument('--min-bad', type=int, default=10)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--no-shape', action='store_true')
    a = ap.parse_args()
    if os.path.abspath(a.out).lower().startswith(REPO.lower()):
        sys.exit('--out must be outside the repository (it holds exam text)')
    {'census': cmd_census, 'simulate': cmd_simulate, 'real': cmd_real}[a.cmd](a)

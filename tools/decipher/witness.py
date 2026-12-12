"""GLYPH WITNESS: recover a broken glyph's character from other documents that print the identical drawing.

Evidence unit: the canonical drawing of a glyph (tools/decipher/outline.py): the glyph drawn from its own embedded
font program, by char code, at a fixed size and pixel origin. Identical drawing => identical printed shape,
independent of any text layer. A library maps drawings to the characters that *other* documents' working text layers
assign to them; independence is counted in exam families (split v4 'family'), never in occurrences.

Rule L (pre-registered, no free parameters):
  accept char c for drawing k iff  families(k, c) >= 2  and  families(k, c') == 0 for every other c'.
  Otherwise abstain: 'unseen' (k not in library), 'single' (one family only), 'conflict' (>1 char).

  python tools/decipher/witness.py audit   --dump D [--lib-folds 0 1]
  python tools/decipher/witness.py heldout --dump D [--eval-folds 2 3]
  python tools/decipher/witness.py real    --dump D [--eval-folds 2 3] [--fontkey REAL_JSON]
  python tools/decipher/witness.py sample  --dump D --out O --n 120 --seed 21   (accepted real broken types, for review)

D holds exam text and stays outside the repository; printed output is aggregate counts plus glyph characters.
"""
import argparse
import glob
import hashlib
import json
import os
import pickle
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from fontkey import is_bad, norm_text, family  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SPLIT = os.path.join(REPO, 'tools', 'corpus', 'split-2026-12-01-v4.json')
SYMBOL_FONT = re.compile(r'symbol|euclid|mt-extra|wingding|dingbat|math|mtsy|mtex|cmsy|cmex|msbm|msam', re.I)


_OBJ = re.compile(r'#(\d+|\?)$')


def fname(font):
    """Font name of a type's font: OBJKEY dumps key fonts as '<name>#<objid>'; older dumps use the name itself."""
    return _OBJ.sub('', font)


def fold_of(fam):
    return int(hashlib.sha1(fam.encode('utf8')).hexdigest(), 16) % 4


def load(dump):
    meta = {p['rel']: p for p in json.load(open(SPLIT, encoding='utf8'))['papers'] if p['set'] == 'dev'}
    docs = []
    for f in sorted(glob.glob(os.path.join(dump, '*.pkl'))):
        d = pickle.load(open(f, 'rb'))
        m = meta.get(d['rel'])
        if not m or d['types'] is None:
            continue
        d['family'] = m['family']
        d['fold'] = fold_of(m['family'])
        docs.append(d)
    return docs


def trusted_char(t):
    """The single text-layer string this glyph type carries (>= 95% of occurrences), or None."""
    good = Counter({norm_text(s): n for s, n in t['texts'].items() if not is_bad(s)})
    if not good:
        return None
    s, n = good.most_common(1)[0]
    return s if n >= 0.95 * t['n'] else None


def broken(t):
    return any(is_bad(s) for s in t['texts'])


VERIFY = {'on': False, 'tau': 0.30, 'selfcheck': False}
UNTRUSTED_FONTS = set()   # (rel, font) whose text layer disagrees with the other families' consensus (WITNESS-V)


def verified(t):
    rb = t.get('rb')
    if rb is None:
        return False
    return rb['status'] == 'blank' or (rb['status'] == 'ink' and rb['dist'] <= VERIFY['tau'])


def usable(t):
    if t.get('key', 'NOFONT') == 'NOFONT':
        return False
    return verified(t) if VERIFY['on'] else True


def ink_lie(t):
    """Text layer says whitespace while the page-confirmed drawing has ink: a proven text-layer lie."""
    c = trusted_char(t)
    return c is not None and c.strip() == '' and t.get('rb', {}).get('status') == 'ink' and t['key'] != 'EMPTY'


_DASH = str.maketrans({'\u2212': '-', '\u2010': '-'})


def _canon(x):
    return unicodedata.normalize('NFKC', x).translate(_DASH)


def readable_parts(t):
    """Rule X: the readable part of each text string (private use, U+FFFD, controls removed; '(cid:' strings empty),
    keeping non-empty, non-whitespace parts."""
    out = set()
    for s in t['texts']:
        if s.startswith('(cid:'):
            continue
        v = ''.join(ch for ch in s if not (0xE000 <= ord(ch) <= 0xF8FF or ord(ch) == 0xFFFD or (ord(ch) < 0x20 and ch != '\t')))
        if v.strip():
            out.add(_canon(v))
    return out


def self_conflict(t, c):
    V = readable_parts(t)
    return bool(V) and _canon(c) not in V


def build_library(docs, folds):
    lib = defaultdict(lambda: defaultdict(lambda: {'fam': set(), 'pap': set(), 'occ': 0}))
    for d in docs:
        if d['fold'] not in folds:
            continue
        for (font, cid), t in d['types'].items():
            if not usable(t) or broken(t):
                continue
            if VERIFY['on'] and (ink_lie(t) or (d['rel'], fname(font)) in UNTRUSTED_FONTS):
                continue
            c = trusted_char(t)
            if c is None:
                continue
            e = lib[t['key']][c]
            e['fam'].add(d['family'])
            e['pap'].add(d['rel'])
            e['occ'] += t['n']
    return lib


def rule_L(lib, key, exclude_family=None):
    if key not in lib:
        return None, 'unseen'
    fams = {c: len(e['fam'] - {exclude_family}) for c, e in lib[key].items()}
    fams = {c: n for c, n in fams.items() if n}
    if not fams:
        return None, 'unseen'
    if len(fams) > 1:
        return None, 'conflict'
    (c, n), = fams.items()
    return (c, 'ok') if n >= 2 else (None, 'single')


def flag_fonts(docs, folds, min_bad=3, share=0.20):
    """WITNESS-V: a font is untrusted as a witness when its glyphs disagree with the consensus of the *other*
    families for >= share of its witnessed glyphs (and >= min_bad glyphs). Uses a first-pass library."""
    lib = build_library(docs, folds)
    bad = set()
    for d in docs:
        if d['fold'] not in folds:
            continue
        per = defaultdict(lambda: [0, 0])
        for (font, cid), t in d['types'].items():
            if not usable(t) or broken(t) or t['key'] == 'EMPTY':
                continue
            c = trusted_char(t)
            if c is None:
                continue
            got, why = rule_L(lib, t['key'], exclude_family=d['family'])
            if got is None:
                continue
            per[fname(font)][0] += 1
            per[fname(font)][1] += got != c
        for font, (n, k) in per.items():
            if k >= min_bad and k >= share * n:
                bad.add((d['rel'], font))
    return bad


def setup_v(docs, a):
    VERIFY['selfcheck'] = bool(getattr(a, 'selfcheck', False))
    if getattr(a, 'verified', False):
        VERIFY['on'] = True
        UNTRUSTED_FONTS.clear()
        UNTRUSTED_FONTS.update(flag_fonts(docs, set(a.lib_folds)))
        print(json.dumps({'witness_v': True, 'tau': VERIFY['tau'], 'untrusted_fonts_in_library_folds': len(UNTRUSTED_FONTS)}))


def cluster_ci(units, reps=2000, seed=1):
    """units: {cluster: [(weight, wrong_bool)]} -> 95% percentile bootstrap of sum(w*wrong)/sum(w), resampling clusters."""
    rng = random.Random(seed)
    ks = list(units)
    est = []
    for _ in range(reps):
        a = w = 0
        for k in (rng.choice(ks) for _ in ks):
            for wt, bad in units[k]:
                a += wt
                w += wt * bad
        est.append(w / a if a else 0.0)
    est.sort()
    return round(est[int(0.025 * reps)], 5), round(est[int(0.975 * reps) - 1], 5)


def wilson(k, n, z=1.96):
    if not n:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return round((c - r) / d, 5), round((c + r) / d, 5)


def cmd_audit(a):
    docs = load(a.dump)
    setup_v(docs, a)
    lib = build_library(docs, set(a.lib_folds))
    keys = [k for k in lib if k != 'EMPTY']
    conf = [k for k in keys if len(lib[k]) > 1]
    conf2 = [k for k in keys if sum(1 for e in lib[k].values() if len(e['fam']) >= 2) > 1]
    pairs = Counter()
    for k in conf:
        cs = sorted(lib[k], key=lambda c: -len(lib[k][c]['fam']))
        pairs[(cs[0], cs[1])] += 1
    # leave-one-family-out: does each trusted type agree with the consensus of the *other* families?
    agree = disagree = occ_dis = occ_all = 0
    dis_examples = Counter()
    for d in docs:
        if d['fold'] not in a.lib_folds:
            continue
        for (font, cid), t in d['types'].items():
            if not usable(t) or broken(t) or t['key'] == 'EMPTY':
                continue
            c = trusted_char(t)
            if c is None:
                continue
            got, why = rule_L(lib, t['key'], exclude_family=d['family'])
            if got is None:
                continue
            occ_all += t['n']
            if got == c:
                agree += 1
            else:
                disagree += 1
                occ_dis += t['n']
                dis_examples[(c, got)] += 1
    print(json.dumps({
        'library_folds': a.lib_folds, 'drawings': len(keys),
        'drawings_with_more_than_one_char': len(conf),
        'drawings_with_two_chars_each_from_2plus_families': len(conf2),
        'top_conflict_pairs': [[list(p), n] for p, n in pairs.most_common(25)],
        'loo_types_agree': agree, 'loo_types_disagree': disagree, 'loo_disagree_wilson': wilson(disagree, agree + disagree),
        'loo_occ_disagree_share': round(occ_dis / occ_all, 5) if occ_all else None,
        'loo_disagree_pairs(own_text,consensus)': [[list(p), n] for p, n in dis_examples.most_common(25)],
    }, ensure_ascii=False, indent=1))


def cmd_heldout(a):
    docs = load(a.dump)
    setup_v(docs, a)
    lib = build_library(docs, {0, 1})
    by_fam_types = defaultdict(list)
    by_fam_occ = defaultdict(list)
    res = Counter()
    wrong_pairs = Counter()
    strata = defaultdict(Counter)
    for d in docs:
        if d['fold'] not in a.eval_folds:
            continue
        for (font, cid), t in d['types'].items():
            if not usable(t) or broken(t):
                continue
            c = trusted_char(t)
            if c is None:
                continue
            cls = 'symbol' if SYMBOL_FONT.search(font) else 'text'
            got, why = rule_L(lib, t['key'])
            res[why] += 1
            strata[cls]['types'] += 1
            strata[cls]['occ'] += t['n']
            if got is None:
                continue
            bad = got != c
            strata[cls]['acc_types'] += 1
            strata[cls]['acc_occ'] += t['n']
            strata[cls]['wrong_types'] += bad
            strata[cls]['wrong_occ'] += t['n'] * bad
            by_fam_types[d['family']].append((1, bad))
            by_fam_occ[d['family']].append((t['n'], bad))
            if bad:
                wrong_pairs[(c, got, family(font))] += 1
    out = {'eval_folds': a.eval_folds, 'abstain_reasons': dict(res), 'strata': {k: dict(v) for k, v in strata.items()}}
    for k, v in strata.items():
        out['strata'][k]['coverage_types'] = round(v['acc_types'] / v['types'], 4) if v['types'] else None
        out['strata'][k]['coverage_occ'] = round(v['acc_occ'] / v['occ'], 4) if v['occ'] else None
        out['strata'][k]['wrong_types_wilson_naive'] = wilson(v['wrong_types'], v['acc_types'])
    out['wrong_rate_types_family_cluster_ci'] = cluster_ci(by_fam_types)
    out['wrong_rate_occ_family_cluster_ci'] = cluster_ci(by_fam_occ)
    out['families_evaluated'] = len(by_fam_types)
    out['wrong_pairs(own_text,library,font_family)'] = [[list(p), n] for p, n in wrong_pairs.most_common(30)]
    print(json.dumps(out, ensure_ascii=False, indent=1))


def real_rows(docs, lib, folds):
    for d in docs:
        if d['fold'] not in folds:
            continue
        for (font, cid), t in d['types'].items():
            if not broken(t) or not usable(t):
                continue
            got, why = rule_L(lib, t['key'])
            if got is not None and VERIFY['selfcheck'] and self_conflict(t, got):
                got, why = None, 'self_conflict'
            yield d, font, cid, t, got, why


def cmd_real(a):
    docs = load(a.dump)
    setup_v(docs, a)
    lib = build_library(docs, {0, 1})
    st = defaultdict(Counter)
    fonts_any = defaultdict(set)
    fk = {}
    if a.fontkey:
        sys.path.insert(0, os.path.dirname(__file__))
        from score import decide
        for r in json.load(open(a.fontkey, encoding='utf8'))['rows']:
            m = re.match(r'\(cid:(\d+)\)$', str(r['cid']))
            if m:
                fk[(r['rel'], r['font'], int(m.group(1)))] = decide(r, 'B1', 80, 0.2, 0.8, 0)
    both = Counter()
    disagree = Counter()
    for d, font, cid, t, got, why in real_rows(docs, lib, set(a.eval_folds)):
        cls = 'symbol' if SYMBOL_FONT.search(font) else 'text'
        s = st[cls]
        s['types'] += 1
        s['occ'] += t['n']
        s['why_' + why] += 1
        fonts_any[cls].add((d['rel'], fname(font)))
        if got is not None:
            s['acc_types'] += 1
            s['acc_occ'] += t['n']
            fonts_any[cls + '_acc'].add((d['rel'], fname(font)))
        k = (d['rel'], font, cid)
        if k in fk:
            f = fk[k]
            both['fontkey_rows'] += 1
            if f is not None and got is not None:
                both['both_accept'] += 1
                if f == got:
                    both['agree'] += 1
                else:
                    disagree[(f, got)] += 1
            elif f is not None:
                both['fontkey_only'] += 1
            elif got is not None:
                both['witness_only'] += 1
    out = {'eval_folds': a.eval_folds}
    for cls, s in st.items():
        o = dict(s)
        o['fonts'] = len(fonts_any[cls])
        o['fonts_with_any_accept'] = len(fonts_any[cls + '_acc'])
        o['coverage_types'] = round(s['acc_types'] / s['types'], 4)
        o['coverage_occ'] = round(s['acc_occ'] / s['occ'], 4)
        out[cls] = o
    if fk:
        out['fontkey_join'] = dict(both)
        out['fontkey_vs_witness_disagreements(fontkey,witness)'] = [[list(p), n] for p, n in disagree.most_common(20)]
    print(json.dumps(out, ensure_ascii=False, indent=1))


def cmd_sample(a):
    docs = load(a.dump)
    setup_v(docs, a)
    lib = build_library(docs, {0, 1})
    rows = [(d['rel'], d['base'], font, cid, got, t['n'], t['texts'].most_common(1)[0][0], t.get('pos'))
            for d, font, cid, t, got, why in real_rows(docs, lib, set(a.eval_folds)) if got is not None]
    rng = random.Random(a.seed)
    # one unit = one glyph type; cap 4 per font so no single font dominates the sample
    seen = set()
    for f in (a.exclude or []):
        for r in json.load(open(f, encoding='utf8')):
            seen.add((r['rel'], fname(r['font']), r['cid']))
    rows = [r for r in rows if (r[0], fname(r[2]), r[3]) not in seen]
    rng.shuffle(rows)
    per_font = Counter()
    pick = []
    for r in rows:
        if per_font[(r[0], fname(r[2]))] < 4:
            per_font[(r[0], fname(r[2]))] += 1
            pick.append(r)
        if len(pick) >= a.n:
            break
    os.makedirs(a.out, exist_ok=True)
    json.dump([{'rel': r[0], 'base': r[1], 'font': r[2], 'cid': r[3], 'witness': r[4], 'occ': r[5], 'text': r[6], 'pos': r[7]} for r in pick],
              open(os.path.join(a.out, 'sample.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print('sampled', len(pick), 'types from', len(per_font), 'fonts,', len({r[0] for r in pick}), 'papers')


def cmd_lies(a):
    """Descriptive census of text-layer lies the page itself proves (WITNESS-V dump required):
    whitespace text over a page-confirmed inked drawing. Counted per glyph type, font, paper and family."""
    docs = load(a.dump)
    VERIFY['on'] = True
    st = Counter()
    fams, paps, fonts = set(), set(), set()
    by_font_family = Counter()
    for d in docs:
        for (font, cid), t in d['types'].items():
            if not usable(t) or broken(t):
                continue
            st['verified_types'] += 1
            st['verified_occ'] += t['n']
            if ink_lie(t):
                st['lie_types'] += 1
                st['lie_occ'] += t['n']
                fams.add(d['family'])
                paps.add(d['rel'])
                fonts.add((d['rel'], fname(font)))
                by_font_family[family(font)] += t['n']
    print(json.dumps({'all_dev_folds': True, **st, 'papers': len(paps), 'families': len(fams), 'fonts': len(fonts),
                      'papers_total': len(docs), 'by_font_family_occ': by_font_family.most_common(12)}, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['audit', 'heldout', 'real', 'sample', 'lies'])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--lib-folds', type=int, nargs='+', default=[0, 1])
    ap.add_argument('--eval-folds', type=int, nargs='+', default=[2, 3])
    ap.add_argument('--fontkey')
    ap.add_argument('--out')
    ap.add_argument('--n', type=int, default=120)
    ap.add_argument('--seed', type=int, default=21)
    ap.add_argument('--selfcheck', action='store_true', help='rule X: abstain when the witness contradicts the readable part of the glyph text')
    ap.add_argument('--exclude', nargs='*', help='sample.json files whose (rel, font name, cid) are excluded from sampling')
    ap.add_argument('--verified', action='store_true', help='WITNESS-V: page-confirmed drawings, no ink lies, trusted fonts only')
    a = ap.parse_args()
    if a.out and os.path.abspath(a.out).lower().startswith(REPO.lower()):
        sys.exit('--out must be outside the repository')
    {'audit': cmd_audit, 'heldout': cmd_heldout, 'real': cmd_real, 'sample': cmd_sample, 'lies': cmd_lies}[a.cmd](a)


if __name__ == '__main__':
    main()

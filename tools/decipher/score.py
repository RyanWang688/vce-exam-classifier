"""Score FONTKEY simulation rows under a decision rule. Prints aggregate numbers only (no exam text).

  python tools/decipher/score.py SIM.json [--rule B|A|C] [--tau 10] [--delta 0.03] [--dmax 0.6] [--gap 0.08]
  python tools/decipher/score.py SIM.json --grid      # tune-fold grid search for the frozen rule

Rules (one per competing hypothesis):
  A  context + width only: accept when the key margin >= tau (pixels ignored even if they were computed);
  B  FONTKEY: margin >= tau AND the glyph's own pixels confirm the character (a blank box for a space; otherwise the
     decoded character has a trusted reference in the same document within delta of the best reference and <= dmax);
  K  B, plus 'tier K': the decoded character has no reference glyph in the document and no other reference is
     within gap of it (pixels do not contradict, but do not confirm either). Reported apart from the primary rule B;
  B1 v1.1, fixed after the real broken-font review (checkpoint 7): rule B, but glyphs of symbol/math fonts always
     abstain. Thin-stroke operators (= - + arrows) and bracket extension pieces were mis-verified there;
  C  pixels only (nearest trusted reference, the shape-matching route of round 50-B): accept the best reference when
     it is <= dmax and at least gap closer than the second one.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import defaultdict


SYMBOL_FONT = re.compile(r'symbol|euclid|mt-extra|wingding|dingbat|math|mtsy|mtex|cmsy|cmex|msbm|msam', re.I)


def decide(r, rule, tau, delta, dmax, gap):
    sh = r.get('shape') or {}
    if rule == 'B1':  # v1.1 (post hoc, after the real-font review): B restricted to text fonts; symbol fonts abstain
        return None if SYMBOL_FONT.search(r['font']) else decide(r, 'B', tau, delta, dmax, gap)
    if rule == 'A':
        return r['pred'] if r['margin'] >= tau else None
    if rule == 'C':
        if '__blank__' in sh:
            return ' '
        items = sorted(sh.items(), key=lambda kv: kv[1][0])
        if not items or items[0][1][0] > dmax:
            return None
        if len(items) > 1 and items[1][1][0] - items[0][1][0] < gap:
            return None
        return items[0][0]
    if rule == 'K':  # tier V or tier K: pixels confirm, or no reference exists for the character and none contradicts it
        if r['margin'] < tau:
            return None
        if '__blank__' in sh:
            return r['pred'] if r['pred'] == ' ' else None
        if not sh:
            return None
        best = min(d for d, _ in sh.values())
        if r['pred'] in sh:
            return r['pred'] if sh[r['pred']][0] <= best + delta and sh[r['pred']][0] <= dmax else None
        return r['pred'] if best > gap else None
    # B
    if r['margin'] < tau:
        return None
    if '__blank__' in sh:
        return r['pred'] if r['pred'] == ' ' else None
    if not sh or r['pred'] not in sh:
        return None
    best = min(d for d, _ in sh.values())
    d = sh[r['pred']][0]
    return r['pred'] if d <= best + delta and d <= dmax else None


def wilson(k, n, z=1.96):
    if not n:
        return (0.0, 0.0)
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, c - h), min(1.0, c + h))


def evaluate(rows, rule, tau, delta, dmax, gap):
    rows = [r for r in rows if r['truth'] is not None]
    m = defaultdict(int)
    fonts = defaultdict(lambda: [0, 0])
    for r in rows:
        out = decide(r, rule, tau, delta, dmax, gap)
        n = r['count']
        m['types'] += 1
        m['occ'] += n
        if out is None:
            m['abstain_occ'] += n
            m['abstain_types'] += 1
        elif out == r['truth']:
            m['right_occ'] += n
            m['right_types'] += 1
        else:
            m['wrong_occ'] += n
            m['wrong_types'] += 1
        fk = (r['rel'], r['font'])
        fonts[fk][0] += n
        fonts[fk][1] += n if out == r['truth'] else 0
    acc = m['right_occ'] + m['wrong_occ']
    m['fonts'] = len(fonts)
    m['coverage'] = acc / max(1, m['occ'])
    m['recall'] = m['right_occ'] / max(1, m['occ'])
    m['wrong_among_accepted'] = m['wrong_occ'] / max(1, acc)
    m['wrong_types_ci'] = wilson(m['wrong_types'], m['right_types'] + m['wrong_types'])
    m['fonts_fully_recovered'] = sum(1 for a, b in fonts.values() if a == b)
    return dict(m)


def strata(rows, rule, args):
    by = defaultdict(list)
    sizes = defaultdict(int)
    for r in rows:
        sizes[(r['rel'], r['font'])] += r['count']
    for r in rows:
        n = sizes[(r['rel'], r['font'])]
        b = '<100' if n < 100 else '100-999' if n < 1000 else '>=1000'
        by[b].append(r)
    return {b: evaluate(v, rule, *args) for b, v in sorted(by.items())}


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('sim')
    ap.add_argument('--rule', default='B')
    ap.add_argument('--tau', type=float, default=10.0)
    ap.add_argument('--delta', type=float, default=0.03)
    ap.add_argument('--dmax', type=float, default=0.6)
    ap.add_argument('--gap', type=float, default=0.08)
    ap.add_argument('--grid', action='store_true')
    ap.add_argument('--bound', type=float, default=0.001, help='grid: max wrong-among-accepted (occurrences)')
    ap.add_argument('--strata', action='store_true')
    a = ap.parse_args()
    rows = json.load(open(a.sim, encoding='utf8'))['rows']
    if a.grid:
        # objective: highest recall with wrong_among_accepted <= --bound (occurrence level), per rule
        for rule in 'ABCK':
            best = None
            for tau in (0, 5, 10, 20, 40, 80, 160, 300, 500, 800, 1200, 2000, 3000, 5000):
                for delta in (0.0, 0.02, 0.05, 0.1, 0.2):
                    for dmax in (0.4, 0.6, 0.8, 1.0, 1.2, 1.5, 9.0):
                        for gap in (0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5):
                            if rule == 'A' and (delta, dmax, gap) != (0.0, 0.4, 0.0):
                                continue
                            if rule == 'B' and gap:
                                continue
                            if rule == 'K' and gap < 0.05:
                                continue
                            if rule == 'C' and (tau or delta):
                                continue
                            m = evaluate(rows, rule, tau, delta, dmax, gap)
                            if m['wrong_among_accepted'] <= a.bound and (best is None or m['recall'] > best[0]['recall']):
                                best = (m, dict(tau=tau, delta=delta, dmax=dmax, gap=gap))
            print(rule, json.dumps(best[1] if best else None), json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in (best[0] if best else {}).items()}))
    else:
        args = (a.tau, a.delta, a.dmax, a.gap)
        print(json.dumps(evaluate(rows, a.rule, *args)))
        if a.strata:
            for b, m in strata(rows, a.rule, args).items():
                print(b, json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()}))

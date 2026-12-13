r"""APEX A1: classify every question whose text changed between a reference and a candidate bank run.

F  whitespace-only change, and every inserted space splits a function name (sin, tan, ...)
   that had glued two words together;
C  the question's full text is unchanged but text moved between adjacent parts;
FC both; N (A2) only "Question N (continued)" heading lines were removed, alone or with F/C (N+F, N+C, N+FC);
A3 (formula structure), only when no letter or digit is gained or lost (TeX command names ignored):
K  a piecewise brace newly forms \begin{cases}; R  a fraction newly sits inside a radical (\sqrt{\frac);
S  only math delimiters and spaces changed (a math run split at a sentence boundary);
OTHER anything else (must be reviewed against the page).

Only aggregate counts and question keys are written; no exam text leaves the run directories.
Usage: python -I -X utf8 tools/corpus/a1_compare.py --ref DIR --cand DIR [--split JSON --set dev] [--sets a.json,b.json] --out OUT.json
"""
import argparse
import collections
import glob
import json
import os
import re

NAMES = ['arcsin', 'arccos', 'arctan', 'cosec', 'sinh', 'cosh', 'tanh', 'sin', 'cos', 'tan', 'sec', 'cot', 'log', 'cis']


def pieces(q):
    return [('', q.get('text') or '')] + [(p.get('label') or '', p.get('text') or '') for p in q.get('sub_parts') or []]


def squash(s):
    return re.sub(r'\s+', ' ', s).strip()


def inserted_spaces(old, new):
    """Positions in `old` where `new` inserts a space; None if the change is not whitespace insertion only."""
    o, n = squash(old), squash(new)
    if o.replace(' ', '') != n.replace(' ', ''):
        return None
    pos, i, j = [], 0, 0
    while i < len(o) or j < len(n):
        if i < len(o) and j < len(n) and o[i] == n[j]:
            i += 1; j += 1
        elif j < len(n) and n[j] == ' ':
            pos.append(i); j += 1
        else:
            return None  # a space was removed or moved
    return pos


def splits_name(old, p):
    return any(old[p - k:p - k + len(f)] == f for f in NAMES for k in range(1, len(f)))


CONTINUED = re.compile(r"^\s*Question\s*\d+\s*\(?\s*(?:continued|cont['’]?d)\s*\)?\.?\s*$", re.I)


def drop_continued(q):
    def keep(t):
        return '\n'.join(l for l in (t or '').split('\n') if not CONTINUED.match(l))
    return {**q, 'text': keep(q.get('text')), 'sub_parts': [{**p, 'text': keep(p.get('text'))} for p in q.get('sub_parts') or []]}


def alnum(q):
    t = ' '.join(x for _, x in pieces(q))
    t = re.sub(r'\\(?:begin|end)\{[A-Za-z*]+\}', '', t)
    return sorted(re.sub(r'[^0-9A-Za-z]', '', re.sub(r'\\[A-Za-z]+', '', t)))


def structural(a, b):
    """A3 classes; None when the change gains or loses a letter/digit or matches no class."""
    if alnum(a) != alnum(b):
        return None
    ta = ' '.join(x for _, x in pieces(a)); tb = ' '.join(x for _, x in pieces(b))
    if tb.count('begin{cases}') > ta.count('begin{cases}'):
        return 'K'
    if tb.count('\\sqrt{\\frac') > ta.count('\\sqrt{\\frac'):
        return 'R'
    plain = lambda t: re.sub(r'\\[()]|\s+', '', t)
    if plain(ta) == plain(tb):
        return 'S'
    return None


def classify(a, b):
    c = classify_a2(a, b)
    return (structural(a, b) or c) if c == 'OTHER' else c


def classify_a2(a, b):
    stripped = drop_continued(a)
    if pieces(stripped) != pieces(a):
        c = classify_core(stripped, b)
        return 'N' if c == 'SAME' else 'OTHER' if c == 'OTHER' else 'N+' + c
    return classify_core(a, b)


def classify_core(a, b):
    pa, pb = pieces(a), pieces(b)
    full_a = squash(' '.join(t for _, t in pa))
    full_b = squash(' '.join(t for _, t in pb))
    if [l for l, _ in pa] != [l for l, _ in pb]:
        return 'OTHER'
    moved = full_a.replace(' ', '') == full_b.replace(' ', '') and any(
        squash(x).replace(' ', '') != squash(y).replace(' ', '') for (_, x), (_, y) in zip(pa, pb))
    ins = inserted_spaces(full_a, full_b)
    fixed_words = ins is not None and len(ins) > 0 and all(splits_name(full_a, p) for p in ins)
    if ins is not None and not ins and not moved:
        return 'SAME' if all(squash(x) == squash(y) for (_, x), (_, y) in zip(pa, pb)) else 'OTHER'
    if moved and (ins == [] or fixed_words):
        return 'FC' if fixed_words else 'C'
    if fixed_words and not moved:
        return 'F'
    return 'OTHER'


def keyed(questions):
    seen = collections.Counter()
    out = {}
    for q in questions:
        k = (q.get('section') or '-', str(q.get('question_number')))
        seen[k] += 1
        out[(*k, seen[k])] = q
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ref', required=True)
    ap.add_argument('--cand', required=True)
    ap.add_argument('--split')
    ap.add_argument('--set', default='dev')
    ap.add_argument('--sets', default='', help='comma list of JSON files with frozen question sets (sha12 + question)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    allowed = None
    if a.split:
        allowed = {p['sha'][:12] for p in json.load(open(a.split, encoding='utf8'))['papers'] if p['set'] == a.set}
    counts = collections.Counter()
    changed = []
    papers = 0
    for f in sorted(glob.glob(os.path.join(a.cand, '*.bank.json'))):
        k = os.path.basename(f)[:12]
        if allowed is not None and k not in allowed:
            continue
        rf = os.path.join(a.ref, os.path.basename(f))
        if not os.path.exists(rf):
            counts['paper_without_reference'] += 1
            continue
        papers += 1
        ref = keyed(json.load(open(rf, encoding='utf8'))['questions'])
        cand = keyed(json.load(open(f, encoding='utf8'))['questions'])
        if set(ref) != set(cand):
            counts['paper_question_set_changed'] += 1
            changed.append({'paper': k, 'class': 'QUESTION_SET'})
        for key in sorted(set(ref) & set(cand)):
            counts['questions'] += 1
            c = classify(ref[key], cand[key])
            counts[c] += 1
            if c != 'SAME':
                changed.append({'paper': k, 'section': key[0], 'question': key[1], 'occurrence': key[2], 'class': c})
    frozen = {}
    rel_sha = {}
    if a.split:
        rel_sha = {p['rel']: p['sha'][:12] for p in json.load(open(a.split, encoding='utf8'))['papers']}
    for path in filter(None, a.sets.split(',')):
        data = json.load(open(path, encoding='utf8'))
        items = data['results'] if isinstance(data, dict) else data
        keys = {(rel_sha.get(it['rel']), str(it.get('section', it.get('sec', '')) or '-'),
                 str(it.get('number', it.get('question', it.get('n'))))) for it in items}
        # Section labels are written differently across ledgers ('A' vs 'Section A'): match on paper + number only.
        # This over-counts (any same-numbered question in the paper), so zero hits is a conservative result.
        loose = {(k[0], k[2]) for k in keys}
        hits = [c for c in changed if (c['paper'], c.get('question')) in loose]
        in_run = sum(1 for k in keys if k[0] and os.path.exists(os.path.join(a.cand, k[0] + '.bank.json')))
        frozen[os.path.basename(path)] = {'items': len(items), 'items_in_run': in_run, 'changed': hits}
    json.dump({'papers': papers, 'counts': counts, 'changed': changed, 'frozen_sets': frozen},
              open(a.out, 'w', encoding='utf8'), indent=1)
    print(json.dumps({'papers': papers, 'counts': counts, 'frozen': {k: len(v['changed']) for k, v in frozen.items()}}))


if __name__ == '__main__':
    main()

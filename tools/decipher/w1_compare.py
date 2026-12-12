"""W1 end-to-end comparison: control (witness off) vs candidate (witness on) vs base106, question by question.

  python tools/decipher/w1_compare.py --split SPLIT_W1 --base D:/workshop/vce-bank/base106 \
      --control D:/workshop/vce-bank/w1-control --candidate D:/workshop/vce-bank/w1-candidate \
      --sets LEDGER196.json,P6_RESULTS.json --out OUT.json

Questions are paired by (section, number, occurrence). Text = stem + every sub-part. OUT holds exam text, so it must
be written outside the repository. Prints only counts.
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


def qtext(q):
    parts = [q.get('text') or '']
    def walk(subs):
        for s in subs or []:
            parts.append('[%s] %s' % (s.get('label') or s.get('part') or '', s.get('text') or ''))
            walk(s.get('sub_parts'))
    walk(q.get('sub_parts'))
    return '\n'.join(parts)


def load(d, sha):
    f = os.path.join(d, sha[:12] + '.bank.json')
    if not os.path.exists(f):
        return None
    return json.load(open(f, encoding='utf8'))


def keyed(bank):
    out, seen = {}, Counter()
    for q in bank['questions']:
        k = ((q.get('section') or ''), str(q.get('question_number')))
        out[(k[0], k[1], seen[k])] = q
        seen[k] += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    for a in ('split', 'base', 'control', 'candidate', 'out'):
        ap.add_argument('--' + a, required=True)
    ap.add_argument('--sets', default='')
    a = ap.parse_args()
    if os.path.abspath(a.out).lower().startswith(REPO.lower()):
        sys.exit('--out must be outside the repository (exam text)')
    papers = json.load(open(a.split, encoding='utf8'))['papers']
    marks = defaultdict(list)  # (rel, section, number) -> [set:item id]
    for path in filter(None, a.sets.split(',')):
        name = os.path.basename(path)
        rows = json.load(open(path, encoding='utf8'))
        rows = rows['results'] if isinstance(rows, dict) else rows
        for r in rows:
            sec = r.get('section', r.get('sec', '')) or ''
            num = str(r.get('number', r.get('question', r.get('n'))))
            marks[(r['rel'], sec, num)].append('%s:%s' % (name, r.get('id', r.get('k'))))
    summary = Counter()
    changed, structural, nondet = [], [], []
    for p in papers:
        b, c, w = (load(d, p['sha']) for d in (a.base, a.control, a.candidate))
        if not (b and c and w):
            summary['missing_output'] += 1
            continue
        kb, kc, kw = keyed(b), keyed(c), keyed(w)
        summary['papers'] += 1
        summary['questions_control'] += len(kc)
        if set(kb) != set(kc) or any(qtext(kb[k]) != qtext(kc[k]) for k in kc if k in kb):
            nondet.append(p['rel'])
        if set(kc) != set(kw):
            structural.append({'rel': p['rel'], 'control': sorted(map(list, kc)), 'candidate': sorted(map(list, kw))})
        for k in sorted(set(kc) & set(kw)):
            tc, tw = qtext(kc[k]), qtext(kw[k])
            if tc == tw:
                continue
            changed.append({'rel': p['rel'], 'section': k[0], 'number': k[1], 'occ': k[2],
                            'page': kw[k].get('page'), 'fffd_control': tc.count('\ufffd'), 'fffd_candidate': tw.count('\ufffd'),
                            'sets': marks.get((p['rel'], k[0], k[1]), []), 'control': tc, 'candidate': tw})
    summary['changed_questions'] = len(changed)
    summary['changed_papers'] = len({x['rel'] for x in changed})
    summary['structural_papers'] = len(structural)
    summary['nondeterministic_papers_vs_base106'] = len(nondet)
    summary['changed_in_frozen_sets'] = sum(1 for x in changed if x['sets'])
    summary['fffd_removed'] = sum(x['fffd_control'] - x['fffd_candidate'] for x in changed)
    json.dump({'summary': summary, 'nondeterministic': nondet, 'structural': structural, 'changed': changed},
              open(a.out, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print(json.dumps(summary))


if __name__ == '__main__':
    main()

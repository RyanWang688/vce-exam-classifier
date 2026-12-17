"""Convert a TITAN / ABSOLUTE question bank directory into the OMNIVISION run format used by score_t1.py.
Each question becomes 'Question N' followed by its full recovered text (stem, parts, options), in bank order, so the
same header-and-section rule is applied to every system. A document with no bank file is recorded as a failure."""
import os, sys, json, argparse
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'absolute'))
import score_ab1 as S  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--bank', required=True); ap.add_argument('--split', required=True); ap.add_argument('--out', required=True)
ap.add_argument('--name', required=True)
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)
n = ok = 0
for p in json.load(open(a.split, encoding='utf8'))['papers']:
    qs = S.load(a.bank, p['sha'])
    rec = {'sha': p['sha'], 'cand': a.name, 'ok': qs is not None, 'error': None if qs is not None else 'no bank output', 'sec': None}
    rec['text'] = '\n\n'.join('Question %s\n%s' % (q.get('question_number'), S.full_v2(q)) for q in (qs or []))
    json.dump(rec, open(os.path.join(a.out, p['sha'][:12] + '.json'), 'w', encoding='utf8'), ensure_ascii=False)
    n += 1; ok += rec['ok']
print(a.name, 'docs', n, 'with output', ok)

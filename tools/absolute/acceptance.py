"""ABSOLUTE: score F's auto-acceptance against AB1 truth: coverage, accepted precision, error recall."""
import argparse, json, glob, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import score_ab1 as S  # noqa: E402


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--bench', required=True); ap.add_argument('--docs', default='manifest.json')
    ap.add_argument('--f', required=True); ap.add_argument('--seeds'); ap.add_argument('--label', default='F')
    ap.add_argument('--scorer', default='v2', choices=['v2', 'v3'])
    a = ap.parse_args(); S.SCORER = a.scorer
    docs = json.load(open(os.path.join(a.bench, a.docs), encoding='utf-8'))['docs']
    if a.seeds: docs = [d for d in docs if str(d['seed']) in a.seeds.split(',')]
    n = acc = acc_ok = q_bad = bad = ok = 0
    for d in docs:
        qs = S.load(a.f, d['sha']) or []; by = {str(q['question_number']): q for q in qs}
        truth = S.true_ink_boxes(a.bench, d, None)
        for c in d['checks']:
            q = by.get(c['number']); r = S.check(q, c, truth if c.get('figure') else [])
            good = all(r.values()); n += 1; ok += good; bad += not good
            if q and q.get('status') == 'accepted': acc += 1; acc_ok += good
            elif not good: q_bad += 1
    print(f"{a.label}: questions {n}; candidate whole-correct {ok}/{n}; auto-accepted {acc}/{n} ({acc/n:.1%}); "
          f"accepted precision {acc_ok}/{acc} ({(acc_ok/acc if acc else 0):.1%}); wrong candidates caught by quarantine {q_bad}/{bad}")


if __name__ == '__main__':
    main()

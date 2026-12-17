"""OMNIVISION verdict on a T2 scoring run (charter sections 5, 15.5).

Reads the JSON written by t2dev_score.py (--out) and the systems' output dirs, and reports per system:
  whole-question accuracy   agree / ALL adjudicated questions (uncertain references and failures stay in, counted wrong)
  auto-accept rate          accepted / ALL adjudicated questions          (systems with a bank only)
  auto-accept precision     accepted and agree / accepted; every silent error listed
  completeness              per scan: question numbers of every section run from 1 without gaps; failed outputs count
                            as incomplete
and the paired exact sign test for criterion (c): effective auto-accept (accepted and agree) of OMNIVISION vs the
reference system on the same questions, one-sided.

  python -X utf8 omni_verdict.py --score <scored.json> --split <split.json> --sys name=outdir ... --omni omni --vs F
"""
import argparse, collections, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rv1_truth import question_texts  # noqa: E402
from score_t1 import unwrap  # noqa: E402


def sign_test(b, c):
    """one-sided exact binomial: P(X >= b) for X ~ Bin(b + c, 1/2)"""
    n = b + c
    if n == 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(b, n + 1)) / 2 ** n


def doc_complete(outdir, sha12):
    f = os.path.join(outdir, sha12 + '.json')
    if not os.path.exists(f):
        return False, 'missing'
    o = json.load(open(f, encoding='utf8'))
    if not o.get('ok'):
        return False, 'failed'
    keys = list(question_texts([unwrap(o.get('text', ''))]))
    if not keys:
        return False, 'no questions'
    secs = collections.defaultdict(set)
    for k in keys:
        s, n = map(int, k.split(':'))
        secs[s].add(n)
    gaps = sum(len(set(range(1, max(ns) + 1)) - ns) for ns in secs.values())
    return gaps == 0, '%d sections, %d questions, %d gaps' % (len(secs), len(keys), gaps)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--score', required=True)
    ap.add_argument('--split', required=True)
    ap.add_argument('--sys', action='append', required=True, help='name=outdir (same names as in the scoring run)')
    ap.add_argument('--omni', default='omni')
    ap.add_argument('--vs', default='F')
    ap.add_argument('--out')
    a = ap.parse_args()
    res = json.load(open(a.score, encoding='utf8'))['results']
    shas = [p['sha'][:12] for p in json.load(open(a.split, encoding='utf8'))['papers']]
    report = {}
    for spec in a.sys:
        name, od = spec.split('=', 1)
        rows = res[name]
        n = len(rows)
        agree = sum(1 for r in rows if r.get('agree'))
        rep = {'questions': n, 'agree': agree, 'accuracy': round(agree / n, 4) if n else None}
        if any('status' in r for r in rows):
            acc = [r for r in rows if r.get('status') and r['status'] != 'quarantine']
            rep.update(accepted=len(acc), accept_rate=round(len(acc) / n, 4) if n else None,
                       accepted_agree=sum(1 for r in acc if r.get('agree')),
                       accept_precision=round(sum(1 for r in acc if r.get('agree')) / len(acc), 4) if acc else None,
                       silent_errors=[{'sha12': r['sha12'], 'key': r['key'], 'uR': r.get('uR'), 'uP': r.get('uP'),
                                       'tR': r.get('tR'), 'tP': r.get('tP')} for r in acc if not r.get('agree')])
        comp = {s: doc_complete(od, s) for s in shas}
        rep['complete_scans'] = sum(1 for v in comp.values() if v[0])
        rep['scans'] = len(shas)
        rep['completeness'] = {s: v[1] for s, v in comp.items()}
        report[name] = rep
        line = f"{name:9s} accuracy {agree}/{n}"
        if 'accepted' in rep:
            line += (f" | auto-accept {rep['accepted']}/{n} | precision {rep['accepted_agree']}/{rep['accepted']}"
                     f" | silent errors {len(rep['silent_errors'])}")
        line += f" | complete scans {rep['complete_scans']}/{len(shas)}"
        print(line)
    if a.omni in res and a.vs in res:
        eff = lambda r: bool(r.get('status') and r['status'] != 'quarantine' and r.get('agree'))
        pa = {(r['sha12'], r['key']): eff(r) for r in res[a.omni]}
        pb = {(r['sha12'], r['key']): eff(r) for r in res[a.vs]}
        b = sum(1 for k in pa if pa[k] and not pb.get(k))
        c = sum(1 for k in pa if pb.get(k) and not pa[k])
        p = sign_test(b, c)
        report['sign_test'] = {'omni_only': b, 'vs_only': c, 'p_one_sided': p, 'vs': a.vs}
        print(f"sign test (c): {a.omni} effective-accept only {b}, {a.vs} only {c}, one-sided p = {p:.3g}")
    if a.out:
        json.dump(report, open(a.out, 'w', encoding='utf8'), indent=1, ensure_ascii=False)


if __name__ == '__main__':
    main()

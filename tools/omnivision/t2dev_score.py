"""Charter 14.3: score every system against the frozen T2-dev references (Claude adjudication, not a human gold standard).

Whole-question agreement = alnum char multiset R,P >= 0.95 AND alnum trigram R,P >= 0.90, after the shared normalisation.
Missing output or missing question = disagreement; every adjudicated question stays in the denominator.
"""
import argparse, collections, glob, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_t1 import norm_text, unwrap, grams  # noqa: E402
from rv1_truth import question_texts, alnum  # noqa: E402

U, TRI = 0.95, 0.90


def rp(T, O):
    i = sum((T & O).values())
    return i / max(1, sum(T.values())), i / max(1, sum(O.values()))


def bank_keys(bank):
    """bank questions in order -> {key: question}, same section rule as the truth"""
    out, sec, seen = {}, 0, set()
    for q in bank.get('questions', []):
        try:
            n = int(q.get('question_number'))
        except (TypeError, ValueError):
            continue
        if n == 1 and 1 in seen:
            sec += 1; seen = set()
        seen.add(n)
        out.setdefault('%d:%d' % (sec, n), q)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--refs', required=True)
    ap.add_argument('--run', action='append', required=True, help='name=outdir[,bankdir]')
    ap.add_argument('--out')
    a = ap.parse_args()
    refs = []
    for f in sorted(glob.glob(os.path.join(a.refs, 'ref-*.json'))):
        d = json.load(open(f, encoding='utf8'))
        for q in d['questions']:
            refs.append(dict(q, sha12=d['sha12'], page=d['page']))
    res = {}
    for spec in a.run:
        name, dirs = spec.split('=', 1)
        od, bd = (dirs.split(',') + [None])[:2]
        rows = []
        cache = {}
        for r in refs:
            s = r['sha12']
            if s not in cache:
                f = os.path.join(od, s + '.json')
                o = json.load(open(f, encoding='utf8')) if os.path.exists(f) else None
                oq = question_texts([unwrap(o['text'])]) if o and o.get('ok') else {}
                bk = {}
                if bd:
                    bf = os.path.join(bd, s + '.bank.json')
                    bk = bank_keys(json.load(open(bf, encoding='utf8'))) if os.path.exists(bf) else {}
                cache[s] = (oq, bk)
            oq, bk = cache[s]
            ref = alnum(norm_text(r['text']))
            row = {'sha12': s, 'key': r['key'], 'uncertain': r['uncertain'], 'figure': bool(r['figure']), 'located': r['key'] in oq}
            if r['key'] in oq:
                ou, op = rp(collections.Counter(ref), collections.Counter(oq[r['key']]))
                tu, tp = rp(grams(ref), grams(oq[r['key']]))
                row.update(uR=round(ou, 3), uP=round(op, 3), tR=round(tu, 3), tP=round(tp, 3),
                           agree=(not r['uncertain']) and ou >= U and op >= U and tu >= TRI and tp >= TRI)
            else:
                row.update(agree=False)
            if bd:
                q = bk.get(r['key'])
                row['bank_found'] = q is not None
                row['status'] = q and q.get('status')
                if r['marks'] is not None and q is not None:
                    row['marks_ok'] = str(q.get('marks')) == str(r['marks'])
            rows.append(row)
        res[name] = rows
        n = len(rows); cert = [x for x in rows if not x['uncertain']]
        line = (f"{name:9s} questions {n} | located {sum(x['located'] for x in rows)}/{n} | whole-question agree "
                f"{sum(x['agree'] for x in cert)}/{len(cert)} (with figure {sum(x['agree'] for x in cert if x['figure'])}/{sum(1 for x in cert if x['figure'])})")
        if bd:
            mk = [x for x in rows if 'marks_ok' in x]
            acc = [x for x in rows if x.get('status') and x['status'] != 'quarantine']
            line += f" | marks ok {sum(x['marks_ok'] for x in mk)}/{len(mk)} | auto-accepted {len(acc)}, of which disagree {sum(not x['agree'] for x in acc)}"
        print(line)
    if a.out:
        json.dump({'refs': len(refs), 'results': res}, open(a.out, 'w', encoding='utf8'), indent=0)


if __name__ == '__main__':
    main()

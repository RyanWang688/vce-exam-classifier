"""OMNIVISION tier-1 scorer (charter section 3.1): objective, same normalisation for every system.

Content: the document's text layer (or Word XML) against the system's whole output, as multisets of alphanumeric
trigrams after one shared normalisation (HTML/markdown/LaTeX markup removed; textual operators such as \\log keep their
name). Recall = truth trigrams recovered, precision = output trigrams that exist in the truth (extra or invented text
lowers it).
Structure: 'Question N' headers parsed from the output with the same section rule as the truth; recall of the truth's
question ids, plus ids the truth does not have (invented or misnumbered).
A failed or missing output scores 0 and stays in the denominator. Scans have no tier-1 truth and are reported apart.
"""
import re, json, os, sys, html, argparse, collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rv1_truth import truth as parse_truth, question_texts  # noqa: E402

KEEP = {'log', 'ln', 'sin', 'cos', 'tan', 'sec', 'csc', 'cot', 'exp', 'lim', 'max', 'min', 'det', 'arcsin', 'arccos',
        'arctan', 'sinh', 'cosh', 'tanh', 'pi', 'theta', 'alpha', 'beta', 'gamma', 'delta', 'lambda', 'mu', 'sigma',
        'infty', 'mod', 'var', 'sd', 'pr', 'e'}
DATA = re.compile(r'!\[[^\]]*\]\([^)]*\)|data:[a-z]+/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+|<img[^>]*>', re.I)


def norm_text(t):
    t = DATA.sub(' ', t or '')
    t = html.unescape(re.sub(r'<[^>]+>', ' ', t))
    t = re.sub(r'\\(?:text|mathrm|mathbf|mathit|boldsymbol|operatorname|textbf|mathbb|mathcal|bf|rm)\b', ' ', t)
    t = re.sub(r'\\([a-zA-Z]+)', lambda m: ' %s ' % m.group(1) if m.group(1).lower() in KEEP else ' ', t)
    return t


def alnum(t):
    return re.sub(r'[^0-9a-z]', '', norm_text(t).lower())


def grams(s, n=3):
    return collections.Counter(s[i:i + n] for i in range(len(s) - n + 1))


# possessive quantifiers: same matches as the backtracking form, without its polynomial blow-up on long blank runs
HEADWRAP = re.compile(r'^[\s#*>$]*+(?:\\\(|\\\[)?+\s*+(?:\\(?:mathbf|textbf|text|mathrm|bf)\s*+\{)?+\s*+(Question\s+\d{1,2}[^}\n]*)\}?', re.I)
HEADWRAP_V1 = re.compile(r'^[\s#*>$]*(?:\\\(|\\\[)?\s*(?:\\(?:mathbf|textbf|text|mathrm|bf)\s*\{)?\s*(Question\s+\d{1,2}[^}\n]*)\}?', re.I)


def unwrap(text):
    lines = []
    for l in DATA.sub(' ', text or '').splitlines():
        m = HEADWRAP.match(l)
        lines.append(m.group(1).replace('**', '') if m else norm_text(l))
    return '\n'.join(lines)


def structure(text):
    return parse_truth([unwrap(text)])


GOOD = 0.9
MINLEN = 20  # questions whose text-layer body is shorter have no tier-1 content truth (body is an image or object)


def score(truth, out):
    tq = truth['question_alnum']
    nc = sum(1 for v in tq.values() if len(v) >= MINLEN)
    base = {'q_truth': len(tq), 'q_content': nc, 'q_found': 0, 'q_extra': 0, 'q_good': 0, 'q_recall_sum': 0.0, 'sec': out and out.get('sec')}
    if not out or not out.get('ok'):
        return dict(base, ok=False)
    oq = question_texts([unwrap(out['text'])])
    good = found = 0; rs = 0.0
    for k, tv in tq.items():
        if k not in oq:
            continue
        found += 1
        if len(tv) < MINLEN:
            continue
        T, O = grams(tv), grams(oq[k])
        inter = sum((T & O).values())
        r, p = inter / max(1, sum(T.values())), inter / max(1, sum(O.values()))
        rs += r
        good += (r >= GOOD and p >= GOOD)
    return dict(base, ok=True, q_found=found, q_extra=len(set(oq) - set(tq)), q_good=good, q_recall_sum=rs)


GOOD2 = 0.95  # charter A1 8.3


def score_v2(truth, elig, out):
    """A1: order-free alnum character multiset, only on questions with eligible content truth (>= MINLEN chars)."""
    tq = truth['question_alnum']
    tt = lambda k: (elig[k].get('alnum_ms') if 'alnum_ms' in elig[k] else tq.get(k, ''))  # A2 geometric multiset, else v1 text
    E = {k for k, v in (elig or {}).items() if v['eligible'] and len(tt(k)) >= MINLEN}
    fig = {k for k in E if elig[k].get('figure')}
    base = {'v2_eligible': len(E), 'v2_eligible_fig': len(fig), 'v2_good': 0, 'v2_good_fig': 0, 'v2_missing': 0,
            'v2_all_content': sum(1 for v in tq.values() if len(v) >= MINLEN),
            'v2_all_fig': sum(1 for k, v in (elig or {}).items() if v.get('figure') and len(tq.get(k, '')) >= MINLEN), 'v2_rows': []}
    if not out or not out.get('ok'):
        return dict(base, v2_missing=len(E))
    oq = question_texts([unwrap(out['text'])])
    for k in sorted(E):
        if k not in oq:
            base['v2_missing'] += 1; base['v2_rows'].append((k, 0.0, 0.0)); continue
        T, O = collections.Counter(tt(k)), collections.Counter(oq[k])
        i = sum((T & O).values())
        r, p = i / max(1, sum(T.values())), i / max(1, sum(O.values()))
        ok = r >= GOOD2 and p >= GOOD2
        base['v2_good'] += ok; base['v2_good_fig'] += ok and k in fig
        base['v2_rows'].append((k, round(r, 3), round(p, 3)))
    return base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--truth', required=True)
    ap.add_argument('--split', required=True)
    ap.add_argument('--run', action='append', required=True, help='name=dir')
    ap.add_argument('--out')
    ap.add_argument('--elig', help='truth_v2 eligibility json (charter A1)')
    a = ap.parse_args()
    tr = json.load(open(a.truth, encoding='utf8'))
    papers = json.load(open(a.split, encoding='utf8'))['papers']
    EL = json.load(open(a.elig, encoding='utf8'))['docs'] if a.elig else {}
    res = {}
    for spec in a.run:
        name, d = spec.split('=', 1)
        rows = []
        for p in papers:
            t = tr.get(p['sha'])
            f = os.path.join(d, p['sha'][:12] + '.json')
            out = json.load(open(f, encoding='utf8')) if os.path.exists(f) else None
            if t is None:
                rows.append({'sha': p['sha'][:12], 'kind': 'scan', 'ok': bool(out and out.get('ok')), 'sec': out and out.get('sec'),
                             'q_found_chain': structure(out['text'])['n_questions'] if out and out.get('ok') else 0})
                continue
            r = score(t, out); r.update(sha=p['sha'][:12], kind=t['kind'])
            if a.elig:
                r.update(score_v2(t, (EL.get(p['sha']) or {}).get('questions'), out))
            rows.append(r)
        res[name] = rows
        for kind in ('native', 'docx', 'scan'):
            R = [r for r in rows if r['kind'] == kind]
            if not R:
                continue
            if kind == 'scan':
                print(f"{name:10s} {kind:6s} docs {len(R):3d} ok {sum(r['ok'] for r in R):3d} | no tier-1 truth | headers found {sum(r['q_found_chain'] or 0 for r in R)}")
                continue
            qt = sum(r['q_truth'] for r in R); qc = sum(r['q_content'] for r in R); qf = sum(r['q_found'] for r in R); qg = sum(r['q_good'] for r in R)
            sec = sum(r.get('sec') or 0 for r in R)
            print(f"{name:10s} {kind:6s} docs {len(R):3d} ok {sum(r['ok'] for r in R):3d} | questions located {qf}/{qt}"
                  f" | text agrees (trigram R,P >= {GOOD}) {qg}/{qc} | mean recall {sum(r['q_recall_sum'] for r in R)/max(1,qc):.3f}"
                  f" | extra ids {sum(r['q_extra'] for r in R)} | {sec:.0f} s")
            if a.elig:
                e = sum(r['v2_eligible'] for r in R); g = sum(r['v2_good'] for r in R); ac = sum(r['v2_all_content'] for r in R)
                ef = sum(r['v2_eligible_fig'] for r in R); gf = sum(r['v2_good_fig'] for r in R); af = sum(r['v2_all_fig'] for r in R)
                print(f"{'':10s} {'':6s} A1 v2: content agrees (char multiset R,P >= {GOOD2}) {g}/{e} eligible"
                      f" | coverage {e}/{ac} | with figure {gf}/{ef} (coverage {ef}/{af}) | without {g-gf}/{e-ef} | eligible missing {sum(r['v2_missing'] for r in R)}")
    if a.out:
        json.dump(res, open(a.out, 'w', encoding='utf8'), indent=0)


if __name__ == '__main__':
    main()

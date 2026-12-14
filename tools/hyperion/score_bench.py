r"""Score engine runs on HYPERION HB1 (see make_bench.py). v1 fixed before any engine version was run on the bench;
v2 (2026-12-14) fixes three scorer misjudgments found by reading raw output, applied to every version alike
(see docs/eval/OPERATION_TITAN_HYPERION_REPORT.md).

Per question:
  structure  every has / has_any / lacks / rows / words / part / lacks_part check passes
  alnum      the letters and digits of the question (stem + parts, TeX command names ignored) equal the reference
             multiset: nothing silently lost, nothing invented
  whole      structure and alnum both pass
A question the engine did not produce counts as failed on all three (never skipped).

Usage: python -I -X utf8 tools/hyperion/score_bench.py --manifest M.json --run LABEL=DIR [--run ...] --out OUT.json
Only counts and question keys are printed.
"""
import argparse
import collections
import glob
import json
import os
import re

OPS = r'Pr|sin|cos|tan|log|ln|exp|det|lim|max|min'


def unwrap(t):
    prev = None
    while prev != t:
        prev = t
        t = re.sub(r'\\(?:mathrm|text|operatorname|mathit|mathbf|boldsymbol|textrm)\{([^{}]*)\}', r'\1', t)
    return t


def canon(t, delimiters=True):
    t = t.replace('−', '-').replace('≤', r'\le ').replace('≥', r'\ge ').replace('ℝ', 'R')
    t = re.sub(r'\\(?:leq)(?![A-Za-z])', r'\\le', t); t = re.sub(r'\\(?:geq)(?![A-Za-z])', r'\\ge', t)
    t = re.sub(r'\\[dt]frac', r'\\frac', t)
    t = re.sub(r'\\(?:displaystyle|left|right)(?![A-Za-z])', '', t)
    # v2: (?<!\\) so the row separator \\ followed by a space is not read as a control space
    t = re.sub(r'\\(?:quad|qquad)(?![A-Za-z])|(?<!\\)\\[,;! ]', '', t)
    t = unwrap(t)
    if not delimiters:
        t = re.sub(r'\\[()\[\]]', '', t)
    t = re.sub(r'\s+', '', t)
    t = re.sub(r'(?<!\\)\{([A-Za-z0-9])\}', r'\1', t)  # v2: {x}^{2} and x^2 are the same
    # v2: Word writes a piecewise brace as \left\{ \begin{aligned} ... \right.
    t = re.sub(r'\\\{\\begin\{aligned\}(.*?)\\end\{aligned\}\.?', r'\\begin{cases}\1\\end{cases}', t)
    # v3: \vec{AB} and \overrightarrow{AB} are the same vector notation (Word's accent U+20D7 converts to \vec)
    t = t.replace('\\vec{', '\\overrightarrow{')
    # v3: a brace group around a whole parenthesised group, {(1+\frac{1}{n})}^{n}, is the same as (1+\frac{1}{n})^{n}
    t = unbrace_groups(t)
    return t


def unbrace_groups(t):
    out, i = [], 0
    while i < len(t):
        if t.startswith('{(', i) and (i == 0 or t[i - 1] != '\\'):
            depth, j = 0, i
            while j < len(t):
                depth += t[j] == '{'
                depth -= t[j] == '}'
                if depth == 0:
                    break
                j += 1
            inner = t[i + 1:j]
            if j < len(t) and inner.endswith(')') and balanced_paren(inner):
                out.append(inner); i = j + 1; continue
        out.append(t[i]); i += 1
    return ''.join(out)


def balanced_paren(s):
    # s = '(' ... ')' and the first '(' closes at the very end
    depth = 0
    for k, ch in enumerate(s):
        depth += ch == '('
        depth -= ch == ')'
        if depth == 0:
            return k == len(s) - 1
    return False


def prose(t):
    return re.sub(r'\s+', ' ', re.sub(r'\\[()]', '', t)).strip()


def alnum(t):
    t = re.sub(r'\(?\b\d+\s*marks?\b\)?', '', t)  # v2: a marks annotation left in the text is page content, not invention
    t = t.replace('ℝ', 'R')
    t = re.sub(r'\\(' + OPS + r')(?![A-Za-z])', r' \1 ', t)
    t = re.sub(r'\\(?:begin|end)\{[A-Za-z*]+\}', '', t)
    t = re.sub(r'\\[A-Za-z]+', '', t)
    return sorted(re.sub(r'[^0-9A-Za-z]', '', t))


def full(q):
    return '\n'.join([q.get('text') or ''] + [p.get('text') or '' for p in q.get('sub_parts') or []])


def check(q, c):
    fails = []
    if q is None:
        return ['missing'], False
    t = full(q)
    cd, cn = canon(t), canon(t, delimiters=False)
    for h in c.get('has') or []:
        if canon(h, False) not in cn: fails.append('has:' + h)
    for alts in c.get('has_any') or []:
        if not any(canon(h, False) in cn for h in alts): fails.append('has_any:' + alts[0])
    for h in c.get('lacks') or []:
        if canon(h) in cd or (h.startswith('\\') and canon(h, False) in cn): fails.append('lacks:' + h)
    if c.get('rows'):
        env, n = c['rows']
        m = re.search(r'\\begin\{' + env + r'\}(.*?)\\end\{' + env + r'\}', cn)
        if not m or m.group(1).count('\\\\') != n - 1: fails.append(f'rows:{env}={n}')
    for w in c.get('words') or []:
        if w not in prose(t): fails.append('words:' + w)
    parts = {(p.get('label') or '').strip('.()'): p.get('text') or '' for p in q.get('sub_parts') or []}
    for l, w in (c.get('part') or {}).items():
        if w not in prose(parts.get(l, '')): fails.append(f'part:{l}')
    for l, w in (c.get('lacks_part') or {}).items():
        if w in prose(parts.get(l, '')): fails.append(f'lacks_part:{l}')
    ok_alnum = alnum(t) == alnum(c['ref'])
    return fails, ok_alnum


def load(run_dir, sha):
    f = glob.glob(os.path.join(run_dir, sha[:12] + '*.bank.json'))
    if not f:
        return None
    return json.load(open(f[0], encoding='utf-8')).get('questions') or []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest', required=True)
    ap.add_argument('--run', action='append', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    man = json.load(open(a.manifest, encoding='utf-8'))
    report = {'bench': man['bench'], 'generator_sha256': man['generator_sha256'], 'runs': {}}
    for spec in a.run:
        label, run_dir = spec.split('=', 1)
        rows = []
        for d in man['docs']:
            qs = load(run_dir, d['sha'])
            by = {}
            for q in qs or []:
                by.setdefault(str(q.get('question_number')), q)
            for c in d['checks']:
                q = by.get(c['number'])
                fails, ok_alnum = check(q, c)
                rows.append({'doc': d['rel'], 'style': d['style'], 'tag': c['tag'], 'counter': c['counter'], 'number': c['number'],
                             'structure': not fails, 'alnum': ok_alnum and q is not None, 'fails': fails,
                             'doc_output': qs is not None})
        for r in rows:
            r['whole'] = r['structure'] and r['alnum']
        agg = lambda key: {k: f"{sum(r['whole'] for r in g)}/{len(g)}" for k, g in sorted(group(rows, key).items())}
        report['runs'][label] = {
            'whole': f"{sum(r['whole'] for r in rows)}/{len(rows)}",
            'structure': f"{sum(r['structure'] for r in rows)}/{len(rows)}",
            'alnum': f"{sum(r['alnum'] for r in rows)}/{len(rows)}",
            'by_style': agg('style'), 'by_tag': agg('tag'),
            'fails': collections.Counter(f.split(':')[0] + ':' + r['tag'] for r in rows for f in r['fails']).most_common(),
            'rows': rows,
        }
        print(label, report['runs'][label]['whole'], 'structure', report['runs'][label]['structure'], 'alnum', report['runs'][label]['alnum'])
    json.dump(report, open(a.out, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)


def group(rows, key):
    g = collections.defaultdict(list)
    for r in rows:
        g[r[key]].append(r)
    return g


if __name__ == '__main__':
    main()

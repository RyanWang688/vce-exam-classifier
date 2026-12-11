"""P6 Dev risk queue sampler (protocol: docs/eval/P6_DEV_RISK_QUEUE_PROTOCOL.md, sections 3-4).

Usage: python -I p6_sample.py <tags.json> <out.json>
tags.json: {rel: {routes: {page: route}, qs: [{sec, n, page, regs, figs, drop, text}]}} from the tag probe.
Deterministic: seed 20261211. Does not look at correctness.
"""
import json, random, re, sys, collections

SEED = 20261211
TOTAL = 60
FAMILY_CAP = 4
LAYERS = [('word', 8), ('scan', 8), ('matrix', 8), ('loss', 8), ('script', 8), ('fig', 8), ('native', 6)]

pool = {p['rel']: p for p in json.load(open('tools/corpus/p6-pool-2026-12-11.json', encoding='utf-8'))['papers']}
tags = json.load(open(sys.argv[1], encoding='utf-8'))

NESTED = re.compile(r'[\^_]\{[^{}]*(?:\{[^{}]*\}[^{}]*)*[\^_]')


def labels(rel, paper, q):
    out = set()
    if rel.lower().endswith('.docx'):
        out.add('word')
    routes = paper.get('routes') or {}
    pages = sorted({g['page'] for g in q.get('regs') or []} | ({q['page']} if q.get('page') else set()))
    page_routes = [routes.get(str(p)) or routes.get(p) for p in pages]
    if not rel.lower().endswith('.docx'):
        if not routes or any(r == 'ocr-replaced' for r in page_routes):
            out.add('scan')
        elif page_routes and all(r == 'vector' for r in page_routes):
            out.add('native')
    if q.get('figs', 0) >= 1:
        out.add('fig')
    t = q.get('text') or ''
    if NESTED.search(t) or re.search(r'\^\{[^}]*\\frac', t) or len(re.findall(r'[\^_]', t)) >= 4:
        out.add('script')
    if re.search(r'\\begin\{(?:[pbvBV]?matrix|array|cases)\}|\\left\\\{', t):
        out.add('matrix')
    if q.get('drop', 0) >= 1:
        out.add('loss')
    return out


items = []
for rel in sorted(tags):
    paper = tags[rel]
    if not isinstance(paper, dict) or 'qs' not in paper:
        continue
    meta = pool.get(rel, {})
    fam = (meta.get('publisher'), meta.get('year'), meta.get('exam'))
    for i, q in enumerate(paper['qs']):
        items.append({'id': f'{rel}#{i}', 'rel': rel, 'sec': q['sec'], 'n': q['n'], 'page': q.get('page'), 'family': list(fam),
                      'publisher': meta.get('publisher'), 'era': meta.get('era'), 'labels': sorted(labels(rel, paper, q))})

rng = random.Random(SEED)
chosen, fam_count, layer_log = [], collections.Counter(), {}


def take(cands, k):
    cands = [c for c in cands if c['id'] not in {x['id'] for x in chosen} and fam_count[tuple(c['family'])] < FAMILY_CAP]
    got = []
    while cands and len(got) < k:
        c = rng.choice(cands)
        cands.remove(c)
        if fam_count[tuple(c['family'])] >= FAMILY_CAP:
            continue
        fam_count[tuple(c['family'])] += 1
        chosen.append(c)
        got.append(c)
    return got


for name, k in LAYERS:
    cands = [c for c in items if name in c['labels']]
    got = take(cands, k)
    layer_log[name] = {'candidates': len(cands), 'quota': k, 'taken': len(got)}

pubs = sorted({c['publisher'] or '?' for c in items})
while len(chosen) < TOTAL:
    progress = False
    for p in pubs:
        if len(chosen) >= TOTAL:
            break
        if take([c for c in items if (c['publisher'] or '?') == p], 1):
            progress = True
    if not progress:
        break

json.dump({'seed': SEED, 'questions_tagged': len(items), 'layers': layer_log, 'chosen': chosen},
          open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('tagged', len(items), 'chosen', len(chosen), layer_log)
print('label counts in pool', collections.Counter(l for c in items for l in c['labels']))

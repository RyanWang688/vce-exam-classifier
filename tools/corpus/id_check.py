"""ID1 check (docs/eval/TITAN_ID1_QUESTION_IDENTITY_PROTOCOL.md): question identity in a run vs a reference snapshot.

  python -I -X utf8 tools/corpus/id_check.py --run D:/workshop/vce-bank/id1-dev --ref D:/workshop/vce-bank/base106 \
      --split tools/corpus/split-2026-12-01-v4.json --set dev --contract <records.jsonl from export_contract.py>

I3  within-paper source_id duplicates = 0; record_id present, globally unique, equal to export_contract.py's record_id.
I4  everything except the id fields is identical to the reference; first-occurrence source_id equals the reference.
Prints counts only (no exam text).
"""
import argparse
import collections
import json
import os

ID_FIELDS = ('source_id', 'record_id', 'snapshot_asset')


def load(d, sha):
    f = os.path.join(d, sha[:12] + '.bank.json')
    return json.load(open(f, encoding='utf8')) if os.path.exists(f) else None


def strip(q):
    # asset keys are derived from source_id (`<id>#snapshot`), so they change exactly when the id changes
    out = {k: v for k, v in q.items() if k not in ID_FIELDS and k != 'updated_at'}
    out['figures'] = [{k: v for k, v in f.items() if k not in ('image_asset',)} for f in q.get('figures') or []]
    return out


def main():
    ap = argparse.ArgumentParser()
    for a in ('run', 'ref', 'split', 'contract'):
        ap.add_argument('--' + a, required=True)
    ap.add_argument('--set', default='dev')
    a = ap.parse_args()
    papers = [p for p in json.load(open(a.split, encoding='utf8'))['papers'] if p['set'] in a.set.split(',')]
    contract = collections.defaultdict(list)
    for line in open(a.contract, encoding='utf8'):
        r = json.loads(line)
        contract[r['document']['sha256']].append(r['record_id'])
    c = collections.Counter()
    all_records = collections.Counter()
    for p in papers:
        new, old = load(a.run, p['sha']), load(a.ref, p['sha'])
        if not new or not old:
            c['missing_output'] += 1
            continue
        c['papers'] += 1
        nq, oq = new['questions'], old['questions']
        c['questions'] += len(nq)
        ids = [q['source_id'] for q in nq]
        c['within_paper_source_id_dups_new'] += len(ids) - len(set(ids))
        old_ids = [q['source_id'] for q in oq]
        c['within_paper_source_id_dups_ref'] += len(old_ids) - len(set(old_ids))
        recs = [q.get('record_id') for q in nq]
        c['record_id_missing'] += sum(1 for r in recs if not r)
        all_records.update(r for r in recs if r)
        if recs != contract.get(p['sha'], []):
            c['papers_record_id_differs_from_export_contract'] += 1
        if len(nq) != len(oq):
            c['papers_question_count_changed'] += 1
            continue
        seen = set()
        for n, o in zip(nq, oq):
            if strip(n) != strip(o):
                c['questions_content_changed'] += 1
            first = o['source_id'] not in seen
            seen.add(o['source_id'])
            if first and n['source_id'] != o['source_id']:
                c['first_occurrence_id_changed'] += 1
            if n['source_id'] != o['source_id']:
                c['source_id_changed'] += 1
                if not n['source_id'].startswith(o['source_id'] + '--'):
                    c['source_id_changed_unexpectedly'] += 1
    c['record_id_global_dups'] = sum(v - 1 for v in all_records.values() if v > 1)
    print(json.dumps(dict(sorted(c.items())), indent=1))


if __name__ == '__main__':
    main()

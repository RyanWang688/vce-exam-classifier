"""CONVERGENCE interface probe: feed real TITAN bank output to the NEXUS and ATHENA consumers at pinned SHAs.

Read-only toward the other engines: their code is exported with `git archive <sha>` into a scratch folder and
imported from there; their worktrees and branches are not touched. Prints aggregates only (no exam text).

  git archive 44367ad engine/src | tar -x -C <scratch>/nexus
  git archive f62cdbc pie/src/vce_pie/oracle/corpus.py | tar -x -C <scratch>/athena
  <nexus venv python> -I tools/convergence/probe_consumers.py nexus --src <scratch>/nexus/engine/src \
      --split-w1 <evidence>/split-w1.json --bank D:/workshop/vce-bank/base106
  python -I tools/convergence/probe_consumers.py athena --corpus-py <scratch>/athena/pie/src/vce_pie/oracle/corpus.py \
      --roots D:/workshop/vce-bank/base106,D:/workshop/vce-bank/w1-candidate
"""
import argparse
import collections
import importlib.util
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
SPLIT = REPO / 'tools' / 'corpus' / 'split-2026-12-01-v4.json'


def nexus(a):
    sys.path.insert(0, a.src)
    import mie
    from mie.data.claude_contract import ingest_claude_bank_export
    from mie.data.schemas import DatasetSplit
    assert pathlib.Path(mie.__file__).resolve().is_relative_to(pathlib.Path(a.src).resolve()), 'wrong mie imported'
    papers = json.loads(pathlib.Path(a.split_w1).read_text(encoding='utf8'))['papers']
    qs = [q for p in papers
          for q in json.loads((pathlib.Path(a.bank) / (p['sha'][:12] + '.bank.json')).read_text(encoding='utf8'))['questions']]
    damaged = {q['source_id'] for q in qs if '\ufffd' in json.dumps([q.get('text'), q.get('sub_parts')], ensure_ascii=False)}
    rep, _, out = ingest_claude_bank_export({'format': 'vce-question-bank', 'schema_version': 2, 'questions': qs},
                                            default_split=DatasetSplit.DEV, parse_formula_ir=True)
    r = rep.model_dump(mode='json')
    states = collections.Counter()
    for q in out:
        states[(q.source_id in damaged, str(q.usage_tier.value if hasattr(q.usage_tier, 'value') else q.usage_tier),
                bool(q.retrievable), str(q.verification_status))] += 1
    print(json.dumps({
        'consumer': 'NEXUS ingest_claude_bank_export', 'input_questions': len(qs), 'titan_damaged_questions': len(damaged),
        'report': {k: v for k, v in r.items() if isinstance(v, (int, str)) and k not in ('run_id', 'ingested_at')},
        'warnings': len(r.get('warnings') or []),
        'states[damaged,usage_tier,retrievable,verification]': {json.dumps(k): v for k, v in states.most_common()},
    }, indent=1, default=str))


def athena(a):
    spec = importlib.util.spec_from_file_location('athena_corpus', a.corpus_py)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for root in a.roots.split(','):
        try:
            c = m.Atlas106(SPLIT, pathlib.Path(root))
            opened = sum(1 for p in c.allowed.values() if c.open_paper(p))
            print(json.dumps({'root': root, 'state': 'ACCEPTED', 'allowlist': len(c.allowed), 'opened': opened}))
        except Exception as e:  # the consumer is expected to fail closed
            print(json.dumps({'root': root, 'state': 'REFUSED', 'reason': str(e)}))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    n = sub.add_parser('nexus')
    n.add_argument('--src', required=True)
    n.add_argument('--split-w1', required=True)
    n.add_argument('--bank', required=True)
    t = sub.add_parser('athena')
    t.add_argument('--corpus-py', required=True)
    t.add_argument('--roots', required=True)
    a = ap.parse_args()
    {'nexus': nexus, 'athena': athena}[a.cmd](a)


if __name__ == '__main__':
    main()

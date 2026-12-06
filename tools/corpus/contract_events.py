"""Contract v1.2 events between two exports (TITAN P4, partial): what a consumer (Codex / Gemini MIE) must re-check.

Usage: python -I contract_events.py <old records.jsonl> <new records.jsonl> --out <events.jsonl> [--summary <summary.json>]

Both exports must be written with export_contract.py --minor 2. Events are keyed by occurrence_id:
  corrected  - same occurrence, different content_fingerprint (evidence attached to the old content needs re-confirming)
  withdrawn  - occurrence present before, absent now (evidence must not be applied to anything)
  inserted   - occurrence absent before, present now
Unchanged occurrences produce no event. Because the v1.2 anchor is question region + ordinal (the parser keeps no
per-formula box yet), an insertion early in a question also shows as corrections of the formulas after it: each event
carries anchor_granularity so the consumer can tell. Output contains exam LaTeX: write it outside the repository.
"""
import argparse, collections, json, os, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("old")
ap.add_argument("new")
ap.add_argument("--out", required=True)
ap.add_argument("--summary")
args = ap.parse_args()
repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if os.path.abspath(args.out).startswith(repo):
    sys.exit("write events outside the repository: they contain exam text")


def load(path):
    out, commit = {}, None
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        if r.get("contract_minor", 1) < 2:
            sys.exit(f"{path}: export with --minor 2")
        commit = r["parser"]["commit"]
        for f in r["formulas"]:
            out[f["occurrence_id"]] = (r["record_id"], r["dataset"]["set"], f)
    return out, commit


old, old_commit = load(args.old)
new, new_commit = load(args.new)
counts = collections.Counter()
with open(args.out, "w", encoding="utf-8", newline="\n") as out:
    for key in sorted(set(old) | set(new)):
        before, after = old.get(key), new.get(key)
        if before and after and before[2]["content_fingerprint"]["value"] == after[2]["content_fingerprint"]["value"]:
            continue
        kind = "corrected" if before and after else "withdrawn" if before else "inserted"
        record_id, dataset, formula = after or before
        event = {"event": kind, "occurrence_id": key, "record_id": record_id, "set": dataset,
                 "anchor_granularity": formula.get("anchor_granularity"),
                 "from": {"parser_commit": old_commit, "content_fingerprint": before[2]["content_fingerprint"] if before else None},
                 "to": {"parser_commit": new_commit, "content_fingerprint": after[2]["content_fingerprint"] if after else None}}
        # val content is never inspected: events for validation records carry identities and fingerprints only
        if dataset == "dev":
            event["from"]["latex"] = before[2]["latex_extracted"] if before else None
            event["to"]["latex"] = after[2]["latex_extracted"] if after else None
        out.write(json.dumps(event, ensure_ascii=False) + "\n")
        counts[(dataset, kind)] += 1
summary = {"old_commit": old_commit, "new_commit": new_commit, "occurrences_old": len(old), "occurrences_new": len(new),
           "events": {f"{s}:{k}": n for (s, k), n in sorted(counts.items())}}
print(json.dumps(summary, ensure_ascii=False, indent=1))
if args.summary:
    json.dump(summary, open(args.summary, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)

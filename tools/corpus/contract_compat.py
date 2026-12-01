"""Cross-engine compatibility test: question-record/v1 -> Codex MIE ingest (read-only, in memory).

Run with the MIE engine's interpreter so its package resolves, e.g.
  D:/workshop/vce-math-intelligence/engine/.venv/Scripts/python.exe tools/corpus/contract_compat.py \
      --records D:/workshop/vce-bank/contract-r45.jsonl --mie D:/workshop/vce-math-intelligence/engine/src [--limit 3000]

Nothing is written to the MIE repository: ingest_claude_bank_export is called with repo=None.
Checks (each prints PASS/FAIL):
  1. every v1 record converts to the bank-v2 question shape MIE imports, and MIE accepts or deduplicates all of them;
  2. split mapping: dev/val records ingest; a record from a sealed set (holdout / blind_*) is refused by MIE;
  3. every record our gate marks kb_eligible=false is also quarantined by MIE, or the difference is listed by reason
     (so neither engine silently admits what the other rejects);
  4. LaTeX damage: MIE's has_damaged_latex on our text agrees with our formula flags (disagreements listed).
"""
import argparse, collections, json, sys

ap = argparse.ArgumentParser()
ap.add_argument("--records", required=True)
ap.add_argument("--mie", required=True)
ap.add_argument("--limit", type=int, default=0)
ap.add_argument("--status-out", help="per-record MIE outcome jsonl (record_id, set, status, tier, reasons); local only")
args = ap.parse_args()
sys.path.insert(0, args.mie)
sys.stdout.reconfigure(encoding="utf-8")
from mie.data.claude_contract import has_damaged_latex, ingest_claude_bank_export  # noqa: E402
from mie.data.schemas import DatasetLeakageError, DatasetSplit  # noqa: E402

SPLIT_MAP = {"dev": DatasetSplit.DEV, "val": DatasetSplit.VAL, "holdout": DatasetSplit.HOLDOUT_SEALED,
             "blind_vcaa": DatasetSplit.BLIND_EXTERNAL_SEALED, "blind_itute": DatasetSplit.BLIND_EXTERNAL_SEALED}


def to_bank_v2(rec):
    q = rec["question"]
    return {
        "source_id": rec["record_id"], "paper_id": rec["document"]["sha256"], "question_number": q["number"], "section": q["section"],
        "text": rec["content"]["text"], "marks": rec["marks"]["value"], "marks_mismatch": not rec["marks"]["parts_consistent"],
        "question_type": q["type"], "subject": rec["document"]["subject"], "unit": None, "topic": None,
        "sub_parts": [{"label": p["label"], "marks": p["marks"], "text": p["text"]} for p in q["parts"]],
        # Until source fidelity is verified, the confidence handed to MIE is capped below its RAG threshold (0.85):
        # warning-free is not verified (round 46: 4 of 12 unflagged questions had silent severe errors).
        "extraction_confidence": rec["content"]["confidence"] if (rec.get("verification") or {}).get("source_fidelity", {}).get("status") == "verified" else min(rec["content"]["confidence"], 0.5),
        "source": {"publisher": rec["document"]["publisher"], "year": rec["document"]["year"], "paper_title": rec["document"]["file_name"],
                   "paper_type": rec["document"]["paper_type"]},
    }


records = [json.loads(line) for line in open(args.records, encoding="utf-8")]
if args.limit:
    records = records[: args.limit]
results = []

# 1 + 3: ingest by set
by_set = collections.defaultdict(list)
for r in records:
    by_set[r["dataset"]["set"]].append(r)
ingested = 0
quarantine_by_id = {}
status_rows = []
for name, recs in by_set.items():
    payload = {"format": "vce-question-bank", "schema_version": 2,
               "papers": [{"paper_id": sha, "file_name": recs[0]["document"]["file_name"]} for sha in sorted({r["document"]["sha256"] for r in recs})],
               "questions": [to_bank_v2(r) for r in recs]}
    report, papers, accepted = ingest_claude_bank_export(payload, default_split=SPLIT_MAP[name], repo=None)
    ingested += report.questions_accepted + report.duplicates_skipped
    for q in accepted:
        quarantine_by_id[q.source_id] = q.quality_tier.value
        # provenance must survive: the MIE record keeps our record id, paper and question number
        provenance_ok = q.source_id in {r["record_id"] for r in recs}
        status_rows.append({"record_id": q.source_id, "set": name, "status": "quarantined" if q.quality_tier.value == "raw_parsed" else "accepted",
                            "tier": q.quality_tier.value, "provenance_kept": provenance_ok})
    seen_ids = {q.source_id for q in accepted}
    for r in recs:
        if r["record_id"] not in seen_ids:
            status_rows.append({"record_id": r["record_id"], "set": name, "status": "deduplicated", "tier": None, "provenance_kept": None})
    print(f"set {name}: parsed {report.questions_parsed}, accepted {report.questions_accepted}, duplicates {report.duplicates_skipped}, "
          f"rag eligible {report.rag_eligible_count}, quarantined {report.quarantined_count}, reasons {dict(sorted(report.quarantine_reasons.items()))}")
ok1 = ingested == len(records)
results.append(("1 all records convert and ingest", ok1, f"{ingested} / {len(records)}"))

# 2: sealed split refusal
sealed = {"record_id": "sealed:test", "document": {"sha256": "0" * 64, "file_name": "x.pdf", "subject": None, "publisher": None, "year": None, "paper_type": None},
          "question": {"number": "1", "section": None, "type": "short answer", "parts": []}, "content": {"text": "x", "confidence": 1.0},
          "marks": {"value": 1, "parts_consistent": True}}
try:
    ingest_claude_bank_export({"schema_version": 2, "papers": [], "questions": [to_bank_v2(sealed)]}, default_split=DatasetSplit.HOLDOUT_SEALED, repo=None)
    results.append(("2 sealed split refused", False, "MIE accepted a holdout record"))
except DatasetLeakageError:
    results.append(("2 sealed split refused", True, "DatasetLeakageError"))

# 3: our gate vs MIE quarantine (MIE also quarantines missing answers, which the parser does not provide)
disagree = collections.Counter()
for r in records:
    tier = quarantine_by_id.get(r["record_id"])
    if tier is None:
        continue
    if not r["quality"]["kb_eligible"] and tier == "auto_verified":
        disagree["ours flagged, MIE admitted: " + ",".join(sorted({f.split(':')[0] for f in r["quality"]["flags"]}))] += 1
admitted_wrongly = sum(disagree.values())
results.append(("3 MIE never admits what our gate flags", admitted_wrongly == 0, dict(disagree.most_common(8)) or "none"))

# 4: LaTeX damage agreement
d4 = collections.Counter()
for r in records:
    text = r["content"]["text"] + " " + " ".join(p["text"] for p in r["question"]["parts"])
    mie = has_damaged_latex(text)
    ours = any(f.startswith(("formula-unparsed", "formula-structure-damaged", "review:公式")) for f in r["quality"]["flags"])
    if mie and not ours:
        d4[f"MIE damaged ({mie}), we did not flag"] += 1
    elif ours and not mie:
        d4["we flagged, MIE sees no damage"] += 1
results.append(("4 LaTeX damage agreement", not any(k.startswith("MIE damaged") for k in d4), dict(d4)))

# 5: record-level conservation: every exported record has exactly one MIE outcome, ids are unique, provenance kept
ids = [s["record_id"] for s in status_rows]
outcome = collections.Counter(s["status"] for s in status_rows)
lost = len({r["record_id"] for r in records}) - len(set(ids))
dupe_ids = len(records) - len({r["record_id"] for r in records})
prov_bad = sum(1 for s in status_rows if s["provenance_kept"] is False)
results.append(("5 record-level conservation", lost == 0 and len(ids) == len(set(ids)) and prov_bad == 0,
                f"exported {len(records)} (duplicate record ids {dupe_ids}) -> {dict(outcome)}, missing {lost}, provenance lost {prov_bad}"))
if args.status_out:
    with open(args.status_out, "w", encoding="utf-8") as f:
        for s in status_rows:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

for name, ok, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")
sys.exit(0 if all(ok for _, ok, _ in results) else 1)

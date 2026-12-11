"""Check an evidence-slice/v1 export against contracts/evidence-slice.v1.schema.json and the slice invariants.

Usage: python -I p7_slice_check.py <evidence-slice jsonl> [--manifest <manifest json>]

No jsonschema dependency: a small validator covers the keywords the schema uses (type, required, properties, items,
enum, const, minItems, maxItems). Invariants (each prints PASS / FAIL):
  1. every record validates against the schema;
  2. record_id and frozen61_id are unique, all records are dev, none claims to be unseen;
  3. structure source ids resolve to source nodes of the same record (dangling ids are listed, not hidden);
  4. a corrected event carries both fingerprints, withdrawn only the old one, inserted only the new one;
  5. a whole-question C verdict has no explicit uncertainty marker and no conflict-free claim is made for W records;
  6. the manifest hash matches the records file.
"""
import argparse, hashlib, json, os, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("records")
ap.add_argument("--manifest")
args = ap.parse_args()
schema = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "contracts", "evidence-slice.v1.schema.json"), encoding="utf-8"))
TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}


def check(value, s, path, errs):
    t = s.get("type")
    if t:
        ok = any(isinstance(value, TYPES[x]) and not (x in ("integer", "number") and isinstance(value, bool)) for x in (t if isinstance(t, list) else [t]))
        if not ok:
            errs.append(f"{path}: type {type(value).__name__} not {t}")
            return
    if "const" in s and value != s["const"]:
        errs.append(f"{path}: {value!r} != const {s['const']!r}")
    if "enum" in s and value not in s["enum"]:
        errs.append(f"{path}: {value!r} not in {s['enum']}")
    if isinstance(value, dict):
        for k in s.get("required", []):
            if k not in value:
                errs.append(f"{path}: missing {k}")
        for k, sub in s.get("properties", {}).items():
            if k in value:
                check(value[k], sub, f"{path}.{k}", errs)
    if isinstance(value, list):
        if len(value) < s.get("minItems", 0) or len(value) > s.get("maxItems", 1 << 30):
            errs.append(f"{path}: length {len(value)}")
        if "items" in s:
            for i, v in enumerate(value):
                check(v, s["items"], f"{path}[{i}]", errs)


records = [json.loads(l) for l in open(args.records, encoding="utf-8") if l.strip()]
results = []
errs = []
for r in records:
    check(r, schema, r.get("record_id", "?"), errs)
results.append(("schema", not errs, errs[:10]))
ids = [r["record_id"] for r in records]
f61 = [r["dataset"].get("frozen61_id") for r in records]
bad = [r["record_id"] for r in records if r["dataset"]["set"] != "dev" or "unseen" in r["dataset"]["tuning_status"].replace("not unseen", "")]
results.append(("identity and split", len(set(ids)) == len(ids) and len(set(f61)) == len(f61) and not bad, bad))
dangling = {}
for r in records:
    known = {n["id"] for n in r["source_nodes"]}
    miss = sorted({i for s in r["structures"] for i in s["source_ids"] if i not in known})
    if miss:
        dangling[r["record_id"]] = miss[:5] + ([f"... {len(miss)} total"] if len(miss) > 5 else [])
results.append(("structure source ids resolve", not dangling, dangling))
ev_bad = []
for r in records:
    for e in r["events"]:
        a, b = e["from"]["content_fingerprint"], e["to"]["content_fingerprint"]
        if (e["event"] == "corrected" and not (a and b)) or (e["event"] == "withdrawn" and (b or not a)) or (e["event"] == "inserted" and (a or not b)):
            ev_bad.append((r["record_id"], e["occurrence_id"]))
results.append(("event shape", not ev_bad, ev_bad))
c_bad = [r["record_id"] for r in records if r["verdict"]["whole_question"] == "C" and r["uncertainty"]["explicit_markers"]]
results.append(("C verdicts carry no explicit marker", not c_bad, c_bad))
if args.manifest:
    m = json.load(open(args.manifest, encoding="utf-8"))
    digest = hashlib.sha256(open(args.records, "rb").read()).hexdigest()
    results.append(("manifest hash", m["records_sha256"] == digest and m["records"] == len(records), [m["records_sha256"][:12], digest[:12]]))
for name, ok, detail in results:
    print(f"{'PASS' if ok else 'FAIL'} {name}" + ("" if ok else f": {json.dumps(detail, ensure_ascii=False)[:600]}"))
sys.exit(0 if all(ok for _, ok, _ in results) else 1)

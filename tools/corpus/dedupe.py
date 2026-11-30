import json, hashlib, os, sys, collections
sys.stdout.reconfigure(encoding="utf-8")
root, inv, out = sys.argv[1], sys.argv[2], sys.argv[3]
rows = json.load(open(inv, encoding="utf-8"))
ex = [r for r in rows if r["kind"] == "exam?" and r["ext"] in (".pdf", ".docx")]
seen = {}
keep = []
for r in sorted(ex, key=lambda r: (len(r["rel"]), r["rel"])):
    h = hashlib.sha256(open(os.path.join(root, r["rel"]), "rb").read()).hexdigest()
    r["sha"] = h
    if h in seen: continue
    seen[h] = r["rel"]; keep.append(r)
print("exam pdf/docx", len(ex), "unique", len(keep))
print(collections.Counter(r["ext"] for r in keep))
json.dump(keep, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)

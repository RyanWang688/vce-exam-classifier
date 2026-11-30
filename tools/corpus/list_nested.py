"""Append exam pdf/docx files from the extracted nested zips to the corpus run list (skipping duplicates)."""
import hashlib, json, os, re, sys
sys.stdout.reconfigure(encoding="utf-8")
list_path, nested_root = sys.argv[1], sys.argv[2]
rows = json.load(open(list_path, encoding="utf-8"))
rows = [r for r in rows if r.get("base") != "nested"]
seen = {r["sha"] for r in rows}
skip = re.compile(r"solution|solns?\b|answers?\b|report|cover|formula", re.I)
added = 0
for d, _, files in os.walk(nested_root):
    for f in sorted(files):
        ext = os.path.splitext(f)[1].lower()
        if ext not in (".pdf", ".docx") or skip.search(f):
            continue
        path = os.path.join(d, f)
        h = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if h in seen:
            continue
        seen.add(h)
        rows.append({"rel": os.path.relpath(path, nested_root).replace("\\", "/"), "sha": h, "ext": ext, "size": os.path.getsize(path), "base": "nested"})
        added += 1
json.dump(rows, open(list_path, "w", encoding="utf-8"), ensure_ascii=False)
print("total", len(rows), "added", added)

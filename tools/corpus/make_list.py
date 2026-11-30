import json, re, sys, collections
sys.stdout.reconfigure(encoding="utf-8")
rows = json.load(open(sys.argv[1], encoding="utf-8"))
skip = re.compile(r"exam ?rep|examrep|report|cover|\bform\b|answer ?sheet|chem|formula|data ?book", re.I)
keep, dropped = [], []
for r in rows:
    rel = r["rel"].replace("\\", "/")
    (dropped if skip.search(rel.split("/")[-1]) or skip.search(rel.split("/")[0]) else keep).append({"rel": rel, "sha": r["sha"], "ext": r["ext"], "size": r["size"]})
json.dump(keep, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
print("keep", len(keep), "dropped", len(dropped))
for d in dropped: print("  drop", d["rel"])

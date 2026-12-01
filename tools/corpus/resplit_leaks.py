"""Make a new split version that removes cross-set leakage found by near_dupes.py.

Usage: python -I resplit_leaks.py --split tools/corpus/split-2026-12-01.json --dupes tools/corpus/dupes-r43.json
           --out tools/corpus/split-2026-12-01-v2.json --reason "..."

The old manifest is never edited. For every near-duplicate pair whose two papers sit in different sets,
the paper that is not in dev moves to dev (dev papers have been looked at, so a copy of one can't be a
blind test). A val/holdout pair moves the holdout paper to val. Nothing ever moves INTO holdout, and no
paper is dropped. Every move is listed in the new manifest's "changes" with the matched paper and score.

It also stamps "input_type": papers from formats the rules pipeline does not claim to support (SACE,
South Australia) are "unsupported:sace". They stay in the manifest and in "all inputs" metrics;
evaluate.py additionally reports the VCE-only scope.
"""
import argparse, json, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--split", required=True)
ap.add_argument("--dupes", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--reason", required=True)
ap.add_argument("--version", type=int, default=2)
args = ap.parse_args()

old = json.load(open(args.split, encoding="utf-8"))
dupes = json.load(open(args.dupes, encoding="utf-8"))
papers = [dict(p) for p in old["papers"]]
by_rel = {p["rel"]: p for p in papers}
RANK = {"dev": 0, "val": 1, "holdout": 2}
changes = []
for pair in dupes["pairs"]:
    if not pair["leak"]:
        continue
    a, b = by_rel[pair["a"]], by_rel[pair["b"]]
    if a["set"] == b["set"]:
        continue  # an earlier move already fixed it
    keep, move = (a, b) if RANK[a["set"]] < RANK[b["set"]] else (b, a)
    target = keep["set"]
    changes.append({"rel": move["rel"], "from": move["set"], "to": target, "matches": keep["rel"],
                    "score": pair["containment"], "method": "image" if pair.get("image") else "text"})
    move["set"] = target
    move["moved_by"] = f"v{args.version}"

for p in papers:
    p["input_type"] = "unsupported:sace" if p["publisher"] == "sace" else "vce"

count = lambda ps, s: sum(p["set"] == s for p in ps)
new = {k: v for k, v in old.items() if k != "papers"}
new.update({
    "version": args.version, "supersedes": args.split.replace("\\", "/").split("/")[-1],
    "frozen": True, "reason": args.reason,
    "note": "v2：按内容相似度查出跨年份/跨文件的重复卷，非开发集的那份移入开发集；盲测集只出不进。旧 manifest 保留不改。",
    "counts": {s: count(papers, s) for s in RANK}, "counts_v1": {s: count(old["papers"], s) for s in RANK},
    "changes": changes, "papers": papers,
})
json.dump(new, open(args.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print(f"moved {len(changes)} papers; counts {new['counts_v1']} -> {new['counts']}")
for c in changes:
    print(f"  {c['from']}->{c['to']}  {c['rel']}  (= {c['matches']}, {c['method']} {c['score']})")

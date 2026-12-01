"""Add a newly collected batch to the split as a new manifest version (old sets are never changed).

Usage: python -I add_new_corpus.py --split tools/corpus/split-2026-12-01-v2.json --manifest <new corpus_manifest.json>
           --check tools/corpus/newcorpus-check.json --base newcorpus --out tools/corpus/split-2026-12-01-v3.json [--seed 20261202]

Rules (docs/eval/README.md, "清单变更"):
  * only papers marked "unique" by the collector are added; files are addressed as <base>/<publisher>/<filename>
    (tmp-fixtures/<base> is a junction to the collector's verified-unique folder);
  * a new paper that is byte-identical to, or whose text matches (containment >= 0.5), anything already seen
    (current split or the VCAA regression fixtures) goes to dev — it cannot be blind;
  * VCAA papers are grouped into families (subject + year + NHT; Exam 1 and 2 of one sitting share reports and
    style), families linked by text similarity inside the batch are merged, and families are split about
    50/50 into "dev" and a new sealed set "blind_vcaa", stratified by subject and era, fixed seed;
  * all itute papers form the sealed set "blind_itute" (publisher never seen: generalisation test);
  * blind sets are not used for debugging, error analysis or rule changes before acceptance.
"""
import argparse, collections, json, random, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--split", required=True)
ap.add_argument("--manifest", required=True)
ap.add_argument("--check", required=True)
ap.add_argument("--base", default="newcorpus")
ap.add_argument("--out", required=True)
ap.add_argument("--seed", type=int, default=20261202)
args = ap.parse_args()

old = json.load(open(args.split, encoding="utf-8"))
rows = [r for r in json.load(open(args.manifest, encoding="utf-8")) if r["dedupe_status"] == "unique"]
check = json.load(open(args.check, encoding="utf-8"))
seen = {x["new"]: f"sha = {x['seen']}" for x in check["sha_seen"]}
for p in check["pairs"]:
    if p["kind"] == "new-seen":
        new = p["a"] if p["a"].startswith("new:") else p["b"]
        other = p["b"] if new == p["a"] else p["a"]
        seen.setdefault(new[4:], f"text {p['containment']} = {other}")
links = [(p["a"][4:], p["b"][4:]) for p in check["pairs"] if p["kind"] == "new-new"]


def era(year):
    if not year:
        return "unknown"
    return "pre2006" if year < 2006 else "2006-2015" if year <= 2015 else "2016+"


papers = []
for r in rows:
    year = int(r["year"]) if str(r.get("year", "")).isdigit() else None
    exam = (re.search(r"\d", r.get("exam_number") or "") or [None])[0] or "?"
    pub = r["publisher"]
    papers.append({"rel": f"{pub}/{r['filename']}", "sha": r["sha256"], "base": args.base, "year": year, "publisher": pub,
                   "exam": exam, "subject_hint": r["subject"], "era": era(year), "format": "pdf",
                   "family": f"{pub}|{r['subject']}|{year}|{'nht' if str(r['is_nht']) == 'True' else 'main'}",
                   "seen": r["filename"] in seen, "scan_hint": str(r.get("is_scanned")) == "True", "input_type": "vce",
                   "added_in": "v3", "_file": r["filename"]})

# merge families linked by text similarity inside the batch (union-find)
parent = {}
def find(x):
    parent.setdefault(x, x)
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x
by_file = {p["_file"]: p for p in papers}
for a, b in links:
    if a in by_file and b in by_file:
        parent[find(by_file[a]["family"])] = find(by_file[b]["family"])
for p in papers:
    p["family"] = find(p["family"])

rng = random.Random(args.seed)
changes = []
fams = collections.defaultdict(list)
for p in papers:
    if p["publisher"] == "itute":
        p["set"] = "blind_itute"
    else:
        fams[p["family"]].append(p)
seen_fams = {f for f, ps in fams.items() if any(p["seen"] for p in ps)}
strata = collections.defaultdict(list)
for f, ps in fams.items():
    if f in seen_fams:
        for p in ps:
            p["set"] = "dev"
        continue
    strata[(ps[0]["subject_hint"], ps[0]["era"])].append(f)
for key in sorted(strata):
    fs = sorted(strata[key])
    rng.shuffle(fs)
    for i, f in enumerate(fs):
        for p in fams[f]:
            p["set"] = "dev" if i % 2 == 0 else "blind_vcaa"
for p in papers:
    if p["seen"]:
        changes.append({"rel": p["rel"], "to": "dev", "reason": "已见过：" + seen[p["_file"]]})
    del p["_file"]

count = lambda ps: dict(collections.Counter(p["set"] for p in ps))
new = {k: v for k, v in old.items() if k not in ("papers", "changes", "counts", "counts_v1")}
new.update({"version": 3, "supersedes": args.split.replace("\\", "/").split("/")[-1], "frozen": True, "seed_v3": args.seed,
            "reason": "第 45 轮：加入新收集的 264 份（VCAA 179、itute 85）。旧集合不变。",
            "note": "v3：旧的 dev/val/holdout 原样保留；新 VCAA 按科目+年份+NHT 分家族，约一半进开发集，另一半封存为 blind_vcaa；itute 全部封存为 blind_itute（未见出版方）。已见过的新卷子一律进开发集。",
            "counts": count(old["papers"] + papers), "counts_new": count(papers), "changes_v2": old.get("changes", []), "changes": changes,
            "papers": old["papers"] + papers})
json.dump(new, open(args.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print("new papers:", count(papers), "| all:", new["counts"], "| seen -> dev:", len(changes))
print("blind_vcaa by subject:", dict(collections.Counter(p["subject_hint"] for p in papers if p["set"] == "blind_vcaa")))
print("dev(new) by subject:", dict(collections.Counter(p["subject_hint"] for p in papers if p["set"] == "dev")))

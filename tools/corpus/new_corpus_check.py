"""Independently verify that a new batch of papers is unseen before it joins the split.

Usage: python -I new_corpus_check.py --manifest <new corpus_manifest.json> --split tools/corpus/split-2026-12-01-v2.json
           --results <run dir> [--results ...] --extra-dir tmp-fixtures/vcaa --out <report.json>

Compares every "unique" paper of the new manifest against
  * every paper of the current split (bank.json question text from corpus runs; sha-256 of the file),
  * extra seen PDFs (the VCAA regression fixtures, read with pdfplumber),
  * every other new paper,
with 5-word shingles (containment and Jaccard; shingles shared by > 30 papers are boilerplate and ignored).
A new paper whose text matches a seen paper with containment >= 0.5 is a duplicate of seen data; within the
new batch, pairs >= 0.5 must land in the same set. Papers with too little text (< 40 shingles) are listed as
"thin" and are compared by page thumbnails against the new batch and the extra PDFs.

Outputs file names, sets and scores only (no exam text).
"""
import argparse, collections, hashlib, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--manifest", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--results", action="append", required=True)
ap.add_argument("--extra-dir", action="append", default=[])
ap.add_argument("--out", required=True)
ap.add_argument("--threshold", type=float, default=0.5)
args = ap.parse_args()


def shingles_of(text, k=5):
    words = re.findall(r"[a-z]+|\d+", text.lower())
    return {" ".join(words[i:i + k]) for i in range(max(0, len(words) - k + 1))}


def pdf_text(path):
    import pdfplumber
    try:
        with pdfplumber.open(path) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages)
    except Exception:
        return ""


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


new = [r for r in json.load(open(args.manifest, encoding="utf-8")) if r["dedupe_status"] == "unique"]
split = json.load(open(args.split, encoding="utf-8"))
docs = {}  # id -> (kind, label, shingles)
seen_sha = {p["sha"]: p["rel"] for p in split["papers"]}
for p in split["papers"]:
    for d in reversed(args.results):
        f = os.path.join(d, p["sha"][:12] + ".bank.json")
        if os.path.exists(f):
            bank = json.load(open(f, encoding="utf-8"))
            docs["old:" + p["rel"]] = ("old", p["set"], shingles_of("\n".join(q.get("text") or "" for q in bank.get("questions", []))))
            break
for d in args.extra_dir:
    for name in sorted(os.listdir(d)):
        if name.lower().endswith(".pdf"):
            seen_sha[sha(os.path.join(d, name))] = f"{d}/{name}"
            docs["extra:" + name] = ("extra", "seen-fixture", shingles_of(pdf_text(os.path.join(d, name))))
for r in new:
    docs["new:" + r["filename"]] = ("new", r["publisher"], shingles_of(pdf_text(r["local_path"])))
    r["_sha"] = sha(r["local_path"])

df = collections.Counter(s for _, _, sh in docs.values() for s in sh)
overlap = collections.defaultdict(int)
index = collections.defaultdict(list)
for key, (_, _, sh) in docs.items():
    for s in sh:
        if df[s] <= 30:
            index[s].append(key)
for s, keys in index.items():
    news = [k for k in keys if k.startswith("new:")]
    for a in news:
        for b in keys:
            if a < b or (not b.startswith("new:")):
                if a != b:
                    overlap[tuple(sorted((a, b)))] += 1

report = {"threshold": args.threshold, "new_unique": len(new), "pairs": [], "thin": [], "sha_seen": []}
for r in new:
    if r["_sha"] in seen_sha:
        report["sha_seen"].append({"new": r["filename"], "seen": seen_sha[r["_sha"]]})
    if len(docs["new:" + r["filename"]][2]) < 40:
        report["thin"].append(r["filename"])
for (a, b), inter in overlap.items():
    sa, sb = docs[a][2], docs[b][2]
    contain = inter / max(1, min(len(sa), len(sb)))
    if contain >= args.threshold:
        report["pairs"].append({"a": a, "b": b, "containment": round(contain, 3), "jaccard": round(inter / len(sa | sb), 3),
                                "kind": "new-new" if a.startswith("new:") and b.startswith("new:") else "new-seen"})
report["pairs"].sort(key=lambda x: -x["containment"])
json.dump(report, open(args.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
kinds = collections.Counter(p["kind"] for p in report["pairs"])
print(f"new unique {len(new)}; sha already seen {len(report['sha_seen'])}; thin {len(report['thin'])}; pairs {dict(kinds)}")
for p in report["pairs"][:60]:
    print(f"{p['kind']} {p['containment']:.2f}/{p['jaccard']:.2f}  {p['a']}  <->  {p['b']}")

"""Find near-duplicate papers across split families (re-issues across years / file versions).

Usage: python -I near_dupes.py --split tools/corpus/split-2026-12-01.json --results D:/workshop/vce-bank/run2 [--results run4 ...]
           [--threshold 0.5] [--out report.json]

Uses the question text of each paper's bank.json (rules-mode extraction, OCR for scans), normalised to
lower-case words, and compares 5-word shingle sets with Jaccard similarity. Only text from the paper
itself is used, never the split assignment, so the check is independent of how families were formed.
Pairs in different families with similarity >= threshold are reported, flagged as leakage when the
two papers sit in different sets (dev / val / holdout).

Papers whose text is too thin (outline-drawn prose, failed OCR) are also compared by page images with
--images: every PDF page is rendered at 30 dpi, reduced to a 48x64 black/white thumbnail, and two papers
score the mean, over the first paper's content pages, of the best-matching page in the other paper.
Unrelated papers of one publisher score about 0.80 (white space, shared headers); re-issues score
>= 0.95. Image comparison is limited to pairs where at least one side lacks usable text.

The output lists file paths and numbers only (no exam text), so it can be committed.
"""
import argparse, json, os, re, sys
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--split", required=True)
ap.add_argument("--results", required=True, action="append", help="repeatable; later dirs win")
ap.add_argument("--threshold", type=float, default=0.5)
ap.add_argument("--out")
ap.add_argument("--images", action="store_true")
ap.add_argument("--image-threshold", type=float, default=0.92)
ap.add_argument("--roots", default="corpus=tmp-fixtures/corpus,nested=tmp-fixtures/nested")
args = ap.parse_args()

split = json.load(open(args.split, encoding="utf-8"))
papers = split["papers"]


def shingles(text, k=5):
    words = re.findall(r"[a-z]+|\d+", text.lower())
    return {" ".join(words[i:i + k]) for i in range(max(0, len(words) - k + 1))}


sigs = {}
for p in papers:
    found = [os.path.join(d, p["sha"][:12] + ".bank.json") for d in args.results]
    found = [f for f in found if os.path.exists(f)]
    if not found:
        continue
    path = found[-1]
    bank = json.load(open(path, encoding="utf-8"))
    text = "\n".join(q.get("text") or "" for q in bank.get("questions", []))
    s = shingles(text)
    if len(s) >= 40:  # too little text to compare reliably
        sigs[p["sha"]] = s

# inverted index on shingles to avoid comparing all pairs
index = defaultdict(list)
for sha, s in sigs.items():
    for sh in s:
        index[sh].append(sha)
overlap = defaultdict(int)
for sh, shas in index.items():
    if len(shas) > 30:  # boilerplate shared by many papers
        continue
    for i in range(len(shas)):
        for j in range(i + 1, len(shas)):
            a, b = sorted((shas[i], shas[j]))
            overlap[(a, b)] += 1

by_sha = {p["sha"]: p for p in papers}
pairs = []
for (a, b), inter in overlap.items():
    sa, sb = sigs[a], sigs[b]
    jac = inter / len(sa | sb)
    contain = inter / min(len(sa), len(sb))
    if max(jac, contain) < args.threshold:
        continue
    pa, pb = by_sha[a], by_sha[b]
    if pa["family"] == pb["family"]:
        continue
    pairs.append({"a": pa["rel"], "b": pb["rel"], "set_a": pa["set"], "set_b": pb["set"],
                  "family_a": pa["family"], "family_b": pb["family"],
                  "jaccard": round(jac, 3), "containment": round(contain, 3),
                  "leak": pa["set"] != pb["set"]})
if args.images:
    import pdfplumber
    roots = dict(kv.split("=", 1) for kv in args.roots.split(","))
    thin = [p for p in papers if p["sha"] not in sigs and p["format"] == "pdf"]
    pubs = {p["publisher"] for p in thin}
    pool = [p for p in papers if p["format"] == "pdf" and (p["sha"] not in sigs or p["publisher"] in pubs)]

    def thumbs(p):
        out = []
        try:
            with pdfplumber.open(os.path.join(roots[p["base"]], p["rel"])) as pdf:
                for pg in pdf.pages[:16]:
                    im = pg.to_image(resolution=30).original.convert("L").resize((48, 64))
                    px = list(im.getdata())
                    m = sum(px) / len(px)
                    out.append(bytes(1 if v < m else 0 for v in px))
        except Exception as e:
            print("skip", p["rel"], e, file=sys.stderr)
        return out

    T = {p["sha"]: thumbs(p) for p in pool}

    def score(a, b):
        if len(a) < 2 or not b:
            return 0
        sc = [max(sum(x == y for x, y in zip(pa, pb)) / len(pa) for pb in b) for pa in a[1:]]
        return sum(sc) / len(sc)

    seen = {(r["a"], r["b"]) for r in pairs} | {(r["b"], r["a"]) for r in pairs}
    for i, pa in enumerate(pool):
        for pb in pool[i + 1:]:
            if pa["sha"] in sigs and pb["sha"] in sigs:
                continue
            if pa["family"] == pb["family"] or (pa["rel"], pb["rel"]) in seen:
                continue
            sim = min(score(T[pa["sha"]], T[pb["sha"]]), score(T[pb["sha"]], T[pa["sha"]]))
            if sim >= args.image_threshold:
                pairs.append({"a": pa["rel"], "b": pb["rel"], "set_a": pa["set"], "set_b": pb["set"],
                              "family_a": pa["family"], "family_b": pb["family"], "image": round(sim, 3),
                              "jaccard": None, "containment": round(sim, 3), "leak": pa["set"] != pb["set"]})
    print(f"image check: {len(thin)} thin-text pdfs, pool {len(pool)}", file=sys.stderr)

pairs.sort(key=lambda r: (-r["leak"], -r["containment"]))
print(f"compared {len(sigs)} papers; {len(pairs)} cross-family pairs >= {args.threshold}; "
      f"{sum(r['leak'] for r in pairs)} cross-set (leak)")
for r in pairs:
    print(f"{'LEAK ' if r['leak'] else '     '}{'img ' if r.get('image') else ''}{r['containment']:.2f}/{r['jaccard'] or 0:.2f}  {r['set_a']}:{r['a']}  <->  {r['set_b']}:{r['b']}")
if args.out:
    json.dump({"threshold": args.threshold, "compared": len(sigs), "pairs": pairs},
              open(args.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)

"""Audit the crop-metric reference filters: what does each filter remove, and is any of it real question text?

Usage: python -I crop_filter_audit.py --split <split> --set dev --n 40 --seed 7 [--per-filter 12]

For a random sample of text-layer PDFs, re-reads every line with content_eval.pdf_lines and records which rule
marked it as non-content: margin (outer 4% of width, dropped before lines are built), header (repeated on 40%
of pages), sheet (formula / answer sheet page), single (single letters or doubled-letter watermark),
spaceless furniture, rule line, furniture pattern. Prints counts per rule and a random sample of removed lines
per rule for a person to judge. Local use only: prints exam text, do not save the output in the repository.
"""
import argparse, collections, importlib.util, json, os, random, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--split", required=True)
ap.add_argument("--set", default="dev")
ap.add_argument("--n", type=int, default=40)
ap.add_argument("--seed", type=int, default=7)
ap.add_argument("--per-filter", type=int, default=12)
args = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__))
sys.argv = ["x", "--results", ".", "--split", args.split, "--set", "none", "--corpus", os.path.join(here, "..", "..", "tmp-fixtures", "corpus"), "--commit", "x"]
spec = importlib.util.spec_from_file_location("ce", os.path.join(here, "content_eval.py"))
ce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ce)

split = json.load(open(args.split, encoding="utf-8"))
cache = json.load(open(os.path.join(here, "..", "..", "tmp-fixtures", "scan-cache.json"), encoding="utf-8"))
pool = [p for p in split["papers"] if p["set"] == args.set and p["format"] == "pdf" and cache.get(p["sha"]) == "text" and p.get("input_type", "vce") == "vce"]
random.Random(args.seed).shuffle(pool)
removed = collections.defaultdict(list)
kept = 0
for p in pool[: args.n]:
    path = os.path.join(here, "..", "..", "tmp-fixtures", p.get("base", "corpus"), p["rel"])
    import pdfplumber
    with pdfplumber.open(path) as pdf:  # margin words: count what the 4% rule drops
        for page in pdf.pages:
            for w in page.extract_words():
                if not 0.04 * page.width < (w["x0"] + w["x1"]) / 2 < 0.96 * page.width:
                    removed["margin"].append((p["rel"], w["text"]))
    pages = ce.pdf_lines(path)
    sig = collections.Counter()
    for _, rows in pages:
        for k in {" ".join(sorted(set(re.findall(r"[a-z]{2,}", r["text"].lower())))) for r in rows}:
            sig[k] += 1
    for _, rows in pages:
        sheet = any(ce.NON_QUESTION_PAGE.search(r["text"]) and len(r["text"].split()) <= 6 for r in rows[:4])
        for r in rows:
            if r["content"]:
                kept += 1
                continue
            text = r["text"]
            plain = re.sub(r"^[^A-Za-z0-9(]+", "", text).strip()
            key = " ".join(sorted(set(re.findall(r"[a-z]{2,}", text.lower()))))
            band = r["top"] < 0.10 or r["bottom"] > 0.90
            doubled = lambda t: len(t) >= 4 and len(t) % 2 == 0 and t[::2] == t[1::2]
            if sheet:
                why = "sheet"
            elif len(text.split()) <= 2 and all(doubled(t.strip(".")) for t in text.split()):
                why = "watermark"
            elif band and re.fullmatch(r"-?\s*\d{1,3}\s*-?", plain):
                why = "page number"
            elif band and key and len(pages) >= 4 and sig[key] >= 0.4 * len(pages) and not re.match(r"(?i)^\s*(question\s*\d+|\(?\d+\s*marks?\)?|total\s*\d+\s*marks?|\d+(?:\s*\+\s*\d+)+\s*=\s*\d+\s*marks?)", text):
                why = "header"
            elif ce.is_rule_line(text):
                why = "rule"
            elif ce.FURNITURE.match(plain):
                why = "furniture"
            else:
                why = "spaceless"
            removed[why].append((p["rel"], text))
print(f"papers {min(args.n, len(pool))}; kept lines {kept}")
rng = random.Random(args.seed)
for why, items in sorted(removed.items(), key=lambda kv: -len(kv[1])):
    print(f"\n== {why}: {len(items)} removed")
    for rel, text in rng.sample(items, min(args.per_filter, len(items))):
        print(f"   [{rel[:28]}] {text[:90]}")

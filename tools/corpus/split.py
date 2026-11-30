"""Split the training corpus into development / validation / holdout sets (70 / 15 / 15).

Usage: python -I split.py <corpus-list.json> <seen.txt> <out.json> [--seed 20261201]

- Papers are grouped into families first, so versions of the same paper (pdf / docx, Q&A booklet,
  re-issues) never end up in different sets: family = publisher + year + exam number, or the
  normalised file name when those are unknown.
- Families that contain a paper already inspected during development (listed in seen.txt, one corpus
  path per line) are forced into the development set: they cannot be used for unbiased evaluation.
- The remaining families are stratified by era (before 2006 / 2006-2015 / 2016 on), exam number,
  file format and publisher, shuffled with a fixed seed, and allocated so that each stratum is close
  to 70 / 15 / 15 overall (the forced development families count towards the 70 %).
- The output lists every paper with its family, stratum and set; it contains file names only.
"""
import collections, json, random, re, sys

sys.stdout.reconfigure(encoding="utf-8")
list_path, seen_path, out_path = sys.argv[1:4]
seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 20261201
rows = json.load(open(list_path, encoding="utf-8"))
seen = {line.strip() for line in open(seen_path, encoding="utf-8") if line.strip()}

PUBLISHERS = ["heffernan", "kilbaha", "neap", "mav", "tssm", "insight", "engage", "tsfx", "iartv", "fhs", "sace", "legac",
              "qat", "elite", "aea", "exampro", "cse", "twm", "triumph", "girton", "puffy", "vcaa", "nht", "mas"]


def describe(rel):
    name = rel.split("/")[-1].lower()
    low = rel.lower()
    years = re.findall(r"(?<!\d)(19[89]\d|20[0-3]\d)(?!\d)", name) or re.findall(r"(?<!\d)(19[89]\d|20[0-3]\d)(?!\d)", low)
    year = int(years[0]) if years else None
    publisher = next((p for p in PUBLISHERS if re.search(rf"(?<![a-z]){p}", low)), None)
    if publisher in ("nht", "mas"):
        publisher = "vcaa" if publisher == "nht" else publisher
    if not publisher and re.match(r"^(?:\d{4})/[^/]+$", rel):
        publisher = "vcaa"
    exam = re.search(r"exam(?:ination)?[\s_-]*(\d)\b|_(?:mm|sm|gm)\d\d_(\d)|\bex(\d)\b|(?:mm|sm|maths?)(\d)\b|paper[\s_-]*(\d)|book[\s_-]*(\d)", name)
    number = next((g for g in exam.groups() if g), None) if exam else None
    subject = "spec" if re.search(r"spec|\bsm\b|sm\d", low) else "methods" if re.search(r"method|\bmm\b|mm\d", low) else "?"
    era = "pre2006" if year and year < 2006 else "2006-2015" if year and year <= 2015 else "2016+" if year else "unknown"
    fmt = rel.rsplit(".", 1)[-1].lower()
    if publisher and year and number:
        family = f"{publisher}|{year}|{number}"
    else:
        stem = re.sub(r"\.(pdf|docx?)$", "", name)
        stem = re.sub(r"solutions?|answers?|question and answer booklet|final|v\d|\(\d\)|[^a-z0-9]+", " ", stem)
        family = "file|" + " ".join(stem.split())
    return {"year": year, "publisher": publisher or "?", "exam": number or "?", "subject_hint": subject, "era": era, "format": fmt, "family": family}


papers = []
for r in rows:
    info = describe(r["rel"])
    papers.append({"rel": r["rel"], "sha": r["sha"], "base": r.get("base", "corpus"), **info, "seen": r["rel"] in seen})

families = collections.defaultdict(list)
for p in papers:
    families[p["family"]].append(p)

rng = random.Random(seed)
assignment = {}
forced = [f for f, members in families.items() if any(m["seen"] for m in members)]
for f in forced:
    assignment[f] = "dev"

# stratum of a family = its first paper's era / exam number / format; publisher is used for ordering
def stratum(members):
    m = members[0]
    return (m["era"], m["exam"], m["format"])

target = {"dev": 0.70, "val": 0.15, "holdout": 0.15}
by_stratum = collections.defaultdict(list)
for f, members in families.items():
    if f not in assignment:
        by_stratum[stratum(members)].append(f)
total = len(papers)
counts = collections.Counter()
for f in forced:
    counts["dev"] += len(families[f])
unseen = total - counts["dev"]
unseen_share = {"val": target["val"] * total / unseen, "holdout": target["holdout"] * total / unseen}
unseen_share["dev"] = 1 - unseen_share["val"] - unseen_share["holdout"]
pub_counts = collections.defaultdict(collections.Counter)
# allocate strata from largest to smallest; inside a stratum, publishers interleave so each set sees many
for key in sorted(by_stratum, key=lambda k: -len(by_stratum[k])):
    fams = by_stratum[key]
    rng.shuffle(fams)
    fams.sort(key=lambda f: families[f][0]["publisher"])
    pubs = collections.defaultdict(list)
    for f in fams:
        pubs[families[f][0]["publisher"]].append(f)
    order = []
    while any(pubs.values()):
        for pub in sorted(pubs):
            if pubs[pub]:
                order.append(pubs[pub].pop(0))
    for f in order:
        size = len(families[f])
        pub = families[f][0]["publisher"]
        # each publisher (and the corpus as a whole) should get close to the shares left after the
        # forced development families: pick the set furthest below its share for this publisher,
        # ties broken by the global shortfall
        pub_counts[pub]["total"] += size
        local = {s: unseen_share[s] * pub_counts[pub]["total"] - pub_counts[pub][s] for s in ("val", "holdout", "dev")}
        overall = {s: target[s] * total - counts[s] for s in ("val", "holdout", "dev")}
        choice = max(("val", "holdout", "dev"), key=lambda s: (round(local[s], 6), overall[s]))
        assignment[f] = choice
        counts[choice] += size
        pub_counts[pub][choice] += size

out = []
for p in papers:
    out.append({**p, "set": assignment[p["family"]]})
json.dump({"seed": seed, "created": "2026-12-01", "papers": out}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

c = collections.Counter(p["set"] for p in out)
print("papers", len(out), "families", len(families), "forced dev families", len(forced), "seen papers", sum(p["seen"] for p in out))
print({k: f"{v} ({v / len(out):.1%})" for k, v in c.items()})
for field in ("era", "exam", "format", "publisher"):
    table = collections.defaultdict(collections.Counter)
    for p in out:
        table[p[field]][p["set"]] += 1
    print(field, {k: dict(v) for k, v in sorted(table.items(), key=lambda kv: -sum(kv[1].values()))[:12]})

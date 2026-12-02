"""Draw the stratified, seeded sample of WARNING-FREE formula questions for independent full-page review.

Usage: python -I fidelity_sample.py --results <run dir> --split <split json> --seed 4601 --out <plan.json>
           [--set dev] [--render <dir>]

Two parts, reported separately (never merged into one rate):
  representative: 40 questions drawn uniformly at random from all warning-free dev VCE questions with >= 1 formula
                  (estimates the overall silent-error rate);
  targeted:       --per-stratum per high-risk structure (round 48: 9 x 8 strata = 72) (fraction, integral, vector, complex/conjugate,
                  matrix/piecewise, scripts), chosen by LaTeX features of the OUTPUT and of the native text where
                  available; plus source strata (OCR pages, Word) of 10 each when present. A question is drawn once.
The plan records seed, strata definitions, pool sizes, counts of formulas, publisher / era / format of every pick,
so the sample can be re-drawn exactly. --render writes full pages with crop overlays (review_pages.py) for review.
Only dev; warning-free = no math_problems, no marks mismatch, no crop flags, no review reasons except topic notes.
"""
import argparse, collections, json, os, random, re, subprocess, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--set", default="dev")
ap.add_argument("--seed", type=int, default=4601)
ap.add_argument("--out", required=True)
ap.add_argument("--render")
ap.add_argument("--representative", type=int, default=40)
ap.add_argument("--fill-stratum", help="NAME=REGEX: extra stratum that fills any shortfall")
ap.add_argument("--exclude", action="append", default=[], help="earlier plan json; its questions are never drawn again")
ap.add_argument("--id-prefix", default="F", help="id prefix, so a new sample's ids never collide with an earlier one's")
ap.add_argument("--per-stratum", type=int, default=10, help="targeted picks per stratum (8 strata: 6 structures + OCR + Word)")
args = ap.parse_args()
if args.set != "dev":
    sys.exit("fidelity review samples are drawn from dev only")

STRUCTURES = {
    "fraction": r"\\frac\{",
    "integral": r"\\int",
    "vector": r"\\(vec|overrightarrow|underset\{\\sim\}|hat)\b|\\mathbf\{[ijk]\}",
    "complex_conjugate": r"\\overline|\\bar\{|\\operatorname\{(Im|Re|Arg)\}|\bcis\b|\\mathrm\{(cis|Im|Re)\}",
    "matrix_piecewise": r"\\begin\{(bmatrix|pmatrix|matrix|array|cases|aligned)\}|\\left\\\{",
    "scripts": r"\^\{[^}]{2,}\}|_\{[^}]{2,}\}",
}
LATEX = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]", re.S)
split = json.load(open(args.split, encoding="utf-8"))
pool = []
for p in split["papers"]:
    if p["set"] != args.set or p.get("input_type", "vce") != "vce":
        continue
    bf = os.path.join(args.results, p["sha"][:12] + ".bank.json")
    if not os.path.exists(bf):
        continue
    bank = json.load(open(bf, encoding="utf-8"))
    ocr_pages = {n for n, pg in (bank["paper"].get("crop") or {}).get("pages", []) if pg.get("ocrPage")}
    for q in bank["questions"]:
        warnings = (q.get("math_problems") or []) + (q.get("crop_flags") or []) + [r for r in q.get("review_reasons") or [] if "知识点" not in r]
        if warnings or q.get("marks_mismatch"):
            continue
        text = "\n".join([q.get("text") or ""] + [x.get("text") or "" for x in q.get("sub_parts") or []])
        formulas = LATEX.findall(text)
        if not formulas:
            continue
        pages = {r["page"] for r in (q.get("crop") or {}).get("regions") or []}
        source = "docx" if p["format"] == "docx" else ("ocr" if pages and pages & ocr_pages else "text-layer")
        pool.append({"rel": p["rel"], "section": q.get("section") or "", "number": str(q["question_number"]), "publisher": p["publisher"],
                     "era": p["era"], "format": p["format"], "source": source, "formulas": len(formulas),
                     "structures": [k for k, rx in STRUCTURES.items() if re.search(rx, text)], "text_for_fill": text})
rng = random.Random(args.seed)
taken = set()
key = lambda x: (x["rel"], x["section"], x["number"])
excluded = set()
for f in args.exclude:  # acceptance samples must not reuse questions already reviewed (or tuned on)
    old = json.load(open(f, encoding="utf-8"))
    excluded |= {key(x) for x in old["representative"] + old["targeted"]}
before = len(pool)
pool = [c for c in pool if key(c) not in excluded]


def draw(cands, n, stratum):
    cands = [c for c in cands if key(c) not in taken]
    rng.shuffle(cands)
    out = []
    for c in cands[:n]:
        taken.add(key(c))
        out.append(dict(c, stratum=stratum))
    return out


plan = {"seed": args.seed, "representative_n": args.representative, "per_stratum": args.per_stratum, "set": args.set, "results": os.path.basename(os.path.normpath(args.results)), "split": os.path.basename(args.split),
        "pool_warning_free_formula_questions": before, "excluded_from": [os.path.basename(f) for f in args.exclude], "excluded_in_pool": before - len(pool), "structures": STRUCTURES, "representative": [], "targeted": [], "pool_sizes": {}}
plan["representative"] = draw(list(pool), args.representative, "representative")
for name in STRUCTURES:
    cands = [c for c in pool if name in c["structures"] and c["source"] == "text-layer"]
    plan["pool_sizes"][name] = len(cands)
    plan["targeted"] += draw(cands, args.per_stratum, f"structure:{name}")
for src in ("ocr", "docx"):
    cands = [c for c in pool if c["source"] == src]
    plan["pool_sizes"][f"source:{src}"] = len(cands)
    plan["targeted"] += draw(cands, args.per_stratum, f"source:{src}")
# A stratum can be smaller than --per-stratum (round 48: only 2 warning-free OCR questions exist in dev, because the
# warning system flags almost all OCR output). The shortfall is filled from one extra stratum declared up front with
# --fill-stratum NAME=REGEX (text-layer only), so the targeted total stays 8 x per-stratum; the plan records both.
if args.fill_stratum:
    name, rx = args.fill_stratum.split("=", 1)
    shortfall = 8 * args.per_stratum - len(plan["targeted"])
    cands = [c for c in pool if re.search(rx, c.get("text_for_fill", "")) and c["source"] == "text-layer"]
    plan["pool_sizes"][f"fill:{name}"] = len(cands)
    plan["shortfall_filled"] = {"stratum": name, "regex": rx, "n": max(0, shortfall)}
    if shortfall > 0:
        plan["targeted"] += draw(cands, shortfall, f"fill:{name}")
for i, item in enumerate(plan["representative"] + plan["targeted"]):
    item["id"] = f"{args.id_prefix}{i:03d}"
    item.pop("text_for_fill", None)  # the plan holds no exam text
plan["counts"] = {"representative": len(plan["representative"]), "targeted": len(plan["targeted"]),
                  "by_stratum": dict(collections.Counter(x["stratum"] for x in plan["targeted"])),
                  "formulas_in_sample": sum(x["formulas"] for x in plan["representative"] + plan["targeted"]),
                  "by_source": dict(collections.Counter(x["source"] for x in plan["representative"] + plan["targeted"]))}
json.dump(plan, open(args.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in plan.items() if k in ("seed", "pool_warning_free_formula_questions", "pool_sizes", "counts")}, ensure_ascii=False, indent=1))
if args.render:
    items = [{"id": x["id"], "rel": x["rel"], "section": x["section"], "number": x["number"]} for x in plan["representative"] + plan["targeted"]]
    tmp = os.path.join(args.render, "_items.json")
    os.makedirs(args.render, exist_ok=True)
    json.dump(items, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    subprocess.run([sys.executable, "-I", os.path.join(os.path.dirname(__file__), "review_pages.py"), "--results", args.results, "--split", args.split,
                    "--items", tmp, "--out", args.render, "--dpi", "60"], check=False)

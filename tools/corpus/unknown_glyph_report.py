"""Root-cause report for glyphs that end as U+FFFD (round 50-B). Input: the JSON files written by
window.__unknownGlyphs (tools/corpus/glyph_dump.js), one per dev paper. Local only; dev papers only.

Usage: python -I unknown_glyph_report.py <dir of inventory json> [--out report.json]

Each distinct (font, raw label, glyph, size) is one entry with an occurrence count. Categories (first match wins):
  no_ink            the glyph renders nothing in its embedded font (no evidence to recover)
  not_loaded        rendering failed (font face not loaded)
  label_bad         the PDF's ToUnicode label is missing, private-use or outside the math repertoire
  label_ok          a plausible label exists but the shape disagreed (recognition conflict)
and, independently, shape facts against candidates rendered from Cambria Math:
  small             size < 0.85 x the paper's median glyph size (script-size variant)
  near_unique       best candidate bitmap distance <= 0.12 and margin to the second >= 0.05
  ambiguous         best <= 0.20 but margin < 0.05
  far               best > 0.20 (shape absent from the candidate set: tall variants, pieces, other fonts)
"""
import argparse, collections, glob, json, os, re, statistics, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("dir")
ap.add_argument("--out")
args = ap.parse_args()
PLAUSIBLE = re.compile("^[!-ɏ̀-Ͽ -⯿\U0001D400-\U0001D7FF]")
rows = []
for f in sorted(glob.glob(os.path.join(args.dir, "*.json"))):
    data = json.load(open(f, encoding="utf-8"))
    if not isinstance(data, list):
        continue
    sizes = [e["size"] for e in data]
    median = statistics.median(sizes) if sizes else 0
    for e in data:
        e["paper"] = os.path.basename(f)[:-5]
        e["median_size"] = median
        rows.append(e)


def label_kind(raw):
    if not raw or not raw.strip():
        return "empty"
    if re.match("^[-�\u0000-\u001f]", raw):
        return "private_use"
    return "plausible" if PLAUSIBLE.match(raw) else "non_math_script"


def shape_kind(e):
    t = e.get("top3") or []
    if not e.get("sig"):
        return "no_ink"
    if len(t) < 2:
        return "far"
    best, second = t[0][1], t[1][1]
    if best <= 0.12 and second - best >= 0.05:
        return "near_unique"
    if best <= 0.20:
        return "ambiguous"
    return "far"


report = {"distinct": len(rows), "occurrences": sum(e["count"] for e in rows), "papers": len({e["paper"] for e in rows})}
by = lambda fn: dict(collections.Counter({k: 0 for k in []}) + collections.Counter(fn_e for fn_e in []))
tally = collections.defaultdict(collections.Counter)
for e in rows:
    lk = label_kind(e["raw"])
    sk = shape_kind(e)
    small = e["size"] < 0.85 * e["median_size"]
    font = re.sub(r"[,-].*$", "", e["font"]) or "?"
    w = e["count"]
    tally["label"][lk] += w
    tally["shape"][sk] += w
    tally["size"]["small" if small else "normal"] += w
    tally["font"][font] += w
    tally["label x shape"][f"{lk} / {sk}"] += w
    if sk == "near_unique":
        tally["near_unique best candidate"][e["top3"][0][0]] += w
    if sk == "ambiguous":
        tally["ambiguous pair"][f"{e['top3'][0][0]}|{e['top3'][1][0]}"] += w
for k, v in tally.items():
    report[k] = dict(v.most_common(25))
print(json.dumps(report, ensure_ascii=False, indent=1))
if args.out:
    json.dump({"report": report, "rows": rows}, open(args.out, "w", encoding="utf-8"), ensure_ascii=False)

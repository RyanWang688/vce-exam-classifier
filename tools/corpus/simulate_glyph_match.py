"""Offline simulation of glyph matching on the unknown-glyph inventory (round 50-B). Reads the reference tables
straight from index.html and re-implements matchGlyph's scoring, so a matching policy can be measured on all
inventory entries before the browser code is changed. Local only, dev inventory only.

Usage: python -I simulate_glyph_match.py <inventory report json from unknown_glyph_report.py --out> [--extra refs.txt]
"""
import argparse, collections, json, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("inventory")
ap.add_argument("--extra", help="extra Cambria Math reference lines (ch hex top bottom left width), appended to CAMBRIA")
args = ap.parse_args()
html = open("index.html", encoding="utf-8").read()


def table(name):
    m = re.search(r"const " + name + r" = (?:parseGlyphTable\()?`(.*?)`", html, re.S)
    out = []
    for line in m.group(1).split("\n"):
        parts = line.split(" ")
        if len(parts) < 6:
            continue
        ch, hx, top, bottom, left, width = parts[:6]
        bits = [int(b) for d in hx for b in bin(int(d, 16))[2:].zfill(4)]
        out.append({"ch": ch, "bits": bits, "top": int(top) / 100, "bottom": int(bottom) / 100, "left": int(left) / 100, "width": int(width) / 100})
    return out


SYMBOL, CAMBRIA, TIMES = table("SYMBOL_GLYPHS"), table("CAMBRIA_GLYPHS"), table("TIMES_REFS")
if args.extra:
    for line in open(args.extra, encoding="utf-8"):
        p = line.rstrip("\n").split(" ")
        if len(p) >= 6:
            CAMBRIA.append({"ch": p[0], "bits": [int(b) for d in p[1] for b in bin(int(d, 16))[2:].zfill(4)],
                            "top": int(p[2]) / 100, "bottom": int(p[3]) / 100, "left": int(p[4]) / 100, "width": int(p[5]) / 100})
UNKNOWN = "�"


def match(sig, refs, relaxed=False):
    scored = []
    for r in refs:
        d = sum(a != b for a, b in zip(r["bits"], sig["bits"])) / 144
        shape = abs(r["top"] - sig["top"]) + abs(r["bottom"] - sig["bottom"]) + abs(r["width"] - sig["width"]) + abs(r["left"] - sig["left"]) * 0.5
        scored.append((d if relaxed else d + shape * 0.7, r["ch"]))
    scored.sort()
    (b, bc), (n, nc) = scored[0], scored[1]
    if relaxed:
        return bc if b <= 0.17 and n - b >= 0.05 else UNKNOWN, scored[:3]
    if b > 0.25 or (b > 0.16 and n - b < 0.12) or (b > 0.13 and n - b < 0.06) or n - b < 0.03:
        return UNKNOWN, scored[:3]
    return bc, scored[:3]


def family(font):
    if re.search("Cambria", font, re.I):
        return "cambria"
    if re.search("Symbol|Euclid|MT$|Extra", font, re.I):
        return "symbol"
    if re.search("Times|Roman|Gen_Times|Palatino|Garamond|^F\\d+$", font, re.I):
        return "times"
    return "other"


rows = json.load(open(args.inventory, encoding="utf-8"))["rows"]
result = collections.Counter()
by_family = collections.defaultdict(collections.Counter)
picks = collections.defaultdict(collections.Counter)
for e in rows:
    if not e.get("sig"):
        result["no_ink"] += e["count"]
        continue
    hx, top, bottom, left, width = e["sig"]
    sig = {"bits": [int(b) for d in hx for b in bin(int(d, 16))[2:].zfill(4)], "top": top, "bottom": bottom, "left": left, "width": width}
    fam = family(e["font"])
    refs = {"cambria": CAMBRIA, "symbol": SYMBOL, "times": TIMES + SYMBOL, "other": TIMES + SYMBOL}[fam]
    ch, top3 = match(sig, refs)
    how = "strict"
    if ch == UNKNOWN:
        ch, top3 = match(sig, refs, True)
        how = "relaxed"
    if ch == UNKNOWN:
        how = "still_unknown"
    by_family[fam][how] += e["count"]
    if ch != UNKNOWN:
        picks[fam][ch] += e["count"]
print(json.dumps({"by_family": {k: dict(v) for k, v in by_family.items()}, "no_ink": result["no_ink"],
                  "picks": {k: dict(v.most_common(40)) for k, v in picks.items()}}, ensure_ascii=False, indent=1))

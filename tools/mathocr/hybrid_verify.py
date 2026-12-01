"""Hybrid recognition prototype (experiment, dev only): verify a visual LaTeX candidate against the native PDF glyphs
of the same region. No candidate is trusted on its own:
  - native glyphs say reliably WHICH symbols are on the page (when the font decodes), not how they are arranged;
  - the visual recogniser (Pix2Text MFR) gives a 2D structure but can invent or drop symbols;
  - agreement between the two is evidence, not proof; disagreement is kept as a conflict with both payloads.

Usage: python -I tools/mathocr/hybrid_verify.py --gt <reference json> --pred route=<pred.json> [...] --out <report.json>
Per item and route the decision is one of
  accept_verified   the symbol inventory of the candidate equals the native glyph inventory of the region
  conflict          inventories differ: both payloads and the differing symbols are kept, nothing is chosen
  visual_only       the region has no usable native glyphs (scan, or a font whose characters do not decode)
  no_candidate      the route produced nothing for this item
The report scores each decision class with the frozen scorer, so the value of verification is measured:
how many correct candidates it keeps (coverage) and how many wrong ones it stops (error capture).
"""
import argparse, json, os, re, sys, unicodedata
from collections import Counter

import pdfplumber

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score_formulas import score, tokens, SCORER_VERSION

GREEK = {"\\alpha": "α", "\\beta": "β", "\\gamma": "γ", "\\delta": "δ", "\\theta": "θ", "\\lambda": "λ", "\\mu": "μ",
         "\\pi": "π", "\\sigma": "σ", "\\phi": "φ", "\\omega": "ω", "\\varepsilon": "ε", "\\epsilon": "ε"}
OPS = {"+": "+", "-": "-", "=": "=", "<": "<", ">": ">", "\\le": "≤", "\\leq": "≤", "\\ge": "≥", "\\geq": "≥",
       "\\in": "∈", "\\times": "×", "\\cdot": "·", "\\int": "∫", "\\oint": "∮", "\\sum": "∑", "\\cap": "∩", "\\cup": "∪",
       "\\to": "→", "\\pm": "±", "\\infty": "∞", "\\prime": "′", "\\sim": "~", "|": "|", ",": ",", ".": ".", "/": "/"}
NATIVE_MAP = {"−": "-", "–": "-", "′": "′", "'": "′", "−": "-", "≤": "≤", "≥": "≥", "∈": "∈", "×": "×",
              "∫": "∫", "π": "π", "θ": "θ", "∩": "∩", "→": "→", "~": "~", "∼": "~", "|": "|", "/": "/", "·": "·",
              "⋅": "·", "+": "+", "=": "=", "<": "<", ">": ">", ",": ",", ".": ".", "±": "±"}
# function names are spelled with letters on the page ("cis", "cos", "Pr"): count their letters
WORD_COMMANDS = {"\\sin", "\\cos", "\\tan", "\\log", "\\ln", "\\exp", "\\Pr", "\\Im", "\\Re", "\\Arg"}


def inventory_from_latex(tex):
    inv = Counter()
    for t in tokens(tex):
        if re.fullmatch(r"[0-9A-Za-z]", t):
            inv[t] += 1
        elif t in GREEK:
            inv[GREEK[t]] += 1
        elif t in OPS:
            inv[OPS[t]] += 1
        elif t in WORD_COMMANDS:
            for ch in t[1:]:
                inv[ch] += 1
    return inv


def symbol_of(x):
    if re.fullmatch(r"[0-9A-Za-z]", x):
        return x
    if x in NATIVE_MAP:
        return NATIVE_MAP[x]
    if x in GREEK.values():
        return x
    return None


def inventory_from_glyphs(chars):
    """Symbols present as characters, plus which of them are set small (scripts). Undecodable characters
    (private-use / unassigned) count against the region only when they are text-sized: tall ones are delimiter
    pieces (big brackets, braces) drawn from extension fonts and carry no symbol identity."""
    sizes = sorted(c["bottom"] - c["top"] for c in chars if symbol_of(unicodedata.normalize("NFKC", c["text"])[:1] or " "))
    median = sizes[len(sizes) // 2] if sizes else None
    inv, small, undecoded = Counter(), Counter(), 0
    for c in chars:
        ch = unicodedata.normalize("NFKC", c["text"])
        height = c["bottom"] - c["top"]
        for x in ch:
            sym = symbol_of(x)
            if sym:
                inv[sym] += 1
                if median and height < 0.8 * median:
                    small[sym] += 1
            elif (unicodedata.category(x) in ("Co", "Cn") or x == "�") and (not median or height <= 1.3 * median):
                undecoded += 1
    return inv, small, undecoded


def scripted_from_latex(tex):
    """Symbols the candidate places in a superscript or subscript."""
    out, depth, stack = Counter(), 0, []
    toks = tokens(tex)
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in ("^", "_") and i + 1 < len(toks) and toks[i + 1] == "{":
            stack.append(True)
            depth += 1
            i += 2
            continue
        if t == "{":
            stack.append(False)
        elif t == "}":
            if stack and stack.pop():
                depth -= 1
        elif depth and re.fullmatch(r"[0-9A-Za-z]", t):
            out[t] += 1
        i += 1
    return out


# punctuation and bars are drawn as paths in many PDFs, and a sentence's punctuation can touch a formula:
# compare only symbols that are reliably present as characters on both sides
# ∫ and √ are often drawn as paths, so they are compared only when the region has them as characters.
IGNORED = {",", ".", "|", "~", "′", "/"}
DRAWN = {"∫", "∮", "∑"}


def compare(a, b):
    ignore = IGNORED | (set() if any(k in a for k in DRAWN) else DRAWN)
    a = Counter({k: v for k, v in a.items() if k not in ignore})
    b = Counter({k: v for k, v in b.items() if k not in ignore})
    return a == b, dict(a - b), dict(b - a)


ap = argparse.ArgumentParser()
ap.add_argument("--gt", required=True)
ap.add_argument("--pred", action="append", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--pad", type=float, default=3.0, help="points added around the reference box when reading glyphs")
args = ap.parse_args()
gt = json.load(open(args.gt, encoding="utf-8"))
adjudicated = gt.get("adjudication", {})  # item -> route -> {"correct": bool, "reason": str}
k = 72 / gt["box_dpi"]
native = {}
for item, src in gt["sources"].items():
    info = gt["papers"][src["paper"]]
    path = os.path.join(gt["roots"][info["base"]], src["paper"])
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[src["page"] - 1]
        x0, y0, x1, y1 = [v * k for v in src["box"]]
        chars = [c for c in page.chars if c["x0"] >= x0 - args.pad and c["x1"] <= x1 + args.pad and c["top"] >= y0 - args.pad and c["bottom"] <= y1 + args.pad]
    inv, small, undecoded = inventory_from_glyphs(chars)
    native[item] = {"inventory": inv, "small": small, "undecoded": undecoded, "chars": len(chars)}

report = {"scorer_version": SCORER_VERSION, "routes": {}}
for spec in args.pred:
    name, path = spec.split("=", 1)
    raw = json.load(open(path, encoding="utf-8"))
    preds = {kk.replace(".png", ""): (v["latex"] if isinstance(v, dict) else v) for kk, v in raw.get("predictions", raw).items()}
    rows = []
    for item, ref in gt["items"].items():
        pred = preds.get(item) or ""
        nat = native[item]
        usable = nat["chars"] > 0 and nat["undecoded"] == 0
        if not pred.strip():
            decision, missing, extra = "no_candidate", {}, {}
        elif not usable:
            decision, missing, extra = "visual_only", {}, {}
        else:
            same, missing, extra = compare(nat["inventory"], inventory_from_latex(pred))
            # 2D evidence: a symbol the candidate puts in a script must be set small on the page
            unsupported = dict(scripted_from_latex(pred) - nat["small"])
            if unsupported:
                extra = {**extra, **{f"script:{k}": v for k, v in unsupported.items()}}
            decision = "accept_verified" if same and not unsupported else "conflict"
        s = score(ref, pred)
        adj = adjudicated.get(item, {}).get(name)
        truth = adj["correct"] if adj else bool(s.get("norm_exact"))
        rows.append({"item": item, "correct_adjudicated": truth, "adjudication": adj["reason"] if adj else None, "decision": decision, "native_chars": nat["chars"], "native_undecoded": nat["undecoded"],
                     "missing_from_candidate": missing, "extra_in_candidate": extra,
                     "norm_exact": bool(s.get("norm_exact")), "severe": bool(s.get("severe")), "local_failure": s["local_failure"],
                     "candidate": pred})
    by = {}
    for r in rows:
        b = by.setdefault(r["decision"], {"n": 0, "norm_exact": 0, "severe": 0})
        b["n"] += 1
        b["norm_exact"] += r["norm_exact"]
        b["severe"] += r["severe"]
        b["correct_adjudicated"] = b.get("correct_adjudicated", 0) + r["correct_adjudicated"]
    # correctness = frozen scorer, overridden only by an explicit human adjudication recorded in the reference
    correct = [r for r in rows if r["correct_adjudicated"]]
    wrong = [r for r in rows if not r["correct_adjudicated"] and not r["local_failure"]]
    summary = {
        "items": len(rows), "decisions": by,
        "correct_candidates": len(correct), "correct_accepted": sum(r["decision"] == "accept_verified" for r in correct),
        "wrong_candidates": len(wrong), "wrong_stopped_by_conflict": sum(r["decision"] == "conflict" for r in wrong),
        "wrong_accepted": sum(r["decision"] == "accept_verified" for r in wrong),
        "wrong_accepted_items": [r["item"] for r in wrong if r["decision"] == "accept_verified"],
        "correct_flagged_items": [r["item"] for r in correct if r["decision"] == "conflict"],
    }
    report["routes"][name] = {"summary": summary, "rows": rows}
    print(name, json.dumps(summary, ensure_ascii=False))
json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

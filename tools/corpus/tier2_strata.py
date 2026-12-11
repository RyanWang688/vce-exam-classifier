"""P8 tier 2: stratified risk sample across publisher, era, math font, route and math structure (dev only).

    python -I -X utf8 tools/corpus/tier2_strata.py <reference snapshot dir> <fixtures dir> <out.json>

Reference snapshot = a frozen full run (base104) whose dev results describe each paper's route and math content.
Fixtures dir = tmp-fixtures (holds the `corpus` / `nested` junctions) for reading each PDF's font resources.

Every paper gets attributes; the sampler then covers every stratum with a minimum number of papers (greedy, the
paper that fills the most still-open strata first; ties broken by a seeded hash of the sha, never by correctness).
Dev only: val / holdout / blind papers are never described or sampled. The 13 papers behind the frozen 61 questions
are excluded (tier 1 already pins them with regression cases; tier 2 is meant to look elsewhere).

Writes a split-format file (papers with rel, sha, base, set) that headless-run.mjs can run directly, plus the
attributes and a coverage table. No exam text is written: only file names, hashes and counts.
"""
from __future__ import annotations

import collections
import hashlib
import json
import re
import sys
from pathlib import Path

SEED = "p8-tier2-2026-12-12"
SPLIT = Path(__file__).resolve().parent / "split-2026-12-01-v4.json"
VERDICTS = Path("D:/workshop/vce-evidence/titan-recovered-2026-12-10/vecaudit/verdicts-base99.json")
CAP_TOTAL = 96
FAMILY_CAP = 2  # papers per (publisher, year)
NEED = {"publisher": 2, "era": 10, "font": 4, "route": 8, "math": 8, "era_font": 1}

MATH = {
    "matrix": r"\\begin\{(?:[pbvBV]?matrix|array)\}",
    "piecewise": r"\\begin\{cases\}|\\left\\\{",
    "vector": r"\\overrightarrow|\\vec\{|\\underset\{\\sim\}|\\utilde|\\tilde\{",
    "integral": r"\\int",
    "sqrt": r"\\sqrt",
    "sum_lim": r"\\sum|\\lim|\\prod",
    "nested_script": r"[\^_]\{[^{}]*(?:\{[^{}]*\}[^{}]*)*[\^_]|\^\{[^}]*\\frac",
    "frac": r"\\frac\{",
}
MATH_MIN = {"frac": 20, "integral": 3, "sqrt": 3, "sum_lim": 2, "matrix": 1, "piecewise": 1, "vector": 2, "nested_script": 2}


def font_class(pdf: Path) -> str:
    try:
        from pdfminer.pdfdocument import PDFDocument
        from pdfminer.pdfpage import PDFPage
        from pdfminer.pdfparser import PDFParser
        from pdfminer.pdftypes import resolve1
    except ImportError:
        return "unknown"
    names = set()
    try:
        with open(pdf, "rb") as fh:
            doc = PDFDocument(PDFParser(fh))
            for i, page in enumerate(PDFPage.create_pages(doc)):
                if i >= 12:
                    break
                fonts = resolve1((page.resources or {}).get("Font")) or {}
                for ref in fonts.values():
                    f = resolve1(ref) or {}
                    base = resolve1(f.get("BaseFont"))
                    if base is not None:
                        names.add(str(getattr(base, "name", base)).split("+")[-1].lower())
    except Exception:
        return "unreadable"
    j = " ".join(names)
    if re.search(r"\bcm(mi|sy|ex|r)\d|lmmath|lmroman", j):
        return "latex_cm"
    if "cambriamath" in j.replace(" ", "") or "cambria math" in j:
        return "cambria_math"
    if re.search(r"times[a-z-]*(,|-)?(bold)?italic|timesnewromanps-(bold)?italicmt|timesnewroman,(bold)?italic", j):
        return "times_italic"
    if re.search(r"symbol|mtextra|mt extra|mathematicalpi|euclid", j):
        return "symbol_mtextra"
    if not names:
        return "no_text_fonts"
    if "italic" in j or "oblique" in j:
        return "other_italic"
    return "no_math_italic"


def full_text(q: dict) -> str:
    return "\n".join([q.get("text") or ""] + [p.get("text") or "" for p in q.get("sub_parts") or []])


def main(argv: list[str]) -> int:
    ref, fixtures, out = Path(argv[0]), Path(argv[1]), Path(argv[2])
    split = json.loads(SPLIT.read_text(encoding="utf-8"))
    audit = {r["rel"] for r in json.loads(VERDICTS.read_text(encoding="utf-8"))["rows"]} if VERDICTS.exists() else set()
    results = {}
    for f in ref.glob("*.result.json"):
        r = json.loads(f.read_text(encoding="utf-8"))
        results[r["rel"]] = (r, f.with_name(f.name.replace(".result.json", ".bank.json")))
    papers, excluded = [], collections.Counter()
    for p in split["papers"]:
        if p.get("set") != "dev":
            continue
        if p["rel"] in audit:
            excluded["audit_61"] += 1
            continue
        if p["rel"] not in results:
            excluded["not_in_reference"] += 1
            continue
        r, bank = results[p["rel"]]
        if r.get("error") or not r.get("n") or not bank.exists():
            excluded["no_questions"] += 1
            continue
        text = "\n".join(full_text(q) for q in json.loads(bank.read_text(encoding="utf-8")).get("questions") or [])
        ext = Path(p["rel"]).suffix.lower()
        stages = (r.get("ocr") or {}).get("stages") or {}
        route = "word" if ext in (".docx", ".doc") else "ocr" if any(v.get("calls") for v in stages.values()) else "vector"
        font = "word" if ext in (".docx", ".doc") else font_class(fixtures / p.get("base", "corpus") / p["rel"])
        math = sorted(k for k, pat in MATH.items() if len(re.findall(pat, text)) >= MATH_MIN[k])
        papers.append({"rel": p["rel"], "sha": p["sha"], "base": p.get("base", "corpus"), "set": "dev",
                       "publisher": p.get("publisher") or "?", "year": p.get("year"), "era": p.get("era") or "?",
                       "font": font, "route": route, "math": math, "questions": r["n"]})

    def strata(x):
        s = [("publisher", x["publisher"]), ("era", x["era"]), ("font", x["font"]), ("route", x["route"]),
             ("era_font", f"{x['era']}|{x['font']}")]
        return s + [("math", m) for m in x["math"]]

    pop = collections.Counter(s for x in papers for s in strata(x))
    # large publishers carry more of the corpus, so they get proportionally more papers (one per 12, at least NEED)
    need = {s: min(max(NEED[s[0]], -(-n // 12) if s[0] == "publisher" else 0), n) for s, n in pop.items()}
    rank = lambda x: hashlib.sha256(f"{SEED}|{x['sha']}".encode()).hexdigest()
    chosen, have, fam = [], collections.Counter(), collections.Counter()
    pool = sorted(papers, key=rank)
    while len(chosen) < CAP_TOTAL:
        open_ = {s for s in need if have[s] < need[s]}
        if not open_:
            break
        best = max((x for x in pool if fam[(x["publisher"], x["year"])] < FAMILY_CAP),
                   key=lambda x: (len(open_ & set(strata(x))), -pool.index(x)), default=None)
        if best is None or not (open_ & set(strata(best))):
            break
        chosen.append(best)
        pool.remove(best)
        fam[(best["publisher"], best["year"])] += 1
        have.update(strata(best))
    unmet = {f"{k}={v}": [have[(k, v)], need[(k, v)]] for (k, v) in need if have[(k, v)] < need[(k, v)]}
    coverage = {}
    for (k, v), n in sorted(pop.items()):
        coverage.setdefault(k, {})[v] = {"population": n, "sampled": have[(k, v)], "required": need[(k, v)]}
    doc = {
        "frozen": True, "version": "tier2-v1", "created": "2026-12-12", "seed": SEED,
        "note": "P8 tier 2 stratified risk sample (dev only). Pre-registered: do not edit, add a new version instead.",
        "reference_snapshot": ref.name, "rules": {"cap_total": CAP_TOTAL, "family_cap": FAMILY_CAP, "need": NEED,
                                                   "math_patterns": MATH, "math_min_per_paper": MATH_MIN},
        "population": {"dev_papers_described": len(papers), "excluded": dict(excluded)},
        "counts": {"papers": len(chosen), "questions": sum(x["questions"] for x in chosen)},
        "unmet": unmet, "coverage": coverage,
        "papers": sorted(chosen, key=lambda x: x["rel"]),
    }
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"described": len(papers), "excluded": dict(excluded), "sampled": len(chosen),
                      "questions": doc["counts"]["questions"], "unmet": unmet}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))

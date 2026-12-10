"""Whole-question diff between two frozen snapshots (ATLAS III P2).

    python tools/corpus/whole_question_diff.py D:/workshop/vce-bank/base103 D:/workshop/vce-bank/base104 OUT_PREFIX

Compares every question as a whole (stem + all sub-parts), not only the lines that changed, and puts each change into
one of four kinds. Nothing here decides that a question is right: that needs the original page. It decides which
changes are risky enough that a page check must come first, and it finds new severe errors in questions that were
already wrong (the "zero right→wrong" statistic cannot see those).

Kinds (a question gets every kind that applies; `severity` is the worst):
  symbol      the glyph multiset (letters, digits, operators; LaTeX commands removed) changed
  structure   counts of fractions, scripts, radicals, integrals, environments or lines changed
  loss        glyphs disappeared overall (net loss), or the question lost >15% of its glyphs
  severe      new garbage that is wrong whatever the page says: new U+FFFD, a dash run inside a script (^{--),
              two numbers with nothing between them inside a script (^{1\\ 3}: a lost slash),
              empty \\frac / script arguments, unbalanced braces, a new math line with a single glyph,
              a structure count dropping to zero

Only dev papers are listed. Val / holdout / blind papers are counted, never shown (split v4 `set`).
"""
from __future__ import annotations

import collections
import difflib
import json
import re
import sys
from pathlib import Path

SPLIT = Path(__file__).resolve().parent / "split-2026-12-01-v4.json"
STRUCT = {
    "frac": r"\\frac\{", "sup": r"\^\{", "sub": r"_\{", "sqrt": r"\\sqrt", "int": r"\\int", "sum": r"\\sum",
    "env": r"\\begin\{", "left": r"\\left", "vec": r"\\overrightarrow|\\vec\{", "bar": r"\\overline",
}
CMD = re.compile(r"\\(?:displaystyle|mathrm|mathbf|operatorname|text|left|right|quad|qquad|begin|end|frac|sqrt|displaystyle)\b|\\[,;:! ]")
NAMED = re.compile(r"\\([a-zA-Z]+)")


def full(q: dict) -> str:
    parts = [q.get("text") or ""]
    for p in q.get("sub_parts") or []:
        parts.append(f"[{p.get('label')}] {p.get('text') or ''}")
    return "\n".join(parts)


def glyphs(t: str) -> collections.Counter:
    t = re.sub(r"\\(?:begin|end)\{[^{}]*\}", " ", t)
    t = CMD.sub(" ", t)
    t = NAMED.sub(lambda m: "\\" + m.group(1) + " ", t)  # keep named symbols (\pi, \le, ...) as one token each
    toks = re.findall(r"\\[a-zA-Z]+|[^\s{}()\[\]\\^_&$]", t)
    return collections.Counter(toks)


def structure(t: str) -> collections.Counter:
    c = collections.Counter({k: len(re.findall(v, t)) for k, v in STRUCT.items()})
    c["lines"] = t.count("\n") + 1
    return c


def severe_signals(t: str) -> collections.Counter:
    s = collections.Counter()
    s["fffd"] = t.count("\ufffd")
    s["dash_script"] = len(re.findall(r"[\^_]\{\s*-{2,}|[\^_]\{[^{}]*--", t))
    # two numbers side by side inside a script with nothing between them: an operator (usually the slash of a slanted
    # fraction) was lost, e.g. (x-1)^{1\ 3} for (x-1)^{1/3}
    s["spaced_numbers_script"] = len(re.findall(r"[\^_]\{[^{}]*\d(?:\\ |\s)+\d", t))
    s["empty_arg"] = len(re.findall(r"\\frac\{\s*\}|\\frac\{[^{}]*\}\{\s*\}|[\^_]\{\s*\}", t))
    # a script holding only an operator (e^{-}): the body of the exponent was lost
    s["operator_only_script"] = len(re.findall(r"[\^_]\{\s*[-+−=]\s*\}", t))
    depth, bad = 0, 0
    for ch in re.sub(r"\\[{}]", "", t):
        depth += ch == "{"
        depth -= ch == "}"
        bad += depth < 0
        depth = max(depth, 0)
    s["unbalanced"] = bad + depth
    lone = 0
    for line in t.split("\n"):
        m = re.fullmatch(r"\s*\\\((?:\\displaystyle\s*)?(.*?)\\\)\s*", line)
        if m and len(glyphs(m.group(1))) == 1 and sum(glyphs(m.group(1)).values()) <= 2:
            lone += 1
    s["lone_math_line"] = lone
    return s


def classify(old: str, new: str) -> dict:
    go, gn = glyphs(old), glyphs(new)
    so, sn = structure(old), structure(new)
    vo, vn = severe_signals(old), severe_signals(new)
    lost = go - gn
    gained = gn - go
    kinds = []
    if lost or gained:
        kinds.append("symbol")
    sdiff = {k: sn[k] - so[k] for k in set(so) | set(sn) if sn[k] != so[k]}
    if sdiff:
        kinds.append("structure")
    n_old, n_new = sum(go.values()), sum(gn.values())
    if n_new < n_old or (n_old and (n_old - n_new) / n_old > 0.15):
        kinds.append("loss")
    new_severe = {k: vn[k] - vo[k] for k in vn if vn[k] > vo[k]}
    for k, v in STRUCT.items():
        if so[k] and not sn[k]:
            new_severe[f"{k}_vanished"] = so[k]
    if new_severe:
        kinds.append("severe")
    fixed_severe = {k: vo[k] - vn[k] for k in vo if vo[k] > vn[k]}
    severity = "severe" if "severe" in kinds else "loss" if "loss" in kinds else "structure" if "structure" in kinds else "symbol" if kinds else "same"
    return {"kinds": kinds, "severity": severity, "glyphs_lost": dict(lost), "glyphs_gained": dict(gained),
            "structure_delta": sdiff, "new_severe": new_severe, "severe_removed": fixed_severe,
            "glyph_count": [n_old, n_new]}


def load(snap: Path) -> dict:
    out = {}
    for f in sorted(snap.glob("*.result.json")):
        bf = f.with_name(f.name.replace(".result.json", ".bank.json"))
        if not bf.exists():
            continue
        rel = json.loads(f.read_text(encoding="utf-8")).get("rel")
        seen = collections.Counter()
        for q in json.loads(bf.read_text(encoding="utf-8")).get("questions") or []:
            k = (q.get("section") or "", str(q.get("question_number")))
            seen[k] += 1
            out[(rel, *k, seen[k])] = q
    return out


def main(argv: list[str]) -> int:
    a_dir, b_dir, prefix = Path(argv[0]), Path(argv[1]), argv[2]
    sets = {p["rel"]: p.get("set") for p in json.loads(SPLIT.read_text(encoding="utf-8"))["papers"]}
    A, B = load(a_dir), load(b_dir)
    rows, counts = [], collections.Counter()
    for key in sorted(set(A) | set(B), key=lambda k: tuple(str(x) for x in k)):
        rel = key[0]
        s = sets.get(rel, "?")
        if key not in A or key not in B:
            counts[f"{s}:{'added' if key not in A else 'removed'}"] += 1
            if s == "dev":
                rows.append({"rel": rel, "section": key[1], "number": key[2], "occ": key[3], "severity": "added" if key not in A else "removed"})
            continue
        ta, tb = full(A[key]), full(B[key])
        if ta == tb:
            continue
        c = classify(ta, tb)
        counts[f"{s}:{c['severity']}"] += 1
        if s != "dev":
            continue  # sealed / validation sets are counted only
        diff = [l for l in difflib.unified_diff(ta.splitlines(), tb.splitlines(), lineterm="", n=0) if not l.startswith(("---", "+++", "@@"))]
        rows.append({"rel": rel, "section": key[1], "number": key[2], "occ": key[3], "page": B[key].get("page"), **c, "diff": diff})
    order = {"severe": 0, "removed": 1, "added": 2, "loss": 3, "structure": 4, "symbol": 5}
    rows.sort(key=lambda r: (order.get(r["severity"], 9), r["rel"], r["section"], r["number"]))
    Path(prefix + ".json").write_text(json.dumps({"old": str(a_dir), "new": str(b_dir), "counts": counts, "dev": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# 全题差分 {a_dir.name} → {b_dir.name}", "", "| 集合:级别 | 题数 |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in sorted(counts.items())]
    md.append("")
    for r in rows:
        md.append(f"## [{r['severity']}] {r['rel']} | {r['section']} Q{r['number']}#{r['occ']} p{r.get('page')}")
        if "kinds" in r:
            md.append(f"kinds={r['kinds']} lost={r['glyphs_lost']} gained={r['glyphs_gained']} struct={r['structure_delta']} new_severe={r['new_severe']} fixed={r['severe_removed']}")
            md += ["```"] + [l[:300] for l in r["diff"]] + ["```"]
    Path(prefix + ".md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps(counts, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))

"""Formula scorer v2 (frozen 2026-12-02): one reference, one rule set, for every recognition route.

Usage: python -I tools/mathocr/score_formulas.py --gt <reference json> --route name=<pred.json> [...] [--out report.json]
       python -I tools/mathocr/test_scorer.py     (adversarial tests; must pass before any scoring is used)
pred.json: {"predictions": {"<item>[.png]": {"latex": "..."}}} or {item: latex}. Missing items are failures, not skips.

Levels reported separately (never folded into one number):
  raw_exact         identical after removing whitespace only
  norm_exact        identical token sequences after normalising EQUIVALENT spellings only (\\cfrac=\\frac,
                    \\left( = (, \\underset{a}{\\overset{b}{\\int}} = \\int_{a}^{b}, \\left[\\begin{matrix} = bmatrix,
                    x^2 = x^{2}, _ before ^, spacing commands, \\mathrm{}, aligned wrapper of a single line).
                    Matrix row / column separators, limits, minus signs, bracket scope and fractions are kept.
  structure_equal   same token sequence once digits -> D and letters -> L: the 2D structure is right even if a symbol is not
  token_accuracy    1 - edit distance / reference length over the ordered token sequences (not a multiset)
  severe            the ORDERED sequence of digits, operators (+ - * / ±), relations (= < > ≤ ≥ ≠ ∈ ∉ ⊂) and set
                    operators differs: the mathematics changed (wrong number, sign, relation or limit order)
  local_failure     no output / empty output
Semantic equivalence (a different but equal expression) is NOT assessed here: it needs a CAS and is left to the
mathematical semantic engine. An expression that parses or evaluates is not thereby faithful to the source.
"""
import argparse, json, re, sys

SCORER_VERSION = "2.1"  # 2.1: pure grouping braces are not meaningful (found on the screening set, see docs)
# word spacing commands need a non-letter after them; symbol ones (\, \: \; \! and "\ ") do not, but "\ " must not be
# the second half of a row separator "\\ ".
NORMALISE_SPACING = r"\\(?:quad|qquad)(?![a-zA-Z])|\\[,:;!]|(?<!\\)\\ "
SIZE_COMMANDS = r"\\(?:big|Big|bigg|Bigg)[lrm]?(?![a-zA-Z])"


def _strip_wrappers(t):
    t = re.sub(r"\\(?:displaystyle|textstyle|limits|nolimits)(?![a-zA-Z])", "", t)
    for cmd in ("mathrm", "mathit", "mathbf", "boldsymbol", "operatorname", "text", "textit", "textbf", "mathsf"):
        t = re.sub(r"\\" + cmd + r"\s*\{([^{}]*)\}", r"\1", t)
    return t


def normalise(tex):
    t = tex or ""
    t = _strip_wrappers(t)
    t = re.sub(r"\\[cdt]frac(?![a-zA-Z])", r"\\frac", t)
    t = re.sub(SIZE_COMMANDS, "", t)
    t = re.sub(NORMALISE_SPACING, " ", t)
    t = re.sub(r"\\substack\s*\{", "{", t)
    # aligned wrapper around a single line only (a real multi-line alignment keeps its rows)
    m = re.fullmatch(r"\s*\\begin\{aligned\}(.*)\\end\{aligned\}\s*", t, re.S)
    if m:
        inner = re.sub(r"\\\\\s*$", "", m.group(1).strip())
        if "\\\\" not in inner:
            t = inner.replace("&", "")
    # limits written over / under the operator
    t = re.sub(r"\\underset\s*\{([^{}]*)\}\s*\{\s*\\overset\s*\{([^{}]*)\}\s*\{\s*(\\int|\\sum|\\prod)\s*\}\s*\}", r"\3_{\1}^{\2}", t)
    t = re.sub(r"\\overset\s*\{([^{}]*)\}\s*\{\s*\\underset\s*\{([^{}]*)\}\s*\{\s*(\\int|\\sum|\\prod)\s*\}\s*\}", r"\3_{\2}^{\1}", t)
    # \left[\begin{matrix} ... \end{matrix}\right] == bmatrix ; ( ) -> pmatrix ; | | -> vmatrix
    for left, right, env in (("\\[", "\\]", "bmatrix"), ("\\(", "\\)", "pmatrix"), ("\\|", "\\|", "vmatrix")):
        t = re.sub(r"\\left\s*" + left + r"\s*\\begin\{matrix\}(.*?)\\end\{matrix\}\s*\\right\s*" + right,
                   lambda mm: "\\begin{" + env + "}" + mm.group(1) + "\\end{" + env + "}", t, flags=re.S)
    t = re.sub(r"\\\\\s*(\\end\{[pbv]?matrix\})", r"\1", t)  # trailing row separator
    t = re.sub(r"\\left\s*\.|\\right\s*\.", "", t)  # invisible delimiters
    t = re.sub(r"\\(left|right)(?![a-zA-Z])", "", t)
    t = re.sub(r"\{\s*\}", "", t)
    return t


TOKEN = re.compile(r"\\begin\{[a-z]+\}|\\end\{[a-z]+\}|\\[a-zA-Z]+|\\\\|\\[{}|,;:!]|[0-9]|[A-Za-z]|\S")


def _brace_single(toks):
    """x^2 -> x^{2}: _ and ^ arguments always braced so x^2 and x^{2} compare equal."""
    out, i = [], 0
    while i < len(toks):
        tok = toks[i]
        out.append(tok)
        if tok in ("^", "_") and i + 1 < len(toks) and toks[i + 1] != "{":
            out += ["{", toks[i + 1], "}"]
            i += 2
            continue
        i += 1
    return out


def _group_end(toks, i):
    depth = 0
    for j in range(i, len(toks)):
        depth += toks[j] == "{"
        depth -= toks[j] == "}"
        if depth == 0:
            return j
    return len(toks) - 1


def _sub_before_sup(toks):
    """a^{b}_{c} -> a_{c}^{b} (same meaning, one order)"""
    t = list(toks)
    i = 0
    while i < len(t):
        if t[i] == "^" and i + 1 < len(t) and t[i + 1] == "{":
            e1 = _group_end(t, i + 1)
            if e1 + 2 < len(t) and t[e1 + 1] == "_" and t[e1 + 2] == "{":
                e2 = _group_end(t, e1 + 2)
                t = t[:i] + t[e1 + 1:e2 + 1] + t[i:e1 + 1] + t[e2 + 1:]
        i += 1
    return t


ARG_COMMANDS = {"\\frac", "\\sqrt", "\\overset", "\\underset", "\\overline", "\\underline", "\\vec", "\\hat", "\\bar",
                "\\tilde", "\\overrightarrow", "\\binom", "\\mathbb", "\\mathcal", "\\stackrel"}
TWO_ARGS = {"\\frac", "\\overset", "\\underset", "\\binom", "\\stackrel"}


def _drop_grouping(toks):
    """Remove pure grouping braces ({0.5} in a matrix cell, {a^2-b^2} as a whole denominator's inner group):
    a brace group is kept only when it is the argument of ^, _ or a command that takes arguments."""
    keep = [True] * len(toks)
    args_pending = []  # remaining argument counts for commands whose arguments are being read
    i = 0
    stack = []
    while i < len(toks):
        t = toks[i]
        if t == "{":
            prev = toks[i - 1] if i else None
            is_arg = prev in ("^", "_") or prev in ARG_COMMANDS or (prev == "}" and stack_prev_command(toks, i))
            stack.append(is_arg)
            if not is_arg:
                keep[i] = False
        elif t == "}":
            is_arg = stack.pop() if stack else True
            if not is_arg:
                keep[i] = False
        i += 1
    return [t for t, k in zip(toks, keep) if k]


def stack_prev_command(toks, i):
    """True when the '{' at i is the second argument of a two-argument command (\\frac{a}{b})."""
    depth = 0
    for j in range(i - 1, -1, -1):
        depth += toks[j] == "}"
        depth -= toks[j] == "{"
        if depth == 0:
            return j > 0 and toks[j - 1] in TWO_ARGS
    return False


def tokens(tex):
    return _drop_grouping(_sub_before_sup(_brace_single(TOKEN.findall(normalise(tex)))))


CRITICAL = re.compile(r"^(?:[0-9]|[+\-*/=<>]|\\(?:pm|mp|times|cdot|div|le|leq|ge|geq|ne|neq|in|notin|subset|subseteq|setminus|cup|cap|infty))$")


def critical(toks):
    return [x for x in toks if CRITICAL.match(x)]


def skeleton(toks):
    return ["D" if re.fullmatch(r"[0-9]", x) else "L" if re.fullmatch(r"[A-Za-z]", x) else x for x in toks]


def edit(a, b):
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
        prev = cur
    return prev[len(b)]


def score(ref, pred):
    if pred is None or not str(pred).strip():
        return {"local_failure": True}
    rt, pt = tokens(ref), tokens(pred)
    return {"local_failure": False,
            "raw_exact": re.sub(r"\s+", "", ref) == re.sub(r"\s+", "", pred),
            "norm_exact": rt == pt,
            "structure_equal": skeleton(rt) == skeleton(pt),
            "token_accuracy": round(max(0.0, 1 - edit(pt, rt) / max(1, len(rt))), 4),
            "severe": critical(rt) != critical(pt)}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--gt", required=True)
    ap.add_argument("--route", action="append", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()
    gt = json.load(open(args.gt, encoding="utf-8"))
    items = gt["items"]
    groups = gt.get("groups", {})  # item -> group (question) for clustered reporting
    report = {"scorer_version": SCORER_VERSION, "items": len(items), "routes": {}}
    for spec in args.route:
        name, path = spec.split("=", 1)
        raw = json.load(open(path, encoding="utf-8"))
        preds = raw.get("predictions", raw)
        preds = {k.replace(".png", ""): (v["latex"] if isinstance(v, dict) else v) for k, v in preds.items()}
        rows = [dict(item=k, group=groups.get(k, k.split("_")[0]), pred=preds.get(k), **score(ref, preds.get(k))) for k, ref in items.items()]
        n = len(rows)
        ok = [r for r in rows if not r["local_failure"]]
        summary = {"n": n, "local_failure": n - len(ok),
                   **{k: sum(bool(r.get(k)) for r in ok) for k in ("raw_exact", "norm_exact", "structure_equal", "severe")},
                   "mean_token_accuracy": round(sum(r["token_accuracy"] for r in ok) / max(1, len(ok)), 4),
                   "groups": len({r["group"] for r in rows}),
                   "groups_with_severe": len({r["group"] for r in rows if r.get("severe")})}
        report["routes"][name] = {"summary": summary, "rows": rows}
        print(f"{name}: " + ", ".join(f"{k} {v}" for k, v in summary.items()))
    if args.out:
        json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

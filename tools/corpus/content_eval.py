"""Content metrics measured against the original files, independent of the pipeline's own reading.

Usage: python -I content_eval.py --results <run dir> --split <split json> --set val --corpus <dir> [--nested <dir>]
           --commit <commit> [--label <name>] [--history docs/eval/history.json] [--report docs/eval/x.md] [--limit N]

Reference = the original file read by a different tool (pdfplumber for PDFs with a text layer, python-docx /
OMML for Word). No annotation and no pipeline output is used as reference. Exam text never leaves this
machine: only aggregate numbers are written to the report and history.

1. Crop completeness (text-layer PDFs): every text-layer word on the question pages, between the first
   question's top and the last question's end, must fall inside exactly one question crop. Lines that repeat
   on most pages (headers / footers), answer lines, and generic exam furniture (section titles,
   "continued", "END OF SECTION", "working space", blank-page notes) are not content. Reports the share
   of content words covered, the share covered by two crops (overlap), and the share of questions whose
   crops leave no content word uncovered right after them.
2. Prose CER / WER (text-layer PDFs and Word): question text (stem + parts, LaTeX removed) against the
   original, comparing words of 3+ letters only (minus function names and structure words), because the text layer of a PDF does not encode formula
   layout. Each question's words are aligned to the span of the original they match; CER / WER are edit
   distances over that span. Scans are excluded (needs hand transcription; reported as unverified).
3. Formula structure match (Word only): every OMML formula of the original is converted to a canonical
   structure (fractions, powers, roots, delimiters, operators); every \\( \\) / \\[ \\] formula of the result is
   converted the same way from LaTeX. Share of result formulas whose structure equals the aligned original
   formula. This is structural equality, not full semantic equivalence (which needs a CAS; unverified).
"""
import argparse, collections, datetime, difflib, json, os, re, statistics, sys, zipfile

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--set", default="val")
ap.add_argument("--corpus", required=True)
ap.add_argument("--nested")
ap.add_argument("--commit", required=True)
ap.add_argument("--label", default="")
ap.add_argument("--history")
ap.add_argument("--report")
ap.add_argument("--limit", type=int)
ap.add_argument("--per-paper", help="write per-paper metrics {rel: {crop, text, formula}} to this json (numbers only)")
ap.add_argument("--scan-cache", default=os.path.join(os.path.dirname(__file__), "..", "..", "tmp-fixtures", "scan-cache.json"))
args = ap.parse_args()

split = json.load(open(args.split, encoding="utf-8"))
papers = [p for p in split["papers"] if p["set"] in args.set.split(",")]
if args.limit:
    papers = papers[: args.limit]
roots = {"corpus": args.corpus, "nested": args.nested or ""}
scan_cache = json.load(open(args.scan_cache, encoding="utf-8")) if os.path.exists(args.scan_cache) else {}


# ---------- edit distance (numpy, row-vectorised) ----------
def levenshtein(a, b):
    if not a:
        return len(b)
    if not b:
        return len(a)
    vocab = {}
    ia = np.array([vocab.setdefault(x, len(vocab)) for x in a])
    ib = np.array([vocab.setdefault(x, len(vocab)) for x in b])
    prev = np.arange(len(ib) + 1)
    idx = np.arange(len(ib) + 1)
    for i, ca in enumerate(ia, 1):
        cur = np.empty_like(prev)
        cur[0] = i
        cur[1:] = np.minimum(prev[1:] + 1, prev[:-1] + (ib != ca))
        cur = np.minimum.accumulate(cur - idx) + idx  # insertions within the row
        prev = cur
    return int(prev[-1])


# ---------- text normalisation ----------
LATEX_SEG = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]", re.S)


# Words that are formula content in the original but LaTeX in the result, or structure the pipeline turns
# into fields (marks, question headings). Dropped on both sides so they are not counted as text errors.
NOT_PROSE = {"sin", "cos", "tan", "sec", "csc", "cot", "log", "exp", "cis", "arcsin", "arccos", "arctan", "max", "min",
             "lim", "det", "mod", "var", "pr", "mark", "marks", "question", "questions", "total"}


def words_of(text):
    return [w for w in (x.lower() for x in re.findall(r"[A-Za-z]{3,}", text or "")) if w not in NOT_PROSE]


def prose_words(text):
    return words_of(LATEX_SEG.sub(" ", text or ""))


FURNITURE = re.compile(r"(?i)^(section\s+[a-d1-4]\b.*|.*\bcontinued\b.*|end of (section|question|examination).*|.*working space.*|"
                       r"this page (is|has been) (intentionally )?(left )?blank.*|instructions.*|turn over.*|question \d+ \(continued\).*|"
                       r"answer all questions.*|.*decimal approximation.*|.*more than one mark is available.*|.*instruction to use calculus.*|"
                       r"(or )?(anti-?)?derivative or anti-?derivative\.?|or anti-?derivative\.?|.*diagrams in this (book|booklet|paper).*|.*exact (value|answer) must be given.*|"
                       r"(otherwise )?specified\.?|.*copyright.*|.*©.*|questions?|"
                       r"unless otherwise (specified|indicated|stated).*|.*decimal answer will not be accepted.*|.*not drawn to scale.*|"
                       r".*acceleration due to gravity.*|m ?/ ?s ?[–-]?2,?|must|"
                       r".*answers? (must|should) be given.*|.*working must be shown.*|.*continues? (over|on the next) page.*|"
                       r".*this page is (intentionally )?(left )?blank.*|write your responses in english.*|.*an answer is required to a question.*)$")
COMPACT_FURNITURE = ("endofsection", "endofquestion", "endofexamination", "continuesoverpage", "continuesonthenextpage",
                     "answerallquestions", "unlessotherwise", "inquestionswheremorethanonemark", "taketheacceleration",
                     "thispageisblank", "writeyourresponsesinenglish", "adecimal", "workingspace")
# Pages that are formula sheets, answer sheets or blank pages are not question content.
NON_QUESTION_PAGE = re.compile(r"(?i)formula sheet|^\s*[a-z ]*formulas\s*$|multiple[- ]choice answer sheet|answer sheet")


def is_rule_line(text):
    t = text.replace(" ", "")
    return len(t) >= 6 and len(set(t) - set("_.…-–")) == 0


# ---------- PDFs ----------
def pdf_lines(path):
    import pdfplumber
    pages = []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            # Vertical margin labels ("Do not write in this area", "NHT") come out one letter per line: drop the outer
            # 4% of the page width, and below any line made only of single characters.
            words = [w for w in words if 0.04 * page.width < (w["x0"] + w["x1"]) / 2 < 0.96 * page.width]
            lines = collections.defaultdict(list)
            for w in words:
                lines[round(w["top"] / 3)].append(w)
            rows = []
            for key in sorted(lines):
                ws = sorted(lines[key], key=lambda w: w["x0"])
                text = " ".join(w["text"] for w in ws)
                rows.append({"text": text, "top": min(w["top"] for w in ws) / page.height,
                             "bottom": max(w["bottom"] for w in ws) / page.height, "words": ws, "h": page.height})
            pages.append((number, rows))
    # headers / footers: same text on at least 40% of pages, compared with digits removed and spaces collapsed,
    # so "2021 SPECMATH EXAM 2 4" (even page) and "5 2021 SPECMATH EXAM 2" (odd page) are the same header.
    # Word set (2+ letters, digits dropped): also matches headers whose section letter or word order changes per page.
    header_key = lambda text: " ".join(sorted(set(re.findall(r"[a-z]{2,}", text.lower()))))
    sig = collections.Counter()
    for _, rows in pages:
        for r in {header_key(r["text"]) for r in rows}:
            sig[r] += 1
    repeated = {s for s, c in sig.items() if s and len(pages) >= 4 and c >= 0.4 * len(pages)}
    # Method m3 (round 45 audit): headers and page numbers are only removed in the top / bottom 10% of the page.
    # Without the band, "Question 3", "1 mark", axis labels ("19", "–5") and single symbols ("π") were dropped
    # as headers / page numbers / margin letters, which hid real crop errors.
    for _, rows in pages:
        # a sheet title is a short line ("Formula sheet"), not an instruction that mentions the formula sheet
        sheet = any(NON_QUESTION_PAGE.search(r["text"]) and len(r["text"].split()) <= 6 for r in rows[:4])
        for r in rows:
            band = r["top"] < 0.10 or r["bottom"] > 0.90
            structural = re.match(r"(?i)^\s*(question\s*\d+|\(?\d+\s*marks?\)?|total\s*\d+\s*marks?|\d+(?:\s*\+\s*\d+)+\s*=\s*\d+\s*marks?)", r["text"]) is not None
            key = header_key(r["text"])
            plain = re.sub(r"^[^A-Za-z0-9(]+", "", r["text"]).strip()  # bullets and stray marks before instructions
            # every letter doubled ("ssiihhtt"): a rotated watermark
            doubled = lambda t: len(t) >= 4 and len(t) % 2 == 0 and t[::2] == t[1::2]
            # a rotated watermark gives one or two doubled tokens per line; overprinted bold text doubles a whole sentence
            watermark = len(r["text"].split()) <= 2 and all(doubled(t.strip(".")) for t in r["text"].split())
            page_number = band and re.fullmatch(r"-?\s*\d{1,3}\s*-?", plain) is not None
            # some text layers have no spaces ("CONTINUESOVERPAGE"): also compare a letters-only form
            compact = re.sub(r"[^a-z]", "", plain.lower())
            spaceless = len(compact) >= 8 and compact.startswith(COMPACT_FURNITURE)
            header = band and key in repeated and not structural
            r["content"] = not (sheet or watermark or page_number or spaceless or header or is_rule_line(r["text"]) or FURNITURE.match(plain))
    return pages


def crop_metrics(pages, questions):
    regions = collections.defaultdict(list)
    for qi, q in enumerate(questions):
        for reg in ((q.get("crop") or {}).get("regions") or []):
            if reg.get("page") is not None and reg.get("cutBottom") is not None:
                regions[reg["page"]].append((reg["topRatio"] or 0, reg["cutBottom"], qi, bool(reg.get("shared"))))
    if not regions:
        return None
    first_page = min(regions)
    first_top = min(r[0] for r in regions[first_page])
    last_page = max(regions)
    last_bottom = max(r[1] for r in regions[last_page])
    total = covered = double = 0
    gap_after = set()
    for number, rows in pages:
        if number < first_page or number > last_page:
            continue
        for r in rows:
            if not r["content"]:
                continue
            mid = (r["top"] + r["bottom"]) / 2
            if (number == first_page and mid < first_top) or (number == last_page and mid > last_bottom):
                continue
            hits = [reg for reg in regions.get(number, []) if reg[0] - 0.004 <= mid <= reg[1] + 0.004]
            n = len(r["words"])
            total += n
            if hits:
                covered += n
                if len({h[2] for h in hits if not h[3]}) >= 2:
                    double += n
            else:
                before = [reg for reg in regions.get(number, []) if reg[1] < mid]
                owner = max(before, key=lambda reg: reg[1])[2] if before else None
                if owner is None:  # top of a page: belongs to the last question that started earlier
                    earlier = [reg for p in regions if p < number for reg in regions[p]]
                    owner = max(earlier, key=lambda reg: (reg[2]))[2] if earlier else 0
                gap_after.add(owner)
    return {"words": total, "covered": covered, "double": double, "questions": len(questions),
            "complete_questions": len(questions) - len(gap_after)}


def substring_distance(a, b):
    """Edit distance from a to the best-matching substring of b (free start and end in b)."""
    if not a:
        return 0
    if not b:
        return len(a)
    vocab = {}
    ia = np.array([vocab.setdefault(x, len(vocab)) for x in a])
    ib = np.array([vocab.setdefault(x, len(vocab)) for x in b])
    prev = np.zeros(len(ib) + 1, dtype=np.int64)
    idx = np.arange(len(ib) + 1)
    for i, ca in enumerate(ia, 1):
        cur = np.empty_like(prev)
        cur[0] = i
        cur[1:] = np.minimum(prev[1:] + 1, prev[:-1] + (ib != ca))
        cur = np.minimum.accumulate(cur - idx) + idx
        prev = cur
    return int(prev.min())


def text_metrics(ref_words, questions):
    """Each question's prose words against the best-matching stretch of the original.

    The stretch is found around the longest exact match (so a stray common word elsewhere cannot widen
    it), then the edit distance is taken to the best substring of that window. Errors are counted per
    word / character of the result, so WER here = (substitutions + insertions + deletions) / result words.
    """
    w_err = w_n = c_err = c_n = 0
    count = 0
    for q in questions:
        pred = prose_words("\n".join([q.get("text") or ""] + [p.get("text") or "" for p in q.get("sub_parts") or []]))
        if len(pred) < 3:
            continue
        count += 1
        sm = difflib.SequenceMatcher(None, pred, ref_words, autojunk=False)
        m = sm.find_longest_match(0, len(pred), 0, len(ref_words))
        if m.size < 2:
            w_err += len(pred); w_n += len(pred)
            chars = len(" ".join(pred)); c_err += chars; c_n += chars
            continue
        slack = max(10, len(pred) // 4)
        lo = max(0, m.b - m.a - slack)
        hi = min(len(ref_words), m.b + (len(pred) - m.a) + slack)
        window = ref_words[lo:hi]
        w_err += substring_distance(pred, window); w_n += len(pred)
        pc = " ".join(pred)
        c_err += substring_distance(list(pc), list(" ".join(window))); c_n += len(pc)
    return {"w_err": w_err, "w_n": w_n, "c_err": c_err, "c_n": c_n, "q": count}


# ---------- Word ----------
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SYMBOLS = {"−": "-", "–": "-", "×": "*", "·": "*", "⋅": "*", "∙": "*", "′": "'", "’": "'", "≤": "<=", "≥": ">=", "≠": "!=", "→": "->",
           "∞": "inf", "ϵ": "epsilon", "∖": "\\", "∘": "circ", "∼": "~", "π": "pi", "θ": "theta", "α": "alpha", "β": "beta", "λ": "lambda", "μ": "mu", "σ": "sigma",
           "∈": "in", "∪": "cup", "∩": "cap", "∫": "int", "∑": "sum", "Δ": "Delta", "δ": "delta", "ε": "epsilon",
           "φ": "phi", "ϕ": "phi", "ω": "omega", "°": "^(circ)", "±": "+-", "≈": "~", "⇒": "=>", "∴": "therefore", "⁡": ""}


def canon_chars(text):
    out = []
    for ch in text:
        if ch.isspace() or ch in "​  ":
            continue
        out.append(SYMBOLS.get(ch, ch))
    return "".join(out)


def omml(node):
    tag = node.tag.replace(M, "m:").replace(W, "w:")
    kids = list(node)
    sub = lambda name: next((k for k in kids if k.tag == M + name), None)
    seq = lambda el: "".join(omml(k) for k in el) if el is not None else ""
    if tag in ("m:r",):
        return canon_chars("".join(t.text or "" for t in node.iter(M + "t")))
    if tag == "m:f":
        return f"frac({seq(sub('num'))},{seq(sub('den'))})"
    if tag == "m:sSup":
        return f"{seq(sub('e'))}^({seq(sub('sup'))})"
    if tag == "m:sSub":
        return f"{seq(sub('e'))}_({seq(sub('sub'))})"
    if tag == "m:sSubSup":
        return f"{seq(sub('e'))}_({seq(sub('sub'))})^({seq(sub('sup'))})"
    if tag == "m:rad":
        deg = seq(sub("deg"))
        return f"sqrt[{deg}]({seq(sub('e'))})" if deg else f"sqrt({seq(sub('e'))})"
    if tag == "m:d":
        pr = sub("dPr")
        get = lambda name, default: next((c.get(M + "val") for c in (pr if pr is not None else []) if c.tag == M + name), default)
        beg, end, sep = get("begChr", "("), get("endChr", ")"), get("sepChr", "|")
        parts = [seq(e) for e in kids if e.tag == M + "e"]
        return canon_chars(beg or "") + canon_chars(sep).join(parts) + canon_chars(end or "")
    if tag == "m:nary":
        pr = sub("naryPr")
        ch = next((c.get(M + "val") for c in (pr if pr is not None else []) if c.tag == M + "chr"), "∫")
        lo, hi = seq(sub("sub")), seq(sub("sup"))
        return canon_chars(ch) + (f"_({lo})" if lo else "") + (f"^({hi})" if hi else "") + seq(sub("e"))
    if tag == "m:func":
        return seq(sub("fName")) + seq(sub("e"))
    if tag in ("m:limLow", "m:limUpp"):
        return seq(sub("e")) + ("_(" if tag == "m:limLow" else "^(") + seq(sub("lim")) + ")"
    if tag.endswith("Pr") or tag == "w:rPr":
        return ""
    return "".join(omml(k) for k in kids)


def docx_reference(path):
    from lxml import etree
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    formulas = []
    for el in root.iter(M + "oMath"):
        if el.getparent() is not None and el.getparent().tag == M + "oMathPara" and False:
            continue
        formulas.append(omml(el))
    # prose: paragraph text with formulas removed
    words = []
    for para in root.iter(W + "p"):
        text = "".join(t.text or "" for t in para.iter(W + "t"))
        words += words_of(text)
    return [f for f in formulas if f], words


LATEX_MAP = {r"\pi": "pi", r"\theta": "theta", r"\alpha": "alpha", r"\beta": "beta", r"\lambda": "lambda", r"\mu": "mu",
             r"\sigma": "sigma", r"\infty": "inf", r"\times": "*", r"\cdot": "*", r"\le": "<=", r"\leq": "<=", r"\ge": ">=",
             r"\geq": ">=", r"\ne": "!=", r"\neq": "!=", r"\to": "->", r"\rightarrow": "->", r"\in": "in", r"\cup": "cup",
             r"\cap": "cap", r"\int": "int", r"\sum": "sum", r"\Delta": "Delta", r"\delta": "delta", r"\varepsilon": "epsilon",
             r"\epsilon": "epsilon", r"\phi": "phi", r"\varphi": "phi", r"\omega": "omega", r"\circ": "circ", r"\pm": "+-",
             r"\setminus": "\\", r"\backslash": "\\", r"\sim": "~", "\\\\": "",
             r"\approx": "~", r"\Rightarrow": "=>", r"\therefore": "therefore", r"\prime": "'", r"\{": "{", r"\}": "}",
             r"\%": "%", r"\,": "", r"\;": "", r"\!": "", r"\ ": "", r"\quad": "", r"\qquad": "", r"\left": "", r"\right": "",
             r"\displaystyle": "", r"\limits": "", r"\mid": "|", r"\vert": "|", r"\lvert": "|", r"\rvert": "|", r"\ldots": "...",
             r"\dots": "...", r"\cdots": "..."}
WRAPPERS = {r"\mathrm", r"\text", r"\operatorname", r"\mathbf", r"\boldsymbol", r"\mathit", r"\textbf", r"\textit", r"\mathbb", r"\bar", r"\overline", r"\vec", r"\hat", r"\mathop"}


def latex_canon(src):
    pos = 0

    def group():
        nonlocal pos
        while pos < len(src) and src[pos] == " ":
            pos += 1
        if pos >= len(src):
            return ""
        if src[pos] == "{":
            pos += 1
            out = body("}")
            pos += 1
            return out
        return token()

    def token():
        nonlocal pos
        ch = src[pos]
        if ch == "\\":
            m = re.match(r"\\([A-Za-z]+|.)", src[pos:])
            name = "\\" + m.group(1)
            pos += len(m.group(0))
            if name in (r"\frac", r"\dfrac", r"\tfrac"):
                a = group(); b = group()
                return f"frac({a},{b})"
            if name == r"\sqrt":
                deg = ""
                if pos < len(src) and src[pos] == "[":
                    end = src.index("]", pos)
                    deg = latex_canon(src[pos + 1:end]); pos = end + 1
                a = group()
                return f"sqrt[{deg}]({a})" if deg else f"sqrt({a})"
            if name in WRAPPERS:
                return group()
            if name in (r"\begin", r"\end"):
                group()  # environment name: layout only
                return ""
            if name == r"\underset":  # \underset{\sim}{r}: OMML writes it as a lower limit, r_(~)
                below = group()
                base = group()
                return f"{base}_({below})"
            if name in (r"\left", r"\right"):
                while pos < len(src) and src[pos] == " ":
                    pos += 1
                if pos < len(src) and src[pos] == ".":
                    pos += 1  # invisible delimiter
                return ""
            if name in LATEX_MAP:
                return LATEX_MAP[name]
            return name[1:]
        pos += 1
        if ch == "^":
            return "^(" + group() + ")"
        if ch == "_":
            return "_(" + group() + ")"
        if ch.isspace() or ch == "&":
            return ""
        return canon_chars(ch)

    def body(stop=None):
        nonlocal pos
        out = []
        while pos < len(src) and (stop is None or src[pos] != stop):
            if src[pos] == "{":
                out.append(group())
            else:
                out.append(token())
        return "".join(out)

    try:
        return body()
    except Exception:
        return "?" + re.sub(r"\s", "", src)


def formula_metrics(ref_formulas, questions):
    pred = []
    for q in questions:
        for text in [q.get("text") or ""] + [p.get("text") or "" for p in q.get("sub_parts") or []]:
            pred += [latex_canon(m.group(0)[2:-2]) for m in LATEX_SEG.finditer(text)]
    pred = [p for p in pred if p]
    sm = difflib.SequenceMatcher(None, pred, ref_formulas, autojunk=False)
    exact = sum(b.size for b in sm.get_matching_blocks())
    # pairs inside replaced blocks of equal length are aligned one-to-one but differ
    return {"pred": len(pred), "exact": exact}


# ---------- run ----------
rows = []
for p in papers:
    key = p["sha"][:12]
    bank_path = os.path.join(args.results, key + ".bank.json")
    if not os.path.exists(bank_path):
        continue
    bank = json.load(open(bank_path, encoding="utf-8"))
    questions = bank.get("questions") or []
    if not questions:
        continue
    path = os.path.join(roots.get(p["base"]) or os.path.join(os.path.dirname(args.corpus), p["base"]), p["rel"])
    row = {"rel": p["rel"], "publisher": p["publisher"], "format": p["format"], "era": p["era"],
           "scan": scan_cache.get(p["sha"], "unknown"), "input_type": p.get("input_type") or ("unsupported:sace" if p["publisher"] == "sace" else "vce")}
    try:
        if p["format"] == "pdf" and row["scan"] == "text":
            pages = pdf_lines(path)
            row["crop"] = crop_metrics(pages, questions)
            ref = [w for _, rows_ in pages for r in rows_ if r["content"] for w in words_of(r["text"])]
            row["text"] = text_metrics(ref, questions)
        elif p["format"] == "docx":
            formulas, ref = docx_reference(path)
            row["text"] = text_metrics(ref, questions)
            if formulas:  # Word files with MathType objects have no OMML to compare against
                row["formula"] = formula_metrics(formulas, questions)
    except Exception as e:
        row["error"] = str(e)[:200]
    rows.append(row)
    print(f"{p['rel']}: {json.dumps({k: row.get(k) for k in ('crop', 'text', 'formula', 'error') if row.get(k)}, ensure_ascii=False)}", file=sys.stderr)


def pct(a, b):
    return None if not b else round(100 * a / b, 1)


def summarise(items):
    crop = [r["crop"] for r in items if r.get("crop")]
    text = [r["text"] for r in items if r.get("text") and r["text"]["w_n"]]
    form = [r["formula"] for r in items if r.get("formula") and r["formula"]["pred"]]
    return {
        "papers": len(items),
        "crop_papers": len(crop),
        "crop_word_coverage": pct(sum(c["covered"] for c in crop), sum(c["words"] for c in crop)),
        "crop_overlap_words": pct(sum(c["double"] for c in crop), sum(c["words"] for c in crop)),
        "crop_complete_questions": pct(sum(c["complete_questions"] for c in crop), sum(c["questions"] for c in crop)),
        "text_papers": len(text), "text_questions": sum(t["q"] for t in text),
        "prose_wer": pct(sum(t["w_err"] for t in text), sum(t["w_n"] for t in text)),
        "prose_cer": pct(sum(t["c_err"] for t in text), sum(t["c_n"] for t in text)),
        "formula_papers": len(form), "formulas": sum(f["pred"] for f in form),
        "formula_structure_match": pct(sum(f["exact"] for f in form), sum(f["pred"] for f in form)),
    }


overall = summarise(rows)
overall_vce = summarise([r for r in rows if r["input_type"] == "vce"])
breakdowns = {}
for field in ("input_type", "publisher", "era", "format", "scan"):
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r[field]].append(r)
    breakdowns[field] = {k: summarise(v) for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))}
METHOD = "m3"  # m1 round 43; m2 headers by word set + furniture (round 45); m3 band-limited headers / page numbers after the manual audit
entry = {"date": datetime.date.today().isoformat(), "label": args.label, "kind": "content", "method": METHOD, "set": args.set,
         "commit": args.commit, "results": os.path.basename(os.path.normpath(args.results)),
         "split": os.path.basename(args.split), "overall": overall, "overall_vce": overall_vce, "breakdowns": breakdowns,
         "errors": [r["rel"] for r in rows if r.get("error")],
         "unverified": ["扫描件 CER/WER（需要人工转写）", "PDF 公式（文字层不含版式）", "公式完全语义等价（需要 CAS）", "图表提取完整性"]}

COLS = [("papers", "卷数"), ("crop_papers", "裁图可测"), ("crop_word_coverage", "裁图覆盖%"), ("crop_overlap_words", "重叠%"),
        ("crop_complete_questions", "裁图完整题%"), ("text_papers", "文字可测"), ("prose_wer", "正文WER%"), ("prose_cer", "正文CER%"),
        ("formula_papers", "公式可测"), ("formulas", "公式数"), ("formula_structure_match", "公式结构一致%")]


def table(title, data):
    lines = [f"### {title}", "", "| 分组 | " + " | ".join(c[1] for c in COLS) + " |", "|---|" + "---:|" * len(COLS)]
    for name, s in data.items():
        lines.append(f"| {name} | " + " | ".join("—" if s[c[0]] is None else str(s[c[0]]) for c in COLS) + " |")
    return "\n".join(lines)


md = [f"# 内容评估：{args.label or args.set}", "",
      f"- 日期：{entry['date']}；数据集：{args.set}（`{entry['split']}`）；代码版本：`{args.commit}`；结果目录：`{entry['results']}`",
      "- 参照物是原卷本身（pdfplumber 读 PDF 文字层、python-docx 读 Word 和 OMML 公式），不用标注、不用算法输出。方法见 `tools/corpus/content_eval.py` 开头。",
      "- 只比较 3 个字母以上的英文词，去掉 sin/log 等函数名和 mark/question 等结构词（PDF 文字层不含公式版式）。扫描件不测文字。",
      "", table("总体", {"全部输入": overall, "VCE 支持范围": overall_vce})]
for field, title in (("input_type", "按输入类型"), ("publisher", "按出版方"), ("era", "按年代"), ("format", "按文件格式"), ("scan", "按扫描情况")):
    md += ["", table(title, breakdowns[field])]
md += ["", "### 未验证", "", "、".join(entry["unverified"]) + "。", ""]
if entry["errors"]:
    md += ["读取出错的卷子：" + "、".join(entry["errors"]), ""]
text = "\n".join(md)
if args.per_paper:
    json.dump({r["rel"]: {k: r.get(k) for k in ("crop", "text", "formula", "error") if r.get(k)} for r in rows},
              open(args.per_paper, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
if args.report:
    open(args.report, "w", encoding="utf-8", newline="\n").write(text)
if args.history:
    history = json.load(open(args.history, encoding="utf-8")) if os.path.exists(args.history) else []
    history.append(entry)
    json.dump(history, open(args.history, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print(text)

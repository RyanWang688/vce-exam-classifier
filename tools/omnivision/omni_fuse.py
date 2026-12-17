"""OMNIVISION v1 fusion core (candidate, default off; charter section 15).

Inputs per scanned document (all local, produced by run_candidate.py --save-mid and omni_formula.py):
  A = MinerU 4.4.6 middle JSON (learned layout PP-DocLayoutV2 + MinerU2.5 VLM recogniser), blocks with page-normalised boxes
  B = PaddleOCR-VL official pipeline (PP-DocLayout + PaddleOCR-VL recogniser), parsing_res_list blocks with pixel boxes
  M = UniMERNet-small readings of every display-formula crop of A and B (independent formula recogniser)
  the original page images (rendered here) for the ink verifier V

Steps
  L  learned-layout cleaning: furniture = layout label header/footer/page number/aside *and* inside the page margin band;
     non-question titles (doc/paragraph titles that are not "Question N") close the open question, so formula sheets,
     answer sheets and section instructions are not glued to the last question (cross-page question reconstruction)
  S  question segmentation on each reader's cleaned block stream (same header/section rule as the scorer)
  V  ink verifier, model-free: each text block's glyph-ink count must be consistent with the number of glyphs its text
     would render to (phantom text in blank answer space / dropped text); every glyph-ink component of a question's
     region must be covered by a block of each reader (nothing dropped)
  F  fusion: a question is auto-accepted only if A and B agree as whole questions, every display formula agrees with M,
     and V passes for both readers. Otherwise it is output for review, with A's text unless V or M prefers B for a
     block. No voting: agreement of heterogeneous evidence is required for acceptance, never a majority.

Decision thresholds are set on RV1-dev and frozen (charter section 15) before RV1-val runs.
"""
import argparse, collections, json, math, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netguard  # noqa: E402,F401
from rv1_truth import HEAD, MARKS  # noqa: E402
from score_t1 import HEADWRAP, norm_text, alnum, grams  # noqa: E402

VERSION = 'omnivision-v1.0'
P = dict(  # frozen with the charter section 15 amendment; dev-calibrated
    margin=0.12,          # furniture labels count only inside the top 12 % / bottom 10 % band or the outer 7 % side band
    margin_bottom=0.10,
    side=0.07,
    agree_u=0.98, agree_t=0.95,   # A-B whole-question agreement (alnum multiset F1, trigram F1)
    eq_u=0.95, eq_t=0.90,         # display formula vs UniMERNet (multiset F1, trigram F1)
    ink_lo=0.45, ink_hi=2.2,      # glyph-ink / expected-glyph ratio band for a text block
    ink_min_expect=6,             # blocks expecting fewer glyphs are not ratio-tested (too noisy)
    phantom_max_ink=3,            # a block with >= 2 expected glyphs and <= this many glyph components is phantom text
    uncovered_max=4,              # glyph components in a question region outside every block of a reader
    dpi=150,
)

FURN_A = {'header', 'footer', 'page_number', 'aside_text', 'page_header', 'page_footer'}
TITLE_A = {'doc_title', 'paragraph_title', 'title'}
FIG_A = {'image', 'chart', 'figure'}
FURN_B = {'header', 'footer', 'number', 'aside_text', 'header_image', 'footer_image', 'page_number'}
TITLE_B = {'doc_title', 'paragraph_title'}
FIG_B = {'image', 'chart', 'figure', 'seal'}
EQ_B = {'display_formula', 'formula'}


# ---------------------------------------------------------------- readers -> uniform blocks
def _txt_a(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return ''.join(_txt_a(x) for x in c)
    if isinstance(c, dict):
        t = c.get('type', '')
        if t in ('image_body', 'table_body', 'chart_body'):
            return _txt_a(c.get('content', '')) if t == 'table_body' else ''
        s = _txt_a(c.get('content', ''))
        if t == 'equation_inline':
            return '$%s$' % s
        return s
    return ''


def blocks_a(mid):
    pages = []
    for p in mid['pages']:
        out = []
        for b in sorted(p['blocks'], key=lambda b: b.get('index', 0)):
            t = b['type']
            text = _txt_a(b.get('content'))
            if t == 'equation':
                text = '$$%s$$' % text
            kind = 'furn' if t in FURN_A else 'title' if t in TITLE_A else 'fig' if t in FIG_A else \
                'eq' if t == 'equation' else 'table' if t == 'table' else 'text'
            out.append({'r': 'A', 'label': t, 'kind': kind, 'bbox': list(b['bbox']), 'text': text, 'page': p['page_idx']})
        pages.append(out)
    return pages


def blocks_b(mid):
    pages = []
    for p in mid:
        W, H = p.get('width') or 1, p.get('height') or 1
        out = []
        for b in p['blocks']:
            t = b.get('block_label', '')
            x0, y0, x1, y1 = b.get('block_bbox', [0, 0, 0, 0])
            text = b.get('block_content', '') or ''
            if t in EQ_B and '$' not in text:
                text = '$$%s$$' % text.strip()
            kind = 'furn' if t in FURN_B else 'title' if t in TITLE_B else 'fig' if t in FIG_B else \
                'eq' if t in EQ_B else 'table' if t == 'table' else 'text'
            out.append({'r': 'B', 'label': t, 'kind': kind, 'bbox': [x0 / W, y0 / H, x1 / W, y1 / H], 'text': text,
                        'page': p['page']})
        pages.append(out)
    return pages


def in_margin(bb):
    x0, y0, x1, y1 = bb
    return y1 <= P['margin'] or y0 >= 1 - P['margin_bottom'] or x1 <= P['side'] or x0 >= 1 - P['side']


# ---------------------------------------------------------------- L + S: cleaning and segmentation
def head_of(text):
    """-> (number, header line, body text) if the block starts with a question header. Text after "Question N" and its
    marks on the header line is body text, not header."""
    first, _, after = text.strip().partition('\n')
    m = HEADWRAP.match(first)
    line = (m.group(1).replace('**', '') if m else norm_text(first)).strip()
    h = HEAD.match(line)
    if not h or re.search(r'contin|cont\W', line.lower()):
        return None
    # the body after the header is cut from the RAW line (normalisation would damage LaTeX in it)
    raw = re.match(r'^[\s*#]*Question\s+\d{1,2}\b[\s*]*(\(?\s*\d+\s*marks?\s*\)?)?[\s*]*', first, re.I)
    mk = MARKS.match(h.group(2).strip())
    head = 'Question %s' % h.group(1) + (' (%s marks)' % mk.group(1) if mk else '')
    rest_of_line = first[raw.end():] if raw else ''
    body = '\n'.join(x for x in (rest_of_line.strip(), after) if x.strip())
    return int(h.group(1)), head, body


def is_marks_line(text):
    t = norm_text(text).strip()
    return bool(t) and bool(MARKS.search(t)) and len(alnum(t)) <= 16


def single_column_order(blocks):
    """if no two content blocks sit side by side, reading order is top-to-bottom: sort by top edge (repairs reader
    order slips such as a question's first sentence emitted before its own header)"""
    body = [b for b in blocks if not (b['kind'] == 'furn' and in_margin(b['bbox']))]
    for i in range(len(body)):
        for j in range(i + 1, len(body)):
            a, b = body[i]['bbox'], body[j]['bbox']
            vo = min(a[3], b[3]) - max(a[1], b[1])
            if vo > 0.3 * min(a[3] - a[1], b[3] - b[1]) and (a[2] <= b[0] or b[2] <= a[0]):
                return blocks
    return sorted(blocks, key=lambda b: (b['bbox'][1], b['bbox'][0]))


def segment(pages):
    """-> ordered dict key -> {'head', 'marks', 'blocks': [...]}, plus list of dropped blocks"""
    qs, cur, sec, secq, dropped = collections.OrderedDict(), None, 0, set(), []
    for blocks in pages:
        blocks = single_column_order(blocks)
        heads = [b for b in blocks if b['kind'] in ('title', 'text') and head_of(b['text'])]
        titles = [b for b in blocks if b['kind'] == 'title' and not head_of(b['text']) and not is_marks_line(b['text'])]
        if titles and not heads:
            # learned layout marks this page as titled non-question material (formula sheet, answer sheet, section
            # cover): nothing on it belongs to a question, and the open question ends here
            dropped += blocks
            cur = None
            continue
        prev_head = False
        for b in blocks:
            if b['kind'] == 'furn':
                if b['label'] != 'aside_text' and is_marks_line(b['text']):
                    b = dict(b, kind='text')   # a marks line is question content whatever its layout label
                else:
                    dropped.append(b)          # page furniture
                    continue
            h = head_of(b['text']) if b['kind'] in ('title', 'text') else None
            if h and prev_head and b['kind'] == 'text':
                # header title immediately followed by a text block repeating a header: the title decides the number
                h = None
                b = dict(b, text=head_of(b['text'])[2])
            if h:
                n, line, rest = h
                if n == 1 and 1 in secq:
                    sec += 1; secq = set()
                secq.add(n)
                cur = '%d:%d' % (sec, n)
                mk = MARKS.search(line)
                q = qs.setdefault(cur, {'head': line, 'marks': int(mk.group(1)) if mk else None, 'blocks': []})
                if rest.strip():
                    q['blocks'].append(dict(b, text=rest))
                prev_head = not rest.strip()
                continue
            prev_head = False
            if b['kind'] == 'title' and not is_marks_line(b['text']) and cur is not None:
                cur = None  # a non-question title closes the question (formula sheet, section start, answer sheet)
                dropped.append(b)
                continue
            if cur is not None:
                qs[cur]['blocks'].append(b)
            else:
                dropped.append(b)
    return qs, dropped


def body_text(q):
    return '\n'.join(b['text'] for b in q['blocks'] if b['kind'] != 'fig' and b['text'].strip())


SUPSUB = str.maketrans('\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207a\u207b\u207c\u207d\u207e\u207f'
                       '\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089\u208a\u208b\u221e\u2212',
                       '0123456789+-=()n0123456789+-\u221e-')
ENV = re.compile(r'\\(?:begin|end)\s*\{(?:array|cases|aligned|align\*?|matrix|pmatrix|bmatrix|split|gathered)\}(?:\s*\{[lcr|\s]*\})?')


def canon(text):
    """reader-neutral form for comparing two readings: the same printed symbols written in different LaTeX dialects
    (cases vs array, \\le vs \\leq, unicode superscripts vs ^{...}) compare equal. Used only for A-B agreement."""
    t = (text or '').translate(SUPSUB).replace('\u221e', '\\infty ')
    t = ENV.sub(' ', t)
    t = re.sub(r'\\(le|ge)(?![a-zA-Z])', r'\\\1q', t)
    t = re.sub(r'\\(?:left|right|big|Big|bigg|Bigg)(?![a-zA-Z])', ' ', t)
    return alnum(t)


def sim(a, b):
    """alnum multiset F1 and trigram F1 of two normalised strings"""
    A, B = collections.Counter(a), collections.Counter(b)
    i = sum((A & B).values())
    u = 2 * i / max(1, sum(A.values()) + sum(B.values()))
    GA, GB = grams(a), grams(b)
    j = sum((GA & GB).values())
    t = 2 * j / max(1, sum(GA.values()) + sum(GB.values())) if (GA or GB) else (1.0 if a == b else 0.0)
    return u, t


# ---------------------------------------------------------------- V: ink verifier
GLYPH_TOK = re.compile(r'\\(frac|dfrac|tfrac|sqrt|int|sum|prod|lim|infty|pi|theta|alpha|beta|gamma|delta|lambda|mu|sigma|'
                       r'phi|omega|epsilon|varepsilon|rho|tau|psi|chi|eta|kappa|nu|xi|zeta|Delta|Sigma|Omega|Phi|Gamma|'
                       r'Lambda|Pi|Theta|in|notin|subset|cup|cap|cdot|times|div|pm|mp|leq|geq|le|ge|neq|ne|approx|to|'
                       r'rightarrow|leftarrow|Rightarrow|implies|forall|exists|partial|nabla|angle|circ|prime|overline|'
                       r'bar|hat|vec|dot|tilde|setminus|mid|vert|lfloor|rfloor|lceil|rceil|langle|rangle|ldots|cdots|'
                       r'dots|therefore|because|degree|sim|equiv|propto|perp|parallel|triangle|square)\b')
FLAT = set('-=_~\u2212\u2013\u2014')


def expected_glyphs(text):
    """glyph count the text would render to (characters are glyphs; LaTeX commands count their rendered symbols)"""
    t = re.sub(r'<[^>]+>', ' ', text or '')
    t = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', t)
    n = 0
    for m in GLYPH_TOK.finditer(t):
        n += 1
    t = re.sub(r'\\[A-Za-z]+', ' ', t)
    t = re.sub(r'[{}$^_&\\]', ' ', t)
    for ch in t:
        if ch.isspace() or ch in FLAT:
            continue
        n += 1
    return n


class Ink:
    """glyph-sized ink components of a rendered page (rules, boxes, axes and noise excluded)"""
    def __init__(self, pdf_bytes):
        import pypdfium2 as pdfium
        self.doc = pdfium.PdfDocument(pdf_bytes)
        self.cache = {}

    def page(self, i):
        if i in self.cache:
            return self.cache[i]
        import numpy as np, cv2
        g = np.asarray(self.doc[i].render(scale=P['dpi'] / 72, grayscale=True).to_pil().convert('L'))
        H, W = g.shape
        thr, _ = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        bw = (g < min(thr, 190)).astype('uint8')
        s = P['dpi'] / 150
        # remove ruled answer lines, boxes and axes (long horizontal / vertical runs) before looking for glyphs
        kh = cv2.getStructuringElement(cv2.MORPH_RECT, (int(25 * s), 1))
        kv = cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(25 * s)))
        lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, kh) | cv2.morphologyEx(bw, cv2.MORPH_OPEN, kv)
        bw = bw & (1 - lines)
        n, lab, st, cen = cv2.connectedComponentsWithStats(bw, 8)
        comps = []
        for k in range(1, n):
            x, y, w, h, a = st[k]
            if a < 6 * s * s or h > 70 * s or w > 70 * s:
                continue
            if h <= 3 * s and w >= 2 * h:   # flat: rule fragments, dashes, minus and equals bars
                continue
            if w <= 3 * s and h > 12 * s:
                continue
            comps.append(((x + w / 2) / W, (y + h / 2) / H))
        self.cache[i] = (W, H, comps)
        return self.cache[i]

    def count(self, i, bb):
        _, _, comps = self.page(i)
        x0, y0, x1, y1 = bb
        return sum(1 for cx, cy in comps if x0 <= cx <= x1 and y0 <= cy <= y1)


def block_check(ink, b):
    """-> None if consistent, else reason"""
    if b['kind'] not in ('text', 'eq', 'title') or not b['text'].strip():
        return None
    e = expected_glyphs(b['text'])
    g = ink.count(b['page'], b['bbox'])
    if e >= 2 and g <= P['phantom_max_ink'] and g < 0.5 * e:   # short labels like 'A.' read 1-2 components legitimately
        return 'phantom'
    if e >= P['ink_min_expect']:
        r = g / e
        if r < P['ink_lo']:
            return 'text-without-ink'
        if r > P['ink_hi']:
            return 'ink-without-text'
    return None


def duplicates(blocks):
    """pairs of text blocks of one reader on one page that repeat the same text in vertically overlapping boxes"""
    tb = [b for b in blocks if b['kind'] in ('text', 'eq') and len(alnum(b['text'])) >= 10]
    n = 0
    for i in range(len(tb)):
        for j in range(i + 1, len(tb)):
            a, b = tb[i], tb[j]
            if a['page'] != b['page'] or min(a['bbox'][3], b['bbox'][3]) - max(a['bbox'][1], b['bbox'][1]) <= 0:
                continue
            u, t = sim(alnum(a['text']), alnum(b['text']))
            if u >= 0.85 and t >= 0.7:
                n += 1
    return n


def region_uncovered(ink, q, own_all, other_all):
    """glyph components inside the question's vertical span (outside the side band: binding holes, edge marks) on each page that no block of this reader covers (any
    block of the reader on that page counts; furniture, figure and table boxes of the other reader count too)"""
    spans = collections.defaultdict(list)
    for b in q['blocks']:
        spans[b['page']].append(b['bbox'])
    n = 0
    for pg, bbs in spans.items():
        y0 = min(b[1] for b in bbs); y1 = max(b[3] for b in bbs)
        cover = [b['bbox'] for b in own_all.get(pg, [])] + \
                [b['bbox'] for b in other_all.get(pg, []) if b['kind'] in ('furn', 'fig', 'table')]
        _, _, comps = ink.page(pg)
        for cx, cy in comps:
            if P['side'] < cx < 1 - P['side'] and y0 <= cy <= y1 and not any(c[0] - .004 <= cx <= c[2] + .004 and c[1] - .004 <= cy <= c[3] + .004 for c in cover):
                n += 1
    return n


# ---------------------------------------------------------------- M: formula verification
def eq_ok(latex, mreads):
    """True if UniMERNet read the same formula (some crop of this block's formula)"""
    a = alnum(latex)
    if len(a) < 2:
        return True
    for m in mreads:
        u, t = sim(a, alnum(m))
        if u >= P['eq_u'] and t >= P['eq_t']:
            return True
    return False


# ---------------------------------------------------------------- D: disagreement localisation
CONTENT = ('text', 'eq', 'title', 'table')


def _inside(b, figs):
    cx, cy = (b['bbox'][0] + b['bbox'][2]) / 2, (b['bbox'][1] + b['bbox'][3]) / 2
    return any(f['page'] == b['page'] and f['bbox'][0] <= cx <= f['bbox'][2] and f['bbox'][1] <= cy <= f['bbox'][3] for f in figs)


def _touch(a, b):
    if a['page'] != b['page']:
        return False
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a['bbox'], b['bbox']
    ov = min(ay1, by1) - max(ay0, by0)
    return ov > 0.5 * min(ay1 - ay0, by1 - by0) and min(ax1, bx1) > max(ax0, bx0)


def regions(A, B):
    """pair the content blocks of one question from both readers into regions (connected components of same-page
    blocks overlapping vertically by half the shorter height and horizontally at all). Text either reader places
    inside a figure box is figure-internal text and takes no part. -> [(blocksA, blocksB)] in reading order"""
    figs = [b for b in (A['blocks'] if A else []) + (B['blocks'] if B else []) if b['kind'] == 'fig']
    nodes = [('A', b) for b in (A['blocks'] if A else []) if b['kind'] in CONTENT and not _inside(b, figs)] + \
            [('B', b) for b in (B['blocks'] if B else []) if b['kind'] in CONTENT and not _inside(b, figs)]
    par = list(range(len(nodes)))

    def f(x):
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            if nodes[i][0] != nodes[j][0] and _touch(nodes[i][1], nodes[j][1]):
                par[f(i)] = f(j)
    groups = collections.OrderedDict()
    for i, (r, b) in enumerate(nodes):
        groups.setdefault(f(i), ([], []))[0 if r == 'A' else 1].append(b)
    out = list(groups.values())
    out.sort(key=lambda g: min((b['page'], b['bbox'][1]) for b in g[0] + g[1]))
    return out


def region_box(g):
    bs = g[0] + g[1]
    return bs[0]['page'], [min(b['bbox'][0] for b in bs), min(b['bbox'][1] for b in bs),
                           max(b['bbox'][2] for b in bs), max(b['bbox'][3] for b in bs)]


def job_key(page, bbox):
    return '%d|%s' % (page, ','.join('%.4f' % v for v in bbox))


def agree(a, b):
    if not a and not b:
        return True
    u, t = sim(a, b)
    return u >= P['agree_u'] and t >= P['agree_t']


def eq_reads(formulas, side, b):
    return formulas.get('%s|%d|%s' % (side, b['page'], ','.join('%.4f' % v for v in b['bbox'])), [])


# ---------------------------------------------------------------- F: fuse one document
def fuse(midA, midB, pdf_bytes, formulas, local=None, jobs=None):
    """local: {job_key: text read by the third reader R on that region}; jobs: list to append regions needing R"""
    local = local or {}
    pa, pb = blocks_a(midA), blocks_b(midB)
    qa, _ = segment(pa)
    qb, _ = segment(pb)
    ink = Ink(pdf_bytes)
    both = collections.defaultdict(list)
    for bl in pa + pb:
        for b in bl:
            both[b['page']].append(b)
    keys = list(qa) + [k for k in qb if k not in qa]
    out = []
    for k in keys:
        A, B = qa.get(k), qb.get(k)
        rec = {'key': k, 'reasons': [], 'regions': []}
        if A is None or B is None:
            rec['reasons'].append('header-in-one-reader-only')
        if A and B:
            rec['ab'] = [round(x, 3) for x in sim(canon(body_text(A)), canon(body_text(B)))]
        chosen = []
        for g in regions(A, B):
            ga, gb = g
            ca, cb = canon(' '.join(b['text'] for b in ga)), canon(' '.join(b['text'] for b in gb))
            pg, box = region_box(g)
            reg = {'page': pg, 'bbox': [round(v, 4) for v in box]}
            if agree(ca, cb):
                reg['how'] = 'A=B'; pick, side = ga, 'A'
            else:
                jk = job_key(pg, box)
                r = local.get(jk)
                if r is None:
                    if jobs is not None:
                        jobs.append({'key': jk, 'page': pg, 'bbox': box, 'q': k})
                    reg['how'] = 'unresolved'; pick, side = ga or gb, 'A' if ga else 'B'
                else:
                    cr = canon(r)
                    okA, okB = agree(cr, ca), agree(cr, cb)
                    if okA and not okB:
                        reg['how'] = 'R=A'; pick, side = ga, 'A'
                    elif okB and not okA:
                        reg['how'] = 'R=B'; pick, side = gb, 'B'
                    else:
                        reg['how'] = 'unresolved'; pick, side = ga or gb, 'A' if ga else 'B'
                if reg['how'] == 'unresolved':
                    rec['reasons'].append('readers-disagree')
                    # review text: the side whose blocks pass the ink check, A when both or neither do
                    if ga and gb and any(block_check(ink, x) for x in ga) and not any(block_check(ink, x) for x in gb):
                        pick, side = gb, 'B'
                    elif ga and not gb and any(block_check(ink, x) in ('phantom', 'text-without-ink') for x in ga):
                        pick, side = [], 'B'
            bad = sorted({c for c in (block_check(ink, b) for b in pick) if c})
            if bad:
                rec['reasons'].append('ink-%s:%s' % (side, ','.join(bad)))
            for b in pick:
                if b['kind'] == 'eq' and not eq_ok(b['text'].strip('$'), eq_reads(formulas, side, b)):
                    rec['reasons'].append('formula-unconfirmed')
            reg['side'] = side
            rec['regions'].append(reg)
            chosen += pick
        for r, Q in (('A', A), ('B', B)):
            if Q and duplicates(Q['blocks']):
                rec['reasons'].append('duplicate-' + r)
        # ink in the question's span that neither reader covers
        q_all = {'blocks': (A['blocks'] if A else []) + (B['blocks'] if B else [])}
        unc = region_uncovered(ink, q_all, both, {})
        rec['uncovered'] = unc
        if unc > P['uncovered_max']:
            rec['reasons'].append('ink-uncovered')
        rec['reasons'] = sorted(set(rec['reasons']), key=rec['reasons'].index)
        src = A or B
        rec['source'] = ''.join(sorted({g['side'] for g in rec['regions']})) or ('A' if A else 'B')
        rec['head'] = src['head']
        rec['marks'] = A['marks'] if A and A['marks'] is not None else (B['marks'] if B else None)
        rec['text'] = body_text({'blocks': chosen})
        rec['status'] = 'accept' if not rec['reasons'] else 'review'
        out.append(rec)
    return out


def completeness(recs):
    secs = collections.defaultdict(list)
    for r in recs:
        s, n = map(int, r['key'].split(':'))
        secs[s].append(n)
    gaps = 0
    for s, ns in secs.items():
        gaps += len(set(range(1, max(ns) + 1)) - set(ns))
    return {'sections': len(secs), 'questions': len(recs), 'gaps': gaps, 'complete': gaps == 0 and bool(recs)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', required=True)
    ap.add_argument('--files', required=True)
    ap.add_argument('--mid', required=True, help='dir with mineru/ and paddle/ <sha12>.mid.json')
    ap.add_argument('--formulas', required=True, help='dir with <sha12>.formulas.json from omni_formula.py')
    ap.add_argument('--out', required=True, help='scorer-format outputs <sha12>.json')
    ap.add_argument('--bank', required=True, help='bank-format outputs <sha12>.bank.json')
    ap.add_argument('--local', help='dir with <sha12>.local.json from omni_local.py (third-reader region reads)')
    ap.add_argument('--emit-jobs', help='write <sha12>.jobs.json (disagreeing regions for omni_local.py) here')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True); os.makedirs(a.bank, exist_ok=True)
    tot = collections.Counter()
    for p in json.load(open(a.split, encoding='utf8'))['papers']:
        s = p['sha'][:12]
        rec = {'sha': p['sha'], 'cand': VERSION, 'ok': False, 'error': None, 'text': ''}
        fa = os.path.join(a.mid, 'mineru', s + '.mid.json'); fb = os.path.join(a.mid, 'paddle', s + '.mid.json')
        try:
            midA = json.load(open(fa, encoding='utf8')); midB = json.load(open(fb, encoding='utf8'))
            ff = os.path.join(a.formulas, s + '.formulas.json')
            formulas = json.load(open(ff, encoding='utf8')) if os.path.exists(ff) else {}
            lf = os.path.join(a.local, s + '.local.json') if a.local else ''
            local = json.load(open(lf, encoding='utf8')) if lf and os.path.exists(lf) else {}
            jobs = []
            recs = fuse(midA, midB, open(os.path.join(a.files, p['rel']), 'rb').read(), formulas, local, jobs)
            if a.emit_jobs:
                os.makedirs(a.emit_jobs, exist_ok=True)
                json.dump(jobs, open(os.path.join(a.emit_jobs, s + '.jobs.json'), 'w', encoding='utf8'))
            rec['text'] = '\n\n'.join('Question %s\n%s' % (r['key'].split(':')[1], r['text']) for r in recs)
            rec['ok'] = True
        except Exception as e:  # recorded, stays in the denominator
            recs = []
            rec['error'] = '%s: %s' % (type(e).__name__, str(e)[:300])
        rec['completeness'] = completeness(recs)
        json.dump(rec, open(os.path.join(a.out, s + '.json'), 'w', encoding='utf8'), ensure_ascii=False)
        bank = {'sha': p['sha'], 'engine': VERSION, 'questions': [
            {'question_number': int(r['key'].split(':')[1]), 'section': int(r['key'].split(':')[0]), 'marks': r['marks'],
             'status': 'accept' if r['status'] == 'accept' else 'quarantine', 'reasons': r['reasons'], 'source': r['source'],
             'ab': r.get('ab'), 'uncovered': r.get('uncovered'), 'regions': r['regions'], 'text': r['text']} for r in recs]}
        json.dump(bank, open(os.path.join(a.bank, s + '.bank.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=0)
        c = collections.Counter(r['status'] for r in recs)
        tot.update(c)
        print(s, 'ok' if rec['ok'] else 'FAIL ' + str(rec['error']), dict(c), rec['completeness'], flush=True)
    print('total', dict(tot))


if __name__ == '__main__':
    main()

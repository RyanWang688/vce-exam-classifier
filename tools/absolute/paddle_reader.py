"""ABSOLUTE P-system: PaddleOCR-VL-1.8 as the visual reader of any page (native PDF, scan, image).

page -> deskew -> columns -> blocks (geometric) -> PaddleOCR-VL per block (text/formula LaTeX) -> figure/table blocks
-> document question assembly (monotonic numbering, any header style) -> TITAN-compatible bank JSON with evidence boxes.
Runs in the isolated vce-paddle venv. Weights pinned by sha256 (see WEIGHTS_SHA256). Local inference only.
"""
import argparse, glob, hashlib, html, json, os, re, sys, time, unicodedata
import numpy as np, pypdfium2 as pdfium
from collections import Counter
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
WEIGHTS_SHA256 = 'f81de9c1db9fa5efcc0e7b330ae139303293706c071bbaeea2b0e8cd21c66b61'
DPI = 200
CACHE = 'D:/workshop/vce-paddle/cache'


# ---------------- page geometry ----------------
def load_pages(path):
    if path.lower().endswith('.pdf'):
        pdf = pdfium.PdfDocument(path)
        return [pdf[i].render(scale=DPI / 72).to_pil().convert('L') for i in range(len(pdf))]
    return [Image.open(p).convert('L') for p in sorted(glob.glob(path))] if '*' in path else [Image.open(path).convert('L')]


def deskew(img):
    small = img.resize((img.width // 4, img.height // 4))
    best = (0, -1)
    for a in np.arange(-3.0, 3.01, 0.1):
        ink = np.asarray(small.rotate(a, fillcolor=255, resample=Image.BILINEAR)) < 150
        v = ink.sum(1).astype(float).var()
        if v > best[1]: best = (a, v)
    return (img.rotate(best[0], fillcolor=255, resample=Image.BICUBIC) if abs(best[0]) >= 0.05 else img), float(best[0])


def runs(mask, min_len):
    out, start = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None: start = i
        if not v and start is not None:
            if i - start >= min_len: out.append((start, i))
            start = None
    return out


def columns(ink):
    h, w = ink.shape
    body = ink[int(h * 0.08):int(h * 0.95)]
    rows = body.any(1)
    prof = body[rows].sum(0) if rows.any() else body.sum(0)
    mid = np.zeros(w, bool); mid[int(w * 0.35):int(w * 0.65)] = True
    gaps = [g for g in runs((prof == 0) & mid, int(w * 0.02))]
    left, right = np.nonzero(prof)[0][[0, -1]] if prof.any() else (0, w)
    gaps.sort(key=lambda g: abs((g[0] + g[1]) / 2 - w / 2))  # the gutter is the empty run nearest the page centre, not the gap before right-aligned marks
    if gaps and body.sum() > 0:
        g = gaps[0]; tot = body.sum(); ls, rs = body[:, :g[0]].sum() / tot, body[:, g[1]:].sum() / tot
        balanced = ls > 0.2 and rs > 0.2
        # v3 (protocol section 9): an unbalanced page (one column ends early) is still two columns when the empty run is
        # a true channel - ink touches both of its edges (not cut off by the 35-65% search window) - the left side has
        # at least two text lines, the right side at least three lines that start at the channel's right edge (a real
        # column is left-aligned there; a word space or right-aligned marks are not), and the thin side has 3% of the ink
        channel = g[0] > 0 and g[1] < w and prof[g[0] - 1] > 0 and prof[g[1]] > 0
        right = body[:, g[1]:]
        aligned = sum(1 for r in runs(right.any(1), 2) if np.nonzero(right[r[0]:r[1]].any(0))[0][0] <= int(w * 0.01))
        lines_ok = len(runs(body[:, :g[0]].any(1), 2)) >= 2 and aligned >= 3
        if balanced or (channel and lines_ok and min(ls, rs) >= 0.03):
            return [(0, (g[0] + g[1]) // 2), ((g[0] + g[1]) // 2, w)]
    return [(0, w)]


def long_runs(a, n):
    """number of rows of a having a consecutive True run >= n"""
    if a.size == 0: return 0
    d = np.diff(np.pad(a.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    cnt = 0
    for r in range(a.shape[0]):
        s, e = np.nonzero(d[r] == 1)[0], np.nonzero(d[r] == -1)[0]
        if len(s) and (e - s).max() >= n: cnt += 1
    return cnt


def kind(block_ink):
    h, w = block_ink.shape
    hl = long_runs(block_ink, max(120, int(w * 0.25)))
    vl = long_runs(block_ink.T, 110)
    # distinct line positions (cluster rows)
    if hl >= 3 and vl >= 3 * 1 and h > 60:
        rows = np.nonzero([block_ink[r].sum() > w * 0.4 for r in range(h)])[0]
        if len(runs(np.isin(np.arange(h), rows), 1)) >= 3: return 'table'
    if vl >= 1 and hl >= 1 and h > 150: return 'figure'
    if h < 12: return 'rule'
    return 'text'


def blocks(img):
    a = np.asarray(img); ink = a < 160
    h, w = ink.shape
    out = []
    for ci, (x0, x1) in enumerate(columns(ink)):
        col = ink[:, x0:x1]
        lines = runs(col.any(1), 2)
        if not lines: continue
        # split into blocks at vertical gaps >= 18 px (~2.3 mm at 200 dpi)
        groups, cur = [], [lines[0]]
        for ln in lines[1:]:
            if ln[0] - cur[-1][1] >= 18: groups.append(cur); cur = [ln]
            else: cur.append(ln)
        groups.append(cur)
        for g in groups:
            y0, y1 = g[0][0], g[-1][1]
            xs = np.nonzero(col[y0:y1].any(0))[0]
            bx0, bx1 = x0 + xs[0], x0 + xs[-1] + 1
            out.append({'col': ci, 'box': [int(bx0), int(y0), int(bx1), int(y1)], 'kind': kind(ink[y0:y1, bx0:bx1])})
    # merge consecutive text blocks in the same column into chunks up to 700 px to save model calls
    merged = []
    for b in out:
        p = merged[-1] if merged else None
        if p and p['col'] == b['col'] and p['kind'] == b['kind'] == 'text' and b['box'][3] - p['box'][1] <= 700 and b['box'][1] - p['box'][3] < 60:
            p['box'] = [min(p['box'][0], b['box'][0]), p['box'][1], max(p['box'][2], b['box'][2]), b['box'][3]]
        else:
            merged.append(dict(b))
    return merged


# ---------------- recognition ----------------
def crop_box(img, box, pad=8):
    return (max(0, box[0] - pad), max(0, box[1] - pad), min(img.width, box[2] + pad), min(img.height, box[3] + pad))


def recognise(img, box, task='ocr'):
    import pvl
    crop = img.crop(crop_box(img, box)).convert('RGB')
    key = hashlib.sha256(crop.tobytes() + task.encode() + WEIGHTS_SHA256.encode()).hexdigest()
    f = os.path.join(CACHE, key[:2], key + '.json')
    if os.path.exists(f):
        return json.load(open(f, encoding='utf-8'))['text']
    text, dt, n = pvl.run(crop, task, max_new_tokens=1536)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    json.dump({'text': text, 'seconds': dt, 'tokens': n, 'task': task}, open(f, 'w', encoding='utf-8'))
    return text


def degenerate(t):
    if not t: return False
    bad = sum(ch in '\ufffd' or (ord(ch) < 32 and ch not in '\n\t') for ch in t)
    return bad > 0.1 * len(t) or re.search(r'(.)\1{40,}', t) is not None or re.search(r'(.{2,12})\1{12,}', t) is not None


def foreign_ch(ch):
    # letters of scripts an English mathematics paper never uses (Unicode 'other letter': Hangul, CJK, Yi, kana ...),
    # and CJK / full-width punctuation (U+3000-303F, U+FF00-FFEF) that only comes with them
    return unicodedata.category(ch) == 'Lo' or '\u3000' <= ch <= '\u303f' or '\uff00' <= ch <= '\uffef'


def foreign(t):
    """v4 (protocol section 11) D4: does a reading contain foreign-script characters?"""
    return any(foreign_ch(ch) for ch in t or '')


def _mark_runs(t):
    # a line holding foreign-script characters came from a hallucinating call: the whole line becomes [unreadable]
    # (its digits and punctuation are not evidence either); nothing is deleted silently, F quarantines the marker
    return '\n'.join('[unreadable]' if foreign(l) else l for l in t.split('\n'))


def guard(img, box, t, rerun=False):
    """v4: decode HTML entities (D1); lines with foreign-script characters are marked [unreadable] (D4).
    No re-read by default: on seeds 1-12 a line-by-line re-read of the block merged a question header with the
    hallucinated line and lost the header (section 11 development record)."""
    t = html.unescape(t or '')
    if foreign(t) and rerun:
        t = html.unescape(reread_lines(img, box))
    return _mark_runs(t) if foreign(t) else t


def reread_lines(img, box):
    a = np.asarray(img)[box[1]:box[3], box[0]:box[2]] < 160
    out = []
    for y0, y1 in runs(a.any(1), 2):
        t = recognise(img, [box[0], box[1] + y0, box[2], box[1] + y1])
        out.append('[unreadable]' if degenerate(t) else t)
    return '\n'.join(out)


def otsl_rows(t):
    rows = []
    for r in t.split('<nl>'):
        cells = [c.strip() for c in re.split(r'<(?:fcel|ecel|lcel|ucel|xcel)>', r)[1:]]
        if cells: rows.append(' | '.join(c if c else ' ' for c in cells))
    return '\n'.join(rows) if rows else t


def unrotate_box(box, angle, size):
    # PIL rotate(angle) turns the page counter-clockwise about its centre; map the 4 corners back to the original page
    if abs(angle) < 0.05: return list(box)
    cx, cy = size[0] / 2, size[1] / 2; th = -np.deg2rad(angle)
    pts = []
    for x in (box[0], box[2]):
        for y in (box[1], box[3]):
            dx, dy = x - cx, y - cy
            pts.append((cx + dx * np.cos(th) + dy * np.sin(th), cy - dx * np.sin(th) + dy * np.cos(th)))
    return [int(min(p[0] for p in pts)), int(min(p[1] for p in pts)), int(max(p[0] for p in pts)), int(max(p[1] for p in pts))]


SPOT = re.compile(r'(.*?)((?:<\|LOC_\d+\|>){8})', re.S)


def spot_lines(img, box):
    """model-located lines of a block, in page pixels; then ink conservation: ink rows no line explains are re-read"""
    raw = recognise(img, box, 'spotting')
    cb = crop_box(img, box); cw, ch = cb[2] - cb[0], cb[3] - cb[1]
    lines = []
    for m in SPOT.finditer(raw):
        t = m.group(1).strip()
        v = [int(x) for x in re.findall(r'\d+', m.group(2))]
        xs, ys = v[0::2], v[1::2]
        if not t: continue
        lines.append({'text': t, 'box': [cb[0] + min(xs) * cw / 1000, cb[1] + min(ys) * ch / 1000, cb[0] + max(xs) * cw / 1000, cb[1] + max(ys) * ch / 1000], 'how': 'spotting'})
    if degenerate(raw) or not lines:
        return [], 'spotting-failed'
    for l in lines:
        if foreign(l['text']) or '&' in l['text']:
            lb = [int(l['box'][0]), int(l['box'][1]), int(np.ceil(l['box'][2])), int(np.ceil(l['box'][3]))]
            l['text'] = guard(img, lb, l['text'])
    a = np.asarray(img)[box[1]:box[3], box[0]:box[2]] < 160
    covered = np.zeros(a.shape[0], bool)
    for l in lines:
        covered[max(0, int(l['box'][1]) - box[1] - 3):max(0, int(l['box'][3]) - box[1] + 3)] = True
    status = 'conserved'
    for y0, y1 in runs(a.any(1) & ~covered, 6):
        t = recognise(img, [box[0], box[1] + y0, box[2], box[1] + y1])
        lb = [box[0], box[1] + y0, box[2], box[1] + y1]
        lines.append({'text': '[unreadable]' if degenerate(t) else guard(img, lb, t), 'box': lb, 'how': 'ink-recovery'})
        status = 'recovered'
    return lines, status


def rows_in_order(lines):
    """one text row per visual row: pieces whose vertical extents overlap >= 50% join left to right"""
    lines = sorted(lines, key=lambda l: (l['box'][1] + l['box'][3]) / 2)
    rows = []
    for l in lines:
        h = l['box'][3] - l['box'][1]
        r = rows[-1] if rows else None
        if r:
            ov = min(r['box'][3], l['box'][3]) - max(r['box'][1], l['box'][1])
            if ov >= 0.5 * min(h, r['box'][3] - r['box'][1]) and '\n' not in l['text']:
                r['parts'].append(l); r['box'] = [min(r['box'][0], l['box'][0]), min(r['box'][1], l['box'][1]), max(r['box'][2], l['box'][2]), max(r['box'][3], l['box'][3])]
                continue
        rows.append({'parts': [l], 'box': list(l['box'])})
    out = []
    for r in rows:
        ps = sorted(r['parts'], key=lambda l: l['box'][0])
        out.append({'text': '    '.join(p['text'] for p in ps), 'box': [int(v) for v in r['box']], 'how': '+'.join(sorted({p['how'] for p in ps}))})
    return out


MODE = 'lines'


def read_document(path):
    pages = []
    for pi, img in enumerate(load_pages(path)):
        img, angle = deskew(img)
        bl = blocks(img)
        for b in bl:
            if b['kind'] == 'text' and MODE == 'lines':
                lines, b['conservation'] = spot_lines(img, b['box'])
                if lines:
                    b['lines'] = rows_in_order(lines)
                    b['text'] = '\n'.join(l['text'] for l in b['lines'])
                else:
                    b['text'] = recognise(img, b['box'])
                    if degenerate(b['text']):
                        b['recovery'] = 'line-by-line'; b['text'] = reread_lines(img, b['box'])
                    b['text'] = guard(img, b['box'], b['text'])
            elif b['kind'] == 'text':
                b['text'] = recognise(img, b['box'])
                if degenerate(b['text']):
                    b['recovery'] = 'line-by-line'
                    b['text'] = reread_lines(img, b['box'])
                if foreign(b['text']): b['recovery'] = (b.get('recovery', '') + ' foreign-script').strip()
                b['text'] = guard(img, b['box'], b['text'])
            elif b['kind'] == 'table':
                b['otsl'] = recognise(img, b['box'], 'table')
                b['text'] = guard(img, b['box'], otsl_rows(b['otsl']), rerun=False)
            else:
                b['text'] = ''
            b['box_orig'] = unrotate_box(b['box'], angle, img.size)
        pages.append({'page': pi, 'size': [img.width, img.height], 'deskew_deg': angle, 'blocks': bl})
    return pages


# ---------------- document assembly ----------------
HEAD = re.compile(r'^\s*(?:\*\*)?(?:Question|QUESTION|Q\.?)\s*([0-9]{1,2}|[IVX]{1,4}|[Il])\b(?:\*\*)?(.*)$')
NUMH = re.compile(r'^\s*(?:\*\*)?([0-9]{1,2})(?:\*\*)?\s*[.)](?:\*\*)?\s+(.*)$')
PART = re.compile(r'^\s*(?:\*\*)?\(?([a-h])[.)](?:\*\*)?\s+(.*)$')
MARKS = re.compile(r'\(?\b([0-9]{1,2})\s*marks?\b\)?', re.I)
CONT = re.compile(r'\(?\s*continued\s*\)?', re.I)
MATHNUM = re.compile(r'\\\(\s*(\d{1,2})\s*\\\)(?=\s*marks?\b)', re.I)  # v4 D2: '\(2\) marks' -> '2 marks'
TRAILMARKS = re.compile(r'\s{2,}\(?\s*(\d{1,2})\s*marks?\s*\)?\s*$', re.I)  # v4 D2: row text '...    2 marks'


WRAPHEAD = re.compile(r'^\s*(?:\\\(|\\\[|\$)?\s*\\(?:mathbf|textbf|mathrm|text|bf|boldsymbol)\s*\{([^{}]*)\}\s*(?:\\\)|\\\]|\$)?(.*)$')


def unwrap_header(t):
    """v5 D5 (protocol section 12): the model sometimes writes a header as maths, '\\(\\mathbf{Question 7}\\) 1 mark'.
    Unwrap only when the wrapped text is itself a question header, a bare question number or a part label."""
    m = WRAPHEAD.match(t)
    if not m: return t
    inner = m.group(1).strip()
    if HEAD.match(inner) or re.fullmatch(r'\d{1,2}\s*[.)]|\(?[a-h][.)]|\(?[ivx]{1,4}[.)]', inner):
        return (inner + ' ' + m.group(2).strip()).strip()
    return t


def fkey(t):
    # v4 D3: the letters and digits of a line, LaTeX markup ignored (scan OCR writes 'AB1', 'AB_{1}', '\(AB1\)')
    return re.sub(r'[^0-9a-z]', '', re.sub(r'\\[A-Za-z]+', '', t).lower())


def structural(t):
    return bool(HEAD.match(t) or NUMH.match(t) or PART.match(t) or re.fullmatch(r'\(?\s*\d+\s*marks?\s*\)?', t.strip(), re.I))


def furniture_v4(lines, npages):
    """v4 D3: page furniture among the first and last three text lines of each page: a line (or two consecutive lines
    joined) whose letter/digit key repeats on >= max(2, pages/2) pages, by whole-line equality (never by substring).
    Question, part and marks lines are never furniture."""
    if npages < 2: return set()
    per = {}
    for i, l in enumerate(lines):
        if not l.get('figure') and l['text']: per.setdefault(l['page'], []).append(i)
    cnt, region = Counter(), {}
    for pg, idx in per.items():
        for side, sel in (('top', idx[:3]), ('bottom', idx[-3:])):
            ks = set()
            for j, i in enumerate(sel):
                if structural(lines[i]['text']): continue
                k = fkey(lines[i]['text'])
                if len(k) >= 6: ks.add((side, k))
                if j + 1 < len(sel) and not structural(lines[sel[j + 1]]['text']):
                    k2 = k + fkey(lines[sel[j + 1]]['text'])
                    if len(k2) >= 6: ks.add((side, k2))
            cnt.update(ks); region[(pg, side)] = sel
    rep = {k for k, c in cnt.items() if c >= max(2, npages // 2)}
    drop = set()
    for (pg, side), sel in region.items():
        for j, i in enumerate(sel):
            if structural(lines[i]['text']): continue
            k = fkey(lines[i]['text'])
            if (side, k) in rep: drop.add(i)
            if j + 1 < len(sel) and not structural(lines[sel[j + 1]]['text']) and (side, k + fkey(lines[sel[j + 1]]['text'])) in rep:
                drop.update({i, sel[j + 1]})
    return drop


def roman(s):
    return {'I': 1, 'l': 1, 'II': 2, 'III': 3, 'IV': 4, 'V': 5}.get(s)


def assemble(pages):
    # lines with provenance
    lines = []
    for p in pages:
        for bi, b in enumerate(p['blocks']):
            if b['kind'] in ('figure',):
                lines.append({'page': p['page'], 'block': bi, 'figure': b.get('box_orig') or b['box'], 'size': p['size'], 'text': ''}); continue
            if b.get('lines'):
                for l in b['lines']:
                    if l['text'].strip(): lines.append({'page': p['page'], 'block': bi, 'text': l['text'].strip(), 'box': l['box'], 'size': p['size'], 'own_box': True})
                continue
            for t in (b.get('text') or '').split('\n'):
                if t.strip(): lines.append({'page': p['page'], 'block': bi, 'text': t.strip(), 'box': b['box'], 'size': p['size']})
    for l in lines:
        if l.get('text'): l['text'] = MATHNUM.sub(r'\1', unwrap_header(l['text']))
    # repeated page furniture: a line seen on >= half the pages (>=2)
    norm = lambda t: re.sub(r'\\[()]|[\s$*]', '', t).lower()
    edge = lambda l: l.get('box') and (l['box'][3] < 0.09 * l['size'][1] or l['box'][1] > 0.93 * l['size'][1])  # wholly in a margin (own line box when known)
    per = Counter(k for k in set((l['page'], norm(l['text'])) for l in lines if l['text'] and edge(l)) for k in [k[1]])
    npages = len(pages)
    furniture = {t for t, c in per.items() if npages >= 2 and c >= max(2, npages // 2)}
    # v4: both rules judge the same original lines; neither ever removes a question, part or marks line
    drop = furniture_v4(lines, npages)
    lines = [l for i, l in enumerate(lines) if l.get('figure') or not (i in drop or (norm(l['text']) in furniture and edge(l) and not structural(l['text'])))]
    # question-start candidates
    cands = []
    for i, l in enumerate(lines):
        if l.get('figure'): continue
        m = HEAD.match(l['text']) or NUMH.match(l['text'])
        if not m: continue
        n = int(m.group(1)) if m.group(1).isdigit() else roman(m.group(1))
        if not n: continue
        cands.append((i, n, bool(CONT.search(m.group(2) or '')), m))
    # longest chain 1,2,3,... (continued headers attach to the current question)
    best = []
    for start in [c for c in cands if c[1] == 1 and not c[2]] or [None]:
        if start is None: break
        chain, expect = [start], 2
        for c in cands:
            if c[0] <= chain[-1][0]: continue
            if c[1] == expect and not c[2]: chain.append(c); expect += 1
        if len(chain) > len(best): best = chain
    starts = {c[0]: c for c in best}
    qs, cur = [], None
    for i, l in enumerate(lines):
        if i in starts:
            c = starts[i]; rest = c[3].group(2).strip()
            cur = {'question_number': c[1], 'section': None, 'text': [], 'sub_parts': [], 'marks': None, 'figures': [], 'evidence': []}
            mm = MARKS.search(rest)
            if mm: cur['marks'] = int(mm.group(1)); rest = MARKS.sub('', rest).strip()
            if rest: cur['text'].append(rest)
            qs.append(cur)
        elif cur is None:
            continue
        else:
            t = l['text']
            if l.get('figure'):
                W, H = l['size']; x0, y0, x1, y1 = l['figure']
                cur['figures'].append({'page': l['page'] + 1, 'box_2d': [round(y0 / H * 1000), round(x0 / W * 1000), round(y1 / H * 1000), round(x1 / W * 1000)], 'source': 'absolute-layout'})
                continue
            h = HEAD.match(t) or re.match(r'^\s*(?:\*\*)?([0-9]{1,2})(?:\*\*)?\s*(\(?\s*continued.*)$', t, re.I)
            if h and CONT.search(h.group(2) or ''): continue
            mt = TRAILMARKS.search(t)
            if mt and t[:mt.start()].strip() and not PART.match(t):
                tgt = cur['sub_parts'][-1] if cur['sub_parts'] else cur
                if tgt.get('marks') is None: tgt['marks'] = int(mt.group(1))
                t = t[:mt.start()]
            if re.fullmatch(r'\(?\s*\d+\s*marks?\s*\)?', t, re.I):
                tgt = cur['sub_parts'][-1] if cur['sub_parts'] else cur
                if tgt is cur and cur['marks'] is None: cur['marks'] = int(MARKS.search(t).group(1))
                elif tgt is not cur: tgt['marks'] = int(MARKS.search(t).group(1))
                continue
            pm = PART.match(t)
            if pm:
                txt = pm.group(2); mk = MARKS.search(txt)
                cur['sub_parts'].append({'label': pm.group(1) + '.', 'text': MARKS.sub('', txt).strip(), 'marks': int(mk.group(1)) if mk else None})
            elif cur['sub_parts']:
                cur['sub_parts'][-1]['text'] += '\n' + t
            else:
                cur['text'].append(t)
        if cur is not None and not l.get('figure'):
            cur['evidence'].append({'page': l['page'], 'box_px': l['box']})
    for q in qs:
        q['text'] = '\n'.join(q['text'])
        if q['marks'] is None and q['sub_parts'] and all(p['marks'] for p in q['sub_parts']):
            q['marks'] = sum(p['marks'] for p in q['sub_parts'])
        ev = {}
        for e in q['evidence']: ev.setdefault(e['page'], []).append(e['box_px'])
        q['evidence'] = [{'page': p + 1, 'boxes_px': bs} for p, bs in ev.items()]  # 1-based like TITAN
        q['source'] = 'absolute-paddle'
    return qs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--doc', action='append', required=True, help='path (pdf/image glob) ; repeatable')
    ap.add_argument('--out', required=True)
    ap.add_argument('--id', action='append', help='output id per doc (default sha256[:12])')
    ap.add_argument('--mode', default='lines', choices=['lines', 'ocr'])
    a = ap.parse_args()
    global MODE; MODE = a.mode
    os.makedirs(a.out, exist_ok=True)
    for k, path in enumerate(a.doc):
        t = time.time()
        sid = (a.id[k] if a.id else hashlib.sha256(open(path, 'rb').read()).hexdigest()[:12])
        pages = read_document(path)
        qs = assemble(pages)
        json.dump({'paper': {'source': path, 'engine': 'absolute-paddle', 'weights_sha256': WEIGHTS_SHA256}, 'pages': pages, 'questions': qs},
                  open(os.path.join(a.out, sid + '.bank.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        print(f'{sid} {os.path.basename(path)}: {len(pages)} pages, {sum(len(p["blocks"]) for p in pages)} blocks, {len(qs)} questions, {time.time() - t:.0f}s', flush=True)


if __name__ == '__main__':
    main()

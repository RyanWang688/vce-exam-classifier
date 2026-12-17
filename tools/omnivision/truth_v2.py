"""OMNIVISION T1 content truth v2 eligibility (charter amendment A1, section 8; frozen 842792f).

Decides from the source document alone (never from any system output) which questions have a tier-1 content truth:
  native PDF  ink-complete: every glyph-sized ink component in the question region is covered by a text-layer char box,
              and no char in the region maps to U+FFFD, the private use area or a control character (8.1)
  Word        no w:object / w:pict / w:drawing / v:imagedata in the question's paragraphs (8.2)
The truth text itself is unchanged (v1 question_alnum); this file only adds eligibility, reasons and a figure flag.
Question keys are rebuilt with the v1 section rule and must equal the v1 keys, else the document gets no content truth.

Reads authorised Dev objects through the CC1 gateway (role TITAN) or SHA-verified working copies (--files).
Output holds no document text, only keys, flags and counts.
"""
import argparse, collections, hashlib, io, json, os, re, sys, zipfile, xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netguard  # noqa: F401,E402  (offline guard first)
import numpy as np  # noqa: E402

HEAD = re.compile(r'^\s*Question\s+(\d{1,2})\b(.*)$')
CONT = re.compile(r'contin|cont\W')
DPI = 150
INK = 128
DILATE = 2
MIN_AREA, MIN_H, MAX_H, MAX_W = 8, 5, 60, 60


def bad_char(ch):
    o = ord(ch)
    return o == 0xFFFD or 0xE000 <= o <= 0xF8FF or (o < 32 and ch not in '\n\r\t')


def is_glyph(h, w, area):
    """8.1 step 4: glyph-sized and not a thin rule."""
    if area < MIN_AREA or not (MIN_H <= h <= MAX_H) or w > MAX_W:
        return False
    if (h <= 3 and w > 10) or (w <= 3 and h > 10):
        return False
    return True


def key_sequence(lines):
    """v1 section rule over header lines -> list of (key, index)."""
    out, sec, secq = [], 0, set()
    for i, l in enumerate(lines):
        m = HEAD.match(l)
        if not m or CONT.search(l.lower()):
            continue
        q = int(m.group(1))
        if q == 1 and 1 in secq:
            sec += 1; secq = set()
        secq.add(q)
        out.append(('%d:%d' % (sec, q), i))
    return out


# ---------------------------------------------------------------- native PDF
def page_chars(page):
    tp = page.get_textpage()
    n = tp.count_chars()
    chars = []
    for i in range(n):
        ch = tp.get_text_range(i, 1)
        box = tp.get_charbox(i) if ch not in '\r\n' else None
        chars.append((ch, box))
    return chars


def page_lines(chars):
    """split the char stream into lines; each line: text, top y (PDF units, larger = higher), char indices."""
    lines, cur, idx = [], [], []
    for i, (ch, box) in enumerate(chars + [('\n', None)]):
        if ch in '\r\n':
            if cur:
                tops = [chars[j][1][3] for j in idx if chars[j][1] is not None]
                lines.append((''.join(cur), max(tops) if tops else None, idx))
            cur, idx = [], []
            continue
        cur.append(ch); idx.append(i)
    return lines


def ink_components(page, chars, scale):
    from scipy import ndimage
    img = page.render(scale=scale, grayscale=True).to_numpy()
    if img.ndim == 3:
        img = img[..., 0]
    ink = img < INK
    H, W = ink.shape
    cov = np.zeros_like(ink)
    ph = page.get_height()
    for ch, box in chars:
        if box is None or ch.isspace():
            continue
        l, b, r, t = box
        x0, x1 = int(l * scale) - DILATE, int(np.ceil(r * scale)) + DILATE
        y0, y1 = int((ph - t) * scale) - DILATE, int(np.ceil((ph - b) * scale)) + DILATE
        cov[max(0, y0):max(0, min(H, y1)), max(0, x0):max(0, min(W, x1))] = True
    lab, n = ndimage.label(ink, structure=np.ones((3, 3), bool))
    if n == 0:
        return []
    area = np.bincount(lab.ravel(), minlength=n + 1)
    covered = np.bincount(lab[cov & ink].ravel(), minlength=n + 1)
    comps = []
    for k, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None:
            continue
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        comps.append({'y0': sl[0].start / scale, 'y1': sl[0].stop / scale, 'h': h, 'w': w, 'area': int(area[k]),
                      'uncovered': covered[k] * 2 < area[k]})
    return comps


def native(data):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    scale = DPI / 72.0
    pages = []  # per page: height, lines, chars, components (lazy)
    all_lines = []  # (page, line_idx, text, top)
    for pi in range(len(doc)):
        page = doc[pi]
        chars = page_chars(page)
        lines = page_lines(chars)
        pages.append({'page': page, 'chars': chars, 'lines': lines, 'h': page.get_height(), 'comps': None})
        for li, (text, top, idx) in enumerate(lines):
            all_lines.append((pi, li, text.strip(), top))
    keys = key_sequence([x[2] for x in all_lines])
    res = {}
    for n, (key, i) in enumerate(keys):
        p0, _, _, top0 = all_lines[i]
        if n + 1 < len(keys):
            p1, _, _, top1 = all_lines[keys[n + 1][1]]
        else:
            p1, top1 = len(pages) - 1, None
        if top0 is None:
            res[key] = {'eligible': False, 'reasons': ['header without char box'], 'uncovered': None, 'bad_chars': 0, 'figure': None}
            continue
        unc = bad = 0; fig = False
        for pi in range(p0, p1 + 1):
            P = pages[pi]
            # region in PDF y (top-down distance from page top): [a, b)
            a = (P['h'] - top0) if pi == p0 else 0.0
            b = (P['h'] - top1) if (pi == p1 and top1 is not None) else P['h'] + 1
            if pi == p1 and top1 is not None and pi != p0:
                a = 0.0
            if b <= a:
                continue
            if P['comps'] is None:
                P['comps'] = ink_components(P['page'], P['chars'], scale)
            for c in P['comps']:
                cy = (c['y0'] + c['y1']) / 2
                if not (a - 1 <= cy < b):
                    continue
                if c['h'] > MAX_H and c['w'] > MAX_W:
                    fig = True
                if c['uncovered'] and is_glyph(c['h'], c['w'], c['area']):
                    unc += 1
            for ch, box in P['chars']:
                if box is None:
                    continue
                cy = P['h'] - (box[1] + box[3]) / 2
                if a - 1 <= cy < b and bad_char(ch):
                    bad += 1
        reasons = []
        if unc:
            reasons.append('uncovered glyphs: %d' % unc)
        if bad:
            reasons.append('unmapped chars: %d' % bad)
        res[key] = {'eligible': not reasons, 'reasons': reasons, 'uncovered': unc, 'bad_chars': bad, 'figure': fig}
    return res



# ---------------------------------------------------------------- native PDF, amendment A2 (charter section 10)
BAND = 0.08
SECTION = re.compile(r'^\s*(?:SECTION|Section)\s+[A-Z0-9]\b|^\s*END OF|^\s*Instructions')
FURN_FULL = re.compile(r'\W*\d{1,3}\W*|over|page \d+.*', re.I)
FURN_ANY = re.compile(r'\bcontinued\b|\bturn over\b|\bend of (?:question|section|exam)|copyright|\u00a9', re.I)
QTOKEN = re.compile(r'^\s*Question\s+\d{1,2}')
MARKS = re.compile(r'\(?\s*(\d{1,2})\s+marks?\s*\)?', re.I)
alnum = lambda t: re.sub(r'[^0-9a-z]', '', t.lower())


def ink_components_a2(page, chars, scale):
    """components with the A2 coverage rule (10.1 item 5): covered only by a single dilated char box holding >= half its
    pixels whose area is <= 4x the component's bounding box."""
    from scipy import ndimage
    img = page.render(scale=scale, grayscale=True).to_numpy()
    if img.ndim == 3:
        img = img[..., 0]
    ink = img < INK
    H, W = ink.shape
    lab, n = ndimage.label(ink, structure=np.ones((3, 3), bool))
    if n == 0:
        return []
    area = np.bincount(lab.ravel(), minlength=n + 1)
    objs = ndimage.find_objects(lab)
    bba = np.zeros(n + 1)
    for k, sl in enumerate(objs, start=1):
        if sl is not None:
            bba[k] = (sl[0].stop - sl[0].start) * (sl[1].stop - sl[1].start)
    covered = np.zeros(n + 1, bool)
    ph = page.get_height()
    for ch, box in chars:
        if box is None or ch.isspace():
            continue
        l, b, r, t = box
        x0, x1 = max(0, int(l * scale) - DILATE), min(W, int(np.ceil(r * scale)) + DILATE)
        y0, y1 = max(0, int((ph - t) * scale) - DILATE), min(H, int(np.ceil((ph - b) * scale)) + DILATE)
        if x1 <= x0 or y1 <= y0:
            continue
        sub = lab[y0:y1, x0:x1]
        ls, cs = np.unique(sub[sub > 0], return_counts=True)
        boxarea = (x1 - x0) * (y1 - y0)
        for lb, c in zip(ls, cs):
            if c * 2 >= area[lb] and boxarea <= 4 * bba[lb]:
                covered[lb] = True
    comps = []
    for k, sl in enumerate(objs, start=1):
        if sl is None:
            continue
        comps.append({'y0': sl[0].start / scale, 'y1': sl[0].stop / scale, 'h': sl[0].stop - sl[0].start,
                      'w': sl[1].stop - sl[1].start, 'area': int(area[k]), 'uncovered': not covered[k]})
    return comps


def _rows(pos):
    rows, cur, key = [], [], None
    for p in pos:
        if (p[0], p[1]) != key and cur:
            rows.append(cur); cur = []
        key = (p[0], p[1]); cur.append(p)
    return rows + ([cur] if cur else [])


def native_a2(data, coverage='A2'):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    scale = DPI / 72.0
    pages, all_lines = [], []
    for pi in range(len(doc)):
        page = doc[pi]
        chars = page_chars(page)
        lines = page_lines(chars)
        pages.append({'page': page, 'chars': chars, 'lines': lines, 'h': page.get_height()})
        for li, (text, top, idx) in enumerate(lines):
            all_lines.append((pi, li, text.strip(), top))
    keys = key_sequence([x[2] for x in all_lines])
    # regions per page: list of (a, b, key) in distance-from-top PDF units
    reg = collections.defaultdict(list)
    for n, (key, i) in enumerate(keys):
        p0, _, _, top0 = all_lines[i]
        p1, top1 = (all_lines[keys[n + 1][1]][0], all_lines[keys[n + 1][1]][3]) if n + 1 < len(keys) else (len(pages) - 1, None)
        if top0 is None:
            continue
        for pi in range(p0, p1 + 1):
            h = pages[pi]['h']
            a = h - top0 if pi == p0 else 0.0
            b = h - top1 if (pi == p1 and top1 is not None) else h + 1
            if b > a:
                reg[pi].append((a, b, key))

    def where(pi, y):
        for a, b, k in reg[pi]:
            if a - 1 <= y < b:
                return k
        return None

    def ymid(box, h):
        return h - (box[1] + box[3]) / 2
    # furniture lines (10.1 item 3)
    band_pages = collections.defaultdict(set)
    linfo = []
    for pi, P in enumerate(pages):
        for text, top, idx in P['lines']:
            ys = [ymid(P['chars'][j][1], P['h']) for j in idx if P['chars'][j][1] is not None]
            y = sum(ys) / len(ys) if ys else None
            band = y is not None and (y < BAND * P['h'] or y > (1 - BAND) * P['h'])
            linfo.append((pi, text, idx, y, band))
            if band and alnum(text):
                band_pages[alnum(text)].add(pi)
    res = {k: {'ms': collections.Counter(), 'pos': [], 'section': False, 'unc': 0, 'bad': 0, 'fig': False} for k, _ in keys}
    for pi, text, idx, y, band in linfo:
        P = pages[pi]
        st = text.strip()
        if band and (len(band_pages[alnum(text)]) >= 3 or re.fullmatch(r'\d{1,3}', alnum(text) or 'x')
                     or FURN_FULL.fullmatch(st) or FURN_ANY.search(st)):
            continue
        if y is not None and SECTION.search(st):
            k = where(pi, y)
            if k:
                res[k]['section'] = True
        drop = set()
        m = QTOKEN.match(text)
        if m and HEAD.match(st) and not CONT.search(st.lower()):
            drop.update(range(m.start(), m.end()))
            for mm in MARKS.finditer(text):
                drop.update(range(mm.start(), mm.end()))
        for pos, j in enumerate(idx):
            ch, box = P['chars'][j]
            if box is None or pos in drop:
                continue
            k = where(pi, ymid(box, P['h']))
            if k is None:
                continue
            if bad_char(ch):
                res[k]['bad'] += 1
            a = alnum(ch)
            if a:
                res[k]['ms'][a] += 1
                res[k]['pos'].append((pi, round(ymid(box, P['h']) / 4), box[0], a))  # audit display only
    for pi, P in enumerate(pages):
        if not reg[pi]:
            continue
        comps = ink_components_a2(P['page'], P['chars'], scale) if coverage == 'A2' else ink_components(P['page'], P['chars'], scale)
        for c in comps:  # A3 (charter 12): A1 union coverage
            k = where(pi, (c['y0'] + c['y1']) / 2)
            if k is None:
                continue
            if c['h'] > MAX_H and c['w'] > MAX_W:
                res[k]['fig'] = True
            elif c['uncovered'] and is_glyph(c['h'], c['w'], c['area']):
                res[k]['unc'] += 1
    out = {}
    for k, v in res.items():
        reasons = []
        if v['unc']:
            reasons.append('uncovered glyphs: %d' % v['unc'])
        if v['bad']:
            reasons.append('unmapped chars: %d' % v['bad'])
        if v['fig']:
            reasons.append('figure')
        if v['section']:
            reasons.append('section boundary')
        out[k] = {'eligible': not reasons, 'reasons': reasons, 'uncovered': v['unc'], 'bad_chars': v['bad'], 'figure': v['fig'],
                  'alnum_ms': ''.join(sorted(v['ms'].elements())),
                  'audit_text': ' '.join(''.join(c for *_, c in g) for g in _rows(sorted(v['pos'])))}
    return out


# ---------------------------------------------------------------- Word
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
V = '{urn:schemas-microsoft-com:vml}'
OBJ = {W + 'object': 'w:object', W + 'pict': 'w:pict', W + 'drawing': 'w:drawing', V + 'imagedata': 'v:imagedata'}


def docx(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    root = ET.fromstring(z.read('word/document.xml'))
    paras = []
    for p in root.iter(W + 'p'):
        text = ''.join((t.text or '') for t in p.iter() if t.tag in (W + 't', M + 't'))
        objs = sorted({OBJ[e.tag] for e in p.iter() if e.tag in OBJ})
        paras.append((text.strip(), objs))
    lines = [(t, o) for t, o in paras if t or o]  # empty paragraphs that carry an object still count for their region
    keys = key_sequence([t for t, _ in lines])
    res = {}
    for n, (key, i) in enumerate(keys):
        j = keys[n + 1][1] if n + 1 < len(keys) else len(lines)
        objs = sorted({o for _, os_ in lines[i:j] for o in os_})
        res[key] = {'eligible': not objs, 'reasons': ['embedded: ' + ','.join(objs)] if objs else [], 'figure': 'w:drawing' in objs,
                    'objects': objs}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', required=True, help='RV1 split json (dev/val lists with sha, kind)')
    ap.add_argument('--part', default='dev')
    ap.add_argument('--truth', required=True, help='v1 truth json (for the key check)')
    ap.add_argument('--files', help='SHA-verified working copies <sha>.pdf|docx; else read via the CC1 gateway')
    ap.add_argument('--out', required=True)
    ap.add_argument('--rule', default='A1', choices=['A1', 'A2', 'A3'])
    a = ap.parse_args()
    sp = json.load(open(a.split, encoding='utf8'))
    tr = json.load(open(a.truth, encoding='utf8'))
    gw = None
    out = {}
    for d in sp[a.part]:
        if d['kind'] == 'scan':
            continue
        f = a.files and os.path.join(a.files, d['sha'] + ('.docx' if d['kind'] == 'docx' else '.pdf'))
        if f and os.path.exists(f):
            data = open(f, 'rb').read()
        else:
            if gw is None:
                sys.path.insert(0, r"D:\workshop\vce-central\bin")
                from access import project
                gw = project('TITAN')
            data = gw.read(d['sha'])
        assert hashlib.sha256(data).hexdigest() == d['sha'], d['sha']
        r = docx(data) if d['kind'] == 'docx' else (native_a2(data, coverage=a.rule) if a.rule in ('A2', 'A3') else native(data))
        v1 = set(tr[d['sha']]['question_alnum'])
        match = set(r) == v1
        if not match:
            for k in r:
                r[k]['eligible'] = False
                r[k]['reasons'] = r[k]['reasons'] + ['key set differs from v1 truth']
        out[d['sha']] = {'kind': d['kind'], 'keys_match_v1': match, 'v1_keys': len(v1), 'questions': r}
        el = sum(1 for k, v in r.items() if v['eligible'] and len(v.get('alnum_ms') or tr[d['sha']]['question_alnum'].get(k, '')) >= 20)
        print(d['sha'][:12], d['kind'], 'keys', len(r), 'v1', len(v1), 'match' if match else 'MISMATCH', 'eligible(>=20ch)', el, flush=True)
    json.dump({'amendment': a.rule, 'params': dict(dpi=DPI, ink=INK, dilate=DILATE, min_area=MIN_AREA, min_h=MIN_H, max_h=MAX_H, max_w=MAX_W),
               'docs': out}, open(a.out, 'w', encoding='utf8'), indent=0)


if __name__ == '__main__':
    main()

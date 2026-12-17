"""OMNIVISION RV1 tier-1 objective truth from native text layers (charter section 3.1).

Reads authorised Dev objects only through the CC1 gateway (role TITAN). Output contains protected text, so it is
written to the evidence directory given by --out and must never be committed.

Per document:
  pages[i].alnum   lower-case alphanumeric string of the page text layer (order kept)
  heads            ordered list of (page, question number) for lines that start with 'Question N'
  marks            {question number: marks} when the header line or the next line states '(N marks)' / 'N marks'
  total_marks      from the cover ('Total ... N marks' / 'N marks in total'), else None
Scans have no tier-1 truth (they get tier 2 only); docx is read from word/document.xml.
"""
import argparse, io, json, re, sys, zipfile, hashlib, xml.etree.ElementTree as ET

sys.path.insert(0, r"D:\workshop\vce-central\bin")
from access import project  # noqa: E402

HEAD = re.compile(r'^\s*Question\s+(\d{1,2})\b(.*)$')
MARKS = re.compile(r'\(?\s*(\d{1,2})\s+marks?\s*\)?', re.I)
TOTAL = re.compile(r'(?:total[^\n]{0,40}?(\d{2,3})\s*marks|(\d{2,3})\s*marks\s+in\s+total)', re.I)
alnum = lambda t: re.sub(r'[^0-9a-z]', '', t.lower())


def lines_from_pdf(data):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    pages = []
    for i in range(len(doc)):
        tp = doc[i].get_textpage()
        pages.append(tp.get_text_bounded())
    return pages


def lines_from_docx(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    root = ET.fromstring(z.read('word/document.xml'))
    W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
    paras = []
    for p in root.iter(W + 'p'):
        paras.append(''.join((t.text or '') for t in p.iter() if t.tag in (W + 't', M + 't')))
    return ['\n'.join(paras)]  # docx has no fixed pages: one logical page


def truth(pages):
    heads, marks, prev = [], {}, None
    for pi, text in enumerate(pages):
        ls = [l.strip() for l in text.splitlines() if l.strip()]
        for li, l in enumerate(ls):
            m = HEAD.match(l)
            if m:
                q = int(m.group(1))
                if re.search(r'contin|cont\W', l.lower()):
                    continue
                heads.append((pi, q))
                mm = MARKS.search(m.group(2)) or (MARKS.fullmatch(ls[li + 1]) if li + 1 < len(ls) else None)
                if mm:
                    marks[q] = int(mm.group(1))
    # sections: numbering restarts at 1 (e.g. Section A multiple choice, then Section B); repeated headers
    # ('Question 6 - continued', '(cont)') collapse. The text-layer order can be off, so a section is judged as a set.
    secs, cur = [], []
    for _, q in heads:
        if q == 1 and cur and 1 in cur:
            secs.append(cur); cur = []
        if q not in cur:
            cur.append(q)
    if cur: secs.append(cur)
    qids = [(si, q) for si, sec in enumerate(secs) for q in sorted(sec)]
    sec_ok = bool(secs) and all(sorted(sec) == list(range(1, max(sec) + 1)) for sec in secs)
    allt = '\n'.join(pages[:2])
    tm = TOTAL.search(allt)
    total = int(tm.group(1) or tm.group(2)) if tm else None
    nums = [q for _, q in heads]
    return {'pages': [{'alnum': alnum(t)} for t in pages], 'heads': heads, 'marks': marks,
            'total_marks': total, 'n_questions': len(qids), 'chain_contiguous': sec_ok, 'sections': [sorted(x) for x in secs],
            'question_ids': qids,
            'marks_sum_matches_total': (total is not None and len(marks) == len(nums) and sum(marks.values()) == total)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    c = project('TITAN')
    sp = json.load(open(a.split, encoding='utf8'))
    res, summ = {}, []
    for part in ('dev', 'val'):
        for d in sp[part]:
            if d['kind'] == 'scan':
                continue
            data = c.read(d['sha'])
            assert hashlib.sha256(data).hexdigest() == d['sha']
            pages = lines_from_docx(data) if d['kind'] == 'docx' else lines_from_pdf(data)
            t = truth(pages)
            t.update(split=part, kind=d['kind'])
            res[d['sha']] = t
            summ.append((part, d['kind'], t['n_questions'], t['chain_contiguous'], t['total_marks'], t['marks_sum_matches_total']))
    json.dump(res, open(a.out, 'w', encoding='utf8'))
    for part in ('dev', 'val'):
        for kind in ('native', 'docx'):
            s = [x for x in summ if x[0] == part and x[1] == kind]
            print(part, kind, 'docs', len(s), 'with questions', sum(1 for x in s if x[2]), 'contiguous chain', sum(1 for x in s if x[3]),
                  'total stated', sum(1 for x in s if x[4]), 'marks sum = total', sum(1 for x in s if x[5]), 'questions', sum(x[2] for x in s))


if __name__ == '__main__':
    main()

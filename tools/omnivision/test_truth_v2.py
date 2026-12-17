"""Synthetic checks for truth_v2 eligibility (charter A1). Run with an interpreter that has pypdfium2 + scipy."""
import ctypes, io, os, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import truth_v2 as T  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402
import pypdfium2.raw as R  # noqa: E402

fails = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        fails.append(name)


def text(doc, page, s, x, y, size=11):
    font = R.FPDFText_LoadStandardFont(doc.raw, b'Helvetica')
    obj = R.FPDFPageObj_NewTextObj(doc.raw, b'Helvetica', ctypes.c_float(size))
    ws = (s + '\0').encode('utf-16-le')
    R.FPDFText_SetText(obj, ctypes.cast(ctypes.c_char_p(ws), ctypes.POINTER(R.FPDF_WCHAR)))
    R.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, y)
    R.FPDFPage_InsertObject(page.raw, obj)
    return font


def rect(page, x, y, w, h, fill=True, width=1.0):
    obj = R.FPDFPageObj_CreateNewRect(ctypes.c_float(x), ctypes.c_float(y), ctypes.c_float(w), ctypes.c_float(h))
    R.FPDFPageObj_SetFillColor(obj, 0, 0, 0, 255)
    R.FPDFPageObj_SetStrokeColor(obj, 0, 0, 0, 255)
    R.FPDFPageObj_SetStrokeWidth(obj, ctypes.c_float(width))
    R.FPDFPath_SetDrawMode(obj, R.FPDF_FILLMODE_ALTERNATE if fill else R.FPDF_FILLMODE_NONE, 0 if fill else 1)
    R.FPDFPage_InsertObject(page.raw, obj)


def build(extra):
    doc = pdfium.PdfDocument.new()
    page = doc.new_page(595, 842)
    text(doc, page, 'Question 1', 60, 780)
    text(doc, page, 'Solve 2x + 3 = 7 for x.', 60, 760)
    text(doc, page, 'Question 2', 60, 500)
    text(doc, page, 'Find the value of k.', 60, 480)
    extra(doc, page)
    R.FPDFPage_GenerateContent(page.raw)
    buf = io.BytesIO(); doc.save(buf)
    return buf.getvalue()


# 1 clean page: both questions eligible
r = T.native(build(lambda d, p: None))
check('clean: keys 0:1 0:2', set(r) == {'0:1', '0:2'})
check('clean: both eligible', all(v['eligible'] for v in r.values()))

# 2 a glyph drawn as a path (not in the text layer) inside Q2's region -> Q2 not eligible, Q1 unaffected
r = T.native(build(lambda d, p: rect(p, 200, 470, 4, 7)))
check('path glyph: Q2 ineligible', not r['0:2']['eligible'] and r['0:2']['uncovered'] >= 1)
check('path glyph: Q1 eligible', r['0:1']['eligible'])

# 3 a thin horizontal rule (fraction bar / underline) is ignored
r = T.native(build(lambda d, p: rect(p, 60, 740, 200, 0.8)))
check('thin rule: Q1 eligible', r['0:1']['eligible'])

# 4 a large figure box is a figure, not a glyph
r = T.native(build(lambda d, p: rect(p, 100, 560, 150, 120, fill=False, width=1.5)))
check('figure: Q1 eligible', r['0:1']['eligible'])
check('figure: flagged', r['0:1']['figure'] is True)

# 5 a path glyph overlapping a text char box counts as covered
r = T.native(build(lambda d, p: rect(p, 62, 761, 3, 6)))
check('glyph under text box: Q1 eligible', r['0:1']['eligible'])

# 6 code point rule
check('bad chars', all(T.bad_char(c) for c in '\ufffd\ue001\x02') and not any(T.bad_char(c) for c in 'a2\n\t\u03c0'))
check('glyph size rule', T.is_glyph(12, 8, 40) and not T.is_glyph(2, 40, 60) and not T.is_glyph(30, 2, 50)
      and not T.is_glyph(80, 80, 900) and not T.is_glyph(6, 2, 4))


# 7 Word: object in Q2 paragraphs -> Q2 ineligible; OMML allowed
def mkdocx(body):
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
           'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:v="urn:schemas-microsoft-com:vml"><w:body>'
           + body + '</w:body></w:document>')
    b = io.BytesIO(); z = zipfile.ZipFile(b, 'w'); z.writestr('word/document.xml', xml); z.close()
    return b.getvalue()


P = lambda t: '<w:p><w:r><w:t>%s</w:t></w:r></w:p>' % t
body = (P('Question 1') + '<w:p><w:r><w:t>Solve </w:t></w:r><m:oMath><m:r><m:t>x+1=2</m:t></m:r></m:oMath></w:p>'
        + P('Question 2') + '<w:p><w:r><w:object><v:imagedata/></w:object></w:r></w:p>' + P('Question 3') + P('Plain text'))
r = T.docx(mkdocx(body))
check('docx: OMML eligible', r['0:1']['eligible'])
check('docx: OLE ineligible', not r['0:2']['eligible'] and 'w:object' in r['0:2']['objects'])
check('docx: after object eligible', r['0:3']['eligible'])


# ---------------- A2 (charter section 10)
def build_pages(fill):
    doc = pdfium.PdfDocument.new()
    for i in range(3):
        page = doc.new_page(595, 842)
        fill(doc, page, i)
        R.FPDFPage_GenerateContent(page.raw)
    buf = io.BytesIO(); doc.save(buf)
    return buf.getvalue()


def fill(doc, page, i, extra=None):
    text(doc, page, str(i + 1), 290, 20)                     # page number in bottom band, on 3 pages
    text(doc, page, 'Exam booklet header', 60, 820)          # header band, on 3 pages
    if i == 0:
        text(doc, page, 'Question 1 (2 marks)', 60, 760)
        text(doc, page, 'Solve for x.', 60, 740)
        text(doc, page, 'Question 2', 60, 500)
        text(doc, page, 'Find the value of k.', 60, 480)
        text(doc, page, 'x = 7', 80, 720)                    # maths emitted last in the stream, printed in Q1
        text(doc, page, '8', 80, 700)                        # number-only body line (e.g. a denominator)
    if extra:
        extra(doc, page, i)


r = T.native_a2(build_pages(fill))
check('A2 keys', set(r) == {'0:1', '0:2'})
check('A2 out-of-stream maths assigned to Q1 by position', sorted(r['0:1']['alnum_ms']) == sorted('solveforx' + 'x7' + '8'))
check('A2 header token and marks dropped, furniture dropped', r['0:1']['eligible'] and 'q' not in r['0:1']['alnum_ms'])
check('A2 Q2 multiset', sorted(r['0:2']['alnum_ms']) == sorted('findthevalueofk'))

r = T.native_a2(build_pages(lambda d, p, i: fill(d, p, i, lambda d, p, i: i == 0 and text(d, p, 'SECTION B', 60, 600))))
check('A2 section line -> Q1 ineligible', not r['0:1']['eligible'] and 'section boundary' in r['0:1']['reasons'])

r = T.native_a2(build_pages(lambda d, p, i: fill(d, p, i, lambda d, p, i: i == 0 and rect(p, 100, 560, 150, 120, fill=False, width=1.5))))
check('A2 figure -> Q1 ineligible', not r['0:1']['eligible'] and r['0:1']['figure'])


def tall(d, p, i):
    if i == 0:
        text(d, p, '\u222b', 300, 600, size=60)              # tall integral glyph
        rect(p, 318, 640, 3, 5)                              # small path glyph inside its box (a limit drawn as a path)
r = T.native_a2(build_pages(lambda d, p, i: fill(d, p, i, tall)))
check('A2 tall char box does not cover a small path glyph', r['0:1']['uncovered'] >= 1 and not r['0:1']['eligible'])

# A3: geometric text with A1 coverage
r = T.native_a2(build_pages(fill), coverage='A3')
check('A3 out-of-stream maths assigned by position', sorted(r['0:1']['alnum_ms']) == sorted('solveforx' + 'x7' + '8') and r['0:1']['eligible'])
r = T.native_a2(build_pages(lambda d, p, i: fill(d, p, i, tall)), coverage='A3')
check('A3 known risk: tall box covers small path glyph (left to the audit)', r['0:1']['uncovered'] == 0)

print('fails', len(fails))
sys.exit(1 if fails else 0)

r"""HYPERION HB1: held-out cross-typesetter benchmark with exact references.

Every item is one exam question built from a structure template with seeded random parameters. The same item is
typeset several ways (Typst with different math fonts / body fonts / layouts, and Word OMML), so a mechanism that
only fits one publishing technology shows up as a gap between renderings of identical mathematics.

Checks are generated together with the documents, before any engine version is run on them (pre-registration):
  has   canonical TeX fragments that must appear in the question (TeX canonicalised, see score_bench.canon)
  lacks canonical fragments that must not appear
  words prose phrases that must appear with their spaces (whitespace collapsed only)
  part  {label: phrase} the phrase must be in that part; lacks_part {label: phrase} must not
  alnum the multiset of letters/digits the question must carry (TeX command names ignored): nothing lost or invented
Counterexamples (tag 'counter') look like a structure a rule targets but are not that structure.

Usage: python -I -X utf8 tools/hyperion/make_bench.py --out DIR [--seeds 1,2]
Typst comes from the ATHENA publishing runtime (read-only, via PYTHONPATH); python-docx writes the Word files.
"""
import argparse
import hashlib
import json
import os
import random
import sys

from docx import Document
from docx.oxml import parse_xml
from docx.shared import Pt

M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'


# ---------- OMML builders (Word) ----------
def r(t):
    t = t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return f'<m:r><m:t xml:space="preserve">{t}</m:t></m:r>'


def rt(t):  # upright text run inside math
    t = t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return f'<m:r><m:rPr><m:sty m:val="p"/></m:rPr><m:t xml:space="preserve">{t}</m:t></m:r>'


def e(*xs):
    return '<m:e>' + ''.join(xs) + '</m:e>'


def frac(n, d):
    return f'<m:f><m:num>{n}</m:num><m:den>{d}</m:den></m:f>'


def rad(x):
    return f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/>{e(x)}</m:rad>'


def sup(b, s):
    return f'<m:sSup>{e(b)}<m:sup>{s}</m:sup></m:sSup>'


def delim(x, beg='(', end=')'):
    return f'<m:d><m:dPr><m:begChr m:val="{beg}"/><m:endChr m:val="{end}"/></m:dPr>{e(x)}</m:d>'


def acc_vec(x):
    # v3 (before seeds 31-34): Word's vector arrow is an accent with U+20D7 over the letters
    return f'<m:acc><m:accPr><m:chr m:val="\u20d7"/></m:accPr>{e(x)}</m:acc>'


def cases(rows):
    arr = '<m:eqArr>' + ''.join(e(a, r('&'), b) for a, b in rows) + '</m:eqArr>'
    return f'<m:d><m:dPr><m:begChr m:val="{{"/><m:endChr m:val=""/></m:dPr>{e(arr)}</m:d>'


def mat(rows):
    body = ''.join('<m:mr>' + ''.join(e(r(c)) for c in row) + '</m:mr>' for row in rows)
    return delim(f'<m:m>{body}</m:m>')


def integral(lo, hi, body):
    return f'<m:nary><m:naryPr><m:chr m:val="∫"/></m:naryPr><m:sub>{r(lo)}</m:sub><m:sup>{r(hi)}</m:sup>{e(body)}</m:nary>'


def omath(x):
    return f'<m:oMath {M}>{x}</m:oMath>'


# ---------- items ----------
# Each template returns: typst body (question stem, parts), docx body (list of paragraphs: str or ('math', omml) or
# ('mixed', [str|omml...])), checks. Parts are (label, typst_text, docx_runs, marks).
def items(rng):
    out = []
    n = lambda a, b: rng.randint(a, b)

    a, b, c = n(2, 9), n(1, 9), n(1, 6)
    out.append(dict(tag='cases2', marks=3,
        typ=f'A function is defined by\n\n$ g(x) = cases({a} x + {b} & "if" x < {c}, {a * c + b} & "if" x >= {c}) $\n\nState the range of $g$.',
        doc=['A function is defined by', ('math', r('g(x)=') + cases([(r(f'{a}x+{b}'), rt('if ') + r(f'x<{c}')), (r(f'{a * c + b}'), rt('if ') + r(f'x≥{c}'))])), ('mixed', ['State the range of ', r('g'), '.'])],
        ref=f'A function is defined by g(x)= {a}x+{b} if x<{c} {a * c + b} if x {c} State the range of g',
        has=[r'\begin{cases}', f'{a}x+{b}&', f'x<{c}'], rows=('cases', 2)))

    a, b = n(2, 7), n(3, 9)
    out.append(dict(tag='cases3', marks=2,
        typ=f'The random variable $X$ has density\n\n$ f(x) = cases({a} x & "if" 0 <= x < 1, {b} - x & "if" 1 <= x <= 2, 0 & "otherwise") $\n\nFind $Pr(X < 1)$.',
        doc=['The random variable X has density', ('math', r('f(x)=') + cases([(r(f'{a}x'), rt('if ') + r('0≤x<1')), (r(f'{b}-x'), rt('if ') + r('1≤x≤2')), (r('0'), rt('otherwise'))])), 'Find Pr(X < 1).'],
        ref=f'The random variable X has density f(x)= {a}x if 0 x 1 {b}-x if 1 x 2 0 otherwise Find Pr(X 1)',
        has=[r'\begin{cases}', f'{b}-x&', 'otherwise'], rows=('cases', 3)))

    p, m = n(11, 49), n(2, 9) * 100
    out.append(dict(tag='sqrt_frac', marks=1,
        typ=f'The standard error is\n\n$ sqrt(0.{p} / {m}) $\n\nGive the value correct to two decimal places.',
        doc=['The standard error is', ('math', rad(frac(r(f'0.{p}'), r(f'{m}')))), 'Give the value correct to two decimal places.'],
        ref=f'The standard error is 0.{p} {m} Give the value correct to two decimal places',
        has=[rf'\sqrt{{\frac{{0.{p}}}{{{m}}}}}']))

    a, b = n(2, 30), n(2, 9)
    out.append(dict(tag='frac_sqrt', marks=1,
        typ=f'Simplify\n\n$ sqrt({a}) / {b} $\n\nexpressing the answer in simplest form.',
        doc=['Simplify', ('math', frac(rad(r(f'{a}')), r(f'{b}'))), 'expressing the answer in simplest form.'],
        ref=f'Simplify {a} {b} expressing the answer in simplest form',
        has=[rf'\frac{{\sqrt{{{a}}}}}{{{b}}}']))

    out.append(dict(tag='nested_frac', marks=2,
        typ='Write\n\n$ 1 / (1 + 1 / x) $\n\nas a single fraction.',
        doc=['Write', ('math', frac(r('1'), r('1+') + frac(r('1'), r('x')))), 'as a single fraction.'],
        ref='Write 1 1+1 x as a single fraction',
        has=[r'\frac{1}{1+\frac{1}{x}}']))

    k = n(2, 6)
    out.append(dict(tag='sentence', marks=2,
        typ=f'Let $f(x) = x^{k}$. The tangent touches the graph of $f$. $P$ is the point of contact. Find $P$.',
        doc=[('mixed', ['Let ', r(f'f(x)=') + sup(r('x'), r(f'{k}')), '. The tangent touches the graph of ', r('f'), '. ', r('P'), ' is the point of contact. Find ', r('P'), '.'])],
        ref=f'Let f(x)=x{k} The tangent touches the graph of f P is the point of contact Find P',
        lacks=['f.P'], words=['is the point of contact']))

    out.append(dict(tag='sentence_counter', marks=1, counter=True,
        typ='The vector $arrow(A B) = 3 i - 2 j$ is given, i.e. its length is known. Find $|arrow(A B)|$.',
        doc=[('mixed', ['The vector ', acc_vec(r('AB')) + r('=3i-2j'), ' is given, i.e. its length is known. Find ', r('|') + acc_vec(r('AB')) + r('|'), '.'])],
        ref='The vector AB=3i-2j is given i e its length is known Find AB',
        # v2 (before seeds 7-10): the arrow must survive; alnum alone cannot see invented dots or a lost accent
        words=['its length is known'], has=[r'\overrightarrow{AB}=3i-2j']))

    out.append(dict(tag='words', marks=1,
        typ='The ball remains inside the basin while its height and speed vary; a cosine model of the login times is used.',
        doc=['The ball remains inside the basin while its height and speed vary; a cosine model of the login times is used.'],
        ref='The ball remains inside the basin while its height and speed vary a cosine model of the login times is used',
        words=['remains inside', 'the basin', 'height and', 'a cosine model', 'the login times'], lacks=[r'\sin', r'\cos', r'\log', r'\tan']))

    long_a = 'Find the exact coordinates of every stationary point of the curve and state the nature of each point found.'
    out.append(dict(tag='parts_firstline', marks=5, parts=[
        ('a.', long_a, 3), ('b.', 'Sketch the curve.', 2)],
        typ='A curve has equation $y = x^3 - 3 x$.',
        doc=[('mixed', ['A curve has equation ', r('y=') + sup(r('x'), r('3')) + r('-3x'), '.'])],
        ref='A curve has equation y=x3-3x Find the exact coordinates of every stationary point of the curve and state the nature of each point found Sketch the curve',
        part={'a': 'state the nature of each point found'}, lacks_part={'b': 'nature of each point'}))

    out.append(dict(tag='continued', marks=3, pagebreak=True,
        typ='A particle moves along a straight line. Its velocity is $v(t) = 6 - 2 t$.',
        doc=[('mixed', ['A particle moves along a straight line. Its velocity is ', r('v(t)=6-2t'), '.'])],
        parts=[('a.', 'Find when the particle is at rest.', 1), ('b.', 'Find the distance travelled in the first four seconds.', 2)],
        ref='A particle moves along a straight line Its velocity is v(t)=6-2t Find when the particle is at rest Find the distance travelled in the first four seconds',
        lacks=['continued'], part={'b': 'distance travelled'}))

    a, b, c, d = (n(1, 9) for _ in range(4))
    out.append(dict(tag='matrix', marks=1,
        typ=f'Let\n\n$ A = mat({a}, {b}; {c}, {d}) $\n\nFind the determinant of $A$.',
        doc=['Let', ('math', r('A=') + mat([[str(a), str(b)], [str(c), str(d)]])), ('mixed', ['Find the determinant of ', r('A'), '.'])],
        ref=f'Let A= {a} {b} {c} {d} Find the determinant of A',
        has=[f'{a}&{b}\\\\{c}&{d}'], lacks=[r'\begin{cases}']))

    a = n(2, 9)
    out.append(dict(tag='setbuilder_counter', marks=1, counter=True,
        typ=f'Let $S = {{x in RR : x > {a}}}$. Describe $S$ in words.',
        doc=[('mixed', ['Let ', r('S={x∈R : x>' + str(a) + '}'), '. Describe ', r('S'), ' in words.'])],
        ref=f'Let S= x R x {a} Describe S in words',
        has=[f'x>{a}'], lacks=[r'\begin{cases}']))

    out.append(dict(tag='tall_paren', marks=1,
        typ='Evaluate the limit of\n\n$ (1 + 1 / n)^n $\n\nas $n$ increases without bound.',
        doc=['Evaluate the limit of', ('math', sup(delim(r('1+') + frac(r('1'), r('n'))), r('n'))), ('mixed', ['as ', r('n'), ' increases without bound.'])],
        ref='Evaluate the limit of 1+1 n n as n increases without bound',
        has=[r'(1+\frac{1}{n})^n']))

    a = n(2, 9)
    out.append(dict(tag='integral', marks=1,
        typ=f'Evaluate\n\n$ integral_0^{a} x^2 dif x $',
        doc=['Evaluate', ('math', integral('0', str(a), sup(r('x'), r('2')) + r('dx')))],
        ref=f'Evaluate 0 {a} x2 d x',
        has=[rf'\int_0^{a}', 'x^2']))

    out.append(dict(tag='exp_frac', marks=1,
        typ='Differentiate $y = x e^(-x / 2)$ with respect to $x$.',
        doc=[('mixed', ['Differentiate ', r('y=x') + sup(r('e'), r('-') + frac(r('x'), r('2'))), ' with respect to ', r('x'), '.'])],
        ref='Differentiate y=x e -x 2 with respect to x',
        has_any=[[r'e^{-\frac{x}{2}}', r'e^{-x/2}']]))
    return out


# ---------- Typst ----------
STYLES = {
    # name: (math font, body font, size, marks style)
    'T-ncm-libertinus': ('New Computer Modern Math', 'Libertinus Serif', 12, 'firstline'),
    'T-cambria': ('Cambria Math', 'Cambria', 11, 'lastline'),
    'T-ncm-times': ('New Computer Modern Math', 'Times New Roman', 11, 'paren'),
}


def typst_doc(qs, style):
    mfont, body, size, marks = STYLES[style]
    head = [
        '#set document(date: none)',
        f'#set text(font: "{body}", size: {size}pt, lang: "en")',
        f'#show math.equation: set text(font: "{mfont}")',
        '#set page(paper: "a4", margin: (x: 22mm, y: 24mm), header: [#text(size: 9pt)[HYPERION HB1 #h(1fr) Practice paper] #line(length: 100%, stroke: 0.5pt)])',
        '#let Pr = math.op("Pr")',
    ]
    if marks == 'firstline':
        head.append('#let part(l, t, m) = block(width: 100%, above: 12pt)[#grid(columns: (21pt, 1fr, 52pt), gutter: 5pt, [*#l*], t, align(right)[#m])]')
    elif marks == 'lastline':
        head.append('#let part(l, t, m) = block(width: 100%, above: 12pt)[#grid(columns: (21pt, 1fr), gutter: 5pt, [*#l*], [#t #h(1fr) #m])]')
    else:
        head.append('#let part(l, t, m) = block(width: 100%, above: 12pt)[#grid(columns: (21pt, 1fr), gutter: 5pt, [#l], [#t (#m)])]')
    out = head + ['#v(8mm)', '#text(size: 20pt, weight: "bold")[Practice paper]', '#pagebreak()']
    for i, q in enumerate(qs, 1):
        mk = f'{q["marks"]} mark' + ('s' if q['marks'] != 1 else '')
        if marks == 'paren':
            out.append(f'#block(above: 16pt, below: 10pt)[*Question {i}* ({mk})]')
        else:
            out.append(f'#block(width: 100%, above: 16pt, below: 10pt)[#text(size: 14pt, weight: "bold")[Question {i}] #h(1fr) {mk}]')
        out.append(q['typ'])
        for k, (l, t, pm) in enumerate(q.get('parts') or []):
            if q.get('pagebreak') and k == 1:
                out.append('#pagebreak()')
                out.append(f'#text(weight: "bold")[Question {i} (continued)]')
            out.append(f'#part([{l}], [{t}], [{pm} mark{"s" if pm != 1 else ""}])')
        out.append('')
    return '\n'.join(out)


# ---------- Word ----------
def docx_doc(qs, path):
    d = Document()
    st = d.styles['Normal']; st.font.name = 'Calibri'; st.font.size = Pt(11)
    d.add_paragraph('Practice paper')
    for i, q in enumerate(qs, 1):
        mk = f'{q["marks"]} mark' + ('s' if q['marks'] != 1 else '')
        p = d.add_paragraph(); run = p.add_run(f'Question {i} ({mk})'); run.bold = True
        for para in q['doc']:
            p = d.add_paragraph()
            if isinstance(para, str):
                p.add_run(para)
            elif para[0] == 'math':
                p._p.append(parse_xml(omath(para[1])))
            else:
                for piece in para[1]:
                    if piece.startswith('<m:'):
                        p._p.append(parse_xml(omath(piece)))
                    else:
                        p.add_run(piece)
        for l, t, pm in q.get('parts') or []:
            d.add_paragraph(f'{l} {t} ({pm} mark{"s" if pm != 1 else ""})')
    d.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--seeds', default='1,2')
    a = ap.parse_args()
    import typst
    os.makedirs(a.out, exist_ok=True)
    manifest = {'bench': 'HYPERION HB1', 'generator_sha256': hashlib.sha256(open(__file__, 'rb').read()).hexdigest(), 'docs': []}
    for seed in [int(s) for s in a.seeds.split(',')]:
        rng = random.Random(f'hb1-{seed}')
        qs = items(rng)
        rng.shuffle(qs)
        checks = []
        for i, q in enumerate(qs, 1):
            c = {k: q[k] for k in ('tag', 'ref', 'has', 'has_any', 'lacks', 'words', 'part', 'lacks_part', 'rows') if k in q}
            c['number'] = str(i); c['counter'] = bool(q.get('counter'))
            checks.append(c)
        for style in STYLES:
            name = f'hb1-s{seed}-{style}.pdf'
            src = typst_doc(qs, style)
            open(os.path.join(a.out, name[:-4] + '.typ'), 'w', encoding='utf-8').write(src)
            pdf = typst.compile(src.encode('utf-8'))
            open(os.path.join(a.out, name), 'wb').write(pdf)
            manifest['docs'].append({'rel': name, 'seed': seed, 'style': style, 'sha': hashlib.sha256(pdf).hexdigest(), 'checks': checks})
        name = f'hb1-s{seed}-W-omml.docx'
        docx_doc(qs, os.path.join(a.out, name))
        manifest['docs'].append({'rel': name, 'seed': seed, 'style': 'W-omml', 'sha': hashlib.sha256(open(os.path.join(a.out, name), 'rb').read()).hexdigest(), 'checks': checks})
    json.dump(manifest, open(os.path.join(a.out, 'manifest.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    split = {'note': 'HYPERION HB1 synthetic held-out bench (generated after freezing b1e98fe/4adfe9b/7ac82d5); not Split v4',
             'papers': [{'rel': d['rel'], 'sha': d['sha'], 'base': 'hyperion', 'set': 'dev', 'family': d['rel'][:-4], 'publisher': 'hyperion-synthetic',
                         'input_type': 'vce'} for d in manifest['docs']]}
    json.dump(split, open(os.path.join(a.out, 'split-hb1.json'), 'w', encoding='utf-8'), indent=1)
    print(len(manifest['docs']), 'documents')


if __name__ == '__main__':
    sys.exit(main())

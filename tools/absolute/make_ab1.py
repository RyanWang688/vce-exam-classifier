"""OPERATION TITAN ABSOLUTE - benchmark AB1 generator.

New templates that neither TITAN (HYPERION) nor PaddleOCR-VL was tuned on: integrals with limits, conditional
probability, 3x3 matrices, tables, multiple-choice options, figures (with true boxes from Typst's own layout),
cross-page parts, nested parts, sums, domains, root inequalities, vectors, absolute-value fractions, nested roots.
Three layouts: 'Question N' header, bare 'N.' numbering, two columns. Truth is the generator's own source.
Run with the ATHENA publishing python (typst package), without -I.
"""
import argparse, hashlib, json, os, random, sys

STYLES = {
    # name: (math font, body font, size, layout)
    'Q-ncm-libertinus': ('New Computer Modern Math', 'Libertinus Serif', 11, 'question'),
    'N-cambria': ('Cambria Math', 'Cambria', 11, 'numbered'),
    'C-ncm-times': ('New Computer Modern Math', 'Times New Roman', 10, 'twocol'),
}


def items(rng):
    n = rng.randint
    out = []
    # 1 integral with limits
    a = rng.choice([('pi/2', r'\frac{\pi}{2}', 'pi 2'), ('pi', r'\pi', 'pi'), ('pi/3', r'\frac{\pi}{3}', 'pi 3')])
    k = n(2, 5)
    out.append(dict(tag='integral_limits', marks=2,
        typ=f'Evaluate $ integral_0^({a[0]}) sin^2({k} x) dif x . $',
        has=[r'\int_0^{' + a[1] + r'}\sin^2(' + f'{k}x)dx'], ref=f'Evaluate 0 {a[2]} sin 2 {k}x dx'))
    # 2 conditional probability
    pa, pb, pab = rng.choice([(0.4, 0.5, 0.2), (0.6, 0.3, 0.15), (0.35, 0.7, 0.21)])
    out.append(dict(tag='cond_prob', marks=2,
        typ=f'Events $A$ and $B$ satisfy $Pr(A) = {pa}$, $Pr(B) = {pb}$ and $Pr(A inter B) = {pab}$. Find $Pr(A | B)$.',
        has=[f'\\Pr(A\\cap B)={pab}', r'\Pr(A|B)'], words=['Events', 'satisfy', 'Find'],
        ref=f'Events A and B satisfy Pr A {pa} Pr B {pb} and Pr A B {pab} Find Pr A B'))
    # 3 matrix 3x3 with negatives
    m = [[n(-5, 9) for _ in range(3)] for _ in range(3)]
    rows = ' ; '.join(', '.join(str(v) for v in r) for r in m)
    out.append(dict(tag='matrix3', marks=1,
        typ=f'Let $ M = mat({rows}) . $ Find $det(M)$.',
        has=[r'\begin{matrix}' + r'\\'.join('&'.join(str(v) for v in r) for r in m) + r'\end{matrix}'],
        ref='Let M ' + ' '.join(str(v) for r in m for v in r) + ' Find det M'))
    # 4 table
    xs = [0, 1, 2, 3]; ps = rng.choice([['0.1', '0.3', 'k', '0.2'], ['0.25', 'k', '0.15', '0.4'], ['k', '0.2', '0.35', '0.1']])
    cells = ', '.join(f'[{c}]' for c in ['$x$'] + [f'${v}$' for v in xs] + ['$Pr(X = x)$'] + [f'${p}$' for p in ps])
    out.append(dict(tag='table', marks=2,
        typ=f'The random variable $X$ has the probability distribution shown.\n\n#align(center, table(columns: 5, inset: 6pt, {cells}))\n\nFind the value of $k$.',
        table=[['x'] + [str(v) for v in xs], ['Pr(X=x)'] + ps], words=['probability distribution shown', 'Find the value of'],
        ref='The random variable X has the probability distribution shown x ' + ' '.join(map(str, xs)) + ' Pr X x ' + ' '.join(ps) + ' Find the value of k'))
    # 5 multiple choice with formula options
    c = n(2, 5)
    opts = [(f'e^({c} x)', f'e^{{{c}x}}'), (f'{c} x e^({c} x)', f'{c}xe^{{{c}x}}'), (f'(1 + {c} x) e^({c} x)', f'(1+{c}x)e^{{{c}x}}'),
            (f'x^2 e^({c} x)', f'x^2e^{{{c}x}}'), (f'(x + {c}) e^({c} x)', f'(x+{c})e^{{{c}x}}')]
    rng.shuffle(opts)
    out.append(dict(tag='mc_options', marks=1,
        typ=f'The derivative of $x e^({c} x)$ with respect to $x$ is\n\n' + '\n\n'.join(f'*{L}.* #h(4pt) ${o[0]}$' for L, o in zip('ABCDE', opts)),
        options=[[L, o[1]] for L, o in zip('ABCDE', opts)],
        ref=f'The derivative of xe {c}x with respect to x is ' + ' '.join(f'{L} ' + o[1].replace('{', ' ').replace('}', ' ').replace('^', ' ') for L, o in zip('ABCDE', opts))))
    # 6 figure (graph drawn in Typst) with parts
    px, py = rng.choice([(2, 4), (1, 3), (3, 2)])
    fig = ('block(width: 150pt, height: 110pt, stroke: none)[#context [#metadata(here().position()) <fig>]'
           '#place(dx: 10pt, dy: 95pt, line(length: 130pt, stroke: 0.8pt))'
           '#place(dx: 20pt, dy: 5pt, line(length: 100pt, angle: 90deg, stroke: 0.8pt))'
           '#place(dx: 142pt, dy: 90pt)[$x$] #place(dx: 23pt, dy: 0pt)[$y$] #place(dx: 10pt, dy: 97pt)[$O$]'
           '#place(dx: 20pt, dy: 15pt, path(stroke: 1pt, (0pt, 80pt), (30pt, 60pt), (60pt, 20pt), (90pt, 0pt)))'
           f'#place(dx: 66pt, dy: 30pt)[$({px}, {py})$]]')
    out.append(dict(tag='figure', marks=3, figure=True,
        typ=f'Part of the graph of $y = f(x)$ is shown below. The point $({px}, {py})$ lies on the graph.\n\n#align(center, {fig})',
        parts=[('a.', f'State the value of $f({px})$.', 1), ('b.', 'Sketch the graph of $y = f(-x)$ on the same axes.', 2)],
        words=['is shown below', 'lies on the graph'], part={'a': 'State the value of', 'b': 'on the same axes'},
        ref=f'Part of the graph of y f x is shown below The point {px} {py} lies on the graph x y O {px} {py} State the value of f {px} Sketch the graph of y f x on the same axes',
        ref_nofig=f'Part of the graph of y f x is shown below The point {px} {py} lies on the graph State the value of f {px} Sketch the graph of y f x on the same axes'))
    # 7 cross-page parts
    out.append(dict(tag='crosspage', marks=4, pagebreak=True,
        typ='A tank is being filled with water.',
        parts=[('a.', 'Find the rate at which the depth increases.', 2), ('b.', 'Hence find when the tank is full.', 2)],
        part={'a': 'rate at which the depth', 'b': 'when the tank is full'},
        ref='A tank is being filled with water Find the rate at which the depth increases Hence find when the tank is full'))
    # 8 nested parts
    out.append(dict(tag='nested_parts', marks=4,
        typ='Consider the function $f(x) = x^3 - 3 x$.',
        parts=[('a.', 'Find $f\'(x)$.', 1), ('b.', '#block[i. #h(4pt) Find the stationary points. #v(4pt) ii. #h(3pt) State their nature.]', 3)],
        part={'a': 'Find', 'b': 'stationary points'}, words=['State their nature'],
        ref="Consider the function f x x 3 3x Find f x i Find the stationary points ii State their nature"))
    # 9 sum
    out.append(dict(tag='sum', marks=1, typ='Show that $ sum_(k=1)^n k^2 = (n(n+1)(2n+1))/6 . $',
        has=[r'\sum_{k=1}^nk^2=\frac{n(n+1)(2n+1)}{6}'], ref='Show that k 1 n k 2 n n 1 2n 1 6'))
    # 10 domain / codomain
    b = n(2, 6)
    out.append(dict(tag='domain', marks=1,
        typ=f'Let $f: (-infinity, {b}] -> RR$, $f(x) = log_e (|x - {b}| + 1)$. State the range of $f$.',
        has=[f'(-\\infty,{b}]', f'\\log_e(|x-{b}|+1)'], words=['State the range of'],
        ref=f'Let f {b} R f x log e x {b} 1 State the range of f'))
    # 11 root inequality
    q = n(2, 5)
    out.append(dict(tag='root_ineq', marks=2, typ=f'Solve $e^(-{q} x) <= root(3, x)$ for $x > 0$.',
        has=[f'e^{{-{q}x}}\\le\\sqrt[3]{{x}}'], ref=f'Solve e {q}x 3 x for x 0'))
    # 12 vector
    i1, j1, k1 = n(2, 6), n(2, 6), n(2, 6)
    out.append(dict(tag='vector', marks=1,
        typ=f'Let $bold(a) = {i1} bold(i) - {j1} bold(j) + {k1} bold(k)$. Find $|bold(a)|$.',
        has=[f'a={i1}i-{j1}j+{k1}k'], ref=f'Let a {i1}i {j1}j {k1}k Find a'))
    # 13 absolute value of a fraction
    r = n(2, 5)
    out.append(dict(tag='abs_frac', marks=2, typ=f'Solve $ abs((x - 1)/(x + {r})) < 3 . $',
        has=[f'|\\frac{{x-1}}{{x+{r}}}|<3'], ref=f'Solve x 1 x {r} 3'))
    # 14 nested roots
    s = n(2, 7)
    out.append(dict(tag='nested_root', marks=1, typ=f'Differentiate $sqrt(x^2 + sqrt(x + {s}))$.',
        has=[f'\\sqrt{{x^2+\\sqrt{{x+{s}}}}}'], ref=f'Differentiate x 2 x {s}'))
    return out


def typst_doc(qs, style):
    mfont, body, size, layout = STYLES[style]
    head = [
        '#set document(date: none)',
        f'#set text(font: "{body}", size: {size}pt, lang: "en")',
        f'#show math.equation: set text(font: "{mfont}")',
        '#set page(paper: "a4", margin: (x: 20mm, y: 22mm), header: [#text(size: 8pt)[ABSOLUTE AB1 #h(1fr) Trial examination] #line(length: 100%, stroke: 0.4pt)])',
        '#let Pr = math.op("Pr")',
        '#let part(l, t, m) = block(width: 100%, above: 10pt)[#grid(columns: (18pt, 1fr, 46pt), gutter: 4pt, [*#l*], t, align(right)[#m])]',
    ]
    out = head + ['#v(8mm)', '#text(size: 18pt, weight: "bold")[Trial examination]', '#pagebreak()']
    if layout == 'twocol':
        out.append('#show: rest => columns(2, gutter: 10mm, rest)')
    for i, q in enumerate(qs, 1):
        mk = f'{q["marks"]} mark' + ('s' if q['marks'] != 1 else '')
        if layout == 'numbered':
            out.append(f'#block(above: 16pt, below: 8pt)[*{i}.* #h(6pt) #text(size: 9pt)[({mk})]]')
        else:
            out.append(f'#block(width: 100%, above: 16pt, below: 8pt)[#text(size: 13pt, weight: "bold")[Question {i}] #h(1fr) {mk}]')
        out.append(q['typ'])
        for k, (l, t, pm) in enumerate(q.get('parts') or []):
            if q.get('pagebreak') and k == 1:
                out.append('#colbreak()' if layout == 'twocol' else '#pagebreak()')
                out.append(f'#text(weight: "bold")[{"Question " if layout != "numbered" else ""}{i} (continued)]')
            out.append(f'#part([{l}], [{t}], [{pm} mark{"s" if pm != 1 else ""}])')
        out.append('')
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--seeds', required=True)
    a = ap.parse_args()
    import typst
    os.makedirs(a.out, exist_ok=True)
    man = {'bench': 'ABSOLUTE AB1', 'generator_sha256': hashlib.sha256(open(__file__, 'rb').read()).hexdigest(), 'docs': []}
    for seed in [int(s) for s in a.seeds.split(',')]:
        rng = random.Random(f'ab1-{seed}')
        qs = items(rng)
        rng.shuffle(qs)
        checks = []
        for i, q in enumerate(qs, 1):
            c = {k: q[k] for k in ('tag', 'ref', 'ref_nofig', 'has', 'words', 'part', 'table', 'options', 'marks', 'figure') if k in q}
            c['number'] = str(i); c['parts'] = [l.strip('.') for l, _, _ in q.get('parts') or []]
            checks.append(c)
        for style in STYLES:
            name = f'ab1-s{seed}-{style}'
            src = typst_doc(qs, style)
            open(os.path.join(a.out, name + '.typ'), 'w', encoding='utf-8').write(src)
            pdf = typst.compile(src.encode('utf-8'))
            open(os.path.join(a.out, name + '.pdf'), 'wb').write(pdf)
            pos = json.loads(typst.query(src.encode('utf-8'), '<fig>', field='value'))
            figs = [{'page': p['page'] - 1, 'x': float(str(p['x']).rstrip('pt')), 'y': float(str(p['y']).rstrip('pt')), 'w': 150.0, 'h': 110.0} for p in pos]
            man['docs'].append({'rel': name + '.pdf', 'seed': seed, 'style': style, 'sha': hashlib.sha256(pdf).hexdigest(), 'figures_pt': figs, 'checks': checks})
    json.dump(man, open(os.path.join(a.out, 'manifest.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    split = {'note': 'ABSOLUTE AB1 synthetic bench; not Split v4',
             'papers': [{'rel': d['rel'], 'sha': d['sha'], 'base': 'ab1', 'set': 'dev', 'family': d['rel'][:-4], 'publisher': 'ab1-synthetic', 'input_type': 'vce'} for d in man['docs']]}
    json.dump(split, open(os.path.join(a.out, 'split.json'), 'w', encoding='utf-8'), indent=1)
    print(len(man['docs']), 'documents')


if __name__ == '__main__':
    sys.exit(main())

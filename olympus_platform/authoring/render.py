"""Typeset original examinations (student and teacher editions) with Typst (olympus-press/2).

Figures are drawn here from the item's own hidden definitions, so a graph can never disagree with the
mathematics the answers were verified against. The formula sheet is OLYMPUS's own list of standard results.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import sympy as sp

from olympus_platform.authoring import safe_math as SM

PRESS = "olympus-press/2"

FORMULA_SHEET = r"""
#align(center)[#text(size: 14pt, weight: "bold")[Formula sheet]]
#v(4pt)
#text(size: 9.5pt)[
*Mensuration* \
area of a trapezium: $1/2 (a + b) h$ #h(1fr) curved surface area of a cylinder: $2 pi r h$ \
volume of a cylinder: $pi r^2 h$ #h(1fr) volume of a cone: $1/3 pi r^2 h$ \
volume of a pyramid: $1/3 A h$ #h(1fr) volume of a sphere: $4/3 pi r^3$ \
area of a triangle: $1/2 b c sin(A)$ \
#v(4pt)
*Calculus* \
$d/(d x)(x^n) = n x^(n-1)$ #h(1fr) $integral x^n dif x = 1/(n+1) x^(n+1) + c, quad n != -1$ \
$d/(d x)((a x+b)^n) = a n (a x+b)^(n-1)$ #h(1fr) $integral (a x+b)^n dif x = 1/(a(n+1)) (a x+b)^(n+1) + c, quad n != -1$ \
$d/(d x)(e^(a x)) = a e^(a x)$ #h(1fr) $integral e^(a x) dif x = 1/a e^(a x) + c$ \
$d/(d x)(log_e (x)) = 1/x$ #h(1fr) $integral 1/x dif x = log_e (x) + c, quad x > 0$ \
$d/(d x)(sin(a x)) = a cos(a x)$ #h(1fr) $integral sin(a x) dif x = -1/a cos(a x) + c$ \
$d/(d x)(cos(a x)) = -a sin(a x)$ #h(1fr) $integral cos(a x) dif x = 1/a sin(a x) + c$ \
$d/(d x)(tan(a x)) = a / (cos^2(a x))$ \
product rule: $d/(d x)(u v) = u (d v)/(d x) + v (d u)/(d x)$ #h(1fr) quotient rule: $d/(d x)(u/v) = (v (d u)/(d x) - u (d v)/(d x))/v^2$ \
chain rule: $(d y)/(d x) = (d y)/(d u) (d u)/(d x)$ #h(1fr) Newton's method: $x_(n+1) = x_n - f(x_n)/(f'(x_n))$ \
trapezium rule: $1/2 h [f(x_0) + 2 f(x_1) + dots + 2 f(x_(n-1)) + f(x_n)]$ \
#v(4pt)
*Probability and statistics* \
$Pr(A) = 1 - Pr(A')$ #h(1fr) $Pr(A union B) = Pr(A) + Pr(B) - Pr(A inter B)$ #h(1fr) $Pr(A | B) = Pr(A inter B)/Pr(B)$ \
mean: $mu = E(X)$ #h(1fr) variance: $"var"(X) = sigma^2 = E((X - mu)^2) = E(X^2) - mu^2$ \
discrete: $Pr(X = x) = p(x)$, $mu = sum x p(x)$, $sigma^2 = sum (x - mu)^2 p(x)$ \
continuous: $Pr(a < X < b) = integral_a^b f(x) dif x$, $mu = integral_(-infinity)^infinity x f(x) dif x$,
$sigma^2 = integral_(-infinity)^infinity (x - mu)^2 f(x) dif x$ \
binomial: $Pr(X = x) = binom(n, x) p^x (1-p)^(n-x)$, $mu = n p$, $sigma^2 = n p (1 - p)$ \
sample proportion: $hat(P) = X/n$, $E(hat(P)) = p$, $"sd"(hat(P)) = sqrt((p(1-p))/n)$ \
approximate confidence interval for $p$: $(hat(p) - z sqrt((hat(p)(1-hat(p)))/n), hat(p) + z sqrt((hat(p)(1-hat(p)))/n))$
]
"""


def _nice_step(span: float) -> float:
    raw = span / 6
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _curve(text: str, names: dict):
    """A figure function -> (label, variable, expression). The author may write a definition's name (f) or its rule
    (x**3 - 3*x + 2); a rule equal to a definition takes that definition's label. None when it cannot be drawn."""
    f = names.get(text)
    if isinstance(f, sp.Lambda):
        return text, f.variables[0], f.expr
    try:
        expr = SM.evaluate(text, names)
    except Exception:  # noqa: BLE001 - unreadable model text is reported by the caller
        return None
    if isinstance(expr, sp.Lambda):
        expr = expr.expr
    if not isinstance(expr, sp.Expr) or len(expr.free_symbols) > 1:
        return None
    var = next(iter(expr.free_symbols), sp.Symbol("x", real=True))
    for name, d in names.items():
        if isinstance(d, sp.Lambda) and sp.simplify(d.expr.subs(d.variables[0], var) - expr) == 0:
            return name, d.variables[0], d.expr
    return "", var, expr


def figure_svg(item: dict) -> str | None:
    """The item's figure, or None when there is none or when any listed function cannot be drawn."""
    fig = item.get("figure") or {}
    if not fig.get("show") or not fig.get("functions"):
        return None
    names = SM.define(item["definitions"])
    x0, x1, y0, y1 = float(fig["x_min"]), float(fig["x_max"]), float(fig["y_min"]), float(fig["y_max"])
    if not (x1 > x0 and y1 > y0):
        return None
    curves = [_curve(t, names) for t in fig["functions"]]
    if None in curves:
        return None
    axis_name = str(curves[0][1])
    W, H, P = 420, 300, 34
    sx = lambda v: P + (v - x0) / (x1 - x0) * (W - 2 * P)
    sy = lambda v: H - P - (v - y0) / (y1 - y0) * (H - 2 * P)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="serif" font-size="12">']
    ax_y = min(max(0.0, x0), x1)
    ax_x = min(max(0.0, y0), y1)
    out.append(f'<line x1="{P}" y1="{sy(ax_x):.1f}" x2="{W - P + 10}" y2="{sy(ax_x):.1f}" stroke="black" stroke-width="0.8"/>')
    out.append(f'<line x1="{sx(ax_y):.1f}" y1="{H - P}" x2="{sx(ax_y):.1f}" y2="{P - 10}" stroke="black" stroke-width="0.8"/>')
    out.append(f'<text x="{W - P + 12}" y="{sy(ax_x) + 4:.1f}" font-style="italic">{axis_name}</text>')
    out.append(f'<text x="{sx(ax_y) - 4:.1f}" y="{P - 14}" font-style="italic">y</text>')
    for axis, lo, hi in (("x", x0, x1), ("y", y0, y1)):
        st = _nice_step(hi - lo)
        v = math.ceil(lo / st) * st
        while v <= hi + 1e-9:
            if abs(v) > 1e-9:
                lab = f"{v:g}"
                if axis == "x":
                    out.append(f'<line x1="{sx(v):.1f}" y1="{sy(ax_x) - 3:.1f}" x2="{sx(v):.1f}" y2="{sy(ax_x) + 3:.1f}" stroke="black" stroke-width="0.6"/>')
                    out.append(f'<text x="{sx(v) - 4:.1f}" y="{sy(ax_x) + 15:.1f}">{lab}</text>')
                else:
                    out.append(f'<line x1="{sx(ax_y) - 3:.1f}" y1="{sy(v):.1f}" x2="{sx(ax_y) + 3:.1f}" y2="{sy(v):.1f}" stroke="black" stroke-width="0.6"/>')
                    out.append(f'<text x="{sx(ax_y) - 8 - 6 * len(lab):.1f}" y="{sy(v) + 4:.1f}">{lab}</text>')
            v += st
    out.append(f'<text x="{sx(ax_y) - 12:.1f}" y="{sy(ax_x) + 15:.1f}" font-style="italic">O</text>')
    for fname, var, expr in curves:
        fn = sp.lambdify(var, expr, "math")
        segs, cur = [], []
        for i in range(401):
            xv = x0 + (x1 - x0) * i / 400
            try:
                yv = float(fn(xv))
            except (ValueError, ZeroDivisionError, OverflowError, TypeError):
                yv = float("nan")
            if math.isfinite(yv) and y0 - 1e-9 <= yv <= y1 + 1e-9:
                cur.append(f"{sx(xv):.1f},{sy(yv):.1f}")
            elif cur:
                segs.append(cur)
                cur = []
        if cur:
            segs.append(cur)
        for sgm in segs:
            if len(sgm) > 1:
                out.append(f'<polyline points="{" ".join(sgm)}" fill="none" stroke="black" stroke-width="1.6"/>')
        if not any(len(sgm) > 1 for sgm in segs):
            return None
        if fname:
            pts = [tuple(map(float, q.split(","))) for q in segs[-1]]
            lx = pts[-1][0]
            ly = min(q[1] for q in pts if q[0] >= lx - 28)  # above the end of a falling curve, not across it
            out.append(f'<text x="{lx - 24:.1f}" y="{ly - 6:.1f}" font-style="italic">y = {fname}({var})</text>')
    out.append("</svg>")
    return "\n".join(out)


def _marks(n: int) -> str:
    return f"{n} mark{'s' if n != 1 else ''}"


def _space(marks: int) -> str:
    lines = min(4 + 3 * marks, 22)
    return "#block(width: 100%, inset: (top: 4pt))[" + "".join(
        "#line(length: 100%, stroke: 0.4pt + luma(170)) #v(13pt) " for _ in range(lines)) + "]"


def _status_line(rec: dict, lab: str) -> str:
    ver = (rec.get("verification") or {}).get("parts", {}).get(lab, "")
    sol = ((rec.get("solver") or {}).get("comparison") or {}).get("parts", {}).get(lab, "")
    bits = {"cas_verified": "CAS recomputed", "unchecked": "no CAS recomputation", "teacher_review": "TEACHER REVIEW REQUIRED"}
    s = bits.get(ver, ver)
    if sol == "agree":
        s += "; independent solver agreed"
    elif sol and sol != "teacher_review":
        s += f"; independent solver: {sol}"
    return s


def item_typst(rec: dict, number: str, teacher: bool, figdir: Path) -> str:
    item = rec["item"]
    fid = rec.get("id", number)
    total = sum(p["marks"] for p in item["parts"])
    out = []
    if item["kind"] == "multiple_choice":
        out.append(f"#block(breakable: false)[*Question {number}*\n\n{item['stem']}\n")
        svg = figure_svg(item)
        if svg:
            (figdir / f"fig-{fid}.svg").write_text(svg, encoding="utf-8")
            out.append(f'#align(center)[#image("{figdir.name}/fig-{fid}.svg", width: 55%)]\n')
        for i, o in enumerate(item["options"]):
            out.append(f"#h(12pt) *{chr(65 + i)}.* #h(4pt) {o} \\")
        out.append("]")
        if teacher:
            out.append(f"\n#block(fill: luma(238), inset: 6pt, width: 100%)[*Answer: {item['correct_option']}* — "
                       f"{_status_line(rec, 'a')} \\")
            for line in item["parts"][0]["worked_solution"]:
                out.append(f"{line} \\")
            for d in item.get("distractors", []):
                out.append(f"_{d['option']}_: {d['misconception']} \\")
            out.append("]")
        out.append("#v(10pt)")
        return "\n".join(out)
    out.append(f"*Question {number}* #h(1fr) ({_marks(total)})\n\n{item['stem']}\n")
    svg = figure_svg(item)
    if svg:
        (figdir / f"fig-{fid}.svg").write_text(svg, encoding="utf-8")
        cap = (item.get("figure") or {}).get("caption", "")
        out.append(f'#align(center)[#image("{figdir.name}/fig-{fid}.svg", width: 62%) #text(size: 9pt)[{cap}]]\n')
    for p in item["parts"]:
        out.append(f"#grid(columns: (22pt, 1fr, auto), gutter: 4pt, [*{p['label']}.*], [{p['text']}], [_{_marks(p['marks'])}_])")
        if teacher:
            out.append("#block(fill: luma(238), inset: 6pt, width: 100%)[")
            out.append(f"*Answer:* `{p['answer_display'] or '(statement)'}` #h(1fr) #text(size: 8.5pt)[{_status_line(rec, p['label'])}] \\")
            for line in p["worked_solution"]:
                out.append(f"{line} \\")
            out.append("*Marking:* " + "; ".join(f"{r['criterion']} ({r['marks']})" for r in p["rubric"]) + " \\")
            if p.get("common_errors"):
                out.append("_Common errors:_ " + "; ".join(p["common_errors"]))
            out.append("]")
        else:
            out.append(_space(p["marks"]))
        out.append("#v(6pt)")
    return "\n".join(out)


def exam_typst(exam: dict, teacher: bool, figdir: Path) -> str:
    ed = "TEACHER EDITION — answers, worked solutions and marking guide" if teacher else "STUDENT EDITION"
    tech = "Technology-free: no calculator or notes" if exam["technology"] == "free" else \
        "Technology-active: an approved CAS calculator and one bound reference may be used"
    head = f"""#set page(paper: "a4", margin: (x: 2cm, y: 2cm),
  header: context [#text(size: 8pt)[OLYMPUS {exam['paper_id']} #h(1fr) {exam['title']} #h(1fr) page #counter(page).display()]],
  footer: [#text(size: 7.5pt, fill: luma(110))[Original OLYMPUS-generated examination. Production status: HOLD. Not a VCAA examination.]])
#set text(font: ("New Computer Modern", "Cambria"), size: 11pt)
#set par(justify: false, leading: 0.62em)
#align(center)[
  #v(30pt)
  #text(size: 20pt, weight: "bold")[Mathematical Methods]
  #v(4pt)
  #text(size: 15pt)[{exam['title']}]
  #v(10pt)
  #text(size: 11pt)[{ed}]
  #v(16pt)
  #table(columns: 2, align: left, inset: 7pt,
    [Reading time], [{exam['reading']} minutes],
    [Writing time], [{exam['minutes']} minutes],
    [Total marks], [{exam['marks']}],
    [Conditions], [{tech}],
  )
]
#v(12pt)
*Instructions* \\
Answer all questions in the spaces provided. In questions where more than one mark is available, appropriate working
must be shown. Unless otherwise indicated, the diagrams in this book are not drawn to scale. Exact answers are required
unless a question asks otherwise. A formula sheet is provided at the end of this book.
#pagebreak()
"""
    body = [head]
    for sec in exam["sections"]:
        body.append(f"#text(size: 13pt, weight: \"bold\")[{sec['name']}]\n\n_{sec['instructions']}_\n#v(6pt)")
        for i, rec in enumerate(sec["items"]):
            body.append(item_typst(rec, sec.get("prefix", "") + str(i + 1), teacher, figdir))
        body.append("#pagebreak()")
    if exam.get("mc_sheet") and not teacher:
        rows = "".join(f"[{i + 1}], " + ", ".join("[○]" for _ in range(5)) + ", " for i in range(exam["mc_sheet"]))
        body.append(f"#align(center)[#text(size: 13pt, weight: \"bold\")[Multiple-choice answer sheet]]\n"
                    f"Student name: #box(width: 6cm, stroke: (bottom: 0.5pt))[] #h(1fr) Student number: #box(width: 4cm, stroke: (bottom: 0.5pt))[]\n\n"
                    f"#align(center)[#table(columns: 6, align: center, inset: 5pt, [*Q*], [A], [B], [C], [D], [E], {rows})]\n#pagebreak()")
    body.append(FORMULA_SHEET)
    return "\n\n".join(body)


def _quote_in_math(src: str, word: str) -> str:
    """Quote one unknown multi-letter word inside $...$ segments ('ran' -> "ran"), leaving prose alone."""
    pat = re.compile(rf'(?<![\w"#.]){re.escape(word)}(?![\w"])')
    parts = re.split(r"(\$[^$]*\$)", src)
    return "".join(pat.sub(f'"{word}"', x) if x.startswith("$") else x for x in parts)


def _subscript_calls(src: str) -> str:
    """Typst reads f_a(x) as f with subscript a(x); a space keeps the argument on the line (single letters only, so
    e^sqrt(x) is untouched)."""
    return re.sub(r"\$[^$]*\$", lambda m: re.sub(r"([_^][A-Za-z])\(", r"\1 (", m.group(0)), src)


def compile_typst(src: str, typ: Path, pdf: Path, root: Path, tries: int = 25) -> str:
    """Compile; words Typst does not know inside maths (dom, ran, var, sd, ...) are set as upright text and retried."""
    import typst

    src = _subscript_calls(src)
    for _ in range(tries):
        typ.write_text(src, encoding="utf-8")
        try:
            typst.compile(str(typ), output=str(pdf), root=str(root))
            return src
        except Exception as e:
            m = re.search(r"unknown variable: (\w{2,})", str(e))
            if not m:
                raise
            src = _quote_in_math(src, m.group(1))
    raise RuntimeError("too many unknown words in maths")


def press(exam: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    figdir = out_dir / "figures"
    figdir.mkdir(exist_ok=True)
    res = {}
    for teacher in (False, True):
        name = f"{exam['file_stem']}-{'teacher' if teacher else 'student'}"
        src = exam_typst(exam, teacher, figdir)
        compile_typst(src, out_dir / f"{name}.typ", out_dir / f"{name}.pdf", out_dir)
        res[name] = str(out_dir / f"{name}.pdf")
    return res


def typesets(item: dict) -> str | None:
    """None when the item's student and teacher text typeset; otherwise the Typst error (a verification finding)."""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        dd = Path(d)
        (dd / "figures").mkdir()
        rec = {"item": item}
        src = '#set page(paper: "a4")\n' + item_typst(rec, "1", True, dd / "figures") + "\n" + item_typst(rec, "1", False, dd / "figures")
        try:
            compile_typst(src, dd / "t.typ", dd / "t.pdf", dd)
        except Exception as e:  # noqa: BLE001
            return str(e)[:300]
    return None

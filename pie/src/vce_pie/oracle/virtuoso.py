"""Editable Methods practice books. Only internal content may enter Typst."""

import math
import random
import re
from dataclasses import dataclass
from fractions import Fraction

import typst

STYLE = """#set document(date: none)
#set text(font: "Libertinus Serif",ligatures:false, size: 12pt, lang: "en", region: "AU", fill: rgb("16232b"))
#set par(leading: .68em)
#set page(paper: "a4", margin: (x: 20mm, y: 24mm),
 header: [#text(size:9pt,tracking:1pt)[MATHEMATICAL METHODS] #h(1fr) #text(size:10pt)[BOOKTITLE]
 #v(-3pt)
 #line(length:100%,stroke:0.65pt)],
 footer: [#line(length:100%,stroke:0.4pt)
 #v(-4pt)
 #text(size:9pt)[Independent practice series] #h(1fr) #context counter(page).display("1 of 1",both:true)])
#let heading(t,m) = block(width:100%,below:13pt)[#text(size:16pt,weight:"bold")[#t] #h(1fr) #text(size:11pt)[#m]]
#let part(l,t,m,n) = block(breakable:false,width:100%,above:14pt)[
 #grid(columns:(21pt,1fr,49pt),gutter:5pt,[*#l*],t,align(right,text(size:12pt,m)))
 #for i in range(n) {v(8mm);line(length:100%,stroke:0.36pt+rgb("92999b"))}
]
#let mark(l,t) = block(width:100%,above:7pt)[#grid(columns:(22pt,1fr,52pt),[*#l*],t,align(right,text(size:10pt)[1 mark]))]
#let label(x,y,t)=place(top+left,dx:x,dy:y,t)
"""


@dataclass(frozen=True)
class Part:
    prompt: str
    criteria: tuple
    lines: int


def p(prompt, *criteria, lines=None):
    return Part(prompt, criteria, lines if lines is not None else len(criteria) + 1)


@dataclass
class Question:
    stem: str
    parts: list
    split: int = 0
    continuation: str = ""
    note: str = ""

    @property
    def total(self):
        return sum(len(a.criteria) for a in self.parts)


def block(q, i, guide=False):
    title = f"Question {i}"
    out = [f"#heading[{title}][{q.total} marks]"]
    if not guide:
        out.append(q.stem)
    for j, a in enumerate(q.parts):
        letter = chr(97 + j) + "."
        if guide:
            out.extend(
                f"#mark[{letter if not k else ''}][{s}]"
                for k, s in enumerate(a.criteria)
            )
        else:
            if j and q.split == j:
                out.append(
                    f"#pagebreak()\n#heading[{title} continued][]\n{q.continuation}"
                )
            m = len(a.criteria)
            out.append(
                f"#part([{letter}],[{a.prompt}],[{m} mark{'s' if m != 1 else ''}],{a.lines + int(i in (1, 2, 4, 6, 7, 8) and not q.split)})"
            )
    if guide and q.stem.startswith("Consider the function"):
        out.append(
            plot(
                lambda x: 2 * math.sin(x) - 1,
                -1,
                8,
                -4,
                2,
                [],
                [-3, -2, -1, 1],
                points=[
                    (0, 2 * math.pi),
                    (math.pi / 2, 1, "(pi/2,1)"),
                    (1.5 * math.pi, -3, "((3pi)/2,-3)"),
                    (2 * math.pi, -1, "(2pi,-1)"),
                ],
                unit=28,
            )
        )
    if guide and q.note:
        out.append("#v(12pt)\n*Marking advice*\n\n" + q.note)
    return "\n\n".join(out)


def plot(
    fn,
    xmin,
    xmax,
    ymin,
    ymax,
    xt,
    yt,
    *,
    shade=None,
    points=(),
    x="x",
    y="y",
    unit=36,
    vertices=None,
):
    # Physical scale in points. Labels remain native mathematical text.
    W, H = (xmax - xmin) * unit, (ymax - ymin) * unit

    def xy(a, b):
        return f"({(a - xmin) * unit:.3f}pt,{(ymax - b) * unit:.3f}pt)"

    rows = []

    def path(points, style="stroke:0.7pt,fill:none"):
        rows.append(
            "#place(top+left,polygon("
            + style
            + ","
            + ",".join(xy(*z) for z in points)
            + "))"
        )

    def label(a, b, t, dx=0, dy=0):
        rows.append(
            f"#label({(a - xmin) * unit + dx}pt,{(ymax - b) * unit + dy}pt, text(size:10pt)[${t}$])"
        )

    def curve(a, b):
        return [(v, fn(v)) for i in range(161) for v in [a + (b - a) * i / 160]]

    if shade:
        a, b = shade
        path([(a, 0), *curve(a, b), (b, 0)], 'stroke:none,fill:rgb("d4dade")')

    def line(a, b, c, d):
        path([(a, b), (c, d)])

    line(xmin, 0, xmax, 0)
    line(0, ymin, 0, ymax)
    for s in (-0.09, 0.09):
        line(xmax - 0.19, s, xmax, 0)
        line(s, ymax - 0.19, 0, ymax)
    for t in xt:
        line(t, -0.07, t, 0.07)
        dx, dy = -6, 5
        if vertices:
            v = dict(vertices)
            if v[t] == 0:
                left, right = v[t - 1], v.get(t + 1, 0)
                if max(left, right) <= 0:
                    dy = -16
                elif left < 0:
                    dx = 5
                elif right < 0:
                    dx = -8
        label(t, 0, t, dx, dy)
    for t in yt:
        line(-0.07, t, 0.07, t)
        label(0, t, t, -18, -6)
    label(0, 0, "O", -13, 4)
    label(xmax, 0, x, 4, -5)
    label(0, ymax, y, -3, -14)
    pts = curve(*points[0]) if fn else []
    if any(b < ymin or b > ymax for _, b in pts):
        raise ValueError("curve outside window")
    if pts:
        path(pts + pts[-2:0:-1], "stroke:1.35pt,fill:none")
    if vertices:
        path(vertices + vertices[-2:0:-1], "stroke:1.35pt,fill:none")
    for a, b, t in points[1:]:
        rows.append(
            f"#label({(a - xmin) * unit - 2.4}pt,{(ymax - b) * unit - 2.4}pt,circle(radius:2.4pt,fill:black))"
        )
        if t:
            label(a, b, t, 5, 5 if b == -3 else -16)
    return (
        f"#align(center,block(width:{W}pt,height:{H}pt,above:20pt,below:15pt)[\n"
        + "\n".join(rows)
        + "\n])"
    )


def frac(v):
    v = Fraction(v)
    return (
        str(v.numerator)
        if v.denominator == 1
        else ("-" if v < 0 else "") + f"{abs(v.numerator)}/{v.denominator}"
    )


def construct(rng, focus):
    """Search for a connected five-mark path through a constrained polynomial."""
    pool = []
    for h in range(1, 5):
        for r in range(1, 4):
            for a in (1, 2, 3):
                c = a * (h * h - r * r)
                if not c or h <= r or abs(c) > 14:
                    continue
                f = f"{'' if a == 1 else a}x^2 - {2 * a * h}x + {c}"
                k = a * r * r
                left, right = h - r, h + r
                area = frac(Fraction(4 * a * r**3, 3))
                # Prerequisites and mathematical facts produced by each permissible task.
                edges = [
                    (
                        set(),
                        "vertex",
                        p(
                            "Express $f(x)$ in completed square form.",
                            f"Identify the shift $x-{h}$.",
                            f"$f(x)={'' if a == 1 else a}(x-{h})^2-{k}$. ",
                        ),
                    ),
                    (
                        set(),
                        "roots",
                        p(
                            "Find the two zeros of $f$.",
                            f"Factorise as ${'' if a == 1 else a}(x-{left})(x-{right})$ or use the quadratic formula.",
                            f"$x={left}$ and $x={right}$.",
                        ),
                    ),
                    (
                        {"vertex"},
                        "range",
                        p("State the range of $f$.", f"$[-{k},infinity)$."),
                    ),
                    (
                        {"range", "vertex"},
                        "inverse",
                        p(
                            f"The domain is now restricted to $x >= {h}$. Find the rule for the inverse function.",
                            f"Isolate the square and take the positive branch as $x >= {h}$.",
                            f"$f^(-1)(x)={h}+sqrt((x+{k})/{a})$ for  $x>=-{k}$.",
                        ),
                    ),
                    (
                        {"roots"},
                        "sign",
                        p(
                            "For which values of $x$ is $f(x)<0$?",
                            f"${left}<x<{right}$.",
                        ),
                    ),
                    (
                        {"sign"},
                        "area",
                        p(
                            "Find the area enclosed by the graph of $f$ and the horizontal axis.",
                            f"$-integral_{left}^{right} f(x) dif x$, since the curve lies below the axis.",
                            f"Evaluate $[-{a}/3 x^3 + {a * h} x^2 - {c}x]_{left}^{right}={area}$ square units.",
                        ),
                    ),
                    (
                        {"vertex"},
                        "level",
                        p(
                            "Find the values of $b$ for which $f(x)=b$ has two distinct positive solutions.",
                            f"Two intersections require $b> -{k}$.",
                            f"Both are positive exactly when also $b < f(0)={c}$.",
                        ),
                    ),
                    (
                        {"level"},
                        "sum",
                        p(
                            "For any such $b$, state the sum of the solutions.",
                            f"By symmetry about $x={h}$ the sum is ${2 * h}$.",
                        ),
                    ),
                ]

                def walk(known, path, marks, f=f, edges=edges):
                    if marks == 5 and (not focus or focus in known):
                        pool.append(
                            Question(
                                f"Let $f: RR -> RR$ be defined by $f(x)={f}$.", path
                            )
                        )
                    for need, give, task in edges:
                        n = marks + len(task.criteria)
                        if (
                            n <= 5
                            and give not in known
                            and need <= known
                            and (
                                not path
                                or give in {"inverse", "area", "sum"}
                                or len(path) == 1
                                and need
                            )
                        ):
                            walk(known | {give}, path + [task], n)

                walk(set(), [], 0)
    if not pool:
        raise ValueError("unsupported focus")
    return rng.choice(pool)


def short(rng, focus):
    return [
        Question(
            "",
            [
                p(
                    "Differentiate $y=x^2 e^(-3x)$ with respect to $x$.",
                    "Use the product rule with $(e^(-3x))'=-3e^(-3x)$.",
                    "$ (dif y)/(dif x)=x(2-3x)e^(-3x) $.",
                    lines=4,
                ),
                p(
                    "Find $f'(2)$ for $f(x)=ln(x^2+5)$.",
                    "Obtain $f'(x)=(2x)/(x^2+5)$.",
                    "$f'(2)=4/9$.",
                    lines=4,
                ),
            ],
        ),
        construct(rng, focus),
        Question(
            "Consider the function $g:[0,2pi] -> RR$, where $g(x)=2sin(x)-1$.",
            [
                p(
                    "Sketch the graph of $y=g(x)$. Label the turning points and the endpoints with their coordinates.\n\n"
                    + plot(
                        None,
                        -1,
                        8,
                        -4,
                        2,
                        [],
                        [-3, -2, -1, 1],
                        points=[(0, 0)],
                        unit=39,
                    )
                    + "",
                    "Both endpoints $(0,-1)$ and $(2pi,-1)$.",
                    "Maximum $(pi/2,1)$ and minimum $(3pi/2,-3)$.",
                    "Smooth sinusoid of one period with correct orientation.",
                    lines=0,
                ),
                p(
                    "Find the solutions of $g(x)=0$ in the given domain.",
                    "Solve $sin x=1/2$ using the reference angle $pi/6$.",
                    "$x=pi/6$ or $x=(5pi)/6$.",
                    lines=4,
                ),
            ],
        ),
        Question(
            "A bag contains four red counters and three blue counters. Two counters are drawn at random without replacement.",
            [
                p(
                    "Find the probability that the counters are of different colours.",
                    "Allow both orders, $2 times 4/7 times 3/6$.",
                    "$4/7$.",
                    lines=4,
                ),
                p(
                    "Given that at least one counter is red, find the probability that both are red.",
                    '$Pr("at least one red")=1-3/7 times 2/6=6/7$.',
                    "Divide $4/7 times 3/6$ by $6/7$ to obtain $1/3$.",
                    lines=4,
                ),
            ],
        ),
        Question(
            "The graph of $y=f'(x)$ on $[0,4]$ for a cubic polynomial $f$ is shown below. The marked points lie on the curve.\n\n"
            + plot(
                lambda x: (x - 1) * (x - 3),
                -0.8,
                4.8,
                -1.7,
                3.8,
                [1, 2, 3, 4],
                [-1, 1, 2, 3],
                points=[(0, 4), (0, 3, ""), (1, 0, ""), (3, 0, "")],
                y="f'(x)",
                unit=32,
            ),
            [
                p(
                    "State the maximal open interval on which $f$ is strictly decreasing.",
                    "$(1,3)$ by the sign of the derivative.",
                ),
                p(
                    "Find an expression for $f'(x)$.",
                    "Use $f'(x)=a(x-1)(x-3)$.",
                    "The intercept gives $3a=3$, so $f'(x)=x^2-4x+3$.",
                ),
                p(
                    "Given that $f(1)=4$, find the minimum value of $f$ on $[1,4]$.",
                    "Locate the minimum at $x=3$ using the sign change.",
                    "$f(3)-4=[x^3/3-2x^2+3x]_1^3=-4/3$.",
                    "$f(3)=8/3$.",
                ),
            ],
        ),
        Question(
            "Let $h$ be defined by $h(x)=ln(x-1)+ln(x+2)$ on its maximal real domain.",
            [
                p(
                    "State the domain of $h$.",
                    "Both arguments must be positive, giving $(1,infinity)$.",
                    lines=2,
                ),
                p(
                    "Solve $h(x)=ln 4$.",
                    "Use $(x-1)(x+2)=4$.",
                    "$x^2+x-6=0$ gives $2$ or $-3$.",
                    "Only $x=2$ is in the domain.",
                    lines=5,
                ),
                p(
                    "How many solutions does $h(x)=c$ have for each real number $c$? Justify your answer.",
                    "Exactly one, since $h$ is continuous and strictly increasing from $-infinity$ to $infinity$.",
                    lines=3,
                ),
            ],
        ),
        Question(
            'A continuous random variable $X$ has probability density function\n\n$ f(x)=cases(k x (2-x) quad & "if" 0 <= x <= 2, 0 & "otherwise.") $',
            [
                p(
                    "Find the value of $k$.",
                    "$k[x^2-x^3/3]_0^2=1$.",
                    "$4k/3=1$, so $k=3/4$.",
                    lines=4,
                ),
                p(
                    "State the mean of $X$ and give a reason.",
                    "The mean is $1$ by symmetry about $x=1$.",
                    lines=2,
                ),
                p(
                    "Find $Pr(X<1/2)$.",
                    "Evaluate $3/4[x^2-x^3/3]_0^(1/2)$.",
                    "$5/32$.",
                    lines=4,
                ),
            ],
        ),
        Question(
            "The line $y=m x$ meets the curve $y=x^3-3x^2+4x$ at the origin.",
            [
                p(
                    "Show that the coordinates of any other intersection satisfy $x^2-3x+4-m=0$.",
                    "Equate the rules and factor out $x$.",
                    "Divide by $x$ only after excluding the origin.",
                    lines=3,
                ),
                p(
                    "Find $m$ if the line is tangent to the curve at a point other than the origin.",
                    "Set $9-4(4-m)=0$ since a non-zero root must be repeated.",
                    "$m=7/4$, with contact at $x=3/2$.",
                    lines=4,
                ),
                p(
                    "For which values of $m$ are there exactly three distinct points of intersection?",
                    "Require positive discriminant, so $m>7/4$.",
                    "Exclude $m=4$ as one quadratic root would coincide with the origin.",
                    lines=4,
                ),
            ],
        ),
    ]


def render(src):
    if re.search(r"[_^][A-Za-z0-9]+\(", src):
        raise ValueError("group the script before applying a function")
    data, warnings = typst.compile_with_warnings(src.encode(), ignore_system_fonts=True)
    if warnings:
        raise ValueError([str(w) for w in warnings])
    return data


def book(title, pages):
    return (
        STYLE.replace("BOOKTITLE", title)
        + '\n#let Pr = math.op("Pr")\n'
        + "\n#pagebreak()\n".join(pages)
    )


def tank(capacity):
    # Invert the peak constraint, keeping opening before the first stationary time.
    if type(capacity) is not int or not 27 <= capacity <= 31:
        raise ValueError("capacity must be 27 to 31")
    latest = frac(Fraction(3 * capacity - 79, 15))
    return Question(
        "A tank initially contains 18 litres of water. For the first six minutes, water enters at a rate of $r(t)=6t-t^2$ litres per minute, where $t$ is the time in minutes from the start. Water drains at a constant rate of 5 litres per minute.",
        [
            p(
                "Find the times at which the volume of water is stationary.",
                "Set $6t-t^2=5$.",
                "$t=1$ and $t=5$ minutes.",
                lines=3,
            ),
            p(
                "Show that the volume in litres at time $t$ is \n\n$ V(t)=18-5t+3t^2-t^3/3, quad 0<=t<=6. $",
                "Integrate the net rate $6t-t^2-5$.",
                "Apply $V(0)=18$ to determine the constant.",
                lines=3,
            ),
            p(
                "Find the least tank capacity that will prevent overflow in the first six minutes.",
                "Identify the local maximum at $t=5$ from the net rate.",
                "Compare $V(0)=18$, $V(5)=79/3$ and $V(6)=24$.",
                "The capacity must be at least $79/3$ litres.",
                lines=5,
            ),
            p(
                "Find the volume at $t=6$ under the revised plan in terms of $s$.",
                "The total inflow is $integral_0^6 r(t) dif t=36$.",
                "Only $5(6-s)$ litres drain away.",
                "$V_(s)(6)=18+36-5(6-s)=24+5s$.",
                lines=5,
            ),
            p(
                f"For a {capacity}-litre tank, determine the latest time the drain can be opened without overflow at any stage. Give an exact answer.",
                "For $s<=1$, the later peak is $V_(s)(5)=79/3+5s$.",
                f"This requires $s<={latest}$. The volume before opening is at most $18+8/3$ litres for $s<=1$.",
                f"Thus $s={latest}$ minutes is feasible. Any later opening increases the volume at $t=5$ beyond {capacity} litres.",
                lines=6,
            ),
        ],
        3,
        "Under a revised plan the drain is initially closed. Assume the tank is large enough to avoid overflow in part d. The drain opens at time $s$, where $0<=s<=6$, and stays open. The inflow is unchanged.",
        "Do not accept a check at six minutes alone. Credit a comparison of cumulative inflow and discharge that establishes the peak without differentiating again.",
    )


def extended(capacity):
    return [
        Question(
            "The shaded region is bounded by the coordinate axes and a parabola with vertex $V$. A rectangular sign with sides parallel to the axes is to fit inside the region. Its lower left corner is at the origin and its upper right corner lies on the parabola. All lengths are in metres.\n\n"
            + plot(
                lambda x: 4 - x * x / 4,
                -0.8,
                5,
                -0.6,
                5,
                [1, 2, 3, 4],
                [1, 2, 3, 4],
                shade=(0, 4),
                points=[(0, 4), (0, 4, "V"), (4, 0, "")],
            ),
            [
                p(
                    "Use the graph to find the rule for the upper boundary of the region.",
                    "The vertex gives $y=4+a x^2$.",
                    "Substitute $(4,0)$ to give $y=4-x^2/4$.",
                ),
                p(
                    "Let $x$ be the width of the sign. Write down its area $A(x)$ and the domain for a sign of positive area.",
                    "$A(x)=4x-x^3/4$.",
                    "$0<x<4$.",
                ),
                p(
                    "Find the exact dimensions of the sign of greatest area. Justify that the area is a maximum.",
                    "Solve $4-3x^2/4=0$.",
                    "Width $4/sqrt(3)$ m and height $8/3$ m.",
                    "The derivative changes from positive to negative at the only critical point.",
                    lines=6,
                ),
                p(
                    "The sign must now be at least 3 m high. Find the largest possible area and explain why the constraint changes the answer.",
                    "The constraint gives $0<x<=2$.",
                    "The previous optimum is excluded and $A$ increases up to $x=2$.",
                    "The new maximum is $6$ square metres.",
                    lines=5,
                ),
            ],
            2,
            "The sign remains inside the shaded region with its lower left corner at the origin and its opposite corner on the parabola.",
            "Allow a global comparison using the graph of the area function with correctly identified endpoints. A decimal approximation alone does not establish the exact dimensions.",
        ),
        tank(capacity),
        Question(
            "At a seed bank, each seed from a particular batch germinates independently with probability $0.8$. A tray holds five seeds. Let $X$ be the number of seeds that germinate in one tray.",
            [
                p(
                    "Find the mean and standard deviation of $X$.",
                    "$E(X)=5(0.8)=4$.",
                    "$sigma=sqrt(5(0.8)(0.2))=sqrt(0.8)$.",
                    lines=3,
                ),
                p(
                    "A tray is accepted if at least four seeds germinate. Find the probability that a tray is accepted.",
                    "$Pr(X>=4)=5(0.8)^4 (0.2)+(0.8)^5$.",
                    "$0.73728$.",
                    lines=4,
                ),
                p(
                    "Given that a tray is accepted, find the probability that all five seeds germinate.",
                    "Divide $0.8^5$ by the acceptance probability.",
                    "$4/9$.",
                    lines=4,
                ),
                p(
                    "Find the probability that a randomly selected tray is accepted.",
                    "The second batch has acceptance probability $5(0.6)^4 (0.4)+0.6^5=0.33696$.",
                    "Weight by the batch probabilities, $0.7(0.73728)+0.3(0.33696)$.",
                    "$0.617184$.",
                    lines=5,
                ),
                p(
                    "A technician proposes modelling the count in a randomly selected tray by a binomial distribution with $n=5$ and $p=0.74$. Evaluate this proposal by considering two seeds in the same tray.",
                    "A single seed germinates with probability $0.7(0.8)+0.3(0.6)=0.74$.",
                    "Both germinate with probability $0.7(0.8)^2+0.3(0.6)^2=0.556$.",
                    "This differs from $0.74^2=0.5476$. The common batch induces dependence, so the proposed binomial model is unsuitable.",
                    lines=6,
                ),
            ],
            3,
            "A second batch is introduced. Each tray uses seeds from just one batch. A tray uses the original batch with probability $0.7$ and the second batch otherwise. Within the second batch, seeds germinate independently with probability $0.6$.",
            "A valid alternative is to compare the two predicted acceptance probabilities. For full credit, connect the discrepancy to the shared batch within a tray.",
        ),
        Question(
            "The height $H(t)$, in metres, of a seat on a rotating observation wheel is modelled by\n\n$ H(t)=14-12cos((pi t)/4), quad 0<=t<=16, $\n\nwhere $t$ is the number of minutes after the ride begins.",
            [
                p(
                    "State the minimum height and the time taken for one revolution.",
                    "Minimum height $2$ m.",
                    "Period $2pi/(pi/4)=8$ minutes.",
                    lines=3,
                ),
                p(
                    "Find the first time the seat reaches a height of 20 m.",
                    "Solve $cos((pi t)/4)=-1/2$.",
                    "First angle $2pi/3$, giving $t=8/3$ minutes.",
                    lines=4,
                ),
                p(
                    "For how long in total is the seat above 20 m during the ride?",
                    "In the first revolution the interval is $(8/3,16/3)$.",
                    "Two revolutions give $16/3$ minutes in total.",
                    lines=4,
                ),
                p(
                    "Find the greatest upward speed of the seat and the first time at which it occurs.",
                    "$H'(t)=3pi sin((pi t)/4)$.",
                    "Maximum $3pi$ metres per minute.",
                    "First attained at $t=2$ minutes.",
                    lines=5,
                ),
                p(
                    "Determine the greatest value of $d$ for which a passenger can see over the wall for at least three continuous minutes in each revolution.",
                    "By symmetry the limiting interval is centred at $t=4$, with endpoints $2.5$ and $5.5$.",
                    "$d=H(2.5)=14-12cos((5pi)/8)$ metres, approximately $18.59$ m. Any increase shortens the interval.",
                    lines=5,
                ),
            ],
            3,
            "A wall obstructs the view whenever the seat is below $d$ metres. At height $d$ or higher the passenger can see over the wall.",
            "Accept the corresponding inverse cosine inequality with the correct branch. Distinguish total time from the length of one uninterrupted interval.",
        ),
        Question(
            "Let $f(x)=x e^(-x)$ for $x>=0$.",
            [
                p(
                    "Find the coordinates of the stationary point and determine its nature.",
                    "$f'(x)=(1-x)e^(-x)$.",
                    "The only stationary point is $(1,1/e)$.",
                    "It is a maximum as the derivative changes from positive to negative.",
                    lines=4,
                ),
                p(
                    "For which real values of $k$ does $f(x)=k$ have exactly two solutions? Justify your answer.",
                    "The function starts at zero, increases to $1/e$, then decreases towards zero without reaching it.",
                    "$0<k<1/e$.",
                    lines=4,
                ),
                p(
                    "Verify that $F(x)=-(x+1)e^(-x)$ is an antiderivative of $f$ and hence find the area under the curve from $x=0$ to $x=1$.",
                    "$F'(x)=-e^(-x)+(x+1)e^(-x)=f(x)$.",
                    "$F(1)-F(0)=1-2/e$.",
                    lines=4,
                ),
                p(
                    "Find the rule for $L_(a)(x)$ and the coordinates of its intersection with the vertical axis.",
                    "Use the gradient $(1-a)e^(-a)$.",
                    "$L_(a)(x)=e^(-a)((1-a)x+a^2)$.",
                    "Intercept $(0,a^2 e^(-a))$.",
                    lines=5,
                ),
                p(
                    "Exactly two distinct values of $a$ give the same vertical intercept $(0,b)$. Determine the possible values of $b$ and explain why the upper endpoint is excluded.",
                    "For $B(a)=a^2 e^(-a)$ obtain $B'(a)=a(2-a)e^(-a)$.",
                    "The intercept increases to $4/e^2$ at $a=2$, then decreases to zero.",
                    "Hence $0<b<4/e^2$. At the upper endpoint there is only one contact parameter.",
                    "At $b=0$ the limit at infinity is not attained for any positive $a$.",
                    lines=7,
                ),
            ],
            3,
            "For $a>0$, the tangent to the curve at $x=a$ has equation $y=L_(a)(x)$.",
            "The graph of the intercept against the contact parameter is useful evidence if both limiting behaviours are justified.",
        ),
    ]


def choice(rng, final_item=None, replacements=None):
    # Each row starts with its key. Shuffle only after binding the rationale.
    rows = [
        (
            "The maximal real domain of $x mapsto sqrt(3-2x)$ is",
            "(-infinity,3/2]|[3/2,infinity)|(-infinity,3/2)|[0,3/2]|RR",
            "$3-2x>=0$. Division by a negative reverses the inequality. Zero is allowed under the radical.",
        ),
        (
            "If $f(x)=3x-2$ and $g(x)=x^2$, then $g(f(x))$ is",
            "9x^2-12x+4|3x^2-2|9x^2+4|9x^2-4|9x^2-6x+4",
            "Expand $(3x-2)^2$. Reversing the order gives $3x^2-2$.",
        ),
        (
            "The period of $y=4sin(3x-pi)+2$ is",
            "(2pi)/3|3pi|pi/3|2pi|4",
            "Divide $2pi$ by the angular frequency 3. Translation leaves the period unchanged.",
        ),
        (
            "The gradient of the curve $y=ln(2x+1)$ at $x=2$ is",
            "2/5|1/5|2|ln 5|5/2",
            "The derivative is $2/(2x+1)$. The numerator comes from the chain rule.",
        ),
        (
            "The asymptotes of $y=2/(x+3)-1$ are",
            "x=-3, y=-1|x=3, y=-1|x=-3, y=1|x=3, y=1|x=-1, y=-3",
            "The denominator vanishes at $-3$ and the fraction tends to zero at either end.",
        ),
        (
            "If $Pr(A)=0.6$, $Pr(B)=0.5$ and $Pr(A union B)=0.8$, then $Pr(A | B)$ is",
            "0.6|0.3|0.5|0.8|0.1",
            "Inclusion–exclusion gives an intersection of $0.3$. Divide by $0.5$.",
        ),
        (
            "The average value of $x^2$ on $[1,3]$ is",
            "13/3|26/3|4|5|8/3",
            "Divide the integral $26/3$ by the interval length 2. The midpoint value is only an estimate.",
        ),
        (
            "The equation $e^(2x)-5e^x+4=0$ has solution set",
            "{0,ln 4}|{1,4}|{ln 4}|{0,ln 5}|{-1,-4}",
            "Factor in $u=e^x$ to get $u=1,4$, then take logarithms.",
        ),
        (
            "The tangent to $y=sqrt(x)$ at $x=4$ has equation",
            "y=x/4+1|y=x/4+2|y=4x-14|y=x/2|y=-4x+18",
            "Use slope $1/4$ through $(4,2)$. The normal has slope $-4$.",
        ),
        (
            "If $X$ is normally distributed with mean 12 and standard deviation 3, then $Pr(X>15)$, correct to three decimal places, is",
            "0.159|0.841|0.500|0.023|0.341",
            "Standardise to $z=1$ and use the upper tail.",
        ),
        (
            "For $f(x)=x^3-6x^2+9x$, the number of distinct real solutions of $f(x)=4$ is",
            "2|0|1|3|4",
            "$f(x)-4=(x-1)^2 (x-4)$. The repeated root counts once.",
        ),
        (
            "A fair coin is tossed six times. The probability of at least one tail is",
            "63/64|1/64|6/64|57/64|1/2",
            "Subtract the probability of six heads from 1. Exactly one tail gives $6/64$.",
        ),
        (
            "The inverse of $f:[2,infinity) -> [1,infinity)$, $f(x)=(x-2)^2+1$, has rule",
            "2+sqrt(x-1)|2-sqrt(x-1)|sqrt(x+1)-2|sqrt(x-2)+1|(x+2)^2-1",
            "Solve for the original input. Its lower bound selects the positive square root.",
        ),
        (
            "If $integral_0^3 f(x) dif x=5$, then $integral_3^0 (2f(x)-1) dif x$ is",
            "-7|7|-9|-13|9",
            "The forward integral is $10-3$. Reversing the limits changes its sign.",
        ),
        (
            "The graphs of $y=x^2$ and $y=4x+c$ have no common point when",
            "c< -4|c<= -4|c>4|c> -4|c<4",
            "Require $16+4c<0$. Equality gives a point of contact.",
        ),
        (
            "A random sample of size 100 is taken from a large population with population proportion $0.4$. The standard deviation of the sample proportion is",
            "sqrt(0.24/100)|0.24/100|sqrt(24)|0.04|0.4",
            "Use $sqrt(p(1-p)/n)$. The variance lacks the outer square root.",
        ),
        (
            "The range of $x mapsto 3-2e^(-x)$ for $x>=0$ is",
            "[1,3)|(1,3]|[1,3]|(-infinity,3)|[3,infinity)",
            "The initial value is 1. The exponential stays positive and tends to zero.",
        ),
        (
            "For a differentiable function $f$, which condition alone guarantees a stationary point at $x=2$?",
            "f'(2)=0|f(2)=0|f'(2)>0|f(2)=f(3)|f'(1) f'(3)<0",
            "Stationarity requires zero derivative at the specified input. A sign change across an interval does not locate it.",
        ),
        (
            "A 95% confidence interval for a population proportion is calculated as $(0.42,0.58)$ using the usual symmetric normal approximation. With the same sample proportion and four times the sample size, the new interval would be",
            "(0.46,0.54)|(0.48,0.52)|(0.42,0.58)|(0.34,0.66)|(0.21,0.29)",
            "The margin scales with $1/sqrt(n)$, so it halves to $0.04$.",
        ),
        (
            "The graph shows one complete cycle of a sinusoidal function $f$.\n\n"
            + plot(
                lambda x: math.sin(x * math.pi / 2),
                -0.75,
                4.8,
                -1.5,
                1.7,
                [1, 2, 3, 4],
                [-1, 1],
                points=[(0, 4)],
                unit=34,
            )
            + "\n\nThe number of solutions of $f(2x)=1/2$ for $0<=x<=4$ is",
            "4|1|2|3|8",
            "The graph crosses the level twice per cycle. The input $2x$ spans two cycles. Neither endpoint is a solution.",
        ),
    ]
    for index, row in (replacements or {}).items():
        if not 1 <= index < len(rows):
            raise ValueError("unsupported MC position")
        rows[index - 1] = row
    if final_item is not None:
        rows[-1] = final_item
    pages = []
    keys = []
    for i, (stem, opts, reason) in enumerate(rows, 1):
        opts = opts.split("|")
        if len(set(opts)) != 5:
            raise ValueError(i)
        order = list(range(5))
        rng.shuffle(order)
        cells = ",".join(
            f"[*{chr(j + 65)}.*],[${opts[o]}$]" for j, o in enumerate(order)
        )
        pages.append(
            f"#block(breakable:false)[*Question {i}*\n\n{stem}\n\n#grid(columns:(22pt,1fr),row-gutter:7pt,{cells})]"
        )
        keys.append(f"*{i}   {chr(65 + order.index(0))}* #h(7pt) {reason}")
    return [group(pages[:18], 3) + group(pages[18:], 2), group(keys, 10)]


def group(items, n):
    return [
        "\n\n#v(1fr)\n\n".join(items[i : i + n]) + "\n#v(.5fr)"
        for i in range(0, len(items), n)
    ]


def cover(exam):
    rules = (
        "Calculators, software and notes are not permitted."
        if exam == 1
        else "Use approved technology and one bound reference. Record your choices on the separate answer sheet. Write your Section B responses in this book."
    )
    table = (
        "[Short and extended responses],[8],[40]"
        if exam == 1
        else "[A   Multiple choice],[20],[20],[B   Written responses],[5],[60]"
    )
    return f"""#v(12mm)
#text(tracking:1.5pt,size:10pt)[UNITS 3 AND 4     ·     PRACTICE EXAMINATION {exam}]

#v(5mm)
#text(size:34pt,weight:"bold")[Mathematical Methods]

#line(length:100%,stroke:1.4pt)
#v(6mm)
#text(size:15pt)[Reading time   15 minutes #h(1fr) Writing time   {exam} hour{"s" if exam == 2 else ""}]

#v(17mm)
#table(columns:(1fr,85pt,65pt),inset:10pt,align:(left,center,center),stroke:(x:none,y:0.5pt),[*Contents*],[*Questions*],[*Marks*],{table})
#v(10mm)
*Instructions*

Answer all questions. {rules}

Show your working for written responses. Give exact values unless an approximation is requested. Use radians for angles.

A separate reference sheet is provided. Diagrams with numbered axes are drawn to scale.

#v(1fr)
Name #h(8pt) #line(length:82%)
#v(10mm)
Independent practice paper   ·   {40 * exam} marks
"""


def assemble(seed=17, focus="area", capacity=30, *, revision=None, replacements=None):
    rng = random.Random(seed)
    a = short(rng, focus)
    b = extended(capacity)
    final_item = None
    if revision is not None:
        a, b, final_item = revision(a, b)
    mc, key = choice(rng, final_item, replacements)
    if [sum(q.total for q in qs) for qs in (a, b)] != [40, 60]:
        raise ValueError("marks")

    def seq(qs, t=False):
        return [block(q, i, t) for i, q in enumerate(qs, 1)]

    intro = "Award one mark for each row. Accept equivalent exact forms and valid alternative methods. Carry forward consistent earlier results where the later reasoning remains valid. Do not award an accuracy mark for an impossible value.\n\n"
    return {
        "exam-1": book("Practice examination 1", [cover(1), *seq(a)]),
        "exam-2": book(
            "Practice examination 2",
            [
                cover(2),
                "#heading[Section A][20 marks]\nChoose one answer for each question. Each correct response earns one mark.\n\n"
                + mc[0],
                *mc[1:],
                "#heading[Section B][60 marks]\n" + seq(b)[0],
                *seq(b)[1:],
            ],
        ),
        "marking-1": book(
            "Marking guide   ·   Examination 1",
            group([intro + seq(a, True)[0], *seq(a, True)[1:]], 2),
        ),
        "marking-2": book(
            "Marking guide   ·   Examination 2",
            [
                "#heading[Section A][1 mark per question]\n" + key[0],
                key[1],
                "#heading[Section B][60 marks]\n" + intro + seq(b, True)[0],
                *seq(b, True)[1:],
            ],
        ),
        **inserts(),
    }


def inserts():
    return {
        "reference": book(
            "Reference sheet",
            [
                """#heading[Selected formulas][Units 3 and 4]
*Differentiation*
$ (u v)'=u'v+u v' quad (u/v)'=(u'v-u v')/v^2 quad (f(g(x)))'=f'(g(x))g'(x) $
$ (e^x)'=e^x quad (ln x)'=1/x quad (sin x)'=cos x quad (cos x)'=-sin x $
#v(12pt)
*Integration and average value*
$ integral_a^b f(x) dif x=F(b)-F(a) quad "where" quad F'=f $
$ f_"av"=1/(b-a) integral_a^b f(x) dif x $
#v(12pt)
*Probability*
$ Pr(A | B)=(Pr(A inter B))/(Pr(B)) quad "for" quad Pr(B)>0 $
$ E(X)=sum_i x_i p_i quad "Var"(X)=E(X^2)-(E(X))^2 $
$ X tilde.op "Bi"(n,p) quad Pr(X=r)=binom(n,r) p^r (1-p)^(n-r) $
$ E(X)=n p quad "Var"(X)=n p(1-p) $
#v(12pt)
*Sampling*
$ sigma_(hat(p))=sqrt((p(1-p))/n) $
$ hat(p) plus.minus z sqrt((hat(p)(1-hat(p)))/n) $
The last expression gives the endpoints of an approximate confidence interval for a population proportion. Use the appropriate standard normal critical value $z$.
"""
            ],
        ),
        "response": book(
            "Examination 2   ·   Section A",
            [
                "#heading[Answer sheet][20 marks]\nName #line(length:70%)\n\nFill one circle in each row.\n\n#table(columns:(1fr,1fr,1fr,1fr,1fr,1fr),align:center,stroke:(x:none,y:0.4pt),inset:8pt,[],[A],[B],[C],[D],[E],"
                + ",".join(
                    f"[{i}]" + ",[#circle(radius:4pt)]" * 5 for i in range(1, 21)
                )
                + ")"
            ],
        ),
    }

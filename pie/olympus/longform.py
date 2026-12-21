"""Construct linked applications from boundary and threshold constraints."""

from fractions import Fraction as F

from vce_pie.oracle.virtuoso import Question, frac, p, plot


def arch(r):
    h = r.choice([3, 4, 5])
    w = r.choice([3, 4, 5])
    fig = plot(
        lambda x: h * (1 - x * x / w**2),
        -0.7,
        w + 0.8,
        -0.7,
        h + 0.9,
        list(range(1, w + 1)),
        list(range(1, h + 1)),
        shade=(0, w),
        points=[(0, w), (0, h, ""), (w, 0, "")],
        unit=31,
    )
    q = Question(
        "A triangular fin is cut from the shaded sheet. Its vertices are the origin, $(x,0)$ and $(x,y)$, where the last point lies on the parabola shown. The parabola has its vertex on the vertical axis. Both axes are in centimetres.\n\n"
        + fig,
        [
            p(
                "Find the equation of the parabola using the graph.",
                f"The vertex gives $y={h}+a x^2$.",
                f"At $x={w}$ the height vanishes, so $a=-{h}/{w * w}$ and $y={h}-{h}/{w * w} x^2$.",
            ),
            p(
                "Find the area $A(x)$ and the domain giving a non-degenerate fin.",
                f"$A(x)={h}/2 x (1-x^2/{w * w})$ square centimetres.",
                f"$0<x<{w}$.",
            ),
            p(
                "Determine the largest area and justify that it is attained.",
                f"$A'(x)={h}/2 (1-3x^2/{w * w})$.",
                f"The derivative changes from positive to negative at $x={w}/sqrt(3)$.",
                f"The maximum area is ${w * h}/(3 sqrt(3))$ square centimetres.",
            ),
            p(
                "The base must now span at least two thirds of the sheet width. Find the greatest attainable area and explain the loss.",
                f"$x>={2 * w}/3$.",
                "The unrestricted optimum is excluded and area decreases throughout the new interval.",
                f"At the new left endpoint the area is ${frac(F(5 * w * h, 27))}$ square centimetres.",
            ),
        ],
        2,
        "The fin still has vertices $(0,0)$, $(x,0)$ and $(x,y)$ on the same sheet.",
        "Accept a CAS maximum with domain and supporting evidence. Check the factor of one half.",
    )
    return q, {
        "role": "essential",
        "ranges": [[-0.7, w + 0.8], [-0.7, h + 0.9]],
        "units": "cm",
        "vertex": [0, h],
        "root": w,
        "expression": [
            "mul",
            h,
            ["add", 1, ["div", ["mul", -1, ["pow", "x", 2]], w * w]],
        ],
    }


def waves(r):
    t = r.choice([6, 8, 10, 12])
    a = r.choice([2, 3, 4])
    b = a + 3
    base = f"At a coastal gauge the depth in metres is $D(t)={b}-{a} cos((pi t)/{t})$, where $t$ is measured in hours after midnight and $0<=t<={2 * t}$."
    return Question(
        base,
        [
            p(
                "State the range and the time of maximum depth.",
                f"$[3,{b + a}]$ metres.",
                f"$t={t}$ hours.",
            ),
            p(
                f"A vessel needs depth of at least ${frac(F(2 * b + a, 2))}$ metres. Find the complete safe interval.",
                "The cosine must be at most $-1/2$.",
                "The bounding angles are $2pi/3$ and $4pi/3$.",
                f"$t in [{2 * t}/3,{4 * t}/3]$.",
            ),
            p(
                "At what time is the water rising fastest? Give this rate.",
                f"$D'(t)={a}pi/{t} sin((pi t)/{t})$.",
                f"Maximum ${a}pi/{t}$ metres per hour at $t={t}/2$.",
            ),
            p(
                "A survey finds that every depth was overestimated by $d$ metres. Determine the largest $d>=0$ allowing a continuous safe interval lasting at least one quarter of the model period. Explain the limiting case.",
                f"The safe interval is symmetric about $t={t}$ since the cosine is symmetric about $pi$.",
                f"The limiting endpoints are $3 times {t}/4$ and $5 times {t}/4$.",
                "At either endpoint the cosine is $-sqrt(2)/2$.",
                f"$d={a}(sqrt(2)-1)/2$ metres. Any larger correction shortens the interval.",
            ),
        ],
        2,
        base + f" The minimum safe depth is ${frac(F(2 * b + a, 2))}$ metres.",
        "Accept solving the duration inequality directly. Distinguish rate from depth.",
    )


def delays(r):
    b = r.choice([4, 6, 8, 10])
    base = f"A shuttle delay $X$, in minutes, has density $f(x)=k({b}-x)$ for $0<=x<={b}$ and zero elsewhere."
    return Question(
        base,
        [
            p(
                "Find $k$ and verify the density conditions.",
                f"Triangle area ${b * b}k/2=1$.",
                f"$k=2/{b * b}$ makes the density non-negative.",
            ),
            p(
                "Obtain a formula for $Pr(X>t)$ within the support.",
                f"Use the triangle above the interval $[t,{b}]$.",
                f"$Pr(X>t)=(1-t/{b})^2$.",
            ),
            p(
                f"A passenger has already waited ${b // 2}$ minutes beyond schedule. Given that the shuttle has not arrived, find the probability of waiting more than another ${b}/4$ minutes.",
                f"Use the ratio of tails at ${3 * b}/4$ and ${b}/2$.",
                "$(1/16)/(1/4)=1/4$.",
            ),
            p(
                "Two independent shuttles now run on the same schedule. The passenger takes the first to arrive. Find the mean delay for this passenger.",
                f"For the minimum $Y$, independence gives $Pr(Y>t)=(1-t/{b})^4$.",
                "Integrate this survival probability over the support or integrate $t$ against the new density.",
                f"$E(Y)={b}/5$ minutes.",
            ),
            p(
                "A manager claims the same benefit if both shuttles experience exactly the same delay. Assess this claim quantitatively.",
                "With identical delays $Y=X$.",
                f"$E(X)=integral_0^{b} x f(x) dif x={b}/3$ minutes.",
                # state the conclusion last: it, not the rejected saving, is the part's result
                f"The claimed saving of ${2 * b}/15$ minutes disappears: with identical delays the saving is $0$ minutes.",
            ),
        ],
        3,
        base,
        "Allow a CDF argument. Independence is essential when multiplying probabilities.",
    )


def storage(r):
    b = r.choice([3, 4, 5, 6])
    base = f"An energy store initially holds ${4 * b}$ kWh. For the next ${2 * b}$ hours its net input rate in kW is $r(t)={b}-t$, with $t$ in hours. Ignore capacity limits until part c."
    return Question(
        base,
        [
            p(
                "Write the stored energy $E(t)$ and find its maximum.",
                f"$E(t)={4 * b}+{b}t-t^2/2$.",
                f"The rate changes sign at $t={b}$.",
                f"The maximum is ${frac(F(8 * b + b * b, 2))}$ kWh.",
            ),
            p(
                "Find the average stored energy over the whole interval.",
                f"Integrate $E$ and divide by ${2 * b}$.",
                f"Mean ${frac(F(12 * b + b * b, 3))}$ kWh.",
            ),
            p(
                f"The actual capacity is ${frac(F(16 * b + b * b, 4))}$ kWh. Surplus energy is discarded while the store is full. Find when it first fills.",
                f"Solve ${b}t-t^2/2={b * b}/4$.",
                f"Take the earlier root $t={b}(1-1/sqrt(2))$.",
            ),
            p(
                "Write a piecewise rule for stored energy with this capacity. Let $u$ be the first filling time and $C$ the capacity.",
                "Use $E(t)$ up to $u$.",
                f"Use $C$ from $u$ to ${b}$.",
                f"After ${b}$ use $C-(t-{b})^2/2$.",
            ),
            p(
                "Instead, a constant load of $p$ kW is connected from the start. Find the smallest non-negative load that prevents any discard. Check that the store never empties.",
                f"Peak gain is $({b}-p)^2/2$ when $0<=p<={b}$.",
                f"Set it equal to ${b * b}/4$. Smaller loads overflow.",
                f"The final content ${4 * b}-{2 * b}p$ is positive and concavity places the minimum at an endpoint, so the store never empties. The smallest load is $p={b}(1-1/sqrt(2))$.",
            ),
        ],
        3,
        base + f" The capacity is $C={frac(F(16 * b + b * b, 4))}$ kWh.",
        "Accept integrating net rates on each interval. Do not subtract curtailed energy twice.",
    )


def redesign(original, variant):
    # Invert the controller problem. A lower reserve now puts an upper
    # bound on the same load whose lower bound comes from the peak.
    import re

    b = int(re.search("next .([0-9]+)", original.stem)[1])
    reserve = F(4 * b) - F(b * b, 2) if variant % 2 else F(4 * b) - F(2 * b * b, 3)
    lower = f"{b}(1-1/sqrt(2))"
    limit = (4 * b - reserve) / (2 * b)
    final = p(
        f"Instead, a constant load of $p$ kW runs from the start. Can it prevent all discard and keep at least ${frac(reserve)}$ kWh in storage at all times? Justify your answer.",
        f"For $0<=p<{b}$ the peak gain $({b}-p)^2/2$ must not exceed ${b * b}/4$, so $p>={lower}$. Larger loads also avoid overflow.",
        f"The minimum is at an endpoint by concavity. The final content ${4 * b}-{2 * b}p$ requires $p<={frac(limit)}$.",
        (
            "No. The upper bound is below the lower bound."
            if variant % 2
            else f"Yes. Any $p in [{lower},{frac(limit)}]$ kW works."
        ),
    )
    return Question(
        original.stem,
        [*original.parts[:-1], final],
        original.split,
        original.continuation,
        "Accept graphical bounds supported by exact values. Check both endpoints.",
    )


def recovery(r):
    n = r.choice([2, 3, 4])
    base = f"A sensor response is modelled by $f(t)=t^({n}) e^(-t)$ for $t>=0$, where time is measured in seconds."
    return Question(
        base,
        [
            p(
                "Find the time and value of the maximum. Justify your answer.",
                f"$f'(t)=t^({n - 1})({n}-t)e^(-t)$.",
                f"The derivative changes from positive to negative at ${n}$.",
                f"The peak is ${n**n} e^(-{n})$ at ${n}$ seconds.",
            ),
            p(
                "For which thresholds $c$ does $f(t)=c$ have exactly two distinct solutions?",
                "Use the increasing and decreasing branches and the limit 0 at infinity.",
                f"$0<c<{n**n}e^(-{n})$.",
            ),
            p(
                "Two readings exactly one second apart are equal. Find the earlier time.",
                f"At $t=0$ the readings differ. For $t>0$, $(1+1/t)^{n}=e$.",
                f"Take the positive root to get $1+1/t=e^(1/{n})$.",
                f"$t=1/(e^(1/{n})-1)$ seconds.",
            ),
            p(
                "A technician may now choose any separation $s>0$. Prove that each separation gives exactly one possible earlier time for equal readings.",
                f"Equality requires $(1+s/t)^{n}=e^s$ for $t>0$.",
                f"Solving gives $t=s/(e^(s/{n})-1)$.",
                "The denominator is positive. Reversing these steps verifies the unique solution.",
            ),
            p(
                "Can two equal readings be exactly symmetric in time about the peak? Justify your answer analytically.",
                f"For a half-gap $0<h<{n}$, the log of the later reading divided by the earlier one is $g(h)={n} ln(({n}+h)/({n}-h))-2h$.",
                f"$g(0)=0$ and $g'(h)=2h^2/({n * n}-h^2)>0$.",
                f"No. The later reading is larger. For $h={n}$ only the earlier reading is zero.",
            ),
        ],
        3,
        base,
        "Accept a rigorous inequality in place of differentiating the log ratio. Numerical examples alone are insufficient.",
    )


def investigations(r):
    q, fig = arch(r)
    return [q, waves(r), delays(r), storage(r), recovery(r)], fig

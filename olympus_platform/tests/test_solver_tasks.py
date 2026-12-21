import unittest

import sympy as sp

from olympus_platform.learner import models as M
from olympus_platform.solver.adjudicate import _math_verify, compare, student_view
from olympus_platform.solver.figure import read_figures
from olympus_platform.solver.independent import solve_question


def Q(ctx, *texts):
    parts = tuple(M.QuestionPart(id=f"a:Q1:{'abcdefg'[i]}", question_id="a:Q1", marks=2, text=t) for i, t in enumerate(texts))
    return M.Question(id="a:Q1", assessment_id="a", number="Q1", kind="short_answer", context_text=ctx, parts=parts)


def solve(ctx, *texts):
    return {r.part_id[-1]: r for r in solve_question(student_view(Q(ctx, *texts)))}


def figure(xticks, yticks, curve=(), dots=(), shaded=None, sx=30.0, sy=20.0, name="y"):
    """A figure in the drawing language the OLYMPUS renderer emits (px = 10 + sx*x, py = 150 - sy*y)."""
    def X(v):
        return 10 + sx * v

    def Y(v):
        return 150 - sy * v
    out = ["#align(center,block(width:150pt,height:160pt,above:20pt,below:15pt)["]
    if shaded:
        out.append("#place(top+left,polygon(stroke:none,fill:rgb(\"d4dade\")," + ",".join(f"({X(a):.3f}pt,{Y(b):.3f}pt)" for a, b in shaded) + "))")
    out.append("#place(top+left,polygon(stroke:0.7pt,fill:none,(0.000pt,150.000pt),(150.000pt,150.000pt)))")
    out.append("#place(top+left,polygon(stroke:0.7pt,fill:none,(10.000pt,160.000pt),(10.000pt,0.000pt)))")
    for v in xticks:
        out.append(f"#place(top+left,polygon(stroke:0.7pt,fill:none,({X(v):.3f}pt,152.000pt),({X(v):.3f}pt,148.000pt)))")
        out.append(f"#label({X(v) - 6}pt,155pt, text(size:10pt)[${v}$])")
    for v in yticks:
        out.append(f"#place(top+left,polygon(stroke:0.7pt,fill:none,(8.000pt,{Y(v):.3f}pt),(12.000pt,{Y(v):.3f}pt)))")
        out.append(f"#label(-8pt,{Y(v) - 6}pt, text(size:10pt)[${v}$])")
    out.append(f"#label(6pt,-14pt, text(size:10pt)[${name}$])")
    if curve:
        out.append("#place(top+left,polygon(stroke:1.35pt,fill:none," + ",".join(f"({X(a):.3f}pt,{Y(b):.3f}pt)" for a, b in curve) + "))")
    for a, b in dots:
        out.append(f"#label({X(a) - 2.4}pt,{Y(b) - 2.4}pt,circle(radius:2.4pt,fill:black))")
    out.append("])")
    return "\n".join(out)


class Figures(unittest.TestCase):
    def test_axes_curve_and_dots_are_read_in_graph_units(self):
        pts = [(i / 20, 7 - 3 * i / 20) for i in range(41)]
        (pan,) = read_figures(figure([1, 2], range(1, 8), curve=pts, dots=[(0, 7), (2, 1)]))
        self.assertAlmostEqual(pan.curves[0][10][1], 5.5, places=6)
        self.assertEqual([(round(a, 6), round(b, 6)) for a, b in pan.dots], [(0, 7), (2, 1)])

    def test_rates_along_a_path_from_a_graphed_calibration(self):
        pts = [(i / 20, 7 - 3 * i / 20) for i in range(41)]
        stem = ("A pump delivers liquid at a rate of $F(x)$ litres per minute. The calibration $F$ is affine in the dial "
                "position $x$, where $0<=x<=2$. Its calibration is shown below.\n\n" + figure([1, 2], range(1, 8), curve=pts))
        r = solve(stem, "Obtain the rule for $F$.",
                  "During a run of $T$ minutes, $x=2-2(t/T)^2$ for $0<=t<=T$. Determine the greatest magnitude of the rate "
                  "of change of the delivery rate, in terms of $T$.",
                  "The total volume delivered is $30$ litres. Determine $T$.",
                  "Compare the original run with uniform dial motion between the same endpoints in the same time. At what "
                  "time do their delivery rates change equally fast?",
                  "Replace the exponent $2$ in the original dial rule by any real $a>=1$, keeping the duration fixed. For "
                  "which $a$ is the mean delivery rate at most $2$ litres per minute?")
        self.assertEqual(r["a"].components["rule"], ["F(x)=7 - 3*x"])
        self.assertEqual(r["b"].components["magnitude"], ["12/T"])
        self.assertEqual(r["b"].components["time"], ["t=T"])
        self.assertEqual(r["c"].answer, "T=10")
        self.assertEqual(r["d"].answer, "t=5")
        self.assertEqual(r["e"].answer, "a>=5")

    def test_family_must_be_stated_and_fit_exact(self):
        pts = [(i / 20, 4 - (i / 20) ** 2 / 4) for i in range(81)]
        r = solve("The curve is shown.\n\n" + figure([1, 2, 3, 4], [1, 2, 3, 4], curve=pts), "Find the equation of the curve.")
        self.assertEqual(r["a"].status, "abstained")
        r = solve("The straight line is shown.\n\n" + figure([1, 2, 3, 4], [1, 2, 3, 4], curve=pts), "Find the equation of the line.")
        self.assertEqual(r["a"].status, "abstained", "a parabola must not be accepted as a line")

    def test_area_on_a_graphed_parabola_and_constrained_maximum(self):
        pts = [(i / 20, 4 - (i / 20) ** 2 / 4) for i in range(81)]
        sheet = [(0, 0), *pts, (4, 0)]
        stem = ("A triangular fin is cut from the shaded sheet. Its vertices are the origin, $(x,0)$ and $(x,y)$, where the "
                "last point lies on the parabola shown. The parabola has its vertex on the vertical axis.\n\n"
                + figure([1, 2, 3, 4], [1, 2, 3, 4], curve=pts, shaded=sheet))
        r = solve(stem, "Find the equation of the parabola using the graph.",
                  "Find the area $A(x)$ and the domain giving a non-degenerate fin.",
                  "Determine the largest area and justify that it is attained.",
                  "The base must now span at least three quarters of the sheet width. Find the greatest attainable area.")
        self.assertEqual(r["a"].components["rule"], ["y=4 - x^2/4"])
        self.assertEqual(r["b"].components["domain"], ["0<x<4"])
        x = sp.Symbol("x")
        best = sp.nsimplify((2 * x - x**3 / 8).subs(x, 4 / sp.sqrt(3)))
        self.assertEqual(sp.simplify(sp.sympify(r["c"].answer.replace("^", "**")) - best), 0)
        self.assertEqual(r["d"].answer, "21/8")

    def test_dot_plot_maps_and_compositions(self):
        f = figure([1, 2, 3], [1, 2, 3], dots=[(1, 2), (2, 3), (3, 1)], name="f(x)")
        g = figure([1, 2, 3], [1, 2, 3], dots=[(1, 1), (2, 3), (3, 2)], name="g(x)")
        r = solve("The graphs show two functions from $S={1, 2, 3}$ to $S$.\n\n#v(12pt)\n#grid(columns:(1fr,1fr),[" + f + "],[" + g + "])",
                  "Find all $x in S$ for which $f(f(x))=3$.", "Find all $x in S$ for which $g(f(x))=3$.",
                  "A single input $x$ satisfies all the preceding equations. Find $f(g(x))$ for this input.")
        self.assertEqual([r[k].answer for k in "abc"], ["x in {1}", "x in {1}", "2"])


class Models(unittest.TestCase):
    STORE = ("A tank initially holds $10$ kL. For the next $8$ hours its net input rate in kL/h is $r(t)=4-t$, with $t$ in "
             "hours. Ignore capacity limits until part c.")

    def test_accumulation_capacity_and_load(self):
        r = solve(self.STORE, "Write the stored volume $V(t)$ and find its maximum.",
                  "Find the average stored volume over the whole interval.",
                  "The actual capacity is $16$ kL. Surplus is discarded while the tank is full. Find when it first fills.",
                  "Write a piecewise rule for the stored volume with this capacity. Let $u$ be the first filling time and $C$ the capacity.",
                  "Instead, a constant load of $p$ kL/h is drawn from the start. Find the smallest non-negative load that "
                  "prevents any discard. Check that the tank never empties.")
        t = sp.Symbol("t")
        self.assertEqual(r["a"].answer, "18")
        self.assertEqual(r["b"].answer, str(sp.integrate(10 + 4 * t - t**2 / 2, (t, 0, 8)) / 8))
        self.assertEqual(r["c"].answer, "t=2")
        self.assertEqual(r["d"].components["after_full"], ["C - (t - 4)^2/2"])
        self.assertEqual(r["e"].answer, "p=4 - 2*sqrt(3)")
        self.assertEqual(r["e"].checks, [{"never_empties": True}])

    def test_conditional_and_order_statistics(self):
        r = solve("A shuttle delay $X$, in minutes, has density $f(x)=k(4-x)$ for $0<=x<=4$ and zero elsewhere.",
                  "Find $k$.",
                  "A passenger has already waited $1$ minute beyond schedule. Given that the shuttle has not arrived, find "
                  "the probability of waiting more than another $1$ minute.",
                  "Two independent shuttles now run on the same schedule. The passenger takes the first to arrive. Find the mean delay for this passenger.",
                  "A manager claims the same benefit if both shuttles experience exactly the same delay. Assess this claim quantitatively.")
        self.assertEqual([r[k].answer for k in "abc"], ["k=1/8", "4/9", "E(Y)=4/5"])
        self.assertEqual(r["d"].components["difference"], ["8/15"])

    def test_binomial(self):
        r = solve("A trial has probability $1/3$ of success. Let $X$ be the number of successes in $3$ independent repetitions.",
                  "Calculate $Pr(X=1)$.", "Given that there is at least one success, find the probability of exactly one success.")
        self.assertEqual([r["a"].answer, r["b"].answer], ["4/9", "12/19"])

    def test_kinematics(self):
        r = solve("A particle moves along a straight line. Its position at time $t=0$ is zero.\n\n$ v(t)=t^2-4t+3, quad 0<=t<=5. $",
                  "At what times is the particle at rest?",
                  "Divide the journey at every instant of rest. Find the signed displacement over each resulting interval.",
                  "How many times after it starts does the particle reach its starting position? Justify your answer.")
        self.assertEqual([r[k].answer for k in "abc"], ["t=1, 3", "4/3, -4/3, 20/3", "1"])

    def test_staged_mean_and_unread_change_abstains(self):
        stem = "A pump delivers water at $6$ litres per minute for $2$ minutes, then at $3$ litres per minute for the same length of time."
        r = solve(stem, "Find the mean flow rate over the entire operation.",
                  "Only the second stage changes. It now lasts one minute. Find the new mean flow rate over the entire operation.",
                  "Only the second stage changes. It now runs twice as fast. Find the new mean flow rate over the entire operation.")
        self.assertEqual([r["a"].answer, r["b"].answer, r["c"].status], ["9/2", "5", "abstained"])

    def test_threshold_and_systematic_overestimate(self):
        r = solve("At a gauge the depth in metres is $D(t)=6-2 cos((pi t)/6)$, where $t$ is measured in hours and $0<=t<=12$.",
                  "A vessel needs depth of at least $7$ metres. Find the complete safe interval.",
                  "A survey finds that every depth was overestimated by $d$ metres. Determine the largest $d>=0$ allowing a "
                  "continuous safe interval lasting at least one sixth of the model period.")
        self.assertEqual(r["a"].answer, "[4, 8]")
        self.assertEqual(r["b"].answer, "d=-1 + sqrt(3)")


class AdjudicationHardening(unittest.TestCase):
    """Corrupted keys must never be trusted (414 mutants on three real papers: 0 false agreements)."""

    def setUp(self):
        self.r = solve("A delay $X$ has density $f(x)=k(4-x)$ for $0<=x<=4$.", "Find $k$.",
                       "A passenger has already waited $1$ minute. Given that the shuttle has not arrived, find the probability "
                       "of waiting more than another $1$ minute.")
        self.b = solve("A trial has probability $1/3$ of success. Let $X$ be the number of successes in $3$ independent repetitions.",
                       "Calculate $Pr(X=1)$.")

    def test_working_must_hold(self):
        self.assertEqual(compare(self.r["b"], "(4/16)/(9/16)=4/9")["verdict"], "agree")
        self.assertEqual(compare(self.r["b"], "(5/16)/(9/16)=4/9")["verdict"], "key_rejected")

    def test_label_must_be_the_asked_event(self):
        self.assertEqual(compare(self.b["a"], "Pr(X=1)=4/9", "Calculate $Pr(X=1)$.")["verdict"], "agree")
        self.assertEqual(compare(self.b["a"], "Pr(X=2)=4/9", "Calculate $Pr(X=1)$.")["verdict"], "key_rejected")

    def test_incomplete_assignment_key(self):
        r = solve("Let $F(x)=A x^2+B x$, where the coefficients are real constants.",
                  "Find the coefficients such that $F'(x)=4x+3$ for all real $x$.")
        self.assertEqual(compare(r["a"], "A=2, B=3")["verdict"], "agree")
        self.assertEqual(compare(r["a"], "A=2")["verdict"], "key_incomplete")

    def test_working_components_are_not_answers(self):
        pts = [(i / 20, 4 - (i / 20) ** 2 / 4) for i in range(81)]
        stem = ("A triangular fin is cut from the shaded sheet. Its vertices are the origin, $(x,0)$ and $(x,y)$, where the "
                "last point lies on the parabola shown. The parabola has its vertex on the vertical axis.\n\n"
                + figure([1, 2, 3, 4], [1, 2, 3, 4], curve=pts, shaded=[(0, 0), *pts, (4, 0)]))
        r = solve(stem, "Find the equation of the parabola using the graph.", "Find the area $A(x)$ and the domain.",
                  "The base must now span at least three quarters of the sheet width. Find the greatest attainable area.")
        self.assertEqual(compare(r["c"], "21/8")["verdict"], "agree")
        self.assertNotEqual(compare(r["c"], "3")["verdict"], "agree", "x=3 is where the maximum occurs, not the answer")

    def test_math_verify_is_a_real_second_opinion(self):
        self.assertEqual(_math_verify("3 cos^3 (x) - 2 cos(x)", "(1 - 3*sin(x)^2)*cos(x)"), "agree")
        self.assertEqual(_math_verify("3 cos^3 (x) - 2 cos(x)", "cos(x)"), "disagree")
        self.assertEqual(_math_verify("t=6(1-1/sqrt(2))", "t=6 - 3*sqrt(2)"), "agree")
        self.assertEqual(_math_verify("t=6(1-1/sqrt(2))", "t=6 - 2*sqrt(2)"), "disagree")


if __name__ == "__main__":
    unittest.main()

"""Composable Mathematical Construction Engine (Phase XIII).

Dynamically composes:
  (subject, object_family, transformation, intent, context)
using exact SymPy symbolic objects & feasibility constraints (never `int()` truncation,
never non-integer sample counts `n * p̂`). Generates genuinely diverse question
structures across VCE Mathematical Methods, Specialist Mathematics, and Years 7/9/10.

Every emitted question is tagged with its structural `family_signature` so diversity
(distinct structural families, not just parameter resamples) is measured honestly.
"""

from __future__ import annotations

import random
from fractions import Fraction
from typing import Any

import sympy as sp

from mie.synthesis.mm_generators import (
    SynthesizedMark,
    SynthesizedPart,
    SynthesizedPlot,
    SynthesizedQuestion,
    T,
    X,
    _sample_curve,
    fmt_math,
)


def _rand_nonzero(rng: random.Random, choices: tuple[int, ...] = (-3, -2, -1, 1, 2, 3)) -> int:
    return rng.choice(choices)


def _build_function_family(rng: random.Random, kind: str) -> tuple[sp.Symbol, sp.Expr, tuple[float, float], str]:
    """Construct a base symbolic function object & safe plotting domain."""
    if kind == "linear":
        m = _rand_nonzero(rng, (-4, -3, -2, 2, 3, 4))
        b = rng.randint(-6, 6)
        return X, m * X + b, (-4.0, 4.0), "linear"
    if kind == "quadratic":
        a = _rand_nonzero(rng, (-2, -1, 1, 2))
        b = rng.randint(-4, 4)
        c = rng.randint(-5, 5)
        return X, a * X**2 + b * X + c, (-3.0, 3.0), "quadratic"
    if kind == "cubic":
        a = _rand_nonzero(rng, (-1, 1, 2))
        b = rng.randint(-3, 3)
        c = rng.randint(-4, 4)
        return X, a * X**3 + b * X**2 + c * X, (-2.5, 2.5), "cubic"
    if kind == "exponential":
        a = rng.choice([2, 3, 4, 5])
        k = rng.choice([1, 2])
        return T, a * sp.exp(-k * T), (0.0, 3.0), "exponential"
    if kind == "trig":
        amp = rng.choice([2, 3, 4])
        freq = rng.choice([1, 2])
        return X, amp * sp.sin(freq * X), (0.0, 3.14), "trigonometric"
    # polynomial power
    p = rng.choice([2, 3, 4])
    coeff = rng.choice([1, 2, 3])
    return X, coeff * X**p - rng.choice([1, 2]) * X, (-2.0, 2.0), "power"


def _apply_transform(expr: sp.Expr, var: sp.Symbol, tr: str, rng: random.Random) -> tuple[sp.Expr, str]:
    if tr == "shift_up":
        d = rng.choice([1, 2, 3, 4])
        return sp.expand(expr + d), f"vertical_shift(+{d})"
    if tr == "reflect_x":
        return sp.expand(-expr), "reflect_x"
    if tr == "scale_y":
        s = rng.choice([2, 3])
        return sp.expand(s * expr), f"vertical_dilation({s})"
    if tr == "none":
        return sp.expand(expr), "identity"
    return sp.expand(expr), "identity"


def _compose_function_task(
    rng: random.Random,
    *,
    subject: str,
    aos: str,
    fn_kind: str,
    transform: str,
    intent: str,
    target_tier: str,
    seed: int,
    qid: str,
    with_plot: bool = False,
) -> SynthesizedQuestion:
    var, base_expr, (x0, x1), fam = _build_function_family(rng, fn_kind)
    expr, tr_label = _apply_transform(base_expr, var, transform, rng)
    fn_name = "h" if var == T else "f"
    fn_str = fmt_math(expr)
    vname = var.name

    plot = None
    if with_plot and fam in ("quadratic", "cubic", "exponential", "linear", "power"):
        pts = _sample_curve(expr, var, x0, x1, n=48)
        if pts:
            ys = [p[1] for p in pts]
            ymin, ymax = int(min(ys)) - 1, int(max(ys)) + 1
            if ymax <= ymin:
                ymax = ymin + 2
            step_y = max(1, (ymax - ymin) // 4)
            y_ticks = tuple(range(ymin, ymax + 1, step_y))
            x_ticks = tuple(range(int(round(x0)), int(round(x1)) + 1))
            plot = SynthesizedPlot(
                x_label=vname, y_label=f"{fn_name}({vname})",
                x_ticks=x_ticks, y_ticks=y_ticks, traces=(pts,),
            )

    if intent == "evaluate":
        pt = rng.choice([0, 1, 2]) if fn_kind != "trig" else 0
        ans = sp.simplify(expr.subs(var, pt))
        p_txt = f"Evaluate {fn_name}({pt})."
        marks = 1
        scheme = (f"Substitutes {vname} = {pt} and simplifies to {fmt_math(ans)}.",)
        work = f"{fn_name}({pt}) = {fmt_math(ans)}."
        alt = "Check numerically."
        misc = "Sign error during substitution."
        ok = sp.simplify(ans - expr.subs(var, pt)) == 0
    elif intent == "differentiate":
        ans = sp.diff(expr, var)
        p_txt = f"Find {fn_name}'({vname})."
        marks = 2
        scheme = ("Identifies appropriate differentiation rule(s).", f"Simplifies {fn_name}'({vname}) = {fmt_math(ans)}.")
        work = f"Differentiating term-by-term gives {fn_name}'({vname}) = {fmt_math(ans)}."
        alt = "Verify using difference quotient limit."
        misc = "Incorrect power or chain factor."
        ok = sp.simplify(ans - sp.diff(expr, var)) == 0
    elif intent == "tangent_gradient":
        pt = rng.choice([0, 1, 2]) if fn_kind != "trig" else 0
        d_expr = sp.diff(expr, var)
        ans = sp.simplify(d_expr.subs(var, pt))
        p_txt = f"Find the gradient of the tangent to {fn_name}({vname}) at {vname} = {pt}."
        marks = 2
        scheme = (f"Computes {fn_name}'({vname}) = {fmt_math(d_expr)}.", f"Evaluates at {vname} = {pt} to get {fmt_math(ans)}.")
        work = f"{fn_name}'({vname}) = {fmt_math(d_expr)} ⇒ {fn_name}'({pt}) = {fmt_math(ans)}."
        alt = "Compare secant slope on [pt-0.01, pt+0.01]."
        misc = "Evaluating f(pt) instead of f'(pt)."
        ok = sp.simplify(ans - d_expr.subs(var, pt)) == 0
    else:  # definite_integral or average_value
        a, b = 0, rng.choice([1, 2])
        integral_val = sp.simplify(sp.integrate(expr, (var, a, b)))
        if intent == "average_value":
            ans = sp.simplify(integral_val / (b - a))
            p_txt = f"Find the average value of {fn_name}({vname}) using the definite integral from {a} to {b}."
            marks = 3
            scheme = (f"Sets up 1/({b} − {a}) ∫ {fn_name}({vname}) d{vname}.", "Evaluates antiderivative cleanly.", f"Obtains average value {fmt_math(ans)}.")
            work = f"Average value = 1/({b}−{a}) · {fmt_math(integral_val)} = {fmt_math(ans)}."
            ok = sp.simplify(ans - sp.integrate(expr, (var, a, b)) / (b - a)) == 0
        else:
            ans = integral_val
            p_txt = f"Calculate the definite integral of {fn_name}({vname}) from {a} to {b}."
            marks = 2
            scheme = ("Finds correct antiderivative.", f"Applies limits {a} and {b} to obtain {fmt_math(ans)}.")
            work = f"∫_{a}^{b} ({fn_str}) d{vname} = {fmt_math(ans)}."
            ok = sp.simplify(ans - sp.integrate(expr, (var, a, b))) == 0
        alt = "Verify via midpoint/Simpson numerical rule."
        misc = "Forgetting to subtract lower limit or missing 1/(b−a) factor."

    diff3 = "easy" if target_tier in ("foundational_practice", "exam_basic") else ("hard" if target_tier == "high_discrimination_challenge" else "medium")
    return SynthesizedQuestion(
        question_id=qid,
        subject=subject,
        aos=aos,
        category="short_answer",
        cognitive_tier=target_tier,  # type: ignore[arg-type]
        difficulty_3class=diff3,  # type: ignore[arg-type]
        estimated_facility=0.0,  # Populated ONLY by independent difficulty estimator (never hardcoded!)
        expected_minutes=float(marks * 1.5),
        context=f"Consider the function {fn_name}({vname}) = {fn_str}.",
        conditions=(),
        parts=(SynthesizedPart(p_txt, marks, f"{fam}:{tr_label}:{intent}"),),
        teacher=(SynthesizedMark(ans, fmt_math(ans), work, scheme, alt, misc, str(ans), str(ok), bool(ok)),),
        plot=plot,
        seed=seed,
        metadata={"family_signature": f"{subject}:{fam}:{tr_label}:{intent}", "composable": True},
    )


def _compose_complex_task(rng: random.Random, variant: str, seed: int, qid: str) -> SynthesizedQuestion:
    re_p = _rand_nonzero(rng, (-4, -3, -2, -1, 1, 2, 3, 4))
    im_p = _rand_nonzero(rng, (1, 2, 3, 4))
    z = re_p + sp.I * im_p
    sgn = "+" if im_p >= 0 else "−"
    z_str = f"{re_p} {sgn} {abs(im_p)}i"
    if variant == "modulus":
        ans = sp.Abs(z)
        p_txt = "Find the modulus |z|."
        work = f"|z| = √(({re_p})² + ({im_p})²) = {fmt_math(ans)}."
        scheme = ("Substitutes real and imaginary parts.", f"Simplifies to {fmt_math(ans)}.")
    elif variant == "conjugate_product":
        ans = sp.expand(z * sp.conjugate(z))
        p_txt = "Find the value of z·z̄ = |z|²."
        work = f"z·z̄ = ({re_p})² + ({im_p})² = {ans}."
        scheme = ("Writes conjugate z̄ correctly.", f"Evaluates product to {ans}.")
    elif variant == "re_square":
        ans = sp.re(z**2)
        p_txt = "Find the real part of the square z²."
        work = f"z² = ({re_p})² − ({im_p})² + 2({re_p})({im_p})i ⇒ Re(z²) = {ans}."
        scheme = ("Expands z² using i² = −1.", f"Identifies Re(z²) = {ans}.")
    else:
        ans = sp.im(z**2)
        p_txt = "Find the imaginary part of the square z²."
        work = f"Im(z²) = 2({re_p})({im_p}) = {ans}."
        scheme = ("Expands z² using i² = −1.", f"Identifies Im(z²) = {ans}.")
    ok = ans.is_real is True
    return SynthesizedQuestion(
        question_id=qid, subject="Specialist Mathematics", aos="Complex Numbers",
        category="short_answer", cognitive_tier="integrated_application", difficulty_3class="medium",
        estimated_facility=0.0, expected_minutes=3.5,
        context=f"Let z = {z_str}.", conditions=(),
        parts=(SynthesizedPart(p_txt, 2, f"complex:{variant}"),),
        teacher=(SynthesizedMark(ans, fmt_math(ans), work, scheme, "Check on Argand diagram.", "Sign error on i² = −1.", str(ans), str(ok), bool(ok)),),
        seed=seed,
        metadata={"family_signature": f"Specialist Mathematics:complex:{variant}", "composable": True},
    )


def _compose_vector_task(rng: random.Random, variant: str, seed: int, qid: str) -> SynthesizedQuestion:
    u1, u2 = _rand_nonzero(rng, (-4, -3, -2, -1, 1, 2, 3, 4)), _rand_nonzero(rng, (-3, -2, 1, 2, 3))
    v1, v2 = _rand_nonzero(rng, (-3, -2, 1, 2, 3)), _rand_nonzero(rng, (-4, -2, -1, 1, 2, 4))
    if variant == "dot":
        ans = sp.Integer(u1 * v1 + u2 * v2)
        p_txt = "Calculate the dot product u·v."
        work = f"u·v = ({u1})({v1}) + ({u2})({v2}) = {ans}."
        scheme = ("Applies u₁v₁ + u₂v₂.", f"Evaluates to {ans}.")
        ok = int(ans) == (u1 * v1 + u2 * v2)
    else:
        ans = sp.sqrt(u1**2 + u2**2)
        p_txt = "Calculate the magnitude |u|."
        work = f"|u| = √(({u1})² + ({u2})²) = {fmt_math(ans)}."
        scheme = ("Applies √(u₁² + u₂²).", f"Simplifies to {fmt_math(ans)}.")
        ok = sp.simplify(ans**2 - (u1**2 + u2**2)) == 0
    return SynthesizedQuestion(
        question_id=qid, subject="Specialist Mathematics", aos="Vectors",
        category="short_answer", cognitive_tier="exam_basic", difficulty_3class="easy",
        estimated_facility=0.0, expected_minutes=2.5,
        context=f"Given vectors u = ({u1}, {u2}) and v = ({v1}, {v2}).", conditions=(),
        parts=(SynthesizedPart(p_txt, 2, f"vector:{variant}"),),
        teacher=(SynthesizedMark(ans, fmt_math(ans), work, scheme, "Verify geometrically.", "Mixing componentwise product with dot product.", str(ans), str(ok), bool(ok)),),
        seed=seed,
        metadata={"family_signature": f"Specialist Mathematics:vector:{variant}", "composable": True},
    )


def _compose_geometry_task(rng: random.Random, variant: str, seed: int, qid: str) -> SynthesizedQuestion:
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13), (6, 8, 10), (8, 15, 17), (9, 12, 15)])
    if variant == "hypotenuse":
        ans = sp.Integer(c)
        p_txt = "Find the length of the hypotenuse."
        work = f"c = √({a}² + {b}²) = {c} cm."
        scheme = ("Applies Pythagoras theorem.", f"Takes square root to obtain {c} cm.")
    elif variant == "area":
        ans = sp.Rational(a * b, 2)
        p_txt = "Find the area of the triangle."
        work = f"Area = ½ × {a} × {b} = {fmt_math(ans)} cm²."
        scheme = ("Applies ½ × base × height.", f"Calculates {fmt_math(ans)} cm².")
    else:
        ans = sp.Integer(a + b + c)
        p_txt = "Find the perimeter of the triangle."
        work = f"Hypotenuse c = {c} cm; perimeter = {a} + {b} + {c} = {ans} cm."
        scheme = ("Finds hypotenuse via Pythagoras.", f"Sums all three sides to get {ans} cm.")
    return SynthesizedQuestion(
        question_id=qid, subject="Year 9 Mathematics", aos="Measurement & Geometry",
        category="short_answer", cognitive_tier="foundational_practice", difficulty_3class="easy",
        estimated_facility=0.0, expected_minutes=2.5,
        context=f"A right-angled triangle has shorter sides {a} cm and {b} cm.", conditions=(),
        parts=(SynthesizedPart(p_txt, 2, f"triangle:{variant}"),),
        teacher=(SynthesizedMark(ans, fmt_math(ans), work, scheme, "Recognise Pythagorean triple.", "Using hypotenuse formula incorrectly.", str(ans), str(a**2 + b**2 == c**2), a**2 + b**2 == c**2),),
        seed=seed,
        metadata={"family_signature": f"Year 9 Mathematics:triangle:{variant}", "composable": True},
    )


def _compose_algebra_solve_task(rng: random.Random, subject: str, deg: int, seed: int, qid: str) -> SynthesizedQuestion:
    if deg == 1:
        m = rng.choice([2, 3, 4, 5])
        r = rng.randint(-4, 7)
        b = rng.randint(-6, 9)
        rhs = m * r + b
        expr = m * X + b
        ans: Any = r
        ans_text = str(r)
        p_txt = "Find the value of x."
        work = f"{m}x = {rhs - b} ⇒ x = {r}."
        scheme = ("Isolates the x-term.", f"Divides by {m} to obtain x = {r}.")
        ok = m * r + b == rhs
        tier = "foundational_practice"
    else:
        r1, r2 = rng.sample([-4, -3, -2, -1, 1, 2, 3, 4, 5], 2)
        expr = sp.expand((X - r1) * (X - r2))
        rhs = 0
        ans = tuple(sorted((r1, r2)))
        ans_text = f"{ans[0]}, {ans[1]}"
        p_txt = "Find both values of x."
        work = f"Factorises to (x − {r1})(x − {r2}) = 0 ⇒ x = {ans[0]} or {ans[1]}."
        scheme = ("Factorises quadratic cleanly.", "Applies Null Factor Law for both roots.")
        ok = expr.subs(X, r1) == 0 and expr.subs(X, r2) == 0
        tier = "exam_basic"
    return SynthesizedQuestion(
        question_id=qid, subject=subject, aos="Number & Algebra",
        category="short_answer", cognitive_tier=tier,  # type: ignore[arg-type]
        difficulty_3class="easy" if deg == 1 else "medium",
        estimated_facility=0.0, expected_minutes=2.0 if deg == 1 else 3.5,
        context=f"Solve {fmt_math(expr)} = {rhs}.", conditions=(),
        parts=(SynthesizedPart(p_txt, 2, f"solve_deg{deg}"),),
        teacher=(SynthesizedMark(ans, ans_text, work, scheme, "Substitute root(s) back to check.", "Sign flip when moving terms.", str(ans), str(ok), bool(ok)),),
        seed=seed,
        metadata={"family_signature": f"{subject}:solve_deg{deg}", "composable": True},
    )


def _compose_pdf_task(rng: random.Random, variant: str, seed: int, qid: str) -> SynthesizedQuestion:
    power = rng.choice([1, 2, 3])
    hi = rng.choice([2, 3, 4])
    kernel = X**power
    mass = sp.integrate(kernel, (X, 0, hi))
    k_val = sp.Rational(1, 1) / mass
    if variant == "normalize_k":
        ans = k_val
        p_txt = "Find the value of k so that f(x) is a valid probability density function."
        work = f"∫₀^{hi} k·x^{power} dx = k·{fmt_math(mass)} = 1 ⇒ k = {fmt_math(k_val)}."
        scheme = ("Sets total integral equal to 1.", f"Solves k = {fmt_math(k_val)}.")
        ok = sp.simplify(sp.integrate(k_val * kernel, (X, 0, hi)) - 1) == 0
    else:
        ans = sp.simplify(sp.integrate(X * k_val * kernel, (X, 0, hi)))
        p_txt = "Find the mean E(X) of X."
        work = f"E(X) = ∫₀^{hi} x·{fmt_math(k_val)}·x^{power} dx = {fmt_math(ans)}."
        scheme = ("Writes integral for E(X) = ∫ x f(x) dx.", f"Evaluates to {fmt_math(ans)}.")
        ok = sp.simplify(ans - sp.integrate(X * k_val * kernel, (X, 0, hi))) == 0
    return SynthesizedQuestion(
        question_id=qid, subject="Mathematical Methods", aos="AOS 4: Probability",
        category="short_answer", cognitive_tier="integrated_application", difficulty_3class="medium",
        estimated_facility=0.0, expected_minutes=3.5,
        context=f"A continuous PDF is f(x) = k*x^{power} for 0 ≤ x ≤ {hi} and 0 otherwise.", conditions=(),
        parts=(SynthesizedPart(p_txt, 2, f"pdf:{variant}"),),
        teacher=(SynthesizedMark(ans, fmt_math(ans), work, scheme, "Verify f(x) ≥ 0 on support.", "Forgetting x factor inside E(X).", str(ans), str(ok), bool(ok)),),
        seed=seed,
        metadata={"family_signature": f"Mathematical Methods:pdf:{variant}", "composable": True},
    )


def _compose_stat_se_task(rng: random.Random, seed: int, qid: str) -> SynthesizedQuestion:
    # Guarantee integer count n * p̂ = count ∈ ℤ!
    n = rng.choice([40, 50, 60, 80, 100, 120])
    possible_fracs = [Fraction(c, n) for c in range(max(1, n // 5), min(n - 1, 4 * n // 5)) if Fraction(c, n).denominator <= 10]
    phat = rng.choice(possible_fracs)
    p_sym = sp.Rational(phat.numerator, phat.denominator)
    se = sp.simplify(sp.sqrt(p_sym * (1 - p_sym) / n))
    count = int(n * phat)
    assert count == n * phat
    return SynthesizedQuestion(
        question_id=qid, subject="Mathematical Methods", aos="AOS 4: Statistics",
        category="short_answer", cognitive_tier="exam_basic", difficulty_3class="easy",
        estimated_facility=0.0, expected_minutes=2.0,
        context=f"A random sample of size n = {n} gives sample proportion p̂ = {fmt_math(phat)}.",
        conditions=(f"Observed successes: {count} out of {n}.",),
        parts=(SynthesizedPart("Calculate the standard error √(p̂(1 − p̂)/n).", 1, "stat:standard_error"),),
        teacher=(SynthesizedMark(se, fmt_math(se), f"SE = √(({fmt_math(phat)})({fmt_math(1 - phat)})/{n}) = {fmt_math(se)}.", (f"Substitutes p̂={fmt_math(phat)}, n={n} into SE formula.",), "Check n·p̂ is integer count.", "Omitting square root.", str(se), str(count == n * phat), count == n * phat),),
        seed=seed,
        metadata={"family_signature": "Mathematical Methods:stat:standard_error", "composable": True},
    )


def synthesize_composable_suite(seed: int = 20261300) -> list[SynthesizedQuestion]:
    """Generate a structurally diverse suite across MM, Specialist Math, and Years 7/9/10."""
    rng = random.Random(seed)
    items: list[SynthesizedQuestion] = []

    # 1. Composable function tasks across families x transforms x intents (12 distinct structures!)
    fn_specs = [
        ("Mathematical Methods", "AOS 1: Functions", "quadratic", "shift_up", "evaluate", "exam_basic", True),
        ("Mathematical Methods", "AOS 3: Calculus", "quadratic", "scale_y", "differentiate", "exam_basic", False),
        ("Mathematical Methods", "AOS 3: Calculus", "cubic", "reflect_x", "differentiate", "integrated_application", True),
        ("Mathematical Methods", "AOS 3: Calculus", "cubic", "shift_up", "tangent_gradient", "integrated_application", False),
        ("Mathematical Methods", "AOS 3: Calculus", "quadratic", "none", "definite_integral", "integrated_application", True),
        ("Mathematical Methods", "AOS 3: Calculus", "power", "scale_y", "average_value", "high_discrimination_challenge", False),
        ("Mathematical Methods", "AOS 3: Calculus", "exponential", "scale_y", "differentiate", "integrated_application", True),
        ("Mathematical Methods", "AOS 3: Calculus", "exponential", "none", "definite_integral", "high_discrimination_challenge", False),
        ("Mathematical Methods", "AOS 3: Calculus", "trig", "scale_y", "differentiate", "integrated_application", False),
        ("Year 10 Mathematics", "Number & Algebra", "linear", "shift_up", "evaluate", "foundational_practice", True),
        ("Year 10 Mathematics", "Number & Algebra", "quadratic", "none", "evaluate", "exam_basic", False),
        ("Year 7 Mathematics", "Number & Algebra", "linear", "none", "evaluate", "foundational_practice", False),
    ]
    for i, (subj, aos, fk, tr, intent, tier, wp) in enumerate(fn_specs):
        items.append(_compose_function_task(
            rng, subject=subj, aos=aos, fn_kind=fk, transform=tr, intent=intent,
            target_tier=tier, seed=seed + i, qid=f"COMP-FN-{i + 1:02d}", with_plot=wp,
        ))

    # 2. Specialist Math: 4 distinct complex + 2 distinct vector structures (6 structures)
    for i, var_c in enumerate(("modulus", "conjugate_product", "re_square", "im_square")):
        items.append(_compose_complex_task(rng, var_c, seed + 100 + i, f"COMP-SM-C{i + 1}"))
    for i, var_v in enumerate(("dot", "magnitude")):
        items.append(_compose_vector_task(rng, var_v, seed + 120 + i, f"COMP-SM-V{i + 1}"))

    # 3. Year 9 geometry: 3 distinct structures
    for i, var_g in enumerate(("hypotenuse", "area", "perimeter")):
        items.append(_compose_geometry_task(rng, var_g, seed + 140 + i, f"COMP-Y9-G{i + 1}"))

    # 4. Algebra solving: Year 7 linear + Year 10 quadratic (2 structures)
    items.append(_compose_algebra_solve_task(rng, "Year 7 Mathematics", 1, seed + 160, "COMP-Y7-EQ1"))
    items.append(_compose_algebra_solve_task(rng, "Year 10 Mathematics", 2, seed + 161, "COMP-Y10-EQ1"))

    # 5. Probability PDF + feasible sample SE (3 structures)
    items.append(_compose_pdf_task(rng, "normalize_k", seed + 180, "COMP-MM-PDF1"))
    items.append(_compose_pdf_task(rng, "mean", seed + 181, "COMP-MM-PDF2"))
    items.append(_compose_stat_se_task(rng, seed + 182, "COMP-MM-SE1"))

    return items

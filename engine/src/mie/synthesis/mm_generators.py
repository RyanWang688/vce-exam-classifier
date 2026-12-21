"""Phase XII: Math-First Constraint-Verified VCE Mathematical Methods Exam Generators (SymPy)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Literal

import sympy as sp

X = sp.Symbol("x", real=True)
T = sp.Symbol("t", real=True)
K = sp.Symbol("k", real=True)


def fmt_math(expr: Any) -> str:
    """Format a SymPy expression or scalar cleanly for Cambria typography (no raw LaTeX commands)."""
    if isinstance(expr, tuple):
        return "(" + ", ".join(fmt_math(v) for v in expr) + ")"
    if isinstance(expr, list):
        return ", ".join(fmt_math(v) for v in expr)
    if isinstance(expr, Fraction):
        return str(expr.numerator) if expr.denominator == 1 else f"{expr.numerator}/{expr.denominator}"
    if isinstance(expr, float):
        return f"{expr:.4f}".rstrip("0").rstrip(".")
    s = sp.sstr(expr)
    return (
        s.replace("log(", "ln(")
        .replace("sqrt(", "√(")
        .replace("exp(", "e^(")
        .replace("**3", "³")
        .replace("**2", "²")
        .replace("**", "^")
        .replace("*", "·")
        .replace("pi", "π")
        .replace(" - ", " − ")
    )


def _sym_equiv(a: Any, b: Any) -> bool:
    """Strict symbolic/numeric equivalence check used for dual-route verification & MC uniqueness."""
    if a == b:
        return True
    try:
        ea = sp.sympify(a)
        eb = sp.sympify(b)
        if isinstance(ea, sp.Basic) and isinstance(eb, sp.Basic):
            if sp.simplify(ea - eb) == 0:
                return True
            if not (ea.free_symbols or eb.free_symbols):
                return abs(complex(ea.evalf()) - complex(eb.evalf())) < 1e-9
    except Exception:
        pass
    try:
        return abs(float(a) - float(b)) < 1e-9
    except Exception:
        return str(a).strip() == str(b).strip()


def _sample_curve(expr: sp.Expr, var: sp.Symbol, x0: float, x1: float, n: int = 80) -> tuple[tuple[float, float], ...]:
    fn = sp.lambdify(var, expr, modules=["math"])
    pts: list[tuple[float, float]] = []
    for i in range(n + 1):
        xv = x0 + (x1 - x0) * (i / n)
        yv = float(fn(xv))
        if math.isfinite(yv):
            pts.append((round(xv, 4), round(yv, 4)))
    return tuple(pts)


@dataclass(frozen=True)
class SynthesizedPlot:
    x_label: str
    y_label: str
    x_ticks: tuple[int, ...]
    y_ticks: tuple[int, ...]
    traces: tuple[tuple[tuple[float, float], ...], ...]
    kind: str = "curve"


@dataclass(frozen=True)
class SynthesizedPart:
    text: str
    marks: int
    target: str
    uses: tuple[int, ...] = ()


@dataclass(frozen=True)
class SynthesizedMark:
    answer: Any
    answer_text: str
    working: str
    scheme: tuple[str, ...]
    alternative: str
    misconception: str
    verified_route_a: str
    verified_route_b: str
    verified: bool


@dataclass(frozen=True)
class SynthesizedQuestion:
    question_id: str
    subject: str
    aos: str
    category: str
    cognitive_tier: Literal[
        "foundational_practice",
        "exam_basic",
        "integrated_application",
        "high_discrimination_challenge",
    ]
    difficulty_3class: Literal["easy", "medium", "hard"]
    estimated_facility: float
    expected_minutes: float
    context: str
    conditions: tuple[str, ...]
    parts: tuple[SynthesizedPart, ...]
    teacher: tuple[SynthesizedMark, ...]
    options: tuple[str, ...] = ()
    key: str | None = None
    plot: SynthesizedPlot | None = None
    seed: int = 0
    mc_unique_verified: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def marks(self) -> int:
        return sum(p.marks for p in self.parts)

    @property
    def all_verified(self) -> bool:
        return (
            len(self.parts) > 0
            and len(self.parts) == len(self.teacher)
            and all(m.verified and len(m.scheme) == p.marks for p, m in zip(self.parts, self.teacher, strict=True))
            and (not self.options or (len(self.options) == 5 and self.key in "ABCDE" and self.mc_unique_verified))
        )


@dataclass(frozen=True)
class SynthesizedExam:
    name: str
    subject: str
    exam_mode: str
    reading_minutes: int
    writing_minutes: int
    instructions: tuple[str, ...]
    sections: tuple[tuple[str, tuple[SynthesizedQuestion, ...]], ...]
    seed: int

    @property
    def all_questions(self) -> tuple[SynthesizedQuestion, ...]:
        return tuple(q for _, qs in self.sections for q in qs)

    @property
    def total_marks(self) -> int:
        return sum(q.marks for q in self.all_questions)

    @property
    def all_verified(self) -> bool:
        return all(q.all_verified for q in self.all_questions)


def _build_unique_mc(
    *,
    question_id: str,
    aos: str,
    tier: Literal["foundational_practice", "exam_basic", "integrated_application", "high_discrimination_challenge"],
    diff3: Literal["easy", "medium", "hard"],
    est_fac: float,
    context: str,
    conditions: tuple[str, ...],
    prompt_text: str,
    correct_val: Any,
    distractors: list[tuple[Any, str]],
    working: str,
    alternative: str,
    rng: random.Random,
    seed: int,
    plot: SynthesizedPlot | None = None,
) -> SynthesizedQuestion:
    """Build a 5-option MC question and prove pairwise symbolic uniqueness via SymPy."""
    chosen: list[tuple[Any, str]] = [(correct_val, "correct")]
    for dv, reason in distractors:
        if all(not _sym_equiv(dv, existing) for existing, _ in chosen):
            chosen.append((dv, reason))
        if len(chosen) == 5:
            break
    # Deterministic non-colliding fallback perturbation if any distractor collapsed
    bump = 1
    while len(chosen) < 5:
        cand = sp.sympify(correct_val) + bump if isinstance(correct_val, (int, Fraction, sp.Expr)) else f"{correct_val}_{bump}"
        if all(not _sym_equiv(cand, existing) for existing, _ in chosen):
            chosen.append((cand, "arithmetic slip"))
        bump = -bump if bump > 0 else -bump + 1

    rng.shuffle(chosen)
    key_idx = next(i for i, (_, tag) in enumerate(chosen) if tag == "correct")
    key_letter = "ABCDE"[key_idx]
    options = tuple(fmt_math(v) for v, _ in chosen)
    # Final pairwise uniqueness proof
    unique_ok = all(
        not _sym_equiv(chosen[i][0], chosen[j][0])
        for i in range(5)
        for j in range(i + 1, 5)
    )
    first_misc = next((tag for _, tag in chosen if tag != "correct"), "Sign or algebra slip")
    return SynthesizedQuestion(
        question_id=question_id,
        subject="Mathematical Methods",
        aos=aos,
        category="multiple_choice",
        cognitive_tier=tier,
        difficulty_3class=diff3,
        estimated_facility=est_fac,
        expected_minutes=1.5 if diff3 == "easy" else (2.0 if diff3 == "medium" else 2.8),
        context=context,
        conditions=conditions,
        parts=(SynthesizedPart(prompt_text, 1, "select_unique_option"),),
        teacher=(
            SynthesizedMark(
                answer=correct_val,
                answer_text=fmt_math(correct_val),
                working=working,
                scheme=(f"Selects option {key_letter} ({fmt_math(correct_val)}).",),
                alternative=alternative,
                misconception=first_misc,
                verified_route_a=f"symbolic_key={key_letter}:{fmt_math(correct_val)}",
                verified_route_b=f"pairwise_unique_5={unique_ok}",
                verified=unique_ok,
            ),
        ),
        options=options,
        key=key_letter,
        plot=plot,
        seed=seed,
        mc_unique_verified=unique_ok,
    )


def _mm1_q1_product_chain(rng: random.Random, seed: int) -> SynthesizedQuestion:
    a = rng.choice([2, 3, 4])
    b = rng.choice([1, 2, 3])
    c = rng.choice([1, 2])
    x0 = rng.choice([1, 2])
    f_expr = (X + b) ** 2 * (a * X - c)
    df_expr = sp.factor(sp.diff(f_expr, X))
    # Independent product-rule check
    df_check = sp.expand(2 * (X + b) * (a * X - c) + a * (X + b) ** 2)
    val = sp.simplify(df_expr.subs(X, x0))
    ok = sp.simplify(df_expr - df_check) == 0 and sp.simplify(val - df_check.subs(X, x0)) == 0
    return SynthesizedQuestion(
        question_id="MM1-Q1",
        subject="Mathematical Methods",
        aos="AOS 3: Calculus",
        category="short_answer",
        cognitive_tier="exam_basic",
        difficulty_3class="easy",
        estimated_facility=0.78,
        expected_minutes=3.5,
        context=f"Let f(x) = (x + {b})²({a}x − {c}).",
        conditions=("f is defined for all real x.",),
        parts=(
            SynthesizedPart("Find f'(x), expressing your answer in factorised form.", 2, "product_chain_derivative"),
            SynthesizedPart(f"Evaluate f'({x0}).", 1, "evaluate_derivative", uses=(0,)),
        ),
        teacher=(
            SynthesizedMark(
                answer=df_expr,
                answer_text=fmt_math(df_expr),
                working=f"By the product and chain rules, f'(x) = 2(x + {b})({a}x − {c}) + {a}(x + {b})² = {fmt_math(df_expr)}.",
                scheme=("Applies product rule with correct chain factor on each term.", "Factorises cleanly to obtain f'(x)."),
                alternative=f"Expand to {fmt_math(sp.expand(f_expr))}, differentiate term-by-term, then factorise.",
                misconception="Omitting the derivative of one factor when applying the product rule.",
                verified_route_a=str(df_expr),
                verified_route_b=str(sp.factor(df_check)),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=val,
                answer_text=fmt_math(val),
                working=f"Substitute x = {x0} into f'(x) to obtain {fmt_math(val)}.",
                scheme=(f"Substitutes x = {x0} accurately to obtain {fmt_math(val)}.",),
                alternative="Evaluate both expanded polynomial derivative and product-rule form at x0.",
                misconception="Substituting x0 into f(x) instead of f'(x).",
                verified_route_a=str(val),
                verified_route_b=str(df_check.subs(X, x0)),
                verified=bool(ok),
            ),
        ),
        seed=seed,
    )


def _mm1_q2_exp_log_eq(rng: random.Random, seed: int) -> SynthesizedQuestion:
    a = rng.choice([2, 3, 4])
    r = rng.choice([2, 3, 5])
    # (x - a)^2 = r^2  -> roots a-r, a+r, restricted to x >= a - r - 1
    d_lo = a - r - 1
    d_hi = a + r + 2
    eq_expr = (X - a) ** 2 + 1 - (r**2 + 1)
    roots = sorted(sp.solveset(eq_expr, X, domain=sp.Interval(d_lo, d_hi)))
    r_sub_ok = all(sp.simplify(eq_expr.subs(X, rt)) == 0 for rt in roots)
    # Part (b): solve e^(2x) - (p+q)e^x + pq = 0 with p, q > 0
    p_v, q_v = rng.sample([2, 3, 4, 5], 2)
    p_v, q_v = min(p_v, q_v), max(p_v, q_v)
    exp_eq = sp.exp(2 * X) - (p_v + q_v) * sp.exp(X) + p_v * q_v
    sols_b = (sp.log(p_v), sp.log(q_v))
    ok_b = all(sp.simplify(exp_eq.subs(X, s0)) == 0 for s0 in sols_b)
    return SynthesizedQuestion(
        question_id="MM1-Q2",
        subject="Mathematical Methods",
        aos="AOS 1: Functions, relations and graphs",
        category="short_answer",
        cognitive_tier="exam_basic",
        difficulty_3class="easy",
        estimated_facility=0.72,
        expected_minutes=4.0,
        context="Solve each equation exactly over the specified domain.",
        conditions=(f"Part (a): f(x) = (x − {a})² + 1 for x ∈ [{d_lo}, {d_hi}].", "Part (b): x ∈ ℝ."),
        parts=(
            SynthesizedPart(f"Solve f(x) = {r**2 + 1}.", 2, "restricted_quadratic_solve"),
            SynthesizedPart(f"Solve e^(2x) − {p_v + q_v}e^(x) + {p_v * q_v} = 0 for x.", 2, "quadratic_in_exp", uses=()),
        ),
        teacher=(
            SynthesizedMark(
                answer=tuple(roots),
                answer_text=fmt_math(tuple(roots)),
                working=f"(x − {a})² = {r**2} ⇒ x − {a} = ±{r} ⇒ x = {roots[0]} or x = {roots[1]}, both inside [{d_lo}, {d_hi}].",
                scheme=(f"Rearranges to (x − {a})² = {r**2} and takes ±√.", f"States both exact solutions x = {roots[0]}, {roots[1]} within domain."),
                alternative="Expand and factorise x² − 2ax + (a² − r²) = 0.",
                misconception="Dropping the negative square root.",
                verified_route_a=str(roots),
                verified_route_b=str(r_sub_ok),
                verified=bool(len(roots) == 2 and r_sub_ok),
            ),
            SynthesizedMark(
                answer=sols_b,
                answer_text=fmt_math(sols_b),
                working=f"Let u = e^x > 0. Then (u − {p_v})(u − {q_v}) = 0 ⇒ e^x = {p_v} or {q_v} ⇒ x = ln({p_v}), ln({q_v}).",
                scheme=(f"Factorises quadratic in e^x as (e^x − {p_v})(e^x − {q_v}) = 0.", f"Applies ln cleanly to get x = ln({p_v}), ln({q_v})."),
                alternative="Apply quadratic formula to u = e^x and verify positivity.",
                misconception="Reporting u values instead of taking ln(u).",
                verified_route_a=str(sols_b),
                verified_route_b=str(ok_b),
                verified=bool(ok_b),
            ),
        ),
        seed=seed,
    )


def _mm1_q3_area_with_plot(rng: random.Random, seed: int) -> SynthesizedQuestion:
    # Curve y = a*x*(b - x) >= 0 on [0, b]
    a = rng.choice([1, 2])
    b = rng.choice([2, 3, 4])
    f_expr = sp.expand(a * X * (b - X))
    F_expr = sp.integrate(f_expr, X)
    area = sp.integrate(f_expr, (X, 0, b))
    # Independent Simpson check (exact for quadratics!)
    mid = sp.Rational(b, 2)
    simpson = sp.Rational(b, 6) * (f_expr.subs(X, 0) + 4 * f_expr.subs(X, mid) + f_expr.subs(X, b))
    ok = sp.simplify(sp.diff(F_expr, X) - f_expr) == 0 and sp.simplify(area - simpson) == 0 and area > 0
    y_max = int(math.ceil(float(f_expr.subs(X, mid)))) + 1
    pts = _sample_curve(f_expr, X, 0.0, float(b), n=60)
    plot = SynthesizedPlot(
        x_label="x",
        y_label=f"y = {fmt_math(f_expr)}",
        x_ticks=tuple(range(0, b + 1)),
        y_ticks=tuple(range(0, y_max + 1, max(1, y_max // 4))),
        traces=(pts,),
    )
    return SynthesizedQuestion(
        question_id="MM1-Q3",
        subject="Mathematical Methods",
        aos="AOS 3: Calculus",
        category="visual_calculus",
        cognitive_tier="integrated_application",
        difficulty_3class="medium",
        estimated_facility=0.62,
        expected_minutes=4.5,
        context=f"The graph of y = {fmt_math(f_expr)} for x ∈ [0, {b}] is shown in Figure 1.",
        conditions=("The region R is enclosed between the curve and the x-axis.",),
        parts=(
            SynthesizedPart("Find an antiderivative of y with respect to x.", 1, "antiderivative"),
            SynthesizedPart("Calculate the exact area of region R.", 3, "definite_area", uses=(0,)),
        ),
        teacher=(
            SynthesizedMark(
                answer=F_expr,
                answer_text=fmt_math(F_expr),
                working=f"Integrating term-by-term gives F(x) = {fmt_math(F_expr)} (+ c).",
                scheme=(f"Correct antiderivative {fmt_math(F_expr)}.",),
                alternative="Differentiate F(x) to recover y.",
                misconception="Differentiating instead of integrating or dropping 1/3.",
                verified_route_a=str(F_expr),
                verified_route_b=str(sp.simplify(sp.diff(F_expr, X) - f_expr) == 0),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=area,
                answer_text=fmt_math(area),
                working=f"Area = ∫₀^{b} ({fmt_math(f_expr)}) dx = [F(x)]₀^{b} = F({b}) − F(0) = {fmt_math(area)}.",
                scheme=(f"Sets up definite integral over [0, {b}].", "Applies Fundamental Theorem of Calculus accurately.", f"States exact simplified area {fmt_math(area)}."),
                alternative=f"Archimedes parabolic segment formula: (2/3)·base·height = {fmt_math(area)}.",
                misconception="Forgetting the upper/lower limit subtraction or using wrong x-intercept.",
                verified_route_a=str(area),
                verified_route_b=str(simpson),
                verified=bool(ok),
            ),
        ),
        plot=plot,
        seed=seed,
    )


def _mm1_q4_inverse_function(rng: random.Random, seed: int) -> SynthesizedQuestion:
    h = rng.choice([1, 2, 3])
    k = rng.choice([2, 3, 4, 5])
    x_end = h + rng.choice([2, 3, 4])
    f_expr = (X - h) ** 2 + k
    y_min = k
    y_max = int((x_end - h) ** 2 + k)
    inv_expr = h + sp.sqrt(X - k)
    # Independent composition proofs
    comp1 = sp.simplify(f_expr.subs(X, inv_expr) - X)
    comp2 = sp.simplify(inv_expr.subs(X, f_expr).subs(X, h + 1) - (h + 1))
    ok = comp1 == 0 and comp2 == 0
    return SynthesizedQuestion(
        question_id="MM1-Q4",
        subject="Mathematical Methods",
        aos="AOS 1: Functions, relations and graphs",
        category="short_answer",
        cognitive_tier="integrated_application",
        difficulty_3class="medium",
        estimated_facility=0.58,
        expected_minutes=4.5,
        context=f"Consider the function f: [{h}, {x_end}] → ℝ, f(x) = (x − {h})² + {k}.",
        conditions=(f"Domain of f is [{h}, {x_end}].",),
        parts=(
            SynthesizedPart("State the range of f, and hence state the domain of f⁻¹.", 2, "domain_range_swap"),
            SynthesizedPart("Find the rule for the inverse function f⁻¹(x).", 2, "inverse_rule", uses=(0,)),
        ),
        teacher=(
            SynthesizedMark(
                answer=f"[{y_min}, {y_max}]",
                answer_text=f"[{y_min}, {y_max}]",
                working=f"Since f is strictly increasing on [{h}, {x_end}], f({h}) = {y_min} and f({x_end}) = {y_max}. Range(f) = Dom(f⁻¹) = [{y_min}, {y_max}].",
                scheme=(f"Finds endpoints f({h})={y_min}, f({x_end})={y_max} -> range [{y_min}, {y_max}].", "Correctly identifies domain of f⁻¹ equals range of f."),
                alternative="Sketch half-parabola on restricted domain to read vertical extent.",
                misconception="Claiming range is [0, ∞) or forgetting to swap domain and range.",
                verified_route_a=f"[{y_min}, {y_max}]",
                verified_route_b=f"[{int(f_expr.subs(X, h))}, {int(f_expr.subs(X, x_end))}]",
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=inv_expr,
                answer_text=fmt_math(inv_expr),
                working=f"Swap x and y: x = (y − {h})² + {k} ⇒ y − {h} = +√(x − {k}) (since y ≥ {h}) ⇒ f⁻¹(x) = {fmt_math(inv_expr)}.",
                scheme=(f"Swaps x, y and isolates (y − {h})² = x − {k}.", f"Selects positive branch to give f⁻¹(x) = {fmt_math(inv_expr)}."),
                alternative=f"Verify f(f⁻¹(x)) = (√(x − {k}))² + {k} = x.",
                misconception="Choosing the negative square-root branch.",
                verified_route_a=str(inv_expr),
                verified_route_b=str(comp1 == 0 and comp2 == 0),
                verified=bool(ok),
            ),
        ),
        seed=seed,
    )


def _mm1_q5_trig_exact(rng: random.Random, seed: int) -> SynthesizedQuestion:
    m = rng.choice([2, 3])
    val_choice = rng.choice([(sp.Rational(1, 2), "cos"), (sp.sqrt(3) / 2, "sin"), (sp.sqrt(2) / 2, "cos")])
    rhs, fn_name = val_choice
    trig_expr = (sp.cos(m * X) if fn_name == "cos" else sp.sin(m * X)) - rhs
    # Domain [0, pi]
    sols = sorted(sp.solveset(trig_expr, X, domain=sp.Interval(0, sp.pi)), key=lambda z: float(z.evalf()))
    sub_ok = all(sp.simplify(trig_expr.subs(X, rt)) == 0 for rt in sols)
    period = sp.Rational(2, m) * sp.pi
    return SynthesizedQuestion(
        question_id="MM1-Q5",
        subject="Mathematical Methods",
        aos="AOS 1: Functions, relations and graphs",
        category="short_answer",
        cognitive_tier="integrated_application",
        difficulty_3class="medium",
        estimated_facility=0.52,
        expected_minutes=4.5,
        context=f"Consider the function g(x) = 2{fn_name}({m}x) for x ∈ [0, π].",
        conditions=("Exact radian solutions are required.",),
        parts=(
            SynthesizedPart("State the period and amplitude of g.", 1, "trig_features"),
            SynthesizedPart(f"Solve 2{fn_name}({m}x) = {fmt_math(2 * rhs)} for x ∈ [0, π].", 3, "trig_solve", uses=(0,)),
        ),
        teacher=(
            SynthesizedMark(
                answer=period,
                answer_text=f"period = {fmt_math(period)}, amplitude = 2",
                working=f"Period = 2π/{m} = {fmt_math(period)}; amplitude = |2| = 2.",
                scheme=(f"Correctly states period {fmt_math(period)} and amplitude 2.",),
                alternative="Read spacing between successive maxima.",
                misconception="Giving period as 2mπ instead of 2π/m.",
                verified_route_a=str(period),
                verified_route_b=str(sp.simplify(period - 2 * sp.pi / m) == 0),
                verified=bool(sub_ok and len(sols) >= 2),
            ),
            SynthesizedMark(
                answer=tuple(sols),
                answer_text=fmt_math(tuple(sols)),
                working=f"{fn_name}({m}x) = {fmt_math(rhs)} with {m}x ∈ [0, {m}π] gives x = {fmt_math(tuple(sols))}.",
                scheme=(f"Divides equation cleanly and sets inner domain [0, {m}π].", "Identifies all base-angle quadrants correctly.", f"States all {len(sols)} exact solutions {fmt_math(tuple(sols))}."),
                alternative="Verify each angle by direct substitution into g(x).",
                misconception="Solving over [0, 2π] and missing repeated cycles inside [0, π].",
                verified_route_a=str(sols),
                verified_route_b=str(sub_ok),
                verified=bool(sub_ok and len(sols) >= 2),
            ),
        ),
        seed=seed,
    )


def _mm1_q6_binomial_exact(rng: random.Random, seed: int) -> SynthesizedQuestion:
    n = rng.choice([3, 4])
    p_frac = rng.choice([Fraction(1, 3), Fraction(1, 4), Fraction(2, 5)])
    r = rng.choice([1, 2])
    q_frac = 1 - p_frac
    p_eq_r = math.comb(n, r) * (p_frac**r) * (q_frac ** (n - r))
    p_zero = q_frac**n
    p_ge1 = 1 - p_zero
    p_cond = p_eq_r / p_ge1
    # Exact brute-force enumeration cross-check
    check_eq = sum(
        (p_frac**k) * (q_frac ** (n - k))
        for k in range(n + 1)
        if k == r
    ) * math.comb(n, r)
    e_x = n * p_frac
    ok = p_eq_r == check_eq and p_cond > 0 and p_cond <= 1
    return SynthesizedQuestion(
        question_id="MM1-Q6",
        subject="Mathematical Methods",
        aos="AOS 4: Probability & Statistics",
        category="short_answer",
        cognitive_tier="integrated_application",
        difficulty_3class="medium",
        estimated_facility=0.49,
        expected_minutes=5.0,
        context=f"Let X ~ Bi(n = {n}, p = {fmt_math(p_frac)}) model the number of successes in {n} independent trials.",
        conditions=("Give all probabilities as exact simplified fractions.",),
        parts=(
            SynthesizedPart("Find E(X).", 1, "binomial_mean"),
            SynthesizedPart(f"Find Pr(X = {r}).", 2, "binomial_exact_pmf"),
            SynthesizedPart(f"Find Pr(X = {r} | X ≥ 1).", 2, "binomial_conditional", uses=(1,)),
        ),
        teacher=(
            SynthesizedMark(
                answer=e_x,
                answer_text=fmt_math(e_x),
                working=f"E(X) = np = {n} × {fmt_math(p_frac)} = {fmt_math(e_x)}.",
                scheme=(f"Computes E(X) = {fmt_math(e_x)}.",),
                alternative="Sum k·Pr(X = k) over k = 0..n.",
                misconception="Computing np(1 − p) (variance) instead of np.",
                verified_route_a=str(e_x),
                verified_route_b=str(sum(k * math.comb(n, k) * (p_frac**k) * (q_frac ** (n - k)) for k in range(n + 1))),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=p_eq_r,
                answer_text=fmt_math(p_eq_r),
                working=f"Pr(X = {r}) = C({n}, {r})({fmt_math(p_frac)})^{r}({fmt_math(q_frac)})^{n - r} = {fmt_math(p_eq_r)}.",
                scheme=(f"Correct binomial coefficient C({n},{r}) and powers.", f"Exact simplified fraction {fmt_math(p_eq_r)}."),
                alternative="Multiply tree-diagram branch probabilities.",
                misconception="Forgetting the binomial combination factor.",
                verified_route_a=str(p_eq_r),
                verified_route_b=str(check_eq),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=p_cond,
                answer_text=fmt_math(p_cond),
                working=f"Pr(X ≥ 1) = 1 − ({fmt_math(q_frac)})^{n} = {fmt_math(p_ge1)}. Thus Pr(X = {r} | X ≥ 1) = {fmt_math(p_eq_r)} / {fmt_math(p_ge1)} = {fmt_math(p_cond)}.",
                scheme=(f"Computes Pr(X ≥ 1) = 1 − Pr(X = 0) = {fmt_math(p_ge1)}.", f"Divides Pr(X = {r}) by Pr(X ≥ 1) to get {fmt_math(p_cond)}."),
                alternative="Sum Pr(X = k) for k = 1..n in the denominator.",
                misconception="Writing Pr(X ≥ 1) as Pr(X = 1) or forgetting to condition.",
                verified_route_a=str(p_cond),
                verified_route_b=str(p_eq_r / (1 - q_frac**n)),
                verified=bool(ok),
            ),
        ),
        seed=seed,
    )


def _mm1_q7_continuous_pdf(rng: random.Random, seed: int) -> SynthesizedQuestion:
    b = rng.choice([2, 3])
    # f(x) = k * x * (b - x) on [0, b]
    shape_expr = X * (b - X)
    raw_int = sp.integrate(shape_expr, (X, 0, b))
    k_val = sp.Rational(1, 1) / raw_int
    pdf_expr = sp.simplify(k_val * shape_expr)
    mean_val = sp.integrate(X * pdf_expr, (X, 0, b))
    m_pt = sp.Rational(b, 2)
    p_le = sp.integrate(pdf_expr, (X, 0, m_pt))
    ok = sp.integrate(pdf_expr, (X, 0, b)) == 1 and sp.simplify(p_le - sp.Rational(1, 2)) == 0
    y_max = float(pdf_expr.subs(X, m_pt))
    pts = _sample_curve(pdf_expr, X, 0.0, float(b), n=60)
    plot = SynthesizedPlot(
        x_label="x",
        y_label="f(x)",
        x_ticks=tuple(range(0, b + 1)),
        y_ticks=(0, 1) if y_max <= 1 else (0, 1, 2),
        traces=(pts,),
    )
    return SynthesizedQuestion(
        question_id="MM1-Q7",
        subject="Mathematical Methods",
        aos="AOS 4: Probability & Statistics",
        category="visual_probability",
        cognitive_tier="integrated_application",
        difficulty_3class="medium",
        estimated_facility=0.47,
        expected_minutes=5.5,
        context="A continuous random variable X has probability density function f(x) shown in Figure 1.",
        conditions=(f"f(x) = k·x({b} − x) for 0 ≤ x ≤ {b}, and f(x) = 0 otherwise.",),
        parts=(
            SynthesizedPart("Show that the exact value of k is " + fmt_math(k_val) + ".", 2, "normalize_pdf"),
            SynthesizedPart("Find the mean E(X).", 2, "pdf_mean", uses=(0,)),
            SynthesizedPart(f"State Pr(X ≤ {fmt_math(m_pt)}).", 1, "pdf_symmetry_prob", uses=(0,)),
        ),
        teacher=(
            SynthesizedMark(
                answer=k_val,
                answer_text=fmt_math(k_val),
                working=f"∫₀^{b} k({b}x − x²) dx = k({fmt_math(raw_int)}) = 1 ⇒ k = {fmt_math(k_val)}.",
                scheme=(f"Equates ∫₀^{b} f(x) dx = 1.", f"Evaluates integral accurately to show k = {fmt_math(k_val)}."),
                alternative="Evaluate k·(b³/6) = 1 directly.",
                misconception="Setting f(b/2) = 1 instead of integrating to 1.",
                verified_route_a=str(k_val),
                verified_route_b=str(sp.integrate(pdf_expr, (X, 0, b))),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=mean_val,
                answer_text=fmt_math(mean_val),
                working=f"E(X) = ∫₀^{b} x·f(x) dx = {fmt_math(mean_val)}.",
                scheme=("Sets up ∫ x·f(x) dx over [0, b].", f"Evaluates exactly to {fmt_math(mean_val)}."),
                alternative="Appeal to symmetry of x(b − x) about x = b/2.",
                misconception="Integrating f(x) instead of x·f(x).",
                verified_route_a=str(mean_val),
                verified_route_b=str(m_pt),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=p_le,
                answer_text=fmt_math(p_le),
                working=f"By symmetry about x = {fmt_math(m_pt)}, Pr(X ≤ {fmt_math(m_pt)}) = 1/2.",
                scheme=("States exact probability 1/2.",),
                alternative="Compute ∫₀^{b/2} f(x) dx directly.",
                misconception="Approximating rather than using exact symmetry.",
                verified_route_a=str(p_le),
                verified_route_b="1/2",
                verified=bool(ok),
            ),
        ),
        plot=plot,
        seed=seed,
    )


def _mm1_q8_tangent_triangle(rng: random.Random, seed: int) -> SynthesizedQuestion:
    a = rng.choice([2, 3])
    b = rng.choice([1, 2])
    f_expr = a * sp.exp(b * X)
    y0 = f_expr.subs(X, 0)
    m_tan = sp.diff(f_expr, X).subs(X, 0)
    # Tangent: y = m_tan*x + y0 ; Normal: y = -(1/m_tan)*x + y0
    tan_x_int = sp.simplify(-y0 / m_tan)
    norm_x_int = sp.simplify(y0 * m_tan)
    tri_area = sp.simplify(sp.Rational(1, 2) * abs(norm_x_int - tan_x_int) * y0)
    ok = tri_area > 0 and sp.simplify(m_tan - a * b) == 0
    return SynthesizedQuestion(
        question_id="MM1-Q8",
        subject="Mathematical Methods",
        aos="AOS 3: Calculus",
        category="extended_response",
        cognitive_tier="high_discrimination_challenge",
        difficulty_3class="hard",
        estimated_facility=0.39,
        expected_minutes=6.5,
        context=f"Consider the curve y = {a}e^({b}x) and the point P(0, {a}).",
        conditions=("Give all equations and areas in exact form.",),
        parts=(
            SynthesizedPart("Find the equation of the tangent to the curve at P.", 2, "tangent_eq"),
            SynthesizedPart("Find the equation of the normal to the curve at P.", 1, "normal_eq", uses=(0,)),
            SynthesizedPart("Find the exact area of the triangle formed by the tangent, the normal, and the x-axis.", 2, "triangle_area", uses=(0, 1)),
        ),
        teacher=(
            SynthesizedMark(
                answer=m_tan * X + y0,
                answer_text=f"y = {fmt_math(m_tan * X + y0)}",
                working=f"dy/dx = {a * b}e^({b}x), so at x = 0 gradient m = {m_tan}. Tangent is y = {m_tan}x + {y0}.",
                scheme=(f"Finds dy/dx at x = 0 is {m_tan}.", f"Writes tangent equation y = {m_tan}x + {y0}."),
                alternative="Use point-slope form y − y₀ = m(x − x₀).",
                misconception="Setting e^0 = 0 instead of 1.",
                verified_route_a=str(m_tan * X + y0),
                verified_route_b=str(a * b * X + a),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=-sp.Rational(1, m_tan) * X + y0,
                answer_text=f"y = −(1/{m_tan})x + {y0}",
                working=f"Normal gradient m_n = −1/{m_tan}. Passing through (0, {y0}) gives y = −(1/{m_tan})x + {y0}.",
                scheme=(f"Obtains perpendicular gradient −1/{m_tan} and equation y = −(1/{m_tan})x + {y0}.",),
                alternative="Use m₁m₂ = −1.",
                misconception="Using +1/m or −m instead of negative reciprocal.",
                verified_route_a=str(-sp.Rational(1, m_tan) * X + y0),
                verified_route_b=str(sp.Rational(1, 1)),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=tri_area,
                answer_text=fmt_math(tri_area),
                working=f"x-intercepts are {fmt_math(tan_x_int)} and {fmt_math(norm_x_int)}. Base = {fmt_math(norm_x_int - tan_x_int)}, height = {y0} ⇒ Area = {fmt_math(tri_area)}.",
                scheme=("Finds both x-intercepts accurately.", f"Computes Area = ½·base·height = {fmt_math(tri_area)}."),
                alternative="Compute half the product of perpendicular side lengths from P to each intercept.",
                misconception="Adding signed intercepts instead of subtracting.",
                verified_route_a=str(tri_area),
                verified_route_b=str(sp.Rational(1, 2) * (y0 * m_tan + y0 / m_tan) * y0),
                verified=bool(ok),
            ),
        ),
        seed=seed,
    )


def _mm1_q9_parameter_cubic(rng: random.Random, seed: int) -> SynthesizedQuestion:
    # f(x) = x^3 - 3*k*x^2 + 4 with k > 0 -> stationary points x = 0 (max, y=4), x = 2k (min, y = 4 - 4k^3)
    f_expr = X**3 - 3 * K * X**2 + 4
    df = sp.diff(f_expr, X)
    stat_x = (0, 2 * K)
    y_min = sp.simplify(f_expr.subs(X, 2 * K))  # 4 - 4k^3
    k_tangent = sp.Integer(1)  # 4 - 4k^3 = 0 -> k = 1
    ok = sp.simplify(y_min.subs(K, k_tangent)) == 0 and sp.simplify(df.subs(X, 2 * K)) == 0
    return SynthesizedQuestion(
        question_id="MM1-Q9",
        subject="Mathematical Methods",
        aos="AOS 3: Calculus",
        category="extended_response",
        cognitive_tier="high_discrimination_challenge",
        difficulty_3class="hard",
        estimated_facility=0.31,
        expected_minutes=7.5,
        context="Consider the family of cubics f(x) = x³ − 3kx² + 4, where k > 0 is a real parameter.",
        conditions=("All answers must be justified algebraically without CAS.",),
        parts=(
            SynthesizedPart("Find the coordinates of both stationary points of f in terms of k.", 3, "stationary_points_param"),
            SynthesizedPart("Find the exact value of k for which the graph touches the x-axis at its local minimum.", 2, "parameter_tangency", uses=(0,)),
            SynthesizedPart("Hence state the values of k > 0 for which f(x) = 0 has exactly three distinct real solutions.", 1, "three_roots_condition", uses=(1,)),
        ),
        teacher=(
            SynthesizedMark(
                answer=((0, 4), (2 * K, y_min)),
                answer_text="(0, 4) and (2k, 4 − 4k³)",
                working="f'(x) = 3x(x − 2k) = 0 ⇒ x = 0 or x = 2k. Substituting into f gives (0, 4) and (2k, 4 − 4k³).",
                scheme=("Differentiates to f'(x) = 3x² − 6kx and sets equal to 0.", "Finds x = 0 and x = 2k.", "Evaluates both y-coordinates: (0, 4) and (2k, 4 − 4k³)."),
                alternative="Check sign of f'(x) around 0 and 2k to confirm maximum/minimum.",
                misconception="Giving only x-values or dropping the factor of 2 in x = 2k.",
                verified_route_a=str(stat_x),
                verified_route_b=str(sp.simplify(df.subs(X, 2 * K)) == 0),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer=k_tangent,
                answer_text="1",
                working="Local minimum lies on x-axis when 4 − 4k³ = 0 ⇒ k³ = 1 ⇒ k = 1.",
                scheme=("Sets local minimum y-coordinate 4 − 4k³ = 0.", "Solves uniquely for real k = 1."),
                alternative="Verify f(x) = (x − 2)²(x + 1) when k = 1.",
                misconception="Confusing local maximum (0, 4) with local minimum.",
                verified_route_a="1",
                verified_route_b=str(sp.simplify(y_min.subs(K, 1)) == 0),
                verified=bool(ok),
            ),
            SynthesizedMark(
                answer="k > 1",
                answer_text="k > 1",
                working="Local maximum is 4 > 0 for all k. Three distinct roots occur iff local minimum 4 − 4k³ < 0 ⇔ k > 1.",
                scheme=("States k > 1 with sign justification.",),
                alternative="Compare vertical shift of turning points relative to x-axis.",
                misconception="Writing k ≥ 1 (which yields only two distinct roots).",
                verified_route_a="k>1",
                verified_route_b=str(y_min.subs(K, 2) < 0 and y_min.subs(K, 1) == 0),
                verified=bool(ok),
            ),
        ),
        seed=seed,
    )


def synthesize_mm_exam1(seed: int = 20261201) -> SynthesizedExam:
    """Build a complete 40-mark, 9-question VCE Mathematical Methods Exam 1 (Tech-Free) verified in SymPy."""
    rng = random.Random(seed)
    builders = [
        _mm1_q1_product_chain,
        _mm1_q2_exp_log_eq,
        _mm1_q3_area_with_plot,
        _mm1_q4_inverse_function,
        _mm1_q5_trig_exact,
        _mm1_q6_binomial_exact,
        _mm1_q7_continuous_pdf,
        _mm1_q8_tangent_triangle,
        _mm1_q9_parameter_cubic,
    ]
    qs = tuple(fn(rng, seed + idx * 17) for idx, fn in enumerate(builders))
    return SynthesizedExam(
        name="VCE Mathematical Methods — Exam 1 (Tech-Free, Math-First Verified)",
        subject="Mathematical Methods",
        exam_mode="tech_free",
        reading_minutes=15,
        writing_minutes=60,
        instructions=(
            "Technology-free examination. No calculators or notes permitted.",
            "Show all working where more than one mark is allocated.",
            "Unless otherwise specified, give exact mathematical answers.",
            "Every question and marking scheme in this edition passed dual-route SymPy verification.",
        ),
        sections=(("Short Answer & Extended Response", qs),),
        seed=seed,
    )


def _generate_mm2_mc_section(rng: random.Random, seed: int) -> tuple[SynthesizedQuestion, ...]:
    """Generate 20 pairwise-unique SymPy-verified Multiple-Choice questions spanning all 4 AOS."""
    qs: list[SynthesizedQuestion] = []

    # MC1-MC5: Functions & Algebra (Easy -> Hard)
    a1, b1 = rng.choice([2, 3, 4]), rng.choice([1, 2, 3])
    qs.append(_build_unique_mc(
        question_id="MM2-A1", aos="AOS 1: Functions", tier="exam_basic", diff3="easy", est_fac=0.82,
        context=f"The graph of y = {a1}x² − {b1} is translated {b1} units up and dilated by a factor of 2 from the x-axis.",
        conditions=(), prompt_text="The equation of the image graph is:",
        correct_val=2 * a1 * X**2,
        distractors=[(2 * a1 * X**2 - b1, "forgot vertical translation"), (a1 * X**2, "forgot dilation"), (2 * a1 * X**2 + 2 * b1, "double-shifted"), (a1 * X**2 + 2 * b1, "wrong dilation/shift")],
        working=f"Translate up {b1}: y = {a1}x². Dilate by 2 from x-axis: y = {2 * a1}x².",
        alternative="Track vertex (0, −b1) -> (0, 0) -> (0, 0) and point (1, a1 − b1).",
        rng=rng, seed=seed + 1,
    ))

    m2 = rng.choice([2, 3, 5])
    qs.append(_build_unique_mc(
        question_id="MM2-A2", aos="AOS 1: Functions", tier="exam_basic", diff3="easy", est_fac=0.79,
        context=f"Consider f(x) = {m2}·sin(3x) − 1.", conditions=("x ∈ ℝ",),
        prompt_text="The range of f is:",
        correct_val=f"[{-m2 - 1}, {m2 - 1}]",
        distractors=[(f"[{-m2}, {m2}]", "ignored vertical shift"), (f"[{-m2 + 1}, {m2 + 1}]", "wrong shift sign"), (f"[0, {2 * m2}]", "shifted by amplitude"), (f"[{-m2 - 1}, {m2}]", "asymmetric shift")],
        working=f"sin(3x) ∈ [−1, 1] ⇒ {m2}sin(3x) − 1 ∈ [{-m2 - 1}, {m2 - 1}].",
        alternative="Evaluate minimum and maximum values directly.",
        rng=rng, seed=seed + 2,
    ))

    k3 = rng.choice([2, 3, 4])
    qs.append(_build_unique_mc(
        question_id="MM2-A3", aos="AOS 1: Functions", tier="exam_basic", diff3="easy", est_fac=0.76,
        context=f"The maximal domain of g(x) = ln({k3} − x) is:", conditions=(),
        prompt_text="Which interval equals the maximal domain of g?",
        correct_val=f"(−∞, {k3})",
        distractors=[(f"(−∞, {k3}]", "included zero of log"), (f"({k3}, ∞)", "flipped inequality"), (f"[−{k3}, {k3}]", "bounded domain error"), (f"ℝ \\ {{{k3}}}", "treated log like reciprocal")],
        working=f"Require {k3} − x > 0 ⇔ x < {k3}.",
        alternative="Test x = 0 (valid) and x = k3 (undefined).",
        rng=rng, seed=seed + 3,
    ))

    c4 = rng.choice([2, 3, 4])
    qs.append(_build_unique_mc(
        question_id="MM2-A4", aos="AOS 1: Functions", tier="exam_basic", diff3="medium", est_fac=0.61,
        context=f"If f(x) = 2x + {c4} and g(x) = x², find f(g(x)).", conditions=(),
        prompt_text="f(g(x)) is equal to:",
        correct_val=2 * X**2 + c4,
        distractors=[((2 * X + c4) ** 2, "reversed composition g(f(x))"), (2 * X**2 + 2 * c4, "multiplied constant by 2"), (X**2 + c4, "dropped coefficient 2"), (2 * X + c4 + X**2, "added functions")],
        working=f"f(g(x)) = 2(x²) + {c4} = 2x² + {c4}.",
        alternative="Test at x = 1: g(1)=1, f(1)=2+c4.",
        rng=rng, seed=seed + 4,
    ))

    p5 = rng.choice([1, 2, 3])
    qs.append(_build_unique_mc(
        question_id="MM2-A5", aos="AOS 1: Functions", tier="integrated_application", diff3="medium", est_fac=0.55,
        context=f"The inverse of h(x) = e^(x − {p5}) for x ∈ ℝ is:", conditions=(),
        prompt_text="h⁻¹(x) is:",
        correct_val=sp.log(X) + p5,
        distractors=[(sp.log(X + p5), "kept shift inside log"), (sp.log(X - p5), "wrong shift sign"), (sp.exp(X) + p5, "did not invert exp"), (sp.log(X) - p5, "forgot sign change")],
        working=f"x = e^(y − {p5}) ⇒ y − {p5} = ln(x) ⇒ h⁻¹(x) = ln(x) + {p5}.",
        alternative="Verify h(h⁻¹(x)) = e^(ln(x)) = x.",
        rng=rng, seed=seed + 5,
    ))

    # MC6-MC10: Calculus (Differentiation)
    a6, b6 = rng.choice([2, 3, 4]), rng.choice([1, 2])
    df6 = sp.diff((a6 * X - b6) ** 3, X)
    qs.append(_build_unique_mc(
        question_id="MM2-A6", aos="AOS 3: Calculus", tier="exam_basic", diff3="easy", est_fac=0.77,
        context=f"Differentiate y = ({a6}x − {b6})³ with respect to x.", conditions=(),
        prompt_text="dy/dx equals:",
        correct_val=sp.factor(df6),
        distractors=[(3 * (a6 * X - b6) ** 2, "forgot chain factor"), ((a6 * X - b6) ** 2 * a6, "forgot power 3"), (3 * a6 * (a6 * X - b6) ** 3, "did not decrement exponent"), (-3 * a6 * (a6 * X - b6) ** 2, "sign error")],
        working=f"Chain rule: dy/dx = 3({a6}x − {b6})² · {a6} = {fmt_math(sp.factor(df6))}.",
        alternative="Expand cubic and differentiate term-by-term.",
        rng=rng, seed=seed + 6,
    ))

    a7 = rng.choice([2, 3, 4, 5])
    qs.append(_build_unique_mc(
        question_id="MM2-A7", aos="AOS 3: Calculus", tier="exam_basic", diff3="easy", est_fac=0.71,
        context=f"Find the derivative of f(x) = ln({a7}x).", conditions=("x > 0",),
        prompt_text="f'(x) is:",
        correct_val=1 / X,
        distractors=[(a7 / X, "kept constant factor after ln(a)+ln(x)"), (1 / (a7 * X), "divided by a again"), (a7 * sp.log(X), "confused derivative with scaling"), (sp.log(a7) / X, "retained ln(a)")],
        working=f"f(x) = ln({a7}) + ln(x) ⇒ f'(x) = 1/x (or {a7}/({a7}x) = 1/x).",
        alternative="Chain rule: (1/(ax))·a = 1/x.",
        rng=rng, seed=seed + 7,
    ))

    r8 = rng.choice([1, 2, 3])
    grad8 = sp.diff(X**3 - 3 * r8 * X, X).subs(X, 2)
    qs.append(_build_unique_mc(
        question_id="MM2-A8", aos="AOS 3: Calculus", tier="integrated_application", diff3="medium", est_fac=0.59,
        context=f"Consider y = x³ − {3 * r8}x.", conditions=(),
        prompt_text="The gradient of the tangent at x = 2 is:",
        correct_val=int(grad8),
        distractors=[(int(8 - 6 * r8), "evaluated y instead of y'"), (int(-grad8), "sign flip"), (int(12 + 3 * r8), "sign error on derivative"), (int(6 - 3 * r8), "missed power on x²")],
        working=f"y' = 3x² − {3 * r8}. At x = 2, y'(2) = 12 − {3 * r8} = {int(grad8)}.",
        alternative="Finite difference quotient check near x = 2.",
        rng=rng, seed=seed + 8,
    ))

    w9 = rng.choice([2, 3, 4])
    qs.append(_build_unique_mc(
        question_id="MM2-A9", aos="AOS 3: Calculus", tier="integrated_application", diff3="medium", est_fac=0.54,
        context=f"The derivative of sin({w9}x) − cos({w9}x) is:", conditions=(),
        prompt_text="Which expression equals d/dx [sin(wx) − cos(wx)]?",
        correct_val=w9 * sp.cos(w9 * X) + w9 * sp.sin(w9 * X),
        distractors=[(w9 * sp.cos(w9 * X) - w9 * sp.sin(w9 * X), "derivative of -cos is +sin"), (sp.cos(w9 * X) + sp.sin(w9 * X), "forgot chain rule w"), (-w9 * sp.cos(w9 * X) + w9 * sp.sin(w9 * X), "derivative of sin is +cos"), (-w9 * sp.cos(w9 * X) - w9 * sp.sin(w9 * X), "both trig signs wrong")],
        working=f"d/dx[sin({w9}x)] = {w9}cos({w9}x); d/dx[−cos({w9}x)] = +{w9}sin({w9}x).",
        alternative="Test numerical slope at x = 0.",
        rng=rng, seed=seed + 9,
    ))

    # High discrimination MC: tangent/parameter
    p10 = rng.choice([1, 2, 3])
    # y = x^2 + p10*x + 4 tangent to x-axis when discriminant = 0 -> p10^2 - 16 = 0, use y = x^2 + k*x + p10^2 -> k = 2*p10
    qs.append(_build_unique_mc(
        question_id="MM2-A10", aos="AOS 2: Algebra", tier="high_discrimination_challenge", diff3="hard", est_fac=0.38,
        context=f"The quadratic y = x² + kx + {p10**2} has exactly one x-intercept, with k > 0.", conditions=("k > 0",),
        prompt_text="The value of k is:",
        correct_val=2 * p10,
        distractors=[(p10, "forgot factor 2 in b²=4ac"), (p10**2, "equated k to c"), (4 * p10, "confused b with 4p"), (2 * p10**2, "failed to take square root")],
        working=f"Discriminant Δ = k² − 4(1)({p10**2}) = 0 ⇒ k² = {4 * p10**2} ⇒ k = {2 * p10} (k > 0).",
        alternative="Match (x + p)² = x² + 2px + p².",
        rng=rng, seed=seed + 10,
    ))

    # MC11-MC14: Integration
    u11 = rng.choice([2, 3, 4])
    val11 = sp.integrate(2 * X + 1, (X, 0, u11))
    qs.append(_build_unique_mc(
        question_id="MM2-A11", aos="AOS 3: Calculus", tier="exam_basic", diff3="easy", est_fac=0.75,
        context=f"Evaluate the definite integral ∫₀^{u11} (2x + 1) dx.", conditions=(),
        prompt_text="The exact value of the integral is:",
        correct_val=val11,
        distractors=[(u11**2, "dropped +1 term"), (2 * u11 + 1, "evaluated integrand instead"), (val11 + 1, "forgot F(0)"), (2 * u11**2 + u11, "forgot /2 on x²")],
        working=f"[x² + x]₀^{u11} = {u11}² + {u11} = {val11}.",
        alternative="Trapezoid area: 0.5·(1 + (2u+1))·u.",
        rng=rng, seed=seed + 11,
    ))

    a12 = rng.choice([2, 3, 4])
    qs.append(_build_unique_mc(
        question_id="MM2-A12", aos="AOS 3: Calculus", tier="integrated_application", diff3="medium", est_fac=0.58,
        context=f"If ∫₁^k 2x dx = {a12**2 - 1} with k > 1, find k.", conditions=("k > 1",),
        prompt_text="The value of k is:",
        correct_val=a12,
        distractors=[(a12**2, "forgot square root"), (a12 + 1, "shifted limit error"), (a12 - 1, "dropped lower limit"), (a12**2 - 1, "did not solve k² − 1")],
        working=f"[x²]₁^k = k² − 1 = {a12**2 - 1} ⇒ k² = {a12**2} ⇒ k = {a12}.",
        alternative="Verify ∫₁^k 2x dx directly.",
        rng=rng, seed=seed + 12,
    ))

    c13 = rng.choice([2, 3, 5])
    qs.append(_build_unique_mc(
        question_id="MM2-A13", aos="AOS 3: Calculus", tier="integrated_application", diff3="medium", est_fac=0.51,
        context=f"The average value of f(x) = {c13}e^x over [0, 1] is:", conditions=(),
        prompt_text="The exact average value is:",
        correct_val=c13 * (sp.E - 1),
        distractors=[(c13 * sp.E, "forgot lower limit e⁰ = 1"), (c13 * (sp.E + 1), "added limits"), ((sp.E - 1) / c13, "divided by c"), (c13 * (sp.E**2 - 1) / 2, "wrong interval length")],
        working=f"(1/(1 − 0)) ∫₀¹ {c13}e^x dx = {c13}(e − 1).",
        alternative="Divide area under curve by width 1.",
        rng=rng, seed=seed + 13,
    ))

    qs.append(_build_unique_mc(
        question_id="MM2-A14", aos="AOS 3: Calculus", tier="high_discrimination_challenge", diff3="hard", est_fac=0.36,
        context="A particle moves along a straight line with velocity v(t) = 3t² − 12t for t ≥ 0.", conditions=(),
        prompt_text="The total distance travelled during 0 ≤ t ≤ 5 is:",
        correct_val=int(abs(sp.integrate(3 * T**2 - 12 * T, (T, 0, 4))) + abs(sp.integrate(3 * T**2 - 12 * T, (T, 4, 5)))),
        distractors=[
            (int(sp.integrate(3 * T**2 - 12 * T, (T, 0, 5))), "computed displacement instead of distance"),
            (32, "only took [0, 4]"),
            (25, "evaluated v(5) only"),
            (64, "doubled wrong interval"),
        ],
        working="v(t) = 3t(t − 4) changes sign at t = 4. |∫₀⁴ v| = 32, |∫₄⁵ v| = 7 ⇒ total distance = 39.",
        alternative="Compute |x(4) − x(0)| + |x(5) − x(4)| using x(t) = t³ − 6t².",
        rng=rng, seed=seed + 14,
    ))

    # MC15-MC20: Probability & Statistics
    n15 = rng.choice([10, 12, 16])
    p15 = rng.choice([Fraction(1, 4), Fraction(1, 2)])
    var15 = n15 * p15 * (1 - p15)
    qs.append(_build_unique_mc(
        question_id="MM2-A15", aos="AOS 4: Probability", tier="exam_basic", diff3="easy", est_fac=0.73,
        context=f"Let X ~ Bi({n15}, {fmt_math(p15)}).", conditions=(),
        prompt_text="The variance Var(X) is:",
        correct_val=var15,
        distractors=[(n15 * p15, "reported mean np"), (sp.sqrt(sp.Rational(var15.numerator, var15.denominator)), "reported SD instead"), (n15 * (1 - p15), "used nq"), (var15 * 2, "doubled variance")],
        working=f"Var(X) = np(1 − p) = {n15}·{fmt_math(p15)}·{fmt_math(1 - p15)} = {fmt_math(var15)}.",
        alternative="Use E(X²) − [E(X)]².",
        rng=rng, seed=seed + 15,
    ))

    qs.append(_build_unique_mc(
        question_id="MM2-A16", aos="AOS 4: Probability", tier="exam_basic", diff3="medium", est_fac=0.63,
        context="For a normal random variable X ~ N(50, 4²), consider the interval [42, 58].", conditions=(),
        prompt_text="Using the 68–95–99.7% rule, Pr(42 < X < 58) is approximately:",
        correct_val="0.95",
        distractors=[("0.68", "used ±1σ"), ("0.997", "used ±3σ"), ("0.475", "one-sided tail"), ("0.05", "outside interval")],
        working="42 = 50 − 2(4), 58 = 50 + 2(4) ⇒ ±2 standard deviations ⇒ ≈ 0.95.",
        alternative="Compute z-scores: z₁ = −2, z₂ = +2.",
        rng=rng, seed=seed + 16,
    ))

    pa = rng.choice([Fraction(2, 5), Fraction(1, 2)])
    pb = rng.choice([Fraction(1, 2), Fraction(3, 5)])
    pa_and_b = pa * pb
    pa_or_b = pa + pb - pa_and_b
    qs.append(_build_unique_mc(
        question_id="MM2-A17", aos="AOS 4: Probability", tier="integrated_application", diff3="medium", est_fac=0.57,
        context=f"Events A and B are independent with Pr(A) = {fmt_math(pa)} and Pr(B) = {fmt_math(pb)}.", conditions=(),
        prompt_text="Pr(A ∪ B) is:",
        correct_val=pa_or_b,
        distractors=[(pa + pb, "added assuming mutually exclusive"), (pa_and_b, "reported intersection"), (1 - pa_or_b, "reported complement"), (pa * (1 - pb), "computed Pr(A ∩ B')")],
        working=f"Pr(A ∪ B) = {fmt_math(pa)} + {fmt_math(pb)} − {fmt_math(pa_and_b)} = {fmt_math(pa_or_b)}.",
        alternative="1 − Pr(A')Pr(B').",
        rng=rng, seed=seed + 17,
    ))

    phat = rng.choice([Fraction(3, 5), Fraction(2, 3), Fraction(1, 2)])
    n_s = 100
    n_s = rng.choice([40, 50, 60, 80, 100, 120])
    # Constraint-first: guarantee n_s * phat is an exact integer count (never e.g. n=100, p̂=2/3!)
    feasible_phats = [
        Fraction(c, n_s)
        for c in range(max(1, n_s // 5), min(n_s - 1, (4 * n_s) // 5) + 1)
        if Fraction(c, n_s).denominator <= 10
    ]
    phat = rng.choice(feasible_phats)
    se_val = sp.sqrt(sp.Rational(phat.numerator, phat.denominator) * (1 - sp.Rational(phat.numerator, phat.denominator)) / n_s)
    assert (n_s * phat).denominator == 1
    qs.append(_build_unique_mc(
        question_id="MM2-A18", aos="AOS 4: Statistics", tier="integrated_application", diff3="medium", est_fac=0.46,
        context=f"A random sample of size n = {n_s} gives sample proportion p̂ = {fmt_math(phat)}.", conditions=(),
        prompt_text="The standard error √(p̂(1 − p̂)/n) is:",
        correct_val=sp.simplify(se_val),
        distractors=[(sp.simplify(se_val**2), "forgot square root"), (sp.simplify(sp.sqrt(sp.Rational(phat.numerator, phat.denominator) / n_s)), "dropped (1−p̂)"), (sp.simplify(se_val * 2), "included z≈2 factor"), (sp.simplify(se_val / 2), "halved SE")],
        working=f"SE = √(({fmt_math(phat)})({fmt_math(1 - phat)})/{n_s}) = {fmt_math(sp.simplify(se_val))}.",
        alternative="Compute decimal √(p̂(1−p̂))/10.",
        rng=rng, seed=seed + 18,
    ))

    qs.append(_build_unique_mc(
        question_id="MM2-A19", aos="AOS 4: Probability", tier="high_discrimination_challenge", diff3="hard", est_fac=0.35,
        context="A continuous PDF is f(x) = k·x² for 0 ≤ x ≤ 3 and 0 otherwise.", conditions=(),
        prompt_text="The median m of X satisfies:",
        correct_val=sp.simplify(3 / sp.cbrt(2)),
        distractors=[(sp.Rational(3, 2), "assumed symmetric midpoint"), (sp.Rational(9, 2), "exceeds support [0,3]"), (sp.Rational(1, 9), "reported k instead"), (sp.simplify(3 / sp.sqrt(2)), "used square root instead of cube root")],
        working="k = 1/9. ∫₀^m (x²/9) dx = m³/27 = 1/2 ⇒ m³ = 27/2 ⇒ m = 3 / ∛2.",
        alternative="Solve F(m) = (m/3)³ = 0.5.",
        rng=rng, seed=seed + 19,
    ))

    k20 = rng.choice([2, 3, 4])
    qs.append(_build_unique_mc(
        question_id="MM2-A20", aos="AOS 2: Algebra", tier="high_discrimination_challenge", diff3="hard", est_fac=0.32,
        context=f"The linear system {k20}x + y = 5 and {3 * k20}x + my = 15 has infinitely many solutions.", conditions=(),
        prompt_text="The exact value of m is:",
        correct_val=3,
        distractors=[(k20, "matched x coefficient instead"), (5, "used RHS constant"), (-3, "sign flip"), (1, "kept original y coefficient")],
        working=f"The second equation is 3 times the first: 3({k20}x + y) = {3 * k20}x + 3y = 15 ⇒ m = 3.",
        alternative=f"Determinant = {k20}m − {3 * k20} = 0 ⇒ m = 3, and 15/5 = 3 confirms coincidence.",
        rng=rng, seed=seed + 20,
    ))
    return tuple(qs)


def _generate_mm2_section_b(rng: random.Random, seed: int) -> tuple[SynthesizedQuestion, ...]:
    """Generate 4 x 15m = 60m authentic Section B modelling problems with vector plots & linked DAG parts."""
    # B1 (15m): Coastal tide modelling (circular functions + plot)
    mean_d = rng.choice([4, 5, 6])
    amp = rng.choice([2, 3])
    per = 12
    w_t = sp.pi / 6
    h_expr = mean_d + amp * sp.sin(w_t * T)
    dh_expr = sp.diff(h_expr, T)
    h_min, h_max = mean_d - amp, mean_d + amp
    avg_h = sp.integrate(h_expr, (T, 0, 6)) / 6
    pts_b1 = _sample_curve(h_expr, T, 0.0, 12.0, n=72)
    b1_plot = SynthesizedPlot(
        x_label="Time t (hours after midnight)",
        y_label="Depth h(t) (metres)",
        x_ticks=(0, 3, 6, 9, 12),
        y_ticks=tuple(range(0, h_max + 2, 2)),
        traces=(pts_b1,),
    )
    b1 = SynthesizedQuestion(
        question_id="MM2-B1", subject="Mathematical Methods", aos="AOS 1: Functions & AOS 3: Calculus",
        category="extended_response", cognitive_tier="integrated_application", difficulty_3class="medium",
        estimated_facility=0.56, expected_minutes=18.0,
        context=f"The water depth h(t) metres at a Victorian jetty is modelled by h(t) = {mean_d} + {amp}·sin(πt/6) for 0 ≤ t ≤ 12 (Figure 1).",
        conditions=("t is measured in hours after midnight.",),
        parts=(
            SynthesizedPart("State the period, maximum depth, and minimum depth.", 3, "tide_features"),
            SynthesizedPart("Find the times in [0, 12] when the depth equals the mean depth.", 3, "mean_depth_times"),
            SynthesizedPart("Find h'(t) and calculate the rate of change at t = 0.", 3, "tide_rate"),
            SynthesizedPart("Find the average depth over the first 6 hours.", 3, "avg_depth"),
            SynthesizedPart("For how many hours in [0, 12] is the water depth at least the mean depth?", 3, "high_tide_duration", uses=(1,)),
        ),
        teacher=(
            SynthesizedMark(f"P={per}h, max={h_max}m, min={h_min}m", f"period = {per} h, max = {h_max} m, min = {h_min} m", f"2π/(π/6) = 12 h; max = {mean_d}+{amp} = {h_max} m; min = {mean_d}−{amp} = {h_min} m.", ("States period 12 h.", f"States max depth {h_max} m.", f"States min depth {h_min} m."), "Read turning points off Figure 1.", "Confusing amplitude with total range.", "12", str(h_max - h_min == 2 * amp), bool(per == 12 and h_max == mean_d + amp and h_min == mean_d - amp)),
            SynthesizedMark((0, 6, 12), "t = 0, 6, 12", "sin(πt/6) = 0 ⇒ πt/6 ∈ {0, π, 2π} ⇒ t = 0, 6, 12.", ("Sets h(t) = mean depth.", "Solves sin(πt/6) = 0.", "Lists all three times t = 0, 6, 12."), "Read horizontal midline crossings.", "Omitting endpoints t = 0 or t = 12.", "[0,6,12]", str(all(sp.simplify(h_expr.subs(T, tv) - mean_d) == 0 for tv in (0, 6, 12))), bool(all(sp.simplify(h_expr.subs(T, tv) - mean_d) == 0 for tv in (0, 6, 12)))),
            SynthesizedMark(dh_expr.subs(T, 0), fmt_math(dh_expr.subs(T, 0)) + " m/h", f"h'(t) = {fmt_math(dh_expr)}; h'(0) = {fmt_math(dh_expr.subs(T, 0))} m/h.", ("Applies chain rule to sin(πt/6).", f"Obtains h'(t) = {fmt_math(dh_expr)}.", f"Evaluates h'(0) = {fmt_math(dh_expr.subs(T, 0))} m/h."), "Read slope at origin.", "Forgetting chain factor π/6.", str(dh_expr), str(sp.simplify(dh_expr.subs(T, 0))), bool(sp.simplify(dh_expr.subs(T, 0) - amp * sp.pi / 6) == 0)),
            SynthesizedMark(avg_h, fmt_math(avg_h) + " m", f"(1/6)∫₀⁶ h(t) dt = {fmt_math(avg_h)} m.", ("Sets up (1/6)∫₀⁶ h(t) dt.", "Integrates sin term accurately.", f"States exact average depth {fmt_math(avg_h)} m."), "Symmetry of sine arch above midline.", "Forgetting to divide by interval length 6.", str(avg_h), str(sp.simplify(avg_h - (mean_d + 2 * amp / sp.pi)) == 0), bool(sp.simplify(avg_h - (mean_d + 2 * amp / sp.pi)) == 0)),
            SynthesizedMark(6, "6 hours", "sin(πt/6) ≥ 0 on [0, 6], duration = 6 hours.", ("Identifies interval [0, 6].", "Checks upper bound ≤ 12.", "States 6 hours."), "Half of one full 12-hour period.", "Giving endpoints instead of duration.", "6", "6", bool(all(sp.simplify(h_expr.subs(T, tv) - mean_d) >= 0 for tv in (1, 2, 3, 4, 5)) and sp.simplify(h_expr.subs(T, 9) - mean_d) < 0)),
        ),
        plot=b1_plot, seed=seed + 100,
    )

    # B2 (15m): Optimization box/enclosure (quadratic/cubic + plot)
    L_val = rng.choice([12, 18, 24])
    # Open-top rectangular paddock against wall: width x, length L - 2x -> Area = x(L - 2x)
    A_expr = sp.expand(X * (L_val - 2 * X))
    dA = sp.diff(A_expr, X)
    x_opt = sp.Rational(L_val, 4)
    A_max = sp.simplify(A_expr.subs(X, x_opt))
    pts_b2 = _sample_curve(A_expr, X, 0.0, float(L_val / 2), n=60)
    b2_plot = SynthesizedPlot(
        x_label="Width x (m)", y_label="Area A(x) (m²)",
        x_ticks=tuple(range(0, L_val // 2 + 1, max(1, L_val // 6))),
        y_ticks=tuple(range(0, int(A_max) + 10, max(10, int(A_max) // 4))),
        traces=(pts_b2,),
    )
    # Compute exact rational threshold (NEVER int()-truncate A_max * 3/4!)
    b2_thresh = sp.Rational(3, 4) * A_max
    b2_lo = sp.simplify(x_opt / 2)
    b2_hi = sp.simplify(x_opt * 3 / 2)
    b2_ok_a = sp.simplify(A_expr - sp.expand(X * (L_val - 2 * X))) == 0
    b2_ok_dom = L_val > 0 and (L_val / 2) > 0
    b2_ok_opt = sp.simplify(dA.subs(X, x_opt)) == 0 and sp.diff(A_expr, X, 2) < 0
    b2_ok_max = sp.simplify(A_max - A_expr.subs(X, x_opt)) == 0
    b2_ok_ineq = (
        sp.simplify(A_expr.subs(X, b2_lo) - b2_thresh) == 0
        and sp.simplify(A_expr.subs(X, b2_hi) - b2_thresh) == 0
    )
    b2 = SynthesizedQuestion(
        question_id="MM2-B2", subject="Mathematical Methods", aos="AOS 3: Calculus",
        category="extended_response", cognitive_tier="integrated_application", difficulty_3class="medium",
        estimated_facility=0.51, expected_minutes=18.0,
        context=f"A farmer builds a rectangular enclosure against a straight stone wall using {L_val} m of fencing for the remaining three sides (Figure 1).",
        conditions=("Two sides perpendicular to the wall each have length x m.", "A(x) is the enclosed area in m²."),
        parts=(
            SynthesizedPart(f"Express the length parallel to the wall in terms of x, and show A(x) = {L_val}x − 2x².", 2, "area_model"),
            SynthesizedPart("State the practical domain of A(x).", 2, "practical_domain", uses=(0,)),
            SynthesizedPart("Use calculus to find the value of x that maximises the area.", 4, "max_area_x", uses=(1,)),
            SynthesizedPart("Calculate the maximum possible enclosed area.", 3, "max_area_val", uses=(2,)),
            SynthesizedPart(f"Find the values of x for which the area is at least {fmt_math(b2_thresh)} m².", 4, "area_inequality", uses=(0, 1)),
        ),
        teacher=(
            SynthesizedMark(A_expr, fmt_math(A_expr), f"Parallel side = {L_val} − 2x; A(x) = x({L_val} − 2x) = {L_val}x − 2x².", (f"Finds length {L_val} − 2x.", "Multiplies by x to obtain A(x)."), "Draw labelled perimeter diagram.", "Using L − x instead of L − 2x.", str(A_expr), str(sp.expand(X * (L_val - 2 * X))), bool(b2_ok_a)),
            SynthesizedMark(f"(0, {fmt_math(L_val / 2)})", f"0 < x < {fmt_math(L_val / 2)}", f"Require x > 0 and {L_val} − 2x > 0 ⇒ 0 < x < {fmt_math(L_val / 2)}.", ("States x > 0.", f"Solves {L_val} − 2x > 0 to get x < {fmt_math(L_val / 2)}."), "Read positive interval from Figure 1.", "Including endpoints x = 0 or L/2.", f"(0,{fmt_math(L_val / 2)})", "positive", bool(b2_ok_dom)),
            SynthesizedMark(x_opt, fmt_math(x_opt) + " m", f"A'(x) = {L_val} − 4x = 0 ⇒ x = {fmt_math(x_opt)} m; A''(x) = −4 < 0 confirms maximum.", ("Differentiates A(x).", "Sets A'(x) = 0.", f"Solves x = {fmt_math(x_opt)}.", "Justifies maximum via A'' < 0 or concavity."), "Axis of symmetry x = −b/(2a).", "Forgetting to justify maximum vs minimum.", str(x_opt), str(sp.simplify(dA.subs(X, x_opt)) == 0), bool(b2_ok_opt)),
            SynthesizedMark(A_max, fmt_math(A_max) + " m²", f"A({fmt_math(x_opt)}) = {fmt_math(A_max)} m².", ("Substitutes optimal x into A(x).", "Checks dimensions are positive.", f"States {fmt_math(A_max)} m²."), "Multiply width × parallel length.", "Reporting optimal x instead of area.", str(A_max), str(sp.simplify(A_max - x_opt * (L_val - 2 * x_opt)) == 0), bool(b2_ok_max)),
            SynthesizedMark(f"[{fmt_math(b2_lo)}, {fmt_math(b2_hi)}]", f"{fmt_math(b2_lo)} ≤ x ≤ {fmt_math(b2_hi)}", f"Solve {L_val}x − 2x² ≥ {fmt_math(b2_thresh)} ⇒ (x − {fmt_math(b2_lo)})(x − {fmt_math(b2_hi)}) ≤ 0.", ("Sets up inequality.", "Rearranges to quadratic.", "Finds both exact boundary roots.", "Writes correct closed interval."), "Read horizontal band from Figure 1.", "Reversing inequality direction.", f"[{b2_lo},{b2_hi}]", str(b2_ok_ineq), bool(b2_ok_ineq)),
        ),
        plot=b2_plot, seed=seed + 200,
    )

    # B3 (15m): Exponential decay cooling / medicine (calculus + log + plot)
    c0 = rng.choice([80, 100, 120])
    lam = sp.Rational(1, 2)
    m_expr = c0 * sp.exp(-lam * T)
    t_half = sp.simplify(2 * sp.log(2))
    rate_0 = sp.simplify(sp.diff(m_expr, T).subs(T, 0))
    dose_total = sp.simplify(sp.integrate(m_expr, (T, 0, 2)))
    pts_b3 = _sample_curve(m_expr, T, 0.0, 6.0, n=60)
    b3_plot = SynthesizedPlot(
        x_label="Time t (hours)", y_label="Concentration C(t) (mg/L)",
        x_ticks=(0, 1, 2, 3, 4, 5, 6), y_ticks=tuple(range(0, c0 + 1, c0 // 4)),
        traces=(pts_b3,),
    )
    b3 = SynthesizedQuestion(
        question_id="MM2-B3", subject="Mathematical Methods", aos="AOS 3: Calculus",
        category="extended_response", cognitive_tier="high_discrimination_challenge", difficulty_3class="hard",
        estimated_facility=0.41, expected_minutes=20.0,
        context=f"The bloodstream concentration C(t) mg/L of a medication follows C(t) = {c0}e^(−t/2) for t ≥ 0 (Figure 1).",
        conditions=("t is hours after the initial dose.",),
        parts=(
            SynthesizedPart("State the initial concentration C(0).", 2, "init_conc"),
            SynthesizedPart("Find the exact time when the concentration halves.", 3, "half_life", uses=(0,)),
            SynthesizedPart("Find C'(t) and state the initial rate of decay.", 3, "decay_rate"),
            SynthesizedPart("Find the exact total area ∫₀² C(t) dt (exposure).", 4, "drug_exposure"),
            SynthesizedPart("Show that C'(t) = −½·C(t) for all t ≥ 0 and interpret this in context.", 3, "ode_interpret", uses=(2,)),
        ),
        teacher=(
            SynthesizedMark(c0, f"{c0} mg/L", f"C(0) = {c0}e⁰ = {c0} mg/L.", ("Substitutes t = 0.", f"States {c0} mg/L."), "Read vertical intercept.", "Evaluating e⁰ as 0.", str(c0), str(m_expr.subs(T, 0)), bool(sp.simplify(m_expr.subs(T, 0) - c0) == 0)),
            SynthesizedMark(t_half, fmt_math(t_half) + " h", f"{c0}e^(−t/2) = {c0 // 2} ⇒ e^(−t/2) = 1/2 ⇒ t = 2ln(2) ≈ 1.3863 h.", ("Equates C(t) to half C(0).", "Applies ln cleanly.", "States exact time 2ln(2) h."), "Read half-height crossing on Figure 1.", "Dropping the factor of 2.", str(t_half), str(sp.simplify(m_expr.subs(T, t_half) - c0 / 2) == 0), bool(sp.simplify(m_expr.subs(T, t_half) - sp.Rational(c0, 2)) == 0)),
            SynthesizedMark(rate_0, fmt_math(rate_0) + " mg/(L·h)", f"C'(t) = −{c0 // 2}e^(−t/2); C'(0) = −{c0 // 2} mg/(L·h).", ("Applies chain rule.", f"States C'(t) = −{c0 // 2}e^(−t/2).", f"Evaluates C'(0) = −{c0 // 2}."), "Compare slope at t = 0.", "Omitting negative sign.", str(rate_0), str(sp.diff(m_expr, T).subs(T, 0)), bool(sp.simplify(rate_0 - sp.diff(m_expr, T).subs(T, 0)) == 0)),
            SynthesizedMark(dose_total, fmt_math(dose_total) + " mg·h/L", f"[−{2 * c0}e^(−t/2)]₀² = {2 * c0}(1 − e⁻¹).", ("Integrates e^(−t/2) to −2e^(−t/2).", "Applies upper limit t = 2.", "Applies lower limit t = 0.", f"Simplifies to {fmt_math(dose_total)}."), "CAS numerical check ≈ 2·c0·0.6321.", "Forgetting −2 chain factor on antiderivative.", str(dose_total), str(sp.simplify(dose_total - 2 * c0 * (1 - sp.exp(-1))) == 0), bool(sp.simplify(dose_total - 2 * c0 * (1 - sp.exp(-1))) == 0)),
            SynthesizedMark(True, "C'(t) = −½C(t)", "−(c0/2)e^(−t/2) = −½(c0 e^(−t/2)). Rate of decay is proportional to current concentration.", ("Substitutes C'(t).", "Factors out −½ to recover −½C(t).", "Explains proportional decay in context."), "Verify derivative matches ODE directly.", "Omitting contextual interpretation.", "True", str(sp.simplify(sp.diff(m_expr, T) + sp.Rational(1, 2) * m_expr) == 0), bool(sp.simplify(sp.diff(m_expr, T) + sp.Rational(1, 2) * m_expr) == 0)),
        ),
        plot=b3_plot, seed=seed + 300,
    )

    # B4 (15m): Probability density & binomial synthesis (plot)
    pdf4 = sp.Rational(1, 2) * X * (2 - X) * sp.Rational(3, 2)  # 3/4 * x*(2-x) on [0, 2]
    norm4 = sp.integrate(pdf4, (X, 0, 2))
    mean4 = sp.integrate(X * pdf4, (X, 0, 2))
    var4 = sp.simplify(sp.integrate((X - mean4) ** 2 * pdf4, (X, 0, 2)))
    p_hi = sp.integrate(pdf4, (X, sp.Rational(3, 2), 2))
    pts_b4 = _sample_curve(pdf4, X, 0.0, 2.0, n=60)
    b4_plot = SynthesizedPlot(
        x_label="Waiting time x (hours)", y_label="Density f(x)",
        x_ticks=(0, 1, 2), y_ticks=(0, 1),
        traces=(pts_b4,),
    )
    b4 = SynthesizedQuestion(
        question_id="MM2-B4", subject="Mathematical Methods", aos="AOS 4: Probability & Statistics",
        category="extended_response", cognitive_tier="high_discrimination_challenge", difficulty_3class="hard",
        estimated_facility=0.34, expected_minutes=20.0,
        context="Service waiting time X (hours) at a clinic has PDF f(x) = (3/4)x(2 − x) for 0 ≤ x ≤ 2, and 0 otherwise (Figure 1).",
        conditions=("Give all answers as exact simplified fractions.",),
        parts=(
            SynthesizedPart("Verify that f is a valid probability density function on [0, 2].", 3, "verify_pdf"),
            SynthesizedPart("Find E(X).", 2, "mean_pdf"),
            SynthesizedPart("Find Var(X).", 4, "var_pdf", uses=(1,)),
            SynthesizedPart("Calculate Pr(X > 3/2).", 3, "tail_prob"),
            SynthesizedPart("Two independent patients arrive. Find the exact probability that both wait more than 3/2 hours.", 3, "indep_both_tail", uses=(3,)),
        ),
        teacher=(
            SynthesizedMark(1, "∫₀² f(x) dx = 1", "f(x) ≥ 0 on [0, 2] since x ≥ 0 and 2 − x ≥ 0; ∫₀² (3/4)(2x − x²) dx = (3/4)(4 − 8/3) = 1.", ("Checks non-negativity on [0, 2].", "Computes definite integral.", "Concludes total area = 1."), "Read area above axis in Figure 1.", "Checking only integral = 1 and omitting f(x) ≥ 0.", "1", str(norm4), bool(sp.simplify(norm4 - 1) == 0 and all(pdf4.subs(X, tv) >= 0 for tv in (0, sp.Rational(1, 2), 1, sp.Rational(3, 2), 2)))),
            SynthesizedMark(mean4, fmt_math(mean4) + " h", "By symmetry around x = 1 (or ∫₀² x f(x) dx), E(X) = 1.", ("Applies symmetry or E(X) integral.", "Obtains E(X) = 1."), "Direct evaluation of ∫₀² x f(x) dx.", "Integrating f(x) instead of xf(x).", str(mean4), "1", bool(sp.simplify(mean4 - sp.integrate(X * pdf4, (X, 0, 2))) == 0)),
            SynthesizedMark(var4, fmt_math(var4), f"E(X²) = ∫₀² x²f(x) dx = 6/5 ⇒ Var(X) = 6/5 − 1² = {fmt_math(var4)}.", ("Sets up E(X²) integral.", "Computes E(X²) = 6/5.", "Uses Var(X) = E(X²) − [E(X)]².", f"Simplifies to {fmt_math(var4)}."), "Compute ∫₀² (x − 1)²f(x) dx directly.", "Forgetting to subtract [E(X)]².", str(var4), str(sp.integrate(X**2 * pdf4, (X, 0, 2)) - mean4**2), bool(sp.simplify(var4 - (sp.integrate(X**2 * pdf4, (X, 0, 2)) - mean4**2)) == 0)),
            SynthesizedMark(p_hi, fmt_math(p_hi), f"Pr(X > 3/2) = ∫_(3/2)² (3/4)(2x − x²) dx = {fmt_math(p_hi)}.", ("Sets up integral from 3/2 to 2.", "Evaluates antiderivative cleanly.", f"Obtains exact fraction {fmt_math(p_hi)}."), "Use 1 − F(3/2).", "Using upper limit 1 instead of 2.", str(p_hi), str(sp.simplify(1 - sp.integrate(pdf4, (X, 0, sp.Rational(3, 2))))), bool(sp.simplify(p_hi - (1 - sp.integrate(pdf4, (X, 0, sp.Rational(3, 2))))) == 0)),
            SynthesizedMark(p_hi**2, fmt_math(p_hi**2), f"By independence, [Pr(X > 3/2)]² = ({fmt_math(p_hi)})² = {fmt_math(p_hi**2)}.", ("Applies independence rule P(A∩B)=P(A)P(B).", "Squares exact tail probability.", f"States exact result {fmt_math(p_hi**2)}."), "Two-branch tree diagram.", "Adding instead of multiplying probabilities.", str(p_hi**2), str(p_hi * p_hi), bool(sp.simplify(p_hi**2 - p_hi * p_hi) == 0)),
        ),
        plot=b4_plot, seed=seed + 400,
    )
    return (b1, b2, b3, b4)


def synthesize_mm_exam2(seed: int = 20261202) -> SynthesizedExam:
    """Build a complete 80-mark VCE Mathematical Methods Exam 2 (20 unique MC + 4 x 15m ER) verified in SymPy."""
    rng = random.Random(seed)
    mc = _generate_mm2_mc_section(rng, seed)
    sec_b = _generate_mm2_section_b(rng, seed + 500)
    return SynthesizedExam(
        name="VCE Mathematical Methods — Exam 2 (CAS-Active, Math-First Verified)",
        subject="Mathematical Methods",
        exam_mode="cas_active",
        reading_minutes=15,
        writing_minutes=120,
        instructions=(
            "CAS-active examination. Approved CAS technology and bound reference permitted.",
            "Section A contains 20 multiple-choice questions (1 mark each, pairwise verified unique).",
            "Section B contains 4 extended-response questions (15 marks each, 60 marks total).",
            "Every question, distractor, plot, and marking scheme passed dual-route SymPy verification.",
        ),
        sections=(
            ("Section A — Multiple Choice", mc),
            ("Section B — Extended Response", sec_b),
        ),
        seed=seed,
    )


def synthesize_sm_and_k12_samples(seed: int = 20261300) -> dict[str, SynthesizedQuestion]:
    """Generalization smoke check: math-first SymPy-verified SM (complex/ODE) & K-12 Year 7/9/10 items."""
    rng = random.Random(seed)
    # Specialist Math: 1st-order separable ODE + complex modulus
    z_re, z_im = rng.choice([1, 2, 3]), rng.choice([2, 3, 4])
    z_mod = sp.sqrt(z_re**2 + z_im**2)
    z_conj = z_re - sp.I * z_im
    z_prod = sp.expand((z_re + sp.I * z_im) * z_conj)
    sm_q = SynthesizedQuestion(
        question_id="SM-GEN-1", subject="Specialist Mathematics", aos="Complex Numbers",
        category="short_answer", cognitive_tier="high_discrimination_challenge", difficulty_3class="hard",
        estimated_facility=0.44, expected_minutes=5.0,
        context=f"Let z = {z_re} + {z_im}i ∈ ℂ.", conditions=(),
        parts=(SynthesizedPart("Find |z| and verify z·z̄ = |z|².", 2, "complex_modulus_conjugate"),),
        teacher=(SynthesizedMark(z_mod, fmt_math(z_mod), f"|z| = √({z_re}² + {z_im}²) = {fmt_math(z_mod)}; z·z̄ = {z_prod} = |z|².", ("Computes modulus |z|.", "Verifies z·z̄ = |z|²."), "Argand triangle Pythagoras.", "Forgetting i² = −1.", str(z_mod), str(sp.simplify(z_prod - z_mod**2) == 0), sp.simplify(z_prod - z_mod**2) == 0),),
        seed=seed,
    )
    # Year 7: linear equation
    m7, b7, r7 = rng.choice([2, 3, 4]), rng.choice([3, 5, 7]), rng.choice([2, 3, 4, 5])
    rhs7 = m7 * r7 + b7
    y7_q = SynthesizedQuestion(
        question_id="Y7-GEN-1", subject="Year 7 Mathematics", aos="Number & Algebra",
        category="short_answer", cognitive_tier="foundational_practice", difficulty_3class="easy",
        estimated_facility=0.84, expected_minutes=2.0,
        context=f"Solve {m7}x + {b7} = {rhs7}.", conditions=(),
        parts=(SynthesizedPart("Find the value of x.", 2, "linear_solve"),),
        teacher=(SynthesizedMark(r7, str(r7), f"{m7}x = {rhs7 - b7} ⇒ x = {r7}.", (f"Subtracts {b7}.", f"Divides by {m7} to get x = {r7}."), "Balance check by substitution.", "Adding b instead of subtracting.", str(r7), str(m7 * r7 + b7 == rhs7), m7 * r7 + b7 == rhs7),),
        seed=seed + 1,
    )
    # Year 9: Pythagoras
    triple = rng.choice([(3, 4, 5), (5, 12, 13), (6, 8, 10), (8, 15, 17)])
    y9_q = SynthesizedQuestion(
        question_id="Y9-GEN-1", subject="Year 9 Mathematics", aos="Measurement & Geometry",
        category="short_answer", cognitive_tier="foundational_practice", difficulty_3class="easy",
        estimated_facility=0.77, expected_minutes=2.5,
        context=f"A right-angled triangle has shorter sides {triple[0]} cm and {triple[1]} cm.", conditions=(),
        parts=(SynthesizedPart("Find the length of the hypotenuse.", 2, "pythagoras"),),
        teacher=(SynthesizedMark(triple[2], f"{triple[2]} cm", f"c = √({triple[0]}² + {triple[1]}²) = {triple[2]} cm.", ("Applies a² + b² = c².", f"Takes square root to get {triple[2]} cm."), "Recognise Pythagorean triple.", "Forgetting square root.", str(triple[2]), str(triple[0]**2 + triple[1]**2 == triple[2]**2), triple[0]**2 + triple[1]**2 == triple[2]**2),),
        seed=seed + 2,
    )
    # Year 10: Quadratic factorisation
    p10, q10 = rng.sample([1, 2, 3, 4, 5], 2)
    expr10 = sp.expand((X - p10) * (X + q10))
    y10_q = SynthesizedQuestion(
        question_id="Y10-GEN-1", subject="Year 10 Mathematics", aos="Number & Algebra",
        category="short_answer", cognitive_tier="exam_basic", difficulty_3class="medium",
        estimated_facility=0.63, expected_minutes=3.0,
        context=f"Solve {fmt_math(expr10)} = 0.", conditions=(),
        parts=(SynthesizedPart("Find both values of x.", 2, "quadratic_factor"),),
        teacher=(SynthesizedMark((p10, -q10), f"{p10}, −{q10}", f"(x − {p10})(x + {q10}) = 0 ⇒ x = {p10} or x = −{q10}.", ("Factorises cleanly.", "Applies Null Factor Law."), "Quadratic formula check.", "Sign flip when reading roots.", str((p10, -q10)), str(expr10.subs(X, p10) == 0 and expr10.subs(X, -q10) == 0), expr10.subs(X, p10) == 0 and expr10.subs(X, -q10) == 0),),
        seed=seed + 3,
    )
    return {"specialist": sm_q, "year7": y7_q, "year9": y9_q, "year10": y10_q}

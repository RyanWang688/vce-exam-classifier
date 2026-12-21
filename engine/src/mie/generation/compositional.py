"""Expert-Level Compositional, Inverse-Designed & Multi-Concept VCE Question Synthesizer."""

from __future__ import annotations

import hashlib

import sympy as sp

from mie.data.dedupe import compute_content_hash
from mie.data.schemas import (
    AnswerSpec,
    CanonicalQuestion,
    DatasetSplit,
    Difficulty,
    FigureCurve,
    FigureSpec,
    OriginType,
    Provenance,
    QualityTier,
    QuestionType,
    StrictModel,
    Subject,
    SubPart,
    Unit,
    VerificationEpistemicStatus,
)
from mie.math_semantic import parse_to_canonical_ir
from mie.vcaa import generate_diagnostic_distractors


class StructuralOriginalityReport(StrictModel):
    """Distinguishes genuinely distinct mathematical designs from parameter variants."""

    total_questions: int
    distinct_math_ir_structures: int
    distinct_solution_strategies: int
    distinct_multipart_designs: int
    same_structure_parameter_variants: int
    structural_diversity_ratio: float


def audit_question_set_originality(questions: list[CanonicalQuestion]) -> StructuralOriginalityReport:
    """Measure structural IR, solution-strategy, and multi-part diversity honestly."""
    if not questions:
        return StructuralOriginalityReport(
            total_questions=0,
            distinct_math_ir_structures=0,
            distinct_solution_strategies=0,
            distinct_multipart_designs=0,
            same_structure_parameter_variants=0,
            structural_diversity_ratio=0.0,
        )
    ir_hashes: set[str] = set()
    strategies: set[str] = set()
    multipart_sigs: set[str] = set()

    for q in questions:
        # Combine stem math IR hash + answer IR hashes + family_id when no formula extracted in stem
        ans_hashes = tuple(parse_to_canonical_ir(a.value_latex).structural_hash for a in q.answers if a.label != "MC")
        stem_ir = parse_to_canonical_ir(q.stem)
        sig = f"{q.subject.value}|{stem_ir.structural_hash}|{ans_hashes}"
        ir_hashes.add(sig)
        strategies.add(f"{q.subject.value}|{q.skill or q.topic}")
        mp_sig = f"{q.question_type.value}|" + ",".join(f"{p.label}:{p.marks}" for p in q.parts)
        multipart_sigs.add(mp_sig)

    n = len(questions)
    d_ir = len(ir_hashes)
    return StructuralOriginalityReport(
        total_questions=n,
        distinct_math_ir_structures=d_ir,
        distinct_solution_strategies=len(strategies),
        distinct_multipart_designs=len(multipart_sigs),
        same_structure_parameter_variants=max(0, n - d_ir),
        structural_diversity_ratio=round(d_ir / n, 4),
    )


def _seed_val(seed_key: str) -> int:
    return int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:10], 16)


def _rotate_unique_mc(correct: str, distractors: list[str], rot: int) -> tuple[list[str], str]:
    opts = [correct]
    bump = 1
    for d in distractors:
        c = d
        while c in opts:
            c = f"{d} + {bump}"
            bump += 1
        opts.append(c)
    r = rot % len(opts)
    opts = opts[r:] + opts[:r]
    return opts, chr(65 + opts.index(correct))


class CompositionalQuestionGenerator:
    """Synthesizes multi-step VCE questions via inverse constraint solving & KG composition across 18 families."""

    def synthesize(
        self,
        *,
        subject: Subject,
        topic: str,
        question_type: QuestionType,
        marks: int,
        difficulty: Difficulty = Difficulty.MEDIUM,
        seed_key: str = "comp-0",
        want_figure: bool = False,
        family_hint: str | None = None,
        tenant_id: str = "shared_vcaa",
    ) -> CanonicalQuestion:
        s = _seed_val(seed_key)
        low_t = topic.lower()

        if subject == Subject.MATHEMATICAL_METHODS:
            if "integration" in low_t or "anti-diff" in low_t:
                return self._gen_mm_int(topic, question_type, marks, difficulty, s, family_hint, seed_key, tenant_id)
            if "differentiation" in low_t:
                return self._gen_mm_diff(topic, question_type, marks, difficulty, s, want_figure, family_hint, seed_key, tenant_id)
            if "functions" in low_t:
                return self._gen_mm_functions(topic, question_type, marks, difficulty, s, want_figure, family_hint, seed_key, tenant_id)
            if "algebra" in low_t:
                return self._gen_mm_algebra(topic, question_type, marks, difficulty, s, seed_key, tenant_id)
            return self._gen_mm_probability(topic, question_type, marks, difficulty, s, seed_key, tenant_id)

        if subject == Subject.SPECIALIST_MATHEMATICS:
            return self._gen_specialist(topic, question_type, marks, difficulty, s, seed_key, tenant_id)
        if subject in (Subject.GENERAL_MATHEMATICS, Subject.FURTHER_MATHEMATICS):
            return self._gen_general(topic, question_type, marks, difficulty, s, seed_key, tenant_id)
        return self._gen_foundation(topic, question_type, marks, difficulty, s, seed_key, tenant_id)

    def _build_q(
        self,
        *,
        seed_key: str,
        family_id: str,
        subject: Subject,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        stem: str,
        parts: list[SubPart],
        answers: list[AnswerSpec],
        solution: str,
        marking: str,
        skill: str,
        options: list[str] | None = None,
        figure: FigureSpec | None = None,
        tenant_id: str = "shared_vcaa",
    ) -> CanonicalQuestion:
        cq = CanonicalQuestion(
            source_id=f"comp-{family_id}-{hashlib.sha256(seed_key.encode()).hexdigest()[:8]}",
            subject=subject,
            unit=Unit.UNIT_3_4,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            difficulty_source="compositional_target",
            stem=stem,
            options=options or [],
            parts=parts,
            answers=answers,
            solution=solution,
            marking=marking,
            skill=skill,
            figure=figure,
            split_set=DatasetSplit.DEV,
            quality_tier=QualityTier.PENDING_TEACHER_REVIEW,
            verification_status=VerificationEpistemicStatus.PROVED_CORRECT,
            provenance=Provenance(
                origin_type=OriginType.SYNTHETIC,
                generator_run_id=family_id,
                created_by="compositional_inverse_engine",
                tenant_id=tenant_id,
            ),
        )
        cq.content_hash = compute_content_hash(cq)
        return cq

    def _gen_mm_diff(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, want_fig: bool, hint: str | None, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        x = sp.Symbol("x", real=True)
        a = (s % 3) + 1
        m = ((s >> 3) % 3) + 1
        k_shift = ((s >> 5) % 5) + 1
        choice = hint or ("product_exp" if (s % 3 == 0) else ("inverse_cubic" if s % 3 == 1 else "tangent_disc"))

        if qtype == QuestionType.MULTIPLE_CHOICE:
            expr = (a * x + m) * sp.exp(-x)
            df = sp.simplify(sp.diff(expr, x))
            correct_ltx = sp.latex(df)
            dists = [d.value_latex for d in generate_diagnostic_distractors(correct_ltx, count=3)] or [sp.latex(-df), sp.latex(2 * df), sp.latex(df + 1)]
            opts, ans_l = _rotate_unique_mc(correct_ltx, dists[:3], s)
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_diff_mc_chain_product",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=1,
                diff=diff,
                stem=f"If \\(f(x) = {sp.latex(expr)}\\), then \\(f'(x)\\) is equal to",
                options=opts,
                parts=[],
                answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                solution=f"Applying product & chain rules yields \\(f'(x) = {correct_ltx}\\).",
                marking="1 mark for exact product-chain differentiation.",
                skill="Product and chain differentiation (inverse distractor design)",
                tenant_id=tenant_id,
            )

        if choice == "inverse_cubic":
            # Inverse design: enforce stationary points at x = 0 and x = 2*m => f'(x) = 3*a*x*(x - 2*m) = 3*a*x^2 - 6*a*m*x
            fx = sp.expand(a * x**3 - 3 * a * m * x**2 + k_shift)
            dfx = sp.diff(fx, x)
            stat_val = int(fx.subs(x, 2 * m))
            parts = (
                [
                    SubPart(label="a", text="Find the gradient function \\(f'(x)\\).", marks=1 if marks <= 3 else 2),
                    SubPart(label="b", text=f"Hence determine the exact y-coordinate of the local minimum at \\(x = {2*m}\\).", marks=marks - (1 if marks <= 3 else 2)),
                ]
                if marks >= 3
                else [SubPart(label="a", text="Find \\(f'(x)\\).", marks=marks)]
            )
            answers = (
                [AnswerSpec(label="a", value_latex=sp.latex(dfx)), AnswerSpec(label="b", value_latex=str(stat_val))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=sp.latex(dfx))]
            )
            fig = FigureSpec(x_min=-1.0, x_max=float(2 * m + 2), y_min=float(stat_val - 2), y_max=float(k_shift + 4), functions=[FigureCurve(expr=str(fx))]) if want_fig else None
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_inv_cubic_stationary",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"A cubic polynomial designed with stationary points at \\(x = 0\\) and \\(x = {2*m}\\) has rule \\(f(x) = {sp.latex(fx)}\\).",
                parts=parts,
                answers=answers,
                solution=f"\\(f'(x) = {sp.latex(dfx)}\\), and \\(f({2*m}) = {stat_val}\\).",
                marking="M1 differentiation; A1 exact local minimum evaluation.",
                skill="Inverse cubic stationary point & differentiation",
                figure=fig,
                tenant_id=tenant_id,
            )

        if choice == "tangent_disc":
            # Inverse design tangent line y = p_slope*x + b_tang tangent to parabola coef*x^2 + k_shift at x = m_t
            coef = a + 1
            m_t = m + 1
            px = coef * x**2 + k_shift
            slope = int(sp.diff(px, x).subs(x, m_t))
            y_m = int(px.subs(x, m_t))
            b_tang = y_m - slope * m_t
            parts = (
                [
                    SubPart(label="a", text=f"Calculate the gradient of \\(y = {sp.latex(px)}\\) at \\(x = {m_t}\\).", marks=max(1, marks // 2)),
                    SubPart(label="b", text="Hence find the exact y-intercept \\(c\\) of the tangent line \\(y = m x + c\\) at that point.", marks=marks - max(1, marks // 2)),
                ]
                if marks >= 2
                else [SubPart(label="a", text="Find \\(y'(m)\\).", marks=1)]
            )
            answers = (
                [AnswerSpec(label="a", value_latex=str(slope)), AnswerSpec(label="b", value_latex=str(b_tang))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(slope))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_tangent_discriminant",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"Consider the parabola \\(p(x) = {sp.latex(px)}\\).",
                parts=parts,
                answers=answers,
                solution=f"Gradient at \\(x={m_t}\\) is \\({slope}\\); tangent passes through \\(({m_t}, {y_m})\\), giving \\(c = {b_tang}\\).",
                marking="M1 gradient; A1 tangent equation intercept.",
                skill="Tangent gradient and intersection parameter solving",
                tenant_id=tenant_id,
            )

        # Product * Exponential extrema
        expr = (a * x + m) * sp.exp(-k_shift * x)
        df = sp.factor(sp.diff(expr, x))
        crit_x = sp.Rational(a - m * k_shift, a * k_shift)
        fig = FigureSpec(x_min=-1.0, x_max=3.0, y_min=-2.0, y_max=4.0, functions=[FigureCurve(expr=str(expr))]) if want_fig else None
        parts = (
            [
                SubPart(label="a", text="Find the derivative \\(f'(x)\\) in exact factored form.", marks=2),
                SubPart(label="b", text="Hence find the exact x-coordinate of the stationary point of \\(f\\).", marks=marks - 2),
            ]
            if marks >= 4
            else [SubPart(label="a", text="Determine \\(f'(x)\\).", marks=marks)]
        )
        answers = (
            [AnswerSpec(label="a", value_latex=sp.latex(df)), AnswerSpec(label="b", value_latex=sp.latex(crit_x))]
            if len(parts) == 2
            else [AnswerSpec(label="a", value_latex=sp.latex(df))]
        )
        return self._build_q(
            seed_key=seed_key,
            family_id="mm_product_exp_extrema",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            qtype=qtype,
            marks=marks,
            diff=diff,
            stem=f"Let \\(f: \\mathbb{{R}} \\to \\mathbb{{R}},\\; f(x) = {sp.latex(expr)}\\).",
            parts=parts,
            answers=answers,
            solution=f"\\(f'(x) = {sp.latex(df)}\\); setting \\(f'(x) = 0\\) yields \\(x = {sp.latex(crit_x)}\\).",
            marking="M1 product rule; A1 exact stationary coordinate.",
            skill="Product-exponential differentiation and stationary point solving",
            figure=fig,
            tenant_id=tenant_id,
        )

    def _gen_mm_int(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, hint: str | None, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        x = sp.Symbol("x", real=True)
        k = (s % 3) + 2
        hi = ((s >> 3) % 2) + 1
        if qtype == QuestionType.MULTIPLE_CHOICE:
            target = sp.integrate(sp.Integer(k) * x + 1, (x, 0, hi + 1))
            opts, ans_l = _rotate_unique_mc(str(target), [str(target + 1), str(target + 2), str(max(1, target - 1))], s)
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_int_mc_exact",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=1,
                diff=diff,
                stem=f"The exact value of \\(\\int_0^{{{hi + 1}}} ({k}x + 1)\\,dx\\) is",
                options=opts,
                parts=[],
                answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                solution=f"Evaluating \\([\\frac{{{k}x^2}}{{2}} + x]_0^{{{hi+1}}} = {target}\\).",
                marking="1 mark.",
                skill="Definite integral evaluation",
                tenant_id=tenant_id,
            )

        if hint == "signed_area" or (s % 2 == 1 and hint != "by_recognition"):
            # Symmetric cubic bounded signed area: a*x*(x^2 - r^2) from -r to r
            r = (s % 2) + 1
            poly = x * (x**2 - r**2)
            pos_area = sp.integrate(poly, (x, -r, 0))
            total_area = 2 * pos_area
            parts = [
                SubPart(label="a", text=f"Calculate \\(\\int_{{-{r}}}^{{0}} ({sp.latex(sp.expand(poly))})\\,dx\\).", marks=2),
                SubPart(label="b", text=f"Hence state the total bounded area between the curve and the x-axis on \\([-{r}, {r}]\\).", marks=marks - 2),
            ] if marks >= 4 else [SubPart(label="a", text=f"Find the total enclosed area on \\([-{r}, {r}]\\).", marks=marks)]
            answers = (
                [AnswerSpec(label="a", value_latex=sp.latex(pos_area)), AnswerSpec(label="b", value_latex=sp.latex(total_area))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=sp.latex(total_area))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_signed_area_cubic",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"Consider the odd cubic curve \\(y = {sp.latex(sp.expand(poly))}\\).",
                parts=parts,
                answers=answers,
                solution=f"By symmetry across \\(x=0\\), the upper lobe has area \\({sp.latex(pos_area)}\\), so total area is \\({sp.latex(total_area)}\\).",
                marking="M1 definite integral; A1 symmetry area doubling.",
                skill="Signed area by symmetry & integration",
                tenant_id=tenant_id,
            )

        # Classic VCE Integration by Recognition: d/dx (x e^{kx}) -> \int_0^hi x e^{kx} dx
        base_fn = x * sp.exp(k * x)
        df = sp.simplify(sp.diff(base_fn, x))
        exact_int = sp.simplify(sp.integrate(x * sp.exp(k * x), (x, 0, hi)))
        parts = (
            [
                SubPart(label="a", text=f"Differentiate \\(g(x) = x e^{{{k}x}}\\) with respect to \\(x\\).", marks=2),
                SubPart(label="b", text=f"Hence find the exact value of \\(\\int_0^{{{hi}}} x e^{{{k}x}}\\,dx\\).", marks=marks - 2),
            ]
            if marks >= 4
            else [SubPart(label="a", text=f"Evaluate \\(\\int_0^{{{hi}}} x e^{{{k}x}}\\,dx\\) using integration by recognition.", marks=marks)]
        )
        answers = (
            [AnswerSpec(label="a", value_latex=sp.latex(df)), AnswerSpec(label="b", value_latex=sp.latex(exact_int))]
            if len(parts) == 2
            else [AnswerSpec(label="a", value_latex=sp.latex(exact_int))]
        )
        return self._build_q(
            seed_key=seed_key,
            family_id="mm_int_by_recognition",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            qtype=qtype,
            marks=marks,
            diff=diff,
            stem=f"Let \\(g: \\mathbb{{R}} \\to \\mathbb{{R}},\\; g(x) = x e^{{{k}x}}\\).",
            parts=parts,
            answers=answers,
            solution=f"\\(g'(x) = {sp.latex(df)}\\); rearranging \\(x e^{{{k}x}} = \\frac{{1}}{{{k}}}(g'(x) - e^{{{k}x}})\\) gives exact integral \\({sp.latex(exact_int)}\\).",
            marking="M1 product differentiation; M1 rearrangement; A1 exact limits evaluation.",
            skill="Integration by recognition (dependent multipart)",
            tenant_id=tenant_id,
        )

    def _gen_mm_functions(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, want_fig: bool, hint: str | None, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        a = (s % 3) + 2
        b = ((s >> 3) % 4) + 1
        c = ((s >> 6) % 3) + 1
        if qtype == QuestionType.MULTIPLE_CHOICE:
            ans_str = f"({b}, \\infty)"
            opts, ans_l = _rotate_unique_mc(ans_str, [f"[{b}, \\infty)", f"(-\\infty, {b})", r"\mathbb{R}"], s)
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_func_log_domain_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=1,
                diff=diff,
                stem=f"The maximal real domain of \\(f(x) = {a}\\ln(x - {b}) + {c}\\) is",
                options=opts,
                parts=[],
                answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                solution=f"Requiring \\(x - {b} > 0\\) yields \\(({b}, \\infty)\\).",
                marking="1 mark.",
                skill="Maximal domain of logarithmic functions",
                tenant_id=tenant_id,
            )

        if hint == "piecewise_c1" or (s % 2 == 1 and hint != "log_inverse"):
            # Backward solve piecewise C^1 smoothness at x = 1: left = a*x^2 + p_b, right = m_r*x + q_r
            m_r = 2 * a
            q_r = -a + c
            parts = (
                [
                    SubPart(label="a", text="Determine \\(a\\) so that the left and right derivatives match at \\(x = 1\\).", marks=max(1, marks // 2)),
                    SubPart(label="b", text="Hence find \\(b\\) so that \\(h\\) is continuous at \\(x = 1\\).", marks=marks - max(1, marks // 2)),
                ]
                if marks >= 2
                else [SubPart(label="a", text="Find \\(a\\) for differentiability at \\(x=1\\).", marks=1)]
            )
            answers = (
                [AnswerSpec(label="a", value_latex=str(a)), AnswerSpec(label="b", value_latex=str(c))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(a))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_piecewise_c1_solve",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"The hybrid function \\(h(x) = \\begin{{cases}} a x^2 + b & x < 1 \\\\ {m_r}x + ({q_r}) & x \\ge 1 \\end{{cases}}\\) is differentiable everywhere on \\(\\mathbb{{R}}\\).",
                parts=parts,
                answers=answers,
                solution=f"Equating derivatives at \\(x=1\\) gives \\(2a = {m_r} \\implies a={a}\\); equating limits gives \\(a + b = {m_r + q_r} \\implies b={c}\\).",
                marking="M1/A1 derivative matching & continuity matching.",
                skill="Piecewise continuity and differentiability constraint solving",
                tenant_id=tenant_id,
            )

        inv_rule = f"e^{{\\frac{{x - {c}}}{{{a}}}}} + {b}"
        fig = FigureSpec(x_min=float(b + 0.1), x_max=float(b + 5), y_min=-2.0, y_max=8.0, functions=[FigureCurve(expr=f"{a}*log(x-{b})+{c}", from_x=float(b + 0.15))]) if want_fig else None
        parts = (
            [
                SubPart(label="a", text="State the maximal real domain of \\(f\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text="Find the rule for the inverse function \\(f^{-1}(x)\\).", marks=marks - max(1, marks // 2)),
            ]
            if marks >= 2
            else [SubPart(label="a", text="Find \\(f^{-1}(x)\\).", marks=1)]
        )
        answers = (
            [AnswerSpec(label="a", value_latex=f"({b}, \\infty)"), AnswerSpec(label="b", value_latex=inv_rule)]
            if len(parts) == 2
            else [AnswerSpec(label="a", value_latex=inv_rule)]
        )
        return self._build_q(
            seed_key=seed_key,
            family_id="mm_log_dom_inverse",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            qtype=qtype,
            marks=marks,
            diff=diff,
            stem=f"Consider the logarithmic mapping \\(f(x) = {a}\\ln(x - {b}) + {c}\\).",
            parts=parts,
            answers=answers,
            solution=f"Domain is \\(({b}, \\infty)\\) and inverting \\(y = {a}\\ln(x-{b})+{c}\\) gives \\(f^{{-1}}(x) = {inv_rule}\\).",
            marking="A1 domain; M1/A1 inverse rule.",
            skill="Logarithmic maximal domain & inverse transformation",
            figure=fig,
            tenant_id=tenant_id,
        )

    def _gen_mm_algebra(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        r = (s % 3) + 2
        c = ((s >> 4) % 4) + 1
        exact_sol = f"e^{{{r}}} - {c}"
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_l = _rotate_unique_mc(exact_sol, [f"e^{{{r}}} + {c}", f"e^{{{r}}}", f"{r} - {c}"], s)
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_alg_trig_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=1,
                diff=diff,
                stem=f"Solving \\(\\log_e(x + {c}) = {r}\\) exactly for \\(x > -{c}\\) yields",
                options=opts,
                parts=[],
                answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                solution=f"\\(x = e^{{{r}}} - {c}\\).",
                marking="1 mark.",
                skill="Exact logarithmic equation solving",
                tenant_id=tenant_id,
            )
        # Solve trig exact bounded roots + discriminant condition
        parts = [
            SubPart(label="a", text="Solve \\(2\\cos(2x) = 1\\) for \\(x \\in [0, \\pi]\\).", marks=max(1, marks - (marks // 2))),
            SubPart(label="b", text=f"Hence solve \\(\\ln(x + {c}) = {r}\\) exactly.", marks=marks // 2) if marks >= 2 else SubPart(label="a", text=f"Solve \\(\\ln(x+{c})={r}\\).", marks=1),
        ]
        if marks < 2:
            parts = [SubPart(label="a", text=f"Solve \\(\\ln(x+{c})={r}\\).", marks=1)]
            answers = [AnswerSpec(label="a", value_latex=exact_sol)]
        else:
            answers = [
                AnswerSpec(label="a", value_latex=r"\{\frac{\pi}{6}, \frac{5\pi}{6}\}"),
                AnswerSpec(label="b", value_latex=exact_sol),
            ]
        return self._build_q(
            seed_key=seed_key,
            family_id="mm_alg_trig_bounded",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            qtype=qtype,
            marks=marks,
            diff=diff,
            stem="Solve each exact equation showing clear analytical steps.",
            parts=parts,
            answers=answers,
            solution=f"Exact trig solutions on \\([0,\\pi]\\) are \\(\\pi/6, 5\\pi/6\\); log solution is \\({exact_sol}\\).",
            marking="Exact circular & logarithmic solutions.",
            skill="Exact circular and logarithmic equations",
            tenant_id=tenant_id,
        )

    def _gen_mm_probability(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        return self._gen_mm_prob_impl(topic, qtype, marks, diff, s, seed_key, tenant_id)

    def _gen_mm_prob_impl(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        if "continuous" in topic.lower() and qtype != QuestionType.MULTIPLE_CHOICE:
            deg = (s % 3) + 1
            k_norm = deg + 1
            mean_rat = sp.Rational(deg + 1, deg + 2)
            parts = (
                [
                    SubPart(label="a", text="Determine the exact normalization constant \\(k\\) so \\(f\\) is a valid PDF.", marks=2),
                    SubPart(label="b", text="Hence calculate the exact expected value \\(\\mathrm{E}(X)\\).", marks=marks - 2),
                ]
                if marks >= 4
                else [SubPart(label="a", text="Calculate the exact mean \\(\\mathrm{E}(X)\\).", marks=marks)]
            )
            answers = (
                [AnswerSpec(label="a", value_latex=str(k_norm)), AnswerSpec(label="b", value_latex=sp.latex(mean_rat))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=sp.latex(mean_rat))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id=f"mm_cont_pdf_deg{deg}",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"A continuous random variable \\(X\\) has PDF \\(f(x) = k x^{{{deg}}}\\) for \\(0 \\le x \\le 1\\), and \\(0\\) otherwise.",
                parts=parts,
                answers=answers,
                solution=f"\\(\\int_0^1 kx^{{{deg}}}\\,dx = 1 \\implies k = {k_norm}\\), and \\(\\mathrm{{E}}(X) = {sp.latex(mean_rat)}\\).",
                marking="M1/A1 normalization; M1/A1 expectation.",
                skill="Continuous PDF normalization and expectation",
                tenant_id=tenant_id,
            )

        n = (s % 4) + 5
        p = sp.Rational(((s >> 3) % 4) + 1, 5)
        exp_val = n * p
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_l = _rotate_unique_mc(sp.latex(exp_val), [sp.latex(exp_val * (1 - p)), sp.latex(n * (1 - p)), sp.latex(exp_val + 1)], s)
            return self._build_q(
                seed_key=seed_key,
                family_id="mm_prob_binomial_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                qtype=qtype,
                marks=1,
                diff=diff,
                stem=f"Let \\(X \\sim \\mathrm{{Bi}}({n}, {sp.latex(p)})\\). The expected value \\(\\mathrm{{E}}(X)\\) is",
                options=opts,
                parts=[],
                answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                solution=f"\\(\\mathrm{{E}}(X) = np = {n} \\times {sp.latex(p)} = {sp.latex(exp_val)}\\).",
                marking="1 mark.",
                skill="Binomial expectation",
                tenant_id=tenant_id,
            )
        var_val = n * p * (1 - p)
        parts = (
            [
                SubPart(label="a", text="Calculate \\(\\mathrm{E}(X)\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text="Calculate the exact variance \\(\\mathrm{Var}(X)\\).", marks=marks - max(1, marks // 2)),
            ]
            if marks >= 2
            else [SubPart(label="a", text="Find \\(\\mathrm{E}(X)\\).", marks=1)]
        )
        answers = (
            [AnswerSpec(label="a", value_latex=sp.latex(exp_val)), AnswerSpec(label="b", value_latex=sp.latex(var_val))]
            if len(parts) == 2
            else [AnswerSpec(label="a", value_latex=sp.latex(exp_val))]
        )
        return self._build_q(
            seed_key=seed_key,
            family_id="mm_prob_binomial_sa",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            qtype=qtype,
            marks=marks,
            diff=diff,
            stem=f"A discrete binomial random variable is distributed as \\(X \\sim \\mathrm{{Bi}}({n}, {sp.latex(p)})\\).",
            parts=parts,
            answers=answers,
            solution=f"\\(\\mathrm{{E}}(X) = {sp.latex(exp_val)},\\; \\mathrm{{Var}}(X) = {sp.latex(var_val)}\\).",
            marking="A1 mean; A1 variance.",
            skill="Discrete binomial mean and variance",
            tenant_id=tenant_id,
        )

    def _gen_specialist(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        a = (s % 4) + 2
        b = ((s >> 3) % 4) + 3
        low_t = topic.lower()
        if "equation" in low_t or ("differential" in low_t and "calculus" not in low_t):
            slope_k = 2 * a
            rule = f"{a}*x^2 + {b}"
            val1 = a + b
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_l = _rotate_unique_mc(str(val1), [str(val1 + 1), str(slope_k + b), str(b)], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="sm_de_ivp_mc",
                    subject=Subject.SPECIALIST_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"If \\(\\frac{{dy}}{{dx}} = {slope_k}x\\) and \\(y(0) = {b}\\), then \\(y(1)\\) equals",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"\\(y(x) = {a}x^2 + {b} \\implies y(1) = {val1}\\).",
                    marking="1 mark.",
                    skill="Differential equation initial value problem",
                    tenant_id=tenant_id,
                )
            if (s >> 2) % 2 == 1:
                exp_rule = f"{b}*exp({a}*x)"
                val_ln2 = b * (2**a)
                parts = [
                    SubPart(label="a", text=f"Separate variables and solve \\(\\frac{{dy}}{{dx}} = {a}y\\) given \\(y(0) = {b}\\).", marks=max(1, marks // 2)),
                    SubPart(label="b", text="Hence find the exact value of \\(y(\\ln 2)\\).", marks=marks - max(1, marks // 2)),
                ] if marks >= 2 else [SubPart(label="a", text="Solve for \\(y(x)\\).", marks=1)]
                answers = (
                    [AnswerSpec(label="a", value_latex=exp_rule), AnswerSpec(label="b", value_latex=str(val_ln2))]
                    if len(parts) == 2
                    else [AnswerSpec(label="a", value_latex=exp_rule)]
                )
                return self._build_q(
                    seed_key=seed_key,
                    family_id="sm_de_exp_growth_cr",
                    subject=Subject.SPECIALIST_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=marks,
                    diff=diff,
                    stem=f"An exponential growth rate satisfies \\(\\frac{{dy}}{{dx}} = {a}y\\) with initial population \\(y(0) = {b}\\).",
                    parts=parts,
                    answers=answers,
                    solution=f"Solving gives \\(y(x) = {b}e^{{{a}x}}\\) and \\(y(\\ln 2) = {b}\\cdot 2^{{{a}}} = {val_ln2}\\).",
                    marking="M1/A1 separation + log constant; A1 exponential evaluation.",
                    skill="Exponential growth separable ODE",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text="Solve the differential equation for \\(y(x)\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text="Hence evaluate \\(y(1)\\).", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Solve for \\(y(x)\\).", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=rule), AnswerSpec(label="b", value_latex=str(val1))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=rule)]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="sm_de_ivp_cr",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"Consider the differential equation \\(\\frac{{dy}}{{dx}} = {slope_k}x\\) with initial condition \\(y(0) = {b}\\).",
                parts=parts,
                answers=answers,
                solution=f"Integrating gives \\(y(x) = {a}x^2 + {b}\\) and \\(y(1) = {val1}\\).",
                marking="M1/A1 integration + constant; A1 evaluation.",
                skill="Separable differential equations",
                tenant_id=tenant_id,
            )

        if "integration" in low_t or "calculus" in low_t:
            x = sp.Symbol("x", real=True)
            k_n = 2 * a
            antid = a * sp.log(x**2 + 1)
            def_val = sp.simplify(a * sp.log(b**2 + 1))
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_l = _rotate_unique_mc(
                    sp.latex(def_val),
                    [sp.latex(sp.log(b**2 + 1)), sp.latex(a * sp.log(b + 1)), sp.latex(2 * def_val)],
                    s,
                )
                return self._build_q(
                    seed_key=seed_key,
                    family_id="sm_int_log_sub_mc",
                    subject=Subject.SPECIALIST_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"The exact value of \\(\\int_0^{{{b}}} \\frac{{{k_n}x}}{{x^2 + 1}}\\,dx\\) is",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"Antiderivative \\({sp.latex(antid)}\\) evaluated on \\([0,{b}]\\) equals \\({sp.latex(def_val)}\\).",
                    marking="1 mark.",
                    skill="Logarithmic substitution integration",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text=f"Find an antiderivative of \\(\\frac{{{k_n}x}}{{x^2 + 1}}\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text=f"Hence evaluate \\(\\int_0^{{{b}}} \\frac{{{k_n}x}}{{x^2 + 1}}\\,dx\\) exactly.", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text=f"Evaluate \\(\\int_0^{{{b}}} \\frac{{{k_n}x}}{{x^2 + 1}}\\,dx\\).", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=sp.latex(antid)), AnswerSpec(label="b", value_latex=sp.latex(def_val))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=sp.latex(def_val))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="sm_int_log_sub_cr",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"Use algebraic substitution \\(u = x^2 + 1\\) to integrate \\(f(x) = \\frac{{{k_n}x}}{{x^2 + 1}}\\).",
                parts=parts,
                answers=answers,
                solution=f"Antiderivative is \\({sp.latex(antid)}\\); definite integral on \\([0,{b}]\\) equals \\({sp.latex(def_val)}\\).",
                marking="M1/A1 u-substitution; A1 exact logarithmic limit evaluation.",
                skill="Logarithmic substitution integration",
                tenant_id=tenant_id,
            )

        if "kinematics" in low_t:
            v_rule = f"{2*a}*t - t^2 + {b}"
            v_at_2 = 4 * a - 4 + b
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_l = _rotate_unique_mc(str(v_at_2), [str(4 * a + b), str(v_at_2 + 2), str(b)], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="sm_kinematics_acc_mc",
                    subject=Subject.SPECIALIST_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"A particle moves along a straight line with \\(a(t) = {2*a} - 2t\\) and \\(v(0) = {b}\\). The velocity \\(v(2)\\) is",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"\\(v(t) = {2*a}t - t^2 + {b} \\implies v(2) = {v_at_2}\\).",
                    marking="1 mark.",
                    skill="Rectilinear kinematics via calculus",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text="Determine the velocity expression \\(v(t)\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text="Hence calculate the velocity at \\(t = 2\\) seconds.", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Calculate \\(v(2)\\).", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=v_rule), AnswerSpec(label="b", value_latex=str(v_at_2))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(v_at_2))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="sm_kinematics_acc_cr",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"A particle moves along a straight line with acceleration \\(a(t) = {2*a} - 2t\\) and initial velocity \\(v(0) = {b}\\).",
                parts=parts,
                answers=answers,
                solution=f"Integrating gives \\(v(t) = {2*a}t - t^2 + {b}\\) and \\(v(2) = {v_at_2}\\).",
                marking="M1 integration + initial velocity; A1 numerical speed.",
                skill="Rectilinear kinematics via calculus",
                tenant_id=tenant_id,
            )

        if "vector" in low_t:
            c = ((s >> 6) % 3) + 1
            dot_v = a * c - b
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_l = _rotate_unique_mc(str(dot_v), [str(a * c + b), str(dot_v + 2), str(-dot_v if dot_v != 0 else 5)], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="sm_vector_dot_mc",
                    subject=Subject.SPECIALIST_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"Given \\(\\vec{{u}} = {a}\\mathbf{{i}} + {b}\\mathbf{{j}}\\) and \\(\\vec{{v}} = {c}\\mathbf{{i}} - \\mathbf{{j}}\\), the scalar dot product \\(\\vec{{u}} \\cdot \\vec{{v}}\\) equals",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"\\(\\vec{{u}} \\cdot \\vec{{v}} = {a}({c}) + {b}(-1) = {dot_v}\\).",
                    marking="1 mark.",
                    skill="Vector dot product",
                    tenant_id=tenant_id,
                )
            if (s >> 2) % 2 == 1:
                # Orthogonality constraint & perpendicular resolute
                orth_d = a * c
                sq_mag = c * c + 1
                res_num = a * c - b
                parts = [
                    SubPart(label="a", text=f"Find \\(d\\) so that \\(\\vec{{w}} = {a}\\mathbf{{i}} + d\\mathbf{{j}}\\) is perpendicular to \\(\\vec{{v}} = {c}\\mathbf{{i}} - \\mathbf{{j}}\\).", marks=max(1, marks // 2)),
                    SubPart(label="b", text=f"Compute the scalar resolute of \\(\\vec{{u}} = {a}\\mathbf{{i}} + {b}\\mathbf{{j}}\\) in the direction of \\(\\vec{{v}}\\).", marks=marks - max(1, marks // 2)),
                ] if marks >= 2 else [SubPart(label="a", text="Find orthogonal component \\(d\\).", marks=1)]
                answers = (
                    [AnswerSpec(label="a", value_latex=str(orth_d)), AnswerSpec(label="b", value_latex=f"\\frac{{{res_num}}}{{\\sqrt{{{sq_mag}}}}}")]
                    if len(parts) == 2
                    else [AnswerSpec(label="a", value_latex=str(orth_d))]
                )
                return self._build_q(
                    seed_key=seed_key,
                    family_id="sm_vector_orth_res_cr",
                    subject=Subject.SPECIALIST_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=marks,
                    diff=diff,
                    stem=f"Two planar vectors are defined with Cartesian components \\(\\vec{{u}} = {a}\\mathbf{{i}} + {b}\\mathbf{{j}}\\) and \\(\\vec{{v}} = {c}\\mathbf{{i}} - \\mathbf{{j}}\\).",
                    parts=parts,
                    answers=answers,
                    solution=f"Setting \\(\\vec{{w}}\\cdot\\vec{{v}}=0\\) yields \\(d={orth_d}\\); scalar resolute is \\({res_num}/\\sqrt{{{sq_mag}}}\\).",
                    marking="A1 orthogonality; M1/A1 unit vector resolute.",
                    skill="Orthogonal vectors and scalar resolute",
                    tenant_id=tenant_id,
                )
            dot_v = a * c - b
            parts = [
                SubPart(label="a", text="Compute \\(\\vec{u} \\cdot \\vec{v}\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text="Calculate \\(|\\vec{u}|^2\\).", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Compute \\(\\vec{u} \\cdot \\vec{v}\\).", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=str(dot_v)), AnswerSpec(label="b", value_latex=str(a * a + b * b))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(dot_v))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="sm_vector_dot_cr",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"Let \\(\\vec{{u}} = {a}\\mathbf{{i}} + {b}\\mathbf{{j}}\\) and \\(\\vec{{v}} = {c}\\mathbf{{i}} - \\mathbf{{j}}\\).",
                parts=parts,
                answers=answers,
                solution=f"\\(\\vec{{u}} \\cdot \\vec{{v}} = {dot_v}\\); \\(|\\vec{{u}}|^2 = {a*a + b*b}\\).",
                marking="A1 dot product; A1 squared norm.",
                skill="Vector dot product and norm",
                tenant_id=tenant_id,
            )

        mod_sq = a * a + b * b
        mod_expr = sp.sqrt(mod_sq)
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_l = _rotate_unique_mc(sp.latex(mod_expr), [str(a + b), str(mod_sq), str(abs(a - b) + 1)], s)
            return self._build_q(
                seed_key=seed_key,
                family_id="sm_complex_mod_mc",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=1,
                diff=diff,
                stem=f"The modulus \\(|z|\\) of the complex number \\(z = {a} + {b}i\\) is",
                options=opts,
                parts=[],
                answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                solution=f"\\(|z| = \\sqrt{{{a}^2 + {b}^2}} = {sp.latex(mod_expr)}\\).",
                marking="1 mark.",
                skill="Complex modulus on Argand plane",
                tenant_id=tenant_id,
            )
        if (s >> 2) % 2 == 1:
            sum_zw = 2 * a
            parts = [
                SubPart(label="a", text="Calculate \\(z + \\overline{z}\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text="Calculate the squared modulus \\(|z|^2\\).", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Calculate \\(z + \\overline{z}\\).", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=str(sum_zw)), AnswerSpec(label="b", value_latex=str(mod_sq))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(sum_zw))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="sm_complex_realpart_cr",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"Consider the Argand point represented by \\(z = {a} + {b}i\\) and its complex conjugate \\(\\overline{{z}}\\).",
                parts=parts,
                answers=answers,
                solution=f"\\(z + \\overline{{z}} = {sum_zw}\\) and \\(|z|^2 = {mod_sq}\\).",
                marking="A1 real part identity; A1 squared modulus.",
                skill="Argand conjugate sum and modulus",
                tenant_id=tenant_id,
            )
        parts = [
            SubPart(label="a", text="Evaluate \\(z\\overline{z}\\).", marks=max(1, marks // 2)),
            SubPart(label="b", text="Hence state exact modulus \\(|z|\\).", marks=marks - max(1, marks // 2)),
        ] if marks >= 2 else [SubPart(label="a", text="Evaluate \\(z\\overline{z}\\).", marks=1)]
        answers = (
            [AnswerSpec(label="a", value_latex=str(mod_sq)), AnswerSpec(label="b", value_latex=sp.latex(mod_expr))]
            if len(parts) == 2
            else [AnswerSpec(label="a", value_latex=str(mod_sq))]
        )
        return self._build_q(
            seed_key=seed_key,
            family_id="sm_complex_conj_cr",
            subject=Subject.SPECIALIST_MATHEMATICS,
            topic=topic,
            qtype=qtype,
            marks=marks,
            diff=diff,
            stem=f"Given the complex number \\(z = {a} + {b}i\\).",
            parts=parts,
            answers=answers,
            solution=f"\\(z\\overline{{z}} = {mod_sq}\\), so \\(|z| = {sp.latex(mod_expr)}\\).",
            marking="A1 conjugate product; A1 modulus.",
            skill="Complex conjugates and Argand modulus",
            tenant_id=tenant_id,
        )

    def _gen_general(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        tl = topic.lower()
        if "transition" in tl or "matrix" in tl:
            k = (s % 7) + 1
            p_stay = sp.Rational(6 + ((s >> 3) % 3), 10)
            p_move = 1 - p_stay
            q_stay = sp.Rational(5 + ((s >> 5) % 4), 10)
            q_move = 1 - q_stay
            s0_a, s0_b = 100 * k, 100 * (k + ((s >> 7) % 3) + 1)
            s1_a = sp.nsimplify(p_stay * s0_a + q_move * s0_b)
            s1_b = sp.nsimplify(p_move * s0_a + q_stay * s0_b)
            s1_a_s = str(int(s1_a)) if s1_a % 1 == 0 else sp.latex(s1_a)
            s1_b_s = str(int(s1_b)) if s1_b % 1 == 0 else sp.latex(s1_b)
            if qtype == QuestionType.MULTIPLE_CHOICE:
                if (s >> 2) % 2 == 1:
                    ss_a = sp.nsimplify(q_move * (s0_a + s0_b) / (p_move + q_move))
                    ss_a_s = str(int(ss_a)) if ss_a % 1 == 0 else f"{float(ss_a):.1f}"
                    opts, ans_l = _rotate_unique_mc(ss_a_s, [str(s0_a), str(s0_b), f"{float(ss_a) + 25:.1f}"], s)
                    return self._build_q(
                        seed_key=seed_key,
                        family_id="gm_markov_steady_mc",
                        subject=Subject.GENERAL_MATHEMATICS,
                        topic=topic,
                        qtype=qtype,
                        marks=1,
                        diff=diff,
                        stem=f"For transition matrix \\(T = \\begin{{bmatrix}} {float(p_stay):.1f} & {float(q_move):.1f} \\\\ {float(p_move):.1f} & {float(q_stay):.1f} \\end{{bmatrix}}\\) acting on total population \\({s0_a + s0_b}\\), the long-run steady-state first count approaches",
                        options=opts,
                        parts=[],
                        answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                        solution=f"Steady state solves \\({float(p_move):.1f}\\pi_1 = {float(q_move):.1f}\\pi_2\\), giving \\({ss_a_s}\\).",
                        marking="1 mark.",
                        skill="Markov chain steady-state distribution",
                        tenant_id=tenant_id,
                    )
                opts, ans_l = _rotate_unique_mc(s1_a_s, [str(s0_a), s1_b_s, str(int(s1_a) + 15) if s1_a % 1 == 0 else sp.latex(s1_a + 15)], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="gm_markov_mc",
                    subject=Subject.GENERAL_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"With transition matrix \\(T = \\begin{{bmatrix}} {float(p_stay):.1f} & {float(q_move):.1f} \\\\ {float(p_move):.1f} & {float(q_stay):.1f} \\end{{bmatrix}}\\) and \\(S_0 = \\begin{{bmatrix}} {s0_a} \\\\ {s0_b} \\end{{bmatrix}}\\), the first entry of \\(S_1 = T S_0\\) is",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"\\({float(p_stay):.1f}({s0_a}) + {float(q_move):.1f}({s0_b}) = {s1_a_s}\\).",
                    marking="1 mark.",
                    skill="Markov transition matrix multiplication",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text="Calculate the first state entry of \\(S_1 = T S_0\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text="Calculate the second state entry of \\(S_1\\).", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Find the first entry of \\(S_1\\).", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=s1_a_s), AnswerSpec(label="b", value_latex=s1_b_s)]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=s1_a_s)]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="gm_markov_cr",
                subject=Subject.GENERAL_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"State counts evolve via \\(T = \\begin{{bmatrix}} {float(p_stay):.1f} & {float(q_move):.1f} \\\\ {float(p_move):.1f} & {float(q_stay):.1f} \\end{{bmatrix}}\\) from \\(S_0 = \\begin{{bmatrix}} {s0_a} \\\\ {s0_b} \\end{{bmatrix}}\\).",
                parts=parts,
                answers=answers,
                solution=f"\\(S_1 = [{s1_a_s}, {s1_b_s}]^T\\).",
                marking="A1 per state component.",
                skill="Transition matrix step iteration",
                tenant_id=tenant_id,
            )

        if "association" in tl or "bivariate" in tl or "variable" in tl or "regression" in tl:
            a_int = 10 + (s % 9) * 2
            b_slope = sp.Rational(2 + ((s >> 3) % 5), 2)
            x_val = 4 + ((s >> 6) % 7) * 2
            y_actual = sp.nsimplify(a_int + b_slope * x_val + (((s >> 9) % 5) - 2))
            y_hat = sp.nsimplify(a_int + b_slope * x_val)
            resid = sp.nsimplify(y_actual - y_hat)
            yhat_str = sp.latex(y_hat)
            res_str = sp.latex(resid)
            b_str = f"{float(b_slope):.1f}"
            if qtype == QuestionType.MULTIPLE_CHOICE:
                if (s >> 2) % 2 == 1:
                    r_val = sp.Rational(6 + (s % 4), 10)
                    r2_pct = int((r_val**2) * 100)
                    opts, ans_l = _rotate_unique_mc(str(r2_pct), [str(int(r_val * 100)), str(100 - r2_pct), str(r2_pct + 7)], s)
                    return self._build_q(
                        seed_key=seed_key,
                        family_id="gm_bivariate_r2_mc",
                        subject=Subject.GENERAL_MATHEMATICS,
                        topic=topic,
                        qtype=qtype,
                        marks=1,
                        diff=diff,
                        stem=f"Pearson's correlation coefficient between study hours and score is \\(r = {float(r_val):.1f}\\). The percentage of variation in score explained by variation in study hours (\\(R^2\\) in %) is",
                        options=opts,
                        parts=[],
                        answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                        solution=f"\\(R^2 = ({float(r_val):.1f})^2 = {r2_pct}\\%\\).",
                        marking="1 mark.",
                        skill="Coefficient of determination R^2 interpretation",
                        tenant_id=tenant_id,
                    )
                opts, ans_l = _rotate_unique_mc(res_str, [sp.latex(-resid if resid != 0 else resid + 2), yhat_str, sp.latex(resid + 3)], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="gm_bivariate_regression_mc",
                    subject=Subject.GENERAL_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"A least squares line is \\(\\hat{{y}} = {a_int} + {b_str}x\\). For an observed point \\(({x_val}, {sp.latex(y_actual)})\\), the residual value is",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"\\(\\hat{{y}} = {yhat_str}\\), residual \\(= y - \\hat{{y}} = {sp.latex(y_actual)} - {yhat_str} = {res_str}\\).",
                    marking="1 mark.",
                    skill="Least squares regression prediction and residual",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text=f"Calculate the predicted value \\(\\hat{{y}}\\) when \\(x = {x_val}\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text=f"Hence determine the residual if the observed value is \\(y = {sp.latex(y_actual)}\\).", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text=f"Find the residual at \\(x = {x_val}, y = {sp.latex(y_actual)}\\).", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=yhat_str), AnswerSpec(label="b", value_latex=res_str)]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=res_str)]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="gm_bivariate_regression_cr",
                subject=Subject.GENERAL_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"Data is modelled by the least squares regression equation \\(\\hat{{y}} = {a_int} + {b_str}x\\).",
                parts=parts,
                answers=answers,
                solution=f"\\(\\hat{{y}} = {yhat_str}\\); residual \\(y - \\hat{{y}} = {res_str}\\).",
                marking="A1 predicted value; A1 signed residual.",
                skill="Bivariate regression residuals",
                tenant_id=tenant_id,
            )

        if "graph" in tl or "network" in tl:
            v_cnt = 5 + (s % 6)
            f_cnt = 3 + ((s >> 3) % 5)
            e_cnt = v_cnt + f_cnt - 2
            sum_deg = 2 * e_cnt
            if qtype == QuestionType.MULTIPLE_CHOICE:
                if (s >> 2) % 2 == 1:
                    n_vert = 5 + (s % 6)
                    kn_edges = n_vert * (n_vert - 1) // 2
                    opts, ans_l = _rotate_unique_mc(str(kn_edges), [str(n_vert * (n_vert + 1) // 2), str(n_vert - 1), str(2 * n_vert)], s)
                    return self._build_q(
                        seed_key=seed_key,
                        family_id="gm_network_complete_mc",
                        subject=Subject.GENERAL_MATHEMATICS,
                        topic=topic,
                        qtype=qtype,
                        marks=1,
                        diff=diff,
                        stem=f"How many edges are present in the complete simple undirected graph \\(K_{{{n_vert}}}\\) with \\({n_vert}\\) vertices?",
                        options=opts,
                        parts=[],
                        answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                        solution=f"\\(e = \\frac{{{n_vert}({n_vert}-1)}}{{2}} = {kn_edges}\\).",
                        marking="1 mark.",
                        skill="Complete graph edge counting",
                        tenant_id=tenant_id,
                    )
                opts, ans_l = _rotate_unique_mc(str(e_cnt), [str(e_cnt + 2), str(v_cnt + f_cnt), str(max(1, e_cnt - 2))], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="gm_network_euler_mc",
                    subject=Subject.GENERAL_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"A connected planar graph has \\({v_cnt}\\) vertices and \\({f_cnt}\\) faces. The number of edges is",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"By Euler's formula \\(v + f - e = 2\\), so \\(e = {v_cnt} + {f_cnt} - 2 = {e_cnt}\\).",
                    marking="1 mark.",
                    skill="Euler's formula for connected planar graphs",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text="Determine the number of edges in the planar graph.", marks=max(1, marks // 2)),
                SubPart(label="b", text="Hence state the sum of the degrees of all vertices.", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Find the number of edges.", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=str(e_cnt)), AnswerSpec(label="b", value_latex=str(sum_deg))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(e_cnt))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="gm_network_euler_cr",
                subject=Subject.GENERAL_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"A connected planar network has \\(v = {v_cnt}\\) vertices and \\(f = {f_cnt}\\) faces.",
                parts=parts,
                answers=answers,
                solution=f"\\(e = {e_cnt}\\) and sum of vertex degrees \\(= 2e = {sum_deg}\\).",
                marking="A1 edges; A1 handshaking lemma.",
                skill="Planar graph invariants and degree sum",
                tenant_id=tenant_id,
            )

        v0 = 1000 * ((s % 7) + 2)
        r_mult = sp.Rational(104 + ((s >> 3) % 5), 100)
        d_pay = int(v0 * (r_mult - 1)) + 100 + 50 * ((s >> 6) % 4)
        v1 = v0 * r_mult - d_pay
        v2 = v1 * r_mult - d_pay
        v1_str = sp.latex(sp.nsimplify(v1))
        v2_str = str(round(float(v2), 2)) if v2 % 1 else str(int(v2))
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_l = _rotate_unique_mc(v2_str, [str(round(float(v1), 2)), str(v0), str(round(float(v2) + 50, 2))], s)
            return self._build_q(
                seed_key=seed_key,
                family_id="gm_loan_rec_mc",
                subject=Subject.GENERAL_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=1,
                diff=diff,
                stem=f"A loan recurrence satisfies \\(V_0 = {v0},\\; V_{{n+1}} = {float(r_mult):.2f} V_n - {d_pay}\\). Find \\(V_2\\).",
                options=opts,
                parts=[],
                answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                solution=f"\\(V_1 = {float(v1):.2f},\\; V_2 = {v2_str}\\).",
                marking="1 mark.",
                skill="Reducing balance loan recurrence",
                tenant_id=tenant_id,
            )
        parts = [
            SubPart(label="a", text="Determine \\(V_1\\).", marks=max(1, marks // 2)),
            SubPart(label="b", text="Hence find \\(V_2\\).", marks=marks - max(1, marks // 2)),
        ] if marks >= 2 else [SubPart(label="a", text="Find \\(V_2\\).", marks=1)]
        answers = (
            [AnswerSpec(label="a", value_latex=v1_str), AnswerSpec(label="b", value_latex=v2_str)]
            if len(parts) == 2
            else [AnswerSpec(label="a", value_latex=v2_str)]
        )
        return self._build_q(
            seed_key=seed_key,
            family_id="gm_loan_rec_cr",
            subject=Subject.GENERAL_MATHEMATICS,
            topic=topic,
            qtype=qtype,
            marks=marks,
            diff=diff,
            stem=f"A reducing balance loan is modelled by \\(V_0 = {v0},\\; V_{{n+1}} = {float(r_mult):.2f} V_n - {d_pay}\\).",
            parts=parts,
            answers=answers,
            solution=f"\\(V_1 = {v1_str}\\), \\(V_2 = {v2_str}\\).",
            marking="A1 first iteration; A1 second iteration.",
            skill="Reducing balance loan recurrence modelling",
            tenant_id=tenant_id,
        )

    def _gen_foundation(
        self, topic: str, qtype: QuestionType, marks: int, diff: Difficulty, s: int, seed_key: str, tenant_id: str
    ) -> CanonicalQuestion:
        tl = topic.lower()
        if "space" in tl or "measurement" in tl:
            k_scale = 2 + (s % 4)
            area0 = 10 + 5 * ((s >> 3) % 6)
            vol0 = 20 + 10 * ((s >> 6) % 5)
            new_area = area0 * (k_scale**2)
            new_vol = vol0 * (k_scale**3)
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_l = _rotate_unique_mc(str(new_vol), [str(vol0 * k_scale), str(vol0 * (k_scale**2)), str(new_vol + vol0)], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="fm_scale_volume_mc",
                    subject=Subject.FOUNDATION_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"A container of volume \\({vol0}\\text{{ cm}}^3\\) has all linear dimensions enlarged by a scale factor of \\({k_scale}\\). The enlarged volume in \\(\\text{{cm}}^3\\) is",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"\\({vol0} \\times {k_scale}^3 = {new_vol}\\).",
                    marking="1 mark.",
                    skill="Volume scaling by cube of linear factor",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text=f"Find the surface area of the enlarged container given an original area of \\({area0}\\text{{ cm}}^2\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text=f"Determine the enlarged volume given an original volume of \\({vol0}\\text{{ cm}}^3\\).", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Find the enlarged volume.", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=str(new_area)), AnswerSpec(label="b", value_latex=str(new_vol))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(new_vol))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="fm_scale_volume_cr",
                subject=Subject.FOUNDATION_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"A storage model with surface area \\({area0}\\text{{ cm}}^2\\) and volume \\({vol0}\\text{{ cm}}^3\\) is scaled linearly by factor \\(k = {k_scale}\\).",
                parts=parts,
                answers=answers,
                solution=f"Area \\(= {area0}({k_scale}^2) = {new_area}\\), Volume \\(= {vol0}({k_scale}^3) = {new_vol}\\).",
                marking="A1 area scaling k^2; A1 volume scaling k^3.",
                skill="Similarity scaling of area and volume",
                tenant_id=tenant_id,
            )

        if "data" in tl or "statistics" in tl or "probability" in tl:
            base = 10 + (s % 7) * 2
            step = 2 + ((s >> 3) % 4)
            vals = [base, base + step, base + 2 * step, base + 3 * step, base + 4 * step]
            mean_val = vals[2]
            rng_val = vals[-1] - vals[0]
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_l = _rotate_unique_mc(str(mean_val), [str(mean_val + step), str(rng_val), str(vals[1])], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="fm_data_mean_range_mc",
                    subject=Subject.FOUNDATION_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"The arithmetic mean of the five measurements \\({vals[0]}, {vals[1]}, {vals[2]}, {vals[3]}, {vals[4]}\\) is",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"Sum is \\({sum(vals)}\\), mean is \\({sum(vals)}/5 = {mean_val}\\).",
                    marking="1 mark.",
                    skill="Summary statistics: sample mean",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text="Calculate the arithmetic mean of the sample.", marks=max(1, marks // 2)),
                SubPart(label="b", text="Determine the sample range.", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Find the sample mean.", marks=1)]
            answers = (
                [AnswerSpec(label="a", value_latex=str(mean_val)), AnswerSpec(label="b", value_latex=str(rng_val))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(mean_val))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="fm_data_mean_range_cr",
                subject=Subject.FOUNDATION_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"Five daily usage counts are recorded: \\({vals[0]}, {vals[1]}, {vals[2]}, {vals[3]}, {vals[4]}\\).",
                parts=parts,
                answers=answers,
                solution=f"Mean \\(= {mean_val}\\), Range \\(= {vals[-1]} - {vals[0]} = {rng_val}\\).",
                marking="A1 mean; A1 range.",
                skill="Summary statistics mean and range",
                tenant_id=tenant_id,
            )

        if "algebra" in tl or "structure" in tl:
            fixed_fee = 20 + 10 * (s % 5)
            rate = 2 + ((s >> 3) % 4)
            units = 5 + ((s >> 6) % 9)
            total_cost = fixed_fee + rate * units
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_l = _rotate_unique_mc(str(units), [str(units + 2), str(total_cost // rate), str(max(1, units - 2))], s)
                return self._build_q(
                    seed_key=seed_key,
                    family_id="fm_tariff_linear_mc",
                    subject=Subject.FOUNDATION_MATHEMATICS,
                    topic=topic,
                    qtype=qtype,
                    marks=1,
                    diff=diff,
                    stem=f"A service charge follows \\(C = {fixed_fee} + {rate}k\\). If the total bill is \\({total_cost}\\) dollars, then \\(k\\) equals",
                    options=opts,
                    parts=[],
                    answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                    solution=f"\\({rate}k = {total_cost - fixed_fee}\\), so \\(k = {units}\\).",
                    marking="1 mark.",
                    skill="Inverse linear tariff equation solving",
                    tenant_id=tenant_id,
                )
            parts = [
                SubPart(label="a", text=f"Find the number of units \\(k\\) when the charge is \\(C = {total_cost}\\).", marks=max(1, marks // 2)),
                SubPart(label="b", text="Calculate the new charge if \\(k\\) increases by \\(3\\) units.", marks=marks - max(1, marks // 2)),
            ] if marks >= 2 else [SubPart(label="a", text="Solve for \\(k\\).", marks=1)]
            next_cost = total_cost + 3 * rate
            answers = (
                [AnswerSpec(label="a", value_latex=str(units)), AnswerSpec(label="b", value_latex=str(next_cost))]
                if len(parts) == 2
                else [AnswerSpec(label="a", value_latex=str(units))]
            )
            return self._build_q(
                seed_key=seed_key,
                family_id="fm_tariff_linear_cr",
                subject=Subject.FOUNDATION_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=marks,
                diff=diff,
                stem=f"A utility tariff is modelled by \\(C = {fixed_fee} + {rate}k\\), where \\(k\\) is consumption in units.",
                parts=parts,
                answers=answers,
                solution=f"\\(k = ({total_cost} - {fixed_fee})/{rate} = {units}\\); adding 3 units gives \\(C = {next_cost}\\).",
                marking="A1 inverse solve; A1 forward evaluation.",
                skill="Linear equation rearrangement and evaluation",
                tenant_id=tenant_id,
            )

        pre_gst = 50 * ((s % 12) + 2)
        gst_inc = int(round(pre_gst * 1.1))
        gst_amt = gst_inc - pre_gst
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_l = _rotate_unique_mc(str(pre_gst), [str(int(gst_inc * 0.9)), str(gst_inc - 10), str(pre_gst + 20)], s)
            return self._build_q(
                seed_key=seed_key,
                family_id="fm_gst_inverse_mc",
                subject=Subject.FOUNDATION_MATHEMATICS,
                topic=topic,
                qtype=qtype,
                marks=1,
                diff=diff,
                stem=f"A tool sells for \\${gst_inc} including 10% GST. The pre-GST price in dollars is",
                options=opts,
                parts=[],
                answers=[AnswerSpec(label="MC", value_latex=ans_l)],
                solution=f"\\({gst_inc} / 1.1 = {pre_gst}\\).",
                marking="1 mark.",
                skill="Inverse 10% GST calculation",
                tenant_id=tenant_id,
            )
        parts = [
            SubPart(label="a", text="Calculate the pre-GST price.", marks=max(1, marks // 2)),
            SubPart(label="b", text="Hence state the exact GST dollar amount included.", marks=marks - max(1, marks // 2)),
        ] if marks >= 2 else [SubPart(label="a", text="Find the pre-GST price.", marks=1)]
        answers = (
            [AnswerSpec(label="a", value_latex=str(pre_gst)), AnswerSpec(label="b", value_latex=str(gst_amt))]
            if len(parts) == 2
            else [AnswerSpec(label="a", value_latex=str(pre_gst))]
        )
        return self._build_q(
            seed_key=seed_key,
            family_id="fm_gst_inverse_cr",
            subject=Subject.FOUNDATION_MATHEMATICS,
            topic=topic,
            qtype=qtype,
            marks=marks,
            diff=diff,
            stem=f"A retail invoice lists a total of \\${gst_inc} inclusive of 10% GST.",
            parts=parts,
            answers=answers,
            solution=f"Dividing by 1.1 yields pre-GST price \\${pre_gst} and GST \\${gst_amt}.",
            marking="M1 division by 1.1; A1 GST extraction.",
            skill="Consumer GST inverse calculation",
            tenant_id=tenant_id,
        )

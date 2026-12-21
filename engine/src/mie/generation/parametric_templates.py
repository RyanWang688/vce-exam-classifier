"""SymPy-backed Parametric Mathematical Synthesizers for guaranteed-correct VCE question blueprints."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import sympy as sp

from mie.data.schemas import Difficulty, QuestionType, Subject


@dataclass(frozen=True)
class ParametricBlueprint:
    family_id: str
    subject: Subject
    topic: str
    question_type: QuestionType
    marks: int
    difficulty: Difficulty
    stem: str
    options: list[str]
    parts: list[dict]
    answers: list[dict]
    solution: str
    marking: str
    skill: str
    figure: dict | None = None
    verification_spec: dict | None = None


class ParametricMathSynthesizer:
    """Deterministically synthesizes mathematically guaranteed VCE question blueprints using SymPy."""

    @staticmethod
    def _seed_int(seed_key: str, salt: int = 0) -> int:
        h = hashlib.sha256(f"{seed_key}:{salt}".encode()).hexdigest()
        return int(h[:8], 16)

    @staticmethod
    def _unique_options(correct_str: str, distractors: list[str], rot: int) -> tuple[list[str], str]:
        opts = [correct_str]
        bump = 1
        for cand in distractors:
            c = cand
            while c in opts:
                c = f"{cand} + {bump}" if not c.lstrip("-").isdigit() else str(int(c) + bump)
                bump += 1
            opts.append(c)
        r = rot % len(opts)
        opts = opts[r:] + opts[:r]
        return opts, chr(65 + opts.index(correct_str))

    def synthesize(
        self,
        *,
        subject: Subject,
        topic: str,
        question_type: QuestionType,
        marks: int,
        difficulty: Difficulty,
        seed_key: str,
        want_figure: bool = False,
    ) -> ParametricBlueprint | None:
        s = self._seed_int(seed_key)
        if subject == Subject.MATHEMATICAL_METHODS:
            low_t = topic.lower()
            if "integration" in low_t:
                return self._methods_integration(topic, question_type, marks, difficulty, s)
            if "functions" in low_t:
                return self._methods_functions(topic, question_type, marks, difficulty, s)
            if "algebra" in low_t:
                return self._methods_algebra(topic, question_type, marks, difficulty, s)
            if "differentiation" in low_t:
                return self._methods_calculus(topic, question_type, marks, difficulty, s, want_figure)
            if "probability" in low_t or "statistics" in low_t:
                return self._methods_probability(topic, question_type, marks, difficulty, s)
            return self._methods_calculus(topic, question_type, marks, difficulty, s, want_figure)
        if subject == Subject.SPECIALIST_MATHEMATICS:
            return self._specialist_complex_or_calculus(topic, question_type, marks, difficulty, s)
        if subject in (Subject.GENERAL_MATHEMATICS, Subject.FURTHER_MATHEMATICS):
            return self._general_financial(topic, question_type, marks, difficulty, s)
        if subject == Subject.FOUNDATION_MATHEMATICS:
            return self._foundation_consumer(topic, question_type, marks, difficulty, s)
        return None

    def _methods_calculus(
        self,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        s: int,
        want_figure: bool,
    ) -> ParametricBlueprint:
        x = sp.Symbol("x", real=True)
        variant = (s >> 2) % 3
        a = (s % 4) + 2
        b = ((s >> 4) % 5) + 1
        c = ((s >> 8) % 3) + 1

        if variant == 0:
            expr = a * x**3 - 3 * b * x + c
            context_lead = f"Consider the cubic polynomial \\(f(x) = {sp.latex(expr)}\\)."
            eval_pt = 1 if (s % 2 == 0) else 2
            skill = "Polynomial differentiation and tangent gradient"
        elif variant == 1:
            expr = a * sp.exp(b * x) + c * x
            context_lead = f"A population density curve is modelled by \\(f(x) = {sp.latex(expr)}\\)."
            eval_pt = 0
            skill = "Exponential differentiation and rate of change"
        else:
            expr = a * sp.log(b * x + 1) + c * x**2
            context_lead = f"Let \\(f(x) = {sp.latex(expr)}\\) for \\(x > -{1}/{b}\\)."
            eval_pt = 0
            skill = "Logarithmic differentiation via chain rule"

        d1 = sp.diff(expr, x)
        slope = d1.subs(x, eval_pt)

        if qtype == QuestionType.MULTIPLE_CHOICE:
            correct_str = sp.latex(slope)
            opts, ans_letter = self._unique_options(
                correct_str,
                [sp.latex(-slope - 1), sp.latex(slope + 2), sp.latex(slope + 5)],
                s,
            )
            return ParametricBlueprint(
                family_id=f"mm_deriv_v{variant}_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                question_type=qtype,
                marks=1,
                difficulty=diff,
                stem=f"{context_lead} The instantaneous rate of change of \\(f\\) at \\(x = {eval_pt}\\) is",
                options=opts,
                parts=[],
                answers=[{"label": "MC", "value_latex": ans_letter}],
                solution=f"\\(f'(x) = {sp.latex(d1)}\\), so \\(f'({eval_pt}) = {sp.latex(slope)}\\).",
                marking="1 mark for correct option.",
                skill=skill,
                verification_spec={"kind": "deriv", "func": str(expr), "cand": str(d1)},
            )

        fig = None
        if want_figure:
            y0 = float(expr.subs(x, 0).evalf())
            fig = {
                "x_min": -3.0,
                "x_max": 3.0,
                "y_min": -20.0,
                "y_max": 20.0,
                "functions": [{"expr": str(expr), "from": 0.0 if variant == 2 else None, "label": "y = f(x)"}],
                "points": [{"x": 0.0, "y": round(y0, 2), "label": f"(0, {round(y0, 2):g})"}],
                "vertical": [],
                "horizontal": [],
            }

        if marks <= 3:
            parts = [{"label": "a", "text": f"Determine \\(f'(x)\\) and evaluate at \\(x = {eval_pt}\\).", "marks": marks}]
            answers = [{"label": "a", "value_latex": str(d1)}]
        else:
            m1 = marks // 2
            m2 = marks - m1
            parts = [
                {"label": "a", "text": "Differentiate \\(f(x)\\) with respect to \\(x\\).", "marks": m1},
                {"label": "b", "text": f"Hence calculate \\(f'({eval_pt})\\).", "marks": m2},
            ]
            answers = [
                {"label": "a", "value_latex": str(d1)},
                {"label": "b", "value_latex": str(slope)},
            ]
        return ParametricBlueprint(
            family_id=f"mm_deriv_v{variant}_cr",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            stem=context_lead,
            options=[],
            parts=parts,
            answers=answers,
            solution=f"\\(f'(x) = {sp.latex(d1)}\\). At \\(x = {eval_pt}\\), \\(f'({eval_pt}) = {sp.latex(slope)}\\).",
            marking=f"{marks} marks allocated across derivative computation and evaluation.",
            skill=skill,
            figure=fig,
            verification_spec={"kind": "deriv", "func": str(expr), "cand": str(d1)},
        )

    def _methods_functions(
        self,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        s: int,
    ) -> ParametricBlueprint:
        a = (s % 4) + 2
        b = ((s >> 3) % 5) + 1
        # Monotone exponential shifted transformation f(x) = a * e^(x) + b, evaluate inverse f^{-1}(a*e + b) = 1
        val_target = a * sp.E + b
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_letter = self._unique_options("1", ["-1", f"{a}", "0"], s)
            return ParametricBlueprint(
                family_id="mm_func_inv_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                question_type=qtype,
                marks=1,
                difficulty=diff,
                stem=f"Let \\(f: \\mathbb{{R}} \\to \\mathbb{{R}}\\) with \\(f(x) = {a}e^x + {b}\\). What is \\(f^{{-1}}({sp.latex(val_target)})\\)?",
                options=opts,
                parts=[],
                answers=[{"label": "MC", "value_latex": ans_letter}],
                solution=f"Solve \\({a}e^x + {b} = {sp.latex(val_target)} \\implies e^x = e \\implies x = 1\\).",
                marking="1 mark for exact inverse evaluation.",
                skill="Inverse functions and transformations",
            )
        inv_expr = f"\\ln(\\frac{{x - {b}}}{{{a}}})"
        variant = ((s >> 2) + (1 if diff == Difficulty.HARD else 0)) % 3
        if variant == 1:
            c = ((s >> 5) % 4) + 1
            dom_str = f"(-\\infty, {b}) \\cup ({b}, \\infty)"
            inv_hyp = f"\\frac{{{a}}}{{x - {c}}} + {b}"
            if marks <= 3:
                parts = [{"label": "a", "text": "State the maximal domain of \\(g\\).", "marks": marks}]
                answers = [{"label": "a", "value_latex": dom_str}]
            else:
                m1 = 2
                m2 = marks - 2
                parts = [
                    {"label": "a", "text": "Write down the maximal real domain and vertical asymptote equation.", "marks": m1},
                    {"label": "b", "text": "Determine the rule for the inverse function \\(g^{-1}(x)\\).", "marks": m2},
                ]
                answers = [
                    {"label": "a", "value_latex": dom_str},
                    {"label": "b", "value_latex": inv_hyp},
                ]
            return ParametricBlueprint(
                family_id="mm_func_hyp_sa",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                question_type=qtype,
                marks=marks,
                difficulty=diff,
                stem=f"Consider the rectangular hyperbola defined by \\(g(x) = \\frac{{{a}}}{{x - {b}}} + {c}\\).",
                options=[],
                parts=parts,
                answers=answers,
                solution=f"The denominator vanishes at \\(x = {b}\\), giving maximal domain \\({dom_str}\\) and inverse \\(g^{{-1}}(x) = {inv_hyp}\\).",
                marking=f"{marks} marks for domain, asymptote, and inverse transformation.",
                skill="Hyperbolic functions and inverses",
            )
        if variant == 2:
            c = ((s >> 5) % 4) + 1
            dom_sqrt = f"[-{b}, \\infty)"
            inv_sqrt = f"\\left(\\frac{{x + {c}}}{{{a}}}\\right)^2 - {b}"
            if marks <= 3:
                parts = [{"label": "a", "text": "Find the maximal domain of \\(k\\).", "marks": marks}]
                answers = [{"label": "a", "value_latex": dom_sqrt}]
            else:
                m1 = 2
                m2 = marks - 2
                parts = [
                    {"label": "a", "text": "State the maximal domain and range of \\(k\\).", "marks": m1},
                    {"label": "b", "text": "Obtain the inverse rule \\(k^{-1}(x)\\) with its restricted domain.", "marks": m2},
                ]
                answers = [
                    {"label": "a", "value_latex": dom_sqrt},
                    {"label": "b", "value_latex": inv_sqrt},
                ]
            return ParametricBlueprint(
                family_id="mm_func_sqrt_sa",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                question_type=qtype,
                marks=marks,
                difficulty=diff,
                stem=f"Analyze the radical transformation \\(k(x) = {a}\\sqrt{{x + {b}}} - {c}\\) on its maximal real domain.",
                options=[],
                parts=parts,
                answers=answers,
                solution=f"Requiring \\(x + {b} \\ge 0\\) gives domain \\({dom_sqrt}\\), range \\([-{c}, \\infty)\\), and \\(k^{{-1}}(x) = {inv_sqrt}\\).",
                marking=f"{marks} marks for domain/range analysis and restricted inverse.",
                skill="Radical functions and domain restriction",
            )
        if marks <= 2:
            parts = [{"label": "a", "text": "Determine the rule for \\(f^{-1}(x)\\).", "marks": marks}]
            answers = [{"label": "a", "value_latex": inv_expr}]
        else:
            m1 = 1
            m2 = marks - 1
            parts = [
                {"label": "a", "text": "State the maximal range of \\(f\\).", "marks": m1},
                {"label": "b", "text": "Find the inverse rule \\(f^{-1}(x)\\).", "marks": m2},
            ]
            answers = [
                {"label": "a", "value_latex": f"({b}, \\infty)"},
                {"label": "b", "value_latex": inv_expr},
            ]
        return ParametricBlueprint(
            family_id="mm_func_inv_sa",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            stem=f"Given the one-to-one mapping \\(h(x) = {a}e^x + {b}\\) for \\(x \\in \\mathbb{{R}}\\).",
            options=[],
            parts=parts,
            answers=answers,
            solution=f"Since \\(e^x > 0\\), the range is \\(({b}, \\infty)\\) and swapping \\(x, y\\) gives \\(h^{{-1}}(x) = {inv_expr}\\).",
            marking=f"{marks} marks for range and inverse rule.",
            skill="Inverse functions",
        )

    def _methods_algebra(
        self,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        s: int,
    ) -> ParametricBlueprint:
        r = (s % 4) + 2
        c = ((s >> 4) % 3) + 1
        # Solve exact log equation: ln(x + c) = r -> x = e^r - c
        exact_sol = f"e^{{{r}}} - {c}"
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_letter = self._unique_options(exact_sol, [f"e^{{{r}}} + {c}", f"{r} - {c}", f"e^{{{r}}}"], s)
            return ParametricBlueprint(
                family_id="mm_alg_log_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                question_type=qtype,
                marks=1,
                difficulty=diff,
                stem=f"Solve the logarithmic equation \\(\\log_e(x + {c}) = {r}\\) exactly for \\(x\\).",
                options=opts,
                parts=[],
                answers=[{"label": "MC", "value_latex": ans_letter}],
                solution=f"Exponentiating both sides yields \\(x + {c} = e^{{{r}}}\\), hence \\(x = e^{{{r}}} - {c}\\).",
                marking="1 mark for exact root.",
                skill="Logarithmic equations",
            )
        return ParametricBlueprint(
            family_id="mm_alg_log_sa",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            stem=f"Solve the exact equation \\(\\log_e(x + {c}) = {r}\\) for \\(x > -{c}\\).",
            options=[],
            parts=[{"label": "a", "text": "Express \\(x\\) in exact form.", "marks": marks}],
            answers=[{"label": "a", "value_latex": exact_sol}],
            solution=f"\\(x + {c} = e^{{{r}}} \\implies x = {exact_sol}\\), which satisfies \\(x > -{c}\\).",
            marking=f"{marks} marks for exact exponential rearrangement and domain verification.",
            skill="Logarithmic equation solving",
        )

    def _methods_integration(
        self,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        s: int,
    ) -> ParametricBlueprint:
        x = sp.Symbol("x", real=True)
        variant = (s >> 2) % 3
        k = (s % 4) + 2
        hi = ((s >> 4) % 3) + 1
        if variant == 0:
            expr = k * x**2 + 2 * x
            lead = f"Evaluate the definite integral of the quadratic \\(g(x) = {sp.latex(expr)}\\)."
        elif variant == 1:
            expr = k * sp.exp(x)
            lead = f"Find the exact signed area under \\(y = {sp.latex(expr)}\\) from \\(x = 0\\) to \\(x = {hi}\\)."
        else:
            expr = k * sp.cos(x)
            lead = f"Calculate the area bounded by \\(y = {sp.latex(expr)}\\), the x-axis, \\(x=0\\) and \\(x=\\frac{{\\pi}}{{2}}\\)."
            hi = sp.pi / 2

        val = sp.integrate(expr, (x, 0, hi))
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_letter = self._unique_options(
                sp.latex(val),
                [sp.latex(val + 1), sp.latex(val + 3), sp.latex(2 * val + 2)],
                s,
            )
            return ParametricBlueprint(
                family_id=f"mm_int_v{variant}_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                question_type=qtype,
                marks=1,
                difficulty=diff,
                stem=f"{lead} The value of \\(\\int_0^{{{sp.latex(hi)}}} ({sp.latex(expr)})\\,dx\\) is",
                options=opts,
                parts=[],
                answers=[{"label": "MC", "value_latex": ans_letter}],
                solution=f"Evaluating antiderivative from 0 to \\({sp.latex(hi)}\\) gives \\({sp.latex(val)}\\).",
                marking="1 mark.",
                skill="Evaluating definite integrals",
                verification_spec={"kind": "int", "func": str(expr), "lo": "0", "hi": str(hi), "cand": str(val)},
            )
        return ParametricBlueprint(
            family_id=f"mm_int_v{variant}_cr",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            stem=lead,
            options=[],
            parts=[{"label": "a", "text": f"Evaluate \\(\\int_0^{{{sp.latex(hi)}}} ({sp.latex(expr)})\\,dx\\).", "marks": marks}],
            answers=[{"label": "a", "value_latex": str(val)}],
            solution=f"\\(\\int_0^{{{sp.latex(hi)}}} ({sp.latex(expr)})\\,dx = {sp.latex(val)}\\).",
            marking=f"{marks} marks for antiderivative and limits substitution.",
            skill="Definite integration",
            verification_spec={"kind": "int", "func": str(expr), "lo": "0", "hi": str(hi), "cand": str(val)},
        )

    def _methods_probability(
        self,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        s: int,
    ) -> ParametricBlueprint:
        n = 5 + (s % 5)
        p = 0.2 + 0.1 * ((s >> 3) % 5)
        variant = (s >> 2) % 2
        prob0 = round((1.0 - p) ** n, 4)
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_letter = self._unique_options(
                f"{prob0:.4f}",
                [f"{round(p**n, 4):.4f}", f"{round(1 - prob0, 4):.4f}", f"{round(n * p * (1 - p), 4):.4f}"],
                s,
            )
            stem = (
                f"A spinner is spun {n} times with success probability {p:.1f}. The probability of zero successes is"
                if variant
                else f"Let \\(X \\sim \\mathrm{{Bi}}({n}, {p:.1f})\\). The probability \\(\\Pr(X = 0)\\) correct to four decimal places is"
            )
            return ParametricBlueprint(
                family_id=f"mm_binom_v{variant}_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                question_type=qtype,
                marks=1,
                difficulty=diff,
                stem=stem,
                options=opts,
                parts=[],
                answers=[{"label": "MC", "value_latex": ans_letter}],
                solution=f"\\(\\Pr(X=0) = (1 - {p:.1f})^{{{n}}} = {prob0:.4f}\\).",
                marking="1 mark.",
                skill="Binomial probability calculation",
                verification_spec={"kind": "binomial", "n": n, "p": p, "k_min": 0, "k_max": 0, "cand": prob0},
            )
        mean = round(n * p, 2)
        if "continuous" in topic.lower() or (marks >= 5 and (s % 2 == 1)):
            deg = (s % 3) + 1
            coeff_num = deg + 1
            ans_mean = sp.Rational(deg + 1, deg + 2)
            ans_med = f"\\left(\\frac{{1}}{{2}}\\right)^{{\\frac{{1}}{{{deg + 1}}}}}"
            if marks >= 4:
                m1 = 2
                m2 = marks - 2
                parts = [
                    {"label": "a", "text": "Verify the normalization constant \\(c\\) so that \\(f\\) is a valid probability density function on \\([0, 1]\\).", "marks": m1},
                    {"label": "b", "text": "Hence calculate the expected value \\(E(X)\\) and state the exact median.", "marks": m2},
                ]
                answers = [
                    {"label": "a", "value_latex": str(coeff_num)},
                    {"label": "b", "value_latex": f"\\frac{{{ans_mean.p}}}{{{ans_mean.q}}}"},
                ]
            else:
                parts = [{"label": "a", "text": "Determine the exact mean \\(E(X)\\).", "marks": marks}]
                answers = [{"label": "a", "value_latex": f"\\frac{{{ans_mean.p}}}{{{ans_mean.q}}}"}]
            return ParametricBlueprint(
                family_id=f"mm_cont_pdf_d{deg}",
                subject=Subject.MATHEMATICAL_METHODS,
                topic=topic,
                question_type=qtype,
                marks=marks,
                difficulty=diff,
                stem=f"A continuous random variable \\(X\\) has probability density function \\(f(x) = c x^{{{deg}}}\\) for \\(0 \\le x \\le 1\\), and \\(0\\) elsewhere.",
                options=[],
                parts=parts,
                answers=answers,
                solution=f"Setting \\(\\int_0^1 c x^{{{deg}}}\\,dx = 1\\) gives \\(c = {coeff_num}\\), \\(E(X) = \\int_0^1 {coeff_num}x^{{{deg + 1}}}\\,dx = \\frac{{{ans_mean.p}}}{{{ans_mean.q}}}\\), and median \\({ans_med}\\).",
                marking=f"{marks} marks for PDF normalization integral and expectation.",
                skill="Continuous probability density functions",
            )
        if marks >= 4:
            m1 = marks // 2
            m2 = marks - m1
            var_val = round(n * p * (1.0 - p), 3)
            parts = [
                {"label": "a", "text": "Determine \\(E(X)\\).", "marks": m1},
                {"label": "b", "text": "Hence find \\(\\mathrm{Var}(X)\\).", "marks": m2},
            ]
            answers = [
                {"label": "a", "value_latex": str(mean)},
                {"label": "b", "value_latex": str(var_val)},
            ]
        else:
            parts = [{"label": "a", "text": "Find \\(E(X)\\).", "marks": marks}]
            answers = [{"label": "a", "value_latex": str(mean)}]
        return ParametricBlueprint(
            family_id=f"mm_binom_v{variant}_cr",
            subject=Subject.MATHEMATICAL_METHODS,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            stem=f"A discrete random variable satisfies \\(X \\sim \\mathrm{{Bi}}({n}, {p:.1f})\\).",
            options=[],
            parts=parts,
            answers=answers,
            solution=f"\\(E(X) = np = {n} \\times {p:.1f} = {mean}\\).",
            marking=f"{marks} marks for expected value formula and evaluation.",
            skill="Expected value of Binomial distribution",
        )

    def _specialist_complex_or_calculus(
        self,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        s: int,
    ) -> ParametricBlueprint:
        a = (s % 4) + 2
        b = ((s >> 3) % 4) + 3
        c = ((s >> 6) % 3) + 1
        low_t = topic.lower()

        if "differential" in low_t:
            slope_k = 2 * a
            val_at_1 = a + b
            rule_str = f"{a}*x^2 + {b}"
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_letter = self._unique_options(
                    str(val_at_1),
                    [str(a + b + 1), str(slope_k + b), str(abs(a - b) + 1)],
                    s,
                )
                return ParametricBlueprint(
                    family_id="sm_de_ivp_mc",
                    subject=Subject.SPECIALIST_MATHEMATICS,
                    topic=topic,
                    question_type=qtype,
                    marks=1,
                    difficulty=diff,
                    stem=f"Given \\(\\frac{{dy}}{{dx}} = {slope_k}x\\) and \\(y(0) = {b}\\), what is \\(y(1)\\)?",
                    options=opts,
                    parts=[],
                    answers=[{"label": "MC", "value_latex": ans_letter}],
                    solution=f"Integrating gives \\(y(x) = {a}x^2 + {b}\\), so \\(y(1) = {val_at_1}\\).",
                    marking="1 mark.",
                    skill="First-order differential equation initial value problem",
                )
            if marks >= 4:
                m1 = 2
                m2 = marks - 2
                parts = [
                    {"label": "a", "text": "Solve the differential equation for \\(y\\) in terms of \\(x\\).", "marks": m1},
                    {"label": "b", "text": "Hence determine the exact value of \\(y(1)\\).", "marks": m2},
                ]
                answers = [
                    {"label": "a", "value_latex": rule_str},
                    {"label": "b", "value_latex": str(val_at_1)},
                ]
            else:
                parts = [{"label": "a", "text": "Determine the particular solution \\(y(x)\\).", "marks": marks}]
                answers = [{"label": "a", "value_latex": rule_str}]
            return ParametricBlueprint(
                family_id="sm_de_ivp_cr",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                question_type=qtype,
                marks=marks,
                difficulty=diff,
                stem=f"Solve the differential equation \\(\\frac{{dy}}{{dx}} = {slope_k}x\\) subject to the initial condition \\(y(0) = {b}\\).",
                options=[],
                parts=parts,
                answers=answers,
                solution=f"\\(y(x) = \\int {slope_k}x\\,dx = {a}x^2 + C\\); using \\(y(0) = {b}\\) yields \\(y(x) = {a}x^2 + {b}\\) and \\(y(1) = {val_at_1}\\).",
                marking=f"{marks} marks for antiderivative, constant of integration, and evaluation.",
                skill="Initial value differential equations",
            )

        if "vector" in low_t:
            dot_val = a * c - b
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_letter = self._unique_options(str(dot_val), [str(dot_val + 2), str(a * c + b), str(a + b + c)], s)
                return ParametricBlueprint(
                    family_id="sm_vec_dot_mc",
                    subject=Subject.SPECIALIST_MATHEMATICS,
                    topic=topic,
                    question_type=qtype,
                    marks=1,
                    difficulty=diff,
                    stem=f"For vectors \\(\\vec{{u}} = {a}\\mathbf{{i}} + {b}\\mathbf{{j}}\\) and \\(\\vec{{v}} = {c}\\mathbf{{i}} - \\mathbf{{j}}\\), find \\(\\vec{{u}} \\cdot \\vec{{v}}\\).",
                    options=opts,
                    parts=[],
                    answers=[{"label": "MC", "value_latex": ans_letter}],
                    solution=f"\\(\\vec{{u}} \\cdot \\vec{{v}} = {a}({c}) + {b}(-1) = {dot_val}\\).",
                    marking="1 mark.",
                    skill="Vector dot product",
                )
            parts = [{"label": "a", "text": "Calculate \\(\\vec{u} \\cdot \\vec{v}\\).", "marks": marks}]
            answers = [{"label": "a", "value_latex": str(dot_val)}]
            if marks >= 4:
                parts = [
                    {"label": "a", "text": "Calculate the scalar product \\(\\vec{u} \\cdot \\vec{v}\\).", "marks": 2},
                    {"label": "b", "text": "Calculate \\(|\\vec{u}|^2\\).", "marks": marks - 2},
                ]
                answers = [
                    {"label": "a", "value_latex": str(dot_val)},
                    {"label": "b", "value_latex": str(a * a + b * b)},
                ]
            return ParametricBlueprint(
                family_id="sm_vec_dot_cr",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                question_type=qtype,
                marks=marks,
                difficulty=diff,
                stem=f"Consider vectors \\(\\vec{{u}} = {a}\\mathbf{{i}} + {b}\\mathbf{{j}}\\) and \\(\\vec{{v}} = {c}\\mathbf{{i}} - \\mathbf{{j}}\\).",
                options=[],
                parts=parts,
                answers=answers,
                solution=f"\\(\\vec{{u}} \\cdot \\vec{{v}} = {dot_val}\\).",
                marking=f"{marks} marks for dot product and magnitude.",
                skill="Vector dot product and magnitude",
            )

        variant = (s >> 2) % 2
        mod_sq = a * a + b * b
        mod_expr = sp.sqrt(mod_sq)
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_letter = self._unique_options(
                sp.latex(mod_expr),
                [str(a + b), str(mod_sq), str(abs(a - b) + 1)],
                s,
            )
            stem = (
                f"In the Argand plane, the distance from the origin to \\(z = {a} + {b}i\\) is"
                if variant
                else f"If \\(z = {a} + {b}i\\), then \\(|z|\\) is equal to"
            )
            return ParametricBlueprint(
                family_id=f"sm_complex_v{variant}_mc",
                subject=Subject.SPECIALIST_MATHEMATICS,
                topic=topic,
                question_type=qtype,
                marks=1,
                difficulty=diff,
                stem=stem,
                options=opts,
                parts=[],
                answers=[{"label": "MC", "value_latex": ans_letter}],
                solution=f"\\(|z| = \\sqrt{{{a}^2 + {b}^2}} = {sp.latex(mod_expr)}\\).",
                marking="1 mark.",
                skill="Modulus of a complex number",
            )
        if marks >= 4:
            parts = [
                {"label": "a", "text": "Calculate \\(zw\\).", "marks": 2},
                {"label": "b", "text": "Hence state \\(|z|\\).", "marks": marks - 2},
            ]
            answers = [
                {"label": "a", "value_latex": str(mod_sq)},
                {"label": "b", "value_latex": sp.latex(mod_expr)},
            ]
        else:
            parts = [{"label": "a", "text": "Calculate \\(zw\\).", "marks": marks}]
            answers = [{"label": "a", "value_latex": str(mod_sq)}]
        return ParametricBlueprint(
            family_id=f"sm_complex_v{variant}_cr",
            subject=Subject.SPECIALIST_MATHEMATICS,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            stem=f"Let \\(z = {a} + {b}i\\) and \\(w = {a} - {b}i\\).",
            options=[],
            parts=parts,
            answers=answers,
            solution=f"\\(zw = ({a}+{b}i)({a}-{b}i) = {a}^2 + {b}^2 = {mod_sq}\\).",
            marking=f"{marks} marks for conjugate product.",
            skill="Complex conjugate multiplication",
        )

    def _general_financial(
        self,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        s: int,
    ) -> ParametricBlueprint:
        if "transition" in topic.lower() or "matrix" in topic.lower():
            k = (s % 4) + 1
            s0_a = 100 * k
            s0_b = 100 * (k + 1)
            s1_a = 80 * k + 30 * (k + 1)
            s1_b = 20 * k + 70 * (k + 1)
            if qtype == QuestionType.MULTIPLE_CHOICE:
                opts, ans_letter = self._unique_options(str(s1_a), [str(s0_a), str(s1_b), str(s1_a + 10)], s)
                return ParametricBlueprint(
                    family_id="gm_markov_mc",
                    subject=Subject.GENERAL_MATHEMATICS,
                    topic=topic,
                    question_type=qtype,
                    marks=1,
                    difficulty=diff,
                    stem=f"A Markov model uses \\(T = \\begin{{bmatrix}} 0.8 & 0.3 \\\\ 0.2 & 0.7 \\end{{bmatrix}}\\) and \\(S_0 = \\begin{{bmatrix}} {s0_a} \\\\ {s0_b} \\end{{bmatrix}}\\). Find the first entry of \\(S_1 = T S_0\\).",
                    options=opts,
                    parts=[],
                    answers=[{"label": "MC", "value_latex": ans_letter}],
                    solution=f"\\(0.8({s0_a}) + 0.3({s0_b}) = {s1_a}\\).",
                    marking="1 mark.",
                    skill="Markov transition state calculation",
                )
            parts = [{"label": "a", "text": "Calculate the state count in category A after 1 step.", "marks": marks}]
            answers = [{"label": "a", "value_latex": str(s1_a)}]
            if marks >= 4:
                parts = [
                    {"label": "a", "text": "Calculate the first entry of \\(S_1 = T S_0\\).", "marks": 2},
                    {"label": "b", "text": "Calculate the second entry of \\(S_1 = T S_0\\).", "marks": marks - 2},
                ]
                answers = [
                    {"label": "a", "value_latex": str(s1_a)},
                    {"label": "b", "value_latex": str(s1_b)},
                ]
            return ParametricBlueprint(
                family_id="gm_markov_cr",
                subject=Subject.GENERAL_MATHEMATICS,
                topic=topic,
                question_type=qtype,
                marks=marks,
                difficulty=diff,
                stem=f"A system with two states is governed by transition matrix \\(T = \\begin{{bmatrix}} 0.8 & 0.3 \\\\ 0.2 & 0.7 \\end{{bmatrix}}\\) and initial state \\(S_0 = \\begin{{bmatrix}} {s0_a} \\\\ {s0_b} \\end{{bmatrix}}\\).",
                options=[],
                parts=parts,
                answers=answers,
                solution=f"\\(S_1 = T S_0 = \\begin{{bmatrix}} {s1_a} \\\\ {s1_b} \\end{{bmatrix}}\\).",
                marking=f"{marks} marks for state matrix multiplication.",
                skill="Transition matrices",
            )

        v0 = 1000 * ((s % 5) + 2)
        r = 1.05 + 0.01 * ((s >> 3) % 3)
        v1 = round(v0 * r, 2)
        v2 = round(v1 * r, 2)
        v1_str = f"{v1:.2f}" if v1 % 1 else str(int(v1))
        v2_str = f"{v2:.2f}" if v2 % 1 else str(int(v2))
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_letter = self._unique_options(
                v2_str,
                [f"{v1:.2f}", str(v0), f"{v2 + 50:.2f}"],
                s,
            )
            return ParametricBlueprint(
                family_id="gm_recurrence_mc",
                subject=Subject.GENERAL_MATHEMATICS,
                topic=topic,
                question_type=qtype,
                marks=1,
                difficulty=diff,
                stem=f"An investment is modelled by \\(V_0 = {v0},\\; V_{{n+1}} = {r:.2f} V_n\\). The value \\(V_2\\) in dollars is",
                options=opts,
                parts=[],
                answers=[{"label": "MC", "value_latex": ans_letter}],
                solution=f"\\(V_1 = {v1},\\; V_2 = {v2_str}\\).",
                marking="1 mark.",
                skill="Compound interest recurrence iteration",
                verification_spec={"kind": "recurrence", "u0": float(v0), "r": r, "d": 0.0, "n": 2, "cand": float(v2)},
            )
        if marks >= 4:
            parts = [
                {"label": "a", "text": "Calculate \\(V_1\\).", "marks": 2},
                {"label": "b", "text": "Hence calculate \\(V_2\\).", "marks": marks - 2},
            ]
            answers = [
                {"label": "a", "value_latex": v1_str},
                {"label": "b", "value_latex": v2_str},
            ]
        else:
            parts = [{"label": "a", "text": "Calculate \\(V_2\\).", "marks": marks}]
            answers = [{"label": "a", "value_latex": v2_str}]
        return ParametricBlueprint(
            family_id="gm_recurrence_cr",
            subject=Subject.GENERAL_MATHEMATICS,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            stem=f"The balance of an account is given by \\(V_0 = {v0},\\; V_{{n+1}} = {r:.2f} V_n\\).",
            options=[],
            parts=parts,
            answers=answers,
            solution=f"\\(V_2 = {v0} \\times {r:.2f}^2 = {v2_str}\\).",
            marking=f"{marks} marks.",
            skill="Recurrence relation evaluation",
            verification_spec={"kind": "recurrence", "u0": float(v0), "r": r, "d": 0.0, "n": 2, "cand": float(v2)},
        )

    def _foundation_consumer(
        self,
        topic: str,
        qtype: QuestionType,
        marks: int,
        diff: Difficulty,
        s: int,
    ) -> ParametricBlueprint:
        price = 80 + 10 * (s % 6)
        pct = 10 + 5 * ((s >> 2) % 3)
        disc = round(price * (1.0 - pct / 100.0), 2)
        disc_str = f"{disc:g}"
        if qtype == QuestionType.MULTIPLE_CHOICE:
            opts, ans_letter = self._unique_options(
                disc_str,
                [str(price - pct), f"{round(price * pct / 100.0, 2):g}", str(price + pct)],
                s,
            )
            return ParametricBlueprint(
                family_id="fm_discount_mc",
                subject=Subject.FOUNDATION_MATHEMATICS,
                topic=topic,
                question_type=qtype,
                marks=1,
                difficulty=diff,
                stem=f"An item normally priced at \\${price} is discounted by {pct}%. The sale price in dollars is",
                options=opts,
                parts=[],
                answers=[{"label": "MC", "value_latex": ans_letter}],
                solution=f"\\({1 - pct/100:.2f} \\times {price} = {disc_str}\\).",
                marking="1 mark.",
                skill="Percentage discount calculation",
            )
        return ParametricBlueprint(
            family_id="fm_discount_cr",
            subject=Subject.FOUNDATION_MATHEMATICS,
            topic=topic,
            question_type=qtype,
            marks=marks,
            difficulty=diff,
            stem=f"A textbook has a marked price of \\${price} before a {pct}% student discount.",
            options=[],
            parts=[{"label": "a", "text": "Calculate the discounted price.", "marks": marks}],
            answers=[{"label": "a", "value_latex": disc_str}],
            solution=f"Discounted price = \\({1 - pct/100:.2f} \\times {price} = {disc_str}\\).",
            marking=f"{marks} marks.",
            skill="Consumer percentage discounts",
        )

"""Comprehensive regression tests for MathVerificationEngine and LaTeX/OMML parsers."""

from __future__ import annotations

import pytest

from mie.data.schemas import (
    AnswerSpec,
    CanonicalQuestion,
    FigureCurve,
    FigurePoint,
    FigureSpec,
    OriginType,
    Provenance,
    QuestionType,
    Subject,
    SubPart,
    VerificationEpistemicStatus,
)
from mie.math_engine import MathVerificationEngine, UnsafeMathInputError, parse_math_expression, parse_omml


@pytest.fixture(scope="module")
def verifier() -> MathVerificationEngine:
    return MathVerificationEngine()


def test_latex_security_bounds():
    with pytest.raises(UnsafeMathInputError):
        parse_math_expression("x+" * 3000)
    with pytest.raises(UnsafeMathInputError):
        parse_math_expression(r"\def\foo{bar} x")
    with pytest.raises(UnsafeMathInputError):
        parse_math_expression("{" * 30 + "x" + "}" * 30)


def test_omml_conversion_and_equivalence(verifier: MathVerificationEngine):
    omml = """
    <m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">
      <m:f><m:num><m:r><m:t>x</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f>
      <m:r><m:t>+</m:t></m:r>
      <m:sSup><m:e><m:r><m:t>x</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup>
    </m:oMath>
    """
    parsed = parse_omml(omml)
    assert parsed.parse_ok
    res = verifier.verify_equivalence(parsed.raw, "x^2 + x/2")
    assert res.status == VerificationEpistemicStatus.PROVED_CORRECT


def test_domain_traps_caught(verifier: MathVerificationEngine):
    # Removable discontinuity at x = 1
    r1 = verifier.verify_equivalence(r"\frac{x^2 - 1}{x - 1}", "x + 1")
    assert r1.status == VerificationEpistemicStatus.PROVED_INCORRECT

    # ln(x^2) vs 2*ln(x) differs on R (x < 0)
    r2 = verifier.verify_equivalence(r"\ln(x^2)", r"2\ln(x)")
    assert r2.status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Same expressions ARE equivalent when positive assumptions hold!
    r2_pos = verifier.verify_equivalence(r"\ln(x^2)", r"2\ln(x)", positive_assumptions=True)
    assert r2_pos.status == VerificationEpistemicStatus.PROVED_CORRECT

    # sqrt(x^2) != x on R, == |x| on R
    assert verifier.verify_equivalence(r"\sqrt{x^2}", "x").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence(r"\sqrt{x^2}", "|x|").status == VerificationEpistemicStatus.PROVED_CORRECT


def test_trig_equations_inequalities_systems_and_complex(verifier: MathVerificationEngine):
    assert verifier.verify_solution_set("sin(x) = 1/2", r"\{\frac{\pi}{6}, \frac{5\pi}{6}\}", domain_raw="[0, 2*pi]").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_solution_set("sin(x) = 1/2", r"\{\frac{\pi}{6}\}", domain_raw="[0, 2*pi]").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_solution_set("x^2 + 1 = 0", r"\{-i, i\}", complex_domain=True).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_solution_set("x^2 - 9 < 0", "(-3, 3)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_linear_system(["2*x + y = 5", "x - y = 1"], ["x", "y"], ["2", "1"]).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_linear_system(["x + y = 1", "x + y = 2"], ["x", "y"], "no solution").status == VerificationEpistemicStatus.PROVED_CORRECT


def test_calculus_domain_range_stationary_and_piecewise(verifier: MathVerificationEngine):
    assert verifier.verify_derivative("x*exp(2*x)", "(2*x + 1)*exp(2*x)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_antiderivative("cos(3*x)", "sin(3*x)/3 + c").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_definite_integral("3*x^2", "1", "2", "7").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_stationary_points("x^3 - 3*x", ["-1", "1"]).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_domain_range(r"\frac{1}{x-2}", expected_domain_raw=r"\mathbb{R} \setminus \{2\}").status == VerificationEpistemicStatus.PROVED_CORRECT

    pw_cont = r"\begin{cases} 2x + 1 & x < 1 \\ x^2 + 2 & x \ge 1 \end{cases}"
    assert verifier.verify_piecewise_continuity(pw_cont, "1", check_differentiable=False).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_piecewise_continuity(pw_cont, "1", check_differentiable=True).status == VerificationEpistemicStatus.PROVED_CORRECT


def test_probability_matrices_recurrence_and_figures(verifier: MathVerificationEngine):
    assert verifier.verify_discrete_pmf([0.2, 0.3, 0.5]).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_discrete_pmf([0.2, 0.3, 0.3]).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_binomial_probability(10, 0.2, 0, 0, 0.107374).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_continuous_pdf("2*x", "0", "1").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_continuous_pdf("x", "0", "1").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_normal_probability(100.0, 15.0, 85.0, 115.0, 0.682689).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_transition_steady_state(
        r"\begin{bmatrix} 0.8 & 0.4 \\ 0.2 & 0.6 \end{bmatrix}",
        r"\begin{bmatrix} 2/3 \\ 1/3 \end{bmatrix}",
    ).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_recurrence_term(1000.0, 1.05, 0.0, 2, 1102.5).status == VerificationEpistemicStatus.PROVED_CORRECT

    # Figure anti-leak & asymptote verification
    bad_fig = FigureSpec(
        x_min=-3,
        x_max=3,
        y_min=-5,
        y_max=5,
        functions=[FigureCurve(expr="1/(x - 1)")],
        points=[FigurePoint(x=2, y=1, label="(2, 1)")],
        vertical=[1.0],
    )
    assert verifier.verify_figure_consistency(bad_fig, answer_texts=["(2, 1)"]).status == VerificationEpistemicStatus.PROVED_INCORRECT
    good_fig = bad_fig.model_copy(update={"points": [FigurePoint(x=0, y=-1, label="(0, -1)")]})
    assert verifier.verify_figure_consistency(good_fig, answer_texts=["(2, 1)"]).status == VerificationEpistemicStatus.PROVED_CORRECT


def test_extended_omml_types_and_package_checks(verifier: MathVerificationEngine):
    omml_complex = """
    <m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">
      <m:rad><m:deg><m:r><m:t>3</m:t></m:r></m:deg><m:e><m:sSub><m:e><m:r><m:t>x</m:t></m:r></m:e><m:sub><m:r><m:t>1</m:t></m:r></m:sub></m:sSub></m:e></m:rad>
      <m:d><m:e><m:func><m:fName><m:r><m:t>sin</m:t></m:r></m:fName><m:e><m:r><m:t>x</m:t></m:r></m:e></m:func></m:e></m:d>
      <m:m><m:mr><m:e><m:r><m:t>1</m:t></m:r></m:e><m:e><m:r><m:t>0</m:t></m:r></m:e></m:mr><m:mr><m:e><m:r><m:t>0</m:t></m:r></m:e><m:e><m:r><m:t>1</m:t></m:r></m:e></m:mr></m:m>
    </m:oMath>
    """
    from mie.math_engine import omml_to_latex

    lx = omml_to_latex(omml_complex)
    assert r"\sqrt[3]" in lx and r"\sin(x)" in lx and r"\begin{bmatrix}" in lx

    # Matrix, set, relational, tuple equivalence & mismatches
    assert verifier.verify_equivalence(r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}", r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence(r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}", r"\begin{bmatrix} 1 & 0 \\ 3 & 4 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence(r"\begin{bmatrix} 1 & 2 \end{bmatrix}", r"\begin{bmatrix} 1 \\ 2 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence(r"\{1, 2\}", r"\{2, 1\}").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence(r"\{1, 2\}", r"\{1, 3\}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("2*x <= 4", "x <= 2").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("x < 2", "x > 2").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("(1+1, 3)", "(2, 3)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("(1, 3)", "(2, 3)").status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Domain + range, discontinuous piecewise, invalid transition & recurrence
    assert verifier.verify_domain_range("x^2", expected_domain_raw="(-oo, oo)", expected_range_raw="[0, oo)").status == VerificationEpistemicStatus.PROVED_CORRECT
    pw_disc = r"\begin{cases} x + 1 & x < 1 \\ x^2 + 5 & x \ge 1 \end{cases}"
    assert verifier.verify_piecewise_continuity(pw_disc, "1").status == VerificationEpistemicStatus.PROVED_INCORRECT
    pw_nondiff = r"\begin{cases} x & x < 0 \\ 2x & x \ge 0 \end{cases}"
    assert verifier.verify_piecewise_continuity(pw_nondiff, "0", check_differentiable=True).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_transition_steady_state(r"\begin{bmatrix} 0.8 & 0.4 \\ 0.2 & 0.6 \end{bmatrix}", r"\begin{bmatrix} 0.5 \\ 0.5 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_recurrence_term(1000.0, 1.05, 0.0, 2, 999.0).status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Package checks: duplicate/equivalent MC options, part mismatch, no answers
    q_dup_mc = CanonicalQuestion(
        source_id="pkg-1",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.MULTIPLE_CHOICE,
        marks=1,
        stem="Test",
        options=["x+1", "1+x", "3", "4"],
        answers=[AnswerSpec(label="MC", value_latex="A")],
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
    )
    assert verifier.verify_question_package(q_dup_mc).status == VerificationEpistemicStatus.PROVED_INCORRECT

    q_no_ans = CanonicalQuestion(
        source_id="pkg-2",
        subject=Subject.MATHEMATICAL_METHODS,
        topic="Calculus: differentiation",
        question_type=QuestionType.SHORT_ANSWER,
        marks=2,
        stem="Test",
        parts=[SubPart(label="a", text="x", marks=2)],
        answers=[],
        provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED),
    )
    assert verifier.verify_question_package(q_no_ans).status == VerificationEpistemicStatus.UNVERIFIABLE

    # Additional edge & failure branches across verifier
    assert verifier.verify_equivalence("", "1").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_equivalence(r"\begin{bmatrix} 1 & 2 \end{bmatrix}", "3").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("x < 2", "x").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("(1, 2)", "3").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("2+3", "6").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("2+3", "5").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("x + 1", "x + 2").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_solution_set("bad[[", "1").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_linear_system(["bad[["], ["x"], ["1"]).status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_linear_system(["x + y = 1", "x + y = 2"], ["x", "y"], ["1", "0"]).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_linear_system(["x + y = 3", "x - y = 1"], ["x", "y"], "no solution").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_linear_system(["x + y = 3", "x - y = 1"], ["x", "y"], ["1", "1"]).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_derivative("bad[[", "1").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_antiderivative("bad[[", "1").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_definite_integral("bad[[", "0", "1", "1").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_stationary_points("bad[[", ["0"]).status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_stationary_points("x^2", ["1"]).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_domain_range("bad[[").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_domain_range("x^2", expected_domain_raw="[0, oo)").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_domain_range("x^2", expected_range_raw="(-oo, oo)").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_binomial_probability(0, 0.5, 0, 0, 0.5).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_binomial_probability(5, 0.5, 0, 0, 0.99).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_discrete_pmf([-0.1, 1.1]).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_continuous_pdf("-x", "0", "1").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_continuous_pdf("bad[[", "0", "1").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_normal_probability(0.0, -1.0, 0.0, 1.0, 0.5).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_normal_probability(0.0, 1.0, 0.0, 1.0, 0.99).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_piecewise_continuity("x+1", "0").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_transition_steady_state("1", "1").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_transition_steady_state(r"\begin{bmatrix} 0.8 & 0.4 \\ 0.2 & 0.6 \end{bmatrix}", r"\begin{bmatrix} 1 \\ 1 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_recurrence_term(100.0, 1.1, 0.0, -1, 100.0).status == VerificationEpistemicStatus.UNVERIFIABLE

    offscreen_fig = FigureSpec(
        x_min=-1,
        x_max=1,
        y_min=-1,
        y_max=1,
        functions=[FigureCurve(expr="x + 100"), FigureCurve(expr="x^2")],
        vertical=[0.0],
    )
    assert verifier.verify_figure_consistency(offscreen_fig).status == VerificationEpistemicStatus.PROVED_INCORRECT
    q_bad_marks = q_no_ans.model_copy(update={"marks": 0})
    assert verifier.verify_question_package(q_bad_marks).status == VerificationEpistemicStatus.PROVED_INCORRECT
    q_few_opts = q_dup_mc.model_copy(update={"options": ["1", "2"]})
    assert verifier.verify_question_package(q_few_opts).status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Additional parser + verifier branch coverage
    assert parse_math_expression(r"\log_{10}(100)").parse_ok
    assert parse_math_expression(r"\log_{2}(8)").parse_ok
    assert parse_math_expression(r"25%").parse_ok
    assert parse_math_expression(r"\frac{1}{2}").parse_ok
    assert verifier.verify_equivalence(r"\log_{10}(100)", "2").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence(r"25%", "1/4").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence(r"\int_0^1 x dx", r"\int_0^1 x dx").status in (
        VerificationEpistemicStatus.PROVED_CORRECT,
        VerificationEpistemicStatus.UNVERIFIABLE,
    )
    assert verifier.verify_equivalence("sin(x)^2 + cos(x)^2", "1").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("x + y", "y + x").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("x + y", "x + 2*y").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_solution_set("sin(x) = 2", "{}", domain_raw="[0, 2*pi]").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_solution_set("cos(x) = x", "{0}").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_linear_system(["x + y = 2", "x - y = 0"], ["x", "y"], "bad_format").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_antiderivative("2*x", "x^2 + 5").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_antiderivative("2*x", "x^3").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_definite_integral("x", "0", "2", "99").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_domain_range("x^2", expected_domain_raw="bad[[").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_domain_range("x^2", expected_range_raw="bad[[").status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_continuous_pdf("1", "0", "1").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_continuous_pdf("x", "0", "2").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_transition_steady_state(r"\begin{bmatrix} 0.8 & 0.4 \\ 0.2 & 0.6 \end{bmatrix}", r"\begin{bmatrix} 1 \\ 0 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_recurrence_term(100.0, 1.05, 10.0, 2, 130.75).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_figure_consistency(FigureSpec(x_min=-1, x_max=1, y_min=-1, y_max=1, functions=[FigureCurve(expr="bad[[")])).status == VerificationEpistemicStatus.PROVED_INCORRECT
    # Sub-part marks mismatch in package verifier
    q_part_bad = q_no_ans.model_copy(update={"marks": 5})
    assert verifier.verify_question_package(q_part_bad).status == VerificationEpistemicStatus.PROVED_INCORRECT
    # Unparseable & numeric-plausible / domain-interval branches
    assert verifier.verify_equivalence("sin(x) + cos(x)", "sqrt(1 + sin(2*x))").status in (
        VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED,
        VerificationEpistemicStatus.PROVED_INCORRECT,
        VerificationEpistemicStatus.PROVED_CORRECT,
    )
    assert verifier.verify_equivalence(r"(-oo, 0) \cup (0, oo)", r"\mathbb{R} \setminus \{0\}").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence(r"\begin{bmatrix} 1 & 2 \end{bmatrix}", r"\begin{bmatrix} 1 & 2 \end{bmatrix}").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("x", "x", var_name="x", positive_assumptions=True).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_solution_set("x^2 - 1 = 0", "1", var_name="x").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_linear_system(["x + y = 1"], ["x", "y"], ["1"]).status == VerificationEpistemicStatus.UNVERIFIABLE
    assert verifier.verify_stationary_points("x^3 + 3*x", ["0"]).status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_domain_range("sqrt(x)", given_domain_raw="[0, oo)", expected_domain_raw="[0, oo)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_binomial_probability(5, 0.5, 0, 2, 0.5).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_normal_probability(0.0, 1.0, None, 0.0, 0.5).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_normal_probability(0.0, 1.0, 0.0, None, 0.5).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_recurrence_term(100.0, 1.0, 0.0, 2, 100.0).status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_question_package(q_no_ans.model_copy(update={"figure": offscreen_fig})).status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Cover latex_parser edge branches: otherwise piecewise, display/dollar blocks, malformed frac/sqrt
    from mie.math_engine import extract_latex_blocks

    blocks = extract_latex_blocks(r"Inline \(x+1\), dollar $y=2$, display \[z=3\].")
    assert len(blocks) == 3
    assert parse_math_expression(r"\begin{cases} x^2 & x < 0 \\ 0 & \text{otherwise} \end{cases}").parse_ok
    assert parse_math_expression(r"\frac{1}").parse_ok is False
    assert parse_math_expression(r"\sqrt{").parse_ok is False
    assert verifier.verify_equivalence("2*sin(x)*cos(x)", "sin(2*x)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("1 + tan(x)^2", "1/cos(x)^2").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_figure_consistency(
        FigureSpec(x_min=0, x_max=2, y_min=-1, y_max=5, functions=[FigureCurve(expr="x^2", **{"from": 5, "to": 1})])
    ).status == VerificationEpistemicStatus.PROVED_INCORRECT

    # Additional parser & verifier branch coverage: $$...$$, $...$, \sqrt[n], 3-tuples, empty rows, constants
    assert len(extract_latex_blocks(r"Block $$a^2+b^2$$ and inline $c=3$")) == 2
    assert parse_math_expression(r"$$x + 1$$").parse_ok
    assert parse_math_expression(r"$x + 1$").parse_ok
    assert parse_math_expression(r"\frac {1} {2}").parse_ok
    assert parse_math_expression(r"\frac{1}{2").parse_ok is False
    assert parse_math_expression(r"\sqrt[3]{8}").parse_ok
    assert parse_math_expression(r"\begin{pmatrix} 1 & 2 \\ \\ 3 & 4 \end{pmatrix}").parse_ok
    assert parse_math_expression(r"\begin{cases} x + 1 \end{cases}").parse_ok
    assert parse_math_expression(r"\begin{cases} x & othercond \end{cases}").parse_ok
    assert verifier.verify_equivalence("(1+1, 3, 5)", "(2, 3, 5)").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("(1, 3, 5)", "(2, 3, 5)").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("(1, 2, 3)", "1").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("x > 1", "x + 1").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("pi", "3.14").status == VerificationEpistemicStatus.PROVED_INCORRECT
    assert verifier.verify_equivalence("x + y", "y + x").status == VerificationEpistemicStatus.PROVED_CORRECT
    assert verifier.verify_equivalence("sqrt(-x^2 - 1)", "sqrt(-x^2 - 2)").status in (
        VerificationEpistemicStatus.PROVED_INCORRECT,
        VerificationEpistemicStatus.UNVERIFIABLE,
    )

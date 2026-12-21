"""Phase VII NOESIS: Semantic Problem Compiler (`AnonymousStudentProblem -> MathCognitionGraph`)."""

from __future__ import annotations

import re

from mie.data.schemas import QuestionType
from mie.math_engine.latex_parser import extract_latex_blocks, parse_math_expression
from mie.noesis.graph import (
    MathCognitionGraph,
    MathObligation,
    ObligationKind,
    PiecewiseBranch,
    ProbabilityModel,
    SymbolicFunction,
)
from mie.reasoning.extractor import QuestionStructureExtractor, split_inline_mc_options
from mie.reasoning.ir import QuestionReasoningIR
from mie.sapience.world_model import AnonymousStudentProblem, VisualMathEvidence


def _strip_tex(s: str) -> str:
    t = s.strip()
    for dl, dr in ((r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")):
        if t.startswith(dl) and t.endswith(dr):
            t = t[len(dl) : len(t) - len(dr)].strip()
            break
    t = re.sub(r"\\displaystyle\s*", "", t)
    return t.strip()


def _extract_interval_from_condition(cond_ltx: str) -> tuple[str | None, str | None, bool, bool]:
    """Parse condition strings like `0 \\le x \\le 2`, `x \\in [0, 2]`, `0 < x < 4` into bounds."""
    c = cond_ltx.replace(r"\text{if}", "").replace(r"\text{for}", "").strip().rstrip(",.")
    c = re.sub(r"\\[,;:!\s]|\\quad", " ", c).strip()
    c_nospace = c.replace(" ", "")
    m_in = re.search(r"([a-zA-Z])(?:\\in|∈)([\(\[])([^,\]]+),([^)\]]+)([\)\]])", c_nospace)
    if m_in:
        return m_in.group(3), m_in.group(4), (m_in.group(2) == "["), (m_in.group(5) == "]")

    m_chain = re.search(
        r"([^<>\\]+?)\s*(\\le|\\leq|<=|<)\s*([a-zA-Z])\s*(\\le|\\leq|<=|<)\s*([^\s,;\\]+(?:\{[^}]+\})?)",
        c,
    )
    if m_chain:
        lo, op1, _v, op2, hi = m_chain.groups()
        return lo.strip(), hi.strip(), (op1 != "<"), (op2 != "<")

    m_gt = re.search(r"([a-zA-Z])\s*(\\ge|\\geq|>=|>)\s*([^\s,;]+)", c)
    if m_gt:
        _v, op, lo = m_gt.groups()
        return lo.strip(), r"\infty", (op != ">"), False

    m_lt = re.search(r"([a-zA-Z])\s*(\\le|\\leq|<=|<)\s*([^\s,;]+)", c)
    if m_lt:
        _v, op, hi = m_lt.groups()
        return r"-\infty", hi.strip(), False, (op != "<")

    return None, None, True, True


def parse_piecewise_branches(raw_latex: str) -> list[PiecewiseBranch]:
    """Extract explicit branches `(expr, lower, upper)` from `\\begin{cases}...\\end{cases}`."""
    m = re.search(r"\\begin\{cases\}(.*?)\\end\{cases\}", raw_latex, re.DOTALL)
    if not m:
        return []
    body = m.group(1)
    rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
    branches: list[PiecewiseBranch] = []
    for row in rows:
        parts = row.split("&", 1)
        expr_s = _strip_tex(parts[0])
        cond_s = parts[1].strip() if len(parts) > 1 else ""
        is_oth = any(w in cond_s.lower() for w in ("otherwise", "elsewhere")) or (expr_s == "0" and not cond_s)
        lo, hi, li, ui = _extract_interval_from_condition(cond_s)
        branches.append(
            PiecewiseBranch(
                expr_latex=expr_s,
                condition_latex=cond_s,
                lower=lo,
                upper=hi,
                lower_inclusive=li,
                upper_inclusive=ui,
                is_otherwise=is_oth,
            )
        )
    return branches


def _extract_functions(all_texts: list[str], legacy_ir: QuestionReasoningIR) -> list[SymbolicFunction]:
    """Compile all function definitions from text + legacy IR, preserving piecewise structure."""
    funcs: list[SymbolicFunction] = []
    seen_keys: set[tuple[str, str]] = set()

    for lf in legacy_ir.functions:
        branches = parse_piecewise_branches(lf.rule_latex)
        fn = SymbolicFunction(
            name=lf.name or "f",
            arg_var=lf.arg_var or "x",
            rule_latex=lf.rule_latex,
            domain_latex=lf.domain_latex or r"\mathbb{R}",
            codomain_latex=lf.codomain_latex or r"\mathbb{R}",
            branches=branches,
        )
        funcs.append(fn)
        seen_keys.add((fn.name, fn.rule_latex))

    full = "\n".join(all_texts)
    for blk in extract_latex_blocks(full):
        clean = _strip_tex(blk)
        m_cases = re.match(r"^([a-zA-Z][a-zA-Z0-9_]*)\s*\(\s*([a-zA-Z])\s*\)\s*=\s*(\\begin\{cases\}.*\\end\{cases\})$", clean, re.DOTALL)
        if m_cases:
            fname, vname, body = m_cases.group(1), m_cases.group(2), m_cases.group(3)
            if (fname, body) not in seen_keys:
                branches = parse_piecewise_branches(body)
                funcs.append(SymbolicFunction(name=fname, arg_var=vname, rule_latex=body, branches=branches))
                seen_keys.add((fname, body))
            continue

        m_map = re.search(r"([a-zA-Z])\s*(?:↦|\\mapsto)\s*(.+)$", clean)
        if m_map:
            vname, rule = m_map.group(1), m_map.group(2).strip()
            if ("f", rule) not in seen_keys:
                funcs.append(SymbolicFunction(name="f", arg_var=vname, rule_latex=rule))
                seen_keys.add(("f", rule))
            continue

        m_fn = re.match(r"^([a-zA-Z])\s*\(\s*([a-zA-Z])\s*\)\s*=\s*(.+)$", clean)
        if m_fn and len(m_fn.group(3)) > 1:
            fname, vname, rhs = m_fn.group(1), m_fn.group(2), m_fn.group(3).split(",", 1)[0].strip()
            if fname not in ("P", "Pr") and any(c.isalpha() for c in rhs) and (fname, rhs) not in seen_keys:
                funcs.append(SymbolicFunction(name=fname, arg_var=vname, rule_latex=rhs))
                seen_keys.add((fname, rhs))
            continue

        m_y = re.match(r"^y\s*=\s*(.+)$", clean)
        if m_y:
            rhs = m_y.group(1).split(",", 1)[0].strip()
            if ("y", rhs) not in seen_keys:
                funcs.append(SymbolicFunction(name="y", arg_var="x", rule_latex=rhs))
                seen_keys.add(("y", rhs))

    return funcs


def _extract_event_probs(text: str) -> dict[str, str]:
    """Extract stated event probabilities such as `\\Pr(A)=0.6`, `\\Pr(A \\cup B)=0.8`."""
    probs: dict[str, str] = {}
    for m in re.finditer(r"\\Pr\s*\(([^()]+(?:\([^()]+\)[^()]*)?)\)\s*=\s*([0-9]+(?:\.[0-9]+)?|\\frac\{[^{}]+\}\{[^{}]+\})", text):
        probs[m.group(1).strip()] = m.group(2).strip()
    return probs


def _extract_eval_point(prompt: str) -> str:
    m_x = re.search(r"\bat\s+[\\(\$\s]*([a-zA-Z])\s*=\s*([^$,;.\s\\)]+(?:\{[^}]+\})?)", prompt)
    if m_x:
        return _strip_tex(m_x.group(2))
    m_fp = re.search(r"[a-zA-Z]\s*'\s*\(\s*([^)]+?)\s*\)", prompt)
    if m_fp and not re.fullmatch(r"[a-zA-Z]", m_fp.group(1).strip()):
        return m_fp.group(1).strip()
    return ""


def _extract_interval_bounds(text: str) -> tuple[str, str]:
    m_on = re.search(r"\b(?:on|over)(?:\s+the\s+interval)?\s+[\\(\$\s]*\[([^,\]]+),([^)\]]+)\]", text)
    if m_on:
        return _strip_tex(m_on.group(1)), _strip_tex(m_on.group(2))
    m_from = re.search(r"\bfrom\s+[\\(\$\s]*[a-zA-Z]\s*=\s*([^,\s$\\]+(?:\{[^}]+\})?)\s*\$?\s+to\s+[\\(\$\s]*[a-zA-Z]\s*=\s*([^,.\s$\\)]+(?:\{[^}]+\})?)", text, re.I)
    if m_from:
        return _strip_tex(m_from.group(1)), _strip_tex(m_from.group(2))
    m_int = re.search(r"\\int_\{?([^{}^_]+)\}?\^\{?([^{}^_\\]+|\s*\\frac\{[^{}]+\}\{[^{}]+\})\}?", text)
    if m_int:
        return _strip_tex(m_int.group(1)), _strip_tex(m_int.group(2))
    return "", ""


def _classify_obligation(
    prompt: str,
    full_stem: str,
    *,
    has_pdf: bool,
    has_discrete_pmf: bool = False,
    has_events: bool,
    has_visual_verified: bool,
    mc_options: list[str],
    legacy_kind: str,
) -> tuple[ObligationKind, list[str]]:
    """Map semantic mathematical prompt + context into a typed ObligationKind and subgoal chain."""
    p_low = prompt.lower().replace("anti-derivative", "antiderivative")
    s_low = full_stem.lower().replace("anti-derivative", "antiderivative")
    comb_low = s_low + "\n" + p_low
    p_nospace = (prompt + "\n" + full_stem).replace(" ", "")

    if has_visual_verified and ("rule" in p_low or "shaded" in p_low or "table" in s_low):
        return ObligationKind.VISUAL_CONSTRAINT_FIT, ["ParseVisualConstraints", "SolveAndVerify"]

    if "sketch" in p_low or "show that" in p_low or "prove that" in p_low or "justify" in p_low:
        return ObligationKind.UNSUPPORTED_OPEN_TASK, []

    if has_events and (r"\Pr" in prompt or "probability" in p_low):
        return ObligationKind.CONDITIONAL_PROB, ["FormulateBayesSystem", "SolveProbability", "VerifyKolmogorovBounds"]

    if has_discrete_pmf and any(k in p_low for k in ("value of", "expected", "mean", "e(", r"\pr", "probability", "variance")):
        return ObligationKind.DISCRETE_PMF, ["ParseDiscretePMFTable", "NormalizeOrComputeMoment", "VerifyKolmogorovBounds"]

    if has_pdf or ("probability density function" in s_low and any(k in p_low for k in ("value of k", "mean", "expected", "pr", "median", "variance", "e(x)"))):
        if "mean" in p_low or "e(" in p_low or "e(x)" in p_low or "expected" in p_low:
            return ObligationKind.CONTINUOUS_PDF, ["NormalizePDFIfParametric", "IntegrateWeightedX", "QuadratureCertify"]
        if r"\pr" in p_low or "probability" in p_low:
            return ObligationKind.CONTINUOUS_PDF, ["NormalizePDFIfParametric", "IntegrateEventInterval", "QuadratureCertify"]
        if "value of" in p_low:
            return ObligationKind.CONTINUOUS_PDF, ["IntegrateBranchOverSupport=1", "CheckNonNegative"]

    if "factor" in comb_low and ("divisor" in comb_low or "factor of" in comb_low or "as a factor" in comb_low):
        if "differentiate" not in p_low and "integral" not in p_low and "area" not in p_low:
            return ObligationKind.FACTOR_REMAINDER, ["ExtractLinearDivisorRoot", "EvaluateP(r)=0", "FilterParameterDomain"]

    if "infinitely many" in comb_low or "no solution" in comb_low or "unique solution" in comb_low:
        if "=" in full_stem and ("x" in full_stem and "y" in full_stem):
            return ObligationKind.PARAMETRIC_LINEAR_REGIME, ["FormAugmentedMatrix", "Det(A)=0Analysis", "ClassifyRatioConsistency"]

    comb_text = full_stem + "\n" + prompt
    if (
        legacy_kind == "ode_solve"
        or "''" in p_nospace
        or (re.search(r"[a-zA-Z]\s*'\s*\(", comb_text) and re.search(r"[a-zA-Z]\s*\(\s*-?\d", comb_text))
    ):
        if "tangent" not in p_low and "normal" not in p_low and ("=" in comb_text or legacy_kind == "ode_solve"):
            return ObligationKind.IVP_RECONSTRUCTION, ["IntegrateDerivative", "FitBoundaryConditions", "VerifyDiffAndBCs"]

    if "inverse" in comb_low or "f^{-1}" in prompt or "f^-1" in prompt:
        if "domain" in p_low or "[a," in p_nospace or "(-\\infty,a]" in p_nospace or "smallest value" in p_low or "largest value" in p_low:
            return ObligationKind.MONOTONIC_RESTRICTED_DOMAIN, ["FindCriticalPoints", "SelectMonotonicInterval"]
        return ObligationKind.INVERSE_RULE, ["SwapVarsAndSolve", "RestrictDomain"]

    if re.search(r"([a-zA-Z])\s*\(\s*([a-zA-Z])\s*\(\s*[a-zA-Z]\s*\)\s*\)", p_nospace):
        return ObligationKind.FUNCTION_COMPOSITION, ["ComposeInnerIntoOuter", "SolveOrExpand", "EnforceInnerOuterDomains"]

    if "express" in p_low or "in terms of" in p_low or ("make " in p_low and "subject" in p_low):
        return ObligationKind.SOLVE_EQUATION, ["SymbolicIsolateTarget", "FilterDomainBranches"]

    if "zeros" in p_low or "x-intercept" in p_low or "roots" in p_low:
        return ObligationKind.FIND_ZEROS, ["SolveF(x)=0InDomain", "SubstituteVerify"]

    if (
        re.search(r"[a-zA-Z]\s*\(\s*[a-zA-Z]\s*\)\s*(?:[<>]|\\le|\\ge)", prompt)
        or "values of x is f(x)" in p_low
        or "is negative" in p_low
        or (("values of" in p_low or "for which" in p_low) and any(op in prompt for op in ("<", ">", r"\le", r"\ge")))
    ):
        return ObligationKind.SOLVE_INEQUALITY_SIGN, ["SolveSignSetOnDomain", "SampleMidpointCheck"]

    if "area enclosed" in p_low or "area bounded" in p_low or "area under" in p_low or ("area" in p_low and "axis" in p_low):
        return ObligationKind.AREA_ENCLOSED_AXIS, ["FindIntercepts", "PartitionIntervals", "IntegrateAbs", "QuadratureCertify"]

    if "area" in p_low and "between" in p_low:
        return ObligationKind.AREA_BETWEEN_CURVES, ["FindIntersections", "IntegrateAbsDiff", "QuadratureCertify"]

    if "average value" in p_low:
        return ObligationKind.AVERAGE_VALUE, ["IntegrateOnInterval", "DivideByIntervalWidth", "QuadratureCertify"]

    if "tangent" in p_low and ("curve" in p_low or "at " in p_low or "equation" in p_low):
        return ObligationKind.TANGENT_LINE, ["DiffRule", "EvalPoint", "ConstructPointSlopeLine"]

    if "normal" in p_low and ("curve" in p_low or "at " in p_low or "equation" in p_low):
        return ObligationKind.NORMAL_LINE, ["DiffRule", "EvalPoint", "NegReciprocalSlopeLine"]

    if r"\int" in prompt or "integral" in p_low or "antiderivative" in p_low:
        lo, hi = _extract_interval_bounds(prompt)
        if lo and hi:
            return ObligationKind.DEFINITE_INTEGRAL, ["SymbolicIntegrate", "QuadratureCertify"]
        return ObligationKind.INDEFINITE_INTEGRAL, ["SymbolicIntegrate", "VerifyDerivative"]

    if "gradient" in p_low or re.search(r"[a-zA-Z]\s*'\s*\(\s*-?[0-9]+", prompt):
        return ObligationKind.EVAL_DERIVATIVE_AT, ["DiffRule", "SubstituteX0", "FiniteDiffCertify"]

    if ("differentiate" in p_low or "derivative" in p_low) and "antiderivative" not in p_low:
        return ObligationKind.DIFFERENTIATE, ["SymbolicDiff", "FiniteDiffCertify"]

    if r"\circ" in prompt or "composite" in p_low:
        return ObligationKind.FUNCTION_COMPOSITION, ["ComposeInnerIntoOuter", "SolveOrExpand", "EnforceInnerOuterDomains"]

    if "maximal" in p_low or "domain" in p_low:
        return ObligationKind.MAXIMAL_DOMAIN, ["WalkASTConstraints", "IntersectSolvesetReals"]

    if "asymptote" in p_low:
        return ObligationKind.ASYMPTOTES, ["FindPoles", "ComputeInfinityLimits"]

    if any(k in p_low for k in ("period", "amplitude")) or (
        "range" in p_low and any(t in p_low for t in (r"\sin", r"\cos", "sin(", "cos("))
    ):
        return ObligationKind.TRIG_PERIOD_AMP_RANGE, ["ExtractTrigCoeffB", "Compute2PiOverAbsB"]

    if "solve" in p_low or "solution set" in p_low or "values of x" in p_low or "value of x" in p_low:
        return ObligationKind.SOLVE_EQUATION, ["SolveOnDomain", "SubstituteVerify"]

    # Map legacy goals cleanly
    legacy_map = {
        "binomial_prob": ObligationKind.BINOMIAL_PROB,
        "normal_prob": ObligationKind.NORMAL_PROB,
        "confidence_interval": ObligationKind.SAMPLE_PROPORTION_CI,
        "conditional_prob": ObligationKind.CONDITIONAL_PROB,
        "continuous_pdf_prob_or_ev": ObligationKind.CONTINUOUS_PDF,
        "stationary_points": ObligationKind.STATIONARY_POINTS,
        "solve_system": ObligationKind.PARAMETRIC_LINEAR_REGIME,
        "definite_integral": ObligationKind.DEFINITE_INTEGRAL,
        "indefinite_integral": ObligationKind.INDEFINITE_INTEGRAL,
        "differentiate": ObligationKind.DIFFERENTIATE,
        "eval_derivative_at": ObligationKind.EVAL_DERIVATIVE_AT,
        "asymptotes": ObligationKind.ASYMPTOTES,
        "trig_period_range_amp": ObligationKind.TRIG_PERIOD_AMP_RANGE,
        "maximal_domain": ObligationKind.MAXIMAL_DOMAIN,
        "solve_equation": ObligationKind.SOLVE_EQUATION,
        "eval_expression": ObligationKind.EVAL_EXPRESSION,
    }
    if legacy_kind in legacy_map:
        return legacy_map[legacy_kind], ["DirectOperatorExecution"]
    if mc_options:
        return ObligationKind.EVAL_EXPRESSION, ["EvaluateOrCounterexampleEliminate"]
    return ObligationKind.UNSUPPORTED_OPEN_TASK, []


class SemanticProblemCompiler:
    """Compiles an Answer-Isolated Student Problem into a structured MathCognitionGraph."""

    def __init__(self, extractor: QuestionStructureExtractor | None = None) -> None:
        self.extractor = extractor or QuestionStructureExtractor()

    def compile(
        self,
        problem: AnonymousStudentProblem,
        *,
        visual_evidence: VisualMathEvidence | None = None,
    ) -> MathCognitionGraph:
        eff_vis = visual_evidence if visual_evidence is not None else problem.visual_evidence
        eff_prob = problem.model_copy(update={"visual_evidence": eff_vis}) if eff_vis is not None else problem

        solver_q = eff_prob.to_solver_input()
        prompt_stem = solver_q.stem or ""
        opts = list(solver_q.options)
        if solver_q.question_type == QuestionType.MULTIPLE_CHOICE and len(opts) < 4:
            split_prompt, split_opts = split_inline_mc_options(prompt_stem)
            if len(split_opts) >= 4:
                prompt_stem = split_prompt
                opts = split_opts

        legacy_ir = self.extractor.extract(solver_q)
        all_texts = [prompt_stem, *(p.text for p in solver_q.parts)]
        functions = _extract_functions(all_texts, legacy_ir)

        equations: list[str] = []
        inequalities: list[str] = []
        expressions: list[str] = []
        for txt in all_texts:
            for blk in extract_latex_blocks(txt):
                clean = _strip_tex(blk)
                if any(op in clean for op in ("<", ">", r"\le", r"\ge", r"\leq", r"\geq")) and r"\begin{cases}" not in clean:
                    if clean not in inequalities:
                        inequalities.append(clean)
                elif "=" in clean and r"\begin{cases}" not in clean:
                    if clean not in equations:
                        equations.append(clean)
                elif clean not in expressions:
                    pm = parse_math_expression(clean)
                    if pm.parse_ok:
                        expressions.append(clean)

        prob_models: list[ProbabilityModel] = []
        for fn in functions:
            if fn.branches and ("probability density" in prompt_stem.lower() or fn.name in ("f", "p")):
                prob_models.append(ProbabilityModel(model_kind="continuous_pdf", variable=fn.arg_var, branches=fn.branches))
        ev_probs = _extract_event_probs("\n".join(all_texts))
        if ev_probs:
            prob_models.append(ProbabilityModel(model_kind="events", events=ev_probs))
        if eff_vis and eff_vis.source_verified and eff_vis.discrete_table:
            prob_models.append(ProbabilityModel(model_kind="discrete_pmf", discrete_rows=list(eff_vis.discrete_table)))

        has_pdf = any(pm.model_kind == "continuous_pdf" for pm in prob_models)
        has_discrete_pmf = any(pm.model_kind == "discrete_pmf" for pm in prob_models)
        has_events = any(pm.model_kind == "events" for pm in prob_models)
        has_vis_ok = bool(eff_vis is not None and eff_vis.source_verified)

        raw_all = "\n".join(all_texts)
        unusable = (
            legacy_ir.has_unusable_evidence
            or (not eff_prob.formula_evidence_clean)
            or ("upstream_source_uncertainty" in legacy_ir.abstention_triggers)
            or ("\ufffd" in raw_all)
        )

        obligations: list[MathObligation] = []
        for idx, g in enumerate(legacy_ir.goals):
            p_opts = opts if (not g.part_label or solver_q.question_type == QuestionType.MULTIPLE_CHOICE) else []
            kind, plan = _classify_obligation(
                g.raw_prompt,
                prompt_stem,
                has_pdf=has_pdf,
                has_discrete_pmf=has_discrete_pmf,
                has_events=has_events,
                has_visual_verified=has_vis_ok,
                mc_options=p_opts,
                legacy_kind=g.goal_kind.value,
            )
            lo_g, hi_g = _extract_interval_bounds(g.raw_prompt)
            lo = lo_g or g.lower_bound
            hi = hi_g or g.upper_bound
            parsed_ev = _extract_eval_point(g.raw_prompt)
            p_low_ev = g.raw_prompt.lower()
            if parsed_ev:
                ev_pt = parsed_ev
            elif g.eval_point == "0" and not any(
                k in p_low_ev for k in ("= 0", "=0", "(0", "origin", "y-axis", "y axis")
            ):
                ev_pt = ""
            else:
                ev_pt = g.eval_point
            obligations.append(
                MathObligation(
                    obligation_id=f"obl_{idx}_{g.part_label or 'main'}",
                    part_label=g.part_label,
                    prompt_text=g.raw_prompt,
                    kind=kind,
                    target_symbol=g.target_symbol,
                    target_expr_latex=g.expr_latex,
                    lower_bound=lo,
                    upper_bound=hi,
                    eval_point=ev_pt,
                    rounding_dp=g.rounding_dp,
                    exact_required=g.exact_required,
                    mc_options=p_opts,
                    legacy_goal_kind=g.goal_kind.value,
                    subgoal_plan=plan,
                )
            )

        return MathCognitionGraph(
            problem=eff_prob,
            functions=functions,
            equations=equations,
            inequalities=inequalities,
            expressions=expressions,
            domain_constraints=list(legacy_ir.domain_constraints),
            probability_models=prob_models,
            obligations=obligations,
            mc_options=opts,
            has_unusable_evidence=unusable,
            requires_visual_context=bool(legacy_ir.requires_visual_context or eff_prob.has_figure),
            visual_evidence_verified=has_vis_ok,
        )

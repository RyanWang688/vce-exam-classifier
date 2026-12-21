"""Structured Extraction of QuestionReasoningIR from Answer-Free Exam Questions (Operation NEXUS P2)."""

from __future__ import annotations

import re

from mie.data.schemas import QuestionType
from mie.math_engine.latex_parser import extract_latex_blocks
from mie.math_semantic.parser import parse_to_canonical_ir
from mie.reasoning.ir import (
    FunctionSpec,
    GivenFact,
    GoalKind,
    PartDependencyEdge,
    ProbabilityModelSpec,
    QuestionReasoningIR,
    SolveGoal,
    SolverInputQuestion,
)

# Visual-dependency cues that block pure-symbolic solving unless explicit formulas specify the object
_VISUAL_ONLY_RE = re.compile(
    r"(?:diagram|graph|figure|sketch|shaded\s+region|slope\s+field|direction\s+field|argand\s+diagram|"
    r"table\s+below|shown\s+(?:above|below|opposite)|as\s+shown)\b",
    re.I,
)
_OCR_CORRUPT_RE = re.compile(
    r"\ufffd|(?:LIIHUHQWLDWH|GLIIHUHQWLDWH|PDUNV|UHVSHFW|FRQWLQXHG|3DUWV|HYHQWV)",
)
_OPEN_PROOF_RE = re.compile(r"\b(?:show\s+that|prove\s+that|verify\s+that|explain\s+why)\b", re.I)
_SKETCH_REQUIRED_RE = re.compile(r"\b(?:sketch\s+the\s+graph|on\s+the\s+axes\s+(?:below|above|provided)|draw\s+the\s+graph)\b", re.I)


def split_inline_mc_options(stem: str) -> tuple[str, list[str]]:
    """Extract inline A..E multiple-choice options when PDF segmentation left them in `stem`."""
    pat = re.compile(
        r"(?:^|\n|\s)(?:\\(?:mathbf|textbf|mathrm)\s*\{\s*)?([A-E])(?:\s*\})?\s*\.\s*(?:\\quad|\\qquad|\s+)"
    )
    matches = list(pat.finditer(stem or ""))
    if len(matches) < 4:
        return stem, []
    # Find contiguous A, B, C, D[, E] tail
    by_letter: dict[str, list[re.Match[str]]] = {}
    for m in matches:
        by_letter.setdefault(m.group(1), []).append(m)
    if not all(ch in by_letter for ch in ("A", "B", "C", "D")):
        return stem, []
    seq: list[re.Match[str]] = []
    pos = -1
    for ch in ("A", "B", "C", "D", "E"):
        cands = [m for m in by_letter.get(ch, []) if m.start() > pos]
        if ch in ("A", "B", "C", "D") and not cands:
            return stem, []
        if cands:
            chosen = cands[-1] if ch == "A" else cands[0]
            seq.append(chosen)
            pos = chosen.end()
    if len(seq) < 4:
        return stem, []
    prompt = stem[: seq[0].start()].strip()
    opts: list[str] = []
    for i, m in enumerate(seq):
        end_i = seq[i + 1].start() if i + 1 < len(seq) else len(stem)
        opts.append(stem[m.end() : end_i].strip())
    return prompt, opts


def _extract_rounding(text: str) -> tuple[int | None, bool]:
    low = text.lower()
    m_dp = re.search(r"(\d+)\s*decimal\s+places?", low)
    if m_dp:
        return int(m_dp.group(1)), False
    if "nearest" in low or "approximate" in low or "correct to" in low:
        return 4, False
    return None, True


def _extract_interval_from_text(text: str) -> tuple[str, str]:
    m_iv = re.search(r"(?:on|over|in|between|from)\s+(?:x\s*\\in\s*)?([\[(][^,;\]]+,[^;\])]+[\])])", text)
    if m_iv:
        inner = m_iv.group(1)[1:-1]
        parts = inner.split(",", 1)
        if len(parts) == 2:
            return parts[0].strip(), parts[1].strip()
    m_bt = re.search(r"(?:from|between)\s+([A-Za-z0-9\\\-/\^\{\}\.]+)\s+(?:to|and)\s+([A-Za-z0-9\\\-/\^\{\}\.]+)", text, re.I)
    if m_bt:
        return m_bt.group(1).strip(), m_bt.group(2).strip()
    m_ch = re.search(r"(-?\d+|-\s*\\pi|\\pi|0)\s*(?:<=|\\le|<)\s*[a-zA-Z]\s*(?:<=|\\le|<)\s*([^,;.\s\)]+)", text)
    if m_ch:
        return m_ch.group(1).strip(), m_ch.group(2).strip()
    return "", ""


class QuestionStructureExtractor:
    """Deterministically parses a SolverInputQuestion into a QuestionReasoningIR."""

    def extract(self, q: SolverInputQuestion) -> QuestionReasoningIR:
        prompt_stem = q.stem or ""
        options = list(q.options)
        if q.question_type == QuestionType.MULTIPLE_CHOICE and len(options) < 4:
            split_prompt, extracted_opts = split_inline_mc_options(prompt_stem)
            if len(extracted_opts) >= 4:
                prompt_stem = split_prompt
                options = extracted_opts

        all_part_texts = " \n ".join([prompt_stem, *[p.text for p in q.parts]])
        low_all = all_part_texts.lower()

        givens: list[GivenFact] = []
        functions: list[FunctionSpec] = []
        prob_models: list[ProbabilityModelSpec] = []
        vars_set: set[str] = set()
        params_set: set[str] = set()
        dom_constraints: list[str] = []

        # Extract givens from every LaTeX block across stem & parts
        stem_blocks = extract_latex_blocks(prompt_stem)
        part_blocks_map = {p.label: extract_latex_blocks(p.text) for p in q.parts}
        all_blocks: list[tuple[str, str]] = [("stem", b) for b in stem_blocks]
        for p in q.parts:
            for b in part_blocks_map[p.label]:
                all_blocks.append((p.label, b))

        fact_idx = 0
        for origin_lbl, blk in all_blocks:
            clean_b = blk.strip()
            for dl, dr in ((r"\(", r"\)"), (r"\[", r"\]"), ("$$", "$$"), ("$", "$")):
                if clean_b.startswith(dl) and clean_b.endswith(dr):
                    clean_b = clean_b[len(dl) : len(clean_b) - len(dr)].strip()
                    break
            clean_b = re.sub(r"^\\displaystyle\s*", "", clean_b).strip()
            if not clean_b:
                continue

            # Probability distributions
            m_bi = re.search(r"([A-Z])\s*(?:\\sim|~)\s*\\(?:mathrm|text)\s*\{\s*Bi\s*\}\s*\(\s*([^,]+)\s*,\s*([^)]+)\)", clean_b)
            if not m_bi:
                m_bi = re.search(r"([A-Z])\s*(?:\\sim|~)\s*Bi\s*\(\s*([^,]+)\s*,\s*([^)]+)\)", clean_b)
            if m_bi:
                prob_models.append(
                    ProbabilityModelSpec(
                        model_kind="binomial",
                        params={"rv": m_bi.group(1), "n": m_bi.group(2).strip(), "p": m_bi.group(3).strip()},
                        raw_latex=clean_b,
                    )
                )
            m_norm = re.search(
                r"([A-Z])\s*(?:\\sim|~)\s*(?:\\(?:mathrm|text)\s*\{\s*)?N(?:\s*\})?\s*\(\s*([^,]+)\s*,\s*([^)]+)\)",
                clean_b,
            )
            if m_norm:
                var_s = m_norm.group(3).strip()
                sd_s = var_s[:-2] if var_s.endswith("^2") else rf"\sqrt{{{var_s}}}"
                m_sq = re.match(r"^\(?([0-9.]+)\)?\^\{?2\}?$", var_s)
                if m_sq:
                    sd_s = m_sq.group(1)
                prob_models.append(
                    ProbabilityModelSpec(
                        model_kind="normal",
                        params={"rv": m_norm.group(1), "mean": m_norm.group(2).strip(), "sd": sd_s, "variance": var_s},
                        raw_latex=clean_b,
                    )
                )

            # Function signature + rule: `f: [0, 2] -> R, f(x) = ...`
            m_sig_rule = re.match(
                r"^([a-zA-Z])\s*:\s*(.+?)\s*(?:\\to|\\rightarrow|->)\s*([^,;]+)[,;]\s*\1\s*\(\s*([a-zA-Z])\s*\)\s*=\s*(.+)$",
                clean_b,
            )
            if m_sig_rule:
                fname, dom_ltx, cod_ltx, arg_v, rule_ltx = m_sig_rule.groups()
                functions.append(
                    FunctionSpec(
                        name=fname,
                        arg_var=arg_v,
                        rule_latex=rule_ltx.strip(),
                        domain_latex=dom_ltx.strip(),
                        codomain_latex=cod_ltx.strip(),
                        origin=origin_lbl,
                    )
                )
                dom_constraints.append(f"{arg_v} \\in {dom_ltx.strip()}")

            # Function derivative rule: `f'(x) = expr` or `dy/dx = expr`
            m_drv = re.match(r"^([a-zA-Z])\s*'\s*\(\s*([a-zA-Z])\s*\)\s*=\s*(.+)$", clean_b)
            if m_drv:
                givens.append(
                    GivenFact(
                        fact_id=f"g{fact_idx}",
                        kind="derivative",
                        raw_latex=clean_b,
                        symbol_names=[m_drv.group(1), m_drv.group(2)],
                        metadata={"fn": m_drv.group(1), "var": m_drv.group(2), "rhs": m_drv.group(3).strip(), "origin": origin_lbl},
                    )
                )
                fact_idx += 1
                continue

            # Function rule: `f(x) = expr` or `y = expr` (exclude point initial conditions like `f(0) = 3`)
            m_fn = re.match(r"^([a-zA-Z])\s*\(\s*([a-zA-Z])\s*\)\s*=\s*(.+)$", clean_b)
            if m_fn and not re.search(r"\b(?:when|for)\b", clean_b, re.I):
                fname, arg_v, rule_ltx = m_fn.groups()
                if not any(f.name == fname and f.rule_latex == rule_ltx.strip() and f.origin == origin_lbl for f in functions):
                    functions.append(FunctionSpec(name=fname, arg_var=arg_v, rule_latex=rule_ltx.strip(), origin=origin_lbl))
            elif clean_b.startswith("y=") or clean_b.startswith("y ="):
                rhs_y = clean_b.split("=", 1)[1].strip()
                if re.search(r"[x]", rhs_y) and not any(f.name == "y" and f.origin == origin_lbl for f in functions):
                    functions.append(FunctionSpec(name="y", arg_var="x", rule_latex=rhs_y, origin=origin_lbl))

            # Initial / point condition `f(0) = 3` or `y = 13 when x = 5`
            m_ic = re.match(r"^([a-zA-Z])('?)\s*\(\s*([-+]?[0-9a-zA-Z\\/pi\.]+)\s*\)\s*=\s*([-+]?[0-9a-zA-Z\\/pi\.]+)$", clean_b)
            if m_ic and m_ic.group(3) not in ("x", "t", "z", "u"):
                givens.append(
                    GivenFact(
                        fact_id=f"g{fact_idx}",
                        kind="initial_condition",
                        raw_latex=clean_b,
                        symbol_names=[m_ic.group(1)],
                        metadata={"fn": m_ic.group(1), "deriv": m_ic.group(2), "x": m_ic.group(3), "val": m_ic.group(4), "origin": origin_lbl},
                    )
                )
                fact_idx += 1
                continue

            # Derivative rule in Leibniz notation `dy/dx = ...` or `\frac{dy}{dx} = ...`
            m_leib_drv = re.match(r"^(?:\\frac\s*\{\s*d([a-zA-Z])\s*\}\s*\{\s*d([a-zA-Z])\s*\}|d([a-zA-Z])/d([a-zA-Z]))\s*=\s*(.+)$", clean_b)
            if m_leib_drv:
                fn_c = m_leib_drv.group(1) or m_leib_drv.group(3)
                vr_c = m_leib_drv.group(2) or m_leib_drv.group(4)
                rhs_l = m_leib_drv.group(5).strip()
                givens.append(
                    GivenFact(
                        fact_id=f"g{fact_idx}",
                        kind="derivative",
                        raw_latex=clean_b,
                        symbol_names=[fn_c, vr_c],
                        metadata={"fn": fn_c, "var": vr_c, "rhs": rhs_l, "origin": origin_lbl},
                    )
                )
                fact_idx += 1
                continue

            # General IR parse for equation / constraint / matrix / vector / probability table
            ir = parse_to_canonical_ir(clean_b, provenance=f"{q.source_id}:{origin_lbl}")
            kind_str = "equation"
            if ir.parse_ok:
                vars_set.update(ir.variables)
                if ir.value_type.value == "matrix":
                    kind_str = "matrix"
                elif ir.value_type.value == "vector" or "vec_" in ir.canonical_sexpr or r"\underset{\sim}" in clean_b:
                    kind_str = "vector"
                elif ir.value_type.value in ("inequality", "interval", "set") or r"\in" in clean_b:
                    kind_str = "domain_constraint"
                    dom_constraints.append(clean_b)
                elif ir.kind.value == "differential_equation" or r"\frac{dy}{dx}" in clean_b or "dy/dx" in clean_b:
                    kind_str = "ode"
                elif ir.kind.value == "complex_expr" or r"\mathbb{C}" in clean_b:
                    kind_str = "complex"
                elif ir.kind.value == "probability_stat_obj" or r"\begin{array}" in clean_b:
                    kind_str = "probability"
                    if r"\begin{array}" in clean_b:
                        prob_models.append(ProbabilityModelSpec(model_kind="discrete_pmf", raw_latex=clean_b))
            givens.append(
                GivenFact(
                    fact_id=f"g{fact_idx}",
                    kind=kind_str,
                    raw_latex=clean_b,
                    parsed_ir=ir if ir.parse_ok else None,
                    symbol_names=list(ir.variables) if ir.parse_ok else [],
                    metadata={"origin": origin_lbl},
                )
            )
            fact_idx += 1

        # Extract Binomial across `$` boundary e.g. `Bi\(\left(6, \frac{1}{4}\right)\)` or `mean 3.6 and variance 1.98`
        if not any(pm.model_kind == "binomial" for pm in prob_models):
            m_bi_split = re.search(
                r"([A-Z])\s*(?:\\sim|~)\s*(?:\\(?:mathrm|text)\s*\{\s*)?Bi(?:\s*\})?(?:\\\(|\\\[|\$|\s)*(?:\\left)?\(\s*([^,]+)\s*,\s*([^)]+)\s*(?:\\right)?\)",
                all_part_texts,
            )
            if m_bi_split:
                p_arg = m_bi_split.group(3).removesuffix(r"\right").strip()
                prob_models.append(
                    ProbabilityModelSpec(
                        model_kind="binomial",
                        params={"rv": m_bi_split.group(1), "n": m_bi_split.group(2).strip(), "p": p_arg},
                        raw_latex=m_bi_split.group(0),
                    )
                )
            else:
                m_bmom = re.search(r"binomial.*mean\s+(?:of\s+)?(\d+(?:\.\d+)?)\s+and\s+(?:a\s+)?variance\s+(?:of\s+)?(\d+(?:\.\d+)?)", low_all)
                if m_bmom:
                    prob_models.append(
                        ProbabilityModelSpec(
                            model_kind="binomial",
                            params={"rv": "X", "mean": m_bmom.group(1), "variance": m_bmom.group(2)},
                            raw_latex=m_bmom.group(0),
                        )
                    )

        # Prose-stated Normal parameters e.g. `mean of 50 and standard deviation of 4` OR `mean 15 and variance 4`
        m_prose_norm = re.search(
            r"mean\s+(?:of\s+)?([-+]?\d+(?:\.\d+)?)\s+and\s+(?:a\s+)?standard\s+deviation\s+(?:of\s+)?(\d+(?:\.\d+)?)",
            low_all,
        )
        m_prose_nvar = re.search(
            r"mean\s+(?:of\s+)?([-+]?\d+(?:\.\d+)?)\s+and\s+(?:a\s+)?variance\s+(?:of\s+)?(\d+(?:\.\d+)?)",
            low_all,
        )
        if m_prose_norm and not any(pm.model_kind == "normal" for pm in prob_models):
            prob_models.append(
                ProbabilityModelSpec(
                    model_kind="normal",
                    params={"rv": "X", "mean": m_prose_norm.group(1), "sd": m_prose_norm.group(2)},
                    raw_latex=m_prose_norm.group(0),
                )
            )
        elif m_prose_nvar and "normal" in low_all and not any(pm.model_kind == "normal" for pm in prob_models):
            import math as _m
            v_f = float(m_prose_nvar.group(2))
            sd_str = str(int(_m.sqrt(v_f))) if _m.sqrt(v_f).is_integer() else str(_m.sqrt(v_f))
            prob_models.append(
                ProbabilityModelSpec(
                    model_kind="normal",
                    params={"rv": "X", "mean": m_prose_nvar.group(1), "sd": sd_str, "variance": m_prose_nvar.group(2)},
                    raw_latex=m_prose_nvar.group(0),
                )
            )

        # Inline `y = 13 when x = 5` initial condition in prose
        for m_wh in re.finditer(r"[\\(\$\s]*y\s*=\s*([-+]?[0-9a-zA-Z\\/\.]+)[\\)\$\s]+when[\\(\$\s]+x\s*=\s*([-+]?[0-9a-zA-Z\\/\.]+)", all_part_texts, re.I):
            givens.append(
                GivenFact(
                    fact_id=f"g{fact_idx}",
                    kind="initial_condition",
                    raw_latex=m_wh.group(0),
                    symbol_names=["y"],
                    metadata={"fn": "y", "deriv": "", "x": m_wh.group(2).strip(), "val": m_wh.group(1).strip(), "origin": "stem"},
                )
            )
            fact_idx += 1

        # Prose event probabilities `Pr(A) = 0.6`, `Pr(B) = 0.5`, `Pr(A \cap B) = 0.3`
        ev_map: dict[str, str] = {}
        for m_ev in re.finditer(r"\\?(?:Pr|P)\s*\(\s*([^()=]+)\s*\)\s*=\s*([0-9\.]+(?:/[0-9]+)?|\\frac\{[^{}]+\}\{[^{}]+\})", all_part_texts):
            ev_map[m_ev.group(1).strip()] = m_ev.group(2).strip()
        if len(ev_map) >= 2:
            prob_models.append(ProbabilityModelSpec(model_kind="event_prob", params=ev_map, raw_latex=str(ev_map)))

        # Visual-only abstention trigger: requires diagram AND lacks explicit non-symbolic algebraic/numeric definitions
        concrete_eqs = [
            g for g in givens
            if g.kind in ("matrix", "vector", "ode", "derivative", "equation")
            and not re.fullmatch(r"y\s*=\s*[fgh]\s*[']?\s*\(\s*x\s*\)", g.raw_latex.strip())
        ]
        has_explicit_math_def = bool(functions or prob_models or concrete_eqs)
        requires_visual = bool(_VISUAL_ONLY_RE.search(all_part_texts) and not has_explicit_math_def) or bool(
            re.search(r"from\s+the\s+(?:graph|diagram|slope\s+field)\s+(?:shown|below|above)|shaded\s+region\s+shown", low_all)
            and not has_explicit_math_def
        )

        # Extract per-part (or single whole-question) SolveGoals + part dependencies
        goals: list[SolveGoal] = []
        deps: list[PartDependencyEdge] = []
        if q.parts:
            prior_labels: list[str] = []
            for p in q.parts:
                g = self._classify_goal(p.label, p.text, prompt_stem, functions, prob_models, givens, options)
                if prior_labels and re.search(r"\bhence\b|using\s+(?:part\s*)?\(?[a-z]\)", p.text, re.I):
                    g.references_prior_parts = [prior_labels[-1]]
                    deps.append(
                        PartDependencyEdge(
                            from_part=prior_labels[-1],
                            to_part=p.label,
                            dependency_type="hence_continuation",
                            shared_symbols=sorted(vars_set)[:4],
                        )
                    )
                elif prior_labels:
                    # Also connect parameter/function dependencies
                    g.references_prior_parts = list(prior_labels)
                goals.append(g)
                prior_labels.append(p.label)
        else:
            goals.append(self._classify_goal("main", prompt_stem, prompt_stem, functions, prob_models, givens, options))

        abstention_triggers: list[str] = []
        if requires_visual:
            abstention_triggers.append("visual_diagram_context_required")
        if not q.formula_evidence_clean:
            abstention_triggers.append("unusable_formula_evidence")
        if _OCR_CORRUPT_RE.search(all_part_texts) or any(f.startswith("ocr") or "structure-damaged" in f for f in q.uncertainty_flags):
            abstention_triggers.append("upstream_source_uncertainty")

        return QuestionReasoningIR(
            question_id=q.source_id,
            subject=q.subject,
            question_type=q.question_type,
            extracted_options=options,
            variables=sorted(vars_set),
            parameters=sorted(params_set),
            domain_constraints=list(dict.fromkeys(dom_constraints)),
            givens=givens,
            functions=functions,
            probability_models=prob_models,
            goals=goals,
            part_dependencies=deps,
            requires_visual_context=requires_visual,
            has_unusable_evidence=not q.formula_evidence_clean,
            abstention_triggers=abstention_triggers,
        )

    def _classify_goal(
        self,
        part_label: str,
        prompt_text: str,
        stem_context: str,
        functions: list[FunctionSpec],
        prob_models: list[ProbabilityModelSpec],
        givens: list[GivenFact],
        options: list[str],
    ) -> SolveGoal:
        txt = prompt_text.strip()
        low = txt.lower()
        full_low = f"{stem_context}\n{txt}".lower()
        rdp, exact_req = _extract_rounding(txt or stem_context)
        lo_iv, hi_iv = _extract_interval_from_text(txt or stem_context)
        blocks = extract_latex_blocks(txt) or extract_latex_blocks(stem_context)

        # Explicit non-symbolic open proofs & graphical sketches must abstain conservatively
        if _SKETCH_REQUIRED_RE.search(low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.UNSUPPORTED, raw_prompt=txt, metadata={"abstain_tag": "graphical_sketch_response_required"})
        if _OPEN_PROOF_RE.search(low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.UNSUPPORTED, raw_prompt=txt, metadata={"abstain_tag": "open_ended_proof_show_that"})

        m_fn_ref = re.search(r"\b([fghy])\s*['(]", txt)
        fn_hint = m_fn_ref.group(1) if m_fn_ref else ""

        # 1. Explicit calculus & differential operators
        if re.search(r"equation\s+of\s+the\s+tangent", low):
            m_at = re.search(r"at\s+(?:\(?\s*x\s*=\s*|the\s+point\s*\(\s*)([-+]?[0-9a-zA-Z\\/pi\.]+)", low)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.TANGENT_LINE, target_symbol=fn_hint, raw_prompt=txt, eval_point=m_at.group(1) if m_at else "0", rounding_dp=rdp, exact_required=exact_req)
        if re.search(r"equation\s+of\s+the\s+normal", low):
            m_at = re.search(r"at\s+(?:\(?\s*x\s*=\s*|the\s+point\s*\(\s*)([-+]?[0-9a-zA-Z\\/pi\.]+)", low)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.NORMAL_LINE, target_symbol=fn_hint, raw_prompt=txt, eval_point=m_at.group(1) if m_at else "0", rounding_dp=rdp, exact_required=exact_req)
        if re.search(r"stationary\s+point|turning\s+point|local\s+(?:maximum|minimum)", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.STATIONARY_POINTS, target_symbol=fn_hint, raw_prompt=txt, lower_bound=lo_iv, upper_bound=hi_iv, rounding_dp=rdp, exact_required=exact_req)
        if re.search(r"average\s+rate\s+of\s+change", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.AVERAGE_RATE, target_symbol=fn_hint, raw_prompt=txt, lower_bound=lo_iv, upper_bound=hi_iv, rounding_dp=rdp, exact_required=exact_req)
        if re.search(r"average\s+value", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.AVERAGE_VALUE, target_symbol=fn_hint, raw_prompt=txt, lower_bound=lo_iv, upper_bound=hi_iv, rounding_dp=rdp, exact_required=exact_req)
        if re.search(r"area\s+(?:bounded|enclosed|under|between)", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.AREA_BETWEEN_CURVES, raw_prompt=txt, lower_bound=lo_iv, upper_bound=hi_iv, rounding_dp=rdp, exact_required=exact_req)
        if any(r"\int_" in b for b in blocks):
            blk_int = next(b for b in blocks if r"\int_" in b)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.DEFINITE_INTEGRAL, raw_prompt=txt, expr_latex=blk_int, rounding_dp=rdp, exact_required=exact_req)
        if re.search(r"antideriv|anti-deriv|antidifferent|find\s+\\int", low) or any(r"\int" in b for b in blocks):
            blk_int = next((b for b in blocks if r"\int" in b), "")
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.INDEFINITE_INTEGRAL, target_symbol=fn_hint, raw_prompt=txt, expr_latex=blk_int, rounding_dp=rdp, exact_required=exact_req)
        # Prioritize IVP ODE solve before DIFFERENTIATE so `Find f(x), given f'(x)=... and f(0)=3` routes to IVP integration
        if (any(g.kind == "derivative" for g in givens) or any(g.kind == "ode" for g in givens)) and (
            any(g.kind == "initial_condition" for g in givens) or re.search(r"solve\s+the\s+differential", low)
        ) and re.search(r"find\s+[\\(\$\s]*(?:the\s+rule|[fghy](?:\s*\(\s*x\s*\))?)|solve\s+the\s+differential", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.ODE_SOLVE, target_symbol=fn_hint, raw_prompt=txt, exact_required=exact_req)
        m_eval_at_x = re.search(r"(?:evaluate|find)\s+[\\(\$\s]*([a-zA-Z])\s*'\s*\(\s*[a-zA-Z]\s*\)[\\)\$\s]+(?:at|when)\s+[\\(\$\s]*[a-zA-Z]\s*=\s*([^\s.,;\\)]+(?:\s*\\[a-z]+)?)", txt, re.I)
        if m_eval_at_x:
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.EVAL_DERIVATIVE_AT, target_symbol=m_eval_at_x.group(1), raw_prompt=txt, eval_point=m_eval_at_x.group(2).strip().rstrip("$"), rounding_dp=rdp, exact_required=exact_req)
        m_eval_dp = re.search(r"(?:evaluate|find)\s+[\\(\$\s]*([a-zA-Z])\s*'\s*\(\s*([^)]+)\)", txt, re.I)
        if m_eval_dp and m_eval_dp.group(2).strip() not in ("x", "t", "u"):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.EVAL_DERIVATIVE_AT, target_symbol=m_eval_dp.group(1), raw_prompt=txt, eval_point=m_eval_dp.group(2).strip(), rounding_dp=rdp, exact_required=exact_req)
        m_grad_at = re.search(r"gradient\s+of\s+(?:the\s+)?(?:tangent|curve|graph).*(?:at|when)\s*[\\(\$\s]*x\s*=\s*([-+]?[0-9a-zA-Z\\/pi\.]+)", low)
        if m_grad_at:
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.EVAL_DERIVATIVE_AT, target_symbol=fn_hint, raw_prompt=txt, eval_point=m_grad_at.group(1).strip(), rounding_dp=rdp, exact_required=exact_req)
        if re.search(r"gradient\s+of\s+(?:the\s+)?(?:curve|graph).*crosses\s+the\s+vertical\s+axis", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.EVAL_DERIVATIVE_AT, target_symbol=fn_hint, raw_prompt=txt, eval_point="0", rounding_dp=rdp, exact_required=exact_req)
        m_leib_at = re.search(r"\\frac\{d([a-z])\}\{d[a-z]\}.*(?:when|at)\s*[\\(\$\s]*x\s*=\s*([-+]?[0-9a-zA-Z\\/pi\.]+)", txt, re.I)
        if m_leib_at:
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.EVAL_DERIVATIVE_AT, target_symbol=m_leib_at.group(1), raw_prompt=txt, eval_point=m_leib_at.group(2).strip(), rounding_dp=rdp, exact_required=exact_req)
        if re.search(r"differentiat|find\s+(?:and\s+\w+\s+)?the\s+derivative|find\s+(?:and\s+\w+\s+)?the\s+rule\s+of\s+[a-zA-Z]'\(x\)|[a-zA-Z]\s*'\s*\(\s*x\s*\)|\\frac\{d[a-z]\}\{dx\}", low) and not re.search(r"differential\s+equation|solve", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.DIFFERENTIATE, target_symbol=fn_hint, raw_prompt=txt, expr_latex=blocks[0] if blocks else "", rounding_dp=rdp, exact_required=exact_req)

        # 2. Functions: trig period/amplitude/range, general range, asymptotes, maximal domain & inverse
        if re.search(r"period|amplitude", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.TRIG_PERIOD_RANGE_AMP, target_symbol=fn_hint, raw_prompt=txt, exact_required=True)
        if re.search(r"asymptote", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.ASYMPTOTES, target_symbol=fn_hint, raw_prompt=txt, exact_required=True)
        if re.search(r"maximal\s+domain|implied\s+domain|largest\s+possible\s+domain|domain\s+of\s+(?:the\s+(?:sum\s+)?function|h\s*=)", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.MAXIMAL_DOMAIN, target_symbol=fn_hint, raw_prompt=txt, exact_required=True)
        if re.search(r"inverse\s+function|f\^\{\s*-1\s*\}|f\^-1|h\^\{\s*-1\s*\}|reflected\s+in\s+the\s+line\s+y\s*=\s*x", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.INVERSE_FUNCTION, target_symbol=fn_hint, raw_prompt=txt, exact_required=True)
        if re.search(r"(?:state|find)\s+the\s+range\s+of|\bhas\s+range\b|\bthat\s+has\s+a\s+range\b", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.FUNCTION_RANGE, target_symbol=fn_hint, raw_prompt=txt, exact_required=True)

        # 3. Algorithms & Confidence Intervals
        if re.search(r"algorithm|while\s+.*\bend\s*while|for\s+[a-z]\s+from", low, re.S):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.PSEUDOCODE_TRACE, raw_prompt=txt, exact_required=True)
        if re.search(r"newton.?s\s+method", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.NEWTON_STEP, raw_prompt=txt, exact_required=True)
        if "confidence interval" in full_low or ("sample proportion" in full_low and re.search(r"\bwidth\b|\bsize\b|\binterval\b|\\hat\{p\}", low)):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.CONFIDENCE_INTERVAL, raw_prompt=txt, rounding_dp=rdp or 3, exact_required=False)

        # 3. Probability & Statistics
        if re.search(r"conditional|given\s+that.*probab|\\pr\s*\([^)]*(?:\\mid|\|)", low) or any(pm.model_kind == "event_prob" for pm in prob_models):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.CONDITIONAL_PROB, raw_prompt=txt, rounding_dp=rdp, exact_required=exact_req)
        if any(pm.model_kind == "discrete_pmf" for pm in prob_models):
            if re.search(r"expected\s+value|mean|\be\s*\(|variance|standard\s+deviation", low):
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.DISCRETE_PMF_EXPECTED_VAR, raw_prompt=txt, rounding_dp=rdp, exact_required=exact_req)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.DISCRETE_PMF_PARAM, raw_prompt=txt, exact_required=exact_req)
        if any(pm.model_kind == "binomial" for pm in prob_models) or "binomial" in full_low:
            if re.search(r"expected\s+value|mean|\be\s*\(|variance|standard\s+deviation", low):
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.BINOMIAL_EXPECTED_VAR, raw_prompt=txt, rounding_dp=rdp, exact_required=exact_req)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.BINOMIAL_PROB, raw_prompt=txt, rounding_dp=rdp or 4, exact_required=False)
        if any(pm.model_kind == "normal" for pm in prob_models) or "normal" in full_low:
            if re.search(r"find\s+the\s+value\s+of\s+[a-z]|quantile|inverse|percentile", low):
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.NORMAL_QUANTILE, raw_prompt=txt, rounding_dp=rdp or 2, exact_required=False)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.NORMAL_PROB, raw_prompt=txt, rounding_dp=rdp or 4, exact_required=False)
        if "probability density function" in full_low or re.search(r"\bpdf\b", full_low):
            if re.search(r"find\s+(?:the\s+value\s+of\s+)?[a-z]\b|show\s+that\s+[a-z]\s*=", low):
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.CONTINUOUS_PDF_PARAM, raw_prompt=txt, exact_required=exact_req)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.CONTINUOUS_PDF_PROB_OR_EV, raw_prompt=txt, lower_bound=lo_iv, upper_bound=hi_iv, rounding_dp=rdp, exact_required=exact_req)

        # 4. Matrices, Vectors, ODEs, Complex
        if any(g.kind == "ode" for g in givens) or "differential equation" in full_low:
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.ODE_SOLVE, raw_prompt=txt, exact_required=exact_req)
        if any(g.kind == "matrix" for g in givens):
            if "transition" in full_low or "steady state" in low or "long" in low or "step" in low:
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.MARKOV_STEADY_OR_STEP, raw_prompt=txt, rounding_dp=rdp, exact_required=exact_req)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.MATRIX_DET_OR_INVERSE, raw_prompt=txt, exact_required=exact_req)
        if any(g.kind == "vector" for g in givens) or "vector" in full_low:
            if "resolute" in low:
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.VECTOR_RESOLUTE, raw_prompt=txt, exact_required=exact_req)
            if "perpendicular" in low or "dot product" in low or "angle" in low:
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.VECTOR_DOT_PERPENDICULAR, raw_prompt=txt, exact_required=exact_req)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.VECTOR_MAGNITUDE_OR_UNIT, raw_prompt=txt, exact_required=exact_req)
        if any(g.kind == "complex" for g in givens) or "argand" in full_low or "modulus" in low or "polar form" in low:
            if "solve" in low or "roots" in low or any("=" in g.raw_latex and "z" in g.raw_latex for g in givens):
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.COMPLEX_EQUATION_OR_ROOTS, raw_prompt=txt, exact_required=True)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.COMPLEX_CONVERT_OR_MOD_ARG, raw_prompt=txt, exact_required=True)

        # 5. Simultaneous systems, discriminants, inequalities, equations, parameters, expression eval
        if any(r"\begin{cases}" in g.raw_latex for g in givens) or "simultaneous" in full_low or "system of equations" in full_low or "infinitely many" in low or "unique solution" in low or "no real solutions" in low and sum(1 for g in givens if "=" in g.raw_latex) >= 2:
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.SOLVE_SYSTEM, raw_prompt=txt, exact_required=exact_req)
        if re.search(r"no\s+real\s+(?:roots|solutions)|two\s+distinct\s+real\s+(?:roots|solutions)|one\s+(?:real\s+)?solution", low):
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.QUADRATIC_DISCRIMINANT, raw_prompt=txt, exact_required=True)
        m_param = re.search(r"find\s+(?:the\s+)?(?:values?\s+of\s+)?[\\(\$\s]*([a-z])\b", low)
        if m_param and "=" in txt:
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.SOLVE_PARAMETER, target_symbol=m_param.group(1), raw_prompt=txt, lower_bound=lo_iv, upper_bound=hi_iv, exact_required=exact_req)
        if re.search(r"solve\s+for\b|\bsolve\b", low):
            if any("<" in g.raw_latex or ">" in g.raw_latex or r"\le" in g.raw_latex or r"\ge" in g.raw_latex for g in givens if g.kind == "domain_constraint"):
                return SolveGoal(part_label=part_label, goal_kind=GoalKind.SOLVE_INEQUALITY, raw_prompt=txt, exact_required=exact_req)
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.SOLVE_EQUATION, raw_prompt=txt, lower_bound=lo_iv, upper_bound=hi_iv, exact_required=exact_req)
        if re.search(r"evaluate|simplify|express|find\s+the\s+exact\s+value|equals?\b", low) or options:
            return SolveGoal(part_label=part_label, goal_kind=GoalKind.EVAL_EXPRESSION, raw_prompt=txt, expr_latex=blocks[0] if blocks else "", rounding_dp=rdp, exact_required=exact_req)

        return SolveGoal(part_label=part_label, goal_kind=GoalKind.UNSUPPORTED, raw_prompt=txt)

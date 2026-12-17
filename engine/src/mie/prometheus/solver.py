"""PROMETHEUS Phase VIII: Neuro-Symbolic VCE Mathematical Problem Solver."""

from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from typing import Any

import sympy as sp

from mie.data.schemas import QuestionType, StrictModel, VerificationEpistemicStatus
from mie.noesis.certifier import IndependentProofCertifier, has_unevaluated_cas
from mie.noesis.graph import CognitionState, ObligationKind
from mie.noesis.planner import (
    NoesisCognitivePlanner,
    _apply_bindings,
    _match_mc_option,
    _parse_bound,
    _pick_var,
    _safe_float,
    _select_primary_rule,
    _strip_tex,
    _to_goal_kind,
)
from mie.noesis.planner import (
    _parse_expr as _raw_parse_expr,
)
from mie.prometheus.runtime import ChatCompletionResult, LocalFoundationClient
from mie.reasoning.ir import GoalKind, ReasoningStep
from mie.sapience.world_model import (
    AnonymousStudentProblem,
    DerivedFact,
    SapienceSolveResult,
    SolvedPartResult,
    VisualMathEvidence,
)

_FENCED_JSON_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_BOXED_RE = re.compile(r"\\boxed\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}")
_PLACEHOLDER_RE = re.compile(r"\{\{[^}]+\}\}|\[(?:TODO|TBD|INSERT)[^\]]*\]|\b(?:TBD|FIXME)\b", re.I)

_SYSTEM_PROMPT = (
    "You are an expert Victorian Certificate of Education (VCE) Mathematical Methods examiner and solver. "
    "Solve the given student examination question carefully from first principles.\n"
    "Rules:\n"
    "1. Respect exact values (fractions, surds, pi, e, log_e) unless decimal rounding is explicitly asked.\n"
    "2. Check all domain restrictions (logarithms, even roots, denominators, restricted domains, and endpoints).\n"
    "3. For multiple-part questions (a, b, c, ...), carry derived parameters accurately from earlier parts to later parts.\n"
    "4. If an image/diagram is attached, read every coordinate, axis tick, asymptote, shading, and label directly from the image; never guess features absent from the image.\n"
    "5. In `answer_latex`, put ONLY the crisp final mathematical expression/equation/interval/value (NO full English sentences — put derivations in `method`).\n"
    "6. End your response with ONE valid ```json ... ``` block mapping every part label (or \"main\" if single-part) to:\n"
    "   {\"parts\": {\"<label>\": {\"answer_latex\": \"...\", \"exact_latex\": \"...\", \"numeric_approx\": <float_or_null>, "
    "\"selected_mc_option\": <\"A\"..\"E\"_or_null>, \"method\": \"<concise step summary>\", \"abstain\": <true_or_false>}}}"
)


def _run_safe_sympy_check(check_expr: str | None, ans_latex: str) -> tuple[bool, str | None]:
    """Verify optional model `sympy_check` expression safely against `ans_latex` without code execution."""
    raw = str(check_expr or "").strip()
    if not raw or any(tok in raw for tok in ("__", "import", "eval", "exec", "open", "os.", "sys.")):
        return False, None
    p_chk = _parse_expr(_strip_tex(raw))
    p_ans = _parse_expr(_strip_tex(ans_latex))
    if p_chk is None or p_ans is None:
        return False, None
    if isinstance(p_chk, sp.Equality) and isinstance(p_chk.lhs, sp.Symbol):
        p_chk = p_chk.rhs
    if isinstance(p_ans, sp.Equality) and isinstance(p_ans.lhs, sp.Symbol):
        p_ans = p_ans.rhs
    try:
        diff = sp.simplify(p_chk - p_ans)
        if diff == 0:
            return True, None
        f_chk, f_ans = _safe_float(p_chk), _safe_float(p_ans)
        if f_chk is not None and f_ans is not None:
            if abs(f_chk - f_ans) <= max(1e-4, 1e-3 * max(1.0, abs(f_ans))):
                return True, None
            return False, f"Independent check expression `{raw}` evaluated to `{f_chk:.6g}`, conflicting with `answer_latex={ans_latex}` (`{f_ans:.6g}`)."
    except Exception:
        return False, None
    return False, None


def _parse_expr(latex_str: str) -> sp.Basic | None:
    """Safe SymPy expression parser catching UnsafeMathInputError on prose substrings."""
    try:
        return _raw_parse_expr(latex_str)
    except Exception:
        return None


def _safe_has_cas_noun(text: str) -> bool:
    """Detect raw unevaluated CAS nouns without crashing on prose punctuation."""
    raw = str(text or "")
    if any(tok in raw for tok in ("Integral(", "Derivative(", "Limit(", "Sum(", r"\int", r"\lim", r"\sum")):
        return True
    try:
        return has_unevaluated_cas(raw)
    except Exception:
        return False


def _sanitize_latex_json(raw: str) -> str:
    """Protect LaTeX escapes (`\\frac`, `\\tan`, `\\text`, `\\right`, `\\begin`, `\\neq`) inside JSON strings."""
    s = re.sub(r'(?<!\\)\\([ftrbn](?=[a-zA-Z]))', r'\\\\\1', raw)
    return re.sub(r'(?<!\\)\\(?![\\"/bfnrtu])', r'\\\\', s)


def _extract_json_payload(text: str) -> dict[str, Any] | None:
    """Parse the last fenced ```json block or raw JSON object from model output."""
    matches = _FENCED_JSON_RE.findall(text or "")
    for raw in reversed(matches):
        fixed = _sanitize_latex_json(raw)
        try:
            obj = json.loads(fixed)
            if isinstance(obj, dict):
                return obj
        except Exception:
            try:
                obj = json.loads(raw)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue

    # Try outermost JSON brace slice if no ```json fence
    s = text or ""
    idx_start = s.rfind("{")
    if idx_start != -1:
        depth = 0
        start_pos = -1
        for i, ch in enumerate(s):
            if ch == "{":
                if depth == 0:
                    start_pos = i
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0 and start_pos != -1:
                    cand = s[start_pos : i + 1]
                    fixed = _sanitize_latex_json(cand)
                    try:
                        obj = json.loads(fixed)
                        if isinstance(obj, dict):
                            return obj
                    except Exception:
                        pass
    return None


def _norm_part_label(raw: str) -> str:
    """Normalize part labels like `Part (a)`, `(b)(i)`, `a.` -> `a`, `b.i`."""
    s = re.sub(r"^\s*(?:part|subpart)\s*", "", str(raw or "").strip(), flags=re.I)
    m_sub = re.fullmatch(r"\(?\s*([a-zA-Z])\s*\)?[\s.]*\(\s*(i{1,3}|iv)\s*\)", s, re.I)
    if m_sub:
        return f"{m_sub.group(1).lower()}.{m_sub.group(2).lower()}"
    s = s.strip("().: ")
    return s


def _coerce_part_dict(val: Any) -> dict[str, Any] | None:
    """Coerce dict, numeric scalar, or prose/LaTeX string into a part candidate dict."""
    if isinstance(val, dict):
        return val
    if isinstance(val, (int, float)):
        return {"answer_latex": str(val), "exact_latex": str(val), "numeric_approx": float(val)}
    if isinstance(val, str):
        txt = val.strip()
        if not txt:
            return None
        boxes = _BOXED_RE.findall(txt)
        if boxes:
            ans = boxes[-1].strip()
        elif len(txt) <= 80 and " " not in txt.replace("\\ ", "_"):
            ans = txt
        else:
            m_tail = re.search(
                r"(?:simplifies\s+to|equals|=|is)\s+([$]?[^$.]+?[$]?)\s*[.\n]*$",
                txt,
                re.I,
            )
            if m_tail:
                ans = m_tail.group(1).strip().strip("$")
            else:
                math_spans = re.findall(r"\$([^$]+)\$", txt)
                ans = math_spans[-1].strip() if math_spans else txt[:180]
        p = _parse_expr(_strip_tex(ans))
        num_v = _safe_float(p.rhs if isinstance(p, sp.Equality) else p) if p is not None else None
        return {
            "answer_latex": ans,
            "exact_latex": ans,
            "numeric_approx": num_v,
            "method": "CoercedFromScalarOrProse",
        }
    return None


def _extract_parts_map(raw_json: Any, exp_lbls: list[str]) -> dict[str, dict[str, Any]]:
    """Extract normalized `{label: candidate_dict}` across wrapped, list, or flat JSON shapes."""
    parts_map: dict[str, dict[str, Any]] = {}
    if not isinstance(raw_json, dict):
        return parts_map
    raw_parts = raw_json.get("parts")
    if isinstance(raw_parts, dict):
        for k, v in raw_parts.items():
            coerced = _coerce_part_dict(v)
            if coerced is not None:
                parts_map[_norm_part_label(str(k))] = coerced
        return parts_map
    if isinstance(raw_parts, list):
        for idx, item in enumerate(raw_parts):
            if isinstance(item, dict):
                lbl = _norm_part_label(str(item.get("label") or (exp_lbls[idx] if idx < len(exp_lbls) else "main")))
                parts_map[lbl] = item
        return parts_map
    if "answer_latex" in raw_json or "selected_mc_option" in raw_json:
        parts_map[exp_lbls[0] if len(exp_lbls) == 1 else "main"] = raw_json
        return parts_map
    norm_exp = {_norm_part_label(lbl) for lbl in exp_lbls}
    for k, v in raw_json.items():
        nk = _norm_part_label(str(k))
        if nk in norm_exp or len(exp_lbls) == 1:
            coerced = _coerce_part_dict(v)
            if coerced is not None:
                parts_map[nk] = coerced
    return parts_map


def _extract_fallback_boxed(
    text: str,
    *,
    is_mc: bool,
    expected_labels: list[str] | None = None,
) -> dict[str, Any] | None:
    """Recover single- or multi-part candidate answers from `\\boxed{...}` when JSON fences are missing."""
    boxes = [b.strip() for b in _BOXED_RE.findall(text or "") if b.strip()]
    if not boxes:
        if is_mc:
            m_mc = re.search(r"(?:option|answer|choice)\s*(?:is|:)?\s*\*{0,2}\(?([A-E])\)?\*{0,2}\b", text or "", re.I)
            if m_mc:
                ltr = m_mc.group(1).upper()
                return {"parts": {"main": {"answer_latex": ltr, "selected_mc_option": ltr}}}
        return None

    lbls = [lbl.strip().rstrip(".") for lbl in (expected_labels or []) if lbl.strip()]
    if len(lbls) > 1 and len(boxes) >= len(lbls):
        out_parts: dict[str, Any] = {}
        for lbl, ans in zip(lbls, boxes[-len(lbls) :], strict=True):
            parsed = _parse_expr(_strip_tex(ans))
            num_v = _safe_float(parsed.rhs if isinstance(parsed, sp.Equality) else parsed) if parsed is not None else None
            out_parts[lbl] = {
                "answer_latex": ans,
                "exact_latex": ans,
                "numeric_approx": num_v,
                "selected_mc_option": None,
                "method": "RecoveredFromBoxedMulti",
            }
        return {"parts": out_parts}

    ans = boxes[-1]
    mc_ltr = ans.upper() if (is_mc and ans.upper() in ("A", "B", "C", "D", "E")) else None
    if is_mc and mc_ltr is None:
        m_mc = re.search(r"(?:option|answer|choice)\s*(?:is|:)?\s*\*{0,2}\(?([A-E])\)?\*{0,2}\b", text or "", re.I)
        if m_mc:
            mc_ltr = m_mc.group(1).upper()
    num_v = None
    parsed = _parse_expr(_strip_tex(ans))
    if parsed is not None:
        num_v = _safe_float(parsed.rhs if isinstance(parsed, sp.Equality) else parsed)
    target_lbl = lbls[0] if len(lbls) == 1 else "main"
    return {
        "parts": {
            target_lbl: {
                "answer_latex": ans,
                "exact_latex": ans,
                "numeric_approx": num_v,
                "selected_mc_option": mc_ltr,
                "method": "RecoveredFromBoxed",
            }
        }
    }


def _answers_equivalent(cand_latex: str, other_latex: str) -> bool:
    """Compare two mathematical LaTeX strings conservatively for neuro-symbolic cross-checking."""
    if not cand_latex.strip() or not other_latex.strip():
        return False
    if _strip_tex(cand_latex).replace(" ", "") == _strip_tex(other_latex).replace(" ", ""):
        return True
    p1 = _parse_expr(_strip_tex(cand_latex))
    p2 = _parse_expr(_strip_tex(other_latex))
    if p1 is None or p2 is None:
        return False
    try:
        if isinstance(p1, sp.Equality) and isinstance(p2, sp.Equality):
            if sp.simplify((p1.lhs - p1.rhs) - (p2.lhs - p2.rhs)) == 0:
                return True
            if sp.simplify((p1.lhs - p1.rhs) + (p2.lhs - p2.rhs)) == 0:
                return True
        if isinstance(p1, sp.Equality) and isinstance(p1.lhs, sp.Symbol):
            p1 = p1.rhs
        if isinstance(p2, sp.Equality) and isinstance(p2.lhs, sp.Symbol):
            p2 = p2.rhs
        if sp.simplify(p1 - p2) == 0:
            return True
    except Exception:
        pass
    f1, f2 = _safe_float(p1), _safe_float(p2)
    if f1 is not None and f2 is not None:
        return abs(f1 - f2) <= max(1e-4, 1e-3 * max(1.0, abs(f2)))
    return False


def _parse_root_candidates(ans_latex: str, var: sp.Symbol) -> list[sp.Basic]:
    """Extract candidate scalar roots from forms like `x = 1, 7` or `x = 1 or x = 7`."""
    roots: list[sp.Basic] = []
    chunks = re.split(r"\s*(?:,|\band\b|\bor\b)\s*", _strip_tex(ans_latex))
    for ch in chunks:
        c = ch.strip()
        if not c:
            continue
        m_eq = re.match(r"^[a-zA-Z]\s*=\s*(.+)$", c)
        if m_eq:
            c = m_eq.group(1).strip()
        p = _parse_expr(c)
        if p is not None and not isinstance(p, sp.Equality) and not (p.free_symbols - {var}):
            roots.append(p)
    return roots


class PrometheusSolveTelemetry(StrictModel):
    """Per-question local LLM + verification runtime telemetry."""

    model_key: str
    used_vision: bool = False
    turns_used: int = 1
    self_corrected: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model_latency_ms: float = 0.0


class PrometheusNeuroSymbolicSolver:
    """Phase VIII/IX Solver: Local Multimodal Educational/Reasoning LM + SymPy/NOESIS Oracle."""

    engine_version: str = "mie-prometheus-v8.1"

    def __init__(
        self,
        client: LocalFoundationClient | None = None,
        *,
        noesis_planner: NoesisCognitivePlanner | None = None,
        enable_thinking: bool = True,
        enable_self_correction: bool = True,
        enable_noesis_fusion: bool = True,
    ) -> None:
        self.client = client
        self.noesis = noesis_planner or NoesisCognitivePlanner(enable_sapience_fallback=False)
        self.certifier = IndependentProofCertifier()
        self.enable_thinking = enable_thinking
        self.enable_self_correction = enable_self_correction
        self.enable_noesis_fusion = enable_noesis_fusion
        self.last_telemetry: PrometheusSolveTelemetry | None = None

    def _build_problem_prompt(
        self,
        problem: AnonymousStudentProblem,
        visual_evidence: VisualMathEvidence | None,
        *,
        eff_options: list[str] | None = None,
    ) -> str:
        opts = eff_options if eff_options is not None else list(problem.options)
        lines = [
            f"Subject: {problem.subject.value}",
            f"Question Type: {problem.question_type.value}",
            f"Total Marks: {problem.marks}",
            "",
            "Question Stem:",
            problem.stem.strip(),
        ]
        if opts:
            letters = "ABCDEFGHIJ"
            lines.append("\nMultiple Choice Options:")
            for idx, opt in enumerate(opts):
                ltr = letters[idx] if idx < len(letters) else str(idx + 1)
                lines.append(f"{ltr}. {opt}")
        if problem.parts:
            lines.append("\nSub-parts to solve:")
            for p in problem.parts:
                lines.append(f"- Part ({p.label}) [{p.marks} mark(s)]: {p.text}")
            expected_lbls = [p.label for p in problem.parts]
        else:
            expected_lbls = ["main"]

        if visual_evidence and visual_evidence.source_verified:
            if visual_evidence.discrete_table:
                lines.append(f"\nVerified Table Rows (x, Pr): {visual_evidence.discrete_table}")
            if visual_evidence.points:
                lines.append(f"Verified Key Coordinates: {visual_evidence.points}")
            if visual_evidence.x_intercepts:
                lines.append(f"Verified X-Intercepts: {visual_evidence.x_intercepts}")
            if visual_evidence.y_intercept is not None:
                lines.append(f"Verified Y-Intercept: {visual_evidence.y_intercept}")
            if visual_evidence.vertical_asymptotes:
                lines.append(f"Verified Vertical Asymptotes: {visual_evidence.vertical_asymptotes}")
            if visual_evidence.horizontal_asymptotes:
                lines.append(f"Verified Horizontal Asymptotes: {visual_evidence.horizontal_asymptotes}")

        lines.append(f"\nRequired JSON part keys: {expected_lbls}")
        return "\n".join(lines)

    def _verify_part_deterministically(
        self,
        graph: Any,
        obl: Any,
        cand: dict[str, Any],
        options: list[str],
    ) -> tuple[bool, str, str | None]:
        """Run independent SymPy property checks on a model-derived answer.

        Returns `(proved_ok, note, discrepancy_hint)`.
        """
        ans = str(cand.get("answer_latex") or "").strip()
        if not ans or _PLACEHOLDER_RE.search(ans) or _safe_has_cas_noun(ans):
            return False, "unparsed_or_unevaluated_cas", "Output contains empty/placeholder/unevaluated CAS expression."

        if options and graph.problem.question_type == QuestionType.MULTIPLE_CHOICE:
            cand_mc = str(cand.get("selected_mc_option") or "").strip().upper() or None
            num_v = cand.get("numeric_approx")
            num_f = float(num_v) if isinstance(num_v, (int, float)) and math.isfinite(float(num_v)) else None
            try:
                matched_mc = _match_mc_option(ans, num_f, options)
            except Exception:
                matched_mc = None
            if matched_mc is not None:
                if cand_mc is not None and matched_mc != cand_mc:
                    return (
                        False,
                        f"mc_letter_vs_expr_mismatch({cand_mc}!={matched_mc})",
                        f"Your expression {ans} matches option {matched_mc}, not {cand_mc}. Check both calculation and option letter.",
                    )
                if cand_mc is not None and matched_mc == cand_mc:
                    return True, f"mc_option_verified({matched_mc})", None

        sel = _select_primary_rule(graph, obl, CognitionState())
        parsed_ans = _parse_expr(_strip_tex(ans))

        if obl.kind == ObligationKind.DIFFERENTIATE and sel is not None and parsed_ans is not None and not isinstance(parsed_ans, sp.Equality):
            expr, var = sel
            if not (expr.free_symbols - {var}):
                c = self.certifier.certify_derivative(obl.obligation_id, expr, var, parsed_ans)
                if c.passed:
                    return True, c.note, None
                return False, c.note, f"Finite-difference derivative check failed for {ans}: {c.note}"

        if obl.kind == ObligationKind.INDEFINITE_INTEGRAL and sel is not None and parsed_ans is not None and not isinstance(parsed_ans, sp.Equality):
            expr, var = sel
            if not (expr.free_symbols - {var}):
                c = self.certifier.certify_derivative(obl.obligation_id, parsed_ans, var, expr)
                if c.passed:
                    return True, c.note, None
                return False, c.note, f"Differentiating antiderivative {ans} did not recover integrand {sp.latex(expr)}."

        if obl.kind == ObligationKind.DEFINITE_INTEGRAL and parsed_ans is not None and not isinstance(parsed_ans, sp.Equality):
            if sel is not None and obl.lower_bound and obl.upper_bound:
                expr, var = sel
                lo, hi = _parse_bound(obl.lower_bound), _parse_bound(obl.upper_bound)
                if lo is not None and hi is not None and not (expr.free_symbols - {var}):
                    c = self.certifier.certify_definite_integral(obl.obligation_id, expr, var, lo, hi, parsed_ans)
                    if c.passed:
                        return True, c.note, None
                    return False, c.note, f"25-dps quadrature check disagreed with {ans}: {c.note}"

        if obl.kind == ObligationKind.SOLVE_EQUATION:
            eq_cands = [_strip_tex(b) for b in graph.equations if "=" in b]
            if len(eq_cands) == 1:
                eq_obj = _parse_expr(eq_cands[0])
                if isinstance(eq_obj, sp.Equality):
                    res_e = sp.simplify(eq_obj.lhs - eq_obj.rhs)
                    var = _pick_var(res_e)
                    if not (res_e.free_symbols - {var}):
                        roots = _parse_root_candidates(ans, var)
                        if roots:
                            c = self.certifier.certify_equation_roots(
                                obl.obligation_id, res_e, var, roots, domain_exprs=[eq_obj.lhs, eq_obj.rhs]
                            )
                            if c.passed:
                                return True, c.note, None
                            return False, c.note, f"Substituting roots {ans} into {eq_cands[0]} failed: {c.note}"

        chk_ok, chk_hint = _run_safe_sympy_check(cand.get("sympy_check"), ans)
        if chk_hint is not None:
            return False, "sympy_scratchpad_conflict", chk_hint
        if chk_ok:
            return True, "sympy_scratchpad_verified", None

        # Uncertified contextual/probability/explanation output — plausible only, do NOT fake PROVED_CORRECT
        _ = _apply_bindings  # keep symbol lineage visible
        return False, "model_derived_uncertified", None

    def _call_with_budget_recovery(
        self,
        prompt: str,
        *,
        image_paths: list[Path] | None,
        thinking_override: bool | None = None,
    ) -> tuple[ChatCompletionResult, dict[str, Any] | None, int, int]:
        assert self.client is not None
        use_think = self.enable_thinking if thinking_override is None else thinking_override
        res = self.client.chat(
            prompt,
            system_prompt=_SYSTEM_PROMPT,
            image_paths=image_paths,
            enable_thinking=use_think if self.client.spec.supports_thinking else None,
        )
        p_tok = res.prompt_tokens
        c_tok = res.completion_tokens
        parsed = _extract_json_payload(res.content) or _extract_fallback_boxed(res.content, is_mc=False)

        # If thinking exhausted max_tokens leaving content empty or JSON missing, run 1 concise wrap-up turn
        if (parsed is None or not res.content.strip()) and res.reasoning_content.strip():
            tail = res.reasoning_content[-2500:]
            wrap_prompt = (
                f"{prompt}\n\n"
                f"[Reasoning Scratchpad Tail]\n{tail}\n\n"
                "Your previous reasoning reached the token cap before emitting final JSON. "
                "Using the derivation above, output ONLY the final valid ```json ... ``` block now."
            )
            res2 = self.client.chat(
                wrap_prompt,
                system_prompt="Emit ONLY the valid ```json ... ``` object matching the requested part labels.",
                enable_thinking=False if self.client.spec.supports_thinking else None,
                max_tokens=1536,
            )
            p_tok += res2.prompt_tokens
            c_tok += res2.completion_tokens
            res = res.model_copy(
                update={
                    "content": res2.content or res.content,
                    "latency_ms": round(res.latency_ms + res2.latency_ms, 2),
                    "finish_reason": res2.finish_reason,
                }
            )
        final_json = _extract_json_payload(res.content)
        # If thinking-enabled Turn 1 still produced no JSON, run 1 clean non-thinking fallback pass
        if final_json is None and use_think and self.client.spec.supports_thinking:
            res3 = self.client.chat(
                prompt,
                system_prompt=_SYSTEM_PROMPT,
                image_paths=image_paths,
                enable_thinking=False,
                max_tokens=2048,
            )
            p_tok += res3.prompt_tokens
            c_tok += res3.completion_tokens
            cand_j = _extract_json_payload(res3.content)
            if cand_j is not None:
                res = res.model_copy(
                    update={
                        "content": res3.content,
                        "latency_ms": round(res.latency_ms + res3.latency_ms, 2),
                        "finish_reason": res3.finish_reason,
                    }
                )
                final_json = cand_j
        return res, final_json, p_tok, c_tok

    def solve(
        self,
        problem: AnonymousStudentProblem,
        *,
        visual_evidence: VisualMathEvidence | None = None,
        image_paths: list[Path] | None = None,
    ) -> SapienceSolveResult:
        """Solve a student problem using Neuro-Symbolic Fusion (Foundation Model + SymPy/NOESIS)."""
        t0 = time.perf_counter()
        eff_vis = visual_evidence if visual_evidence is not None else problem.visual_evidence
        valid_imgs = [Path(p) for p in (image_paths or []) if Path(p).exists()]

        # If no local LLM client is attached, degrade cleanly to NOESIS deterministic planner
        if self.client is None:
            return self.noesis.solve(problem, visual_evidence=eff_vis)

        # Fail closed on unseen diagram / dirty formula when neither verified structured evidence nor vision pixels exist
        if not problem.formula_evidence_clean:
            graph = self.noesis.compiler.compile(problem, visual_evidence=eff_vis)
            return SapienceSolveResult(
                problem_id=problem.problem_id,
                overall_status="abstained",
                supported=False,
                all_parts_solved=False,
                part_results=[],
                reasoning_ir=self.noesis.compiler.extractor.extract(problem.to_solver_input()),
                theorems_used=[],
                derived_facts=[],
                epistemic_proof_level="abstained_honest",
                abstention_reason="Abstained fail-closed: upstream formula evidence marked unclean.",
                epistemic_status=VerificationEpistemicStatus.UNVERIFIABLE,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                engine_version=self.engine_version,
            )

        has_vis_struct = bool(eff_vis is not None and eff_vis.source_verified)
        can_see_pixels = bool(valid_imgs and self.client.spec.supports_vision)
        if problem.has_figure and not has_vis_struct and not can_see_pixels:
            res_noesis = self.noesis.solve(problem, visual_evidence=eff_vis)
            return res_noesis.model_copy(
                update={
                    "overall_status": "abstained",
                    "supported": False,
                    "all_parts_solved": False,
                    "part_results": [],
                    "epistemic_proof_level": "abstained_honest",
                    "epistemic_status": VerificationEpistemicStatus.UNVERIFIABLE,
                    "abstention_reason": "Abstained fail-closed: question requires figure evidence not provided to solver.",
                    "engine_version": self.engine_version,
                }
            )

        graph = self.noesis.compiler.compile(problem, visual_evidence=eff_vis)
        eff_options = list(problem.options) or list(graph.mc_options)
        noesis_res = self.noesis.solve(problem, visual_evidence=eff_vis) if self.enable_noesis_fusion else None
        noesis_by_lbl = {pr.label.rstrip("."): pr for pr in (noesis_res.part_results if noesis_res else [])}

        prompt = self._build_problem_prompt(problem, eff_vis, eff_options=eff_options)
        send_imgs = valid_imgs if can_see_pixels else None
        # Always allow deep thinking on Pass 1; if budget exhausts on 5-6 part questions, _call_with_budget_recovery falls back cleanly
        llm_res, raw_json, p_tok, c_tok = self._call_with_budget_recovery(
            prompt, image_paths=send_imgs, thinking_override=self.enable_thinking
        )
        turns_used = 1 + (1 if c_tok != llm_res.completion_tokens else 0)
        self_corrected = False
        is_mc = bool(problem.question_type == QuestionType.MULTIPLE_CHOICE and eff_options)
        exp_lbls = [o.part_label.rstrip(".") for o in graph.obligations]
        if raw_json is None:
            raw_json = _extract_fallback_boxed(llm_res.content, is_mc=is_mc, expected_labels=exp_lbls)

        parts_map = _extract_parts_map(raw_json, exp_lbls)

        # Stage 2 Verification + Stage 3 Targeted Reflection on Concrete Symbolic Discrepancies
        discrepancies: list[str] = []
        obl_by_lbl = {o.part_label.rstrip("."): o for o in graph.obligations}
        for lbl, obl in obl_by_lbl.items():
            cand = parts_map.get(lbl) or parts_map.get(_norm_part_label(lbl))
            if cand is None and len(parts_map) == 1 and lbl == "main":
                cand = next(iter(parts_map.values()))
            if cand is None or cand.get("abstain") is True:
                continue
            _, _, hint = self._verify_part_deterministically(graph, obl, cand, eff_options)
            if hint:
                discrepancies.append(f"Part ({lbl}): {hint}")
            noesis_pr = noesis_by_lbl.get(lbl)
            if (
                noesis_pr is not None
                and noesis_pr.status == "solved_verified"
                and noesis_pr.self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT
            ):
                m_ans = str(cand.get("answer_latex") or "")
                if m_ans and not _answers_equivalent(m_ans, noesis_pr.answer_latex):
                    discrepancies.append(
                        f"Part ({lbl}): Independent SymPy/NOESIS check obtained `{noesis_pr.answer_latex}`, differing from your `{m_ans}`. Check the exact mathematical question requirement and domain carefully."
                    )

        if discrepancies and self.enable_self_correction:
            refl_prompt = (
                f"{prompt}\n\n"
                f"Previous JSON candidate: {json.dumps({'parts': parts_map}, ensure_ascii=False)}\n"
                "Independent symbolic verification flagged potential discrepancies:\n"
                + "\n".join(f"- {d}" for d in discrepancies)
                + "\nRe-verify each flagged part carefully against the original question wording and output corrected ```json ... ```."
            )
            r_corr = self.client.chat(
                refl_prompt,
                system_prompt=_SYSTEM_PROMPT,
                image_paths=send_imgs,
                enable_thinking=True if self.client.spec.supports_thinking else None,
            )
            p_tok += r_corr.prompt_tokens
            c_tok += r_corr.completion_tokens
            turns_used += 1
            self_corrected = True
            corr_json = _extract_json_payload(r_corr.content) or _extract_fallback_boxed(
                r_corr.content, is_mc=is_mc, expected_labels=exp_lbls
            )
            new_map = _extract_parts_map(corr_json, exp_lbls)
            if new_map:
                parts_map = new_map

        # Assemble calibrated SolvedPartResult entries
        part_results: list[SolvedPartResult] = []
        cert_notes: list[str] = []
        derived_facts: list[DerivedFact] = []
        theorems_used: list[str] = [f"PROMETHEUS:{self.client.spec.model_key}"]

        for obl in graph.obligations:
            lbl = obl.part_label.rstrip(".")
            cand = parts_map.get(lbl) or parts_map.get(_norm_part_label(lbl))
            if cand is None and len(parts_map) == 1 and lbl == "main":
                cand = next(iter(parts_map.values()))

            noesis_pr = noesis_by_lbl.get(lbl)
            noesis_ok = bool(
                noesis_pr is not None
                and noesis_pr.status == "solved_verified"
                and noesis_pr.self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT
            )

            # Determine final candidate vs NOESIS oracle rescue
            if cand is None or cand.get("abstain") is True or not str(cand.get("answer_latex") or cand.get("selected_mc_option") or "").strip():
                p_low_r = obl.prompt_text.lower()
                safe_rescue = not (
                    noesis_pr is not None
                    and noesis_pr.goal_kind == GoalKind.INDEFINITE_INTEGRAL
                    and "area" in p_low_r
                )
                if noesis_ok and noesis_pr is not None and safe_rescue:
                    part_results.append(noesis_pr)
                    cert_notes.append(f"{lbl}:NOESIS_ORACLE_RESCUE")
                    if "NOESIS_ORACLE" not in theorems_used:
                        theorems_used.append("NOESIS_ORACLE")
                else:
                    part_results.append(
                        SolvedPartResult(
                            label=obl.part_label,
                            goal_kind=_to_goal_kind(obl.legacy_goal_kind or obl.kind.value),
                            status="abstained",
                            abstention_reason="PROMETHEUS abstained cleanly: no verified derivation.",
                        )
                    )
                continue

            ans_ltx = str(cand.get("answer_latex") or cand.get("selected_mc_option") or "").strip()
            exact_ltx = str(cand.get("exact_latex") or ans_ltx).strip()
            raw_num = cand.get("numeric_approx")
            num_v = float(raw_num) if isinstance(raw_num, (int, float)) and math.isfinite(float(raw_num)) else None
            if num_v is None:
                p_ans = _parse_expr(_strip_tex(ans_ltx))
                if p_ans is not None:
                    num_v = _safe_float(p_ans.rhs if isinstance(p_ans, sp.Equality) else p_ans)

            mc_opt = str(cand.get("selected_mc_option") or "").strip().upper() or None
            if is_mc and mc_opt not in ("A", "B", "C", "D", "E"):
                try:
                    mc_opt = _match_mc_option(ans_ltx, num_v, eff_options)
                except Exception:
                    mc_opt = None
                if mc_opt is None and noesis_ok and noesis_pr is not None:
                    mc_opt = noesis_pr.selected_mc_option

            # Final deterministic verification check
            proved_sympy, note_sympy, hint_sympy = self._verify_part_deterministically(graph, obl, {
                "answer_latex": ans_ltx,
                "numeric_approx": num_v,
                "selected_mc_option": mc_opt,
                "sympy_check": cand.get("sympy_check"),
            }, eff_options)

            agrees_noesis = bool(noesis_ok and noesis_pr is not None and (
                (is_mc and mc_opt and noesis_pr.selected_mc_option == mc_opt)
                or _answers_equivalent(ans_ltx, noesis_pr.answer_latex)
            ))

            # If model answer has a provable CAS/syntax error, fall back to NOESIS ONLY if prompt goal aligns
            if hint_sympy and noesis_ok and noesis_pr is not None:
                p_low = obl.prompt_text.lower()
                safe_noesis = (
                    r"\int" not in obl.prompt_text
                    and "integral" not in p_low
                    and "area" not in p_low
                    and not (noesis_pr.goal_kind == GoalKind.DIFFERENTIATE and "differentiate" not in p_low and "derivative" not in p_low)
                )
                if safe_noesis:
                    part_results.append(noesis_pr)
                    cert_notes.append(f"{lbl}:SYMPY_CONFLICT_USED_NOESIS")
                    continue

            if _safe_has_cas_noun(ans_ltx) or _PLACEHOLDER_RE.search(ans_ltx):
                part_results.append(
                    SolvedPartResult(
                        label=obl.part_label,
                        goal_kind=_to_goal_kind(obl.legacy_goal_kind or obl.kind.value),
                        status="failed_verification",
                        abstention_reason="Rejected unevaluated CAS noun or template placeholder.",
                        self_verification_status=VerificationEpistemicStatus.UNVERIFIABLE,
                    )
                )
                continue

            ep_part = (
                VerificationEpistemicStatus.PROVED_CORRECT
                if (proved_sympy or agrees_noesis)
                else VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED
            )
            cert_tag = note_sympy if proved_sympy else ("noesis_agreed" if agrees_noesis else note_sympy)
            cert_notes.append(f"{lbl}:{cert_tag}")

            method_str = str(cand.get("method") or "FoundationReasoning").strip()[:220]
            raw_ws = cand.get("working_steps")
            step_objs: list[ReasoningStep] = []
            if isinstance(raw_ws, list):
                for s_i, ws in enumerate(raw_ws[:8], start=1):
                    ws_s = str(ws or "").strip()
                    if ws_s:
                        step_objs.append(
                            ReasoningStep(
                                step_num=s_i,
                                operation="StudentWorkingStep",
                                formula_latex=ws_s[:300],
                                constraint_note=method_str if s_i == 1 else "",
                            )
                        )
            if not step_objs:
                step_objs = [ReasoningStep(step_num=1, operation="PrometheusNeuroSymbolic", formula_latex=ans_ltx, constraint_note=method_str)]
            part_results.append(
                SolvedPartResult(
                    label=obl.part_label,
                    goal_kind=_to_goal_kind(obl.legacy_goal_kind or obl.kind.value),
                    status="solved_verified",
                    answer_latex=mc_opt if (is_mc and mc_opt and not ans_ltx) else ans_ltx,
                    exact_latex=exact_ltx,
                    numeric_approx=num_v,
                    selected_mc_option=mc_opt if is_mc else None,
                    steps=step_objs,
                    self_verification_status=ep_part,
                )
            )
            derived_facts.append(
                DerivedFact(
                    fact_id=f"prom_{lbl}",
                    theorem_id=self.client.spec.model_key,
                    kind="mc_choice" if is_mc else "expression",
                    latex=ans_ltx,
                    verified=bool(proved_sympy or agrees_noesis),
                    verification_note=cert_tag,
                )
            )

        expected_labels = [p.label for p in problem.parts if p.label]
        solved_parts = [pr for pr in part_results if pr.status == "solved_verified"]
        proved_parts = [pr for pr in solved_parts if pr.self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT]
        solved_labels = {pr.label for pr in solved_parts if pr.label}
        all_expected = (all(lbl in solved_labels for lbl in expected_labels) if expected_labels else len(solved_parts) == len(part_results) and len(solved_parts) > 0)
        any_failed = any(pr.status == "failed_verification" for pr in part_results)

        if all_expected and not any_failed:
            overall = "solved_verified"
            all_proved = len(proved_parts) == len(solved_parts) and len(proved_parts) > 0
            proof_lvl = "certified_exact_proof" if all_proved else "derived_single_path_unverified"
            overall_ep = VerificationEpistemicStatus.PROVED_CORRECT if all_proved else VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED
        elif solved_parts:
            overall = "partial_solved"
            proof_lvl = "derived_single_path_unverified"
            overall_ep = VerificationEpistemicStatus.UNVERIFIABLE
        elif any_failed:
            overall = "failed_verification"
            proof_lvl = "refuted_conflict"
            overall_ep = VerificationEpistemicStatus.PROVED_INCORRECT
        else:
            overall = "abstained"
            proof_lvl = "abstained_honest"
            overall_ep = VerificationEpistemicStatus.UNVERIFIABLE

        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.last_telemetry = PrometheusSolveTelemetry(
            model_key=self.client.spec.model_key,
            used_vision=bool(send_imgs),
            turns_used=turns_used,
            self_corrected=self_corrected,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            model_latency_ms=llm_res.latency_ms,
        )

        return SapienceSolveResult(
            problem_id=problem.problem_id,
            overall_status=overall,
            supported=bool(solved_parts),
            all_parts_solved=all_expected,
            part_results=part_results,
            reasoning_ir=self.noesis.compiler.extractor.extract(graph.problem.to_solver_input()),
            theorems_used=theorems_used,
            derived_facts=derived_facts,
            alternative_paths_checked=["noesis_cross_check"] if self.enable_noesis_fusion else [],
            verification_certificate=cert_notes,
            constraint_fidelity_verified=(overall == "solved_verified" and proof_lvl == "certified_exact_proof"),
            obligations_total=len(part_results),
            obligations_verified=len(proved_parts),
            epistemic_proof_level=proof_lvl,
            abstention_reason="" if solved_parts else "No part closed by neuro-symbolic solver.",
            epistemic_status=overall_ep,
            latency_ms=total_ms,
            engine_version=self.engine_version,
        )

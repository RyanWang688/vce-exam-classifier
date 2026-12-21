"""Phase XI: Subject-Calibrated Embedding IRT & RTX 3070 8GB Multi-Model Specialist Scheduler."""

from __future__ import annotations

import json
import re
import subprocess
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Literal

import numpy as np
import sympy as sp
from pydantic import Field

from mie.data.schemas import QuestionType, StrictModel, Subject
from mie.frontier.intrinsic_difficulty import (
    EmbeddingIRTRegressor,
    extract_intrinsic_content_features,
)
from mie.frontier.pedagogy_evaluator import (
    InstructionalContextTier,
    TeacherGradePedagogyEvaluator,
    TenDimPedagogicalReport,
)
from mie.prometheus.runtime import BUILTIN_MODEL_SPECS, LocalFoundationClient, LocalLlamaServerManager
from mie.prometheus.solver import _extract_json_payload
from mie.sapience.world_model import AnonymousStudentProblem
from mie.service.blind_grader import _single_answer_matches
from mie.sophia.exam_evaluator import CasSolvabilityCheckResult, CasSolvabilityPrecheck
from mie.sophia.psychometrics import (
    facility_to_logit,
    facility_to_vcaa_tier,
    logit_to_facility,
    vcaa_tier_to_3class,
)
from mie.studio.publisher import MathVisualSpec
from mie.vcaa.intelligence import ExamMode

_STUDIO_DIR = Path(__file__).resolve().parent
DEFAULT_SUBJECT_IRT_PATH = _STUDIO_DIR / "subject_irt_v1.json"


class AuthorDraftPayload(StrictModel):
    """Structured item produced autonomously by ATHENA/OmniEdu before & after NEXUS revision."""

    slot_id: str
    origin: str
    grade_level: str
    subject: Subject
    question_type: QuestionType
    marks: int = Field(..., ge=1)
    intended_tier: InstructionalContextTier
    exam_mode: ExamMode | None = None
    problem: AnonymousStudentProblem
    expected_final_answers: dict[str, str] = Field(default_factory=dict)
    answer_format_hints: dict[str, str] = Field(default_factory=dict)
    worked_solution: str = ""
    alternative_solution: str = ""
    marking_guide: list[str] = Field(default_factory=list)
    common_student_errors: list[str] = Field(default_factory=list)
    visual_spec: MathVisualSpec | None = None


class IndependentVerificationResult(StrictModel):
    """Outcome of answer-isolated blind solving + SymPy symbolic/numeric comparison (NO default pass)."""

    problem_id: str
    status: Literal[
        "independently_verified",
        "math_mismatch_rejected",
        "cas_defect_rejected",
        "unverifiable_abstained",
    ]
    cas_check: CasSolvabilityCheckResult
    blind_solver_answers: dict[str, str] = Field(default_factory=dict)
    blind_solver_working: str = ""
    matched_parts: int = 0
    total_expected_parts: int = 0
    discrepancy_notes: list[str] = Field(default_factory=list)


def query_gpu_status() -> tuple[int | None, int | None]:
    """Query `(free_vram_mib, gpu_utilization_pct)` via `nvidia-smi`, or `(None, None)` if unavailable."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free,utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None, None
        first_line = proc.stdout.strip().splitlines()[0].strip()
        parts = [p.strip() for p in first_line.split(",")]
        free_mib = int(float(parts[0])) if len(parts) >= 1 else None
        util_pct = int(float(parts[1])) if len(parts) >= 2 else None
        return free_mib, util_pct
    except Exception:
        return None, None


def query_gpu_free_vram_mib() -> int | None:
    """Query free GPU VRAM in MiB via `nvidia-smi`, or return None when unavailable."""
    return query_gpu_status()[0]


def wait_for_gpu_vram(
    min_free_mib: int = 5800,
    *,
    max_util_pct: int = 40,
    poll_interval_s: float = 30.0,
    max_wait_s: float = 7200.0,
) -> int | None:
    """Wait politely without touching external jobs until free VRAM >= `min_free_mib` and GPU is idle."""
    t0 = time.monotonic()
    logged_wait = False
    while True:
        free_mib, util_pct = query_gpu_status()
        vram_ok = free_mib is None or free_mib >= min_free_mib
        util_ok = util_pct is None or util_pct <= max_util_pct
        if vram_ok and util_ok:
            return free_mib
        if not logged_wait:
            print(
                f"[GPU-GUARD] Yielding GPU cleanly (free={free_mib} MiB < {min_free_mib}, util={util_pct}% > {max_util_pct}%)...",
                flush=True,
            )
            logged_wait = True
        if time.monotonic() - t0 >= max_wait_s:
            return free_mib
        time.sleep(max(0.05, poll_interval_s))


def extract_symbolic_cognitive_features(problem: AnonymousStudentProblem) -> np.ndarray:
    """Extract 4 curriculum-grounded cognitive-load features for low-N subjects (e.g. Mathematical Methods)."""
    s = " ".join(
        [
            problem.stem or "",
            " ".join(pt.text for pt in problem.parts),
            " ".join(problem.options),
        ]
    )
    n_par = len(set(re.findall(r"\b([abckmpw])\b", s)))
    has_dom = int(
        bool(
            re.search(
                r"\\setminus|\\in\s*R|>\s*0|>\s*1|<\s*0|parameter|real\s+constant|positive\s+real",
                s,
                re.I,
            )
        )
    )
    n_fn = len(set(re.findall(r"\b([fghp])\s*\(", s)))
    return np.array([float(np.log1p(len(s))), float(n_par), float(has_dom), float(n_fn)], dtype=np.float64)


class SubjectSpecificIRTCalibrator:
    """Subject-partitioned position-free Embedding-IRT calibrator (MM / SM / GM + pooled + K-12)."""

    def __init__(self) -> None:
        self.pooled: EmbeddingIRTRegressor = EmbeddingIRTRegressor(max_emb_components=12)
        self.by_subject: dict[str, EmbeddingIRTRegressor] = {}
        self.symbolic_heads: dict[str, dict[str, Any]] = {}
        self.training_provenance: dict[str, Any] = {}

    def fit(
        self,
        items: list[dict[str, Any]],
        X_content: np.ndarray,
        E_emb: np.ndarray,
        *,
        provenance: dict[str, Any] | None = None,
    ) -> SubjectSpecificIRTCalibrator:
        """Fit pooled regressor + per-subject regressors strictly without exam position features."""
        y_fac = np.array([float(it["true_facility"]) for it in items], dtype=np.float64)
        groups = [str(it["paper_id"]) for it in items]
        self.training_provenance = dict(provenance or {})
        self.pooled = EmbeddingIRTRegressor(max_emb_components=12).fit(
            X_content,
            y_fac,
            E_emb=E_emb,
            groups=groups,
            provenance=self.training_provenance,
        )

        self.by_subject = {}
        self.symbolic_heads = {}
        for subj in (Subject.GENERAL_MATHEMATICS.value, Subject.MATHEMATICAL_METHODS.value, Subject.SPECIALIST_MATHEMATICS.value):
            idx = [i for i, it in enumerate(items) if str(it["subject"]) == subj]
            subj_papers = {groups[i] for i in idx}
            # Require >=45 items across >=3 distinct papers so inner LOPO-CV tunes alpha without small-sample overfit
            if len(idx) >= 45 and len(subj_papers) >= 3:
                k_comp = 8 if len(idx) >= 60 else 4
                reg = EmbeddingIRTRegressor(max_emb_components=k_comp).fit(
                    X_content[idx],
                    y_fac[idx],
                    E_emb=E_emb[idx],
                    groups=[groups[i] for i in idx],
                    provenance={"subject": subj, "n_train": len(idx), "n_papers": len(subj_papers)},
                )
                self.by_subject[subj] = reg
            elif 25 <= len(idx) < 45:
                Z_sub = np.vstack([extract_symbolic_cognitive_features(items[i]["problem"]) for i in idx])
                mu = Z_sub.mean(axis=0)
                sd = np.maximum(Z_sub.std(axis=0), 1e-6)
                Z_norm = (Z_sub - mu) / sd
                b_sub = np.array([facility_to_logit(float(y_fac[i])) for i in idx], dtype=np.float64)
                b_mean = float(b_sub.mean())
                alpha = 25.0
                w = np.linalg.solve(Z_norm.T @ Z_norm + alpha * np.eye(Z_norm.shape[1]), Z_norm.T @ (b_sub - b_mean))
                resid_se = float(np.std((b_mean + Z_norm @ w) - b_sub))
                self.symbolic_heads[subj] = {
                    "mu": [round(float(v), 6) for v in mu],
                    "sd": [round(float(v), 6) for v in sd],
                    "b_mean": round(b_mean, 6),
                    "w": [round(float(v), 6) for v in w],
                    "se": round(max(0.2, resid_se), 4),
                    "n_train": len(idx),
                }
        return self

    def predict(
        self,
        problem: AnonymousStudentProblem,
        emb_vec: np.ndarray | None = None,
        *,
        grade_level: str = "VCE Year 12 Mathematical Methods",
    ) -> dict[str, Any]:
        """Predict subject-calibrated facility, IRT b, SE, and 3-class label (position-free)."""
        x_c, _ = extract_intrinsic_content_features(problem)
        subj_key = problem.subject.value
        sub_reg = self.by_subject.get(subj_key)
        sym_head = self.symbolic_heads.get(subj_key)
        b_pool, se_pool = self.pooled.predict_logit(x_c, emb_vec)

        if sub_reg is not None and sub_reg.is_fitted:
            b_sub, se_sub = sub_reg.predict_logit(x_c, emb_vec)
            # Blend subject-specific head cleanly with global pooled prior to reduce variance on small subjects (SM n=46)
            w_sub = 0.70 if subj_key == Subject.GENERAL_MATHEMATICS.value else 0.55
            b_hat = w_sub * b_sub + (1.0 - w_sub) * b_pool
            se = min(se_pool, se_sub)
            method = f"subject_specific_irt({subj_key})"
        elif sym_head is not None and not grade_level.lower().startswith("year "):
            z_raw = extract_symbolic_cognitive_features(problem)
            mu = np.array(sym_head["mu"], dtype=np.float64)
            sd = np.maximum(np.array(sym_head["sd"], dtype=np.float64), 1e-6)
            w = np.array(sym_head["w"], dtype=np.float64)
            b_hat = float(sym_head["b_mean"]) + float(((z_raw - mu) / sd) @ w)
            se = float(sym_head.get("se", se_pool))
            method = f"symbolic_cognitive_irt({subj_key})"
        else:
            b_hat = b_pool
            se = se_pool
            method = "pooled_embedding_irt"

        # K-12 developmental cohort adjustment (lower-year items matched against target cohort expectations)
        m_yr = re.search(r"year\s*(\d+)", grade_level.lower())
        if m_yr:
            yr = int(m_yr.group(1))
            if yr == 7:
                b_hat -= 0.45
            elif yr in (8, 9):
                b_hat -= 0.25
            elif yr == 10:
                b_hat -= 0.12

        fac = round(logit_to_facility(b_hat), 4)
        return {
            "predicted_facility": fac,
            "irt_logit": round(b_hat, 4),
            "uncertainty_se": round(se, 4),
            "difficulty_tier": facility_to_vcaa_tier(fac),
            "difficulty_3class": vcaa_tier_to_3class(fac),
            "calibration_method": method,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "pooled": self.pooled.to_dict(),
            "by_subject": {k: v.to_dict() for k, v in self.by_subject.items()},
            "symbolic_heads": dict(self.symbolic_heads),
            "training_provenance": self.training_provenance,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> SubjectSpecificIRTCalibrator:
        obj = cls()
        obj.pooled = EmbeddingIRTRegressor.from_dict(payload["pooled"])
        obj.by_subject = {k: EmbeddingIRTRegressor.from_dict(v) for k, v in (payload.get("by_subject") or {}).items()}
        obj.symbolic_heads = dict(payload.get("symbolic_heads") or {})
        obj.training_provenance = dict(payload.get("training_provenance") or {})
        return obj


def check_anti_inflation_tier(
    problem: AnonymousStudentProblem,
    intended_tier: InstructionalContextTier,
) -> tuple[InstructionalContextTier, str | None]:
    """Ensure routine textbook drills are never falsely inflated to `high_discrimination_challenge`."""
    if intended_tier != InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE:
        return intended_tier, None
    full = (problem.stem or "") + "\n" + "\n".join(p.text for p in problem.parts)
    low = full.lower()
    has_depth_signals = bool(
        re.search(r"(prove|show\s+that|hence|parameter|unique|no\s+solution|justify|explain|maximis|minimi|terminal|enclos|induction|conditional)", low)
    )
    if problem.marks < 4 or (len(problem.parts) <= 1 and not has_depth_signals):
        return (
            InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION,
            "Anti-inflation tier downgrade: routine single-concept drill (<4m or lacking parameter/proof synthesis) cannot be classified as high_discrimination_challenge.",
        )
    return intended_tier, None


_LATEX_ESC_CMD_RE = re.compile(
    r"(?<!\\)\\(?=(?:frac|forall|floor|text|theta|times|tan|tau|triangle|to|top|right|rho|binom|begin|beta|bar|big|neq|notin|nabla|nu)(?![a-zA-Z]))"
)
_INVALID_JSON_ESC_RE = re.compile(r'(?<!\\)\\(?![\\"/bfnrtu])')


def _sanitize_unescaped_latex(raw: str) -> str:
    """Escape raw LaTeX backslashes inside JSON without breaking literal JSON newlines or quotes."""
    s = _LATEX_ESC_CMD_RE.sub(r"\\\\", raw)
    return _INVALID_JSON_ESC_RE.sub(r"\\\\", s)


def _close_truncated_json(raw: str) -> str:
    """Attempt best-effort closure of truncated JSON strings, arrays, and objects."""
    s = raw.strip()
    s = re.sub(r",\s*([}\]])", r"\1", s)
    in_str = False
    esc = False
    stack: list[str] = []
    for ch in s:
        if esc:
            esc = False
            continue
        if in_str:
            if ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in ("}", "]") and stack and stack[-1] == ch:
            stack.pop()
    if in_str:
        s = s.rstrip("\\") + '"'
    s = re.sub(r",\s*$", "", s.rstrip())
    if stack:
        s += "".join(reversed(stack))
    return s


def _parse_lenient_json_dict(raw_content: str) -> dict[str, Any]:
    """Parse strict, LaTeX-unescaped, or truncated JSON objects from LLM responses."""
    fast = _extract_json_payload(raw_content)
    if isinstance(fast, dict) and fast:
        return fast
    text = (raw_content or "").strip()
    if not text:
        return {}
    # Strip markdown fences if unclosed
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)
    first_brace = text.find("{")
    if first_brace == -1:
        return {}
    cand = text[first_brace:]
    sanitized = _sanitize_unescaped_latex(cand)
    for attempt in (sanitized, _close_truncated_json(sanitized)):
        try:
            obj = json.loads(attempt, strict=False)
            if isinstance(obj, dict) and obj:
                return obj
        except Exception:
            continue
    last_brace = cand.rfind("}")
    if last_brace > 0:
        sliced = _sanitize_unescaped_latex(cand[: last_brace + 1])
        for attempt in (sliced, _close_truncated_json(sliced)):
            try:
                obj = json.loads(attempt, strict=False)
                if isinstance(obj, dict) and obj:
                    return obj
            except Exception:
                continue
    return {}


def _normalize_latex_canonical(expr: str) -> str:
    """Normalize cosmetic LaTeX formatting without changing mathematical meaning."""
    s = (expr or "").strip()
    s = s.replace("$$", "").replace("$", "").replace(r"\(", "").replace(r"\)", "")
    s = re.sub(r"\\(?:left|right|displaystyle|quad|qquad|,|;|!|:)\b", "", s)
    s = s.replace(r"\,", "").replace(r"\;", "").replace(r"\!", "")
    s = s.replace(r"\times", r"\cdot")
    return re.sub(r"\s+", "", s)


def _strip_outer_latex_text_wrappers(expr: str) -> str:
    """Strip harmless prose wrappers around domain clauses like `domain: [6, 31]` or `Domain of $f^{-1}$ is [6, 31]`."""
    s = (expr or "").strip().replace("$", "")
    s = re.sub(r"\\text\s*\{\s*domain\s*:?\s*\}", "domain:", s, flags=re.IGNORECASE)
    s = re.sub(r"^\s*domain(?:\s+of\s+[^:is]+)?\s*(?::|is|=)\s*", "", s, flags=re.IGNORECASE)
    return s.strip()


def _latex_to_sympy_friendly(expr: str) -> str:
    """Convert common LaTeX fractions, surds, constants, and wrappers into SymPy-parseable text."""
    s = (expr or "").strip().replace("$$", "").replace("$", "").replace(r"\(", "").replace(r"\)", "")
    s = re.sub(r"\\(?:left|right|displaystyle|quad|qquad)\b", " ", s)
    s = s.replace(r"\,", " ").replace(r"\;", " ").replace(r"\!", "")
    s = s.replace(r"\cdot", "*").replace(r"\times", "*").replace(r"\pi", "pi").replace(r"\ln", "log")
    # Iteratively convert simple \frac{a}{b} -> ((a)/(b))
    for _ in range(4):
        new_s = re.sub(r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"((\1)/(\2))", s)
        if new_s == s:
            break
        s = new_s
    s = re.sub(r"\\sqrt\s*\{([^{}]+)\}", r"sqrt(\1)", s)
    s = re.sub(r"\^\{([^{}]+)\}", r"**(\1)", s)
    return re.sub(r"\s+", " ", s).strip()


def _split_top_level_roots(expr: str) -> list[str]:
    """Split multi-root math strings on connectors and depth-0 commas without splitting inside (...)/[...]/\\frac{...}."""
    s = (expr or "").strip()
    if s.startswith("$$") and s.endswith("$$") and len(s) >= 4:
        s = s[2:-2].strip()
    elif s.startswith("$") and s.endswith("$") and len(s) >= 2:
        s = s[1:-1].strip()
    s = re.sub(r"\\text\s*\{\s*(?:and|or|,)\s*\}", " ; ", s, flags=re.IGNORECASE)
    s = re.sub(r"(?:\\land|\\lor)\b", " ; ", s)
    s = re.sub(r"\s+(?:and|or)\s+", " ; ", s, flags=re.IGNORECASE)
    s = re.sub(r"\\(?:quad|qquad)\b", " ", s)

    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in s:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        if depth == 0 and ch in ",;":
            tok = "".join(buf).strip()
            if tok:
                parts.append(tok)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _strip_var_assignment(tok: str) -> tuple[str | None, str]:
    """Split leading `var = rhs` if single assignment, returning `(lhs_var_or_None, rhs)`."""
    t = _strip_outer_latex_text_wrappers(tok)
    m = re.match(r"^\s*([a-zA-Z](?:\^\{?-?\d+\}?|'|\s*\([a-zA-Z]\)|_\{?[a-zA-Z0-9]+\}?)*)\s*=\s*(.+)$", t)
    if m and "=" not in m.group(2):
        lhs = re.sub(r"\s+", "", m.group(1)).lower()
        return lhs, m.group(2).strip()
    return None, t


def _sympy_antiderivative_equiv(pred_rhs: str, exp_rhs: str) -> bool:
    """Check derivative equality up to an arbitrary additive constant `+ C` for explicit antiderivatives."""
    try:
        from sympy.parsing.sympy_parser import (
            implicit_multiplication_application,
            parse_expr,
            standard_transformations,
        )

        tfms = standard_transformations + (implicit_multiplication_application,)
        p_clean = re.sub(r"\s*[+\-]\s*[cCkK]\s*$", "", _latex_to_sympy_friendly(pred_rhs)).strip()
        e_clean = re.sub(r"\s*[+\-]\s*[cCkK]\s*$", "", _latex_to_sympy_friendly(exp_rhs)).strip()
        if not p_clean or not e_clean:
            return False
        local_syms = {"x": sp.Symbol("x"), "t": sp.Symbol("t"), "pi": sp.pi, "e": sp.E}
        p_ex = parse_expr(p_clean.replace("^", "**"), local_dict=local_syms, transformations=tfms)
        e_ex = parse_expr(e_clean.replace("^", "**"), local_dict=local_syms, transformations=tfms)
        syms = (p_ex.free_symbols | e_ex.free_symbols) - {sp.Symbol("C"), sp.Symbol("c")}
        if not syms:
            return False
        diff = sp.simplify(p_ex - e_ex)
        return all(sp.simplify(sp.diff(diff, sym)) == 0 for sym in syms)
    except Exception:
        return False


def _answers_mathematically_equivalent(
    pred: str,
    expected: str,
    *,
    _depth: int = 0,
    allow_constant_shift: bool = False,
) -> tuple[bool, str]:
    """Compare scalar, normalized LaTeX, SymPy expression, or multi-root math answers strictly."""
    if not (pred or "").strip() or not (expected or "").strip():
        return False, "empty_answer"

    if _normalize_latex_canonical(pred) == _normalize_latex_canonical(expected):
        return True, "exact_normalized_latex"

    ok_direct, note_direct = _single_answer_matches(pred, None, [expected])
    if ok_direct:
        return True, note_direct

    p_sym = _latex_to_sympy_friendly(pred)
    e_sym = _latex_to_sympy_friendly(expected)
    if p_sym and e_sym and (p_sym != pred or e_sym != expected):
        ok_sym, note_sym = _single_answer_matches(p_sym, None, [e_sym])
        if ok_sym:
            return True, f"sympy_latex_equiv({note_sym})"

    p_var, p_rhs = _strip_var_assignment(pred)
    e_var, e_rhs = _strip_var_assignment(expected)
    if (p_var or e_var) and (p_var is None or e_var is None or p_var == e_var):
        if _normalize_latex_canonical(p_rhs) == _normalize_latex_canonical(e_rhs):
            return True, "rhs_exact_latex"
        ok_rhs, note_rhs = _single_answer_matches(_latex_to_sympy_friendly(p_rhs), None, [_latex_to_sympy_friendly(e_rhs)])
        if ok_rhs:
            return True, f"rhs_equiv({note_rhs})"

    if allow_constant_shift and _sympy_antiderivative_equiv(p_rhs, e_rhs):
        return True, "sympy_antiderivative_const_equiv"

    if _depth == 0:
        p_roots = _split_top_level_roots(pred)
        e_roots = _split_top_level_roots(expected)
        if len(p_roots) > 1 and len(p_roots) == len(e_roots):
            p_norm = [_strip_var_assignment(x) for x in p_roots]
            e_norm = [_strip_var_assignment(x) for x in e_roots]
            used: set[int] = set()
            for pv, pr in p_norm:
                matched_idx: int | None = None
                for j, (ev, er) in enumerate(e_norm):
                    if j in used:
                        continue
                    if pv is not None and ev is not None and pv != ev:
                        continue
                    ok_el, _ = _answers_mathematically_equivalent(
                        pr,
                        er,
                        _depth=1,
                        allow_constant_shift=allow_constant_shift,
                    )
                    if ok_el:
                        matched_idx = j
                        break
                if matched_idx is None:
                    return False, note_direct
                used.add(matched_idx)
            return True, f"multi_root_set_equiv(n={len(e_roots)})"
    return False, note_direct


def _extract_mc_letter(val: str) -> str | None:
    """Extract standalone MC option letter A-E without mistaking words/variables like `cos(x)` or `e^x`."""
    m = re.match(r"^\s*([A-E])(?:[\.\)\:]|\s*$)", (val or "").strip(), re.IGNORECASE)
    return m.group(1).upper() if m else None


def _parse_mc_options_map(options: list[str]) -> dict[str, str]:
    """Map option labels A-E to stripped option body expressions."""
    out: dict[str, str] = {}
    for opt in options:
        m = re.match(r"^\s*([A-E])[\.\)\:]\s*(.+)$", (opt or "").strip(), re.IGNORECASE)
        if m:
            out[m.group(1).upper()] = m.group(2).strip()
    return out


def _mc_answer_matches(pred_val: str, author_val: str, options: list[str]) -> tuple[bool, str]:
    """Verify MC match by standalone letter OR unambiguous option-body mathematical equivalence."""
    p_let = _extract_mc_letter(pred_val)
    a_let = _extract_mc_letter(author_val)
    if p_let is not None and a_let is not None:
        return (p_let == a_let, f"mc_letter({p_let}=={a_let})" if p_let == a_let else f"mc_letter_mismatch({p_let}!={a_let})")
    if a_let is None:
        return False, f"invalid_author_mc_letter('{author_val}')"
    opt_map = _parse_mc_options_map(options)
    if a_let not in opt_map:
        return False, f"missing_mc_option('{a_let}')"
    if _answers_mathematically_equivalent(pred_val, opt_map[a_let])[0]:
        for other_k, other_body in opt_map.items():
            if other_k != a_let and _answers_mathematically_equivalent(pred_val, other_body)[0]:
                return False, f"ambiguous_duplicate_mc_option({a_let},{other_k})"
        return True, f"mc_option_value_equiv({a_let})"
    return False, f"mc_value_mismatch(pred='{pred_val}', target='{a_let}: {opt_map[a_let]}')"


class MultiModelSpecialistScheduler:
    """Staged RTX 3070 8GB specialist scheduler orchestrating Embedding + Phi-4 + OmniEdu + CAS/Qwen3-8B."""

    def __init__(
        self,
        *,
        calibrator: SubjectSpecificIRTCalibrator | None = None,
        bank_embeddings: np.ndarray | None = None,
        bank_ids: list[str] | None = None,
        clients_override: dict[str, LocalFoundationClient] | None = None,
    ) -> None:
        if calibrator is not None:
            self.calibrator = calibrator
        elif DEFAULT_SUBJECT_IRT_PATH.exists():
            self.calibrator = SubjectSpecificIRTCalibrator.from_dict(json.loads(DEFAULT_SUBJECT_IRT_PATH.read_text(encoding="utf-8")))
        else:
            self.calibrator = SubjectSpecificIRTCalibrator()
        self.bank_embeddings = bank_embeddings
        self.bank_ids = list(bank_ids or [])
        self.clients_override = clients_override or {}
        self.cas_precheck = CasSolvabilityPrecheck()

    def _run_with_model(self, model_key: str, *, ctx_size: int = 3072) -> Any:
        if model_key in self.clients_override:
            return nullcontext(self.clients_override[model_key])
        min_vram = 2500 if model_key in ("qwen3-embedding-0.6b", "phi-4-mini-instruct") else 5800
        free_mib = wait_for_gpu_vram(min_free_mib=min_vram, max_util_pct=40)
        upd: dict[str, Any] = {"ctx_size": ctx_size}
        if model_key == "qwen3-8b" and free_mib is not None and free_mib < 7200:
            safe_ngl = max(12, min(36, int((free_mib - 2300) / 140)))
            upd["gpu_layers"] = safe_ngl
        spec = BUILTIN_MODEL_SPECS[model_key].model_copy(update=upd)
        return LocalLlamaServerManager(spec, include_mmproj=False, n_parallel=1)

    def batch_embed_and_calibrate(self, drafts: list[AuthorDraftPayload]) -> list[dict[str, Any]]:
        """Pass 1 (`Qwen3-Embedding-0.6B`): Compute position-free subject-calibrated difficulty & originality."""
        if not drafts:
            return []
        texts = [
            f"Subject: {d.subject.value} | Type: {d.question_type.value} | Marks: {d.marks}\n{d.problem.stem}\n"
            + "\n".join(f"({pt.label}) [{pt.marks}m] {pt.text}" for pt in d.problem.parts)
            for d in drafts
        ]
        vecs: list[list[float]] = []
        with self._run_with_model("qwen3-embedding-0.6b", ctx_size=4096) as cli:
            if cli is not None:
                vecs = cli.embed(texts)

        out: list[dict[str, Any]] = []
        for idx, d in enumerate(drafts):
            emb_v = np.array(vecs[idx], dtype=np.float64) if idx < len(vecs) and vecs[idx] else None
            pred = self.calibrator.predict(d.problem, emb_v, grade_level=d.grade_level)
            max_sim = 0.0
            nearest_id = None
            if emb_v is not None and self.bank_embeddings is not None and len(self.bank_embeddings) > 0:
                norm_e = emb_v / max(1e-9, float(np.linalg.norm(emb_v)))
                sims = self.bank_embeddings @ norm_e
                best_i = int(np.argmax(sims))
                max_sim = round(float(sims[best_i]), 4)
                if best_i < len(self.bank_ids):
                    nearest_id = self.bank_ids[best_i]
            pred["max_dev_cosine_sim"] = max_sim
            pred["nearest_dev_id"] = nearest_id
            pred["originality_ok"] = max_sim < 0.90
            out.append(pred)
        return out

    def batch_classify_tier(self, drafts: list[AuthorDraftPayload]) -> list[dict[str, Any]]:
        """Pass 2 (`Phi-4-mini-instruct`): Fast instructional tier & grade-appropriateness screening."""
        if not drafts:
            return []
        tiers = ", ".join(t.value for t in InstructionalContextTier)
        out: list[dict[str, Any]] = []
        with self._run_with_model("phi-4-mini-instruct", ctx_size=2048) as cli:
            for d in drafts:
                p = d.problem
                parts_s = "\n".join(f"({pt.label}) [{pt.marks}m]: {pt.text}" for pt in p.parts)
                prompt = (
                    f"Level: {d.grade_level} | Format: {p.question_type.value} | Marks: {p.marks}\n"
                    f"Question:\n{p.stem}\n{parts_s}\n\n"
                    f"Classify strictly into one tier from [{tiers}] and check if content matches {d.grade_level}.\n"
                    'Respond ONLY with strict JSON: {"tier": "<tier>", "grade_appropriate": true|false, "note": "<brief>"}'
                )
                res = cli.chat(prompt, system_prompt="Return ONLY strict JSON.", temperature=0.0, max_tokens=160)
                data = _extract_json_payload(res.content) or {}
                raw_t = str(data.get("tier") or d.intended_tier.value).strip().lower()
                pred_t = d.intended_tier
                for t in InstructionalContextTier:
                    if t.value == raw_t:
                        pred_t = t
                        break
                eff_t, downgrade_note = check_anti_inflation_tier(p, pred_t)
                out.append(
                    {
                        "predicted_tier": eff_t.value,
                        "grade_appropriate": bool(data.get("grade_appropriate", True)),
                        "anti_inflation_note": downgrade_note,
                        "note": str(data.get("note") or "")[:180],
                    }
                )
        return out

    def _blind_solve_single(
        self,
        cli: LocalFoundationClient,
        draft: AuthorDraftPayload,
    ) -> IndependentVerificationResult:
        """Strictly answer-isolated solver + SymPy verification (NEVER passes author solution!)."""
        p = draft.problem
        cas = self.cas_precheck.check(p, exam_mode=draft.exam_mode)
        # Exempt Specialist Mathematics from Mathematical Methods study design restriction
        if draft.subject == Subject.SPECIALIST_MATHEMATICS and cas.out_of_syllabus_detected:
            notes_f = [n for n in cas.notes if "Mathematical Methods Study Design" not in n]
            has_blk = cas.improper_pdf_divergent or cas.empty_domain_detected
            cas = CasSolvabilityCheckResult(
                solvable_status="blocking_defect" if has_blk else ("minor_warning" if cas.tech_free_decimal_conflict else "solvable"),
                improper_pdf_divergent=cas.improper_pdf_divergent,
                empty_domain_detected=cas.empty_domain_detected,
                tech_free_decimal_conflict=cas.tech_free_decimal_conflict,
                out_of_syllabus_detected=False,
                notes=notes_f,
            )

        if cas.improper_pdf_divergent or cas.empty_domain_detected:
            return IndependentVerificationResult(
                problem_id=p.problem_id,
                status="cas_defect_rejected",
                cas_check=cas,
                total_expected_parts=len(draft.expected_final_answers),
                discrepancy_notes=list(cas.notes),
            )

        parts_s = "\n".join(f"- Part ({pt.label}) [{pt.marks}m]: {pt.text}" for pt in p.parts)
        opts_s = "\n".join(f"  {o}" for o in p.options)
        expected_keys = list(draft.expected_final_answers.keys()) or ["main"]
        hints = draft.answer_format_hints or {}
        keys_spec = ", ".join(
            f'"{k}": "<{hints.get(k) or "concise exact LaTeX or number"}>"' for k in expected_keys
        )
        mc_note = (
            "For Multiple Choice, output the matching option letter A-E in \"answers\" (e.g. \"B\").\n"
            if p.question_type == QuestionType.MULTIPLE_CHOICE
            else ""
        )
        format_note = ""
        if hints:
            format_note = "Canonical format expectations (neutral form only): " + "; ".join(f"{k}={v}" for k, v in hints.items() if k in expected_keys) + ".\n"
        max_tok = 700 if p.question_type == QuestionType.MULTIPLE_CHOICE else (950 if len(expected_keys) <= 2 else 1300)
        prompt = (
            "Independently solve this Australian mathematics problem from first principles.\n"
            "Do NOT guess: if the problem is contradictory, ambiguous, or unsolvable, set \"abstained\": true.\n"
            f"{mc_note}{format_note}"
            "Put canonical exact LaTeX or numbers ONLY in \"answers\" (comma-separated for multiple roots, e.g. \"2, 4\"; NO prose or '\\text{ and }').\n"
            f"Subject: {draft.subject.value} | Level: {draft.grade_level} | Format: {p.question_type.value}\n"
            f"Stem:\n{p.stem.strip()}\n"
            f"{parts_s}\n{opts_s}\n\n"
            "Output ONLY strict JSON with \"working\" FIRST (brief 1-2 lines per part, arithmetic checks BEFORE final answers): "
            f"{{\"working\": \"<step-by-step calculation and arithmetic substitution check>\", \"abstained\": false, \"answers\": {{{keys_spec}}}}}"
        )
        try:
            res = cli.chat(
                prompt,
                system_prompt="You are an independent VCE mathematics verifier. Return ONLY strict valid JSON (escape LaTeX backslashes as \\\\).",
                enable_thinking=False if cli.spec.supports_thinking else None,
                temperature=0.0,
                max_tokens=max_tok,
            )
        except Exception as exc:
            return IndependentVerificationResult(
                problem_id=p.problem_id,
                status="unverifiable_abstained",
                cas_check=cas,
                total_expected_parts=len(draft.expected_final_answers),
                discrepancy_notes=[f"Blind solver error/timeout: {type(exc).__name__}"],
            )
        data = _parse_lenient_json_dict(res.content)
        if data.get("abstained") or not isinstance(data.get("answers"), dict):
            return IndependentVerificationResult(
                problem_id=p.problem_id,
                status="unverifiable_abstained",
                cas_check=cas,
                blind_solver_working=str(data.get("working") or "")[:300],
                total_expected_parts=len(draft.expected_final_answers),
                discrepancy_notes=["Independent blind solver abstained or returned non-structured output."],
            )

        blind_ans = {str(k): str(v).strip() for k, v in data["answers"].items() if str(v).strip()}
        exp_map = draft.expected_final_answers
        if not exp_map:
            return IndependentVerificationResult(
                problem_id=p.problem_id,
                status="unverifiable_abstained",
                cas_check=cas,
                blind_solver_answers=blind_ans,
                discrepancy_notes=["Author provided no structured expected_final_answers to verify against."],
            )

        matched = 0
        mismatches: list[str] = []
        for k, author_val in exp_map.items():
            pred_val = blind_ans.get(k) or (next(iter(blind_ans.values())) if len(exp_map) == 1 and blind_ans else "")
            if not pred_val:
                mismatches.append(f"Missing blind answer for part '{k}' (author='{author_val}').")
                continue
            if p.question_type == QuestionType.MULTIPLE_CHOICE:
                ok, note = _mc_answer_matches(pred_val, author_val, p.options)
            else:
                part_txt = next((pt.text for pt in p.parts if pt.label == k), "") + " " + p.stem
                allow_c = bool(re.search(r"\b(antiderivative|indefinite\s+integral|primitive)\b", part_txt, re.I))
                ok, note = _answers_mathematically_equivalent(pred_val, author_val, allow_constant_shift=allow_c)
            if ok:
                matched += 1
            else:
                mismatches.append(f"Part '{k}' mismatch: independent='{pred_val}' vs author='{author_val}' ({note}).")

        status: Literal["independently_verified", "math_mismatch_rejected", "cas_defect_rejected", "unverifiable_abstained"]
        if matched == len(exp_map) and matched > 0:
            status = "independently_verified"
        else:
            status = "math_mismatch_rejected"

        return IndependentVerificationResult(
            problem_id=p.problem_id,
            status=status,
            cas_check=cas,
            blind_solver_answers=blind_ans,
            blind_solver_working=str(data.get("working") or "")[:360],
            matched_parts=matched,
            total_expected_parts=len(exp_map),
            discrepancy_notes=mismatches,
        )

    def batch_independent_verify_and_audit(
        self,
        drafts: list[AuthorDraftPayload],
    ) -> tuple[list[IndependentVerificationResult], list[TenDimPedagogicalReport]]:
        """Passes 3 & 4 (`SymPy CAS + Qwen3-8B`): Strict blind math verification + 10-dim teacher audit."""
        if not drafts:
            return [], []
        verifs: list[IndependentVerificationResult] = []
        audits: list[TenDimPedagogicalReport] = []
        with self._run_with_model("qwen3-8b", ctx_size=2048) as cli:
            if cli is not None and hasattr(cli, "timeout_s"):
                cli.timeout_s = max(float(getattr(cli, "timeout_s", 180.0)), 300.0)
            ev = TeacherGradePedagogyEvaluator(client=cli)
            det_ev = TeacherGradePedagogyEvaluator(client=None)
            for d in drafts:
                vr = self._blind_solve_single(cli, d)
                verifs.append(vr)
                try:
                    rep = ev.evaluate(
                        d.problem,
                        grade_level=d.grade_level,
                        intended_tier=d.intended_tier,
                        exam_mode=d.exam_mode,
                    )
                except Exception as exc:
                    rep = det_ev.evaluate(
                        d.problem,
                        grade_level=d.grade_level,
                        intended_tier=d.intended_tier,
                        exam_mode=d.exam_mode,
                    )
                    rep = rep.model_copy(
                        update={
                            "pedagogically_acceptable": False,
                            "verdict": "revision_required",
                            "pedagogical_defects": list(rep.pedagogical_defects) + [f"Pedagogy LLM timeout/fallback: {type(exc).__name__}"],
                        }
                    )
                # Enforce: if independent verification failed or abstained, pedagogy MUST NOT declare publishable!
                if vr.status != "independently_verified" and rep.verdict == "publishable":
                    new_defects = list(rep.pedagogical_defects) + list(vr.discrepancy_notes)
                    new_verdict: Literal["publishable", "revision_required", "rejected_pedagogical_defect", "rejected_math_defect"] = (
                        "rejected_math_defect"
                        if vr.status in ("math_mismatch_rejected", "cas_defect_rejected")
                        else "revision_required"
                    )
                    rep = rep.model_copy(
                        update={
                            "mathematically_valid": vr.status not in ("math_mismatch_rejected", "cas_defect_rejected"),
                            "pedagogically_acceptable": False,
                            "verdict": new_verdict,
                            "pedagogical_defects": new_defects[:6],
                            "revision_suggestions": list(vr.discrepancy_notes[:3]) + rep.revision_suggestions[:2],
                        }
                    )
                audits.append(rep)
        return verifs, audits


def facility_logit_prior_note(fac: float) -> str:
    """Short diagnostic formatting helper."""
    return f"{fac:.1%} (IRT b={facility_to_logit(fac):+.2f})"

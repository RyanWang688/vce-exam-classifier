"""SOPHIA Phase IX: Psychometric Item Difficulty & Educational Cognitive Profiling Engine."""

from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import Field
from scipy.optimize import minimize_scalar
from scipy.special import expit

from mie.data.schemas import QuestionType, StrictModel, SubPart
from mie.math_engine.latex_parser import extract_latex_blocks, parse_math_expression
from mie.prometheus.runtime import LocalFoundationClient
from mie.prometheus.solver import _extract_json_payload
from mie.sapience.world_model import AnonymousStudentProblem
from mie.vcaa.intelligence import ExamMode, check_historical_applicability, estimate_cognitive_workload

_SOPHIA_DIR = Path(__file__).resolve().parent
DEFAULT_CALIBRATION_PATH = _SOPHIA_DIR / "calibration_v1.json"

_PARAM_RE = re.compile(r"\b([a-d]|[hkmpqr])\b")
_CONSTR_RE = re.compile(r"(<=|>=|\\le|\\ge|<|>|\\in\s|\\neq|given\s+that|for\s+[a-z]\s*>)", re.I)
_PROB_RE = re.compile(r"(\\Pr|probability|random\s+variable|binomial|normal|distribution|mean|variance|median|pdf|cdf|confidence\s+interval|proportion)", re.I)
_CALC_RE = re.compile(r"(\\int|\\frac\{d|derivative|differentiate|antiderivative|tangent|normal\s+line|stationary|maximum|minimum|rate\s+of\s+change|area\s+between)", re.I)
_FUNC_RE = re.compile(r"(inverse|composite|f\s*\(|domain|range|asymptote|transformation|Sketch|graph)", re.I)
_TRIG_LOG_EXP_RE = re.compile(r"(\\sin|\\cos|\\tan|\\ln|\\log|e\^|exponential|logarithm|circular)", re.I)
_DECIMAL_RE = re.compile(r"(correct\s+to\s+\d+\s+decimal|\d+\s+d\.?p\.?|nearest\s+(?:tenth|hundredth|percent|integer)|0\.\d{2,})", re.I)
_PROVING_RE = re.compile(r"\b(show\s+that|prove\s+that|explain\s+why|hence|justify|verify)\b", re.I)
_CASE_SPLITS_RE = re.compile(r"(\\begin\{cases\}|if\s+.*\s+and\s+.*else|unique\s+solution|no\s+solution|infinitely\s+many)", re.I)


def facility_to_logit(p: float) -> float:
    """Convert empirical facility `p in (0, 1)` to 1PL IRT difficulty logit `b = ln((1-p)/p)` (harder -> higher b)."""
    pc = min(0.98, max(0.05, float(p)))
    return float(math.log((1.0 - pc) / pc))


def logit_to_facility(b: float) -> float:
    """Inverse of `facility_to_logit`: maps IRT difficulty logit `b` back to cohort `facility` in `[0.05, 0.98]`."""
    p = float(expit(-float(b)))
    return min(0.98, max(0.05, p))


def facility_to_vcaa_tier(p: float) -> int:
    """Map calibrated cohort facility `[0, 1]` to balanced 5-tier difficulty (`1=very easy .. 5=very hard`)."""
    if p >= 0.78:
        return 1
    if p >= 0.64:
        return 2
    if p >= 0.48:
        return 3
    if p >= 0.34:
        return 4
    return 5


def vcaa_tier_to_3class(p: float) -> Literal["easy", "medium", "hard"]:
    """Map empirical or predicted VCAA facility to standard 3-class difficulty (`>=0.65 easy`, `>=0.45 medium`, `<0.45 hard`)."""
    if p >= 0.65:
        return "easy"
    if p >= 0.45:
        return "medium"
    return "hard"


class CognitiveDemandProfile(StrictModel):
    """Eight-dimensional VCE mathematical educational-psychometric profile."""

    procedural_vs_conceptual: float = Field(default=3.0, ge=1.0, le=5.0)
    multi_step_chain_depth: float = Field(default=2.0, ge=1.0, le=5.0)
    misconception_trap_density: float = Field(default=2.5, ge=1.0, le=5.0)
    representation_translation_load: float = Field(default=2.5, ge=1.0, le=5.0)
    algebraic_cas_friction: float = Field(default=2.5, ge=1.0, le=5.0)
    prerequisite_breadth: float = Field(default=2.0, ge=1.0, le=5.0)
    visual_reasoning_demand: float = Field(default=1.0, ge=1.0, le=5.0)
    estimated_cohort_pass_pct: float = Field(default=58.0, ge=5.0, le=98.0)


class TimeCurriculumLoad(StrictModel):
    """Time pressure, mark allocation, CAS vs Tech-Free fit & Study Design compliance."""

    expected_minutes: float
    marks: int
    minutes_per_mark: float
    exam_mode_suitability: Literal["Exam 1 (Tech-Free)", "Exam 2 (CAS)", "Both"] = "Both"
    out_of_syllabus_risk: Literal["none", "low", "high"] = "none"
    curriculum_warnings: list[str] = Field(default_factory=list)
    time_pressure_index: float = Field(default=0.5, ge=0.0, le=2.0)


class DifficultyAssessmentReport(StrictModel):
    """Full SOPHIA psychometric & educational difficulty assessment decoupling distinct constructs."""

    problem_id: str
    predicted_facility: float = Field(..., ge=0.05, le=0.98)
    irt_difficulty_logit: float
    uncertainty_se: float = Field(..., ge=0.0)
    calibrated_difficulty_tier: int = Field(..., ge=1, le=5)
    difficulty_3class: Literal["easy", "medium", "hard"]
    structural_complexity_score: float = Field(..., ge=0.0, le=1.0)
    subjective_teacher_tier: int = Field(..., ge=1, le=5)
    cognitive_demand_profile: CognitiveDemandProfile
    time_and_curriculum_load: TimeCurriculumLoad
    cohort_ability_note: str = (
        "Calibrated against historical VCAA Year 12 cohort facility; high-proficiency "
        "subsets experience ~0.8-1.2 logit higher success than cohort mean."
    )
    explanation: str = ""
    calibration_method: str
    model_used: str = "deterministic-structural-irt"
    latency_ms: float = 0.0


class IRTAnchorItem(StrictModel):
    """Verified Dev-train anchor question with known historical VCAA cohort facility."""

    problem_id: str
    stem: str
    question_type: QuestionType = QuestionType.SHORT_ANSWER
    marks: int = 1
    empirical_facility: float = Field(..., ge=0.05, le=0.98)
    irt_b: float = 0.0


class PairwiseJudgment(StrictModel):
    """Position-counterbalanced comparison against a single calibrated Dev anchor."""

    anchor_id: str
    anchor_facility: float
    verdict_ab: Literal["q_harder", "a_harder", "tie"]
    verdict_ba: Literal["q_harder", "a_harder", "tie"]
    consistent: bool
    win_score_for_q: float


_STRUCT_FEATURE_NAMES: tuple[str, ...] = (
    "is_mc",
    "is_ext",
    "is_short",
    "log_marks",
    "n_parts",
    "n_latex",
    "avg_ast_ops",
    "max_ast_depth",
    "n_params",
    "n_constraints",
    "has_figure",
    "has_calc",
    "has_prob",
    "has_func",
    "has_trig_log_exp",
    "has_decimal_prompt",
    "has_prove_justify",
    "has_cases_regime",
    "stem_len_k",
    "workload_steps",
    "pos_fraction",
)


def _count_ast_depth_and_ops(latex_blocks: list[str]) -> tuple[float, float]:
    """Measure structural depth & operator density of parsed MathIR/SymPy ASTs cleanly."""
    depths: list[int] = []
    ops: list[int] = []
    for blk in latex_blocks[:12]:
        clean = blk.strip().strip("$").replace(r"\(", "").replace(r"\)", "").replace(r"\[", "").replace(r"\]", "")
        if not clean:
            continue
        try:
            pm = parse_math_expression(clean)
        except Exception:
            continue
        if pm.parse_ok and pm.sympy_obj is not None:
            try:
                node_count = len(list(pm.sympy_obj.atoms())) + len(pm.sympy_obj.args)
                ops.append(min(40, node_count))
                # Shallow recursive depth bounded for safety
                def _d(expr: Any, lim: int = 0) -> int:
                    if lim >= 12 or not hasattr(expr, "args") or not expr.args:
                        return 1
                    return 1 + max(_d(a, lim + 1) for a in expr.args)

                depths.append(_d(pm.sympy_obj))
            except Exception:
                continue
    if not ops:
        return float(min(8, len(latex_blocks))), float(min(4, len(latex_blocks)))
    return float(sum(ops) / len(ops)), float(max(depths))


def extract_structural_features(
    problem: AnonymousStudentProblem,
    *,
    position_fraction: float | None = None,
    include_exam_position: bool = False,
) -> tuple[np.ndarray, dict[str, float]]:
    """Extract deterministic content & curriculum features (zero answer/ID leakage)."""
    full_text = (problem.stem or "") + "\n" + "\n".join(p.text for p in problem.parts)
    blocks = extract_latex_blocks(full_text)
    avg_ops, max_depth = _count_ast_depth_and_ops(blocks)
    params = set(_PARAM_RE.findall(full_text)) - {"e", "i"}
    n_constr = len(_CONSTR_RE.findall(full_text))
    sub_parts = [SubPart(label=p.label, text=p.text, marks=p.marks) for p in problem.parts]
    wk = estimate_cognitive_workload(problem.stem or "", sub_parts, max(1, problem.marks))

    qt = problem.question_type
    pos_v = float(position_fraction) if (include_exam_position and position_fraction is not None) else 0.5
    feats: dict[str, float] = {
        "is_mc": 1.0 if qt == QuestionType.MULTIPLE_CHOICE else 0.0,
        "is_ext": 1.0 if qt == QuestionType.EXTENDED_RESPONSE else 0.0,
        "is_short": 1.0 if qt == QuestionType.SHORT_ANSWER else 0.0,
        "log_marks": math.log1p(max(1, problem.marks)),
        "n_parts": float(len(problem.parts)),
        "n_latex": float(min(25, len(blocks))),
        "avg_ast_ops": avg_ops,
        "max_ast_depth": max_depth,
        "n_params": float(min(8, len(params))),
        "n_constraints": float(min(8, n_constr)),
        "has_figure": 1.0 if problem.has_figure else 0.0,
        "has_calc": 1.0 if _CALC_RE.search(full_text) else 0.0,
        "has_prob": 1.0 if _PROB_RE.search(full_text) else 0.0,
        "has_func": 1.0 if _FUNC_RE.search(full_text) else 0.0,
        "has_trig_log_exp": 1.0 if _TRIG_LOG_EXP_RE.search(full_text) else 0.0,
        "has_decimal_prompt": 1.0 if _DECIMAL_RE.search(full_text) else 0.0,
        "has_prove_justify": 1.0 if _PROVING_RE.search(full_text) else 0.0,
        "has_cases_regime": 1.0 if _CASE_SPLITS_RE.search(full_text) else 0.0,
        "stem_len_k": min(3.0, len(full_text) / 500.0),
        "workload_steps": float(min(12, wk.estimated_steps)),
        "pos_fraction": pos_v,
    }
    arr = np.array([feats[k] for k in _STRUCT_FEATURE_NAMES], dtype=np.float64)
    return arr, feats


def structural_complexity_score_from_feats(feats: dict[str, float]) -> float:
    """Compute bounded `[0, 1]` intrinsic mathematical complexity from extracted AST/symbol features."""
    raw = (
        0.18 * min(1.0, feats["max_ast_depth"] / 6.0)
        + 0.16 * min(1.0, feats["n_constraints"] / 4.0)
        + 0.16 * min(1.0, feats["n_params"] / 4.0)
        + 0.14 * min(1.0, feats["workload_steps"] / 8.0)
        + 0.12 * feats["has_prove_justify"]
        + 0.10 * feats["has_cases_regime"]
        + 0.08 * feats["has_figure"]
        + 0.06 * min(1.0, feats["n_parts"] / 5.0)
    )
    return round(min(1.0, max(0.0, raw)), 4)


class CognitiveIRTCalibrator:
    """Pure numpy/scipy Ridge-regularized Logit-IRT model (`b = ln((1-p)/p)`) with LOPO-CV lambda selection."""

    def __init__(self, feature_names: tuple[str, ...] = _STRUCT_FEATURE_NAMES) -> None:
        self.feature_names = list(feature_names)
        self.mean_: np.ndarray = np.zeros(len(feature_names), dtype=np.float64)
        self.scale_: np.ndarray = np.ones(len(feature_names), dtype=np.float64)
        self.weights_: np.ndarray = np.zeros(len(feature_names), dtype=np.float64)
        self.bias_: float = -0.32  # VCAA Dev prior p ~ 0.58 -> b ~ -0.32
        self.l2_alpha_: float = 10.0
        self.residual_std_: float = 0.72
        self.is_fitted: bool = False

    def fit(
        self,
        X: np.ndarray,
        facilities: np.ndarray,
        *,
        groups: list[str] | None = None,
        candidate_alphas: tuple[float, ...] = (1.0, 3.0, 10.0, 30.0, 100.0),
    ) -> CognitiveIRTCalibrator:
        """Fit standardized Ridge regression on logit difficulties using inner Group/LOPO cross-validation."""
        y_b = np.array([facility_to_logit(p) for p in facilities], dtype=np.float64)
        n, d = X.shape
        if n < 3:
            self.bias_ = float(np.mean(y_b)) if n else -0.32
            self.is_fitted = True
            return self

        mean = np.mean(X, axis=0)
        std = np.std(X, axis=0)
        std = np.where(std < 1e-6, 1.0, std)
        Z = (X - mean) / std

        def _solve_ridge(Zm: np.ndarray, ym: np.ndarray, alpha: float) -> tuple[np.ndarray, float]:
            yb_m = float(np.mean(ym))
            yc = ym - yb_m
            A = Zm.T @ Zm + alpha * np.eye(Zm.shape[1], dtype=np.float64)
            w = np.linalg.solve(A, Zm.T @ yc)
            return w, yb_m

        best_alpha = float(candidate_alphas[0])
        if groups is not None and len(set(groups)) >= 3:
            uniq_g = sorted(set(groups))
            g_arr = np.array(groups)
            best_mse = float("inf")
            for a in candidate_alphas:
                sq_errs: list[float] = []
                for g in uniq_g:
                    val_m = g_arr == g
                    tr_m = ~val_m
                    w_cv, b_cv = _solve_ridge(Z[tr_m], y_b[tr_m], a)
                    pred = Z[val_m] @ w_cv + b_cv
                    sq_errs.extend(((pred - y_b[val_m]) ** 2).tolist())
                mse = float(np.mean(sq_errs))
                if mse < best_mse:
                    best_mse = mse
                    best_alpha = float(a)
        else:
            best_alpha = 10.0

        w_f, b_f = _solve_ridge(Z, y_b, best_alpha)
        preds = Z @ w_f + b_f
        self.mean_ = mean
        self.scale_ = std
        self.weights_ = w_f
        self.bias_ = b_f
        self.l2_alpha_ = best_alpha
        self.residual_std_ = float(max(0.25, np.std(y_b - preds)))
        self.is_fitted = True
        return self

    def predict_logit(self, x: np.ndarray) -> tuple[float, float]:
        """Predict `(b_hat, se)` in logit difficulty space."""
        if not self.is_fitted:
            # Sensible untrained heuristic prior from structural complexity when no weights fitted
            b0 = -0.35 + 0.18 * (x[1] - x[0]) + 0.12 * min(3.0, x[7] - 2.0) + 0.10 * x[8]
            return float(b0), 0.75
        z = (x - self.mean_) / self.scale_
        b_hat = float(z @ self.weights_ + self.bias_)
        se = float(self.residual_std_ * math.sqrt(1.0 + min(0.6, 0.02 * float(np.dot(z, z)))))
        return b_hat, se

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature_names": self.feature_names,
            "mean": self.mean_.tolist(),
            "scale": self.scale_.tolist(),
            "weights": self.weights_.tolist(),
            "bias": self.bias_,
            "l2_alpha": self.l2_alpha_,
            "residual_std": self.residual_std_,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> CognitiveIRTCalibrator:
        obj = cls(tuple(payload["feature_names"]))
        obj.mean_ = np.array(payload["mean"], dtype=np.float64)
        obj.scale_ = np.array(payload["scale"], dtype=np.float64)
        obj.weights_ = np.array(payload["weights"], dtype=np.float64)
        obj.bias_ = float(payload["bias"])
        obj.l2_alpha_ = float(payload.get("l2_alpha", 10.0))
        obj.residual_std_ = float(payload.get("residual_std", 0.72))
        obj.is_fitted = True
        return obj


class PairwiseBradleyTerryCalibrator:
    """Position-counterbalanced Bradley-Terry / 1PL Rasch psychometric calibrator using local LLM comparisons."""

    def __init__(self, client: LocalFoundationClient | None, anchors: list[IRTAnchorItem]) -> None:
        self.client = client
        self.anchors = list(anchors)

    @staticmethod
    def _prompt_pair(item_a: str, item_b: str, meta_a: str, meta_b: str) -> str:
        return (
            "You are a senior VCAA VCE Mathematical Methods Chief Examiner calibrating test difficulty against Year 12 state cohort performance.\n"
            "Compare Question A vs Question B strictly on EMPIRICAL STUDENT FACILITY (what percentage of Year 12 students answer correctly under exam conditions).\n"
            "Consider algebraic traps, multi-step parameter coupling, conditional/domain edge cases, visual graph reading, CAS friction, and common student misconceptions.\n\n"
            f"=== QUESTION A ({meta_a}) ===\n{item_a[:900]}\n\n"
            f"=== QUESTION B ({meta_b}) ===\n{item_b[:900]}\n\n"
            "Which question is MORE DIFFICULT (i.e. has a LOWER student facility / pass rate)?\n"
            'Respond ONLY with JSON: {"harder": "A" | "B" | "TIE", "confidence": 0.5..1.0, "reason": "<one concise sentence>"}'
        )

    def _judge_once(self, text_a: str, text_b: str, meta_a: str, meta_b: str) -> Literal["A", "B", "TIE"]:
        assert self.client is not None
        try:
            res = self.client.chat(
                self._prompt_pair(text_a, text_b, meta_a, meta_b),
                system_prompt="You are a psychometric VCAA Chief Examiner. Return ONLY strict valid JSON.",
                enable_thinking=False if self.client.spec.supports_thinking else None,
                temperature=0.0,
                max_tokens=160,
            )
        except Exception:
            return "TIE"
        data = _extract_json_payload(res.content) or {}
        raw = str(data.get("harder") or "").strip().upper()
        if raw in ("A", "B", "TIE"):
            return raw  # type: ignore[return-value]
        low = res.content.lower()
        if '"a"' in low or "question a is harder" in low:
            return "A"
        if '"b"' in low or "question b is harder" in low:
            return "B"
        return "TIE"

    def estimate_difficulty(
        self,
        problem: AnonymousStudentProblem,
        *,
        prior_logit: float = -0.32,
        prior_tau: float = 1.15,
    ) -> tuple[float, float, list[PairwiseJudgment]]:
        """Run position-counterbalanced `(Q, A_k)` and `(A_k, Q)` judgments and optimize regularized 1PL Rasch MLE/MAP."""
        if self.client is None or not self.anchors:
            return prior_logit, prior_tau, []

        q_text = (problem.stem or "") + ("\nParts: " + " | ".join(f"({p.label}) {p.text}" for p in problem.parts) if problem.parts else "")
        q_meta = f"{problem.question_type.value}, {problem.marks} marks"

        judgments: list[PairwiseJudgment] = []
        for anch in self.anchors:
            a_meta = f"{anch.question_type.value}, {anch.marks} marks"
            v1_raw = self._judge_once(q_text, anch.stem, q_meta, a_meta)
            v2_raw = self._judge_once(anch.stem, q_text, a_meta, q_meta)

            v_ab: Literal["q_harder", "a_harder", "tie"] = "q_harder" if v1_raw == "A" else ("a_harder" if v1_raw == "B" else "tie")
            v_ba: Literal["q_harder", "a_harder", "tie"] = "q_harder" if v2_raw == "B" else ("a_harder" if v2_raw == "A" else "tie")

            score_map = {"q_harder": 1.0, "tie": 0.5, "a_harder": 0.0}
            w_q = 0.5 * (score_map[v_ab] + score_map[v_ba])
            judgments.append(
                PairwiseJudgment(
                    anchor_id=anch.problem_id,
                    anchor_facility=anch.empirical_facility,
                    verdict_ab=v_ab,
                    verdict_ba=v_ba,
                    consistent=(v_ab == v_ba),
                    win_score_for_q=w_q,
                )
            )

        def _neg_log_post(b_val: float) -> float:
            nll = ((b_val - prior_logit) ** 2) / (2.0 * prior_tau * prior_tau)
            for anc, j in zip(self.anchors, judgments, strict=True):
                b_a = anc.irt_b or facility_to_logit(anc.empirical_facility)
                p_q_wins = float(expit(b_val - b_a))
                p_q_wins = min(1.0 - 1e-6, max(1e-6, p_q_wins))
                w = j.win_score_for_q
                nll -= w * math.log(p_q_wins) + (1.0 - w) * math.log(1.0 - p_q_wins)
            return nll

        opt = minimize_scalar(_neg_log_post, bounds=(-3.2, 3.2), method="bounded")
        b_hat = float(opt.x)
        fisher_info = 1.0 / (prior_tau * prior_tau)
        for anc in self.anchors:
            b_a = anc.irt_b or facility_to_logit(anc.empirical_facility)
            pq = float(expit(b_hat - b_a))
            fisher_info += pq * (1.0 - pq)
        se_hat = float(1.0 / math.sqrt(max(1e-6, fisher_info)))
        return b_hat, se_hat, judgments


class SophiaDifficultyEngine:
    """SOPHIA Multi-Construct Psychometric Difficulty & Educational Cognitive Engine."""

    def __init__(
        self,
        client: LocalFoundationClient | None = None,
        *,
        calibrator: CognitiveIRTCalibrator | None = None,
        anchors: list[IRTAnchorItem] | None = None,
        calibration_path: Path | None = None,
        include_exam_position: bool = False,
    ) -> None:
        self.client = client
        self.include_exam_position = include_exam_position
        if calibrator is not None:
            self.calibrator = calibrator
        else:
            p_cal = calibration_path or DEFAULT_CALIBRATION_PATH
            if p_cal.exists():
                self.calibrator = CognitiveIRTCalibrator.from_dict(json.loads(p_cal.read_text(encoding="utf-8")))
            else:
                self.calibrator = CognitiveIRTCalibrator()
        self.anchors = list(anchors or [])
        self.pairwise = PairwiseBradleyTerryCalibrator(client, self.anchors) if (client and self.anchors) else None

    def extract_cognitive_profile(
        self,
        problem: AnonymousStudentProblem,
        *,
        image_paths: list[Path] | None = None,
    ) -> tuple[CognitiveDemandProfile, int, str, str]:
        """Use local educational foundation model to decompose 8 educational demand dimensions."""
        if self.client is None:
            x, feats = extract_structural_features(problem, include_exam_position=False)
            b_s, _ = self.calibrator.predict_logit(x)
            est_pct = round(logit_to_facility(b_s) * 100.0, 1)
            prof = CognitiveDemandProfile(
                procedural_vs_conceptual=min(5.0, 2.0 + feats["has_prove_justify"] + 0.5 * feats["has_cases_regime"]),
                multi_step_chain_depth=min(5.0, max(1.0, feats["workload_steps"] / 2.0)),
                misconception_trap_density=min(5.0, 2.0 + 0.6 * feats["n_constraints"] + 0.5 * feats["has_trig_log_exp"]),
                representation_translation_load=min(5.0, 2.0 + 1.5 * feats["has_figure"] + 0.5 * feats["has_func"]),
                algebraic_cas_friction=min(5.0, 1.8 + 0.5 * feats["n_params"] + 0.5 * feats["has_calc"]),
                prerequisite_breadth=min(5.0, 2.0 + feats["has_calc"] + feats["has_prob"] + feats["has_func"]),
                visual_reasoning_demand=4.0 if feats["has_figure"] > 0 else 1.0,
                estimated_cohort_pass_pct=min(98.0, max(5.0, est_pct)),
            )
            return prof, facility_to_vcaa_tier(est_pct / 100.0), "Deterministic structural cognitive demand profile.", "none"

        parts_s = "\n".join(f"- ({p.label}) [{p.marks}m]: {p.text}" for p in problem.parts)
        prompt = (
            "As a VCE Mathematical Methods psychometric specialist, analyse WHY students succeed or fail on this question.\n"
            f"Type: {problem.question_type.value} | Marks: {problem.marks}\n"
            f"Stem: {problem.stem.strip()}\n"
            f"{parts_s}\n\n"
            "Score each educational demand dimension 1.0 to 5.0 and estimate Year 12 state cohort pass percentage (5..95):\n"
            "Output ONLY strict JSON:\n"
            "{\n"
            '  "procedural_vs_conceptual": 1..5,\n'
            '  "multi_step_chain_depth": 1..5,\n'
            '  "misconception_trap_density": 1..5,\n'
            '  "representation_translation_load": 1..5,\n'
            '  "algebraic_cas_friction": 1..5,\n'
            '  "prerequisite_breadth": 1..5,\n'
            '  "visual_reasoning_demand": 1..5,\n'
            '  "estimated_cohort_pass_pct": 5..95,\n'
            '  "subjective_teacher_tier": 1..5,\n'
            '  "exam_mode_suitability": "Exam 1 (Tech-Free)" | "Exam 2 (CAS)" | "Both",\n'
            '  "explanation": "<1-2 concise sentences on cognitive bottleneck & misconceptions>"\n'
            "}"
        )
        res = self.client.chat(
            prompt,
            system_prompt="You are a senior VCAA psychometrician. Output ONLY strict JSON.",
            image_paths=image_paths,
            enable_thinking=False if self.client.spec.supports_thinking else None,
            temperature=0.0,
            max_tokens=384,
        )
        data = _extract_json_payload(res.content) or {}

        def _f(key: str, lo: float, hi: float, default: float) -> float:
            try:
                return min(hi, max(lo, float(data.get(key, default))))
            except Exception:
                return default

        prof = CognitiveDemandProfile(
            procedural_vs_conceptual=_f("procedural_vs_conceptual", 1.0, 5.0, 3.0),
            multi_step_chain_depth=_f("multi_step_chain_depth", 1.0, 5.0, 2.5),
            misconception_trap_density=_f("misconception_trap_density", 1.0, 5.0, 2.5),
            representation_translation_load=_f("representation_translation_load", 1.0, 5.0, 2.5),
            algebraic_cas_friction=_f("algebraic_cas_friction", 1.0, 5.0, 2.5),
            prerequisite_breadth=_f("prerequisite_breadth", 1.0, 5.0, 2.5),
            visual_reasoning_demand=_f("visual_reasoning_demand", 1.0, 5.0, 4.0 if problem.has_figure else 1.0),
            estimated_cohort_pass_pct=_f("estimated_cohort_pass_pct", 5.0, 98.0, 58.0),
        )
        try:
            subj_tier = max(1, min(5, int(data.get("subjective_teacher_tier", 3))))
        except Exception:
            subj_tier = 3
        suit = str(data.get("exam_mode_suitability") or "")
        return prof, subj_tier, str(data.get("explanation") or "")[:320], suit

    def assess_difficulty(
        self,
        problem: AnonymousStudentProblem,
        *,
        position_fraction: float | None = None,
        use_pairwise: bool = False,
        image_paths: list[Path] | None = None,
    ) -> DifficultyAssessmentReport:
        """Assess all psychometric, structural, cognitive & time/curriculum constructs cleanly."""
        t0 = time.perf_counter()
        x, feats = extract_structural_features(
            problem,
            position_fraction=position_fraction,
            include_exam_position=self.include_exam_position,
        )
        b_prior, se_prior = self.calibrator.predict_logit(x)
        struct_score = structural_complexity_score_from_feats(feats)

        prof, subj_tier, explanation, llm_suit = self.extract_cognitive_profile(problem, image_paths=image_paths)
        b_est = b_prior
        se_est = se_prior
        cal_method = "structural_logit_irt" if self.calibrator.is_fitted else "uncalibrated_structural_prior"
        model_used = self.client.spec.model_key if self.client is not None else "deterministic-structural-irt"

        if self.client is not None and self.pairwise is not None and use_pairwise and self.anchors:
            b_bt, se_bt, judgments = self.pairwise.estimate_difficulty(problem, prior_logit=b_prior, prior_tau=max(0.7, se_prior))
            b_llm = facility_to_logit(prof.estimated_cohort_pass_pct / 100.0)
            # Empirically validated Cognitive-IRT + small Bradley-Terry regularization
            b_est = 0.25 * b_bt + 0.40 * b_prior + 0.35 * b_llm
            se_est = se_bt
            cons_rate = sum(1 for j in judgments if j.consistent) / max(1, len(judgments))
            cal_method = f"sophia_hybrid_irt_bt(anchors={len(judgments)},cons={cons_rate:.2f})"
        elif self.client is not None:
            b_llm = facility_to_logit(prof.estimated_cohort_pass_pct / 100.0)
            b_est = 0.55 * b_prior + 0.45 * b_llm
            cal_method = "sophia_cognitive_irt_fusion"

        pred_fac = round(logit_to_facility(b_est), 4)
        sub_parts = [SubPart(label=p.label, text=p.text, marks=p.marks) for p in problem.parts]
        wk = estimate_cognitive_workload(problem.stem or "", sub_parts, max(1, problem.marks), ExamMode.EXAM_1_TECH_FREE)
        hist_warn = check_historical_applicability(problem.subject, problem.stem + " " + " ".join(p.text for p in problem.parts))
        suit_final: Literal["Exam 1 (Tech-Free)", "Exam 2 (CAS)", "Both"] = (
            llm_suit if llm_suit in ("Exam 1 (Tech-Free)", "Exam 2 (CAS)", "Both") else (
                "Exam 2 (CAS)" if (problem.options or feats["has_decimal_prompt"] > 0 or problem.marks >= 9) else "Exam 1 (Tech-Free)"
            )
        )
        m_safe = max(1, problem.marks)
        time_load = TimeCurriculumLoad(
            expected_minutes=wk.expected_minutes,
            marks=m_safe,
            minutes_per_mark=round(wk.expected_minutes / m_safe, 2),
            exam_mode_suitability=suit_final,
            out_of_syllabus_risk="high" if hist_warn else "none",
            curriculum_warnings=hist_warn + wk.notes,
            time_pressure_index=round(min(2.0, (wk.estimated_steps * 0.45) / m_safe), 3),
        )
        if not explanation:
            explanation = (
                f"Estimated cohort facility {pred_fac:.2f} (IRT b={b_est:+.2f}); "
                f"structural complexity={struct_score:.2f}, steps={wk.estimated_steps}."
            )
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return DifficultyAssessmentReport(
            problem_id=problem.problem_id,
            predicted_facility=pred_fac,
            irt_difficulty_logit=round(b_est, 4),
            uncertainty_se=round(se_est, 4),
            calibrated_difficulty_tier=facility_to_vcaa_tier(pred_fac),
            difficulty_3class=vcaa_tier_to_3class(pred_fac),
            structural_complexity_score=struct_score,
            subjective_teacher_tier=subj_tier,
            cognitive_demand_profile=prof,
            time_and_curriculum_load=time_load,
            explanation=explanation,
            calibration_method=cal_method,
            model_used=model_used,
            latency_ms=dt_ms,
        )

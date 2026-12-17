"""Phase X PEDAGOGY FRONTIER: Strictly Position-Free Intrinsic Mathematical Difficulty Engine."""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import Field
from scipy.stats import pearsonr, spearmanr

from mie.data.schemas import StrictModel, Subject, SubPart
from mie.prometheus.runtime import LocalFoundationClient
from mie.prometheus.solver import _extract_json_payload
from mie.sapience.world_model import AnonymousStudentProblem
from mie.sophia.psychometrics import (
    _STRUCT_FEATURE_NAMES,
    extract_structural_features,
    facility_to_logit,
    facility_to_vcaa_tier,
    logit_to_facility,
    vcaa_tier_to_3class,
)
from mie.vcaa.intelligence import estimate_cognitive_workload

_FRONTIER_DIR = Path(__file__).resolve().parent
DEFAULT_EMBEDDING_IRT_PATH = _FRONTIER_DIR / "embedding_irt_v1.json"

_BASE_NO_POS_NAMES: tuple[str, ...] = tuple(n for n in _STRUCT_FEATURE_NAMES if n != "pos_fraction")
_EXTRA_CONTENT_NAMES: tuple[str, ...] = (
    "n_trig_ops",
    "n_log_exp_ops",
    "n_integral_deriv_ops",
    "n_matrix_vec_ops",
    "n_complex_ops",
    "n_ineq_ops",
    "has_parameter_solve",
    "has_inverse_composite",
    "has_cond_prob_or_ci",
    "has_binomial_normal",
    "has_tangents_normals",
    "has_area_volume",
    "marks_per_part",
    "subj_is_gm",
    "subj_is_mm",
    "subj_is_sm",
)
INTRINSIC_FEATURE_NAMES: tuple[str, ...] = _BASE_NO_POS_NAMES + _EXTRA_CONTENT_NAMES


def extract_intrinsic_content_features(problem: AnonymousStudentProblem) -> tuple[np.ndarray, dict[str, float]]:
    """Extract purely mathematical content & cognitive features — strictly ZERO exam position index."""
    base_arr, base_dict = extract_structural_features(problem, position_fraction=None, include_exam_position=False)
    _ = base_arr
    full = (problem.stem or "") + "\n" + "\n".join(p.text for p in problem.parts)
    low = full.lower()
    n_parts = max(1, len(problem.parts))
    subj = problem.subject

    extra: dict[str, float] = {
        "n_trig_ops": float(min(8, len(re.findall(r"(\\sin|\\cos|\\tan|\\arcsin|\\arccos|\\arctan|sec\^2|cot)", full)))),
        "n_log_exp_ops": float(min(8, len(re.findall(r"(\\ln|\\log|e\^|\\exp)", full)))),
        "n_integral_deriv_ops": float(min(8, len(re.findall(r"(\\int|\\frac\{d|d/dx|dy/dx|f'|derivative|antiderivative|differential)", full, re.I)))),
        "n_matrix_vec_ops": float(min(8, len(re.findall(r"(matrix|matrices|determinant|inverse\s+of\s+a\s+matrix|vector|\\mathbf\{|\\vec\{|dot\s+product|resolute|transition)", low)))),
        "n_complex_ops": float(min(8, len(re.findall(r"(argand|modulus|\\arg\(|de\s+moivre|conjugate|cis\s*\(|imaginary|\bRe\(|\bIm\()", low)))),
        "n_ineq_ops": float(min(8, len(re.findall(r"(<=|>=|\\le|\\ge|<|>|inequalit)", low)))),
        "has_parameter_solve": 1.0 if re.search(r"\bfor\s+which\b|\bvalues?\s+of\s+[a-z]\b|\bno\s+solution|\bunique\s+solution|\binfinitely\s+many", low) else 0.0,
        "has_inverse_composite": 1.0 if re.search(r"(f\^\{-1\}|inverse\s+function|composite|f\s*\(\s*g\s*\(|\\circ)", low) else 0.0,
        "has_cond_prob_or_ci": 1.0 if re.search(r"(given\s+that|conditional|\\pr\([^)]*\||confidence\s+interval|margin\s+of\s+error|p-value|null\s+hypothesis)", low) else 0.0,
        "has_binomial_normal": 1.0 if re.search(r"(binomial|normal\s+distribution|standard\s+deviation|z-score|mean\s+and\s+variance)", low) else 0.0,
        "has_tangents_normals": 1.0 if re.search(r"(\btangent\b|\bnormal\s+to\b|\bstationary\s+point|\binflection\b)", low) else 0.0,
        "has_area_volume": 1.0 if re.search(r"(area\s+between|enclosed\s+by|volume\s+of\s+revolution|surface\s+area|arc\s+length)", low) else 0.0,
        "marks_per_part": round(max(1, problem.marks) / float(n_parts), 4),
        "subj_is_gm": 1.0 if subj == Subject.GENERAL_MATHEMATICS else 0.0,
        "subj_is_mm": 1.0 if subj == Subject.MATHEMATICAL_METHODS else 0.0,
        "subj_is_sm": 1.0 if subj == Subject.SPECIALIST_MATHEMATICS else 0.0,
    }
    merged = {k: base_dict[k] for k in _BASE_NO_POS_NAMES}
    merged.update(extra)
    arr = np.array([merged[k] for k in INTRINSIC_FEATURE_NAMES], dtype=np.float64)
    return arr, merged


def _solve_ridge(Z: np.ndarray, y: np.ndarray, alpha: float) -> tuple[np.ndarray, float]:
    n, d = Z.shape
    y_mean = float(np.mean(y))
    yc = y - y_mean
    reg = alpha * np.eye(d, dtype=np.float64)
    w = np.linalg.solve(Z.T @ Z + reg, Z.T @ yc)
    return w, y_mean


class EmbeddingIRTRegressor:
    """Position-free 1PL Logit-IRT predictor from SVD-compressed dense embeddings + math content features."""

    def __init__(self, *, max_emb_components: int = 16) -> None:
        self.max_emb_components = max_emb_components
        self.content_names: list[str] = list(INTRINSIC_FEATURE_NAMES)
        self.emb_dim: int = 0
        self.emb_mean_: np.ndarray = np.zeros(0, dtype=np.float64)
        self.emb_proj_: np.ndarray = np.zeros((0, 0), dtype=np.float64)  # (emb_dim, k)
        self.z_mean_: np.ndarray = np.zeros(len(INTRINSIC_FEATURE_NAMES), dtype=np.float64)
        self.z_scale_: np.ndarray = np.ones(len(INTRINSIC_FEATURE_NAMES), dtype=np.float64)
        self.weights_: np.ndarray = np.zeros(len(INTRINSIC_FEATURE_NAMES), dtype=np.float64)
        self.bias_: float = -0.35
        self.l2_alpha_: float = 30.0
        self.residual_std_: float = 0.72
        self.training_provenance: dict[str, Any] = {}
        self.is_fitted: bool = False

    def _build_raw_design(self, X_content: np.ndarray, E_emb: np.ndarray | None) -> np.ndarray:
        if E_emb is None or self.emb_dim == 0 or self.emb_proj_.shape[1] == 0:
            return X_content
        E_c = E_emb - self.emb_mean_
        E_pca = E_c @ self.emb_proj_
        return np.hstack([X_content, E_pca])

    def fit(
        self,
        X_content: np.ndarray,
        facilities: np.ndarray,
        *,
        E_emb: np.ndarray | None = None,
        groups: list[str] | None = None,
        candidate_alphas: tuple[float, ...] = (3.0, 10.0, 30.0, 80.0, 200.0),
        provenance: dict[str, Any] | None = None,
    ) -> EmbeddingIRTRegressor:
        """Fit SVD projection + standardized Ridge IRT model via inner LOPO-CV without any position features."""
        y_b = np.array([facility_to_logit(p) for p in facilities], dtype=np.float64)
        n = X_content.shape[0]
        self.training_provenance = dict(provenance or {})

        if E_emb is not None and E_emb.ndim == 2 and E_emb.shape[0] == n and E_emb.shape[1] > 0:
            self.emb_dim = int(E_emb.shape[1])
            self.emb_mean_ = np.mean(E_emb, axis=0)
            E_c = E_emb - self.emb_mean_
            k = max(1, min(self.max_emb_components, n - 2, E_emb.shape[1]))
            _, _, vt = np.linalg.svd(E_c, full_matrices=False)
            self.emb_proj_ = vt[:k, :].T.copy()
        else:
            self.emb_dim = 0
            self.emb_mean_ = np.zeros(0, dtype=np.float64)
            self.emb_proj_ = np.zeros((0, 0), dtype=np.float64)

        Z_raw = self._build_raw_design(X_content, E_emb)
        if n < 4:
            self.z_mean_ = np.mean(Z_raw, axis=0)
            self.z_scale_ = np.ones(Z_raw.shape[1], dtype=np.float64)
            self.weights_ = np.zeros(Z_raw.shape[1], dtype=np.float64)
            self.bias_ = float(np.mean(y_b)) if n > 0 else -0.35
            self.is_fitted = True
            return self

        mean = np.mean(Z_raw, axis=0)
        std = np.std(Z_raw, axis=0)
        std[std < 1e-6] = 1.0
        Z = (Z_raw - mean) / std

        unique_groups = sorted(set(groups or [f"r{i}" for i in range(n)]))
        best_alpha = 30.0
        if len(unique_groups) >= 3 and groups is not None:
            best_mse = float("inf")
            grp_arr = np.array(groups)
            for a in candidate_alphas:
                sq: list[float] = []
                for g in unique_groups:
                    mask = grp_arr == g
                    if np.all(mask) or np.sum(~mask) < 3:
                        continue
                    w, b = _solve_ridge(Z[~mask], y_b[~mask], a)
                    preds = Z[mask] @ w + b
                    sq.extend(((preds - y_b[mask]) ** 2).tolist())
                if sq:
                    mse = float(np.mean(sq))
                    if mse < best_mse:
                        best_mse = mse
                        best_alpha = float(a)

        w_f, b_f = _solve_ridge(Z, y_b, best_alpha)
        preds = Z @ w_f + b_f
        self.z_mean_ = mean
        self.z_scale_ = std
        self.weights_ = w_f
        self.bias_ = b_f
        self.l2_alpha_ = best_alpha
        self.residual_std_ = float(max(0.25, np.std(y_b - preds)))
        self.is_fitted = True
        return self

    def predict_logit(self, x_content: np.ndarray, emb_vec: np.ndarray | None = None) -> tuple[float, float]:
        """Predict strictly position-invariant `(irt_logit, se)` from content + optional embedding."""
        if not self.is_fitted:
            b0 = -0.35 + 0.14 * (x_content[1] - x_content[0]) + 0.10 * min(3.0, x_content[7] - 2.0) + 0.08 * x_content[8]
            return float(b0), 0.78

        if self.emb_dim > 0 and self.emb_proj_.shape[1] > 0:
            if emb_vec is not None and len(emb_vec) == self.emb_dim:
                e_pca = (emb_vec - self.emb_mean_) @ self.emb_proj_
            else:
                e_pca = np.zeros(self.emb_proj_.shape[1], dtype=np.float64)
            z_raw = np.concatenate([x_content, e_pca])
        else:
            z_raw = x_content

        z = (z_raw - self.z_mean_) / self.z_scale_
        b_hat = float(z @ self.weights_ + self.bias_)
        se = float(self.residual_std_ * math.sqrt(1.0 + min(0.6, 0.015 * float(np.dot(z, z)))))
        return b_hat, se

    def to_dict(self) -> dict[str, Any]:
        return {
            "content_names": self.content_names,
            "emb_dim": self.emb_dim,
            "emb_mean": self.emb_mean_.tolist(),
            "emb_proj": self.emb_proj_.tolist(),
            "z_mean": self.z_mean_.tolist(),
            "z_scale": self.z_scale_.tolist(),
            "weights": self.weights_.tolist(),
            "bias": self.bias_,
            "l2_alpha": self.l2_alpha_,
            "residual_std": self.residual_std_,
            "training_provenance": self.training_provenance,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> EmbeddingIRTRegressor:
        obj = cls()
        obj.content_names = list(payload["content_names"])
        obj.emb_dim = int(payload.get("emb_dim", 0))
        obj.emb_mean_ = np.array(payload.get("emb_mean", []), dtype=np.float64)
        obj.emb_proj_ = np.array(payload.get("emb_proj", []), dtype=np.float64) if obj.emb_dim > 0 else np.zeros((0, 0), dtype=np.float64)
        obj.z_mean_ = np.array(payload["z_mean"], dtype=np.float64)
        obj.z_scale_ = np.array(payload["z_scale"], dtype=np.float64)
        obj.weights_ = np.array(payload["weights"], dtype=np.float64)
        obj.bias_ = float(payload["bias"])
        obj.l2_alpha_ = float(payload.get("l2_alpha", 30.0))
        obj.residual_std_ = float(payload.get("residual_std", 0.72))
        obj.training_provenance = dict(payload.get("training_provenance") or {})
        obj.is_fitted = True
        return obj


class IntrinsicCognitiveDecomposition(StrictModel):
    """Independent educational cognitive decomposition separating thinking vs computational burdens."""

    cognitive_reasoning_depth: float = Field(default=2.5, ge=1.0, le=5.0)
    computational_burden: float = Field(default=2.5, ge=1.0, le=5.0)
    conceptual_thinking_burden: float = Field(default=2.5, ge=1.0, le=5.0)
    multi_step_synthesis_load: float = Field(default=2.5, ge=1.0, le=5.0)
    cross_topic_integration: float = Field(default=2.0, ge=1.0, le=5.0)
    prerequisite_dependencies: list[str] = Field(default_factory=list)
    prerequisite_dependency_count: int = Field(default=1, ge=0)
    expected_minutes: float = Field(default=3.0, ge=0.5)
    common_failure_points: list[str] = Field(default_factory=list)
    estimated_cohort_facility_pct: float = Field(default=58.0, ge=5.0, le=98.0)


class IntrinsicDifficultyReport(StrictModel):
    """Position-invariant intrinsic math difficulty assessment built for VCE & K-12 education."""

    problem_id: str
    subject: str
    predicted_facility: float = Field(..., ge=0.05, le=0.98)
    irt_difficulty_logit: float
    uncertainty_se: float = Field(..., ge=0.0)
    calibrated_difficulty_tier: int = Field(..., ge=1, le=5)
    difficulty_3class: Literal["easy", "medium", "hard"]
    embedding_irt_facility: float | None = None
    llm_intrinsic_facility: float | None = None
    computational_vs_thinking_ratio: float
    cognitive_decomposition: IntrinsicCognitiveDecomposition
    calibration_method: str
    model_used: str = "deterministic-embedding-irt"
    position_invariant: bool = True
    latency_ms: float = 0.0


class IntrinsicDifficultyEngine:
    """Fuses `Qwen3-Embedding-0.6B` Logit-IRT with intrinsic cognitive & thinking-burden decomposition."""

    def __init__(
        self,
        *,
        chat_client: LocalFoundationClient | None = None,
        emb_client: LocalFoundationClient | None = None,
        regressor: EmbeddingIRTRegressor | None = None,
        calibration_path: Path | None = None,
    ) -> None:
        self.chat_client = chat_client
        self.emb_client = emb_client
        if regressor is not None:
            self.regressor = regressor
        else:
            p = calibration_path or DEFAULT_EMBEDDING_IRT_PATH
            if p.exists():
                self.regressor = EmbeddingIRTRegressor.from_dict(json.loads(p.read_text(encoding="utf-8")))
            else:
                self.regressor = EmbeddingIRTRegressor()

    @staticmethod
    def problem_to_embed_text(problem: AnonymousStudentProblem) -> str:
        """Canonical question text for semantic/difficulty embedding (zero exam-order metadata)."""
        parts_txt = "\n".join(f"({p.label}) [{p.marks}m] {p.text}" for p in problem.parts)
        return f"Subject: {problem.subject.value} | Type: {problem.question_type.value} | Marks: {problem.marks}\n{problem.stem.strip()}\n{parts_txt}".strip()

    def extract_intrinsic_decomposition(
        self,
        problem: AnonymousStudentProblem,
        *,
        image_paths: list[Path] | None = None,
    ) -> IntrinsicCognitiveDecomposition:
        """Decompose thinking burden, computational burden, prerequisites, and common student traps."""
        sub_parts = [SubPart(label=p.label, text=p.text, marks=p.marks) for p in problem.parts]
        wk = estimate_cognitive_workload(problem.stem or "", sub_parts, max(1, problem.marks))
        x_c, feats = extract_intrinsic_content_features(problem)

        if self.chat_client is None:
            b_est, _ = self.regressor.predict_logit(x_c, None)
            est_pct = round(logit_to_facility(b_est) * 100.0, 1)
            prereqs: list[str] = []
            traps: list[str] = []
            if feats["has_calc"] > 0:
                prereqs.append("Differentiation / Integration rules")
            if feats["n_trig_ops"] > 0 or feats["n_log_exp_ops"] > 0:
                prereqs.append("Logarithmic, exponential & circular function properties")
            if feats["has_prob"] > 0:
                prereqs.append("Random variables & probability distributions")
            if feats["n_matrix_vec_ops"] > 0:
                prereqs.append("Vector / matrix algebra")
            if feats["n_complex_ops"] > 0:
                prereqs.append("Complex plane arithmetic & Argand geometry")
            if feats["n_constraints"] > 0 or feats["has_parameter_solve"] > 0:
                traps.append("Domain restrictions & parameter boundary edge cases")
            if feats["has_prove_justify"] > 0:
                traps.append("Incomplete deductive justification / missing domain verification")
            if not prereqs:
                prereqs.append("Algebraic manipulation & function evaluation")
            if not traps:
                traps.append("Sign / arithmetic slip under time pressure")

            comp_b = min(5.0, max(1.0, 1.8 + 0.25 * feats["avg_ast_ops"] / 4.0 + 0.35 * feats["n_integral_deriv_ops"]))
            think_b = min(5.0, max(1.0, 1.6 + 0.9 * feats["has_prove_justify"] + 0.7 * feats["has_parameter_solve"] + 0.35 * feats["n_constraints"]))
            return IntrinsicCognitiveDecomposition(
                cognitive_reasoning_depth=round(min(5.0, max(1.0, 1.5 + 0.35 * wk.estimated_steps)), 2),
                computational_burden=round(comp_b, 2),
                conceptual_thinking_burden=round(think_b, 2),
                multi_step_synthesis_load=round(min(5.0, max(1.0, 1.5 + 0.45 * feats["n_parts"] + 0.6 * feats["has_inverse_composite"])), 2),
                cross_topic_integration=round(min(5.0, max(1.0, 1.2 + feats["has_calc"] + feats["has_prob"] + feats["has_func"] + feats["n_trig_ops"] * 0.2)), 2),
                prerequisite_dependencies=prereqs,
                prerequisite_dependency_count=len(prereqs),
                expected_minutes=wk.expected_minutes,
                common_failure_points=traps,
                estimated_cohort_facility_pct=min(98.0, max(5.0, est_pct)),
            )

        parts_s = "\n".join(f"- ({p.label}) [{p.marks}m]: {p.text}" for p in problem.parts)
        prompt = (
            "You are a senior Australian mathematics examiner estimating the INTRINSIC difficulty of a problem from its mathematical structure ALONE.\n"
            f"Subject: {problem.subject.value} | Type: {problem.question_type.value} | Marks: {problem.marks}\n"
            f"Question:\n{problem.stem.strip()}\n"
            f"{parts_s}\n\n"
            "Separate rote COMPUTATIONAL burden from conceptual THINKING burden, list prerequisite skills and common student failure points, "
            "and estimate the empirical percentage of Year 12 students who earn full or near-full marks (10..95).\n"
            "Output ONLY strict JSON:\n"
            "{\n"
            '  "cognitive_reasoning_depth": 1..5,\n'
            '  "computational_burden": 1..5,\n'
            '  "conceptual_thinking_burden": 1..5,\n'
            '  "multi_step_synthesis_load": 1..5,\n'
            '  "cross_topic_integration": 1..5,\n'
            '  "prerequisite_dependencies": ["skill1", "skill2"],\n'
            '  "expected_minutes": 1.0..25.0,\n'
            '  "common_failure_points": ["trap1", "trap2"],\n'
            '  "estimated_cohort_facility_pct": 10..95\n'
            "}"
        )
        res = self.chat_client.chat(
            prompt,
            system_prompt="You are an expert VCE/K-12 mathematics psychometrician. Return ONLY strict valid JSON.",
            image_paths=image_paths,
            enable_thinking=False if self.chat_client.spec.supports_thinking else None,
            temperature=0.0,
            max_tokens=420,
        )
        data = _extract_json_payload(res.content) or {}

        def _f(key: str, lo: float, hi: float, default: float) -> float:
            try:
                return round(min(hi, max(lo, float(data.get(key, default)))), 2)
            except Exception:
                return default

        prereqs_l = [str(x).strip() for x in (data.get("prerequisite_dependencies") or []) if str(x).strip()][:6]
        traps_l = [str(x).strip() for x in (data.get("common_failure_points") or []) if str(x).strip()][:5]
        return IntrinsicCognitiveDecomposition(
            cognitive_reasoning_depth=_f("cognitive_reasoning_depth", 1.0, 5.0, 3.0),
            computational_burden=_f("computational_burden", 1.0, 5.0, 2.5),
            conceptual_thinking_burden=_f("conceptual_thinking_burden", 1.0, 5.0, 2.8),
            multi_step_synthesis_load=_f("multi_step_synthesis_load", 1.0, 5.0, 2.6),
            cross_topic_integration=_f("cross_topic_integration", 1.0, 5.0, 2.2),
            prerequisite_dependencies=prereqs_l or ["Core curriculum technique"],
            prerequisite_dependency_count=len(prereqs_l) or 1,
            expected_minutes=_f("expected_minutes", 0.5, 45.0, wk.expected_minutes),
            common_failure_points=traps_l or ["Misapplication of formula or domain constraint"],
            estimated_cohort_facility_pct=_f("estimated_cohort_facility_pct", 5.0, 98.0, 58.0),
        )

    def assess(
        self,
        problem: AnonymousStudentProblem,
        *,
        precomputed_embedding: np.ndarray | None = None,
        precomputed_decomposition: IntrinsicCognitiveDecomposition | None = None,
        image_paths: list[Path] | None = None,
        emb_weight: float = 0.65,
    ) -> IntrinsicDifficultyReport:
        """Estimate strictly position-invariant intrinsic difficulty."""
        t0 = time.perf_counter()
        x_c, _ = extract_intrinsic_content_features(problem)
        emb_vec = precomputed_embedding
        if emb_vec is None and self.emb_client is not None:
            vecs = self.emb_client.embed([self.problem_to_embed_text(problem)])
            if vecs and vecs[0]:
                emb_vec = np.array(vecs[0], dtype=np.float64)

        b_emb, se_emb = self.regressor.predict_logit(x_c, emb_vec)
        emb_fac = round(logit_to_facility(b_emb), 4)

        decomp = precomputed_decomposition or self.extract_intrinsic_decomposition(problem, image_paths=image_paths)
        llm_fac = round(decomp.estimated_cohort_facility_pct / 100.0, 4) if (precomputed_decomposition or self.chat_client) else None

        if llm_fac is not None:
            b_llm = facility_to_logit(llm_fac)
            w_e = max(0.0, min(1.0, emb_weight)) if self.regressor.is_fitted else 0.0
            b_est = w_e * b_emb + (1.0 - w_e) * b_llm
            cal_method = "frontier_embedding_llm_intrinsic_fusion"
        else:
            b_est = b_emb
            cal_method = "frontier_embedding_irt_only" if (emb_vec is not None and self.regressor.emb_dim > 0) else "frontier_content_irt_only"

        pred_fac = round(logit_to_facility(b_est), 4)
        ratio = round(decomp.conceptual_thinking_burden / max(0.5, decomp.computational_burden), 3)
        model_used = self.chat_client.spec.model_key if self.chat_client is not None else (
            self.emb_client.spec.model_key if self.emb_client is not None else "deterministic-intrinsic-irt"
        )
        return IntrinsicDifficultyReport(
            problem_id=problem.problem_id,
            subject=problem.subject.value,
            predicted_facility=pred_fac,
            irt_difficulty_logit=round(b_est, 4),
            uncertainty_se=round(se_emb, 4),
            calibrated_difficulty_tier=facility_to_vcaa_tier(pred_fac),
            difficulty_3class=vcaa_tier_to_3class(pred_fac),
            embedding_irt_facility=emb_fac,
            llm_intrinsic_facility=llm_fac,
            computational_vs_thinking_ratio=ratio,
            cognitive_decomposition=decomp,
            calibration_method=cal_method,
            model_used=model_used,
            position_invariant=True,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )


def run_position_randomization_audit(
    items: list[dict[str, Any]],
    predict_fn: Callable[[list[dict[str, Any]]], list[float]],
    *,
    n_seeds: int = 10,
) -> dict[str, Any]:
    """Compare original-order correlations vs 10 random shuffles of exam position_fraction."""
    y_true = [float(it["true_facility"]) for it in items]
    p_orig = predict_fn(items)
    r_orig = float(pearsonr(y_true, p_orig).statistic) if len(set(round(v, 6) for v in p_orig)) > 1 else 0.0
    rho_orig = float(spearmanr(y_true, p_orig).statistic) if len(set(round(v, 6) for v in p_orig)) > 1 else 0.0

    r_shuf: list[float] = []
    rho_shuf: list[float] = []
    max_pred_shift = 0.0
    for seed in range(n_seeds):
        rng = np.random.default_rng(100 + seed)
        perm_pos = rng.permutation([float(it.get("position_fraction", 0.5)) for it in items])
        shuffled_items = [{**it, "position_fraction": float(pf)} for it, pf in zip(items, perm_pos, strict=True)]
        p_s = predict_fn(shuffled_items)
        max_pred_shift = max(max_pred_shift, max(abs(a - b) for a, b in zip(p_orig, p_s, strict=True)))
        r_s = float(pearsonr(y_true, p_s).statistic) if len(set(round(v, 6) for v in p_s)) > 1 else 0.0
        rho_s = float(spearmanr(y_true, p_s).statistic) if len(set(round(v, 6) for v in p_s)) > 1 else 0.0
        r_shuf.append(r_s if math.isfinite(r_s) else 0.0)
        rho_shuf.append(rho_s if math.isfinite(rho_s) else 0.0)

    return {
        "n_items": len(items),
        "n_seeds": n_seeds,
        "original_pearson_r": round(r_orig, 4),
        "original_spearman_rho": round(rho_orig, 4),
        "shuffled_pearson_r_mean": round(float(np.mean(r_shuf)), 4),
        "shuffled_spearman_rho_mean": round(float(np.mean(rho_shuf)), 4),
        "delta_r_mean": round(float(np.mean(r_shuf)) - r_orig, 4),
        "delta_rho_mean": round(float(np.mean(rho_shuf)) - rho_orig, 4),
        "max_prediction_shift": round(max_pred_shift, 8),
        "strictly_position_invariant": max_pred_shift < 1e-6,
    }

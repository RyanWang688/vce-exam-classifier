"""Phase IX SOPHIA — Psychometric Difficulty, Item/Exam Vetting, Rubric Grader Audit & Solver Benchmark."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import pearsonr, spearmanr

ENGINE_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = ENGINE_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(ENGINE_ROOT / "benchmarks") not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT / "benchmarks"))

from bench_phase6_sapience import _bank_q_to_solver_input  # noqa: E402
from bench_phase8_prometheus import (  # noqa: E402
    ATHENA_EDITABLE_DIR,
    P6_FROZEN_PATH,
    P7_FROZEN_PATH,
    PROMETHEUS_FROZEN_PATH,
    _load_athena_33q_requests,
)

from mie.data.schemas import QuestionType, Subject  # noqa: E402
from mie.prometheus import BUILTIN_MODEL_SPECS, LocalLlamaServerManager, query_gpu_memory_mib  # noqa: E402
from mie.reasoning.ir import SolverInputPart  # noqa: E402
from mie.sapience.world_model import AnonymousStudentProblem  # noqa: E402
from mie.service.blind_coordinator import IsolatedBlindSolveCoordinator  # noqa: E402
from mie.service.blind_grader import ExternalBlindGradingCoordinator, parse_typst_marking_keys  # noqa: E402
from mie.sophia import (  # noqa: E402
    DEFAULT_CALIBRATION_PATH,
    CognitiveIRTCalibrator,
    IRTAnchorItem,
    ItemPedagogicalVetter,
    RubricEvidenceGrader,
    SophiaDifficultyEngine,
    WholeExamEducationalEvaluator,
    audit_legacy_vs_rubric_grader,
    extract_structural_features,
    facility_to_logit,
    facility_to_vcaa_tier,
    logit_to_facility,
    vcaa_tier_to_3class,
)
from mie.vcaa.intelligence import ExamMode  # noqa: E402

APEX3_DEV_DIR = Path(r"D:\workshop\vce-bank\apex3-dev")
SOPHIA_CKPT_DIR = ENGINE_ROOT / "tmp-bench" / "sophia_checkpoints"
EXP1_PATH = SOPHIA_CKPT_DIR / "exp1_psychometrics.json"
EXP2_PATH = SOPHIA_CKPT_DIR / "exp2_vet_blueprint.json"
EXP3_PATH = SOPHIA_CKPT_DIR / "exp3_rubric_and_solver.json"
P9_FROZEN_PATH = SOPHIA_CKPT_DIR / "athena_blind_frozen_phase9_sophia.json"
EVAL_SUMMARY_PATH = SOPHIA_CKPT_DIR / "phase9_sophia_eval.json"

MM_2023_2024_PIDS = {
    "dbc50403c7c7ea6ea73c38a30c2b6ee6f25c3dbed9e0b03b8de50cc524736b9791",  # 2023 MM Exam 1 (9Q)
    "1449adba0a5449ed7004bf97bd6bb282150f2ccebce95a2c84a080301a8612d8",  # 2024 MM Exam 2 (25Q)
}
MM_2025_PIDS = {
    "ff9f37e27e5784e346839040236f210565d6bd7e871f2ec5c51fa5892a1731ad",  # 2025 MM Exam 1 (9Q)
    "c444350da379d196fc3b8a1bb07b0da7661c7368d74eadbbb3bccdef52291baa",  # 2025 MM Exam 2 (24Q)
}


def _safe_corr(y_true: list[float], y_pred: list[float]) -> tuple[float | None, float | None]:
    if len(y_true) < 3 or len(set(round(v, 5) for v in y_pred)) < 2 or len(set(round(v, 5) for v in y_true)) < 2:
        return None, None
    pr = float(pearsonr(y_true, y_pred).statistic)
    sr = float(spearmanr(y_true, y_pred).statistic)
    return (
        round(pr, 4) if math.isfinite(pr) else None,
        round(sr, 4) if math.isfinite(sr) else None,
    )


def _bootstrap_ci(y_true: list[float], y_pred: list[float], *, n_boot: int = 500, seed: int = 42) -> tuple[float | None, float | None]:
    if len(y_true) < 8 or len(set(round(v, 5) for v in y_pred)) < 2:
        return None, None
    rng = np.random.default_rng(seed)
    yt = np.array(y_true, dtype=np.float64)
    yp = np.array(y_pred, dtype=np.float64)
    rs: list[float] = []
    n = len(yt)
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        if np.std(yp[idx]) < 1e-8 or np.std(yt[idx]) < 1e-8:
            continue
        r = float(np.corrcoef(yt[idx], yp[idx])[0, 1])
        if math.isfinite(r):
            rs.append(r)
    if len(rs) < 20:
        return None, None
    rs.sort()
    return round(rs[int(0.025 * len(rs))], 4), round(rs[int(0.975 * len(rs))], 4)


def _eval_metrics(y_true: list[float], y_pred: list[float], *, bootstrap: bool = False) -> dict[str, Any]:
    r_p, rho_s = _safe_corr(y_true, y_pred)
    errs = [abs(a - b) for a, b in zip(y_true, y_pred, strict=True)]
    sq_errs = [(a - b) ** 2 for a, b in zip(y_true, y_pred, strict=True)]
    acc3 = sum(1 for a, b in zip(y_true, y_pred, strict=True) if vcaa_tier_to_3class(a) == vcaa_tier_to_3class(b)) / max(1, len(y_true))
    tier_within1 = sum(1 for a, b in zip(y_true, y_pred, strict=True) if abs(facility_to_vcaa_tier(a) - facility_to_vcaa_tier(b)) <= 1) / max(1, len(y_true))
    out: dict[str, Any] = {
        "n": len(y_true),
        "pearson_r": r_p,
        "spearman_rho": rho_s,
        "mae": round(sum(errs) / max(1, len(errs)), 4),
        "rmse": round(math.sqrt(sum(sq_errs) / max(1, len(sq_errs))), 4),
        "acc_3class": round(acc3, 4),
        "tier_within_1": round(tier_within1, 4),
    }
    if bootstrap:
        lo, hi = _bootstrap_ci(y_true, y_pred)
        out["pearson_95ci"] = [lo, hi]
    return out


def _load_dev_facility_items() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for pf in sorted(APEX3_DEV_DIR.glob("*.bank.json")):
        obj = json.loads(pf.read_text(encoding="utf-8"))
        paper_blk = obj.get("paper") or {}
        qs = obj.get("questions") or []
        n_q = max(1, len(qs))
        for idx, q in enumerate(qs):
            if not isinstance(q, dict):
                continue
            ds = (q.get("dataset") or {}).get("set") or q.get("split") or ""
            if ds and str(ds).lower() != "dev":
                continue
            fac = q.get("facility")
            if fac is None:
                continue
            sq = _bank_q_to_solver_input(paper_blk, q)
            prob = AnonymousStudentProblem(
                problem_id=sq.source_id,
                subject=sq.subject,
                question_type=sq.question_type,
                marks=sq.marks,
                stem=sq.stem,
                parts=list(sq.parts),
                options=list(sq.options),
                has_figure=sq.has_figure,
            )
            pid = str(q.get("paper_id") or pf.name.split(".")[0])
            items.append(
                {
                    "paper_id": pid,
                    "subject": sq.subject,
                    "problem": prob,
                    "facility": float(fac),
                    "pos_fraction": (idx + 0.5) / float(n_q),
                    "section": str(q.get("section") or ""),
                    "qnum": q.get("question_number"),
                }
            )
    return items


def run_exp1_psychometrics() -> dict[str, Any]:
    """Exp 1: 289 Dev VCAA LOPO-CV + Unseen 2025 MM 33Q Psychometric Calibration & Ablation."""
    SOPHIA_CKPT_DIR.mkdir(parents=True, exist_ok=True)
    dev_items = _load_dev_facility_items()
    print(f"[Exp 1] Loaded {len(dev_items)} Dev items with VCAA empirical facility across {len({x['paper_id'] for x in dev_items})} papers.")

    # 1A. Strict Leave-One-Paper-Out CV over all 289 Dev items (Content-only vs Content+Position)
    lopo_results: dict[str, Any] = {}
    for inc_pos in (False, True):
        feats = np.vstack(
            [extract_structural_features(it["problem"], position_fraction=it["pos_fraction"], include_exam_position=inc_pos)[0] for it in dev_items]
        )
        facs = np.array([it["facility"] for it in dev_items], dtype=np.float64)
        groups = [it["paper_id"] for it in dev_items]
        preds_lopo: list[float] = [0.5] * len(dev_items)
        for p_hold in sorted(set(groups)):
            val_m = np.array([g == p_hold for g in groups])
            tr_m = ~val_m
            cal = CognitiveIRTCalibrator().fit(feats[tr_m], facs[tr_m], groups=[groups[i] for i in range(len(groups)) if tr_m[i]])
            for i in np.where(val_m)[0]:
                b_hat, _ = cal.predict_logit(feats[i])
                preds_lopo[i] = logit_to_facility(b_hat)
        tag = "structural_irt_with_pos" if inc_pos else "structural_irt_content_only"
        lopo_results[tag] = _eval_metrics(facs.tolist(), preds_lopo, bootstrap=True)
        print(f"  [LOPO-CV 289] {tag}: {lopo_results[tag]}")

    # Also evaluate strict LOPO within Methods (67 items, 4 papers) using full 289 train-minus-heldout-paper
    mm_indices = [i for i, it in enumerate(dev_items) if it["subject"] == Subject.MATHEMATICAL_METHODS]
    mm_y = [dev_items[i]["facility"] for i in mm_indices]
    for inc_pos in (False, True):
        feats = np.vstack(
            [extract_structural_features(it["problem"], position_fraction=it["pos_fraction"], include_exam_position=inc_pos)[0] for it in dev_items]
        )
        facs = np.array([it["facility"] for it in dev_items], dtype=np.float64)
        groups = [it["paper_id"] for it in dev_items]
        preds_mm: list[float] = []
        for idx_m in mm_indices:
            p_hold = groups[idx_m]
            tr_m = np.array([g != p_hold for g in groups])
            cal = CognitiveIRTCalibrator().fit(feats[tr_m], facs[tr_m], groups=[groups[i] for i in range(len(groups)) if tr_m[i]])
            b_hat, _ = cal.predict_logit(feats[idx_m])
            preds_mm.append(logit_to_facility(b_hat))
        lopo_results[f"mm_subset_{'with_pos' if inc_pos else 'content_only'}"] = _eval_metrics(mm_y, preds_mm, bootstrap=True)

    # 1B. Temporal Holdout Split: Train ONLY on non-2025 MM items -> Test on Unseen 2025 MM 33Q (9 + 24)
    train_non25 = [it for it in dev_items if it["paper_id"] not in MM_2025_PIDS]
    test_2025 = [it for it in dev_items if it["paper_id"] in MM_2025_PIDS]
    assert len(test_2025) == 33, f"Expected 33 unseen 2025 MM items, got {len(test_2025)}"
    y_test25 = [it["facility"] for it in test_2025]

    # Fit Structural IRT on pre-2025 items ONLY (content-only vs content+position)
    X_tr_c = np.vstack([extract_structural_features(it["problem"], include_exam_position=False)[0] for it in train_non25])
    X_tr_p = np.vstack([extract_structural_features(it["problem"], position_fraction=it["pos_fraction"], include_exam_position=True)[0] for it in train_non25])
    y_tr = np.array([it["facility"] for it in train_non25], dtype=np.float64)
    g_tr = [it["paper_id"] for it in train_non25]

    cal_c = CognitiveIRTCalibrator().fit(X_tr_c, y_tr, groups=g_tr)
    cal_p = CognitiveIRTCalibrator().fit(X_tr_p, y_tr, groups=g_tr)

    pred_struct_c = [logit_to_facility(cal_c.predict_logit(extract_structural_features(it["problem"], include_exam_position=False)[0])[0]) for it in test_2025]
    pred_struct_p = [logit_to_facility(cal_p.predict_logit(extract_structural_features(it["problem"], position_fraction=it["pos_fraction"], include_exam_position=True)[0])[0]) for it in test_2025]

    # Build clean Dev-train MM anchors from dbc50403c7c7 (zero OCR garble, includes sub-part text)
    def _full_q_text(p_obj: AnonymousStudentProblem) -> str:
        pts = "\n".join(f"({p.label}) [{p.marks}m] {p.text}" for p in p_obj.parts)
        return (p_obj.stem.strip() + ("\n" + pts if pts else "")).strip()

    clean_pool = sorted(
        [
            it
            for it in train_non25
            if str(it["paper_id"]).startswith("dbc50403c7c7")
            and str(it["problem"].problem_id).endswith(("-q1", "-q2", "-q6", "-q7", "-q8", ":-:1", ":-:2", ":-:6", ":-:7", ":-:8"))
        ],
        key=lambda x: x["facility"],
    )
    if len(clean_pool) < 5:
        clean_pool = [it for it in train_non25 if it["subject"] == Subject.MATHEMATICAL_METHODS]
    anchors: list[IRTAnchorItem] = []
    for it in clean_pool[:5]:
        p_obj = it["problem"]
        anchors.append(
            IRTAnchorItem(
                problem_id=p_obj.problem_id,
                stem=_full_q_text(p_obj),
                question_type=p_obj.question_type,
                marks=p_obj.marks,
                empirical_facility=it["facility"],
                irt_b=facility_to_logit(it["facility"]),
            )
        )
    print(f"  [Exp 1] Clean anchor ids: {[a.problem_id for a in anchors]}")

    # Load previous noisy-anchor cache if present so we can report BOTH noisy vs clean anchor ablation!
    noisy_partial_jsonl = SOPHIA_CKPT_DIR / "exp1_partial_traces.jsonl"
    noisy_by_id: dict[str, dict[str, Any]] = {}
    if noisy_partial_jsonl.exists():
        for ln in noisy_partial_jsonl.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                row = json.loads(ln)
                noisy_by_id[row["problem_id"]] = row

    partial_jsonl = SOPHIA_CKPT_DIR / "exp1_clean_anchor_traces.jsonl"
    cached_by_id: dict[str, dict[str, Any]] = {}
    if partial_jsonl.exists():
        for ln in partial_jsonl.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                row = json.loads(ln)
                cached_by_id[row["problem_id"]] = row

    # Use text-only Omni-Edu-Pro-4B spec for text-based psychometric calibration (keeps >2.5 GB VRAM headroom)
    text_spec = BUILTIN_MODEL_SPECS["omni-edu-pro-4b"].model_copy(update={"mmproj_filename": None, "supports_vision": False})

    # Run Cognitive Decomposition (reusing cached llm_pct if already captured) + Clean-Anchor Pairwise Bradley-Terry on 33 unseen 2025 MM items
    pred_zero_shot_fac: list[float] = []
    pred_cog_llm_pct: list[float] = []
    pred_bt_only: list[float] = []
    pred_sophia_hybrid: list[float] = []
    cons_rates: list[float] = []
    per_item_traces: list[dict[str, Any]] = []
    t_start = time.perf_counter()

    need_live = any(it["problem"].problem_id not in cached_by_id for it in test_2025)
    mgr_cm = LocalLlamaServerManager(text_spec, startup_timeout_s=90.0) if need_live else None
    client = mgr_cm.start() if mgr_cm is not None else None
    try:
        eng_c = SophiaDifficultyEngine(client=client, calibrator=cal_c, anchors=anchors, include_exam_position=False)
        for idx_t, it in enumerate(test_2025):
            prob: AnonymousStudentProblem = it["problem"]
            if prob.problem_id in cached_by_id:
                tr = cached_by_id[prob.problem_id]
                tier_to_fac = {1: 0.85, 2: 0.70, 3: 0.55, 4: 0.38, 5: 0.22}[int(tr["zero_shot_tier"])]
                pred_zero_shot_fac.append(tier_to_fac)
                pred_cog_llm_pct.append(float(tr["llm_pct_fac"]))
                pred_bt_only.append(float(tr["bt_fac"]))
                pred_sophia_hybrid.append(float(tr["sophia_hybrid_fac"]))
                cons_rates.append(float(tr["pairwise_consistency"]))
                per_item_traces.append(tr)
                continue

            x_c, _ = extract_structural_features(prob, include_exam_position=False)
            b_prior, se_prior = cal_c.predict_logit(x_c)
            if prob.problem_id in noisy_by_id:
                nrow = noisy_by_id[prob.problem_id]
                subj_tier = int(nrow["zero_shot_tier"])
                llm_fac_cached = float(nrow["llm_pct_fac"])
                expl = str(nrow.get("explanation") or "")
            else:
                prof, subj_tier, expl, _ = eng_c.extract_cognitive_profile(prob)
                llm_fac_cached = prof.estimated_cohort_pass_pct / 100.0

            b_bt, se_bt, judg = eng_c.pairwise.estimate_difficulty(prob, prior_logit=b_prior, prior_tau=max(0.7, se_prior))  # type: ignore[union-attr]
            b_llm = facility_to_logit(llm_fac_cached)
            # Precision-weighted Cognitive-IRT + Clean Pairwise BT fusion
            b_hyb = 0.35 * b_bt + 0.35 * b_llm + 0.30 * b_prior

            tier_to_fac = {1: 0.85, 2: 0.70, 3: 0.55, 4: 0.38, 5: 0.22}[subj_tier]
            pred_zero_shot_fac.append(tier_to_fac)
            pred_cog_llm_pct.append(llm_fac_cached)
            pred_bt_only.append(logit_to_facility(b_bt))
            pred_sophia_hybrid.append(logit_to_facility(b_hyb))
            cr = sum(1 for j in judg if j.consistent) / max(1, len(judg))
            cons_rates.append(cr)
            tr = {
                "problem_id": prob.problem_id,
                "true_facility": it["facility"],
                "true_3class": vcaa_tier_to_3class(it["facility"]),
                "zero_shot_tier": subj_tier,
                "struct_only_fac": round(pred_struct_c[idx_t], 4),
                "struct_pos_fac": round(pred_struct_p[idx_t], 4),
                "llm_pct_fac": round(llm_fac_cached, 4),
                "bt_fac": round(pred_bt_only[-1], 4),
                "sophia_hybrid_fac": round(pred_sophia_hybrid[-1], 4),
                "pairwise_consistency": round(cr, 3),
                "se": round(se_bt, 4),
                "explanation": expl,
            }
            per_item_traces.append(tr)
            with partial_jsonl.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(tr, ensure_ascii=False) + "\n")
            if (idx_t + 1) % 5 == 0:
                print(f"  [Exp 1] Completed {idx_t + 1}/{len(test_2025)} clean-anchor 2025 items ({time.perf_counter() - t_start:.1f}s)")
    finally:
        if mgr_cm is not None:
            mgr_cm.stop()

    dt_s = round(time.perf_counter() - t_start, 2)
    pred_cog_irt_content = [
        logit_to_facility(0.55 * facility_to_logit(lp) + 0.45 * facility_to_logit(sc))
        for lp, sc in zip(pred_cog_llm_pct, pred_struct_c, strict=True)
    ]
    pred_cog_irt_pos = [
        logit_to_facility(0.45 * facility_to_logit(lp) + 0.55 * facility_to_logit(sp_p))
        for lp, sp_p in zip(pred_cog_llm_pct, pred_struct_p, strict=True)
    ]
    temporal_models = {
        "zero_shot_omni_tier_baseline": _eval_metrics(y_test25, pred_zero_shot_fac, bootstrap=True),
        "llm_direct_pass_pct_estimate": _eval_metrics(y_test25, pred_cog_llm_pct, bootstrap=True),
        "structural_irt_content_only": _eval_metrics(y_test25, pred_struct_c, bootstrap=True),
        "structural_irt_with_position": _eval_metrics(y_test25, pred_struct_p, bootstrap=True),
        "pairwise_bradley_terry_clean_anchors": _eval_metrics(y_test25, pred_bt_only, bootstrap=True),
        "sophia_cognitive_irt_content_only": _eval_metrics(y_test25, pred_cog_irt_content, bootstrap=True),
        "sophia_hybrid_clean_bt_content_only": _eval_metrics(y_test25, pred_sophia_hybrid, bootstrap=True),
        "sophia_cognitive_irt_with_position": _eval_metrics(y_test25, pred_cog_irt_pos, bootstrap=True),
    }
    pred_hyb_pos = [
        logit_to_facility(0.30 * facility_to_logit(bt) + 0.35 * facility_to_logit(lp) + 0.35 * facility_to_logit(sp_p))
        for bt, lp, sp_p in zip(pred_bt_only, pred_cog_llm_pct, pred_struct_p, strict=True)
    ]
    temporal_models["sophia_full_hybrid_with_position"] = _eval_metrics(y_test25, pred_hyb_pos, bootstrap=True)

    noisy_bt_metrics = (
        {
            "pairwise_consistency_mean": round(
                sum(float(noisy_by_id[it["problem"].problem_id]["pairwise_consistency"]) for it in test_2025 if it["problem"].problem_id in noisy_by_id)
                / max(1, len(noisy_by_id)),
                4,
            ),
            "bt_only_metrics": _eval_metrics(
                y_test25,
                [float(noisy_by_id[it["problem"].problem_id]["bt_fac"]) for it in test_2025],
            ),
        }
        if len(noisy_by_id) == len(test_2025)
        else {}
    )

    # Finally fit clean Dev-only full-289 calibration_v1.json (strictly AFTER temporal holdout evaluation!)
    X_all = np.vstack([extract_structural_features(it["problem"], include_exam_position=False)[0] for it in dev_items])
    y_all = np.array([it["facility"] for it in dev_items], dtype=np.float64)
    g_all = [it["paper_id"] for it in dev_items]
    cal_full = CognitiveIRTCalibrator().fit(X_all, y_all, groups=g_all)
    DEFAULT_CALIBRATION_PATH.write_text(json.dumps(cal_full.to_dict(), indent=2), encoding="utf-8")

    out = {
        "lopo_cv_289_dev": lopo_results,
        "temporal_unseen_2025_mm_33q": {
            "train_items": len(train_non25),
            "test_items": len(test_2025),
            "anchors_clean_dbc50403c7c7": [a.model_dump(mode="json") for a in anchors],
            "mean_pairwise_order_consistency_clean": round(sum(cons_rates) / max(1, len(cons_rates)), 4),
            "noisy_ocr_anchor_ablation": noisy_bt_metrics,
            "elapsed_s": dt_s,
            "models": temporal_models,
            "per_item": per_item_traces,
        },
    }
    EXP1_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("[Exp 1] Unseen 2025 MM 33Q Models:", json.dumps(temporal_models, indent=2))
    return out


def run_exp2_vet_blueprint() -> dict[str, Any]:
    """Exp 2: CAS-Coupled Item Quality Vetting (8 Probes) + Whole-Exam Blueprint Audit."""
    SOPHIA_CKPT_DIR.mkdir(parents=True, exist_ok=True)
    probes: list[tuple[AnonymousStudentProblem, ExamMode | None, str, str]] = [
        (
            AnonymousStudentProblem(
                problem_id="vet_good_domain",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Find the maximal domain of $f(x) = \log_e(4 - 2x)$.",
            ),
            ExamMode.EXAM_1_TECH_FREE,
            "none",
            "Clean Exam 1 logarithmic domain item",
        ),
        (
            AnonymousStudentProblem(
                problem_id="vet_flawed_improper_pdf",
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=r"A continuous random variable $X$ has probability density function $f(x) = k x^2$ for $x \ge 0$, and $0$ otherwise. Find $k$.",
            ),
            ExamMode.EXAM_1_TECH_FREE,
            "blocking",
            "Divergent improper PDF normalization trap",
        ),
        (
            AnonymousStudentProblem(
                problem_id="vet_flawed_empty_log_domain",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Let $f(x) = \ln(x - 5)$ for the domain $x \le 3$. Evaluate $f(2)$.",
            ),
            ExamMode.EXAM_1_TECH_FREE,
            "blocking",
            "Empty real domain contradiction",
        ),
        (
            AnonymousStudentProblem(
                problem_id="vet_flawed_out_of_syllabus",
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=r"Use de Moivre's theorem in the complex plane on an Argand diagram to solve $z^3 = 8$.",
            ),
            ExamMode.EXAM_1_TECH_FREE,
            "blocking",
            "Specialist Mathematics complex plane item mislabelled as Mathematical Methods",
        ),
        (
            AnonymousStudentProblem(
                problem_id="vet_minor_techfree_decimal",
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Solve $e^x = 5$ for $x$, giving your answer correct to 3 decimal places.",
            ),
            ExamMode.EXAM_1_TECH_FREE,
            "minor",
            "Exam 1 Tech-Free decimal rounding conflict (should ask for exact ln(5))",
        ),
        (
            AnonymousStudentProblem(
                problem_id="vet_good_exam2_binomial",
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"Let $X \sim \text{Bi}(10, 0.35)$. Then $\Pr(X \ge 4)$ correct to 4 decimal places is",
                options=["0.4862", "0.5138", "0.2377", "0.7515", "0.6177"],
            ),
            ExamMode.EXAM_2_CAS_ACTIVE,
            "none",
            "Valid Exam 2 CAS binomial question",
        ),
        (
            AnonymousStudentProblem(
                problem_id="vet_good_exam1_calc",
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=r"Let $f(x) = x^2 e^{-x}$. Find $f'(x)$ and hence find the x-coordinate of the non-zero stationary point.",
            ),
            ExamMode.EXAM_1_TECH_FREE,
            "none",
            "Valid Exam 1 Tech-Free calculus question",
        ),
        (
            AnonymousStudentProblem(
                problem_id="vet_flawed_spec_ode",
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=r"Use Euler's method with step size $0.1$ to approximate the second-order differential equation $y'' + y = 0$.",
            ),
            ExamMode.EXAM_2_CAS_ACTIVE,
            "blocking",
            "Out-of-syllabus Euler's method / 2nd-order ODE",
        ),
    ]

    text_spec = BUILTIN_MODEL_SPECS["omni-edu-pro-4b"].model_copy(update={"mmproj_filename": None, "supports_vision": False})
    with LocalLlamaServerManager(text_spec, startup_timeout_s=90.0) as client:
        vetter = ItemPedagogicalVetter(client=client)
        vet_rows: list[dict[str, Any]] = []
        vet_passed = 0
        for p_item, em, exp_risk, desc in probes:
            rep = vetter.vet_item(p_item, exam_mode=em)
            ok = rep.final_ambiguity_or_solvability_risk == exp_risk
            if ok:
                vet_passed += 1
            vet_rows.append(
                {
                    "problem_id": p_item.problem_id,
                    "description": desc,
                    "expected_risk": exp_risk,
                    "predicted_risk": rep.final_ambiguity_or_solvability_risk,
                    "cas_status": rep.cas_check.solvable_status,
                    "passed": ok,
                    "blocking_reasons": rep.blocking_reasons,
                }
            )

        # Whole-Exam Blueprint Evaluations: real 2025 Exam 1 (9Q, 40m), 2025 Exam 2 (24Q, 80m), and synthetic flawed blueprint
        dev_items = _load_dev_facility_items()
        ex1_qs = [it["problem"] for it in dev_items if it["paper_id"] == "ff9f37e27e5784e346839040236f210565d6bd7e871f2ec5c51fa5892a1731ad"]
        ex2_qs = [it["problem"] for it in dev_items if it["paper_id"] == "c444350da379d196fc3b8a1bb07b0da7661c7368d74eadbbb3bccdef52291baa"]

        flawed_qs = [
            AnonymousStudentProblem(problem_id="flawed:1", marks=12, stem=r"Show that $\int_0^\infty k x^2\,dx = 1$ fails or solve.", parts=[SolverInputPart(label="a", text=r"PDF $f(x)=kx^2$ for $x \ge 0$", marks=12)]),
            AnonymousStudentProblem(problem_id="flawed:2", marks=10, stem=r"Solve $e^x=3$ correct to 2 decimal places."),
            AnonymousStudentProblem(problem_id="flawed:3", marks=10, stem=r"Find $\frac{d}{dx}(x^2 \sin(x))$."),
            AnonymousStudentProblem(problem_id="flawed:4", marks=10, stem=r"Integrate $3x^2$."),
        ]

        evaluator = WholeExamEducationalEvaluator(client=client)
        rep_ex1 = evaluator.evaluate_exam("vcaa_2025_mm_exam1", ex1_qs, exam_mode=ExamMode.EXAM_1_TECH_FREE, use_llm_for_per_item_aos=True)
        rep_ex2 = evaluator.evaluate_exam("vcaa_2025_mm_exam2", ex2_qs, exam_mode=ExamMode.EXAM_2_CAS_ACTIVE, use_llm_for_per_item_aos=False)
        rep_flawed = evaluator.evaluate_exam("synthetic_flawed_exam1", flawed_qs, exam_mode=ExamMode.EXAM_1_TECH_FREE, use_llm_for_per_item_aos=False)

    out = {
        "item_vetting_passed": f"{vet_passed}/{len(probes)}",
        "item_vetting_cases": vet_rows,
        "exam_blueprints": {
            "vcaa_2025_mm_exam1": rep_ex1.model_dump(mode="json"),
            "vcaa_2025_mm_exam2": rep_ex2.model_dump(mode="json"),
            "synthetic_flawed_exam1": rep_flawed.model_dump(mode="json"),
        },
    }
    EXP2_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[Exp 2] Vetting={vet_passed}/{len(probes)}, Exam1 verdict={rep_ex1.overall_quality_verdict}, Exam2 verdict={rep_ex2.overall_quality_verdict}, Flawed verdict={rep_flawed.overall_quality_verdict}")
    return out


def run_exp3_rubric_and_solver(*, run_solver: bool = True) -> dict[str, Any]:
    """Exp 3: Legacy vs RubricEvidenceGrader Audit + Upgraded PROMETHEUS v8.1 120-Mark Check."""
    SOPHIA_CKPT_DIR.mkdir(parents=True, exist_ok=True)
    m1 = ATHENA_EDITABLE_DIR / "marking-1.typ"
    m2 = ATHENA_EDITABLE_DIR / "marking-2.typ"
    author_keys = parse_typst_marking_keys(m1, m2)

    audits: dict[str, Any] = {}
    for label, mpath in (
        ("Phase_VI_SAPIENCE", P6_FROZEN_PATH),
        ("Phase_VII_NOESIS", P7_FROZEN_PATH),
        ("Phase_VIII_PROMETHEUS", PROMETHEUS_FROZEN_PATH),
    ):
        if mpath.exists():
            audits[label] = audit_legacy_vs_rubric_grader(mpath, author_keys).model_dump(mode="json")

    solver_metrics: dict[str, Any] = {}
    if run_solver or not P9_FROZEN_PATH.exists():
        reqs = _load_athena_33q_requests()
        partial_p9 = SOPHIA_CKPT_DIR / "p9_solver_partial.jsonl"
        cached_p9: dict[str, dict[str, Any]] = {}
        if partial_p9.exists():
            for ln in partial_p9.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    r_d = json.loads(ln)
                    cached_p9[r_d["problem_id"]] = r_d
        latencies: list[float] = []
        vram_samples: list[int] = []
        frozen_records: list[dict[str, Any]] = []
        need_live = any(req.problem_id not in cached_p9 for req, _imgs in reqs)
        mgr_s = LocalLlamaServerManager("omni-edu-pro-4b", startup_timeout_s=90.0) if need_live else None
        client = mgr_s.start() if mgr_s is not None else None
        try:
            coord = IsolatedBlindSolveCoordinator(engine_mode="prometheus", prometheus_client=client) if client is not None else None
            for idx_q, (req, _imgs) in enumerate(reqs):
                if req.problem_id in cached_p9:
                    rec_d = cached_p9[req.problem_id]
                    frozen_records.append(rec_d)
                    latencies.append(round(float((rec_d.get("solve_result") or {}).get("latency_ms", 0.0)) / 1000.0, 2))
                    continue
                assert coord is not None
                t_q0 = time.perf_counter()
                rec = coord.solve_one(req)
                dt_q = round(time.perf_counter() - t_q0, 2)
                latencies.append(dt_q)
                used_v, _ = query_gpu_memory_mib()
                if used_v is not None:
                    vram_samples.append(used_v)
                rec_d = rec.model_dump(mode="json")
                frozen_records.append(rec_d)
                with partial_p9.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec_d, ensure_ascii=False) + "\n")
                if (idx_q + 1) % 5 == 0:
                    print(f"  [Exp 3] Solved {idx_q + 1}/{len(reqs)} 33Q items (last={dt_q}s)")
        finally:
            if mgr_s is not None:
                mgr_s.stop()
        P9_FROZEN_PATH.write_text(json.dumps(frozen_records, indent=2, ensure_ascii=False), encoding="utf-8")
        lat_sorted = sorted(latencies)
        solver_metrics["runtime"] = {
            "mean_question_s": round(statistics.mean(latencies), 2),
            "p95_question_s": lat_sorted[min(len(lat_sorted) - 1, int(0.95 * len(lat_sorted)))],
            "total_exam_s": round(sum(latencies), 2),
            "peak_vram_mib": max(vram_samples) if vram_samples else None,
        }

    if P9_FROZEN_PATH.exists():
        leg_coord = ExternalBlindGradingCoordinator(author_keys)
        leg_rep = leg_coord.grade_frozen_manifest(P9_FROZEN_PATH)
        rub_rep = RubricEvidenceGrader(author_keys).grade_frozen_manifest(P9_FROZEN_PATH)
        audit_p9 = audit_legacy_vs_rubric_grader(P9_FROZEN_PATH, author_keys)
        audits["Phase_IX_PROMETHEUS_v8_1"] = audit_p9.model_dump(mode="json")

        diag_ids = {"d5530e4be9cf:-:3", "df6c4dfe21f6:Section A:20", "df6c4dfe21f6:Section B:1", "df6c4dfe21f6:Section B:3"}
        diag_marks = sum(q.marks_earned for q in leg_rep.question_results if q.problem_id in diag_ids)
        solver_metrics["legacy_unified_score"] = {
            "marks_earned": leg_rep.total_marks_earned,
            "marks_available": leg_rep.total_marks_available,
            "score_pct": round((leg_rep.total_marks_earned / max(1, leg_rep.total_marks_available)) * 100.0, 2),
            "complete_correct": leg_rep.complete_correct_count,
            "partial_correct": leg_rep.partial_correct_count,
            "complete_incorrect": leg_rep.complete_incorrect_count,
            "abstained": leg_rep.abstained_count,
            "false_proof_tags": leg_rep.false_proof_count,
            "diagram_marks_earned": diag_marks,
            "manifest_sha256": leg_rep.manifest_sha256,
        }
        solver_metrics["generic_rubric_evidence_score"] = {
            "marks_earned": rub_rep.total_marks_earned,
            "marks_available": rub_rep.total_marks_available,
            "score_pct": rub_rep.score_pct,
            "method_marks": f"{rub_rep.method_marks_earned}/{rub_rep.method_marks_available}",
            "answer_marks": f"{rub_rep.answer_marks_earned}/{rub_rep.answer_marks_available}",
            "justification_marks": f"{rub_rep.justification_marks_earned}/{rub_rep.justification_marks_available}",
            "hardcoded_rules": rub_rep.hardcoded_question_rules_used,
        }

    out = {"grader_audits": audits, "prometheus_v8_1_120m": solver_metrics}
    EXP3_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("[Exp 3] Summary:", json.dumps({k: v for k, v in solver_metrics.items() if k != "per_question"}, indent=2))
    return out


def build_summary() -> dict[str, Any]:
    summary: dict[str, Any] = {}
    if EXP1_PATH.exists():
        summary["exp1_psychometrics"] = json.loads(EXP1_PATH.read_text(encoding="utf-8"))
    if EXP2_PATH.exists():
        summary["exp2_vet_blueprint"] = json.loads(EXP2_PATH.read_text(encoding="utf-8"))
    if EXP3_PATH.exists():
        summary["exp3_rubric_and_solver"] = json.loads(EXP3_PATH.read_text(encoding="utf-8"))
    EVAL_SUMMARY_PATH.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[Summary] Wrote {EVAL_SUMMARY_PATH}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--stage",
        choices=("exp1_psychometrics", "exp2_vet_blueprint", "exp3_rubric_and_solver", "summary", "all"),
        default="summary",
    )
    parser.add_argument("--no-rerun-solver", action="store_true")
    args = parser.parse_args()
    if args.stage in ("exp1_psychometrics", "all"):
        run_exp1_psychometrics()
    if args.stage in ("exp2_vet_blueprint", "all"):
        run_exp2_vet_blueprint()
    if args.stage in ("exp3_rubric_and_solver", "all"):
        run_exp3_rubric_and_solver(run_solver=not args.no_rerun_solver)
    build_summary()


if __name__ == "__main__":
    main()

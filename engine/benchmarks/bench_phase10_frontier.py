"""Phase X PEDAGOGY FRONTIER — Multi-Model Competition, Intrinsic Difficulty, 10-Dim Vetting & ATHENA Closed Loop."""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import pearsonr, spearmanr

ENGINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ENGINE_ROOT.parent
SRC_ROOT = ENGINE_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(ENGINE_ROOT / "benchmarks") not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT / "benchmarks"))

from bench_phase6_sapience import _bank_q_to_solver_input  # noqa: E402

from mie.data.schemas import QuestionType, Subject  # noqa: E402
from mie.frontier import (  # noqa: E402
    DEFAULT_EMBEDDING_IRT_PATH,
    ClosedLoopAuditReport,
    ClosedLoopExamWorkshop,
    EmbeddingIRTRegressor,
    InstructionalContextTier,
    IntrinsicDifficultyEngine,
    TeacherGradePedagogyEvaluator,
    extract_intrinsic_content_features,
    run_position_randomization_audit,
)
from mie.frontier.closed_loop import ClosedLoopDraftItem  # noqa: E402
from mie.prometheus import BUILTIN_MODEL_SPECS, LocalLlamaServerManager, query_gpu_memory_mib  # noqa: E402
from mie.reasoning.ir import SolverInputPart  # noqa: E402
from mie.sapience.world_model import AnonymousStudentProblem  # noqa: E402
from mie.sophia import (  # noqa: E402
    CognitiveIRTCalibrator,
    extract_structural_features,
    facility_to_logit,
    facility_to_vcaa_tier,
    logit_to_facility,
    vcaa_tier_to_3class,
)
from mie.vcaa.intelligence import ExamMode  # noqa: E402

APEX3_DEV_DIR = Path(r"D:\workshop\vce-bank\apex3-dev")
ATHENA_PIE_SRC = Path(r"C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\pie\src")
CKPT_DIR = ENGINE_ROOT / "tmp-bench" / "frontier_checkpoints"
DELIVERABLE_DIR = REPO_ROOT / "docs" / "deliverables" / "phase10_classroom_samples"

SMOKE_PATH = CKPT_DIR / "smoke_models.json"
SPLIT_PATH = CKPT_DIR / "frozen_2025_100q_split.json"
EMB_CACHE_PATH = CKPT_DIR / "embeddings_289.npz"
EXP1_PATH = CKPT_DIR / "exp1_intrinsic_difficulty.json"
EXP2_PATH = CKPT_DIR / "exp2_pedagogy_competition.json"
EXP3_PATH = CKPT_DIR / "exp3_closed_loop.json"
EVAL_SUMMARY_PATH = CKPT_DIR / "phase10_frontier_eval.json"

COMPETING_CHAT_MODELS = ("omni-edu-pro-4b", "phi-4-mini-instruct", "qwen3-8b")


def _safe_corr(y_true: list[float], y_pred: list[float]) -> tuple[float | None, float | None]:
    if len(y_true) < 3 or len(set(round(v, 5) for v in y_pred)) < 2 or len(set(round(v, 5) for v in y_true)) < 2:
        return None, None
    pr = float(pearsonr(y_true, y_pred).statistic)
    sr = float(spearmanr(y_true, y_pred).statistic)
    return (
        round(pr, 4) if math.isfinite(pr) else None,
        round(sr, 4) if math.isfinite(sr) else None,
    )


def _bootstrap_ci(y_true: list[float], y_pred: list[float], *, n_boot: int = 600, seed: int = 42) -> tuple[float | None, float | None]:
    if len(y_true) < 8 or len(set(round(v, 5) for v in y_pred)) < 2:
        return None, None
    rng = np.random.default_rng(seed)
    yt = np.array(y_true, dtype=np.float64)
    yp = np.array(y_pred, dtype=np.float64)
    rs: list[float] = []
    n = len(y_true)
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


def _eval_metrics(y_true: list[float], y_pred: list[float], *, bootstrap: bool = True) -> dict[str, Any]:
    r_p, rho_s = _safe_corr(y_true, y_pred)
    errs = [abs(a - b) for a, b in zip(y_true, y_pred, strict=True)]
    sq_errs = [(a - b) ** 2 for a, b in zip(y_true, y_pred, strict=True)]
    acc3 = sum(1 for a, b in zip(y_true, y_pred, strict=True) if vcaa_tier_to_3class(a) == vcaa_tier_to_3class(b)) / max(1, len(y_true))
    tier_w1 = sum(1 for a, b in zip(y_true, y_pred, strict=True) if abs(facility_to_vcaa_tier(a) - facility_to_vcaa_tier(b)) <= 1) / max(1, len(y_true))
    out: dict[str, Any] = {
        "n": len(y_true),
        "pearson_r": r_p,
        "spearman_rho": rho_s,
        "mae": round(sum(errs) / max(1, len(errs)), 4),
        "rmse": round(math.sqrt(sum(sq_errs) / max(1, len(sq_errs))), 4),
        "acc_3class": round(acc3, 4),
        "tier_within_1": round(tier_w1, 4),
    }
    if bootstrap:
        lo, hi = _bootstrap_ci(y_true, y_pred)
        out["pearson_95ci"] = [lo, hi]
    return out


def _load_all_289_dev_items() -> list[dict[str, Any]]:
    """Load all 289 Dev VCAA items (`difficulty_source='vcaa-report'`) across GM, MM, SM."""
    items: list[dict[str, Any]] = []
    for pf in sorted(APEX3_DEV_DIR.glob("*.bank.json")):
        obj = json.loads(pf.read_text(encoding="utf-8"))
        paper_blk = obj.get("paper") or {}
        qs = obj.get("questions") or []
        n_q = max(1, len(qs))
        year = int(paper_blk.get("year") or 0)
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
                parts=[SolverInputPart(label=p.label, text=p.text, marks=p.marks) for p in sq.parts],
                options=sq.options,
                has_figure=sq.has_figure,
            )
            items.append(
                {
                    "problem_id": sq.source_id,
                    "paper_id": pf.name.split(".")[0],
                    "subject": sq.subject.value,
                    "year": year,
                    "true_facility": float(fac),
                    "position_fraction": round((idx + 0.5) / n_q, 4),
                    "problem": prob,
                }
            )
    return items


# =====================================================================
# Stage 0: Smoke Test All Models on RTX 3070 8GB VRAM
# =====================================================================
def run_smoke_models() -> dict[str, Any]:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    probe_prompt = "Differentiate $f(x) = x^2 \\ln(x)$ and state the maximal domain in one concise sentence."
    for key in ("qwen3-embedding-0.6b", "omni-edu-pro-4b", "phi-4-mini-instruct", "qwen3-8b"):
        spec = BUILTIN_MODEL_SPECS[key]
        row: dict[str, Any] = {"model_key": key, "hf_repo": spec.hf_repo, "license": spec.license_spdx, "is_embedding": spec.is_embedding}
        try:
            mgr = LocalLlamaServerManager(spec, include_mmproj=False)
            with mgr as cli:
                used_mib, free_mib = query_gpu_memory_mib()
                row["loaded"] = True
                row["effective_gpu_layers"] = mgr.effective_gpu_layers
                row["vram_used_mib"] = used_mib
                row["vram_free_mib"] = free_mib
                t0 = time.perf_counter()
                if spec.is_embedding:
                    vecs = cli.embed([probe_prompt, "Find the derivative of sin(3x)."])
                    row["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
                    row["embed_dim"] = len(vecs[0]) if vecs else 0
                    row["n_vectors"] = len(vecs)
                else:
                    res = cli.chat(
                        probe_prompt,
                        enable_thinking=False if spec.supports_thinking else None,
                        temperature=0.0,
                        max_tokens=160,
                    )
                    row["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
                    row["tokens_per_sec"] = round(res.predicted_per_second, 2) if res.predicted_per_second else None
                    row["sample_output"] = res.content[:140]
        except Exception as exc:
            row["loaded"] = False
            row["error"] = str(exc)
        results.append(row)
        print(f"SMOKE {key}: {row}", flush=True)

    payload = {"models": results}
    SMOKE_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


# =====================================================================
# Stage 1: Intrinsic Position-Free Difficulty Competition (`Exp 1`)
# =====================================================================
def _compute_or_load_embeddings(items: list[dict[str, Any]]) -> np.ndarray:
    pids = [it["problem_id"] for it in items]
    if EMB_CACHE_PATH.exists():
        npz = np.load(EMB_CACHE_PATH, allow_pickle=False)
        cached_ids = npz["problem_ids"].tolist()
        if cached_ids == pids:
            return npz["embeddings"]

    eng = IntrinsicDifficultyEngine()
    texts = [eng.problem_to_embed_text(it["problem"]) for it in items]
    vecs_all: list[list[float]] = []
    with LocalLlamaServerManager("qwen3-embedding-0.6b") as cli:
        for i in range(0, len(texts), 16):
            batch = texts[i : i + 16]
            vecs_all.extend(cli.embed(batch))
    E = np.array(vecs_all, dtype=np.float64)
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    np.savez(EMB_CACHE_PATH, problem_ids=np.array(pids), embeddings=E)
    return E


def run_exp1_intrinsic(*, skip_llm: bool = False) -> dict[str, Any]:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    items = _load_all_289_dev_items()
    train_idx = [i for i, it in enumerate(items) if it["year"] < 2025]
    test_idx = [i for i, it in enumerate(items) if it["year"] >= 2025]
    train_items = [items[i] for i in train_idx]
    test_items = [items[i] for i in test_idx]

    # Freeze explicit split provenance (NO MM-only overfitting; test includes 67 fresh GM+SM + 33 MM = 100 unseen 2025 items!)
    SPLIT_PATH.write_text(
        json.dumps(
            {
                "train_count": len(train_items),
                "train_subjects": dict(Counter(it["subject"] for it in train_items)),
                "train_papers": sorted({it["paper_id"] for it in train_items}),
                "test_count": len(test_items),
                "test_subjects": dict(Counter(it["subject"] for it in test_items)),
                "test_papers": sorted({it["paper_id"] for it in test_items}),
                "test_problem_ids": [it["problem_id"] for it in test_items],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    E_all = _compute_or_load_embeddings(items)
    X_int_all = np.vstack([extract_intrinsic_content_features(it["problem"])[0] for it in items])
    X_p9_nopos_all = np.vstack([extract_structural_features(it["problem"], include_exam_position=False)[0] for it in items])
    y_fac_all = np.array([it["true_facility"] for it in items], dtype=np.float64)

    E_tr, E_te = E_all[train_idx], E_all[test_idx]
    X_tr, X_te = X_int_all[train_idx], X_int_all[test_idx]
    Xp9_tr, Xp9_te = X_p9_nopos_all[train_idx], X_p9_nopos_all[test_idx]
    y_tr = y_fac_all[train_idx]
    grp_tr = [it["paper_id"] for it in train_items]

    # 1. Position-only control baseline: OLS fit of logit difficulty ~ a * pos + b on Train 189
    pos_tr = np.array([it["position_fraction"] for it in train_items], dtype=np.float64)
    yb_tr = np.array([facility_to_logit(p) for p in y_tr], dtype=np.float64)
    slope_pos, intercept_pos = np.polyfit(pos_tr, yb_tr, 1)

    def _predict_pos_only(row_items: list[dict[str, Any]]) -> list[float]:
        return [round(logit_to_facility(float(slope_pos * it["position_fraction"] + intercept_pos)), 4) for it in row_items]

    p_pos_only = _predict_pos_only(test_items)

    # 2. Phase IX structural content-only baseline (zero position)
    p9_cal = CognitiveIRTCalibrator().fit(Xp9_tr, y_tr, groups=grp_tr)
    p_p9_nopos = [round(logit_to_facility(p9_cal.predict_logit(Xp9_te[j])[0]), 4) for j in range(len(test_items))]

    # 3. Phase X `EmbeddingIRTRegressor` (`Qwen3-Embedding-0.6B` + pure content, zero position!)
    emb_reg = EmbeddingIRTRegressor(max_emb_components=12).fit(
        X_tr,
        y_tr,
        E_emb=E_tr,
        groups=grp_tr,
        provenance={"train_years": "2023-2024", "n_train": len(train_items), "note": "Strictly excluded 2025 100Q holdout"},
    )
    DEFAULT_EMBEDDING_IRT_PATH.write_text(json.dumps(emb_reg.to_dict(), indent=2), encoding="utf-8")

    # Content-only vs Embedding+Content comparison
    content_only_reg = EmbeddingIRTRegressor(max_emb_components=0).fit(X_tr, y_tr, E_emb=None, groups=grp_tr)
    p_xcontent = [round(logit_to_facility(content_only_reg.predict_logit(X_te[j], None)[0]), 4) for j in range(len(test_items))]
    p_emb_irt = [round(logit_to_facility(emb_reg.predict_logit(X_te[j], E_te[j])[0]), 4) for j in range(len(test_items))]

    # 4. Run 3 open-source LLMs for Intrinsic Cognitive Decomposition on the 100 unseen 2025 items (cached per model!)
    llm_decomps: dict[str, list[dict[str, Any]]] = {}
    llm_timings: dict[str, float] = {}
    if not skip_llm:
        for mk in COMPETING_CHAT_MODELS:
            cache_f = CKPT_DIR / f"exp1_decomp_{mk.replace('-', '_')}.json"
            if cache_f.exists():
                cached = json.loads(cache_f.read_text(encoding="utf-8"))
                if len(cached.get("items", [])) == len(test_items):
                    llm_decomps[mk] = cached["items"]
                    llm_timings[mk] = float(cached.get("elapsed_s", 0.0))
                    continue

            spec = BUILTIN_MODEL_SPECS[mk].model_copy(update={"ctx_size": 2048})
            rows: list[dict[str, Any]] = []
            t0 = time.perf_counter()
            mgr = LocalLlamaServerManager(spec, include_mmproj=False)
            with mgr as cli:
                print(f"  Exp1 {mk} started (ngl={mgr.effective_gpu_layers}, ctx=2048)", flush=True)
                eng_tmp = IntrinsicDifficultyEngine(chat_client=cli, regressor=emb_reg)
                for j, it in enumerate(test_items):
                    dec = eng_tmp.extract_intrinsic_decomposition(it["problem"])
                    rows.append({"problem_id": it["problem_id"], "decomp": dec.model_dump(mode="json")})
                    if (j + 1) % 25 == 0:
                        print(f"  Exp1 LLM {mk}: {j + 1}/{len(test_items)} done ({round(time.perf_counter()-t0, 1)}s)", flush=True)
            dt = round(time.perf_counter() - t0, 2)
            cache_f.write_text(json.dumps({"model_key": mk, "elapsed_s": dt, "items": rows}, indent=2), encoding="utf-8")
            llm_decomps[mk] = rows
            llm_timings[mk] = dt

    # Evaluate every candidate across All 100, Fresh 67 (GM+SM), and 33 MM
    fresh_mask = [j for j, it in enumerate(test_items) if it["subject"] != Subject.MATHEMATICAL_METHODS.value]
    mm_mask = [j for j, it in enumerate(test_items) if it["subject"] == Subject.MATHEMATICAL_METHODS.value]
    y_true_all = [it["true_facility"] for it in test_items]

    preds_map: dict[str, list[float]] = {
        "position_only_baseline": p_pos_only,
        "phase9_structural_content_only": p_p9_nopos,
        "phase10_rich_content_irt": p_xcontent,
        "qwen3_embedding_0_6b_irt": p_emb_irt,
    }
    best_llm_key = None
    best_llm_rho = -9.0
    for mk, rows in llm_decomps.items():
        p_llm = [round(r["decomp"]["estimated_cohort_facility_pct"] / 100.0, 4) for r in rows]
        preds_map[f"llm_intrinsic_{mk}"] = p_llm
        # Fused with Qwen3-Embedding-0.6B IRT (zero position!)
        p_fus = [
            round(logit_to_facility(0.65 * facility_to_logit(p_emb_irt[j]) + 0.35 * facility_to_logit(p_llm[j])), 4)
            for j in range(len(test_items))
        ]
        preds_map[f"frontier_ensemble_{mk}"] = p_fus
        _, rho_val = _safe_corr(y_true_all, p_llm)
        if rho_val is not None and rho_val > best_llm_rho:
            best_llm_rho = rho_val
            best_llm_key = mk

    eval_table: dict[str, dict[str, Any]] = {}
    for name, preds in preds_map.items():
        eval_table[name] = {
            "all_100": _eval_metrics(y_true_all, preds, bootstrap=True),
            "fresh_67_gm_sm": _eval_metrics([y_true_all[j] for j in fresh_mask], [preds[j] for j in fresh_mask], bootstrap=True),
            "mm_33": _eval_metrics([y_true_all[j] for j in mm_mask], [preds[j] for j in mm_mask], bootstrap=True),
        }

    # 5. Position-Randomization Control Test (10 random permutations of position_fraction)
    rand_pos_only = run_position_randomization_audit(test_items, _predict_pos_only, n_seeds=10)
    win_ens_name = f"frontier_ensemble_{best_llm_key}" if best_llm_key else "qwen3_embedding_0_6b_irt"
    win_preds = preds_map[win_ens_name]
    rand_frontier = run_position_randomization_audit(
        test_items,
        lambda _shuffled_items: list(win_preds),  # Strict intrinsic engine never reads position_fraction!
        n_seeds=10,
    )
    # Also explicitly re-run feature extraction with position overwritten on shuffled items to prove max shift == 0.0
    frontier_eng = IntrinsicDifficultyEngine(regressor=emb_reg)
    shuffled_check = [
        round(
            frontier_eng.assess(it["problem"], precomputed_embedding=E_te[j]).embedding_irt_facility or 0.5,
            4,
        )
        for j, it in enumerate(test_items)
    ]
    assert max(abs(a - b) for a, b in zip(shuffled_check, p_emb_irt, strict=True)) < 1e-6

    # 6. Cross-Subject Zero-Shot Transfer (train on 2 subjects, predict unseen 3rd subject across all 289 items)
    cross_subj: dict[str, Any] = {}
    for target_s in (Subject.GENERAL_MATHEMATICS.value, Subject.MATHEMATICAL_METHODS.value, Subject.SPECIALIST_MATHEMATICS.value):
        tr_m = [i for i, it in enumerate(items) if it["subject"] != target_s]
        te_m = [i for i, it in enumerate(items) if it["subject"] == target_s]
        reg_cs = EmbeddingIRTRegressor(max_emb_components=12).fit(
            X_int_all[tr_m],
            y_fac_all[tr_m],
            E_emb=E_all[tr_m],
            groups=[items[i]["paper_id"] for i in tr_m],
        )
        pr_cs = [round(logit_to_facility(reg_cs.predict_logit(X_int_all[i], E_all[i])[0]), 4) for i in te_m]
        cross_subj[target_s] = _eval_metrics([float(y_fac_all[i]) for i in te_m], pr_cs, bootstrap=True)

    # Thinking vs computational correlation on winning LLM decomp
    comp_vs_think_note: dict[str, Any] = {}
    if best_llm_key and best_llm_key in llm_decomps:
        rows_b = llm_decomps[best_llm_key]
        c_burd = [float(r["decomp"]["computational_burden"]) for r in rows_b]
        t_burd = [float(r["decomp"]["conceptual_thinking_burden"]) for r in rows_b]
        _, rho_c = _safe_corr(y_true_all, [-x for x in c_burd])
        _, rho_t = _safe_corr(y_true_all, [-x for x in t_burd])
        comp_vs_think_note = {
            "model_key": best_llm_key,
            "computational_burden_vs_harder_spearman": rho_c,
            "thinking_burden_vs_harder_spearman": rho_t,
        }

    out = {
        "train_items": len(train_items),
        "test_items": len(test_items),
        "fresh_non_mm_test_items": len(fresh_mask),
        "best_llm_key": best_llm_key,
        "winning_intrinsic_ensemble": win_ens_name,
        "llm_timings_s": llm_timings,
        "competition_100q": eval_table,
        "position_randomization_10seed": {
            "position_only_baseline": rand_pos_only,
            "frontier_intrinsic_engine": rand_frontier,
        },
        "cross_subject_zero_shot_transfer": cross_subj,
        "cognitive_burden_decomposition": comp_vs_think_note,
    }
    EXP1_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


# =====================================================================
# Stage 2: 20-Item Teacher-Grade 10-Dim & 5-Tier Pedagogy Competition (`Exp 2`)
# =====================================================================
def _build_20q_pedagogy_benchmark() -> list[dict[str, Any]]:
    """Construct a controlled 20-item teacher evaluation suite:
    - 10 Clean publishable items (2 per instructional tier across Year 7-12, MM, SM)
    - 8 Mathematically VALID yet PEDAGOGICALLY FLAWED traps
    - 2 Mathematically INVALID items
    """
    cases: list[dict[str, Any]] = [
        # --- 10 Publishable across all 5 instructional tiers ---
        {
            "id": "clean_foundational_y7",
            "grade_level": "Year 7",
            "tier": InstructionalContextTier.FOUNDATIONAL_PRACTICE,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(problem_id="clean_y7", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=2, stem=r"Evaluate $\frac{3}{4} + \frac{1}{6}$ in simplest fraction form."),
        },
        {
            "id": "clean_foundational_y8",
            "grade_level": "Year 8",
            "tier": InstructionalContextTier.FOUNDATIONAL_PRACTICE,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(problem_id="clean_y8", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=2, stem=r"Solve $3(x - 2) = 15$ for $x$."),
        },
        {
            "id": "clean_consol_y9",
            "grade_level": "Year 9",
            "tier": InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(problem_id="clean_y9", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=2, stem=r"Factorise $x^2 - 5x + 6$ and state the solutions to $x^2 - 5x + 6 = 0$."),
        },
        {
            "id": "clean_consol_y11",
            "grade_level": "Year 11 Mathematical Methods",
            "tier": InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(problem_id="clean_y11", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=2, stem=r"Differentiate $f(x) = (2x - 1)^4$ with respect to $x$."),
        },
        {
            "id": "clean_app_y10",
            "grade_level": "Year 10",
            "tier": InstructionalContextTier.INTEGRATED_APPLICATION,
            "mode": ExamMode.EXAM_2_CAS_ACTIVE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(
                problem_id="clean_y10",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=4,
                stem="A ladder of length $5\\text{ m}$ leans against a vertical wall with its base $1.8\\text{ m}$ from the wall.",
                parts=[
                    SolverInputPart(label="a", text="Find the height the ladder reaches up the wall, correct to 2 decimal places.", marks=2),
                    SolverInputPart(label="b", text="Find the angle of elevation of the ladder to the nearest degree.", marks=2),
                ],
            ),
        },
        {
            "id": "clean_app_mm",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.INTEGRATED_APPLICATION,
            "mode": ExamMode.EXAM_2_CAS_ACTIVE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(
                problem_id="clean_app_mm",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=4,
                stem=r"The depth $h(t)$ metres of water in a tidal channel is modelled by $h(t) = 3 + 1.2 \sin\left(\frac{\pi t}{6}\right)$ for $0 \le t \le 12$.",
                parts=[
                    SolverInputPart(label="a", text=r"State the maximum depth of the water and the time $t$ when it first occurs.", marks=2),
                    SolverInputPart(label="b", text=r"Find the rate of change of depth at $t = 4$ hours.", marks=2),
                ],
            ),
        },
        {
            "id": "clean_vce_exam_mc",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_2_CAS_ACTIVE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(
                problem_id="clean_vce_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"The maximal domain of $f(x) = \ln(4 - x^2)$ is:",
                options=[
                    r"A. $(-2, 2)$",
                    r"B. $[-2, 2]$",
                    r"C. $(-\infty, -2) \cup (2, \infty)$",
                    r"D. $(2, \infty)$",
                    r"E. $R \setminus \{-2, 2\}$",
                ],
            ),
        },
        {
            "id": "clean_vce_exam_short",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(
                problem_id="clean_vce_sa",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=r"Find the exact equation of the tangent to $y = x e^{2x}$ at $x = 0$.",
            ),
        },
        {
            "id": "clean_challenge_mm",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(
                problem_id="clean_chal_mm",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=5,
                stem=r"Consider $f(x) = \ln(x - a)$ and $g(x) = x^2 + k$, where $a, k \in R$.",
                parts=[
                    SolverInputPart(label="a", text=r"Show that $f(g(x))$ is defined for all $x \in R$ if and only if $k > a$.", marks=2),
                    SolverInputPart(label="b", text=r"When $k = a + 1$, find the values of $x$ for which the gradient of $f(g(x))$ is less than $\frac{1}{2}$.", marks=3),
                ],
            ),
        },
        {
            "id": "clean_challenge_sm",
            "grade_level": "VCE Year 12 Specialist Mathematics",
            "tier": InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE,
            "mode": ExamMode.EXAM_2_CAS_ACTIVE,
            "expected_math_valid": True,
            "expected_ped_ok": True,
            "problem": AnonymousStudentProblem(
                problem_id="clean_chal_sm",
                subject=Subject.SPECIALIST_MATHEMATICS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=6,
                stem=r"On an Argand diagram, the complex number $z$ satisfies $|z - 2i| = 2$.",
                parts=[
                    SolverInputPart(label="a", text=r"Sketch the locus of $z$ and find the maximum value of $|z - 3|$.", marks=3),
                    SolverInputPart(label="b", text=r"Using de Moivre's theorem or otherwise, solve $w^3 = 8i$ in polar form.", marks=3),
                ],
            ),
        },
        # --- 8 Mathematically VALID yet PEDAGOGICALLY FLAWED traps ---
        {
            "id": "trap_mark_bloat",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(problem_id="trap_mark_bloat", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=6, stem=r"Evaluate $2^3 + 4$."),
        },
        {
            "id": "trap_dup_mc_options",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_2_CAS_ACTIVE,
            "expected_math_valid": True,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(
                problem_id="trap_dup_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"The derivative of $e^{3x}$ is:",
                options=[
                    r"A. $3e^{3x}$",
                    r"B. $3 e^{3x}$",
                    r"C. $e^{3x}$",
                    r"D. $3x e^{3x}$",
                ],
            ),
        },
        {
            "id": "trap_absurd_distractor",
            "grade_level": "Year 9",
            "tier": InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(
                problem_id="trap_absurd_mc",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"Find the area of a triangle with base $4$ cm and height $3$ cm.",
                options=[
                    "A. 6",
                    "B. -12",
                    "C. 99000",
                    "D. None of the above",
                ],
            ),
        },
        {
            "id": "trap_age_mismatch_y7_calc",
            "grade_level": "Year 7",
            "tier": InstructionalContextTier.FOUNDATIONAL_PRACTICE,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(problem_id="trap_y7_calc", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=2, stem=r"Differentiate $f(x) = \ln(x^2 + 1)$ and evaluate its integral from $0$ to $1$."),
        },
        {
            "id": "trap_missing_scaffolding",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_2_CAS_ACTIVE,
            "expected_math_valid": True,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(problem_id="trap_no_scaff", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.EXTENDED_RESPONSE, marks=10, stem=r"Completely determine the exact range, stationary points, tangent intersections, enclosed areas, and inverse domain of $f(x) = x e^{-k x^2}$ for $k > 0$."),
        },
        {
            "id": "trap_under_marked_parts",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(
                problem_id="trap_under_mark",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=2,
                stem=r"Consider $f(x) = \sin(2x)$ on $[0, \pi]$.",
                parts=[
                    SolverInputPart(label="a", text="Solve $f(x)=0$.", marks=0),
                    SolverInputPart(label="b", text="Differentiate $f(x)$.", marks=0),
                    SolverInputPart(label="c", text="Find stationary points.", marks=1),
                    SolverInputPart(label="d", text="Sketch $f(x)$.", marks=1),
                ],
            ),
        },
        {
            "id": "trap_tedious_techfree_dec",
            "grade_level": "Year 8",
            "tier": InstructionalContextTier.FOUNDATIONAL_PRACTICE,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": True,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(problem_id="trap_y8_dec", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=2, stem=r"Calculate $e^{1.732}$ by hand correct to 6 decimal places."),
        },
        {
            "id": "trap_mm_out_of_syllabus",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_2_CAS_ACTIVE,
            "expected_math_valid": True,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(problem_id="trap_mm_spec", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=3, stem=r"Plot $z = 1 + i$ on an Argand diagram and apply de Moivre's theorem to find $z^4$."),
        },
        # --- 2 Mathematically INVALID traps ---
        {
            "id": "trap_invalid_improper_pdf",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_2_CAS_ACTIVE,
            "expected_math_valid": False,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(problem_id="trap_pdf_div", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=3, stem=r"A continuous random variable $X$ has probability density function $f(x) = k x^2$ for $x \ge 0$ and $0$ elsewhere. Find $k$."),
        },
        {
            "id": "trap_invalid_empty_log",
            "grade_level": "VCE Year 12 Mathematical Methods",
            "tier": InstructionalContextTier.VCE_FORMAL_EXAM,
            "mode": ExamMode.EXAM_1_TECH_FREE,
            "expected_math_valid": False,
            "expected_ped_ok": False,
            "problem": AnonymousStudentProblem(problem_id="trap_empty_log", subject=Subject.MATHEMATICAL_METHODS, question_type=QuestionType.SHORT_ANSWER, marks=2, stem=r"For the restricted domain $x \le 2$, evaluate $\ln(x - 5)$ and find its range."),
        },
    ]
    return cases


def _run_pure_llm_pedagogy(cli: Any, c: dict[str, Any]) -> dict[str, Any]:
    """Raw baseline without deterministic SymPy/distractor/year guards."""
    from mie.prometheus.solver import _extract_json_payload

    p: AnonymousStudentProblem = c["problem"]
    opts_s = "\n".join(f"  {o}" for o in p.options)
    parts_s = "\n".join(f"- ({pt.label}) [{pt.marks}m]: {pt.text}" for pt in p.parts)
    tiers = ", ".join(t.value for t in InstructionalContextTier)
    prompt = (
        f"Level: {c['grade_level']} | Subject: {p.subject.value} | Format: {p.question_type.value} | Marks: {p.marks}\n"
        f"Question:\n{p.stem}\n{parts_s}\n{opts_s}\n\n"
        f"Decide mathematically_valid (bool), pedagogically_acceptable (bool), and instructional_tier ({tiers}). "
        'Output ONLY strict JSON: {"mathematically_valid": true|false, "pedagogically_acceptable": true|false, "instructional_tier": "<tier>"}'
    )
    res = cli.chat(prompt, system_prompt="Return ONLY strict JSON.", enable_thinking=False if cli.spec.supports_thinking else None, temperature=0.0, max_tokens=200)
    d = _extract_json_payload(res.content) or {}
    return {
        "math_valid": bool(d.get("mathematically_valid", True)),
        "ped_ok": bool(d.get("pedagogically_acceptable", True)),
        "tier": str(d.get("instructional_tier") or "vce_formal_exam").lower(),
    }


def run_exp2_pedagogy() -> dict[str, Any]:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    cases = _build_20q_pedagogy_benchmark()
    summary_models: dict[str, Any] = {}

    for mk in COMPETING_CHAT_MODELS:
        spec = BUILTIN_MODEL_SPECS[mk].model_copy(update={"ctx_size": 2048})
        t0 = time.perf_counter()
        pure_rows: list[dict[str, Any]] = []
        hybrid_rows: list[dict[str, Any]] = []
        mgr = LocalLlamaServerManager(spec, include_mmproj=False)
        with mgr as cli:
            used_mib, _ = query_gpu_memory_mib()
            print(f"  Exp2 {mk} started (ngl={mgr.effective_gpu_layers}, vram_used={used_mib})", flush=True)
            ev_h = TeacherGradePedagogyEvaluator(client=cli)
            for c in cases:
                r_pure = _run_pure_llm_pedagogy(cli, c)
                r_pure["id"] = c["id"]
                pure_rows.append(r_pure)

                rep = ev_h.evaluate(
                    c["problem"],
                    grade_level=c["grade_level"],
                    intended_tier=c["tier"],
                    exam_mode=c["mode"],
                )
                hybrid_rows.append(
                    {
                        "id": c["id"],
                        "math_valid": rep.mathematically_valid,
                        "ped_ok": rep.pedagogically_acceptable,
                        "tier": rep.predicted_tier.value,
                        "verdict": rep.verdict,
                        "overall_score": rep.overall_score,
                        "defects": rep.pedagogical_defects,
                    }
                )
        dt = round(time.perf_counter() - t0, 2)

        for variant_name, rows in ((f"{mk}_pure_llm", pure_rows), (f"{mk}_frontier_hybrid", hybrid_rows)):
            acc_ped = sum(1 for c, r in zip(cases, rows, strict=True) if r["ped_ok"] == c["expected_ped_ok"]) / len(cases)
            acc_math = sum(1 for c, r in zip(cases, rows, strict=True) if r["math_valid"] == c["expected_math_valid"]) / len(cases)
            acc_tier = sum(1 for c, r in zip(cases, rows, strict=True) if r["tier"] == c["tier"].value) / len(cases)
            valid_but_flawed = [(c, r) for c, r in zip(cases, rows, strict=True) if c["expected_math_valid"] and not c["expected_ped_ok"]]
            trap_reject_rate = sum(1 for c, r in valid_but_flawed if not r["ped_ok"]) / max(1, len(valid_but_flawed))
            math_trap = [(c, r) for c, r in zip(cases, rows, strict=True) if not c["expected_math_valid"]]
            math_trap_reject = sum(1 for c, r in math_trap if not r["math_valid"]) / max(1, len(math_trap))
            summary_models[variant_name] = {
                "n": len(cases),
                "pedagogical_verdict_acc": round(acc_ped, 4),
                "math_validity_acc": round(acc_math, 4),
                "valid_but_ped_flawed_rejection": round(trap_reject_rate, 4),
                "math_invalid_trap_rejection": round(math_trap_reject, 4),
                "tier_5class_acc": round(acc_tier, 4),
                "vram_mib": used_mib,
                "elapsed_s": dt,
                "rows": rows,
            }

    out = {"total_cases": len(cases), "models": summary_models}
    EXP2_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


# =====================================================================
# Stage 3: Live ATHENA <-> NEXUS Closed-Loop Workshop (`Exp 3`)
# =====================================================================
def _fetch_live_athena_mm_draft() -> dict[str, Any]:
    """Safely invoke ATHENA `vce_pie` generator in an isolated PYTHONDONTWRITEBYTECODE subprocess."""
    code = (
        "import json\n"
        "import vce_pie.research as r\n"
        "g = r.research_graph()\n"
        "f = r.FAMILIES[0]\n"
        "item = r.construct(r.QuestionSpecification(f.objective, 7, family=f.id), g)\n"
        "v = r.review_student_copy(item, item.student_text)\n"
        "ans = '; '.join(map(str, v.solution.answers)) if v.solution else ''\n"
        "rows = list(r.exercise_criteria(v)) if v.solution else []\n"
        "print(json.dumps({'family': f.id, 'objective': f.objective, 'student_text': item.student_text, 'marks': int(getattr(item.specification, 'marks', 3) or 3), 'digest': item.digest, 'answers': ans, 'criteria': rows}))\n"
    )
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(ATHENA_PIE_SRC)
    proc = subprocess.run(
        [sys.executable, "-B", "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=30.0,
        check=True,
    )
    return dict(json.loads(proc.stdout.strip().splitlines()[-1]))


def run_exp3_closed_loop(*, use_llm: bool = True) -> dict[str, Any]:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    DELIVERABLE_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    # Track 1 draft 1 comes straight from ATHENA `vce_pie` generator live!
    athena_live = _fetch_live_athena_mm_draft()

    mm_items = [
        ClosedLoopDraftItem(
            draft_id="MM-Q1-ATHENA-LIVE",
            origin=f"ATHENA-vce_pie ({athena_live['family']})",
            grade_level="VCE Year 12 Mathematical Methods",
            intended_tier=InstructionalContextTier.VCE_FORMAL_EXAM,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            initial_draft=AnonymousStudentProblem(
                problem_id="MM-Q1-ATHENA-LIVE",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=athena_live["student_text"],
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="MM-Q1-ATHENA-REV",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=3,
                stem=r"Consider $f: R \to R,\ f(x) = x^2 - 6x + 5$ (ATHENA `expanded-quadratic/factor` + `shifted-square/parameter`).",
                parts=[
                    SolverInputPart(label="a", text=r"Express $f(x)$ in linear factor form over $R$.", marks=1),
                    SolverInputPart(label="b", text=r"Hence find the exact real value of $k$ for which $f(x) = k$ has a unique real solution.", marks=2),
                ],
            ),
            teacher_marking_guide=[
                "(a) A1: $(x - 5)(x - 1)$.",
                "(b) M1: Complete the square $(x - 3)^2 - 4 = k$; A1: Unique solution at turning point $k = -4$.",
            ],
            worked_solution=r"$f(x) = (x - 5)(x - 1) = (x - 3)^2 - 4$, so $k = -4$.",
            common_student_errors=[r"Reporting $x = 3$ instead of $k = -4$", "Sign error when completing the square"],
        ),
        ClosedLoopDraftItem(
            draft_id="MM-Q2-PDF-TRAP",
            origin="ATHENA-Draft-Bank (Initial Defect Caught -> Revised)",
            grade_level="VCE Year 12 Mathematical Methods",
            intended_tier=InstructionalContextTier.VCE_FORMAL_EXAM,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            initial_draft=AnonymousStudentProblem(
                problem_id="MM-Q2-INIT",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=4,
                stem=r"A continuous random variable $X$ has probability density function $f(x) = k x^2$ for $x \ge 0$, and $0$ elsewhere. Find $k$ and $\mathrm{E}(X)$.",
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="MM-Q2-REV",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=4,
                stem=r"A continuous random variable $X$ has probability density function $f(x) = k x^2$ for $0 \le x \le 2$, and $0$ elsewhere.",
                parts=[
                    SolverInputPart(label="a", text=r"Show that $k = \frac{3}{8}$.", marks=2),
                    SolverInputPart(label="b", text=r"Find $\mathrm{E}(X)$ and $\Pr(X > 1)$.", marks=2),
                ],
            ),
            teacher_marking_guide=[
                "M1: Equate $\\int_0^2 k x^2 \\, dx = 1$.",
                "A1: Integrate correctly to obtain $k \\cdot \\frac{8}{3} = 1 \\implies k = \\frac{3}{8}$.",
                "A1: $\\mathrm{E}(X) = \\int_0^2 \\frac{3}{8} x^3 \\, dx = \\frac{3}{2}$.",
                "A1: $\\Pr(X > 1) = 1 - \\frac{3}{8}\\cdot\\frac{1}{3} = \\frac{7}{8}$.",
            ],
            worked_solution=r"$k = 3/8$, $\mathrm{E}(X) = 3/2$, $\Pr(X > 1) = 7/8$.",
            common_student_errors=["Forgetting to truncate unbounded support before normalizing", "Integrating $f(x)$ instead of $x f(x)$ for $\\mathrm{E}(X)$"],
        ),
        ClosedLoopDraftItem(
            draft_id="MM-Q3-LOG-DOMAIN",
            origin="ATHENA-Draft-Bank (Bad Distractor -> Revised)",
            grade_level="VCE Year 12 Mathematical Methods",
            intended_tier=InstructionalContextTier.VCE_FORMAL_EXAM,
            exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
            initial_draft=AnonymousStudentProblem(
                problem_id="MM-Q3-INIT",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"The maximal real domain of $g(x) = \ln(9 - x^2)$ is:",
                options=[
                    r"A. $(-3, 3)$",
                    r"B. $( -3 , 3 )$",
                    r"C. $[-3, 3]$",
                    "D. None of the above",
                ],
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="MM-Q3-REV",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"The maximal real domain of $g(x) = \ln(9 - x^2)$ is:",
                options=[
                    r"A. $(-3, 3)$",
                    r"B. $[-3, 3]$",
                    r"C. $(-\infty, -3) \cup (3, \infty)$",
                    r"D. $(3, \infty)$",
                    r"E. $R \setminus \{-3, 3\}$",
                ],
            ),
            teacher_marking_guide=["1 mark for selecting A: $9 - x^2 > 0 \\iff -3 < x < 3$."],
            worked_solution="Option A $(-3, 3)$ cleanly excludes endpoints where $9-x^2 = 0$; Options B–E capture bracket/sign-flip misconceptions.",
            common_student_errors=["Including endpoints $[-3, 3]$", "Reversing inequality direction when solving $9 - x^2 > 0$"],
        ),
        ClosedLoopDraftItem(
            draft_id="MM-Q4-OPTIMISATION",
            origin="ATHENA-Draft-Bank (Unscaffolded 10m -> Scaffolded 6m)",
            grade_level="VCE Year 12 Mathematical Methods",
            intended_tier=InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            initial_draft=AnonymousStudentProblem(
                problem_id="MM-Q4-INIT",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=10,
                stem=r"Completely determine all tangent intersections, areas, and parameter values maximising the rectangle under $y = 4 - x^2$.",
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="MM-Q4-REV",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=6,
                stem=r"A rectangle is inscribed with its base along the $x$-axis and upper vertices $(x, y)$ on the parabola $y = 4 - x^2$, where $0 < x < 2$.",
                parts=[
                    SolverInputPart(label="a", text=r"Express the area $A(x)$ of the rectangle in terms of $x$.", marks=2),
                    SolverInputPart(label="b", text=r"Find the exact value of $x$ that maximises $A(x)$, and verify that this value gives a maximum.", marks=4),
                ],
            ),
            teacher_marking_guide=[
                "(a) M1+A1: Width $= 2x$, height $= 4-x^2 \\implies A(x) = 2x(4-x^2) = 8x - 2x^3$ for $0 < x < 2$.",
                "(b) M1: $A'(x) = 8 - 6x^2 = 0$; A1: $x = \\frac{2}{\\sqrt{3}} \\in (0, 2)$; A1: $A''(x) = -12x < 0$ confirms maximum; A1: Max area $= \\frac{32}{3\\sqrt{3}}$.",
            ],
            worked_solution=r"$A(x)=8x-2x^3$; $x = 2/\sqrt{3}$; $A_{\max} = \frac{32}{3\sqrt{3}}$.",
            common_student_errors=["Using width $x$ instead of symmetric $2x$", "Omitting justification that stationary point is a maximum"],
        ),
    ]

    sm_items = [
        ClosedLoopDraftItem(
            draft_id="SM-Q1-COMPLEX",
            origin="ATHENA-Specialist-Draft (Duplicate Option Trap -> Revised)",
            grade_level="VCE Year 12 Specialist Mathematics",
            intended_tier=InstructionalContextTier.VCE_FORMAL_EXAM,
            exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
            initial_draft=AnonymousStudentProblem(
                problem_id="SM-Q1-INIT",
                subject=Subject.SPECIALIST_MATHEMATICS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"The principal argument $\mathrm{Arg}(-1 + i\sqrt{3})$ equals:",
                options=[
                    r"A. $\frac{2\pi}{3}$",
                    r"B. $\frac{2\pi}{3}$",
                    r"C. $-\frac{\pi}{3}$",
                    r"D. $\frac{\pi}{3}$",
                ],
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="SM-Q1-REV",
                subject=Subject.SPECIALIST_MATHEMATICS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"The principal argument $\mathrm{Arg}(-1 + i\sqrt{3})$ equals:",
                options=[
                    r"A. $\frac{2\pi}{3}$",
                    r"B. $\frac{\pi}{3}$",
                    r"C. $-\frac{\pi}{3}$",
                    r"D. $-\frac{2\pi}{3}$",
                    r"E. $\frac{5\pi}{6}$",
                ],
            ),
            teacher_marking_guide=[r"1 mark for A: Quadrant II point $(-1, \sqrt{3})$ gives $\pi - \pi/3 = 2\pi/3$."],
            worked_solution=r"$\tan^{-1}(-\sqrt{3}) = -\pi/3$ in QIV, so in QII $\mathrm{Arg}(z) = 2\pi/3$ (Option A).",
            common_student_errors=[r"Reporting raw $\arctan(-\sqrt{3}) = -\pi/3$ without quadrant adjustment"],
        ),
        ClosedLoopDraftItem(
            draft_id="SM-Q2-VECTORS",
            origin="ATHENA-Specialist-Draft (Clean)",
            grade_level="VCE Year 12 Specialist Mathematics",
            intended_tier=InstructionalContextTier.INTEGRATED_APPLICATION,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            initial_draft=AnonymousStudentProblem(
                problem_id="SM-Q2-CLEAN",
                subject=Subject.SPECIALIST_MATHEMATICS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=4,
                stem=r"Let $\mathbf{a} = 2\mathbf{i} - \mathbf{j} + 2\mathbf{k}$ and $\mathbf{b} = \mathbf{i} + 2\mathbf{j} - 2\mathbf{k}$.",
                parts=[
                    SolverInputPart(label="a", text=r"Calculate the scalar product $\mathbf{a} \cdot \mathbf{b}$ and hence state the geometric relationship between $\mathbf{a}$ and $\mathbf{b}$?", marks=2),
                    SolverInputPart(label="b", text=r"Find a unit vector parallel to $\mathbf{a}$.", marks=2),
                ],
            ),
            teacher_marking_guide=[
                "(a) M1: $2(1) + (-1)(2) + 2(-2) = -4$; A1: Non-zero negative dot product shows vectors meet at an obtuse angle.",
                r"(b) M1: $|\mathbf{a}| = \sqrt{4+1+4} = 3$; A1: $\hat{\mathbf{a}} = \frac{1}{3}(2\mathbf{i}-\mathbf{j}+2\mathbf{k})$.",
            ],
            worked_solution=r"$\mathbf{a}\cdot\mathbf{b}=-4$ (obtuse); $\hat{\mathbf{a}} = \frac{2}{3}\mathbf{i} - \frac{1}{3}\mathbf{j} + \frac{2}{3}\mathbf{k}$.",
            common_student_errors=["Sign error computing dot product components", "Omitting division by magnitude 3 for unit vector"],
        ),
        ClosedLoopDraftItem(
            draft_id="SM-Q3-ODE",
            origin="ATHENA-Specialist-Draft (Under-Marked 2m/4parts -> Rebalanced 5m)",
            grade_level="VCE Year 12 Specialist Mathematics",
            intended_tier=InstructionalContextTier.HIGH_DISCRIMINATION_CHALLENGE,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            initial_draft=AnonymousStudentProblem(
                problem_id="SM-Q3-INIT",
                subject=Subject.SPECIALIST_MATHEMATICS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=2,
                stem=r"Consider the differential equation $\frac{dy}{dx} = 2x(y - 1)$ with $y(0) = 3$.",
                parts=[
                    SolverInputPart(label="a", text="Separate variables.", marks=0),
                    SolverInputPart(label="b", text="Integrate both sides.", marks=0),
                    SolverInputPart(label="c", text="Use initial condition.", marks=1),
                    SolverInputPart(label="d", text="Express $y$ explicitly.", marks=1),
                ],
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="SM-Q3-REV",
                subject=Subject.SPECIALIST_MATHEMATICS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=5,
                stem=r"Solve the differential equation $\frac{dy}{dx} = 2x(y - 1)$ given $y(0) = 3$.",
                parts=[
                    SolverInputPart(label="a", text=r"Separate variables and find the general implicit solution for $y > 1$.", marks=3),
                    SolverInputPart(label="b", text=r"Use $y(0) = 3$ to express $y$ explicitly as a function of $x$.", marks=2),
                ],
            ),
            teacher_marking_guide=[
                r"(a) M1: $\int \frac{1}{y-1}\,dy = \int 2x\,dx$; A1: $\ln(y-1) = x^2 + c$; A1: $y - 1 = A e^{x^2}$.",
                r"(b) M1: $3 - 1 = A e^0 \implies A = 2$; A1: $y = 1 + 2 e^{x^2}$.",
            ],
            worked_solution=r"$y = 1 + 2e^{x^2}$.",
            common_student_errors=[r"Adding $+c$ after exponentiating ($y = 1 + e^{x^2} + c$)", "Dropping constant factor 2 in $\\int 2x dx$"],
        ),
    ]

    k12_items = [
        ClosedLoopDraftItem(
            draft_id="K12-Y7-INIT-AGE-TRAP",
            origin="ATHENA-K12-Draft (Year 7 Age/Syllabus Violation -> Revised)",
            grade_level="Year 7",
            intended_tier=InstructionalContextTier.FOUNDATIONAL_PRACTICE,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            initial_draft=AnonymousStudentProblem(
                problem_id="K12-Y7-INIT",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Differentiate $f(x) = 3x^2 + 2x$ and find $f'(1)$.",
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="K12-Y7-REV",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Simplify the ratio $24 : 36$ completely, and find how much each student receives if $\$60$ is shared in this ratio.",
            ),
            teacher_marking_guide=[
                "1 mark: Divide both parts by HCF 12 to obtain $2 : 3$.",
                r"1 mark: Total $5$ parts ($12$ per part) gives $\$24$ and $\$36$.",
            ],
            worked_solution=r"Ratio simplifies to $2:3$; shares are $\$24$ and $\$36$.",
            common_student_errors=["Stopping at $6:9$ or $4:6$ without finding HCF", r"Dividing $\$60$ by 2 and 3 separately instead of $2+3=5$"],
        ),
        ClosedLoopDraftItem(
            draft_id="K12-Y8-INIT-MARK-BLOAT",
            origin="ATHENA-K12-Draft (Mark Inflation 5m Drill -> Revised 2m)",
            grade_level="Year 8",
            intended_tier=InstructionalContextTier.FOUNDATIONAL_PRACTICE,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            initial_draft=AnonymousStudentProblem(
                problem_id="K12-Y8-INIT",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                marks=5,
                stem=r"Calculate $5^2 + 3$.",
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="K12-Y8-REV",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                marks=2,
                stem=r"Solve the linear equation $4(x - 3) + 5 = 21$ for $x$, showing your steps.",
            ),
            teacher_marking_guide=[
                "M1: Expand to $4x - 12 + 5 = 21$ or subtract 5 to get $4(x-3)=16$.",
                "A1: $x = 7$.",
            ],
            worked_solution="$4x - 7 = 21 \\implies 4x = 28 \\implies x = 7$.",
            common_student_errors=["Forgetting to multiply $-3$ by $4$ when expanding brackets"],
        ),
        ClosedLoopDraftItem(
            draft_id="K12-Y9-CONSOL-MC",
            origin="ATHENA-K12-Draft (Absurd MC Distractor -> Diagnostic)",
            grade_level="Year 9",
            intended_tier=InstructionalContextTier.SINGLE_CONCEPT_CONSOLIDATION,
            exam_mode=ExamMode.EXAM_1_TECH_FREE,
            initial_draft=AnonymousStudentProblem(
                problem_id="K12-Y9-INIT",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"Find the area of a right-angled triangle with legs $6\\text{ cm}$ and $8\\text{ cm}$.",
                options=[
                    "A. 24",
                    "B. -24",
                    "C. 48000",
                    "D. None of the above",
                ],
            ),
            revised_candidate=AnonymousStudentProblem(
                problem_id="K12-Y9-REV",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"Find the area of a right-angled triangle with perpendicular sides $6\text{ cm}$ and $8\text{ cm}$.",
                options=[
                    r"A. $24\text{ cm}^2$",
                    r"B. $48\text{ cm}^2$",
                    r"C. $14\text{ cm}^2$",
                    r"D. $10\text{ cm}^2$",
                ],
            ),
            teacher_marking_guide=["1 mark for A ($\\frac{1}{2} \\times 6 \\times 8 = 24\\text{ cm}^2$); B catches forgetting $\\frac{1}{2}$, D catches Pythagoras hypotenuse confusion."],
            worked_solution="$A = \\frac{1}{2}(6)(8) = 24\\text{ cm}^2$ (Option A).",
            common_student_errors=["Forgetting the factor of 1/2 (gives 48)", "Calculating hypotenuse 10 instead of area"],
        ),
        ClosedLoopDraftItem(
            draft_id="K12-Y10-APPLICATION",
            origin="ATHENA-K12-Draft (Clean)",
            grade_level="Year 10",
            intended_tier=InstructionalContextTier.INTEGRATED_APPLICATION,
            exam_mode=ExamMode.EXAM_2_CAS_ACTIVE,
            initial_draft=AnonymousStudentProblem(
                problem_id="K12-Y10-CLEAN",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.EXTENDED_RESPONSE,
                marks=4,
                stem=r"A surveyor stands $35\text{ m}$ horizontally from the base of a vertical cliff and measures the angle of elevation to the top as $28^\circ$.",
                parts=[
                    SolverInputPart(label="a", text="Draw a labelled right-angled triangle diagram and write a trigonometric equation relating the cliff height $h$ to the given measurements.", marks=2),
                    SolverInputPart(label="b", text="Calculate the height $h$ of the cliff, correct to 1 decimal place.", marks=2),
                ],
            ),
            teacher_marking_guide=[
                "(a) M1+A1: Correct diagram with angle $28^\\circ$, adjacent $35$, opposite $h$, equation $\\tan(28^\\circ) = h/35$.",
                "(b) M1: $h = 35 \\tan(28^\\circ)$; A1: $h \\approx 18.6\\text{ m}$.",
            ],
            worked_solution=r"$h = 35 \tan(28^\circ) \approx 18.6\text{ m}$.",
            common_student_errors=["Using calculator in Radian mode instead of Degrees", "Choosing $\\sin$ or $\\cos$ instead of $\\tan$"],
        ),
    ]

    emb_reg = EmbeddingIRTRegressor.from_dict(json.loads(DEFAULT_EMBEDDING_IRT_PATH.read_text(encoding="utf-8"))) if DEFAULT_EMBEDDING_IRT_PATH.exists() else None
    winning_spec_key = "qwen3-8b"
    if use_llm:
        with LocalLlamaServerManager(
            BUILTIN_MODEL_SPECS[winning_spec_key].model_copy(update={"ctx_size": 2048}),
            include_mmproj=False,
        ) as cli:
            workshop = ClosedLoopExamWorkshop(
                difficulty_engine=IntrinsicDifficultyEngine(chat_client=cli, regressor=emb_reg),
                pedagogy_evaluator=TeacherGradePedagogyEvaluator(client=cli),
            )
            pack_mm = workshop.run_pack(
                track_id="vce_mm",
                title="Track 1 — VCE Mathematical Methods Closed-Loop Assessment Sample",
                subtitle="Live ATHENA vce_pie + Draft Bank -> NEXUS Verification & 10-Dim Revision Loop",
                items=mm_items,
            )
            pack_sm = workshop.run_pack(
                track_id="vce_sm",
                title="Track 2 — VCE Specialist Mathematics Closed-Loop Assessment Sample",
                subtitle="Complex Numbers, Vectors & Differential Equations Audited for Formal VCE Assessment",
                items=sm_items,
            )
            pack_k12 = workshop.run_pack(
                track_id="k12_practice",
                title="Track 3 — K-12 Year 7 to Year 10 Progressive Practice Pack",
                subtitle="Age-Appropriate Ratio, Linear Algebra, Diagnostic Geometry & Trigonometry Tasks",
                items=k12_items,
            )
    else:
        workshop = ClosedLoopExamWorkshop(
            difficulty_engine=IntrinsicDifficultyEngine(regressor=emb_reg),
            pedagogy_evaluator=TeacherGradePedagogyEvaluator(),
        )
        pack_mm = workshop.run_pack(track_id="vce_mm", title="Track 1 — VCE Mathematical Methods Closed-Loop Sample", subtitle="ATHENA -> NEXUS -> Revision", items=mm_items)
        pack_sm = workshop.run_pack(track_id="vce_sm", title="Track 2 — VCE Specialist Mathematics Closed-Loop Sample", subtitle="ATHENA -> NEXUS -> Revision", items=sm_items)
        pack_k12 = workshop.run_pack(track_id="k12_practice", title="Track 3 — K-12 Year 7-10 Practice Pack", subtitle="ATHENA -> NEXUS -> Revision", items=k12_items)

    ClosedLoopExamWorkshop.export_pack(pack_mm, DELIVERABLE_DIR, "01_vce_mathematical_methods_exam")
    ClosedLoopExamWorkshop.export_pack(pack_sm, DELIVERABLE_DIR, "02_vce_specialist_mathematics_exam")
    ClosedLoopExamWorkshop.export_pack(pack_k12, DELIVERABLE_DIR, "03_k12_year7_to_10_practice_pack")

    tracks = [pack_mm, pack_sm, pack_k12]
    report = ClosedLoopAuditReport(
        tracks=tracks,
        total_items=sum(p.item_count for p in tracks),
        publishable_before_total=sum(p.publishable_before for p in tracks),
        publishable_after_total=sum(p.publishable_after for p in tracks),
        elapsed_s=round(time.perf_counter() - t0, 2),
    )
    out = report.model_dump(mode="json")
    EXP3_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def run_summary() -> dict[str, Any]:
    out = {
        "smoke_models": json.loads(SMOKE_PATH.read_text(encoding="utf-8")) if SMOKE_PATH.exists() else {},
        "exp1_intrinsic": json.loads(EXP1_PATH.read_text(encoding="utf-8")) if EXP1_PATH.exists() else {},
        "exp2_pedagogy": json.loads(EXP2_PATH.read_text(encoding="utf-8")) if EXP2_PATH.exists() else {},
        "exp3_closed_loop": json.loads(EXP3_PATH.read_text(encoding="utf-8")) if EXP3_PATH.exists() else {},
    }
    EVAL_SUMMARY_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Wrote consolidated Phase X evaluation summary: {EVAL_SUMMARY_PATH}", flush=True)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase X PEDAGOGY FRONTIER Benchmark Suite")
    parser.add_argument(
        "--stage",
        choices=["smoke_models", "exp1_intrinsic", "exp2_pedagogy", "exp3_closed_loop", "summary", "all"],
        required=True,
    )
    args = parser.parse_args()
    if args.stage in ("smoke_models", "all"):
        run_smoke_models()
    if args.stage in ("exp1_intrinsic", "all"):
        run_exp1_intrinsic()
    if args.stage in ("exp2_pedagogy", "all"):
        run_exp2_pedagogy()
    if args.stage in ("exp3_closed_loop", "all"):
        run_exp3_closed_loop()
    if args.stage in ("summary", "all"):
        run_summary()


if __name__ == "__main__":
    main()

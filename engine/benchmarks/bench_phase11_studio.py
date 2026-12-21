"""Phase XI: Autonomous Multi-Model Exam Studio Benchmark, PDF Publication & Independent Batch Audit."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ENGINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ENGINE_ROOT.parent
SRC_ROOT = ENGINE_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(ENGINE_ROOT / "benchmarks") not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT / "benchmarks"))

from bench_phase10_frontier import _eval_metrics, _load_all_289_dev_items  # noqa: E402

from mie.data.schemas import Subject  # noqa: E402
from mie.frontier.intrinsic_difficulty import (  # noqa: E402
    extract_intrinsic_content_features,
)
from mie.studio import (  # noqa: E402
    DEFAULT_SUBJECT_IRT_PATH,
    DEFAULT_VCAA_STANDARDS_PATH,
    EXAM_STUDIO_SPECS,
    AutonomousExamResult,
    AutonomousExamStudio,
    MultiModelSpecialistScheduler,
    SubjectSpecificIRTCalibrator,
    compute_vcaa_standards_from_dev_bank,
    publish_separated_exam_pdfs,
)

APEX3_DEV_DIR = Path(r"D:\workshop\vce-bank\apex3-dev")
EMB_CACHE_PATH = ENGINE_ROOT / "tmp-bench" / "frontier_checkpoints" / "embeddings_289.npz"
CKPT_DIR = ENGINE_ROOT / "tmp-bench" / "studio_checkpoints"
DELIV_DIR = REPO_ROOT / "docs" / "deliverables" / "phase11_autonomous_exams"

EXP1_PATH = CKPT_DIR / "exp1_subject_calibration.json"
EXP2_EXAMS_PATH = CKPT_DIR / "exp2_autonomous_exams.json"
EXP3_INDEP_PATH = CKPT_DIR / "exp3_independent_random_batch.json"
EVAL_SUMMARY_PATH = CKPT_DIR / "phase11_studio_eval.json"

EXAM_ORDER = (
    ("vce_mm_exam1", "01_vce_mm_exam1_techfree"),
    ("vce_mm_exam2", "02_vce_mm_exam2_cas"),
    ("vce_sm_comprehensive", "03_vce_sm_comprehensive"),
    ("k12_year7", "04_k12_year7_practice"),
    ("k12_year9", "05_k12_year9_practice"),
    ("k12_year10", "06_k12_year10_practice"),
)


def _load_bank_embeddings() -> tuple[list[str], np.ndarray]:
    npz = np.load(EMB_CACHE_PATH, allow_pickle=False)
    ids = [str(x) for x in npz["problem_ids"].tolist()]
    E = np.array(npz["embeddings"], dtype=np.float64)
    norms = np.linalg.norm(E, axis=1, keepdims=True)
    norms[norms < 1e-9] = 1.0
    return ids, E / norms


def run_calibrate_subjects() -> dict[str, Any]:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    standards = compute_vcaa_standards_from_dev_bank(APEX3_DEV_DIR, save_path=DEFAULT_VCAA_STANDARDS_PATH)

    items = _load_all_289_dev_items()
    train_idx = [i for i, it in enumerate(items) if it["year"] < 2025]
    test_idx = [i for i, it in enumerate(items) if it["year"] >= 2025]
    train_items = [items[i] for i in train_idx]
    test_items = [items[i] for i in test_idx]

    emb_ids, E_norm = _load_bank_embeddings()
    assert emb_ids == [it["problem_id"] for it in items], "Embedding cache IDs mismatch Dev bank!"
    X_all = np.vstack([extract_intrinsic_content_features(it["problem"])[0] for it in items])

    cal = SubjectSpecificIRTCalibrator().fit(
        train_items,
        X_all[train_idx],
        E_norm[train_idx],
        provenance={"train_years": "2023-2024", "n_train": len(train_items), "note": "Strictly excludes 2025 100Q holdout"},
    )
    DEFAULT_SUBJECT_IRT_PATH.write_text(json.dumps(cal.to_dict(), indent=2), encoding="utf-8")

    pooled_preds: list[float] = []
    subj_preds: list[float] = []
    y_true: list[float] = []
    pooled_only = cal.pooled
    from mie.sophia.psychometrics import logit_to_facility

    for j in test_idx:
        it = items[j]
        y_true.append(float(it["true_facility"]))
        bp, _ = pooled_only.predict_logit(X_all[j], E_norm[j])
        pooled_preds.append(round(logit_to_facility(bp), 4))
        sp_out = cal.predict(it["problem"], E_norm[j], grade_level=f"VCE Year 12 {it['subject']}")
        subj_preds.append(float(sp_out["predicted_facility"]))

    by_subject_cmp: dict[str, Any] = {}
    for s_name in (Subject.GENERAL_MATHEMATICS.value, Subject.MATHEMATICAL_METHODS.value, Subject.SPECIALIST_MATHEMATICS.value):
        sub_m = [k for k, j in enumerate(test_idx) if items[j]["subject"] == s_name]
        if sub_m:
            yt_s = [y_true[k] for k in sub_m]
            by_subject_cmp[s_name] = {
                "n": len(sub_m),
                "phase10_pooled_emb_irt": _eval_metrics(yt_s, [pooled_preds[k] for k in sub_m], bootstrap=True),
                "phase11_subject_specific_irt": _eval_metrics(yt_s, [subj_preds[k] for k in sub_m], bootstrap=True),
            }

    out = {
        "vcaa_standards": standards,
        "train_items": len(train_items),
        "test_items": len(test_items),
        "all_100": {
            "phase10_pooled_emb_irt": _eval_metrics(y_true, pooled_preds, bootstrap=True),
            "phase11_subject_specific_irt": _eval_metrics(y_true, subj_preds, bootstrap=True),
        },
        "by_subject_100q": by_subject_cmp,
    }
    EXP1_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"EXP1 Subject-Specific Calibration: All100 pooled={out['all_100']['phase10_pooled_emb_irt']['spearman_rho']} -> subj={out['all_100']['phase11_subject_specific_irt']['spearman_rho']}", flush=True)
    return out


def _make_studio() -> AutonomousExamStudio:
    bank_ids, E_norm = _load_bank_embeddings()
    sched = MultiModelSpecialistScheduler(bank_embeddings=E_norm, bank_ids=bank_ids)
    return AutonomousExamStudio(scheduler=sched, max_revisions=2)


def run_generate_exams(*, tracks_filter: list[str] | None = None) -> dict[str, Any]:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    DELIV_DIR.mkdir(parents=True, exist_ok=True)
    studio = _make_studio()
    results_summary: list[dict[str, Any]] = []

    for seed_off, (track_id, out_stem) in enumerate(EXAM_ORDER):
        if tracks_filter and track_id not in tracks_filter:
            continue
        ckpt_f = CKPT_DIR / f"exam_{track_id}.json"
        spec = EXAM_STUDIO_SPECS[track_id]
        if ckpt_f.exists():
            res = AutonomousExamResult.model_validate(json.loads(ckpt_f.read_text(encoding="utf-8")))
            print(f"Loaded cached autonomous exam `{track_id}` from {ckpt_f.name}", flush=True)
        else:
            print(f"=== AUTONOMOUS STUDIO: Generating `{track_id}` ({len(spec.slots)} slots, {spec.target_total_marks}m) ===", flush=True)
            res = studio.build_exam(spec, seed=20261200 + seed_off * 100)
            ckpt_f.write_text(res.model_dump_json(indent=2), encoding="utf-8")
            m = res.metrics
            print(
                f"  DONE `{track_id}` in {m.wall_elapsed_s}s: publishable {m.publishable_before}->{m.publishable_after}/{m.total_items} | "
                f"verified {m.independently_verified_before}->{m.independently_verified_after}/{m.total_items} | score {m.mean_score_before:.2f}->{m.mean_score_after:.2f}",
                flush=True,
            )
        paths = publish_separated_exam_pdfs(spec, res, DELIV_DIR, out_stem)
        results_summary.append(
            {
                "track_id": track_id,
                "stem": out_stem,
                "metrics": res.metrics.model_dump(mode="json"),
                "published_files": paths,
            }
        )

    out = {"exams": results_summary}
    EXP2_EXAMS_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def run_independent_batch() -> dict[str, Any]:
    """Unfiltered 24-item fresh random-seed audit across all 6 tracks (4 random seeds per track)."""
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    if EXP3_INDEP_PATH.exists():
        print(f"Loaded cached Exp 3 independent batch: {EXP3_INDEP_PATH}", flush=True)
        return json.loads(EXP3_INDEP_PATH.read_text(encoding="utf-8"))

    studio = _make_studio()
    t0 = time.perf_counter()
    track_reports: list[dict[str, Any]] = []
    all_traces: list[Any] = []

    for t_idx, (track_id, _) in enumerate(EXAM_ORDER):
        spec = EXAM_STUDIO_SPECS[track_id]
        # Deterministic stratified selection across E/M/H + visual slots with brand-new random seed!
        picked = [
            spec.slots[0],
            spec.slots[min(2, len(spec.slots) - 1)],
            spec.slots[min(5, len(spec.slots) - 1)],
            spec.slots[-1],
        ]
        # Deduplicate while keeping order if a small spec overlaps
        seen_ids: set[str] = set()
        slots_sub = []
        for sl in picked:
            if sl.slot_id not in seen_ids:
                seen_ids.add(sl.slot_id)
                slots_sub.append(sl)

        fresh_seed = 900100 + t_idx * 100
        res = studio.build_exam(spec, seed=fresh_seed, slots_subset=slots_sub)
        track_reports.append({"track_id": track_id, "seed": fresh_seed, "metrics": res.metrics.model_dump(mode="json")})
        all_traces.extend(res.items)

    n = max(1, len(all_traces))
    pub_b = sum(1 for tr in all_traces if tr.before_ped_verdict == "publishable")
    pub_a = sum(1 for tr in all_traces if tr.after_ped_verdict == "publishable")
    ver_b = sum(1 for tr in all_traces if tr.before_math_status == "independently_verified")
    ver_a = sum(1 for tr in all_traces if tr.after_math_status == "independently_verified")
    rev_att = sum(1 for tr in all_traces if tr.revision_count > 0)
    rev_rec = sum(1 for tr in all_traces if tr.revision_count > 0 and tr.after_ped_verdict == "publishable" and tr.after_math_status == "independently_verified")
    orig_ok = sum(1 for tr in all_traces if tr.originality_ok)
    e_cnt = sum(1 for tr in all_traces if tr.after_difficulty_3class == "easy")
    m_cnt = sum(1 for tr in all_traces if tr.after_difficulty_3class == "medium")
    h_cnt = sum(1 for tr in all_traces if tr.after_difficulty_3class == "hard")

    summary = {
        "seed_base": 900100,
        "total_items": len(all_traces),
        "first_pass_publishable": pub_b,
        "first_pass_publishable_rate": round(pub_b / n, 4),
        "final_publishable": pub_a,
        "final_publishable_rate": round(pub_a / n, 4),
        "first_pass_independently_verified": ver_b,
        "final_independently_verified": ver_a,
        "final_independently_verified_rate": round(ver_a / n, 4),
        "revision_attempted": rev_att,
        "revision_recovered": rev_rec,
        "revision_recovery_rate": round(rev_rec / max(1, rev_att), 4),
        "originality_pass_count": orig_ok,
        "mean_max_dev_cosine": round(sum(tr.max_dev_cosine_sim for tr in all_traces) / n, 4),
        "mean_score_before": round(sum(tr.before_score for tr in all_traces) / n, 3),
        "mean_score_after": round(sum(tr.after_score for tr in all_traces) / n, 3),
        "difficulty_distribution": {"easy": e_cnt, "medium": m_cnt, "hard": h_cnt},
        "wall_elapsed_s": round(time.perf_counter() - t0, 2),
        "sec_per_item": round((time.perf_counter() - t0) / n, 2),
        "by_track": track_reports,
        "items": [
            {
                "slot_id": tr.slot_id,
                "origin": tr.origin,
                "before_math": tr.before_math_status,
                "after_math": tr.after_math_status,
                "before_ped": tr.before_ped_verdict,
                "after_ped": tr.after_ped_verdict,
                "before_score": tr.before_score,
                "after_score": tr.after_score,
                "after_facility": tr.after_facility,
                "after_3class": tr.after_difficulty_3class,
                "after_tier": tr.after_tier,
                "max_cos": tr.max_dev_cosine_sim,
                "revs": tr.revision_count,
                "after_defects": tr.after_defects,
            }
            for tr in all_traces
        ],
    }
    EXP3_INDEP_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"EXP3 24Q Independent Batch: first_pass={pub_b}/{len(all_traces)} -> final={pub_a}/{len(all_traces)}, "
        f"indep_verified={ver_b}->{ver_a}/{len(all_traces)}, orig={orig_ok}/{len(all_traces)}",
        flush=True,
    )
    return summary


def run_summary() -> dict[str, Any]:
    pdf_audit: list[dict[str, Any]] = []
    if DELIV_DIR.exists():
        for pdf in sorted(DELIV_DIR.glob("*.pdf")):
            hdr = pdf.read_bytes()[:8]
            pdf_audit.append({"file": pdf.name, "bytes": pdf.stat().st_size, "valid_pdf_header": hdr.startswith(b"%PDF-")})

    out = {
        "exp1_subject_calibration": json.loads(EXP1_PATH.read_text(encoding="utf-8")) if EXP1_PATH.exists() else {},
        "exp2_autonomous_exams": json.loads(EXP2_EXAMS_PATH.read_text(encoding="utf-8")) if EXP2_EXAMS_PATH.exists() else {},
        "exp3_independent_random_batch": json.loads(EXP3_INDEP_PATH.read_text(encoding="utf-8")) if EXP3_INDEP_PATH.exists() else {},
        "pdf_deliverable_verification": pdf_audit,
    }
    EVAL_SUMMARY_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Wrote consolidated Phase XI Studio evaluation: {EVAL_SUMMARY_PATH}", flush=True)
    return out


def _query_gpu_temp_c() -> int | None:
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=4.0,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return int(float(proc.stdout.strip().splitlines()[0].strip()))
    except Exception:
        pass
    return None


def _apply_perf_cap(cap_pct: int = 85) -> None:
    """Cap CPU affinity/priority and GPU duty-cycle/thermal pacing to <= `cap_pct`% on Windows."""
    pct = max(30, min(100, int(cap_pct)))
    if pct >= 100:
        return
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"

    n_cores = os.cpu_count() or 1
    keep_cores = max(1, int(n_cores * (pct / 100.0)))
    # On Windows, pin affinity to `keep_cores` and set BelowNormal priority (inherited by llama-server)
    if sys.platform == "win32":
        try:
            k32 = ctypes.windll.kernel32
            proc = k32.GetCurrentProcess()
            k32.SetPriorityClass(proc, 0x00004000)  # BELOW_NORMAL_PRIORITY_CLASS
            mask = (1 << keep_cores) - 1
            k32.SetProcessAffinityMask(proc, ctypes.c_size_t(mask))
        except Exception:
            pass

    from mie.prometheus.runtime import LocalFoundationClient

    orig_chat = LocalFoundationClient.chat
    duty_ratio = (100.0 - pct) / float(pct)

    def _paced_chat(self: Any, *args: Any, **kwargs: Any) -> Any:
        t_start = time.monotonic()
        res = orig_chat(self, *args, **kwargs)
        elapsed = time.monotonic() - t_start
        sleep_s = min(8.0, max(0.25, elapsed * duty_ratio))
        time.sleep(sleep_s)
        temp_c = _query_gpu_temp_c()
        if temp_c is not None and temp_c >= 79:
            cool_start = time.monotonic()
            while time.monotonic() - cool_start < 45.0:
                time.sleep(5.0)
                t_now = _query_gpu_temp_c()
                if t_now is None or t_now <= 74:
                    break
        return res

    LocalFoundationClient.chat = _paced_chat  # type: ignore[method-assign]

    # Desktop-aware GPU guard: still yields on any busy GPU (util > 40%), but does not stall on ~3 GB desktop VRAM
    import mie.studio.scheduler as _sched_mod

    _orig_wait = _sched_mod.wait_for_gpu_vram

    def _desktop_aware_wait(
        min_free_mib: int = 4000,
        *,
        max_util_pct: int = 40,
        poll_interval_s: float = 30.0,
        max_wait_s: float = 7200.0,
    ) -> int | None:
        return _orig_wait(
            min(min_free_mib, 4000),
            max_util_pct=max_util_pct,
            poll_interval_s=poll_interval_s,
            max_wait_s=max_wait_s,
        )

    _sched_mod.wait_for_gpu_vram = _desktop_aware_wait
    print(f"[PERF-CAP] Active cap={pct}% | CPU affinity={keep_cores}/{n_cores} cores (BelowNormal) | GPU duty-cycle pacing + 79C thermal guard | desktop VRAM floor=4000 MiB (util<=40%)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase XI Autonomous Multi-Model Exam Studio")
    parser.add_argument(
        "--stage",
        choices=["calibrate_subjects", "generate_exams", "independent_batch", "summary", "all"],
        required=True,
    )
    parser.add_argument("--tracks", nargs="*", default=None)
    parser.add_argument("--perf-cap", type=int, default=85, help="CPU/GPU performance cap percentage (default: 85)")
    args = parser.parse_args()
    if args.stage in ("generate_exams", "independent_batch", "all"):
        _apply_perf_cap(args.perf_cap)
    if args.stage in ("calibrate_subjects", "all"):
        run_calibrate_subjects()
    if args.stage in ("generate_exams", "all"):
        run_generate_exams(tracks_filter=args.tracks)
    if args.stage in ("independent_batch", "all"):
        run_independent_batch()
    if args.stage in ("summary", "all"):
        run_summary()


if __name__ == "__main__":
    main()

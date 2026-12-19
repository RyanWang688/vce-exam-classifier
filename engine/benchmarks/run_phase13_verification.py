"""Phase XIII: Independent Student-Facing Verification, Composable Construction & TITAN→NEXUS→ATHENA Runner."""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
ENGINE_SRC = ROOT / "engine" / "src"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))

from mie.synthesis import (  # noqa: E402
    SynthesizedPlot,
    fit_honest_difficulty_model,
    load_titan_mm_priors,
    publish_via_athena_pdf,
    synthesize_composable_suite,
    synthesize_mm_exam1,
    synthesize_mm_exam2,
    verify_student_question,
)


def apply_perf_cap(cap_pct: int = 85) -> dict[str, Any]:
    """Apply BelowNormal priority and logical-CPU affinity cap with proper 64-bit Win32 handle typing."""
    total_cpus = os.cpu_count() or 1
    max_cpus = max(1, int(total_cpus * (cap_pct / 100.0)))
    affinity_applied = False
    priority_applied = False

    if os.name == "nt":
        try:
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            k32.SetPriorityClass.restype = ctypes.c_int
            k32.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            k32.SetProcessAffinityMask.restype = ctypes.c_int
            handle = k32.GetCurrentProcess()
            BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
            priority_applied = bool(k32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS))
            mask = (1 << max_cpus) - 1
            affinity_applied = bool(k32.SetProcessAffinityMask(handle, mask))
        except Exception:
            pass

    return {
        "cap_pct": cap_pct,
        "total_logical_cpus": total_cpus,
        "allowed_logical_cpus": max_cpus,
        "instantaneous_max_share_pct": round(100.0 * max_cpus / total_cpus, 2),
        "single_threaded_share_pct": round(100.0 / total_cpus, 2),
        "priority_below_normal": priority_applied,
        "affinity_applied": affinity_applied,
        "gpu_usage_pct": 0.0,
    }


def _run_adversarial_verifier_tests() -> dict[str, Any]:
    """Prove the independent verifier reliably catches all 3 known defect classes."""
    # Defect 1: Old MM2-B2 int() truncation bug (L=12 -> exact 13.5, stem says 13)
    bad_b2 = verify_student_question(
        question_id="ADV-MM2-B2",
        context="A farmer builds a rectangular enclosure against a straight stone wall using 12 m of fencing for the remaining three sides (Figure 1).",
        conditions=("Two sides perpendicular to the wall each have length x m.",),
        part_texts=(
            "Express the length parallel to the wall in terms of x, and show A(x) = 12x − 2x².",
            "State the practical domain of A(x).",
            "Use calculus to find the value of x that maximises the area.",
            "Calculate the maximum possible enclosed area.",
            "Find the values of x for which the area is at least 13 m².",
        ),
        answer_texts=("12*x - 2*x²", "0 < x < 6", "3 m", "18 m²", "3/2 ≤ x ≤ 9/2"),
    )
    # Defect 2: Old MM2-A18 impossible sample proportion (n=100, p̂=2/3)
    bad_a18 = verify_student_question(
        question_id="ADV-MM2-A18",
        context="A random sample of size n = 100 gives sample proportion p̂ = 2/3.",
        conditions=(),
        part_texts=("The standard error √(p̂(1 − p̂)/n) is:",),
        answer_texts=("√2/30",),
        options=("√2/30", "1/450", "√6/30", "√2/15", "√2/60"),
        key="A",
    )
    # Defect 3: Mismatched plot (stem says f(x)=x², plot draws x²+5)
    bad_plot = verify_student_question(
        question_id="ADV-STALE-PLOT",
        context="Consider the function f(x) = x².",
        conditions=(),
        part_texts=("Evaluate f(2).",),
        answer_texts=("4",),
        plot=SynthesizedPlot(x_label="x", y_label="f(x)", x_ticks=(-2, 0, 2), y_ticks=(0, 5, 10),
                             traces=(((0.0, 5.0), (1.0, 6.0), (2.0, 9.0)),)),
    )
    return {
        "caught_mm2_b2_truncation": bad_b2.overall_status == "failed",
        "mm2_b2_reason": bad_b2.failed_checks[0].detail if bad_b2.failed_checks else "",
        "caught_mm2_a18_impossible_count": bad_a18.overall_status == "failed",
        "mm2_a18_reason": bad_a18.failed_checks[0].detail if bad_a18.failed_checks else "",
        "caught_stale_plot": bad_plot.overall_status == "failed",
        "stale_plot_reason": bad_plot.failed_checks[0].detail if bad_plot.failed_checks else "",
    }


def main() -> int:
    t_start = time.perf_counter()
    perf = apply_perf_cap(85)
    print(f"[perf] cap={perf['cap_pct']}% allowed={perf['allowed_logical_cpus']}/{perf['total_logical_cpus']} "
          f"priority_ok={perf['priority_below_normal']} affinity_ok={perf['affinity_applied']} gpu=0%")

    # 1. Adversarial proof of independent verifier
    adv = _run_adversarial_verifier_tests()
    print(f"[adv] caught B2={adv['caught_mm2_b2_truncation']} A18={adv['caught_mm2_a18_impossible_count']} "
          f"plot={adv['caught_stale_plot']}")
    if not all((adv["caught_mm2_b2_truncation"], adv["caught_mm2_a18_impossible_count"], adv["caught_stale_plot"])):
        print("[FAIL] Adversarial verifier check missed a defect!", file=sys.stderr)
        return 1

    # 2. Load real TITAN authorized Dev corpus priors & fit honest LOOCV difficulty model
    priors = load_titan_mm_priors()
    diff_model = fit_honest_difficulty_model(priors)
    print(f"[TITAN priors] papers={priors.mm_papers} q={priors.mm_questions} emp_fac={priors.mm_empirical_facility_items} "
          f"mean={priors.facility_mean} std={priors.facility_std} fig_rate={priors.figure_rate}")
    print(f"[diff model] n={diff_model.n_items} LOOCV r={diff_model.cv_pearson_r} "
          f"MAE={diff_model.cv_mae} (mean baseline MAE={diff_model.baseline_mean_mae})")

    # 3. Fixed MM Exam 1 & Exam 2 — 10-seed independent student-facing audit
    seeds = [1001 + i * 73 for i in range(10)]
    mm_status: Counter[str] = Counter()
    mm_failures: list[str] = []
    mm_pred_diff: Counter[str] = Counter()
    mm_target_diff: Counter[str] = Counter()
    for s in seeds:
        for label, exam in (("MM1", synthesize_mm_exam1(seed=s)), ("MM2", synthesize_mm_exam2(seed=s))):
            for q in exam.all_questions:
                audit = verify_student_question(
                    question_id=q.question_id,
                    context=q.context,
                    conditions=q.conditions,
                    part_texts=tuple(p.text for p in q.parts),
                    answer_texts=tuple(m.answer_text for m in q.teacher),
                    options=q.options,
                    key=q.key,
                    plot=q.plot,
                )
                mm_status[audit.overall_status] += 1
                if audit.overall_status == "failed":
                    mm_failures.append(f"{label}[{s}]:{q.question_id}: " + "; ".join(c.detail for c in audit.failed_checks))
                stem_full = q.context + " " + " ".join(q.conditions) + " " + " ".join(p.text for p in q.parts)
                _, pred_cls = diff_model.predict(
                    stem_full, marks=q.marks, has_plot=q.plot is not None,
                    is_mc=bool(q.options), sub_part_count=len(q.parts),
                )
                mm_pred_diff[pred_cls] += 1
                mm_target_diff[q.difficulty_3class] += 1
    print(f"[MM 10-seed independent] status={dict(mm_status)} failures={len(mm_failures)}")
    print(f"[MM difficulty] target_intent={dict(mm_target_diff)} vs predicted_model={dict(mm_pred_diff)}")

    # 4. Composable construction suite — 10 seeds (260 questions, 26 distinct structural families!)
    comp_status: Counter[str] = Counter()
    comp_families: set[str] = set()
    comp_subjects: Counter[str] = Counter()
    comp_failures: list[str] = []
    comp_pred_diff: Counter[str] = Counter()
    for s in seeds:
        suite = synthesize_composable_suite(seed=s)
        for q in suite:
            comp_families.add(str(q.metadata.get("family_signature", q.question_id)))
            comp_subjects[q.subject] += 1
            audit = verify_student_question(
                question_id=q.question_id,
                context=q.context,
                conditions=q.conditions,
                part_texts=tuple(p.text for p in q.parts),
                answer_texts=tuple(m.answer_text for m in q.teacher),
                options=q.options,
                key=q.key,
                plot=q.plot,
            )
            comp_status[audit.overall_status] += 1
            if audit.overall_status == "failed":
                comp_failures.append(f"[{s}]:{q.question_id}: " + "; ".join(c.detail for c in audit.failed_checks))
            stem_full = q.context + " " + " ".join(p.text for p in q.parts)
            _, pred_cls = diff_model.predict(
                stem_full, marks=q.marks, has_plot=q.plot is not None,
                is_mc=False, sub_part_count=len(q.parts),
            )
            comp_pred_diff[pred_cls] += 1
    print(f"[composable 10-seed] Q={sum(comp_status.values())} distinct_families={len(comp_families)} "
          f"status={dict(comp_status)} failures={len(comp_failures)}")

    # 5. Publish clean verified MM1 + MM2 via ATHENA native PDF publisher (protected by independent verifier gate!)
    out_dir = ROOT / "docs" / "deliverables" / "phase13_verified_exams"
    out_dir.mkdir(parents=True, exist_ok=True)
    mm1_pub = publish_via_athena_pdf(synthesize_mm_exam1(seed=20261219), out_dir, "01_vce_mm_exam1_verified")
    mm2_pub = publish_via_athena_pdf(synthesize_mm_exam2(seed=20261219), out_dir, "02_vce_mm_exam2_verified")
    print(f"[PDF MM1] student={mm1_pub['student_pdf']['pages']}p teacher={mm1_pub['teacher_pdf']['pages']}p leaks={mm1_pub['student_leaks']}")
    print(f"[PDF MM2] student={mm2_pub['student_pdf']['pages']}p teacher={mm2_pub['teacher_pdf']['pages']}p leaks={mm2_pub['student_leaks']}")

    elapsed = time.perf_counter() - t_start
    report = {
        "phase": "XIII",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "production_status": "HOLD",
        "perf_cap": perf,
        "elapsed_seconds": round(elapsed, 3),
        "adversarial_verifier_tests": adv,
        "titan_dev_priors": {
            "mm_papers": priors.mm_papers,
            "mm_questions": priors.mm_questions,
            "mm_empirical_facility_items": priors.mm_empirical_facility_items,
            "facility_mean": priors.facility_mean,
            "facility_std": priors.facility_std,
            "facility_quartiles": list(priors.facility_quartiles),
            "figure_rate": priors.figure_rate,
            "marks_mean": priors.marks_mean,
            "section_counts": priors.section_counts,
            "area_counts": priors.area_counts,
        },
        "independent_difficulty_model": {
            "method": "Pure-Python Ridge regression (lam=8.0) on observable student-text features",
            "n_empirical_items": diff_model.n_items,
            "loocv_pearson_r": diff_model.cv_pearson_r,
            "loocv_mae": diff_model.cv_mae,
            "baseline_mean_mae": diff_model.baseline_mean_mae,
            "honest_note": "n=67 authorized MM Dev items only; treat as weak directional prior, NOT calibrated psychometric IRT.",
        },
        "mm_10seed_independent_audit": {
            "seeds": seeds,
            "total_questions": sum(mm_status.values()),
            "status_counts": dict(mm_status),
            "failures": mm_failures,
            "target_difficulty_intent": dict(mm_target_diff),
            "predicted_difficulty_model": dict(mm_pred_diff),
        },
        "composable_10seed_audit": {
            "total_questions": sum(comp_status.values()),
            "distinct_structural_families": len(comp_families),
            "sorted_families": sorted(comp_families),
            "by_subject": dict(comp_subjects),
            "status_counts": dict(comp_status),
            "failures": comp_failures,
            "predicted_difficulty_model": dict(comp_pred_diff),
        },
        "delivered_pdfs": {
            "mm_exam1": mm1_pub,
            "mm_exam2": mm2_pub,
        },
    }
    eval_path = ROOT / "engine" / "tmp-bench" / "phase13_verification_eval.json"
    eval_path.parent.mkdir(parents=True, exist_ok=True)
    eval_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[saved] {eval_path} ({elapsed:.2f}s)")

    if mm_failures or comp_failures:
        print(f"[FAIL] mm_failures={mm_failures[:5]} comp_failures={comp_failures[:5]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

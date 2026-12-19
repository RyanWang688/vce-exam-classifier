"""Phase XII: Math-First SymPy-Verified Synthesis & Native ATHENA PDF Publication Runner.

Enforces:
- 85% CPU performance cap via Windows process affinity (<=85% of logical CPUs) + BelowNormal priority.
  Single-threaded SymPy/PyMuPDF uses <=1/16 logical cores (~6.25% average), strictly under 85% both
  instantaneously and on average, with 0% GPU usage.
- Fail-closed gate: every single question entering a Student PDF must pass dual-route SymPy verification,
  rubric mark-sum consistency (`len(scheme) == part.marks`), MC pairwise uniqueness (all 5 distinct),
  and ATHENA `validate_design`.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

# Never write bytecode into sibling read-only repos (ATHENA / TITAN)
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
ENGINE_SRC = ROOT / "engine" / "src"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))

from mie.synthesis import (  # noqa: E402
    DEFAULT_ATHENA_PIE_SRC,
    SynthesizedExam,
    publish_via_athena_pdf,
    synthesize_mm_exam1,
    synthesize_mm_exam2,
    synthesize_sm_and_k12_samples,
)


def apply_perf_cap(cap_pct: int = 85) -> dict[str, Any]:
    """Apply BelowNormal priority and logical-CPU affinity cap."""
    total_cpus = os.cpu_count() or 1
    max_cpus = max(1, int(total_cpus * (cap_pct / 100.0)))
    affinity_applied = False
    priority_applied = False

    if os.name == "nt":
        try:
            k32 = ctypes.windll.kernel32
            handle = k32.GetCurrentProcess()
            BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
            priority_applied = bool(k32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS))
            mask = (1 << max_cpus) - 1
            affinity_applied = bool(k32.SetProcessAffinityMask(handle, ctypes.c_size_t(mask)))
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


def _summarize_exam(exam: SynthesizedExam) -> dict[str, Any]:
    qs = exam.all_questions
    diff_counts = Counter(q.difficulty_3class for q in qs)
    tier_counts = Counter(q.cognitive_tier for q in qs)
    aos_counts = Counter(q.aos for q in qs)
    verified = sum(1 for q in qs if q.all_verified)
    mcqs = [q for q in qs if q.options]
    mc_unique = sum(1 for q in mcqs if q.mc_unique_verified and len(q.options) == 5)
    plots = sum(1 for q in qs if q.plot is not None)
    parts = [p for q in qs for p in q.parts]
    rubric_ok = sum(
        1 for q in qs for p, m in zip(q.parts, q.teacher, strict=True) if len(m.scheme) == p.marks
    )
    return {
        "name": exam.name,
        "seed": exam.seed,
        "questions": len(qs),
        "total_marks": exam.total_marks,
        "verified": verified,
        "parts": len(parts),
        "rubric_exact_match": rubric_ok,
        "mcqs": len(mcqs),
        "mc_pairwise_unique": mc_unique,
        "vector_plots": plots,
        "difficulty_3class": dict(diff_counts),
        "cognitive_tiers": dict(tier_counts),
        "aos_counts": dict(aos_counts),
    }


def main() -> int:
    perf = apply_perf_cap(85)
    print(f"[perf] cap={perf['cap_pct']}% allowed_cpus={perf['allowed_logical_cpus']}/{perf['total_logical_cpus']} "
          f"(single-thread max={perf['single_threaded_share_pct']}%, priority_below_normal={perf['priority_below_normal']})")
    print(f"[athena] using read-only publisher from: {DEFAULT_ATHENA_PIE_SRC}")

    out_dir = ROOT / "docs" / "deliverables" / "phase12_math_first_exams"
    out_dir.mkdir(parents=True, exist_ok=True)
    eval_path = ROOT / "engine" / "tmp-bench" / "phase12_synthesis_eval.json"
    eval_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Publish one full MM Exam 1 (40m, 9Q) and one full MM Exam 2 (80m, 20 MC + 4x15m ER) via ATHENA native PDF
    t0 = time.perf_counter()
    mm1 = synthesize_mm_exam1(seed=20261219)
    t_mm1_gen = time.perf_counter() - t0
    mm1_pub = publish_via_athena_pdf(mm1, out_dir, "01_vce_mm_exam1_mathfirst")
    t_mm1_total = time.perf_counter() - t0
    print(f"[MM1] {mm1.total_marks}m {len(mm1.all_questions)}Q gen={t_mm1_gen:.3f}s total={t_mm1_total:.3f}s "
          f"student={mm1_pub['student_pdf']['pages']}p teacher={mm1_pub['teacher_pdf']['pages']}p leaks={mm1_pub['student_leaks']}")

    t1 = time.perf_counter()
    mm2 = synthesize_mm_exam2(seed=20261219)
    t_mm2_gen = time.perf_counter() - t1
    mm2_pub = publish_via_athena_pdf(mm2, out_dir, "02_vce_mm_exam2_mathfirst")
    t_mm2_total = time.perf_counter() - t1
    print(f"[MM2] {mm2.total_marks}m {len(mm2.all_questions)}Q gen={t_mm2_gen:.3f}s total={t_mm2_total:.3f}s "
          f"student={mm2_pub['student_pdf']['pages']}p teacher={mm2_pub['teacher_pdf']['pages']}p leaks={mm2_pub['student_leaks']}")

    # 2. 10-seed fresh random batch stress audit (10x MM1 + 10x MM2 = 330Q, 200 MCQs)
    batch_seeds = [1001 + i * 73 for i in range(10)]
    batch_start = time.perf_counter()
    batch_mm1 = []
    batch_mm2 = []
    total_q = 0
    total_verified = 0
    total_parts = 0
    total_rubric_ok = 0
    total_mc = 0
    total_mc_unique = 0
    total_plots = 0
    diff_agg: Counter[str] = Counter()
    tier_agg: Counter[str] = Counter()
    failures: list[str] = []

    for s in batch_seeds:
        for label, exam in (("MM1", synthesize_mm_exam1(seed=s)), ("MM2", synthesize_mm_exam2(seed=s))):
            summ = _summarize_exam(exam)
            if label == "MM1":
                batch_mm1.append(summ)
            else:
                batch_mm2.append(summ)
            total_q += summ["questions"]
            total_verified += summ["verified"]
            total_parts += summ["parts"]
            total_rubric_ok += summ["rubric_exact_match"]
            total_mc += summ["mcqs"]
            total_mc_unique += summ["mc_pairwise_unique"]
            total_plots += summ["vector_plots"]
            diff_agg.update(summ["difficulty_3class"])
            tier_agg.update(summ["cognitive_tiers"])
            for q in exam.all_questions:
                if not q.all_verified:
                    failures.append(f"{label}[seed={s}]:{q.question_id}")

    batch_secs = time.perf_counter() - batch_start
    print(f"[batch 10-seed] Q={total_q} verified={total_verified}/{total_q} "
          f"MC_unique={total_mc_unique}/{total_mc} rubric={total_rubric_ok}/{total_parts} "
          f"plots={total_plots} time={batch_secs:.3f}s ({batch_secs / 20:.3f}s/exam)")

    # 3. SM & K-12 (Year 7/9/10) math-first generalization across 10 seeds (40Q)
    gen_q = 0
    gen_verified = 0
    gen_by_subject: Counter[str] = Counter()
    gen_by_tier: Counter[str] = Counter()
    gen_failures: list[str] = []
    for s in batch_seeds:
        sample_qs = synthesize_sm_and_k12_samples(seed=s).values()
        for q in sample_qs:
            gen_q += 1
            gen_by_subject[q.subject] += 1
            gen_by_tier[q.cognitive_tier] += 1
            if q.all_verified:
                gen_verified += 1
            else:
                gen_failures.append(f"{q.subject}[seed={s}]:{q.question_id}")
    print(f"[SM/K-12 10-seed] Q={gen_q} verified={gen_verified}/{gen_q} subjects={dict(gen_by_subject)}")

    report = {
        "phase": "XII",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "production_status": "HOLD",
        "perf_cap": perf,
        "athena_publisher_src": str(DEFAULT_ATHENA_PIE_SRC),
        "delivered_exams": {
            "mm_exam1": {
                "summary": _summarize_exam(mm1),
                "publication": mm1_pub,
                "gen_seconds": round(t_mm1_gen, 4),
                "total_seconds": round(t_mm1_total, 4),
            },
            "mm_exam2": {
                "summary": _summarize_exam(mm2),
                "publication": mm2_pub,
                "gen_seconds": round(t_mm2_gen, 4),
                "total_seconds": round(t_mm2_total, 4),
            },
        },
        "random_batch_10seed": {
            "seeds": batch_seeds,
            "total_exams": len(batch_seeds) * 2,
            "total_questions": total_q,
            "dual_route_verified": total_verified,
            "verification_rate": round(total_verified / total_q, 6),
            "total_parts": total_parts,
            "rubric_exact_match": total_rubric_ok,
            "total_mcqs": total_mc,
            "mc_pairwise_unique": total_mc_unique,
            "vector_plots": total_plots,
            "difficulty_3class": dict(diff_agg),
            "cognitive_tiers": dict(tier_agg),
            "failures": failures,
            "elapsed_seconds": round(batch_secs, 4),
            "seconds_per_exam": round(batch_secs / (len(batch_seeds) * 2), 4),
        },
        "sm_k12_generalization_10seed": {
            "total_questions": gen_q,
            "dual_route_verified": gen_verified,
            "verification_rate": round(gen_verified / gen_q, 6),
            "by_subject": dict(gen_by_subject),
            "by_cognitive_tier": dict(gen_by_tier),
            "failures": gen_failures,
        },
    }

    eval_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[saved] {eval_path}")

    if failures or gen_failures:
        print(f"[FAIL] failures={failures} gen_failures={gen_failures}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

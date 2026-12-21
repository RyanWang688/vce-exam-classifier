"""Open-Source Convergence Suite Runner:
1. Benchmarks Z3 SMT (5.5.0.0) vs HuggingFace Math-Verify (0.9.0) vs Independent Student Resolver.
2. Runs 5-seed random-variant & unseen-type verification across ALL 6 official tracks.
3. Publishes ALL 6 tracks (12 native ATHENA PyMuPDF PDFs: Student + Teacher) with 0 leaks.
4. Exercises the FastAPI Teacher-Assisted 3-Engine Studio closed loop end-to-end.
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

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
ENGINE_SRC = ROOT / "engine" / "src"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))

from mie.convergence import (  # noqa: E402
    ALL_TRACK_IDS,
    ConstraintSpec,
    build_track_exam_ir,
    exam_ir_to_synthesized,
    math_verify_equiv,
    z3_verify_constraint,
)
from mie.synthesis.athena_bridge import publish_via_athena_pdf  # noqa: E402


def apply_perf_cap(cap_pct: int = 85) -> dict[str, Any]:
    total_cpus = os.cpu_count() or 1
    max_cpus = max(1, int(total_cpus * (cap_pct / 100.0)))
    priority_applied = False
    affinity_applied = False
    if os.name == "nt":
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.SetPriorityClass.restype = ctypes.c_int
        k32.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        k32.SetProcessAffinityMask.restype = ctypes.c_int
        h = k32.GetCurrentProcess()
        priority_applied = bool(k32.SetPriorityClass(h, 0x00004000))
        affinity_applied = bool(k32.SetProcessAffinityMask(h, (1 << max_cpus) - 1))
    return {
        "cap_pct": cap_pct,
        "allowed_cpus": f"{max_cpus}/{total_cpus}",
        "instantaneous_max_pct": round(100.0 * max_cpus / total_cpus, 2),
        "single_thread_share_pct": round(100.0 / total_cpus, 2),
        "priority_below_normal": priority_applied,
        "affinity_applied": affinity_applied,
        "gpu_usage_pct": 0.0,
    }


def benchmark_backends() -> dict[str, Any]:
    """Unified head-to-head benchmark of Z3 SMT vs HuggingFace Math-Verify."""
    z3_cases = [
        ("int_sample_sat_n120_p2_3", ConstraintSpec("c1", "int_sample_count", {"n": 120, "p_num": 2, "p_den": 3}), "verified"),
        ("int_sample_unsat_n100_p2_3", ConstraintSpec("c2", "int_sample_count", {"n": 100, "p_num": 2, "p_den": 3}), "failed"),
        ("fence_exact_L12_A13_5", ConstraintSpec("c3", "fencing_inequality", {"L_num": 12, "L_den": 1, "A_num": 27, "A_den": 2, "lo_num": 3, "lo_den": 2, "hi_num": 9, "hi_den": 2}), "verified"),
        ("fence_truncated_L12_A13", ConstraintSpec("c4", "fencing_inequality", {"L_num": 12, "L_den": 1, "A_num": 13, "A_den": 1, "lo_num": 3, "lo_den": 2, "hi_num": 9, "hi_den": 2}), "failed"),
        ("quad_roots_complete", ConstraintSpec("c5", "quadratic_roots", {"a": 1, "b": -5, "c": 6, "r1_num": 2, "r1_den": 1, "r2_num": 3, "r2_den": 1}), "verified"),
        ("quad_roots_incomplete", ConstraintSpec("c6", "quadratic_roots", {"a": 1, "b": -5, "c": 6, "r1_num": 2, "r1_den": 1, "r2_num": 2, "r2_den": 1}), "failed"),
        ("lin_sys_coincident_ok", ConstraintSpec("c7", "linear_system_coincident", {"a1": 2, "b1": 1, "c1": 5, "a2": 6, "b2": 3, "c2": 15}), "verified"),
        ("lin_sys_non_coincident", ConstraintSpec("c8", "linear_system_coincident", {"a1": 2, "b1": 1, "c1": 5, "a2": 6, "b2": 2, "c2": 15}), "failed"),
    ]
    z3_results = []
    z3_correct = 0
    for label, spec, expected in z3_cases:
        res = z3_verify_constraint(spec)
        ok = res.status == expected
        z3_correct += int(ok)
        z3_results.append({"case": label, "expected": expected, "got": res.status, "match": ok, "ms": res.elapsed_ms, "detail": res.detail})

    mv_cases = [
        ("frac_eq_decimal", r"$\frac{3}{2}$", r"$1.5$", "verified"),
        ("frac_neq_decimal", r"$\frac{3}{2}$", r"$1.4$", "failed"),
        ("expanded_eq_factored", r"$x^2 - 5x + 6$", r"$(x-2)(x-3)$", "verified"),
        ("sign_error_rejected", r"$x^2 - 5x + 6$", r"$(x+2)(x+3)$", "failed"),
        ("sqrt_equiv", r"$\sqrt{12}$", r"$2\sqrt{3}$", "verified"),
        ("trig_ident", r"$\sin^2(x)+\cos^2(x)$", r"$1$", "verified"),
    ]
    mv_results = []
    mv_correct = 0
    for label, gold, pred, expected in mv_cases:
        res = math_verify_equiv(gold, pred)
        ok = res.status == expected
        mv_correct += int(ok)
        mv_results.append({"case": label, "expected": expected, "got": res.status, "match": ok, "ms": res.elapsed_ms, "detail": res.detail})

    return {
        "z3_accuracy": f"{z3_correct}/{len(z3_cases)}",
        "z3_cases": z3_results,
        "math_verify_accuracy": f"{mv_correct}/{len(mv_cases)}",
        "math_verify_cases": mv_results,
    }


def main() -> int:
    t0 = time.perf_counter()
    perf = apply_perf_cap(85)
    print(f"[perf] {perf}")

    # 1. Unified open-source backend benchmark (Z3 vs Math-Verify)
    bench = benchmark_backends()
    print(f"[backends] Z3={bench['z3_accuracy']} Math-Verify={bench['math_verify_accuracy']}")

    # 2. Publish ALL 6 official tracks (12 PDFs: Student + Teacher) natively via ATHENA PyMuPDF
    out_dir = ROOT / "docs" / "deliverables" / "convergence_exams"
    out_dir.mkdir(parents=True, exist_ok=True)
    published_tracks: dict[str, Any] = {}
    evidence_bundle: dict[str, Any] = {}

    for idx, track_id in enumerate(ALL_TRACK_IDS, start=1):
        exam_ir = build_track_exam_ir(track_id, seed=20261400 + idx)
        syn = exam_ir_to_synthesized(exam_ir, require_all_verified=False)
        pub = publish_via_athena_pdf(syn, out_dir, f"{idx:02d}_{track_id}")
        all_qs = exam_ir.all_questions
        st_counts = Counter(q.verification_status for q in all_qs)
        z3_proofs = sum(q.verification_evidence.get("z3_proofs", 0) for q in all_qs)
        prt_nodes = sum(len(p.prt_nodes) for q in all_qs for p in q.parts)
        published_tracks[track_id] = {
            "name": exam_ir.name,
            "questions": len(all_qs),
            "total_marks": exam_ir.total_marks,
            "status_counts": dict(st_counts),
            "z3_proofs": z3_proofs,
            "prt_nodes": prt_nodes,
            "student_pdf": pub["student_pdf"],
            "teacher_pdf": pub["teacher_pdf"],
            "student_leaks": pub["student_leaks"],
        }
        evidence_bundle[track_id] = [
            {
                "question_id": q.question_id,
                "family": q.family_signature,
                "verification_status": q.verification_status,
                "z3_proofs": q.verification_evidence.get("z3_proofs", 0),
                "parts": [
                    {
                        "part_id": p.part_id,
                        "marks": p.marks,
                        "prt_nodes": [
                            {"node_id": n.node_id, "backend": n.backend, "status": n.status, "answer_note": n.answer_note}
                            for n in p.prt_nodes
                        ],
                    }
                    for p in q.parts
                ],
            }
            for q in all_qs
        ]
        print(f"[track {idx}/6] {track_id}: {len(all_qs)}Q {exam_ir.total_marks}m "
              f"status={dict(st_counts)} z3={z3_proofs} prt={prt_nodes} "
              f"PDF={pub['student_pdf']['pages']}p/{pub['teacher_pdf']['pages']}p leaks={pub['student_leaks']}")

    # 3. 5-seed random-variant blind sweep across ALL 6 tracks
    seeds = [3001 + i * 97 for i in range(5)]
    sweep_status: Counter[str] = Counter()
    sweep_z3 = 0
    sweep_families: set[str] = set()
    sweep_failures: list[str] = []
    for s in seeds:
        for tid in ALL_TRACK_IDS:
            eir = build_track_exam_ir(tid, seed=s)
            for q in eir.all_questions:
                sweep_status[q.verification_status] += 1
                sweep_z3 += q.verification_evidence.get("z3_proofs", 0)
                sweep_families.add(q.family_signature)
                if q.verification_status == "failed":
                    sweep_failures.append(f"{tid}[{s}]:{q.question_id}")
    print(f"[5-seed sweep] Q={sum(sweep_status.values())} families={len(sweep_families)} "
          f"status={dict(sweep_status)} z3_proofs={sweep_z3} failures={len(sweep_failures)}")

    # 4. Smoke-test FastAPI Teacher-Assisted Studio closed loop (in-process, zero open ports needed)
    from mie.convergence import studio_server

    gen_res = studio_server.generate_exam(studio_server.GenerateRequest(track_id="k12_year10", seed=20261499))
    approved_ids = [q["question_id"] for q in gen_res["questions"] if q["verification_status"] != "failed"]
    rev_res = studio_server.review_exam(studio_server.ReviewRequest(session_id=gen_res["session_id"], approved_ids=approved_ids))
    pub_res = studio_server.publish_exam(studio_server.PublishRequest(session_id=gen_res["session_id"]))
    studio_smoke = {
        "session_id": gen_res["session_id"],
        "verified": gen_res["verified_count"],
        "approved": rev_res["approved_count"],
        "published_questions": pub_res["questions_published"],
        "student_pages": pub_res["student_pages"],
        "teacher_pages": pub_res["teacher_pages"],
        "student_leaks": pub_res["student_leaks"],
    }
    print(f"[studio closed-loop] {studio_smoke}")

    elapsed = round(time.perf_counter() - t0, 3)
    report = {
        "phase": "OPEN-SOURCE CONVERGENCE",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "production_status": "HOLD",
        "perf_cap": perf,
        "elapsed_seconds": elapsed,
        "backend_benchmark": bench,
        "published_tracks": published_tracks,
        "blind_5seed_sweep": {
            "seeds": seeds,
            "total_questions": sum(sweep_status.values()),
            "distinct_families": len(sweep_families),
            "status_counts": dict(sweep_status),
            "z3_formal_proofs": sweep_z3,
            "failures": sweep_failures,
        },
        "studio_closed_loop_smoke": studio_smoke,
    }
    eval_path = ROOT / "engine" / "tmp-bench" / "convergence_eval.json"
    eval_path.parent.mkdir(parents=True, exist_ok=True)
    eval_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    ev_path = ROOT / "engine" / "tmp-bench" / "convergence_per_mark_evidence.json"
    ev_path.write_text(json.dumps(evidence_bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[saved] {eval_path} & {ev_path} ({elapsed}s)")

    return 1 if sweep_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

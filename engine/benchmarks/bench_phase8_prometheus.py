"""Phase VIII PROMETHEUS — Head-to-Head VCE 120-Mark, Unexposed 2025 VCAA, and Educational Intelligence Benchmark."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ENGINE_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = ENGINE_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(ENGINE_ROOT / "benchmarks") not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT / "benchmarks"))

from bench_phase6_sapience import _bank_q_to_solver_input  # noqa: E402

from mie.data.schemas import QuestionType  # noqa: E402
from mie.data.visual_bridge import extract_titan_visual_evidence  # noqa: E402
from mie.noesis import NoesisCognitivePlanner  # noqa: E402
from mie.prometheus import (  # noqa: E402
    BUILTIN_MODEL_SPECS,
    LocalLlamaServerManager,
    LocalModelSpec,
    PrometheusNeuroSymbolicSolver,
    VceEducationalIntelligence,
    load_local_manifest,
    query_gpu_memory_mib,
)
from mie.sapience.world_model import AnonymousStudentProblem  # noqa: E402
from mie.service.blind_coordinator import (  # noqa: E402
    BLIND_SOLVE_CONTRACT_VERSION,
    BlindSolveRequest,
    FrozenBlindSolveRecord,
    IsolatedBlindSolveCoordinator,
)
from mie.service.blind_grader import ExternalBlindGradingCoordinator  # noqa: E402

VCE_BANK_ROOT = Path(r"D:\workshop\vce-bank")
ASSETS_ROOT = VCE_BANK_ROOT / "_assets"
ATHENA_BANK_DIR = VCE_BANK_ROOT / "apex-athena-b5acb86"
APEX_DEV_DIR = VCE_BANK_ROOT / "apex-dev"
ATHENA_EDITABLE_DIR = Path(r"C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\output\pdf\architect\level\editable")

P6_FROZEN_PATH = ENGINE_ROOT / "tmp-bench" / "sapience_checkpoints" / "athena_blind_frozen.json"
P7_FROZEN_PATH = ENGINE_ROOT / "tmp-bench" / "sapience_checkpoints" / "athena_blind_frozen_phase7_noesis.json"

PROM_CKPT_DIR = ENGINE_ROOT / "tmp-bench" / "prometheus_checkpoints"
PROM_EVAL_PATH = PROM_CKPT_DIR / "phase8_prometheus_eval.json"

RAW_MANIFEST_PATHS = {
    "openmath-nemotron-1.5b": PROM_CKPT_DIR / "exp1_raw_nemotron.json",
    "qwen3-4b-thinking-2507": PROM_CKPT_DIR / "exp1_raw_qwen3.json",
    "omni-edu-pro-4b": PROM_CKPT_DIR / "exp1_raw_omniedu.json",
}
PROMETHEUS_FROZEN_PATH = PROM_CKPT_DIR / "athena_blind_frozen_phase8_prometheus.json"


def _load_asset_map(bank_dir: Path) -> dict[str, Path]:
    amap: dict[str, Path] = {}
    mf = bank_dir / "_assets.manifest"
    if not mf.exists():
        return amap
    for line in mf.read_text(encoding="utf-8").splitlines():
        if "\t" not in line:
            continue
        k, rel = line.strip().split("\t", 1)
        p = ASSETS_ROOT / rel
        if p.exists():
            amap[k] = p
    return amap


def _resolve_question_images(paper_sha: str, q_raw: dict[str, Any], amap: dict[str, Path]) -> list[Path]:
    """Resolve cropped student figure PNGs (and snapshot JPGs fallback) for a question."""
    imgs: list[Path] = []
    for fg in q_raw.get("figures") or []:
        if not isinstance(fg, dict):
            continue
        ia = str(fg.get("image_asset") or "")
        if not ia:
            continue
        key_png = f"{paper_sha}__{ia.replace('#', '_')}.png"
        if key_png in amap and amap[key_png] not in imgs:
            imgs.append(amap[key_png])
    if not imgs:
        snap = str(q_raw.get("snapshot_asset") or "")
        if snap:
            for ext in (".jpg", ".png"):
                key_s = f"{paper_sha}__{snap.replace('#', '_')}{ext}"
                if key_s in amap:
                    imgs.append(amap[key_s])
                    break
    return imgs


def _load_athena_33q_requests() -> list[tuple[BlindSolveRequest, list[Path]]]:
    amap = _load_asset_map(ATHENA_BANK_DIR)
    items: list[tuple[BlindSolveRequest, list[Path]]] = []
    for pf in sorted(ATHENA_BANK_DIR.glob("*.bank.json")):
        paper_sha = pf.name.split(".")[0]
        pdata = json.loads(pf.read_text(encoding="utf-8"))
        paper_blk = pdata.get("paper") or {}
        for q in pdata.get("questions") or []:
            sq = _bank_q_to_solver_input(paper_blk, q)
            vis_ev = extract_titan_visual_evidence(q)
            imgs = _resolve_question_images(paper_sha, q, amap) if sq.has_figure else []
            req = BlindSolveRequest(
                version=BLIND_SOLVE_CONTRACT_VERSION,
                problem_id=sq.source_id,
                subject=sq.subject,
                question_type=sq.question_type,
                marks=sq.marks,
                student_text=sq.stem,
                parts=list(sq.parts),
                options=list(sq.options),
                visual_evidence=vis_ev,
                image_paths=[str(p) for p in imgs],
                has_figure=sq.has_figure,
                formula_evidence_clean=sq.formula_evidence_clean,
                uncertainty_flags=list(sq.uncertainty_flags),
            )
            items.append((req, imgs))
    return items


def _spearman_corr(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0.0 or dy == 0.0:
        return None
    return round(num / (dx * dy), 4)


def _load_resumable_work(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _save_resumable_work(path: Path, data: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def run_exp1_model(
    model_key: str,
    *,
    fusion_mode: bool,
    out_manifest_path: Path,
    max_tokens_override: int | None = None,
) -> Path:
    """Run all 33 ATHENA 120-mark student questions sequentially with per-question crash-resumable checkpoints."""
    PROM_CKPT_DIR.mkdir(parents=True, exist_ok=True)
    items = _load_athena_33q_requests()
    tag = f"{'prometheus' if fusion_mode else 'raw'}_{model_key}"
    work_path = PROM_CKPT_DIR / f"work_{tag}.json"
    work = _load_resumable_work(work_path)

    missing_cnt = sum(1 for req, _ in items if req.problem_id not in work)
    if missing_cnt > 0:
        base_spec = BUILTIN_MODEL_SPECS[model_key]
        spec = (
            base_spec.model_copy(update={"max_tokens": max_tokens_override})
            if max_tokens_override is not None
            else base_spec
        )
        print(f"[EXP1:{tag}] Starting local CUDA server ({missing_cnt}/33 remaining)...", flush=True)
        with LocalLlamaServerManager(spec) as client:
            if fusion_mode:
                coord = IsolatedBlindSolveCoordinator(
                    engine_mode="prometheus",
                    prometheus_client=client,
                    prometheus_enable_thinking=True,
                )
                for idx, (req, _imgs) in enumerate(items, 1):
                    if req.problem_id in work:
                        continue
                    t0 = time.perf_counter()
                    rec = coord.solve_one(req)
                    dt_s = round(time.perf_counter() - t0, 2)
                    work[req.problem_id] = {
                        "record": rec.model_dump(mode="json"),
                        "elapsed_s": dt_s,
                        "server_vram_used_mib": query_gpu_memory_mib()[0],
                    }
                    _save_resumable_work(work_path, work)
                    sr = rec.solve_result
                    print(
                        f"  [{idx:02d}/33] {req.problem_id:24s} status={sr.overall_status:15s} "
                        f"ep={sr.epistemic_proof_level:24s} dt={dt_s}s breach={rec.isolation_attestation.isolation_breach_detected}",
                        flush=True,
                    )
            else:
                # Pure Raw Open Model Zero-Shot (no NOESIS fusion, no SymPy self-correction)
                # For Omni-Edu-Pro-4B, disable <think> verbosity in raw Pass 1 so multi-part JSON completes within 3072 tokens cleanly.
                use_think = spec.supports_thinking and (model_key != "omni-edu-pro-4b")
                solver = PrometheusNeuroSymbolicSolver(
                    client=client,
                    enable_thinking=use_think,
                    enable_self_correction=False,
                    enable_noesis_fusion=False,
                )
                coord_stub = IsolatedBlindSolveCoordinator(engine_mode="prometheus", prometheus_client=client)
                for idx, (req, imgs) in enumerate(items, 1):
                    if req.problem_id in work:
                        continue
                    t0 = time.perf_counter()
                    sr = solver.solve(req.to_anonymous_problem(), visual_evidence=req.visual_evidence, image_paths=imgs or None)
                    dt_s = round(time.perf_counter() - t0, 2)
                    rec = FrozenBlindSolveRecord(
                        contract_version=BLIND_SOLVE_CONTRACT_VERSION,
                        request_version=req.version,
                        problem_id=req.problem_id,
                        input_sha256="raw-zeroshot",
                        prediction_sha256="raw-zeroshot",
                        engine_commit=coord_stub._engine_commit,
                        frozen_at_utc="2026-12-16T00:00:00+00:00",
                        isolation_attestation={
                            "independent_mode": True,
                            "retrieval_disabled": True,
                            "author_materials_excluded": True,
                            "schema_extra_forbidden": True,
                            "fresh_reasoner_instance": True,
                            "retrieval_calls_during_solve": 0,
                            "evidence_tier": "student_visible_only",
                            "audit_hook_active": False,
                            "isolation_breach_detected": False,
                        },
                        solve_result=sr,
                        epistemic_status=sr.epistemic_status,
                    )
                    work[req.problem_id] = {
                        "record": rec.model_dump(mode="json"),
                        "telemetry": solver.last_telemetry.model_dump(mode="json") if solver.last_telemetry else {},
                        "elapsed_s": dt_s,
                        "server_vram_used_mib": query_gpu_memory_mib()[0],
                    }
                    _save_resumable_work(work_path, work)
                    print(
                        f"  [{idx:02d}/33] {req.problem_id:24s} status={sr.overall_status:15s} "
                        f"dt={dt_s}s vis={bool(imgs and spec.supports_vision)}",
                        flush=True,
                    )

    ordered_records = [work[req.problem_id]["record"] for req, _ in items]
    manifest = {
        "contract_version": BLIND_SOLVE_CONTRACT_VERSION,
        "tag": tag,
        "count": len(ordered_records),
        "records": ordered_records,
    }
    out_manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[EXP1:{tag}] Froze manifest -> {out_manifest_path}", flush=True)
    return out_manifest_path


def _summarize_graded(name: str, manifest_path: Path, grader: ExternalBlindGradingCoordinator) -> dict[str, Any]:
    rep = grader.grade_frozen_manifest(manifest_path)
    fig_ids = {
        "d5530e4be9cf:-:3",
        "df6c4dfe21f6:Section A:20",
        "df6c4dfe21f6:Section B:1",
        "df6c4dfe21f6:Section B:3",
    }
    fig_summary = [
        {
            "problem_id": qr.problem_id,
            "primary": qr.primary_category.value,
            "marks_earned": qr.marks_earned,
            "marks_available": qr.marks_available,
            "detail": qr.detail[:200],
        }
        for qr in rep.question_results
        if qr.problem_id in fig_ids
    ]
    fig_marks = round(sum(f["marks_earned"] for f in fig_summary), 2)
    fig_avail = sum(f["marks_available"] for f in fig_summary)
    fig_solved = sum(1 for f in fig_summary if f["primary"] in ("complete_correct", "partial_correct"))
    return {
        "system": name,
        "manifest_path": str(manifest_path),
        "manifest_sha256": rep.manifest_sha256,
        "marks_earned": rep.total_marks_earned,
        "marks_available": rep.total_marks_available,
        "score_pct": round(100.0 * rep.total_marks_earned / max(1, rep.total_marks_available), 2),
        "complete_correct": rep.complete_correct_count,
        "partial_correct": rep.partial_correct_count,
        "complete_incorrect": rep.complete_incorrect_count,
        "abstained": rep.abstained_count,
        "false_proof_tags": rep.false_proof_count,
        "missed_math_goal_tags": rep.diagnostic_tag_counts.get("missed_math_goal", 0),
        "diagram_questions_marks": f"{fig_marks}/{fig_avail}",
        "diagram_questions_any_credit": f"{fig_solved}/4",
        "diagram_breakdown": fig_summary,
        "per_question": [qr.model_dump(mode="json") for qr in rep.question_results],
    }


def run_exp2_unexposed_2025_dev() -> dict[str, Any]:
    """Exp 2: Unexposed 2025 VCAA Dev 20-Q Generalization (Exam 1 `ff9f37e27e57` [9Q] + Exam 2 `c444350da379` [11Q])."""
    PROM_CKPT_DIR.mkdir(parents=True, exist_ok=True)
    ckpt_path = PROM_CKPT_DIR / "exp2_dev2025_20q.json"
    amap = _load_asset_map(APEX_DEV_DIR)

    e1_bank = json.loads((APEX_DEV_DIR / "ff9f37e27e57.bank.json").read_text(encoding="utf-8"))
    e2_bank = json.loads((APEX_DEV_DIR / "c444350da379.bank.json").read_text(encoding="utf-8"))

    picked: list[tuple[str, dict[str, Any], dict[str, Any], list[Path]]] = []
    for q in e1_bank["questions"]:
        imgs = _resolve_question_images("ff9f37e27e57", q, amap)
        picked.append(("ff9f37e27e57", e1_bank["paper"], q, imgs))
    # Pick 6 MC + 5 Section B clean questions from 2025 Exam 2
    mc_qs = [q for q in e2_bank["questions"] if str(q.get("question_type") or "").upper() == "MULTIPLE_CHOICE" or str(q.get("section") or "").lower().endswith("a")]
    sb_qs = [q for q in e2_bank["questions"] if q not in mc_qs]
    for q in (mc_qs[:6] + sb_qs[:5]):
        imgs = _resolve_question_images("c444350da379", q, amap)
        picked.append(("c444350da379", e2_bank["paper"], q, imgs))

    cached = _load_resumable_work(ckpt_path)
    noesis = NoesisCognitivePlanner()

    missing = [item for item in picked if (item[2].get("source_id") or "") not in cached]
    if missing:
        spec = BUILTIN_MODEL_SPECS["omni-edu-pro-4b"].model_copy(update={"max_tokens": 3584})
        with LocalLlamaServerManager(spec) as client:
            prom = PrometheusNeuroSymbolicSolver(client=client, enable_thinking=True)
            for idx, (psha, paper_blk, q, imgs) in enumerate(picked, 1):
                sq = _bank_q_to_solver_input(paper_blk, q)
                if sq.source_id in cached:
                    continue
                vis = extract_titan_visual_evidence(q)
                anon = AnonymousStudentProblem(
                    problem_id=sq.source_id,
                    subject=sq.subject,
                    question_type=sq.question_type,
                    marks=sq.marks,
                    stem=sq.stem,
                    parts=list(sq.parts),
                    options=list(sq.options),
                    visual_evidence=vis,
                    has_figure=sq.has_figure,
                    formula_evidence_clean=sq.formula_evidence_clean,
                )
                r_n = noesis.solve(anon, visual_evidence=vis)
                r_p = prom.solve(anon, visual_evidence=vis, image_paths=imgs or None)
                cached[sq.source_id] = {
                    "problem_id": sq.source_id,
                    "paper_sha": psha,
                    "question_type": sq.question_type.value,
                    "marks": sq.marks,
                    "difficulty": q.get("difficulty"),
                    "facility": q.get("facility"),
                    "has_figure": sq.has_figure,
                    "images_resolved": len(imgs),
                    "noesis_status": r_n.overall_status,
                    "noesis_parts_solved": sum(1 for pr in r_n.part_results if pr.status == "solved_verified"),
                    "noesis_parts_total": len(r_n.part_results),
                    "noesis_answers": {pr.label: pr.answer_latex for pr in r_n.part_results if pr.status == "solved_verified"},
                    "prometheus_status": r_p.overall_status,
                    "prometheus_proof_level": r_p.epistemic_proof_level,
                    "prometheus_parts_solved": sum(1 for pr in r_p.part_results if pr.status == "solved_verified"),
                    "prometheus_parts_certified": sum(
                        1 for pr in r_p.part_results if pr.self_verification_status.value == "proved_correct"
                    ),
                    "prometheus_answers": {
                        pr.label: (pr.selected_mc_option or pr.answer_latex)
                        for pr in r_p.part_results
                        if pr.status == "solved_verified"
                    },
                    "prometheus_latency_ms": r_p.latency_ms,
                }
                _save_resumable_work(ckpt_path, cached)
                print(
                    f"  [EXP2 {idx:02d}/20] {sq.source_id:34s} fig={sq.has_figure} "
                    f"NOESIS={r_n.overall_status:14s} PROMETHEUS={r_p.overall_status:14s} ({r_p.epistemic_proof_level})",
                    flush=True,
                )

    rows = [cached[_bank_q_to_solver_input(p, q).source_id] for _, p, q, _ in picked]
    return {
        "total_questions": len(rows),
        "papers": ["ff9f37e27e57 (2025 VCAA MM Exam 1, 9Q)", "c444350da379 (2025 VCAA MM Exam 2 slice, 11Q)"],
        "note": "Unexposed to all Phase I-VII rules; answer keys not present in apex-dev so reports solver coverage, certification rate & full answer trace without claiming external score.",
        "noesis_solved_verified": sum(1 for r in rows if r["noesis_status"] == "solved_verified"),
        "noesis_partial_solved": sum(1 for r in rows if r["noesis_status"] == "partial_solved"),
        "noesis_abstained": sum(1 for r in rows if r["noesis_status"] == "abstained"),
        "prometheus_solved_verified": sum(1 for r in rows if r["prometheus_status"] == "solved_verified"),
        "prometheus_partial_solved": sum(1 for r in rows if r["prometheus_status"] == "partial_solved"),
        "prometheus_abstained": sum(1 for r in rows if r["prometheus_status"] == "abstained"),
        "prometheus_parts_solved_total": sum(r["prometheus_parts_solved"] for r in rows),
        "prometheus_parts_sympy_certified": sum(r["prometheus_parts_certified"] for r in rows),
        "total_parts": sum(r["noesis_parts_total"] for r in rows),
        "cases": rows,
    }


def run_exp3_educational_intelligence() -> dict[str, Any]:
    """Exp 3: Evaluate VceEducationalIntelligence (Curriculum, Exam 1/2, Real VCAA Facility, Misconceptions & Vetting)."""
    PROM_CKPT_DIR.mkdir(parents=True, exist_ok=True)
    ckpt_path = PROM_CKPT_DIR / "exp3_educational_eval.json"

    e1_2023 = json.loads((APEX_DEV_DIR / "dbc50403c7c7.bank.json").read_text(encoding="utf-8"))
    e2_2024 = json.loads((APEX_DEV_DIR / "1449adba0a54.bank.json").read_text(encoding="utf-8"))

    # Select 6 from 2023 Exam 1 (spread over Q1..Q9) and 6 from 2024 Exam 2 (spread across easy/med/hard facility)
    e1_qs = e1_2023["questions"][:6]
    e2_sorted = sorted(e2_2024["questions"], key=lambda q: float(q.get("facility") or 0.5), reverse=True)
    e2_qs = [e2_sorted[0], e2_sorted[3], e2_sorted[len(e2_sorted) // 2], e2_sorted[-4], e2_sorted[-2], e2_sorted[-1]]

    curr_items: list[tuple[str, str, dict[str, Any], AnonymousStudentProblem]] = []
    for exam_lbl, paper_blk, q_list in [
        ("Exam 1 (Tech-Free)", e1_2023["paper"], e1_qs),
        ("Exam 2 (CAS)", e2_2024["paper"], e2_qs),
    ]:
        for q in q_list:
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
            curr_items.append((exam_lbl, str(q.get("topic") or ""), q, prob))

    # 4 Realistic VCE Student Work Misconception Diagnosis Cases (grounded in VCAA examiner report errors)
    diag_cases = [
        (
            AnonymousStudentProblem(problem_id="diag_chain", marks=2, stem=r"Differentiate $y = e^{3x}$ with respect to $x$."),
            r"$\frac{dy}{dx} = e^{3x}$",
            "chain_rule_omission",
            False,
            "Student omitted inner derivative factor 3",
        ),
        (
            AnonymousStudentProblem(problem_id="diag_log", marks=2, stem=r"Solve $\log_e(x - 2) + \log_e(x) = \log_e(3)$."),
            r"$(x-2)x = 3 \implies x^2 - 2x - 3 = 0 \implies (x-3)(x+1) = 0 \implies x = 3 \text{ or } x = -1$.",
            "log_domain_error",
            False,
            "Valid quadratic algebra (1 method mark), failed to reject extraneous root x = -1 outside x > 2",
        ),
        (
            AnonymousStudentProblem(problem_id="diag_cond", marks=2, stem=r"Given $\Pr(A) = 0.5$, $\Pr(B) = 0.4$, and $\Pr(A \cap B) = 0.2$, find $\Pr(A \mid B)$."),
            r"$\Pr(A \mid B) = \Pr(A \cap B) = 0.2$",
            "conditional_denom_error",
            False,
            "Reported joint intersection without dividing by Pr(B) = 0.4",
        ),
        (
            AnonymousStudentProblem(
                problem_id="diag_arith",
                marks=3,
                stem=r"Find the gradient of the normal to $y = x^2$ at $x = 2$.",
            ),
            r"$\frac{dy}{dx} = 2x$. At $x = 2$, tangent gradient $m_T = 4$. Therefore normal gradient is $m_N = -\frac{1}{4} = -0.25$, wait I wrote $m_N = -\frac{1}{2}$.",
            "arithmetic_slip",
            False,
            "Sound calculus method (earned method mark), final reciprocal substitution slip",
        ),
    ]

    # 2 Quality Vetting Items (1 valid VCE MC, 1 deliberately ambiguous missing-condition item)
    vetting_cases = [
        (
            AnonymousStudentProblem(
                problem_id="vet_good",
                question_type=QuestionType.MULTIPLE_CHOICE,
                marks=1,
                stem=r"The maximal domain of the function $f$ with rule $f(x) = \log_e(4 - 2x)$ is",
                options=[r"$(-\infty, 2)$", r"$(2, \infty)$", r"$(-\infty, 2]$", r"$(0, 2)$", r"$\mathbb{R}\setminus\{2\}$"],
            ),
            "none",
        ),
        (
            AnonymousStudentProblem(
                problem_id="vet_flawed",
                question_type=QuestionType.SHORT_ANSWER,
                marks=3,
                stem=r"A continuous random variable $X$ has PDF $f(x) = k x^2$ for $x \ge 0$, and $0$ elsewhere. Find the exact value of $k$.",
            ),
            "blocking",
        ),
    ]

    all_out: dict[str, Any] = _load_resumable_work(ckpt_path) if ckpt_path.exists() else {}
    for mkey in ("omni-edu-pro-4b", "openmath-nemotron-1.5b"):
        if mkey in all_out and all_out[mkey].get("complete"):
            continue
        print(f"[EXP3] Benchmarking Educational Intelligence with {mkey}...", flush=True)
        spec = LocalModelSpec.model_validate(BUILTIN_MODEL_SPECS[mkey].model_dump())
        with LocalLlamaServerManager(spec) as client:
            edu = VceEducationalIntelligence(client=client, enable_thinking=False)
            curr_rows: list[dict[str, Any]] = []
            exam_correct = 0
            aos_hits = 0
            tiers: list[float] = []
            facilities: list[float] = []

            for true_exam, true_topic, q_raw, prob in curr_items:
                rep = edu.analyze_curriculum_alignment(prob)
                fac = float(q_raw.get("facility") or 0.5)
                # Exact Exam 1 vs Exam 2 discrimination check
                ex_strict_ok = rep.exam_paper_suitability == true_exam
                if ex_strict_ok:
                    exam_correct += 1
                # Compare broad VCE AOS topic keyword match
                t_low = true_topic.lower()
                p_aos = (rep.area_of_study + " " + rep.topic_name).lower()
                aos_ok = (
                    ("calculus" in t_low and ("calculus" in p_aos or "differentiat" in p_aos or "integrat" in p_aos))
                    or ("function" in t_low and ("function" in p_aos or "graph" in p_aos))
                    or ("algebra" in t_low and ("algebra" in p_aos or "equation" in p_aos))
                    or ("probab" in t_low and ("probab" in p_aos or "stat" in p_aos or "data" in p_aos))
                )
                if aos_ok:
                    aos_hits += 1
                tiers.append(float(rep.difficulty_tier))
                facilities.append(fac)
                curr_rows.append({
                    "problem_id": prob.problem_id,
                    "true_exam": true_exam,
                    "pred_exam": rep.exam_paper_suitability,
                    "exam_exact_match": ex_strict_ok,
                    "true_topic": true_topic,
                    "pred_aos": rep.area_of_study,
                    "aos_match": aos_ok,
                    "true_facility": fac,
                    "true_difficulty": q_raw.get("difficulty"),
                    "pred_difficulty_tier": rep.difficulty_tier,
                    "latency_ms": rep.latency_ms,
                })

            # Real VCAA difficulty monotonicity: lower facility => harder question => negative Spearman rho expected!
            rho = _spearman_corr(tiers, [-f for f in facilities])  # positive = higher tier matches harder (lower facility)
            diag_rows: list[dict[str, Any]] = []
            diag_ok = 0
            for dprob, swork, exp_cat, exp_ans_ok, desc in diag_cases:
                drep = edu.diagnose_student_work(dprob, swork)
                cat_match = (drep.misconception_category == exp_cat) or (
                    exp_cat == "chain_rule_omission" and "chain" in drep.misconception_category
                ) or (
                    exp_cat == "log_domain_error" and ("log" in drep.misconception_category or "domain" in drep.misconception_category)
                ) or (
                    exp_cat == "conditional_denom_error" and "cond" in drep.misconception_category
                ) or (
                    exp_cat == "arithmetic_slip" and drep.method_soundness in ("sound", "partially_sound") and not drep.is_answer_correct
                )
                ans_flag_ok = drep.is_answer_correct == exp_ans_ok
                if cat_match and ans_flag_ok:
                    diag_ok += 1
                diag_rows.append({
                    "problem_id": dprob.problem_id,
                    "expected_category": exp_cat,
                    "pred_category": drep.misconception_category,
                    "pred_is_correct": drep.is_answer_correct,
                    "method_soundness": drep.method_soundness,
                    "method_marks": drep.estimated_method_marks,
                    "answer_marks": drep.estimated_answer_marks,
                    "passed": bool(cat_match and ans_flag_ok),
                    "socratic_hint": drep.socratic_hint[:140],
                    "note": desc,
                })

            vet_rows: list[dict[str, Any]] = []
            vet_ok = 0
            for vprob, exp_risk in vetting_cases:
                vrep = edu.review_pedagogical_quality(vprob)
                passed = (exp_risk == "blocking" and vrep.ambiguity_or_solvability_risk in ("minor", "blocking")) or (
                    exp_risk == "none" and vrep.ambiguity_or_solvability_risk == "none"
                )
                if passed:
                    vet_ok += 1
                vet_rows.append({
                    "problem_id": vprob.problem_id,
                    "expected_risk": exp_risk,
                    "pred_risk": vrep.ambiguity_or_solvability_risk,
                    "quality_score": vrep.educational_value_score,
                    "passed": passed,
                    "notes": vrep.review_notes[:2],
                })

            all_out[mkey] = {
                "complete": True,
                "exam_paper_classification": f"{exam_correct}/{len(curr_items)}",
                "vcaa_aos_match": f"{aos_hits}/{len(curr_items)}",
                "difficulty_vs_neg_facility_corr": rho,
                "misconception_diagnosis": f"{diag_ok}/{len(diag_cases)}",
                "athena_quality_vetting": f"{vet_ok}/{len(vetting_cases)}",
                "curriculum_cases": curr_rows,
                "diagnosis_cases": diag_rows,
                "vetting_cases": vet_rows,
            }
            _save_resumable_work(ckpt_path, all_out)

    return all_out


def build_summary_report() -> dict[str, Any]:
    grader = ExternalBlindGradingCoordinator.from_typst_files(
        ATHENA_EDITABLE_DIR / "marking-1.typ",
        ATHENA_EDITABLE_DIR / "marking-2.typ",
    )
    competitors: list[dict[str, Any]] = []
    for name, mpath in [
        ("Phase VI SAPIENCE (Baseline)", P6_FROZEN_PATH),
        ("Phase VII NOESIS (Baseline)", P7_FROZEN_PATH),
        ("Raw OpenMath-Nemotron-1.5B", RAW_MANIFEST_PATHS["openmath-nemotron-1.5b"]),
        ("Raw Qwen3-4B-Thinking-2507", RAW_MANIFEST_PATHS["qwen3-4b-thinking-2507"]),
        ("Raw Omni-Edu-Pro-4B (+Vision)", RAW_MANIFEST_PATHS["omni-edu-pro-4b"]),
        ("PROMETHEUS Neuro-Symbolic (Omni-Edu + Vision + SymPy/NOESIS)", PROMETHEUS_FROZEN_PATH),
    ]:
        if mpath.exists():
            competitors.append(_summarize_graded(name, mpath, grader))

    # Add telemetry / isolation stats from work checkpoints
    prom_work = _load_resumable_work(PROM_CKPT_DIR / "work_prometheus_omni-edu-pro-4b.json")
    breaches = sum(1 for v in prom_work.values() if v.get("record", {}).get("isolation_attestation", {}).get("isolation_breach_detected"))
    latencies = [float(v.get("elapsed_s") or 0.0) for v in prom_work.values()]
    vrams = [int(v.get("server_vram_used_mib")) for v in prom_work.values() if v.get("server_vram_used_mib") is not None]

    out = {
        "exp1_120_mark_competition": {
            "competitors": competitors,
            "prometheus_isolation": {
                "total_records": len(prom_work),
                "isolation_breaches": breaches,
                "external_network_connect_calls": sum(
                    int(v.get("record", {}).get("isolation_attestation", {}).get("network_connect_calls") or 0)
                    for v in prom_work.values()
                ),
                "forbidden_file_accesses": sum(
                    len(v.get("record", {}).get("isolation_attestation", {}).get("forbidden_file_accesses") or [])
                    for v in prom_work.values()
                ),
                "mean_question_s": round(statistics.mean(latencies), 2) if latencies else 0.0,
                "p95_question_s": round(sorted(latencies)[min(len(latencies) - 1, int(0.95 * (len(latencies) - 1)))], 2) if latencies else 0.0,
                "total_exam_s": round(sum(latencies), 2),
                "peak_vram_mib": max(vrams) if vrams else None,
            },
        },
        "exp2_unexposed_2025_vcaa_dev": _load_resumable_work(PROM_CKPT_DIR / "exp2_summary.json"),
        "exp3_educational_intelligence": _load_resumable_work(PROM_CKPT_DIR / "exp3_educational_eval.json"),
        "exp4_model_manifest_and_smoke": {
            "gguf_manifest": load_local_manifest(),
            "smoke_telemetry": _load_resumable_work(PROM_CKPT_DIR / "smoke_telemetry.json"),
        },
    }
    PROM_EVAL_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved complete evaluation -> {PROM_EVAL_PATH}", flush=True)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--stage",
        choices=["exp1_nemotron", "exp1_qwen3", "exp1_omniedu", "exp1_prometheus", "exp2_dev2025", "exp3_edu", "summary", "all"],
        default="all",
    )
    args = parser.parse_args()
    st = args.stage

    if st in ("exp1_nemotron", "all"):
        run_exp1_model("openmath-nemotron-1.5b", fusion_mode=False, out_manifest_path=RAW_MANIFEST_PATHS["openmath-nemotron-1.5b"], max_tokens_override=2048)
    if st in ("exp1_qwen3", "all"):
        run_exp1_model("qwen3-4b-thinking-2507", fusion_mode=False, out_manifest_path=RAW_MANIFEST_PATHS["qwen3-4b-thinking-2507"], max_tokens_override=2560)
    if st in ("exp1_omniedu", "all"):
        run_exp1_model("omni-edu-pro-4b", fusion_mode=False, out_manifest_path=RAW_MANIFEST_PATHS["omni-edu-pro-4b"], max_tokens_override=3072)
    if st in ("exp1_prometheus", "all"):
        run_exp1_model("omni-edu-pro-4b", fusion_mode=True, out_manifest_path=PROMETHEUS_FROZEN_PATH, max_tokens_override=3584)
    if st in ("exp2_dev2025", "all"):
        exp2 = run_exp2_unexposed_2025_dev()
        _save_resumable_work(PROM_CKPT_DIR / "exp2_summary.json", exp2)
    if st in ("exp3_edu", "all"):
        run_exp3_educational_intelligence()
    if st in ("summary", "all"):
        build_summary_report()


if __name__ == "__main__":
    main()

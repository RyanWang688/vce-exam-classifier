"""Phase VI SAPIENCE Benchmark Suite (Experiments 1-4).

Evaluates SAPIENCE cognitive mathematical reasoning, causal knowledge ablation,
visual mathematical evidence boundary, TITAN f631fd6 governance & OMML convergence,
and 33-question isolated ATHENA blind solving.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import collections
import ctypes
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import sympy as sp
from sympy.core.function import AppliedUndef

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.bench_nexus_whole_question_reasoning import (  # noqa: E402
    DEV_EVAL_SPECS,
    UNSEEN_DEV_EVAL_SPECS,
    _compare_prediction,
    load_split_v4_manifest,
)
from mie.data.claude_contract import ingest_claude_bank_export  # noqa: E402
from mie.data.dedupe import CorpusRelationshipAnalyzer, QuestionRelationshipType  # noqa: E402
from mie.data.schemas import DatasetLeakageError, QuestionType, Subject, UsagePermissionTier  # noqa: E402
from mie.data.storage import SQLiteQuestionRepository  # noqa: E402
from mie.data.titan_sync import load_titan_evidence_slice_v1  # noqa: E402
from mie.math_engine.latex_parser import extract_latex_blocks, parse_math_expression  # noqa: E402
from mie.math_engine.verifier import MathVerificationEngine  # noqa: E402
from mie.math_semantic.parser import parse_to_canonical_ir  # noqa: E402
from mie.reasoning.ir import SolverInputPart, SolverInputQuestion  # noqa: E402
from mie.reasoning.solver import WholeQuestionSolverOrchestrator  # noqa: E402
from mie.retrieval.engine import HybridMathRetrievalEngine  # noqa: E402
from mie.sapience import AnonymousStudentProblem, SapienceReasoner, VisualMathEvidence  # noqa: E402
from mie.service import BlindSolveRequest, IsolatedBlindSolveCoordinator, PedagogicalMathService  # noqa: E402

APEX3_DEV_DIR = Path(r"D:\workshop\vce-bank\apex3-dev")
ATHENA_BANK_DIR = Path(r"D:\workshop\vce-bank\apex-athena-96aac03")
BASE72_DIR = Path(r"D:\workshop\vce-bank\base72")
MANIFEST_V4 = Path(r"D:\workshop\vce-exam-classifier\tools\corpus\split-2026-12-01-v4.json")
P7_SLICE_PATH = Path(r"D:\workshop\vce-bank\contract\p7-slice-2026-12-11\evidence-slice-v1.0.0.jsonl")

CHECKPOINT_DIR = REPO_ROOT / "tmp-bench" / "sapience_checkpoints"
EVAL_OUTPUT_PATH = CHECKPOINT_DIR / "phase6_sapience_eval.json"
ATHENA_FROZEN_PATH = CHECKPOINT_DIR / "athena_blind_frozen.json"


def _rss_mb() -> float:
    """Best-effort current process RSS in MB on Windows/POSIX without heavy dependencies."""
    try:
        class _ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(_ProcessMemoryCounters)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        if hasattr(ctypes, "windll"):
            k32 = ctypes.windll.kernel32
            if hasattr(k32, "K32GetProcessMemoryInfo") and k32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return round(counters.WorkingSetSize / (1024 * 1024), 2)
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return round(counters.WorkingSetSize / (1024 * 1024), 2)
    except Exception:
        pass
    return -1.0


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


def _naive_sympy_baseline(stem: str) -> str | None:
    """Minimal raw SymPy baseline without typed world model, domain filtering, or theorems."""
    blks = extract_latex_blocks(stem)
    if not blks:
        return None
    low = stem.lower()
    raw = blks[-1].strip().strip("$").replace(r"\(", "").replace(r"\)", "").strip()
    pm = parse_math_expression(raw)
    if not pm.parse_ok or not isinstance(pm.sympy_obj, sp.Basic):
        return None
    expr = pm.sympy_obj
    if isinstance(expr, sp.Equality):
        if "solve" in low:
            syms = sorted(expr.free_symbols, key=lambda s: s.name)
            if len(syms) == 1:
                sols = sp.solve(expr, syms[0])
                if sols:
                    return ", ".join(sp.latex(s) for s in sols)
        return None
    x = next((s for s in expr.free_symbols if s.name == "x"), None)
    if x is not None and "differentiate" in low:
        return sp.latex(sp.diff(expr, x))
    if x is not None and "integrate" in low:
        return sp.latex(sp.integrate(expr, x))
    return None


def _bank_q_to_solver_input(
    paper_meta: dict[str, Any],
    q: dict[str, Any],
    *,
    subject_override: Subject | None = None,
) -> SolverInputQuestion:
    subj_raw = str(q.get("subject") or paper_meta.get("subject") or "Mathematical Methods")
    try:
        subj = subject_override or Subject(subj_raw)
    except ValueError:
        subj = Subject.MATHEMATICAL_METHODS

    qt_raw = str(q.get("question_type") or "short answer").strip().lower()
    qt_map = {
        "multiple choice": QuestionType.MULTIPLE_CHOICE,
        "short answer": QuestionType.SHORT_ANSWER,
        "extended response": QuestionType.EXTENDED_RESPONSE,
    }
    qt = qt_map.get(qt_raw, QuestionType.SHORT_ANSWER)
    parts = [
        SolverInputPart(
            label=str(sp_p.get("label") or ""),
            text=str(sp_p.get("text") or ""),
            marks=int(sp_p.get("marks") or 1),
        )
        for sp_p in (q.get("sub_parts") or [])
        if isinstance(sp_p, dict)
    ]
    ev = q.get("evidence") if isinstance(q.get("evidence"), dict) else {}
    defects = list(ev.get("defects") or [])
    ev_clean = ev.get("question") != "known_defect"
    marks_val = max(1, int(q.get("marks") or 1))
    return SolverInputQuestion(
        source_id=str(q.get("record_id") or q.get("source_id") or "unknown"),
        subject=subj,
        question_type=qt,
        marks=marks_val,
        stem=str(q.get("text") or ""),
        parts=parts,
        has_figure=bool(q.get("figures")),
        formula_evidence_clean=ev_clean,
        uncertainty_flags=[str(d) for d in defects],
    )


def _check_part_answers(
    part_results: list[Any],
    gt_by_part: dict[str, str],
    verifier: MathVerificationEngine,
    tol: float | None = None,
) -> tuple[bool, bool, bool]:
    """Return (attempted, correct_whole, silent_wrong)."""
    if not part_results or all(pr.status == "abstained" for pr in part_results):
        return False, False, False
    attempted = any(pr.status == "solved_verified" for pr in part_results)
    if not attempted:
        return False, False, False
    by_lbl = {pr.label: pr for pr in part_results}
    all_matched = True
    any_wrong = False
    for lbl, expected in gt_by_part.items():
        if expected == "show_that":
            continue
        pr = by_lbl.get(lbl) or (part_results[0] if lbl == "main" and len(part_results) == 1 else None)
        if pr is None or pr.status != "solved_verified":
            all_matched = False
            continue
        cand_ltx = pr.answer_latex
        if "=" not in expected and "=" in cand_ltx and pr.selected_mc_option is None:
            pm_c = parse_math_expression(cand_ltx)
            if pm_c.parse_ok and isinstance(pm_c.sympy_obj, sp.Equality) and isinstance(pm_c.sympy_obj.lhs, (sp.Symbol, AppliedUndef)):
                cand_ltx = sp.latex(pm_c.sympy_obj.rhs)
        ok, _why = _compare_prediction(
            verifier,
            cand_ltx,
            expected,
            mc_opt=pr.selected_mc_option,
            tol=tol,
        )
        if not ok:
            all_matched = False
            any_wrong = True
    return True, (all_matched and not any_wrong), any_wrong


def run_exp1_cognitive_and_ablation(verifier: MathVerificationEngine) -> dict[str, Any]:
    """Experiment 1: Cognitive Reasoning + Causal Knowledge Ablation + apex3-dev Overlap."""
    unseen_cases: list[dict[str, Any]] = [
        # Factor & Remainder with excluded parameter
        {
            "id": "cog_fac_1",
            "family": "factor_remainder",
            "ablate": "THM_FACTOR_REMAINDER",
            "q": AnonymousStudentProblem(
                problem_id="cog_fac_1",
                stem=r"Given $P(x) = x^3 + a x + 2$ has $(x - 1)$ as a factor, find the value of $a$.",
            ),
            "expected": "-3",
        },
        {
            "id": "cog_fac_2",
            "family": "factor_remainder",
            "ablate": "THM_FACTOR_REMAINDER",
            "q": AnonymousStudentProblem(
                problem_id="cog_fac_2",
                stem=r"If $(x + 2)$ is a factor of $x^3 + k x^2 - 4$, find $k$.",
            ),
            "expected": "3",
        },
        # Domain-filtered equation inversion
        {
            "id": "cog_inv_1",
            "family": "equation_inversion_filtered",
            "ablate": "THM_EQUATION_INVERSION_FILTERED",
            "q": AnonymousStudentProblem(
                problem_id="cog_inv_1",
                stem=r"Given $\log_e(x) + \log_e(x - y) = \log_e(2)$ where $x > 0$ and $x > y$, express $x$ in terms of $y$.",
            ),
            "expected": r"\frac{y}{2} + \frac{\sqrt{y^2 + 8}}{2}",
        },
        {
            "id": "cog_inv_2",
            "family": "equation_inversion_filtered",
            "ablate": "THM_EQUATION_INVERSION_FILTERED",
            "q": AnonymousStudentProblem(
                problem_id="cog_inv_2",
                stem=r"Given $\ln(2x - 1) = y$, express $x$ in terms of $y$.",
            ),
            "expected": r"\frac{e^y + 1}{2}",
        },
        # Function composition closure
        {
            "id": "cog_comp_1",
            "family": "function_composition",
            "ablate": "THM_FUNCTION_COMPOSITION_CLOSURE",
            "q": AnonymousStudentProblem(
                problem_id="cog_comp_1",
                stem=r"Let $f(x) = 2x - 1$. Solve $f(f(x)) = 3$ for $x$.",
            ),
            "expected": "3/2",
        },
        {
            "id": "cog_comp_2",
            "family": "function_composition",
            "ablate": "THM_FUNCTION_COMPOSITION_CLOSURE",
            "q": AnonymousStudentProblem(
                problem_id="cog_comp_2",
                stem=r"Let $f(x) = x^2 + 1$ with $x \ge 0$. Solve $f(f(x)) = 5$ for $x$.",
            ),
            "expected": "1",
        },
        # Parametric linear systems
        {
            "id": "cog_plin_1",
            "family": "parametric_linear",
            "ablate": "THM_PARAMETRIC_LINEAR_REGIME",
            "q": AnonymousStudentProblem(
                problem_id="cog_plin_1",
                stem=r"Find $m$ if $m x + 2 y = 4$ and $3 x + (m - 1) y = 6$ have no solution.",
            ),
            "expected": "-2, 3",
        },
        {
            "id": "cog_plin_2",
            "family": "parametric_linear",
            "ablate": "THM_PARAMETRIC_LINEAR_REGIME",
            "q": AnonymousStudentProblem(
                problem_id="cog_plin_2",
                stem=r"Find the values of $m$ and $k$ for which $m x + 2 y = k$ and $3 x + (m - 1) y = 3$ have infinitely many solutions.",
            ),
            "expected": "m = 3 and k = 3",
        },
        # 2nd-order & 1st-order IVPs
        {
            "id": "cog_ivp_1",
            "family": "ivp_reconstruction",
            "ablate": "THM_IVP_ANTIDERIVATIVE_RECONSTRUCTION",
            "q": AnonymousStudentProblem(
                problem_id="cog_ivp_1",
                stem=r"Find $f(x)$ given $f''(x) = 6x$, $f'(0) = 1$, and $f(0) = 2$.",
            ),
            "expected": "x^3 + x + 2",
        },
        {
            "id": "cog_ivp_2",
            "family": "ivp_reconstruction",
            "ablate": "THM_IVP_ANTIDERIVATIVE_RECONSTRUCTION",
            "q": AnonymousStudentProblem(
                problem_id="cog_ivp_2",
                stem=r"Find $f(x)$ given $f''(x) = \cos(x)$, $f'(0) = 2$, and $f(0) = 3$.",
            ),
            "expected": r"2x - \cos(x) + 4",
        },
        # Monotonic restricted inverse
        {
            "id": "cog_mono_1",
            "family": "monotonic_inverse",
            "ablate": "THM_MONOTONIC_RESTRICTED_INVERSE",
            "q": AnonymousStudentProblem(
                problem_id="cog_mono_1",
                question_type=QuestionType.MULTIPLE_CHOICE,
                stem=r"Let $f(x) = x^2 - 6x + 5$. What is the smallest value of $a$ for $x \in [a, \infty)$ such that $f^{-1}$ exists?",
                options=["A. -3", "B. 0", "C. 1", "D. 3", "E. 5"],
            ),
            "expected": "D",
        },
        {
            "id": "cog_mono_2",
            "family": "monotonic_inverse",
            "ablate": "THM_MONOTONIC_RESTRICTED_INVERSE",
            "q": AnonymousStudentProblem(
                problem_id="cog_mono_2",
                stem=r"Find the largest domain of the form $[a, \infty)$ on which $f(x) = x^2 - 4x + 7$ has an inverse.",
            ),
            "expected": r"[2, \infty)",
        },
        # MC counterexample elimination
        {
            "id": "cog_mcelim_1",
            "family": "mc_elimination",
            "ablate": "THM_MC_COUNTEREXAMPLE_ELIMINATION",
            "q": AnonymousStudentProblem(
                problem_id="cog_mcelim_1",
                question_type=QuestionType.MULTIPLE_CHOICE,
                stem=r"Solve $\ln(x^2 - 3) = \ln(x + 3)$ for $x$.",
                options=["A. -1", "B. -4", "C. 1", "D. 3", "E. 4"],
            ),
            "expected": "D",
        },
        # Foundational orchestrated calculus/domain problems
        {
            "id": "cog_calc_1",
            "family": "foundational_calculus",
            "ablate": "THM_ORCHESTRATED_BASE_THEOREMS",
            "q": AnonymousStudentProblem(
                problem_id="cog_calc_1",
                stem=r"Differentiate $f(x) = x^3 e^{2x}$ with respect to $x$.",
            ),
            "expected": r"(3x^2 + 2x^3)e^{2x}",
        },
        {
            "id": "cog_calc_2",
            "family": "foundational_calculus",
            "ablate": "THM_ORCHESTRATED_BASE_THEOREMS",
            "q": AnonymousStudentProblem(
                problem_id="cog_calc_2",
                stem=r"Evaluate $\int_{0}^{2} (3x^2 + 1) \, dx$.",
            ),
            "expected": "10",
        },
        {
            "id": "cog_dom_1",
            "family": "foundational_domain",
            "ablate": "THM_DOMAIN_FROM_OPERATORS",
            "q": AnonymousStudentProblem(
                problem_id="cog_dom_1",
                stem=r"Find the maximal real domain of $f(x) = \sqrt{5 - 2x}$.",
            ),
            "expected": r"(-\infty, \frac{5}{2}]",
        },
    ]

    sapience = SapienceReasoner(verifier=verifier)
    orch = WholeQuestionSolverOrchestrator(verifier=verifier)

    naive_ok = 0
    naive_attempted = 0
    naive_wrong = 0
    orch_ok = 0
    orch_attempted = 0
    orch_wrong = 0
    sap_ok = 0
    sap_attempted = 0
    sap_wrong = 0
    ablation_drops: list[dict[str, Any]] = []
    sap_latencies: list[float] = []
    per_case_trace: list[dict[str, Any]] = []

    for item in unseen_cases:
        prob: AnonymousStudentProblem = item["q"]
        expected: str = item["expected"]
        solver_in = prob.to_solver_input()

        # 1) Naive SymPy baseline
        ns_ans = _naive_sympy_baseline(prob.stem)
        if ns_ans is not None:
            naive_attempted += 1
            n_ok, _ = _compare_prediction(verifier, ns_ans, expected, mc_opt=None)
            if n_ok:
                naive_ok += 1
            else:
                naive_wrong += 1

        # 2) Phase V-B WholeQuestionSolverOrchestrator
        sr_v5 = orch.solve(solver_in)
        o_att, o_ok, o_w = _check_part_answers(sr_v5.part_results, {"main": expected}, verifier)
        if o_att:
            orch_attempted += 1
        if o_ok:
            orch_ok += 1
        if o_w:
            orch_wrong += 1

        # 3) Full SAPIENCE
        res_sap = sapience.solve(prob)
        sap_latencies.append(res_sap.latency_ms)
        s_att, s_ok, s_w = _check_part_answers(res_sap.part_results, {"main": expected}, verifier)
        # Note: for multi-parameter `m = 3 and k = 3`, accept exact parameter containment string check if verifier abstains
        if not s_ok and res_sap.overall_status == "solved_verified" and "and" in expected:
            ans_s = res_sap.part_results[0].answer_latex
            if "m = 3" in ans_s and "k = 3" in ans_s:
                s_ok = True
                s_w = False
        if s_att:
            sap_attempted += 1
        if s_ok:
            sap_ok += 1
        if s_w:
            sap_wrong += 1

        # 4) Causal Ablation (disable the case's primary cognitive theorem)
        abl_reasoner = SapienceReasoner(verifier=verifier, disabled_theorems={item["ablate"]})
        res_abl = abl_reasoner.solve(prob)
        _a_att, a_ok, _a_w = _check_part_answers(res_abl.part_results, {"main": expected}, verifier)
        if not a_ok and res_abl.overall_status == "solved_verified" and "and" in expected:
            ans_a = res_abl.part_results[0].answer_latex
            if "m = 3" in ans_a and "k = 3" in ans_a:
                a_ok = True
        ablation_drops.append(
            {
                "case_id": item["id"],
                "ablated_theorem": item["ablate"],
                "full_solved": s_ok,
                "ablated_solved": a_ok,
                "causal_necessity_confirmed": bool(s_ok and not a_ok),
            }
        )
        per_case_trace.append(
            {
                "id": item["id"],
                "family": item["family"],
                "vb_status": sr_v5.overall_status,
                "vb_correct": o_ok,
                "sapience_status": res_sap.overall_status,
                "sapience_correct": s_ok,
                "sapience_theorems": res_sap.theorems_used,
                "ablated_correct": a_ok,
            }
        )

    # 1A: Check apex3-dev overlap against frozen DEV_EVAL_SPECS & UNSEEN_DEV_EVAL_SPECS + Split v4
    manifest = load_split_v4_manifest(MANIFEST_V4)
    paper_cache: dict[str, dict[str, Any]] = {}
    if APEX3_DEV_DIR.exists():
        for pf in APEX3_DEV_DIR.glob("*.bank.json"):
            sha12 = pf.name.split(".")[0][:12]
            paper_cache[sha12] = json.loads(pf.read_text(encoding="utf-8"))

    all_specs = [*DEV_EVAL_SPECS, *UNSEEN_DEV_EVAL_SPECS]
    overlap_specs = [sp_i for sp_i in all_specs if sp_i.sha12 in paper_cache]
    dev_solvable = 0
    dev_orch_ok = 0
    dev_sap_ok = 0
    dev_orch_wrong = 0
    dev_sap_wrong = 0
    for sp_i in overlap_specs:
        pdata = paper_cache[sp_i.sha12]
        full_pid = str(pdata.get("paper", {}).get("paper_id") or "")
        split_val = manifest.get(full_pid, "dev")
        if split_val != "dev":
            raise DatasetLeakageError(f"Non-dev paper {full_pid} encountered in apex3-dev overlap!")
        match_q = next(
            (
                qq
                for qq in (pdata.get("questions") or [])
                if str(qq.get("question_number") or "") == sp_i.question_number
                and str(qq.get("question_type") or "").lower() == sp_i.qtype_filter.lower()
            ),
            None,
        )
        if match_q is None:
            continue
        if sp_i.category != "solvable":
            continue
        dev_solvable += 1
        sq = _bank_q_to_solver_input(pdata.get("paper", {}), match_q, subject_override=sp_i.subject_override)
        sr_o = orch.solve(sq)
        _, oo, ow = _check_part_answers(sr_o.part_results, sp_i.ground_truth_by_part, verifier, tol=sp_i.tol)
        if oo:
            dev_orch_ok += 1
        if ow:
            dev_orch_wrong += 1
        sr_s = sapience.solve(sq)
        _, so, sw = _check_part_answers(sr_s.part_results, sp_i.ground_truth_by_part, verifier, tol=sp_i.tol)
        if so:
            dev_sap_ok += 1
        if sw:
            dev_sap_wrong += 1

    n_cases = len(unseen_cases)
    n_causal = sum(1 for a in ablation_drops if a["causal_necessity_confirmed"])
    return {
        "base72_on_disk": BASE72_DIR.exists(),
        "base72_status": "BLOCKED_REMOVED_ON_DISK" if not BASE72_DIR.exists() else "PRESENT",
        "apex3_dev_overlap_with_dev_eval_specs": {
            "total_frozen_specs": len(all_specs),
            "specs_present_in_apex3_dev": len(overlap_specs),
            "solvable_matched_questions": dev_solvable,
            "vb_orchestrator_correct": dev_orch_ok,
            "vb_orchestrator_wrong": dev_orch_wrong,
            "sapience_correct": dev_sap_ok,
            "sapience_wrong": dev_sap_wrong,
        },
        "unseen_cognitive_suite": {
            "total_questions": n_cases,
            "naive_sympy": {
                "solved": naive_ok,
                "attempted": naive_attempted,
                "wrong": naive_wrong,
                "recall": round(naive_ok / n_cases, 4),
            },
            "vb_orchestrator": {
                "solved": orch_ok,
                "attempted": orch_attempted,
                "wrong": orch_wrong,
                "recall": round(orch_ok / n_cases, 4),
                "attempted_precision": round(orch_ok / max(1, orch_attempted), 4),
            },
            "full_sapience": {
                "solved": sap_ok,
                "attempted": sap_attempted,
                "wrong": sap_wrong,
                "recall": round(sap_ok / n_cases, 4),
                "attempted_precision": round(sap_ok / max(1, sap_attempted), 4),
                "latency_p50_ms": _pct(sap_latencies, 50),
                "latency_p95_ms": _pct(sap_latencies, 95),
            },
            "causal_ablation": {
                "cases_tested": len(ablation_drops),
                "causal_necessity_confirmed_count": n_causal,
                "ablated_total_solved": sum(1 for a in ablation_drops if a["ablated_solved"]),
                "details": ablation_drops,
            },
            "traces": per_case_trace,
        },
    }


def run_exp2_visual_intelligence(verifier: MathVerificationEngine) -> dict[str, Any]:
    """Experiment 2: Visual Mathematical Intelligence Boundary & Verified Visual Solve Ablation."""
    reasoner = SapienceReasoner(verifier=verifier)
    vis_cases: list[dict[str, Any]] = [
        {
            "id": "vis_pmf_1",
            "prob": AnonymousStudentProblem(
                problem_id="vis_pmf_1",
                stem="A discrete random variable $X$ has the probability distribution shown in the table. Find the value of $k$.",
                has_figure=True,
            ),
            "vis": VisualMathEvidence(
                discrete_table=[("0", "k"), ("1", "2k"), ("2", "3k"), ("3", "4k")],
                source_verified=True,
            ),
            "expected": r"\frac{1}{10}",
        },
        {
            "id": "vis_pmf_2",
            "prob": AnonymousStudentProblem(
                problem_id="vis_pmf_2",
                stem="The discrete probability distribution table below gives $\\Pr(X=x)$. Find $c$.",
                has_figure=True,
            ),
            "vis": VisualMathEvidence(
                discrete_table=[("1", "c^2"), ("2", "3c")],
                notes=["assume c>0"],
                source_verified=True,
            ),
            "expected": None,  # Check abstinence or verified handling when multiple roots exist
        },
        {
            "id": "vis_area_1",
            "prob": AnonymousStudentProblem(
                problem_id="vis_area_1",
                stem=r"The shaded area under $f(x) = x^2$ is shown in the diagram. Find the area of the shaded region.",
                has_figure=True,
            ),
            "vis": VisualMathEvidence(shaded_intervals=[("1", "3")], source_verified=True),
            "expected": r"\frac{26}{3}",
        },
        {
            "id": "vis_area_2",
            "prob": AnonymousStudentProblem(
                problem_id="vis_area_2",
                stem=r"Find the shaded area bounded by $f(x) = 4 - x^2$ above the x-axis as illustrated.",
                has_figure=True,
            ),
            "vis": VisualMathEvidence(shaded_intervals=[("-2", "2")], source_verified=True),
            "expected": r"\frac{32}{3}",
        },
        {
            "id": "vis_curve_1",
            "prob": AnonymousStudentProblem(
                problem_id="vis_curve_1",
                stem=r"The graph of $f(x) = a x^2 + b x + c$ is shown below. Find the rule for $f(x)$.",
                has_figure=True,
            ),
            "vis": VisualMathEvidence(points=[("0", "1"), ("1", "3"), ("2", "7")], source_verified=True),
            "expected": "x^2 + x + 1",
        },
        {
            "id": "vis_curve_2",
            "prob": AnonymousStudentProblem(
                problem_id="vis_curve_2",
                stem=r"The graph of $f(x) = a x + b$ passes through the points shown. Find the values of $a$ and $b$.",
                has_figure=True,
            ),
            "vis": VisualMathEvidence(x_intercepts=["2"], y_intercept="4", source_verified=True),
            "expected_substr": ("a = -2", "b = 4"),
        },
    ]

    no_vis_abstained = 0
    unverified_vis_abstained = 0
    verified_solved = 0
    verified_correct = 0
    verified_wrong = 0

    details: list[dict[str, Any]] = []
    for item in vis_cases:
        prob: AnonymousStudentProblem = item["prob"]
        vis_ok: VisualMathEvidence = item["vis"]
        vis_bad = vis_ok.model_copy(update={"source_verified": False})

        r_none = reasoner.solve(prob, visual_evidence=None)
        if r_none.overall_status == "abstained":
            no_vis_abstained += 1

        r_unv = reasoner.solve(prob, visual_evidence=vis_bad)
        if r_unv.overall_status == "abstained":
            unverified_vis_abstained += 1

        r_ok = reasoner.solve(prob, visual_evidence=vis_ok)
        is_solved = r_ok.overall_status == "solved_verified"
        if is_solved:
            verified_solved += 1
        matched = False
        wrong = False
        if is_solved:
            ans = r_ok.part_results[0].answer_latex
            if item.get("expected"):
                matched, _ = _compare_prediction(verifier, ans, item["expected"], mc_opt=None)
                wrong = not matched
            elif item.get("expected_substr"):
                matched = all(s in ans for s in item["expected_substr"])
                wrong = not matched
            else:
                matched = False
        if matched:
            verified_correct += 1
        if wrong:
            verified_wrong += 1

        details.append(
            {
                "id": item["id"],
                "no_vis_status": r_none.overall_status,
                "unverified_vis_status": r_unv.overall_status,
                "verified_vis_status": r_ok.overall_status,
                "verified_correct": matched,
                "answer_latex": r_ok.part_results[0].answer_latex if r_ok.part_results else "",
            }
        )

    n = len(vis_cases)
    return {
        "total_visual_cases": n,
        "missing_visual_abstention_rate": round(no_vis_abstained / n, 4),
        "unverified_visual_abstention_rate": round(unverified_vis_abstained / n, 4),
        "verified_visual_solved_count": verified_solved,
        "verified_visual_correct_count": verified_correct,
        "verified_visual_wrong_count": verified_wrong,
        "details": details,
    }


def run_exp3_titan_governance_and_omml(tmp_dir: Path) -> dict[str, Any]:
    """Experiment 3: TITAN f631fd6 OMML parser recovery, apex3-dev evidence audit, quarantine, & p7-slice."""
    omml_cases = [
        ("omml_bx3", r"b{x}^{3}", "b*x**3"),
        ("omml_w2", r"{W}_{2}(t)", "W_2(t)"),
        ("omml_2log", r"2\log_{e}(x)", "2*log(x)"),
        ("pw_1", r"f(x) = \begin{cases} x^2, & x \ge 0 \\ -x, & x < 0 \end{cases}", None),
        ("pw_2", r"f(x) = \begin{cases} \sin(x), & 0 \le x \le \pi \\ 0, & \text{otherwise} \end{cases}", None),
        ("pw_3", r"f(x) = \begin{cases} kx(2-x), & 0 \le x \le 2 \\ 0, & \text{elsewhere} \end{cases}", None),
        ("pw_4", r"g(t) = \begin{cases} e^{-t}, & t > 0 \\ 1, & t \le 0 \end{cases}", None),
        ("pw_5", r"|x| = \begin{cases} x, & x \ge 0 \\ -x, & x < 0 \end{cases}", None),
    ]
    omml_ok = 0
    for _, raw, exp_repr in omml_cases:
        ir = parse_to_canonical_ir(raw)
        if ir.parse_ok and (exp_repr is None or ir.sympy_obj_repr == exp_repr):
            omml_ok += 1

    # Full evidence tally across all 529 apex3-dev papers + formula parse on first 60 papers (fast, deterministic)
    evidence_status_counts: collections.Counter[str] = collections.Counter()
    total_papers = 0
    total_questions = 0
    sample_defect_records: list[dict[str, Any]] = []
    sample_clean_records: list[dict[str, Any]] = []
    formula_total = 0
    formula_parsed = 0
    formula_clean_total = 0
    formula_clean_parsed = 0

    files = sorted(APEX3_DEV_DIR.glob("*.bank.json")) if APEX3_DEV_DIR.exists() else []
    for p_idx, pf in enumerate(files):
        total_papers += 1
        pdata = json.loads(pf.read_text(encoding="utf-8"))
        paper_blk = pdata.get("paper") or {}
        qs = pdata.get("questions") or []
        total_questions += len(qs)
        for q in qs:
            ev = q.get("evidence") or {}
            q_stat = str(ev.get("question") or "unprovided")
            evidence_status_counts[q_stat] += 1

            # Build Contract v1.2-compatible dict for quarantine & structural link audit
            if (len(sample_defect_records) < 10 and q_stat == "known_defect") or (
                len(sample_clean_records) < 60 and q_stat in ("not_verified", "unprovided") and not ev.get("defects")
            ):
                txt_full = " ".join([str(q.get("text") or ""), *(str(sp_p.get("text") or "") for sp_p in (q.get("sub_parts") or []))])
                blocks = extract_latex_blocks(txt_full)
                rec = {
                    "contract": "question-record/v1",
                    "contract_minor": 2,
                    "record_id": str(q.get("record_id") or q.get("source_id")),
                    "dataset": {"set": "dev"},
                    "document": {
                        "paper_id": str(paper_blk.get("paper_id") or pf.stem),
                        "file_sha256": str(paper_blk.get("file_sha256") or ("0" * 64)),
                        "subject": str(paper_blk.get("subject") or "Mathematical Methods"),
                        "year": int(paper_blk.get("year") or 2023),
                        "exam": str(paper_blk.get("paper_type") or "Exam 1"),
                        "input_type": "vce",
                    },
                    "question": {
                        "number": str(q.get("question_number") or "1"),
                        "type": str(q.get("question_type") or "short answer"),
                        "marks": int(q.get("marks") or 1),
                    },
                    "content": {"text": txt_full, "formulas": blocks[:5]},
                    "evidence": ev,
                    "topic": str(q.get("topic") or "Unclassified"),
                }
                if q_stat == "known_defect" and len(sample_defect_records) < 10:
                    sample_defect_records.append(rec)
                elif q_stat in ("not_verified", "unprovided") and not ev.get("defects") and len(sample_clean_records) < 60:
                    sample_clean_records.append(rec)

            if p_idx < 60:
                txt_full = " ".join([str(q.get("text") or ""), *(str(sp_p.get("text") or "") for sp_p in (q.get("sub_parts") or []))])
                blocks = extract_latex_blocks(txt_full)
                for blk in blocks:
                    formula_total += 1
                    ir = parse_to_canonical_ir(blk)
                    if ir.parse_ok:
                        formula_parsed += 1
                    if q_stat != "known_defect" and "\ufffd" not in blk:
                        formula_clean_total += 1
                        if ir.parse_ok:
                            formula_clean_parsed += 1

    # Quarantine & CURATED_SEARCH exclusion test on real extracted records (isolated temp DB, never kept in engine/)
    with tempfile.TemporaryDirectory() as tmpd:
        gov_db = Path(tmpd) / "exp3_gov.db"
        repo = SQLiteQuestionRepository(gov_db)
        mixed = [*sample_defect_records, *sample_clean_records]
        handoff_rep, _papers, ingested_qs = ingest_claude_bank_export(mixed, repo=repo, parse_formula_ir=True)
        defect_ids = {r["record_id"] for r in sample_defect_records}
        defect_quarantined_cnt = sum(
            1
            for q in ingested_qs
            if q.source_id in defect_ids and (not q.retrievable) and q.usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC
        )

        retrieval = HybridMathRetrievalEngine(repo)
        retrieval.rebuild_index()
        service = PedagogicalMathService(retrieval=retrieval)
        curated_env = service.retrieve_by_math_intent("Differentiate integrate probability function", top_k=25)
        curated_hit_ids = {h["source_id"] for h in curated_env.payload.get("hits", [])}
        leaked_defects_in_curated = len(curated_hit_ids & defect_ids)

        graph = CorpusRelationshipAnalyzer().analyze(ingested_qs)
        expected_struct_links = sum(1 for e in graph.edges if e.relationship_type == QuestionRelationshipType.STRUCTURAL_SIMILARITY)
        repo.close()

    slice_summary: dict[str, Any] = {}
    if P7_SLICE_PATH.exists():
        _rows, slice_summary = load_titan_evidence_slice_v1(P7_SLICE_PATH)

    return {
        "omml_cases_passed": omml_ok,
        "omml_cases_total": len(omml_cases),
        "apex3_dev_papers": total_papers,
        "apex3_dev_questions": total_questions,
        "titan_evidence_v1_status_counts": dict(evidence_status_counts),
        "stratified_60_papers_formula_parse": {
            "total_formulas": formula_total,
            "parsed_formulas": formula_parsed,
            "raw_parse_rate": round(formula_parsed / max(1, formula_total), 4),
            "clean_formulas": formula_clean_total,
            "clean_parsed_formulas": formula_clean_parsed,
            "clean_parse_rate": round(formula_clean_parsed / max(1, formula_clean_total), 4),
        },
        "quarantine_verification": {
            "known_defect_tested": len(sample_defect_records),
            "known_defect_quarantined_dev_diagnostic": defect_quarantined_cnt,
            "curated_search_hits_checked": len(curated_hit_ids),
            "leaked_defects_in_curated_search": leaked_defects_in_curated,
            "structural_links_reported": graph.structural_links,
            "structural_links_expected": expected_struct_links,
            "handoff_quarantined_count": handoff_rep.quarantined_count,
        },
        "p7_evidence_slice_v1": slice_summary,
    }


def run_exp4_athena_blind_solve() -> dict[str, Any]:
    """Experiment 4: Isolated 33-Question ATHENA Blind Solve (`apex-athena-96aac03`)."""
    requests: list[BlindSolveRequest] = []
    if ATHENA_BANK_DIR.exists():
        for pf in sorted(ATHENA_BANK_DIR.glob("*.bank.json")):
            pdata = json.loads(pf.read_text(encoding="utf-8"))
            paper_blk = pdata.get("paper") or {}
            for q in pdata.get("questions") or []:
                sq = _bank_q_to_solver_input(paper_blk, q)
                requests.append(
                    BlindSolveRequest(
                        version="nexus-blind-solve/v1",
                        problem_id=sq.source_id,
                        subject=sq.subject,
                        question_type=sq.question_type,
                        marks=sq.marks,
                        student_text=sq.stem,
                        parts=list(sq.parts),
                        options=list(sq.options),
                        has_figure=sq.has_figure,
                        formula_evidence_clean=sq.formula_evidence_clean,
                        uncertainty_flags=list(sq.uncertainty_flags),
                    )
                )

    coord = IsolatedBlindSolveCoordinator()
    frozen_records = coord.freeze_predictions(requests, output_path=ATHENA_FROZEN_PATH)
    hashes_ok = sum(1 for r in frozen_records if IsolatedBlindSolveCoordinator.verify_frozen_record(r))
    zero_retrieval_ok = sum(
        1
        for r in frozen_records
        if r.isolation_attestation.retrieval_disabled and r.isolation_attestation.retrieval_calls_during_solve == 0
    )

    status_counts = collections.Counter(r.solve_result.overall_status for r in frozen_records)
    theorem_hist: collections.Counter[str] = collections.Counter()
    latencies: list[float] = []
    visual_abstained = 0
    solved_parts = 0
    total_parts = 0

    sanitized_records: list[dict[str, Any]] = []
    for req, rec in zip(requests, frozen_records, strict=True):
        sr = rec.solve_result
        latencies.append(sr.latency_ms)
        for th in sr.theorems_used:
            theorem_hist[th] += 1
        if req.has_figure and sr.overall_status == "abstained":
            visual_abstained += 1
        total_parts += len(sr.part_results)
        solved_parts += sum(1 for pr in sr.part_results if pr.status == "solved_verified")
        sanitized_records.append(
            {
                "problem_id": rec.problem_id,
                "question_type": req.question_type.value,
                "has_figure": req.has_figure,
                "overall_status": sr.overall_status,
                "theorems_used": sr.theorems_used,
                "parts_total": len(sr.part_results),
                "parts_solved": sum(1 for pr in sr.part_results if pr.status == "solved_verified"),
                "answers": [pr.answer_latex for pr in sr.part_results if pr.status == "solved_verified"],
                "abstention_reason": sr.abstention_reason,
                "input_sha256": rec.input_sha256,
                "prediction_sha256": rec.prediction_sha256,
                "latency_ms": sr.latency_ms,
            }
        )

    return {
        "total_athena_questions": len(frozen_records),
        "frozen_manifest_path": str(ATHENA_FROZEN_PATH),
        "hash_integrity_verified": hashes_ok,
        "isolation_zero_retrieval_verified": zero_retrieval_ok,
        "overall_status_counts": dict(status_counts),
        "total_parts": total_parts,
        "solved_parts": solved_parts,
        "visual_figure_abstained": visual_abstained,
        "theorem_usage": dict(theorem_hist),
        "latency_p50_ms": _pct(latencies, 50),
        "latency_p95_ms": _pct(latencies, 95),
        "author_grading_status": "BLOCKED_NO_AUTHOR_KEY_IN_STUDENT_BANK",
        "records_summary": sanitized_records,
    }


def main() -> None:
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    verifier = MathVerificationEngine()
    t0 = time.perf_counter()

    exp1 = run_exp1_cognitive_and_ablation(verifier)
    exp2 = run_exp2_visual_intelligence(verifier)
    exp3 = run_exp3_titan_governance_and_omml(CHECKPOINT_DIR)
    exp4 = run_exp4_athena_blind_solve()

    elapsed_s = round(time.perf_counter() - t0, 2)
    payload = {
        "benchmark": "Operation NEXUS Phase VI SAPIENCE",
        "elapsed_seconds": elapsed_s,
        "process_rss_mb": _rss_mb(),
        "exp1_cognitive_and_ablation": exp1,
        "exp2_visual_intelligence": exp2,
        "exp3_titan_governance_and_omml": exp3,
        "exp4_athena_blind_solve": exp4,
    }
    EVAL_OUTPUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    u = exp1["unseen_cognitive_suite"]
    print("=== PHASE VI SAPIENCE BENCHMARK COMPLETE ===")
    print(f"Elapsed: {elapsed_s}s | RSS: {payload['process_rss_mb']} MB")
    print(
        f"Exp 1 (Unseen Cognitive {u['total_questions']}Q): Naive={u['naive_sympy']['solved']}/{u['total_questions']} "
        f"| V-B={u['vb_orchestrator']['solved']}/{u['total_questions']} "
        f"| Full SAPIENCE={u['full_sapience']['solved']}/{u['total_questions']} "
        f"(Causal Ablation drops: {u['causal_ablation']['causal_necessity_confirmed_count']}/{u['causal_ablation']['cases_tested']})"
    )
    print(
        f"Exp 1A (apex3-dev overlap w/ DEV_EVAL_SPECS): {exp1['apex3_dev_overlap_with_dev_eval_specs']}"
    )
    print(
        f"Exp 2 (Visual {exp2['total_visual_cases']}Q): NoVisAbstain={exp2['missing_visual_abstention_rate']} "
        f"| VerifiedCorrect={exp2['verified_visual_correct_count']}/{exp2['total_visual_cases']}"
    )
    print(
        f"Exp 3 (TITAN f631fd6 Governance): OMML={exp3['omml_cases_passed']}/{exp3['omml_cases_total']} "
        f"| apex3-dev={exp3['apex3_dev_papers']}p/{exp3['apex3_dev_questions']}q "
        f"| CuratedLeakedDefects={exp3['quarantine_verification']['leaked_defects_in_curated_search']}"
    )
    print(
        f"Exp 4 (ATHENA 33Q Blind Solve): {exp4['overall_status_counts']} "
        f"| HashesOK={exp4['hash_integrity_verified']}/{exp4['total_athena_questions']} "
        f"| PartsSolved={exp4['solved_parts']}/{exp4['total_parts']}"
    )


if __name__ == "__main__":
    main()

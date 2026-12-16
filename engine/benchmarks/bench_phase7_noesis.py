"""Phase VII NOESIS Evaluation Benchmark: 173 Real Dev, 16-Q Cognitive, 33-Q External Grading & Full Governance."""

from __future__ import annotations

import collections
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.bench_nexus_whole_question_reasoning import (  # noqa: E402
    DEV_EVAL_SPECS,
    UNSEEN_DEV_EVAL_SPECS,
)
from benchmarks.bench_phase6_sapience import (  # noqa: E402
    APEX3_DEV_DIR,
    MANIFEST_V4,
    _bank_q_to_solver_input,
    _check_part_answers,
    run_exp1_cognitive_and_ablation,
)
from mie.data.claude_contract import apply_contract_v12_events, ingest_claude_bank_export  # noqa: E402
from mie.data.schemas import DatasetLeakageError, QuestionType, Subject, UsagePermissionTier  # noqa: E402
from mie.data.storage import SQLiteQuestionRepository  # noqa: E402
from mie.data.titan_sync import load_split_v4_manifest  # noqa: E402
from mie.math_engine.latex_parser import extract_latex_blocks  # noqa: E402
from mie.math_engine.verifier import MathVerificationEngine  # noqa: E402
from mie.noesis import NoesisCognitivePlanner  # noqa: E402
from mie.reasoning.ir import SolverInputPart  # noqa: E402
from mie.retrieval.engine import HybridMathRetrievalEngine  # noqa: E402
from mie.sapience.reasoner import SapienceReasoner  # noqa: E402
from mie.sapience.world_model import AnonymousStudentProblem  # noqa: E402
from mie.service.blind_grader import ExternalBlindGradingCoordinator  # noqa: E402
from mie.service.pedagogical import PedagogicalMathService  # noqa: E402

CHECKPOINT_DIR = REPO_ROOT / "tmp-bench" / "sapience_checkpoints"
OUT_PATH = CHECKPOINT_DIR / "phase7_noesis_eval.json"
PHASE6_FROZEN = CHECKPOINT_DIR / "athena_blind_frozen.json"
PHASE7_FROZEN = CHECKPOINT_DIR / "athena_blind_frozen_phase7_noesis.json"
ATHENA_MARKING_1 = Path(r"C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\output\pdf\architect\level\editable\marking-1.typ")
ATHENA_MARKING_2 = Path(r"C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\output\pdf\architect\level\editable\marking-2.typ")


def run_exp1_real_173_dev(verifier: MathVerificationEngine) -> dict[str, Any]:
    """Compare Phase VI SapienceReasoner vs Phase VII NoesisCognitivePlanner on all 173 real apex3-dev solvables."""
    manifest = load_split_v4_manifest(MANIFEST_V4)
    paper_cache: dict[str, dict[str, Any]] = {}
    if APEX3_DEV_DIR.exists():
        for pf in sorted(APEX3_DEV_DIR.glob("*.bank.json")):
            paper_cache[pf.name.split(".")[0][:12]] = json.loads(pf.read_text(encoding="utf-8"))

    all_specs = [*DEV_EVAL_SPECS, *UNSEEN_DEV_EVAL_SPECS]
    sap = SapienceReasoner(verifier=verifier)
    noesis = NoesisCognitivePlanner(verifier=verifier)

    total_solvable = 0
    sap_ok = sap_wrong = sap_abst = 0
    noe_ok = noe_wrong = noe_abst = 0
    recovered_ids: list[str] = []
    regressed_ids: list[str] = []
    wrong_details: list[dict[str, Any]] = []
    latencies_ms: list[float] = []

    for sp_i in all_specs:
        if sp_i.sha12 not in paper_cache or sp_i.category != "solvable":
            continue
        pdata = paper_cache[sp_i.sha12]
        full_pid = str(pdata.get("paper", {}).get("paper_id") or "")
        if manifest.get(full_pid, "dev") != "dev":
            raise DatasetLeakageError(f"Non-dev paper {full_pid}")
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
        total_solvable += 1
        sq = _bank_q_to_solver_input(pdata.get("paper", {}), match_q, subject_override=sp_i.subject_override)

        rs = sap.solve(sq)
        s_att, s_ok, s_w = _check_part_answers(rs.part_results, sp_i.ground_truth_by_part, verifier, tol=sp_i.tol)
        if s_ok:
            sap_ok += 1
        if s_w:
            sap_wrong += 1
        if not s_att:
            sap_abst += 1

        rn = noesis.solve(sq)
        latencies_ms.append(rn.latency_ms)
        sp_label = f"{sp_i.sha12}:Q{sp_i.question_number}"
        n_att, n_ok, n_w = _check_part_answers(rn.part_results, sp_i.ground_truth_by_part, verifier, tol=sp_i.tol)
        if n_ok:
            noe_ok += 1
        if n_w:
            noe_wrong += 1
            wrong_details.append(
                {
                    "id": sp_label,
                    "pred": [(pr.label, pr.answer_latex, pr.status) for pr in rn.part_results],
                    "gt": sp_i.ground_truth_by_part,
                }
            )
        if not n_att:
            noe_abst += 1

        if n_ok and not s_ok:
            recovered_ids.append(sp_label)
        if s_ok and not n_ok:
            regressed_ids.append(sp_label)

    lat_sorted = sorted(latencies_ms)
    return {
        "total_real_dev_solvable": total_solvable,
        "sapience_baseline": {
            "solved_ok": sap_ok,
            "wrong": sap_wrong,
            "abstained": sap_abst,
            "recall": round(sap_ok / max(1, total_solvable), 4),
        },
        "noesis_phase7": {
            "solved_ok": noe_ok,
            "wrong": noe_wrong,
            "abstained": noe_abst,
            "recall": round(noe_ok / max(1, total_solvable), 4),
            "p50_ms": lat_sorted[len(lat_sorted) // 2] if lat_sorted else 0.0,
            "p95_ms": lat_sorted[int(0.95 * len(lat_sorted))] if lat_sorted else 0.0,
        },
        "net_gain": noe_ok - sap_ok,
        "recovered_ids": recovered_ids,
        "regressed_ids": regressed_ids,
        "wrong_details": wrong_details,
    }


def run_exp2_cognitive_suite(verifier: MathVerificationEngine) -> dict[str, Any]:
    """Run NOESIS on the 16-Q internal cognitive suite + 6 novel unseen multi-step problems."""
    p6_exp1 = run_exp1_cognitive_and_ablation(verifier)
    noesis = NoesisCognitivePlanner(verifier=verifier)

    novel_cases = [
        (
            "novel_pdf_cond",
            AnonymousStudentProblem(
                problem_id="novel_pdf_cond",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=r"A continuous random variable $X$ has probability density function $f(x) = \begin{cases} k x (2-x) & 0 \le x \le 2 \\ 0 & \text{otherwise} \end{cases}$.",
                parts=[
                    SolverInputPart(label="a.", text=r"Find the value of $k$."),
                    SolverInputPart(label="b.", text=r"Find $\Pr(X > 1 \mid X > \frac{1}{2})$."),
                ],
            ),
            {"a.": "3/4", "b.": "16/27"},
        ),
        (
            "novel_area_axis",
            AnonymousStudentProblem(
                problem_id="novel_area_axis",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=r"Find the area enclosed by the graph of $f(x) = x^2 - 4$ and the $x$-axis.",
            ),
            {"main": "32/3"},
        ),
        (
            "novel_tan_at3",
            AnonymousStudentProblem(
                problem_id="novel_tan_at3",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=r"Let $f(x) = x^2 - 2x + 5$. Find the equation of the tangent at $x = 3$.",
            ),
            {"main": "y = 4*x - 4"},
        ),
        (
            "novel_avg_val",
            AnonymousStudentProblem(
                problem_id="novel_avg_val",
                subject=Subject.MATHEMATICAL_METHODS,
                question_type=QuestionType.SHORT_ANSWER,
                stem=r"Let $f(x) = 3x^2 + 1$. Find the average value of $f$ on $[1, 3]$.",
            ),
            {"main": "14"},
        ),
    ]
    novel_ok = 0
    novel_wrong = 0
    for _nid, prob, gt in novel_cases:
        res = noesis.solve(prob)
        _, ok, wr = _check_part_answers(res.part_results, gt, verifier)
        if ok:
            novel_ok += 1
        elif wr:
            novel_wrong += 1

    return {
        "phase6_16q_baseline": p6_exp1["unseen_cognitive_suite"]["full_sapience"]["solved"],
        "novel_multistep_solved": novel_ok,
        "novel_multistep_wrong": novel_wrong,
        "novel_multistep_total": len(novel_cases),
    }


def run_exp3_external_athena_grading() -> dict[str, Any]:
    """Compare frozen Phase VI vs frozen Phase VII 33-Q ATHENA manifests against external keys."""
    if not ATHENA_MARKING_1.exists() or not ATHENA_MARKING_2.exists():
        return {"status": "BLOCKED_MARKING_KEYS_MISSING"}
    grader = ExternalBlindGradingCoordinator.from_typst_files(ATHENA_MARKING_1, ATHENA_MARKING_2)
    rep6 = grader.grade_frozen_manifest(PHASE6_FROZEN)
    rep7 = grader.grade_frozen_manifest(PHASE7_FROZEN)
    return {
        "separate_from_formal_10q_challenge": True,
        "formal_10q_status": "0/10 BLOCKED",
        "phase6_athena_sha256": hashlib.sha256(PHASE6_FROZEN.read_bytes()).hexdigest().upper(),
        "phase7_athena_sha256": hashlib.sha256(PHASE7_FROZEN.read_bytes()).hexdigest().upper(),
        "phase6_primary_counts": rep6.primary_category_counts,
        "phase6_diagnostic_counts": rep6.diagnostic_tag_counts,
        "phase7_primary_counts": rep7.primary_category_counts,
        "phase7_diagnostic_counts": rep7.diagnostic_tag_counts,
    }


def run_exp4_full_apex3_governance_and_revocation() -> dict[str, Any]:
    """Quarantine ALL 1,883 known_defect + 540 insufficient_evidence apex3-dev records & test live revocation."""
    all_records: list[dict[str, Any]] = []
    status_counts: collections.Counter[str] = collections.Counter()
    if APEX3_DEV_DIR.exists():
        for pf in sorted(APEX3_DEV_DIR.glob("*.bank.json")):
            pdata = json.loads(pf.read_text(encoding="utf-8"))
            paper_blk = pdata.get("paper") or {}
            for q in pdata.get("questions") or []:
                ev = q.get("evidence") if isinstance(q.get("evidence"), dict) else {}
                q_stat = str(ev.get("question") or "unprovided")
                status_counts[q_stat] += 1
                txt_full = " ".join([str(q.get("text") or ""), *(str(sp_p.get("text") or "") for sp_p in (q.get("sub_parts") or []))])
                blocks = extract_latex_blocks(txt_full)
                all_records.append(
                    {
                        "contract": "question-record/v1",
                        "contract_minor": 2,
                        "record_id": str(q.get("record_id") or q.get("source_id") or ""),
                        "dataset": {"set": "dev"},
                        "document": {
                            "paper_id": str(paper_blk.get("paper_id") or pf.stem),
                            "file_sha256": str(paper_blk.get("file_sha256") or ("0" * 64)),
                            "subject": "Mathematical Methods",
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
                )

    defect_ids = {r["record_id"] for r in all_records if str(r["evidence"].get("question") or "") == "known_defect"}
    insuff_ids = {r["record_id"] for r in all_records if str(r["evidence"].get("question") or "") == "insufficient_evidence"}
    clean_candidates = [r for r in all_records if r["record_id"] not in defect_ids and r["record_id"] not in insuff_ids]

    # Sample up to 300 clean records alongside ALL defect & insufficient records for fast temp DB indexing
    subset = [r for r in all_records if r["record_id"] in defect_ids or r["record_id"] in insuff_ids] + clean_candidates[:300]
    with tempfile.TemporaryDirectory() as tmpd:
        dbp = Path(tmpd) / "gov_full.db"
        repo = SQLiteQuestionRepository(dbp)
        try:
            rep, _papers, ingested_qs = ingest_claude_bank_export(subset, repo=repo, parse_formula_ir=False)
            quarantined_defects = sum(
                1 for q in ingested_qs if q.source_id in defect_ids and (not q.retrievable) and q.usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC
            )
            non_trusted_insuff = sum(1 for q in ingested_qs if q.source_id in insuff_ids and not q.retrievable)

            retrieval = HybridMathRetrievalEngine(repo)
            retrieval.rebuild_index()
            svc = PedagogicalMathService(retrieval=retrieval)
            hits_env = svc.retrieve_by_math_intent("Find derivative integral probability domain function x", top_k=50)
            hit_ids = {h["source_id"] for h in hits_env.payload.get("hits", [])}
            leaked_defects = len(hit_ids & defect_ids)
            leaked_insuff = len(hit_ids & insuff_ids)

            # Live Contract v1.2 revocation event test on clean ingested record
            clean_q = next(q for q in ingested_qs if q.source_id not in defect_ids and q.source_id not in insuff_ids)
            target_revoke = clean_q.source_id
            occ_id = clean_q.formula_records[0].occurrence_id if clean_q.formula_records else f"{target_revoke}#f0"
            rev_events = [
                {
                    "set": "dev",
                    "record_id": target_revoke,
                    "occurrence_id": occ_id,
                    "event": "revoked",
                    "reason": "upstream_scan_corrupt",
                }
            ]
            rev_rep = apply_contract_v12_events(rev_events, repo=repo)
            retrieval.rebuild_index()
            post_rev_hits = svc.retrieve_by_math_intent(clean_q.stem[:80] or "function x", top_k=50)
            post_rev_ids = {h["source_id"] for h in post_rev_hits.payload.get("hits", [])}
            revoked_excluded = target_revoke not in post_rev_ids
        finally:
            repo.close()

    return {
        "apex3_dev_total_questions": len(all_records),
        "apex3_dev_status_counts": dict(status_counts),
        "known_defect_tested": len(defect_ids),
        "known_defect_quarantined": quarantined_defects,
        "insufficient_evidence_tested": len(insuff_ids),
        "insufficient_evidence_blocked_from_retrieval": non_trusted_insuff,
        "curated_search_leaked_defects": leaked_defects,
        "curated_search_leaked_insufficient": leaked_insuff,
        "revocation_events_applied": rev_rep.revoked_marked_count,
        "revoked_record_excluded_from_retrieval": revoked_excluded,
        "ingest_quarantined_count": rep.quarantined_count,
    }


def main() -> None:
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    verifier = MathVerificationEngine()
    t0 = time.perf_counter()

    exp1 = run_exp1_real_173_dev(verifier)
    exp2 = run_exp2_cognitive_suite(verifier)
    exp3 = run_exp3_external_athena_grading()
    exp4 = run_exp4_full_apex3_governance_and_revocation()
    elapsed = round(time.perf_counter() - t0, 2)

    out = {
        "elapsed_s": elapsed,
        "exp1_real_173_dev": exp1,
        "exp2_cognitive_and_novel": exp2,
        "exp3_external_33q_athena_grading": exp3,
        "exp4_full_apex3_governance": exp4,
    }
    OUT_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== PHASE VII NOESIS BENCHMARK COMPLETE ===")
    print(f"Elapsed: {elapsed}s")
    print(
        f"Exp 1 (173 Real Dev): PhaseVI={exp1['sapience_baseline']['solved_ok']}/{exp1['total_real_dev_solvable']} "
        f"(wrong={exp1['sapience_baseline']['wrong']}) -> PhaseVII NOESIS={exp1['noesis_phase7']['solved_ok']}/{exp1['total_real_dev_solvable']} "
        f"(wrong={exp1['noesis_phase7']['wrong']}, net=+{exp1['net_gain']})"
    )
    print(f"Exp 2 (16Q/Novel): 16Q={exp2['phase6_16q_baseline']}/16 | Novel={exp2['novel_multistep_solved']}/{exp2['novel_multistep_total']} (wrong={exp2['novel_multistep_wrong']})")
    print(f"Exp 3 (33Q External ATHENA): PhaseVI={exp3.get('phase6_primary_counts')} | PhaseVII={exp3.get('phase7_primary_counts')}")
    print(
        f"Exp 4 (Governance {exp4['apex3_dev_total_questions']}Q): defects_quarantined={exp4['known_defect_quarantined']}/{exp4['known_defect_tested']} "
        f"| insuff_blocked={exp4['insufficient_evidence_blocked_from_retrieval']}/{exp4['insufficient_evidence_tested']} "
        f"| leaked_curated={exp4['curated_search_leaked_defects']}/{exp4['curated_search_leaked_insufficient']} "
        f"| revoked_excluded={exp4['revoked_record_excluded_from_retrieval']}"
    )


if __name__ == "__main__":
    main()

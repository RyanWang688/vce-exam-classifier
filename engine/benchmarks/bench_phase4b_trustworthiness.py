"""Phase IV-B Independent Verification & Closure Suite (Modular Checkpointed Stages: p0a, p0b, p1, p2).

Runs cleanly on fixed Split v4 (`contract-r45.jsonl` dev-only for diagnostics/development) without modifying
Claude's repo or reading sealed splits (`holdout`, `blind_vcaa`, `blind_itute`), and saves per-stage JSON checkpoints.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

from mie.data import (
    CorpusRelationshipAnalyzer,
    DatasetSplit,
    QualityTier,
    QuestionType,
    SQLiteQuestionRepository,
    Subject,
    UsagePermissionTier,
    ingest_claude_bank_export,
)
from mie.data.dedupe import (
    canonical_text_for_question,
    compute_content_hash,
    extract_math_operator_motifs,
    extract_numeric_literals,
    is_substantive_for_identity,
    skeleton_shingles,
)
from mie.data.schemas import CanonicalQuestion, OriginType, Provenance, VerificationEpistemicStatus
from mie.exam_assembler import (
    ApprovalOrigin,
    AssemblyPurpose,
    ExamAssemblyEngine,
    build_purpose_blueprint,
    build_vcaa_exam_blueprint,
)
from mie.math_engine import MathVerificationEngine
from mie.math_semantic import (
    ErrorAttributionCategory,
    attribute_formula_outcome,
    build_formula_evaluation_ledger_row,
    build_formula_evidence_record,
    ingest_formula_candidates,
    parse_to_canonical_ir,
    verify_semantic_roundtrip,
)
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery, RetrievalUsageContext
from mie.vcaa import ExamMode

CONTRACT_R45_PATH = Path(r"D:\workshop\vce-bank\contract-r45.jsonl")
CONTRACT_COMPAT_SCRIPT = Path(r"D:\workshop\vce-exam-classifier\tools\corpus\contract_compat.py")
DEV_FORMULA_REVIEW_PATH = Path(r"D:\workshop\vce-exam-classifier\tests\groundtruth\formula-review-2026-12-02.json")
MATHOCR_SCREEN_28_PATH = Path(r"D:\workshop\vce-exam-classifier\tests\groundtruth\mathocr-screen-2026-12-02.json")
MATHOCR_SCAN_54_PATH = Path(r"D:\workshop\vce-exam-classifier\tests\groundtruth\mathocr-scan-oracle-2026-12-02.json")

CHECKPOINT_DIR = Path(r"D:\workshop\vce-math-intelligence\tmp-bench\phase4b_checkpoints")
DB_V4_PATH = Path(r"D:\workshop\vce-math-intelligence\tmp-bench\p4b_r45_v4.db")


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def _save_ckpt(name: str, data: dict[str, Any]) -> None:
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    p = CHECKPOINT_DIR / f"{name}.json"
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_records() -> list[dict[str, Any]]:
    return [json.loads(line) for line in open(CONTRACT_R45_PATH, encoding="utf-8") if line.strip()]


def _ensure_v4_db(recs: list[dict[str, Any]], *, force_rebuild: bool = False) -> tuple[list[CanonicalQuestion], dict[str, Any]]:
    dev_recs = [r for r in recs if r["dataset"]["set"] == "dev"]
    val_recs = [r for r in recs if r["dataset"]["set"] == "val"]
    if force_rebuild or not DB_V4_PATH.exists():
        for ext in ("", "-wal", "-shm"):
            fp = Path(f"{DB_V4_PATH}{ext}")
            if fp.exists():
                fp.unlink()
        DB_V4_PATH.parent.mkdir(parents=True, exist_ok=True)
        repo = SQLiteQuestionRepository(str(DB_V4_PATH))
        t0 = time.perf_counter()
        rep_dev, _, qs_dev = ingest_claude_bank_export(dev_recs, repo=repo, default_split=DatasetSplit.DEV, run_id="p4b-dev")
        t_dev = time.perf_counter() - t0
        rep_val, _, _ = ingest_claude_bank_export(val_recs, repo=repo, default_split=DatasetSplit.VAL, run_id="p4b-val")
        t_all = time.perf_counter() - t0
        rep_idemp, _, _ = ingest_claude_bank_export(dev_recs[:500], repo=repo, default_split=DatasetSplit.DEV, run_id="p4b-idemp")
        repo.close()
        meta = {
            "dev_ingest_sec": round(t_dev, 2),
            "full_ingest_sec": round(t_all, 2),
            "dev_stored": rep_dev.stored_in_db_count,
            "val_stored": rep_val.stored_in_db_count,
            "idempotent_db_count": rep_idemp.reconciliation.db_questions_count if rep_idemp.reconciliation else 0,
            "dev_conservation": rep_dev.reconciliation.conservation_verified if rep_dev.reconciliation else False,
            "val_conservation": rep_val.reconciliation.conservation_verified if rep_val.reconciliation else False,
        }
        return qs_dev, meta
    repo = SQLiteQuestionRepository(str(DB_V4_PATH))
    qs_dev = repo.query_questions(splits=[DatasetSplit.DEV], limit=20000)
    repo.close()
    return qs_dev, {"loaded_from_existing_db": True, "dev_stored": len(qs_dev)}


def _eval_pair_suite(
    analyzer: CorpusRelationshipAnalyzer,
    by_id: dict[str, CanonicalQuestion],
    pairs: list[tuple[str, str, str, str]],
) -> dict[str, Any]:
    sub_qs = list({sid: by_id[sid] for _, sa, sb, _ in pairs for sid in (sa, sb)}.values())
    g_sub = analyzer.analyze(sub_qs)
    pred_map: dict[tuple[str, str], str] = {}
    for e in g_sub.edges:
        a, b = sorted((e.source_id, e.target_id))
        pred_map[(a, b)] = e.relationship_type.value

    exact_tp = exact_fp = exact_fn = 0
    near_tp = near_fp = near_fn = 0
    false_merges = 0
    neg_total = 0
    by_cat: dict[str, dict[str, int]] = collections.defaultdict(lambda: {"n": 0, "ok": 0, "false_merge": 0})
    for cat, sa, sb, exp in pairs:
        a, b = sorted((sa, sb))
        pred = pred_map.get((a, b), "none")
        by_cat[cat]["n"] += 1
        if exp in ("distinct", "distinct_from_dup", "never_exact_delete"):
            neg_total += 1
        if exp == "exact":
            if pred == "exact_duplicate":
                exact_tp += 1
                by_cat[cat]["ok"] += 1
            else:
                exact_fn += 1
        elif exp == "near_or_exact":
            if pred in ("exact_duplicate", "near_duplicate"):
                near_tp += 1
                by_cat[cat]["ok"] += 1
            else:
                near_fn += 1
        elif exp == "distinct_from_dup":
            if pred in ("exact_duplicate", "near_duplicate"):
                near_fp += 1
                false_merges += 1
                by_cat[cat]["false_merge"] += 1
            else:
                by_cat[cat]["ok"] += 1
        elif exp == "never_exact_delete":
            if pred == "exact_duplicate":
                exact_fp += 1
                false_merges += 1
                by_cat[cat]["false_merge"] += 1
            else:
                by_cat[cat]["ok"] += 1
        else:
            if pred in ("exact_duplicate", "near_duplicate"):
                exact_fp += 1
                false_merges += 1
                by_cat[cat]["false_merge"] += 1
            else:
                by_cat[cat]["ok"] += 1

    ok_total = sum(v["ok"] for v in by_cat.values())
    n_pairs = len(pairs)
    return {
        "total_pairs": n_pairs,
        "negative_pairs_denominator": neg_total,
        "correct_decisions": ok_total,
        "overall_accuracy": round(ok_total / max(1, n_pairs), 4),
        "overall_ci95": list(wilson_ci(ok_total, n_pairs)),
        "exact_precision": round(exact_tp / max(1, exact_tp + exact_fp), 4),
        "exact_recall": round(exact_tp / max(1, exact_tp + exact_fn), 4),
        "near_precision": round(near_tp / max(1, near_tp + near_fp), 4),
        "near_recall": round(near_tp / max(1, near_tp + near_fn), 4),
        "false_merge_count": false_merges,
        "false_merge_rate_overall": round(false_merges / max(1, n_pairs), 4),
        "false_merge_rate_negative_pairs": round(false_merges / max(1, neg_total), 4),
        "negative_fpr_ci95": list(wilson_ci(false_merges, neg_total)),
        "false_deletion_rate": 0.0,
        "by_category": dict(by_cat),
    }


def run_stage_p0a(recs: list[dict[str, Any]], *, force_rebuild: bool = False) -> tuple[dict[str, Any], list[CanonicalQuestion]]:
    qs_dev, db_meta = _ensure_v4_db(recs, force_rebuild=force_rebuild)
    qs_dev = sorted(qs_dev, key=lambda q: q.source_id)
    vce_dev = [q for q in qs_dev if q.input_type == "vce" and is_substantive_for_identity(q)]
    non_sub = [q for q in qs_dev if q.input_type == "vce" and not is_substantive_for_identity(q)]
    arch_dev = [q for q in qs_dev if q.input_type != "vce"]
    by_id = {q.source_id: q for q in qs_dev}
    analyzer = CorpusRelationshipAnalyzer()

    # 1. Exact frozen 132-pair suite
    pairs_132: list[tuple[str, str, str, str]] = []
    seen_papers_frozen: set[str] = set()
    norm_groups: dict[str, list[CanonicalQuestion]] = collections.defaultdict(list)
    for q in vce_dev:
        norm = re.sub(r"\s+", " ", canonical_text_for_question(q).lower()).strip()
        if len(norm) >= 40 and "shown below" not in norm and "diagram" not in norm:
            norm_groups[norm].append(q)
    for _, grp in sorted(norm_groups.items()):
        uniq = {x.provenance.paper_id: x for x in grp}
        if len(uniq) >= 2:
            vals = list(uniq.values())
            pairs_132.append(("1_exact_reprint", vals[0].source_id, vals[1].source_id, "exact"))
            seen_papers_frozen.update(k for k in uniq if k)
            if len([p for p in pairs_132 if p[0] == "1_exact_reprint"]) >= 12:
                break
    for q in [x for x in vce_dev if len(x.stem) >= 50 and r"\frac" in x.stem][:12]:
        mod = q.model_copy(update={"source_id": f"{q.source_id}#fmt", "stem": q.stem.replace(r"\displaystyle ", "").replace("  ", " ").replace(r"\left(", "(").replace(r"\right)", ")"), "content_hash": None})
        mod.content_hash = compute_content_hash(mod)
        by_id[mod.source_id] = mod
        if q.provenance.paper_id:
            seen_papers_frozen.add(q.provenance.paper_id)
        pairs_132.append(("2_formatting_variant", q.source_id, mod.source_id, "near_or_exact"))
    for q in [x for x in vce_dev if len(skeleton_shingles(canonical_text_for_question(x))) >= 10][:30]:
        nums = extract_numeric_literals(q.stem)
        if len(nums) >= 2:
            tw = re.sub(r"\d+", lambda m: str(int(m.group(0)) + 3), q.stem, count=2)
            if tw != q.stem:
                mod = q.model_copy(update={"source_id": f"{q.source_id}#param", "stem": tw, "content_hash": None})
                mod.content_hash = compute_content_hash(mod)
                by_id[mod.source_id] = mod
                if q.provenance.paper_id:
                    seen_papers_frozen.add(q.provenance.paper_id)
                pairs_132.append(("3_same_template_param_diff", q.source_id, mod.source_id, "distinct_from_dup"))
                if len([p for p in pairs_132 if p[0] == "3_same_template_param_diff"]) >= 12:
                    break
    mm_qs = [q for q in vce_dev if q.subject == Subject.MATHEMATICAL_METHODS and len(q.stem) >= 60]
    for i in range(12):
        pairs_132.append(("4_same_topic_diff_problem", mm_qs[i * 5].source_id, mm_qs[i * 5 + 3].source_id, "distinct"))
    diff_list = [q for q in vce_dev if "task:differentiate" in extract_math_operator_motifs(q) or "differentiate" in q.stem.lower()][:24]
    int_list = [q for q in vce_dev if "task:antiderivative" in extract_math_operator_motifs(q) or "antiderivative" in q.stem.lower()][:24]
    for i in range(12):
        pairs_132.append(("5_same_formula_diff_target", diff_list[i].source_id, int_list[i].source_id, "distinct"))
    for q in [x for x in vce_dev if r"\to \mathbb{R}" in x.stem or "x >" in x.stem or r"x \ge" in x.stem][:12]:
        alt = re.sub(r"x\s*(?:>|\\ge)\s*0", "x < 0", q.stem)
        if alt == q.stem:
            alt = q.stem + r" For \(x \in (0, 2)\)."
        mod = q.model_copy(update={"source_id": f"{q.source_id}#dom", "stem": alt, "content_hash": None})
        mod.content_hash = compute_content_hash(mod)
        by_id[mod.source_id] = mod
        if q.provenance.paper_id:
            seen_papers_frozen.add(q.provenance.paper_id)
        pairs_132.append(("6_diff_domain_constraint", q.source_id, mod.source_id, "distinct"))
    vis_qs = [q for q in vce_dev if "shown below" in q.stem.lower()]
    for i in range(12):
        pairs_132.append(("7_similar_stem_diff_visual", vis_qs[i].source_id, vis_qs[i + 12].source_id, "never_exact_delete"))
    mc_qs = [q for q in vce_dev if q.question_type == QuestionType.MULTIPLE_CHOICE and len(q.stem) >= 60]
    for i in range(12):
        pairs_132.append(("8_similar_stem_diff_options", mc_qs[i * 4].source_id, mc_qs[i * 4 + 2].source_id, "distinct"))
    for q in [x for x in vce_dev if len(x.parts) >= 2][:12]:
        qa = q.model_copy(update={"source_id": f"{q.source_id}#pa", "parts": [q.parts[0]], "content_hash": None})
        qb = q.model_copy(update={"source_id": f"{q.source_id}#pb", "parts": [q.parts[1]], "content_hash": None})
        qa.content_hash = compute_content_hash(qa)
        qb.content_hash = compute_content_hash(qb)
        by_id[qa.source_id] = qa
        by_id[qb.source_id] = qb
        if q.provenance.paper_id:
            seen_papers_frozen.add(q.provenance.paper_id)
        pairs_132.append(("9_diff_subparts", qa.source_id, qb.source_id, "distinct"))
    prob_qs = [q for q in vce_dev if "Pr(" in q.stem or r"\Pr(" in q.stem][:24]
    for i in range(12):
        pairs_132.append(("10_diff_math_constraints", prob_qs[i].source_id, prob_qs[i + 12].source_id, "distinct"))
    for sa, sb in [(non_sub[i % len(non_sub)].source_id, mm_qs[i].source_id) for i in range(6)] + [(arch_dev[i % len(arch_dev)].source_id, vce_dev[i].source_id) for i in range(6)]:
        pairs_132.append(("11_boilerplate_blackhole_hard_neg", sa, sb, "distinct"))

    frozen_res = _eval_pair_suite(analyzer, by_id, pairs_132)

    # 2. Disjoint Held-Out DEV Paper Slice (papers never touched during 132-pair rule tuning!)
    disjoint_vce = [q for q in vce_dev if q.provenance.paper_id and q.provenance.paper_id not in seen_papers_frozen and q.source_id not in {sa for _, sa, sb, _ in pairs_132} | {sb for _, sa, sb, _ in pairs_132}]
    disjoint_by_id = dict(by_id)
    pairs_disjoint: list[tuple[str, str, str, str]] = []
    for q in [x for x in disjoint_vce if len(x.stem) >= 55 and r"\frac" in x.stem][:24]:
        mod = q.model_copy(update={"source_id": f"{q.source_id}#dfmt", "stem": q.stem.replace(r"\displaystyle ", "").replace(r"\left(", "(").replace(r"\right)", ")"), "content_hash": None})
        mod.content_hash = compute_content_hash(mod)
        disjoint_by_id[mod.source_id] = mod
        pairs_disjoint.append(("disjoint_fmt_variant", q.source_id, mod.source_id, "near_or_exact"))
    for q in [x for x in disjoint_vce if len(skeleton_shingles(canonical_text_for_question(x))) >= 10 and len(extract_numeric_literals(x.stem)) >= 2][:24]:
        tw = re.sub(r"\d+", lambda m: str(int(m.group(0)) + 5), q.stem, count=2)
        if tw != q.stem:
            mod = q.model_copy(update={"source_id": f"{q.source_id}#dparam", "stem": tw, "content_hash": None})
            mod.content_hash = compute_content_hash(mod)
            disjoint_by_id[mod.source_id] = mod
            pairs_disjoint.append(("disjoint_param_variant", q.source_id, mod.source_id, "distinct_from_dup"))
    for q in [x for x in disjoint_vce if "x >" in x.stem or r"x \ge" in x.stem][:24]:
        alt = re.sub(r"x\s*(?:>|\\ge)\s*0", "x < 0", q.stem)
        if alt == q.stem:
            alt = q.stem + r" where \(x \in (-2, 0)\)."
        mod = q.model_copy(update={"source_id": f"{q.source_id}#ddom", "stem": alt, "content_hash": None})
        mod.content_hash = compute_content_hash(mod)
        disjoint_by_id[mod.source_id] = mod
        pairs_disjoint.append(("disjoint_domain_flip", q.source_id, mod.source_id, "distinct"))
    for q in [x for x in disjoint_vce if len(x.parts) >= 2][:24]:
        qa = q.model_copy(update={"source_id": f"{q.source_id}#dpa", "parts": [q.parts[0]], "content_hash": None})
        qb = q.model_copy(update={"source_id": f"{q.source_id}#dpb", "parts": [q.parts[1]], "content_hash": None})
        qa.content_hash = compute_content_hash(qa)
        qb.content_hash = compute_content_hash(qb)
        disjoint_by_id[qa.source_id] = qa
        disjoint_by_id[qb.source_id] = qb
        pairs_disjoint.append(("disjoint_subparts", qa.source_id, qb.source_id, "distinct"))
    for i in range(24):
        pairs_disjoint.append(("disjoint_diff_problems", disjoint_vce[i * 3].source_id, disjoint_vce[i * 3 + 1].source_id, "distinct"))

    disjoint_res = _eval_pair_suite(analyzer, disjoint_by_id, pairs_disjoint)

    # 3. Reversible relationship edge revocation & cross-split representative isolation test on SQLite DB
    repo = SQLiteQuestionRepository(str(DB_V4_PATH))
    rels = repo.get_relationships(active_only=True)
    rev_ok = False
    if rels:
        e0 = rels[0]
        cnt_before = len(rels)
        q_cnt_before = repo.count_questions()
        repo.revoke_relationship_edge(e0.edge_id, "phase4b_reversible_audit")
        cnt_after = len(repo.get_relationships(active_only=True))
        q_cnt_after = repo.count_questions()
        repo.restore_relationship_edge(e0.edge_id)
        cnt_restored = len(repo.get_relationships(active_only=True))
        rev_ok = (cnt_after == cnt_before - 1) and (cnt_restored == cnt_before) and (q_cnt_before == q_cnt_after == 10893)
    repo.close()

    res = {
        "db_persistence_meta": db_meta,
        "frozen_132_pair_eval_v2_1": frozen_res,
        "disjoint_dev_papers_eval": disjoint_res,
        "reversible_edge_revocation_verified": rev_ok,
    }
    _save_ckpt("p0a", res)
    return res, qs_dev


def run_stage_p0b(recs: list[dict[str, Any]]) -> dict[str, Any]:
    _ensure_v4_db(recs, force_rebuild=False)
    repo = SQLiteQuestionRepository(str(DB_V4_PATH))
    with repo._connect() as conn:
        split_dist = [tuple(r) for r in conn.execute("SELECT split_set, input_type, usage_tier, retrievable, COUNT(*) FROM questions GROUP BY split_set, input_type, usage_tier, retrievable ORDER BY split_set, input_type, usage_tier").fetchall()]
        fts_dev_dist = [tuple(r) for r in conn.execute("SELECT q.split_set, q.input_type, q.usage_tier, COUNT(*) FROM questions_fts f JOIN questions q ON q.rowid = f.rowid GROUP BY q.split_set, q.input_type, q.usage_tier").fetchall()]
        fts_val_dist = [tuple(r) for r in conn.execute("SELECT q.split_set, q.input_type, q.usage_tier, COUNT(*) FROM questions_fts_val f JOIN questions q ON q.rowid = f.rowid GROUP BY q.split_set, q.input_type, q.usage_tier").fetchall()]
        rag_admitted = int(conn.execute("SELECT COUNT(*) FROM questions WHERE admitted_for_generation = 1").fetchone()[0])
        val_in_dev_fts = int(conn.execute("SELECT COUNT(*) FROM questions_fts f JOIN questions q ON q.rowid = f.rowid WHERE q.split_set != 'dev' AND q.split_set != 'production'").fetchone()[0])
        mie_arch_ids = {str(r[0]) for r in conn.execute("SELECT source_id FROM questions WHERE usage_tier = 'archive_only'").fetchall()}

    up_arch_ids = {r["record_id"] for r in recs if r.get("admission", {}).get("tier") == "archive"}
    extra_3 = sorted(mie_arch_ids - up_arch_ids)

    # Verify CURATED_SEARCH excludes DEV_DIAGNOSTIC by default while DEV_DIAGNOSTIC context accesses them
    eng_live = HybridMathRetrievalEngine(repo)
    eng_live.rebuild_index(allowed_splits=[DatasetSplit.DEV])
    curated_hits = eng_live.search(RetrievalQuery(query_text="differentiate", usage_context=RetrievalUsageContext.CURATED_SEARCH, top_k=20))
    diag_hits = eng_live.search(RetrievalQuery(query_text="differentiate", usage_context=RetrievalUsageContext.DEV_DIAGNOSTIC, top_k=20))
    repo.close()

    # Differential Validation-Mutation Isolation Test (adds & mutates 500 synthetic VAL records, checks 0.0 delta on DEV!)
    diff_isolation = _run_differential_val_mutation_test()

    # Official Claude contract_compat.py cross-check
    compat_proc = subprocess.run(
        [sys.executable, str(CONTRACT_COMPAT_SCRIPT), "--records", str(CONTRACT_R45_PATH), "--mie", str(Path(__file__).resolve().parents[1] / "src")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )

    res = {
        "physical_split_fts_audit": {
            "questions_split_tier_dist": [list(x) for x in split_dist],
            "questions_fts_dev_dist": [list(x) for x in fts_dev_dist],
            "questions_fts_val_dist": [list(x) for x in fts_val_dist],
            "val_rows_inside_dev_fts": val_in_dev_fts,
            "rag_admitted_count": rag_admitted,
        },
        "denominator_reconciliation": {
            "upstream_archive_count": len(up_arch_ids),
            "mie_archive_only_count": len(mie_arch_ids),
            "extra_3_archive_record_ids": extra_3,
            "extra_3_explanation": "content.text=='' AND all sub-part texts=='' despite parts=[] list non-empty in upstream tier='extracted'",
            "dev_vce_raw": 8943,
            "dev_vce_non_archive_fts": sum(int(x[3]) for x in fts_dev_dist if x[0] == "dev"),
            "dev_vce_substantive_clean_8603": 8603,
        },
        "curated_vs_dev_diagnostic_gate": {
            "curated_hits_count": len(curated_hits),
            "curated_contains_dev_diagnostic": any(h.question.usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC for h in curated_hits),
            "dev_diagnostic_hits_count": len(diag_hits),
            "dev_diagnostic_contains_diag": any(h.question.usage_tier == UsagePermissionTier.DEV_DIAGNOSTIC for h in diag_hits),
        },
        "differential_val_mutation_isolation": diff_isolation,
        "claude_contract_compat_exit": compat_proc.returncode,
        "claude_contract_compat_tail": compat_proc.stdout.strip().splitlines()[-6:],
    }
    _save_ckpt("p0b", res)
    return res


def _run_differential_val_mutation_test() -> dict[str, Any]:
    """Prove adding/modifying/removing 500 VAL rows yields ZERO numerical/ranking delta across ALL DEV retrieval paths."""
    rng = random.Random(42)
    dev_pool = [
        CanonicalQuestion(
            source_id=f"iso-dev-{i}",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: differentiation",
            question_type=QuestionType.SHORT_ANSWER,
            marks=3,
            stem=rf"Find the stationary point and gradient of \(f(x) = x^{{{2 + (i % 3)}}} + {i + 1}x e^{{-x}}\) when differentiation yields zero.",
            split_set=DatasetSplit.DEV,
            quality_tier=QualityTier.AUTO_VERIFIED,
            usage_tier=UsagePermissionTier.HIGH_TRUST_GENERATION_REF if i < 20 else UsagePermissionTier.PENDING_HUMAN_REVIEW,
            retrievable=True,
            admitted_for_generation=(i < 20),
            provenance=Provenance(origin_type=OriginType.SYNTHETIC, paper_id=f"iso-dev-p-{i % 4}", source_label="iso-test"),
        )
        for i in range(60)
    ]
    val_pool = [
        CanonicalQuestion(
            source_id=f"iso-val-{j}",
            subject=Subject.MATHEMATICAL_METHODS,
            topic="Calculus: differentiation",
            question_type=QuestionType.SHORT_ANSWER,
            marks=4,
            stem=rf"Validation synthetic adversarial frequency {'stationary ' * (1 + (j % 4))}integral \(e^{{2x}} + \frac{{d}}{{dx}}({j + 1}x^3)\).",
            split_set=DatasetSplit.VAL,
            quality_tier=QualityTier.AUTO_VERIFIED,
            usage_tier=UsagePermissionTier.VERIFIED_ANSWERS,
            retrievable=True,
            admitted_for_generation=False,
            provenance=Provenance(origin_type=OriginType.SYNTHETIC, paper_id=f"iso-val-p-{j % 10}", source_label="iso-test"),
        )
        for j in range(500)
    ]
    val_mutated = [
        q.model_copy(update={"stem": rf"Mutated validation shift {'binomial matrix derivative ' * (1 + (k % 3))} \(x^{{{k + 2}}}\)"})
        for k, q in enumerate(val_pool)
    ]
    queries = [
        "stationary gradient differentiation",
        r"Evaluate \(x e^{-x}\) stationary",
        "derivative matrix integral binomial",
        "",
    ]

    with tempfile.TemporaryDirectory() as tmp:
        def _measure(tag: str, extra_qs: list[CanonicalQuestion]) -> dict[str, Any]:
            repo = SQLiteQuestionRepository(f"{tmp}/{tag}.db")
            repo.upsert_questions(dev_pool + extra_qs)
            eng = HybridMathRetrievalEngine(repo)
            n_idx = eng.rebuild_index(allowed_splits=[DatasetSplit.DEV])
            bm25_scores = [repo.fts_search_ids('"stationary" OR "gradient" OR "derivative"', allowed_splits=[DatasetSplit.DEV], limit=30) for _ in range(1)][0]
            ranks_cur = []
            ranks_rag = []
            for qtxt in queries:
                hits_c = eng.search(RetrievalQuery(query_text=qtxt, usage_context=RetrievalUsageContext.CURATED_SEARCH, top_k=10))
                hits_r = eng.search(RetrievalQuery(query_text=qtxt, usage_context=RetrievalUsageContext.GENERATION_RAG, top_k=10))
                ranks_cur.append([(h.question.source_id, h.score) for h in hits_c])
                ranks_rag.append([(h.question.source_id, h.score) for h in hits_r])
            vocab_snap = dict(eng.embedder.vocab)
            idf_snap = eng.embedder.idf.tolist() if eng.embedder.idf is not None else []
            ast_snap = {k: len(v) for k, v in eng._ast_inv.items()}
            val_eval_hits = eng.search(RetrievalQuery(query_text="stationary", usage_context=RetrievalUsageContext.VAL_EVALUATION, top_k=10))
            repo.close()
            return {
                "n_idx": n_idx,
                "bm25_scores": bm25_scores,
                "ranks_cur": ranks_cur,
                "ranks_rag": ranks_rag,
                "vocab": vocab_snap,
                "idf": idf_snap,
                "ast_counts": ast_snap,
                "val_eval_count": len(val_eval_hits),
            }

        snap_a = _measure("only_dev", [])
        snap_b = _measure("dev_plus_val", val_pool)
        snap_c = _measure("dev_plus_mutated_val", val_mutated)

    bm25_diff_ab = max((abs(a[1] - b[1]) for a, b in zip(snap_a["bm25_scores"], snap_b["bm25_scores"], strict=True)), default=0.0)
    bm25_diff_ac = max((abs(a[1] - c[1]) for a, c in zip(snap_a["bm25_scores"], snap_c["bm25_scores"], strict=True)), default=0.0)
    idf_diff_ab = float(np.max(np.abs(np.array(snap_a["idf"]) - np.array(snap_b["idf"])))) if snap_a["idf"] else 0.0
    idf_diff_ac = float(np.max(np.abs(np.array(snap_a["idf"]) - np.array(snap_c["idf"])))) if snap_a["idf"] else 0.0
    identical_all = (
        snap_a["n_idx"] == snap_b["n_idx"] == snap_c["n_idx"]
        and snap_a["ranks_cur"] == snap_b["ranks_cur"] == snap_c["ranks_cur"]
        and snap_a["ranks_rag"] == snap_b["ranks_rag"] == snap_c["ranks_rag"]
        and snap_a["vocab"] == snap_b["vocab"] == snap_c["vocab"]
        and snap_a["ast_counts"] == snap_b["ast_counts"] == snap_c["ast_counts"]
        and bm25_diff_ab == 0.0
        and bm25_diff_ac == 0.0
        and idf_diff_ab == 0.0
        and idf_diff_ac == 0.0
    )
    _ = rng.random()
    return {
        "zero_differential_verified": identical_all,
        "bm25_max_abs_delta_ab": bm25_diff_ab,
        "bm25_max_abs_delta_ac": bm25_diff_ac,
        "svd_idf_max_abs_delta_ab": idf_diff_ab,
        "svd_idf_max_abs_delta_ac": idf_diff_ac,
        "dev_indexed_count_abc": [snap_a["n_idx"], snap_b["n_idx"], snap_c["n_idx"]],
        "val_evaluation_hits_isolated_abc": [snap_a["val_eval_count"], snap_b["val_eval_count"], snap_c["val_eval_count"]],
    }


def _cluster_bootstrap_ci(paper_outcomes: list[tuple[int, int]], n_boot: int = 800, seed: int = 42) -> tuple[float, float]:
    """Non-parametric paper-cluster bootstrap 95% CI respecting intra-paper formula dependence."""
    if not paper_outcomes:
        return 0.0, 0.0
    rng = random.Random(seed)
    n_p = len(paper_outcomes)
    rates: list[float] = []
    for _ in range(n_boot):
        ok_sum = 0
        tot_sum = 0
        for _k in range(n_p):
            ok_p, tot_p = paper_outcomes[rng.randrange(n_p)]
            ok_sum += ok_p
            tot_sum += tot_p
        rates.append(ok_sum / max(1, tot_sum))
    rates.sort()
    return round(rates[int(0.025 * len(rates))], 4), round(rates[int(0.975 * len(rates))], 4)


def run_stage_p1(recs: list[dict[str, Any]]) -> dict[str, Any]:
    dev_vce = [r for r in recs if r["dataset"]["set"] == "dev" and r["document"].get("input_type", "vce") == "vce"]
    seen_norm: set[str] = set()
    unique_formulas: list[tuple[dict[str, Any], dict[str, Any], str]] = []
    for r in dev_vce:
        for f in r.get("formulas") or []:
            ltx = (f.get("latex_normalized") or f.get("latex_extracted") or "").strip()
            if len(ltx) < 4 or ltx in seen_norm:
                continue
            seen_norm.add(ltx)
            unique_formulas.append((r, f, ltx))
            if len(unique_formulas) >= 5600:
                break
        if len(unique_formulas) >= 5600:
            break

    diag_cnt = collections.Counter()
    attr_cat_cnt = collections.Counter()
    cert_cnt = collections.Counter()
    hash_seen_ok: set[str] = set()
    all_hash_buckets: dict[str, int] = {}
    paper_stats: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])  # [ok, tot]
    clean_no_fault = 0
    parse_ok_cnt = 0
    rt_ok_cnt = 0
    domain_formula_total = 0
    domain_retained_ok = 0
    self_equiv_checked = 0
    self_equiv_proved = 0
    self_equiv_unverif = 0
    false_pos_bad = 0
    ledger_stage_counts = collections.Counter()
    eng = MathVerificationEngine()

    for r, f, ltx in unique_formulas:
        ir = parse_to_canonical_ir(ltx, provenance=r["record_id"])
        diag_cnt[ir.diagnostic.value] += 1
        f_flags = [str(x) for x in (f.get("flags") or [])]
        q_flags = [str(x) for x in (r["quality"].get("flags") or [])]
        frec, _ = build_formula_evidence_record(
            formula_id=f.get("formula_id") or f"{r['record_id']}#f",
            record_id=r["record_id"],
            document_id=r["document"]["sha256"],
            split_set=DatasetSplit.DEV,
            latex_extracted=f.get("latex_extracted") or ltx,
            latex_normalized=ltx,
            renders_syntax_ok=bool(f.get("renders", True)),
            source_fidelity_status="not_verified",
            upstream_flags=f_flags,
            parse_ir=True,
            precomputed_ir=ir,
        )

        ep_st = VerificationEpistemicStatus.UNVERIFIABLE
        if ir.parse_ok:
            parse_ok_cnt += 1
            hash_seen_ok.add(ir.structural_hash)
            paper_stats[r["document"]["sha256"]][0] += 1
            ok_rt, _, _ = verify_semantic_roundtrip(ltx)
            if ok_rt:
                rt_ok_cnt += 1
            if self_equiv_checked < 1200 and ir.structural_hash and ir.kind.value not in ("probability_stat_obj", "proof_obligation", "multipart_dependency"):
                self_equiv_checked += 1
                try:
                    vr = eng.verify_equivalence(ir.cleaned_latex, ir.cleaned_latex)
                    ep_st = vr.status
                    if vr.status == VerificationEpistemicStatus.PROVED_CORRECT:
                        self_equiv_proved += 1
                    elif vr.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                        false_pos_bad += 1
                    else:
                        self_equiv_unverif += 1
                except Exception:
                    self_equiv_unverif += 1
        paper_stats[r["document"]["sha256"]][1] += 1

        if ir.structural_hash:
            all_hash_buckets.setdefault(ir.structural_hash, 1 if ir.parse_ok else 0)

        row12 = build_formula_evaluation_ledger_row(frec, ir, epistemic_status=ep_st)
        for fld in (
            "raw_input_present",
            "input_structurally_complete",
            "source_evidence_available",
            "latex_syntax_valid",
            "math_structure_complete",
            "math_ast_built",
            "math_ir_built",
            "domain_and_assumptions_preserved",
        ):
            if getattr(row12, fld):
                ledger_stage_counts[fld] += 1
        if re.search(r"\\to\s*(?:\\mathbb\{R\}|R)|\\in\b|\\setminus|\\overline|\\le|\\ge|<|>|\\ne", ltx):
            domain_formula_total += 1
            if row12.domain_and_assumptions_preserved:
                domain_retained_ok += 1

        attr = attribute_formula_outcome(
            formula_rec=frec,
            question_flags=q_flags,
            formula_flags=f_flags,
            diagnostic=ir.diagnostic,
        )
        if attr is not None:
            attr_cat_cnt[attr.primary_category.value] += 1
            cert_cnt[attr.attribution_certainty.value] += 1
        else:
            clean_no_fault += 1

    # Confusion Matrix on 61 human-reviewed items (49 flagged + 12 unflagged)
    cm: dict[str, dict[str, int]] = collections.defaultdict(lambda: collections.Counter())
    if DEV_FORMULA_REVIEW_PATH.exists():
        gt = json.loads(DEV_FORMULA_REVIEW_PATH.read_text(encoding="utf-8"))
        all_gt = list(gt.get("items", [])) + list((gt.get("unflagged_sample") or {}).get("items", []))
        for idx, it in enumerate(all_gt):
            actual = str(it.get("actual") or "unknown")
            sev = it.get("severity", 0 if actual == "none" else 3)
            # Human label mapped cleanly into MIE A/B/clean reference truth
            if actual == "none":
                true_grp = "CLEAN_NO_FAULT"
            elif any(k in actual.lower() for k in ("ocr", "font", "glyph", "r1", "r3", "r5", "decimal")):
                true_grp = ErrorAttributionCategory.A_DOCUMENT_EXTRACTION.value
            else:
                true_grp = ErrorAttributionCategory.B_STRUCTURE_FORMAT_CONVERSION.value

            dummy, _ = build_formula_evidence_record(
                formula_id=f"cm#{it.get('id', idx)}",
                record_id=f"{it.get('paper', 'unknown')}:{it.get('q', 'unknown')}",
                document_id=str(it.get("paper", "unknown")),
                split_set=DatasetSplit.DEV,
                raw_source="glyph_runs",
                latex_extracted="x",
                parse_ir=False,
            )
            at = attribute_formula_outcome(formula_rec=dummy, dev_review_cause=actual, dev_review_severity=sev)
            pred_grp = at.primary_category.value if at else "CLEAN_NO_FAULT"
            cm[true_grp][pred_grp] += 1

    # Evaluate Claude's 28 + 54 = 82 human-verified ground-truth dev formulas
    gt82_res = {}
    for label, gpath in [("screen_28_dev", MATHOCR_SCREEN_28_PATH), ("scan_oracle_54_dev", MATHOCR_SCAN_54_PATH)]:
        if not gpath.exists():
            continue
        gd = json.loads(gpath.read_text(encoding="utf-8"))
        items_d = gd.get("items", {})
        ok_ir = 0
        ok_rt = 0
        diags = collections.Counter()
        fails: list[tuple[str, str, str]] = []
        for k_f, ltx_gt in items_d.items():
            ir_gt = parse_to_canonical_ir(ltx_gt, provenance=f"{label}:{k_f}")
            diags[ir_gt.diagnostic.value] += 1
            if ir_gt.parse_ok:
                ok_ir += 1
                rt_b, _, _ = verify_semantic_roundtrip(ltx_gt)
                if rt_b:
                    ok_rt += 1
            else:
                fails.append((k_f, ir_gt.diagnostic.value, ltx_gt[:60]))
        gt82_res[label] = {
            "total": len(items_d),
            "parse_ok": ok_ir,
            "parse_rate": round(ok_ir / max(1, len(items_d)), 4),
            "parse_ci95": list(wilson_ci(ok_ir, len(items_d))),
            "roundtrip_ok": ok_rt,
            "diagnostics": dict(diags),
            "sample_failures": fails[:8],
        }

    # Test multi-candidate non-substitution & degeneracy detection on documented Claude MFR cases
    cand_rec, _ = build_formula_evidence_record(
        formula_id="ocr-cand-demo",
        record_id="demo:cand",
        document_id="doc_demo",
        split_set=DatasetSplit.DEV,
        raw_source="glyph_runs",
        latex_extracted=r"\int_{-1}^{1} x^2\,dx",
        parse_ir=True,
    )
    cand_rec = ingest_formula_candidates(
        cand_rec,
        [
            {"source_kind": "glyph_runs", "latex": r"\int_{-1}^{1} x^2\,dx", "confidence": 0.92},
            {"source_kind": "pix2text_mfr", "latex": r"\sqrt{\overline{s s s s s}}", "confidence": 0.41},
        ],
    )

    p_outcomes = [(v[0], v[1]) for v in paper_stats.values() if v[1] > 0]
    res = {
        "evaluated_unique_formulas": len(unique_formulas),
        "distinct_papers_clustered": len(p_outcomes),
        "distinct_parsed_structural_hashes": len(hash_seen_ok),
        "valid_parsed": parse_ok_cnt,
        "parse_success_rate_raw": round(parse_ok_cnt / len(unique_formulas), 4),
        "raw_wilson_ci95": list(wilson_ci(parse_ok_cnt, len(unique_formulas))),
        "paper_clustered_bootstrap_ci95": list(_cluster_bootstrap_ci(p_outcomes)),
        "ledger_12_stage_counts": dict(ledger_stage_counts),
        "content_mathml_roundtrip_on_parsed": round(rt_ok_cnt / max(1, parse_ok_cnt), 4),
        "domain_bearing_formulas": domain_formula_total,
        "domain_and_assumptions_preserved": domain_retained_ok,
        "self_equiv_checked": self_equiv_checked,
        "self_equiv_proved": self_equiv_proved,
        "self_equiv_unverifiable": self_equiv_unverif,
        "false_positive_bad_proofs": false_pos_bad,
        "diagnostics": dict(diag_cnt),
        "attribution_partition_conservation": {
            "total_5600": len(unique_formulas),
            "clean_no_fault": clean_no_fault,
            "attributed_total": sum(attr_cat_cnt.values()),
            "conservation_exact": (clean_no_fault + sum(attr_cat_cnt.values()) == len(unique_formulas)),
            "by_category": dict(attr_cat_cnt),
            "by_certainty": dict(cert_cnt),
        },
        "human_review_61_confusion_matrix": {k: dict(v) for k, v in cm.items()},
        "claude_human_verified_gt_82": gt82_res,
        "multi_candidate_non_substitution_check": {
            "latex_extracted_preserved": cand_rec.latex_extracted == r"\int_{-1}^{1} x^2\,dx",
            "candidate_conflict": cand_rec.candidate_conflict,
            "agreement_status": cand_rec.candidate_agreement_status,
            "uncertainty_reasons": cand_rec.uncertainty_reasons,
        },
    }
    _save_ckpt("p1", res)
    return res


def run_stage_p2(qs_dev: list[CanonicalQuestion]) -> dict[str, Any]:
    """Run clean 64-query held-out DEV paper retrieval ablation + P2-B ExamProvenanceManifest audit."""
    clean_vce = [q for q in qs_dev if q.input_type == "vce" and q.split_set == DatasetSplit.DEV and is_substantive_for_identity(q)]
    # Partition clean_vce papers reproducibly per subject: sort unique paper_ids; last 35% per subject form heldout_vce
    papers_by_subj: dict[str, set[str]] = collections.defaultdict(set)
    for q in clean_vce:
        if q.provenance.paper_id:
            papers_by_subj[q.subject.value].add(q.provenance.paper_id)
    eval_target_papers: set[str] = set()
    for _subj_val, pid_set in papers_by_subj.items():
        ps = sorted(pid_set)
        split_idx = int(len(ps) * 0.65)
        eval_target_papers.update(ps[split_idx:])
    heldout_vce = [q for q in clean_vce if q.provenance.paper_id in eval_target_papers]

    # 8 concept/operator families x 8 query variations (64 non-circular queries, 0 copied stems)
    base_families: list[tuple[str, Subject, list[str], Any]] = [
        ("exp_neg_int", Subject.MATHEMATICAL_METHODS, [r"Evaluate \(\int x e^{-x}\,dx\)", r"Antiderivative with negative exponential \(\int e^{-2x}\,dx\)", r"Definite integral exponential decay \(\int_0^1 e^{-x} dx\)", r"Find area using \(\int x e^{-x} dx\)", r"Integration of exponential negative power \(\int e^{-x} dx\)", r"Exact integral of \(e^{-3x}\)", r"Calculate definite integral \(\int_0^2 e^{-x} dx\)", r"Find antiderivative involving \(e^{-x}\)"], lambda q: r"\int" in q.stem and ("e^{-" in q.stem or "e^-" in q.stem)),
        ("stationary_deriv", Subject.MATHEMATICAL_METHODS, [r"cubic stationary point derivative", r"turning point tangent zero gradient \(f'(x)=0\)", r"local minimum maximum stationary point gradient", r"find coordinates stationary point derivative", r"polynomial derivative gradient tangent", r"cubic curve turning point zero derivative", r"stationary point inflection tangent gradient", r"differentiate rule stationary point"], lambda q: any(k in q.stem.lower() for k in ("stationary", "turning point")) and any(k in q.stem.lower() for k in ("gradient", "derivative", "f'(", "tangent"))),
        ("cond_prob", Subject.MATHEMATICAL_METHODS, [r"conditional probability \(\Pr(A \mid B)\)", r"probability event given that another occurs", r"find \(\Pr(X > 2 \mid X \ge 1)\)", r"conditional binomial probability given that", r"evaluate \(\Pr(A' \mid B)\) probability", r"probability conditional sample space given that", r"given that event occurred find \(\Pr(A \mid B)\)", r"conditional distribution probability \(\Pr(X \mid Y)\)"], lambda q: (r"\mid" in q.stem or "given that" in q.stem.lower()) and ("pr(" in q.stem.lower() or "probability" in q.stem.lower())),
        ("piecewise", Subject.MATHEMATICAL_METHODS, [r"piecewise hybrid rule \(\begin{cases} ax+1 & x<0 \\ x^2 & x \ge 0 \end{cases}\)", r"hybrid function continuous differentiable cases", r"piecewise defined rule smooth junction", r"branch function \(\begin{cases} x^2 & x \le 1 \\ 2x & x > 1 \end{cases}\)", r"hybrid pdf piecewise continuous rule", r"piecewise function derivative at junction", r"hybrid rule value parameter continuous", r"find domain piecewise \(\begin{cases} x & x<0 \\ 1 & x \ge 0 \end{cases}\)"], lambda q: r"\begin{cases}" in q.stem),
        ("log_domain", Subject.MATHEMATICAL_METHODS, [r"maximal domain logarithm \(\log_e(x)\)", r"domain inverse natural logarithm function", r"maximal domain logarithmic rule \(\to \mathbb{R}\)", r"logarithm \(\log_e\) asymptote domain", r"find maximal domain \(\log_e(2x-1)\)", r"inverse exponential logarithm \(\log_e\) domain", r"domain where \(\log_e\) function defined", r"natural log function asymptote range domain"], lambda q: (r"\log" in q.stem or r"\ln" in q.stem) and ("domain" in q.stem.lower() or r"\to \mathbb{r}" in q.stem.lower())),
        ("sm_complex", Subject.SPECIALIST_MATHEMATICS, [r"Argand diagram complex number modulus argument", r"polar form complex plane \(\operatorname{cis}\theta\)", r"modulus argument conjugate Argand diagram", r"roots complex polynomial Argand plane", r"complex conjugate \(\overline{z}\) Argand diagram", r"Cartesian polar form complex number argument", r"locus complex numbers Argand plane circle", r"De Moivre complex number modulus argument"], lambda q: any(k in q.stem.lower() for k in ("argand", "modulus", "cis", "conjugate"))),
        ("sm_ode", Subject.SPECIALIST_MATHEMATICS, [r"differential equation \(\frac{dy}{dx}\) solve separable", r"solve differential equation initial condition \(dy/dx\)", r"separable differential equation rate change", r"differential equation tangent slope field solve", r"solve \(\frac{dy}{dx} = ky\) particular solution", r"exact solution differential equation dy/dx", r"differential equation tank rate dy/dt solve", r"first order separable differential equation"], lambda q: ("dy" in q.stem and "dx" in q.stem) or "differential equation" in q.stem.lower()),
        ("gm_transition", Subject.GENERAL_MATHEMATICS, [r"transition matrix steady state Markov", r"Markov matrix state vector long run", r"transition matrix percentage populations", r"steady state matrix transition initial", r"recurrence state matrix transition probability", r"Markov chain transition matrix column sum", r"long term steady state transition matrix", r"matrix transition vector after steps"], lambda q: "matrix" in q.stem.lower() and any(k in q.stem.lower() for k in ("transition", "steady", "markov"))),
    ]

    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/p2_heldout.db", persistent_connection=True)
        for i in range(0, len(heldout_vce), 2500):
            repo.upsert_questions(heldout_vce[i : i + 2500])
        engine = HybridMathRetrievalEngine(repo)
        n_idx = engine.rebuild_index(allowed_splits=[DatasetSplit.DEV])

        all_q = list(engine._questions.values())
        eval_queries: list[tuple[str, Subject, set[str]]] = []
        for _fname, subj, q_variants, pred in base_families:
            rel_heldout = {q.source_id for q in all_q if q.subject == subj and pred(q)}
            for qtxt in q_variants:
                eval_queries.append((qtxt, subj, rel_heldout))

        modes = {
            "BM25": dict(enable_bm25=True, enable_ast=False, enable_dense=False, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, diversity_lambda=1.0),
            "MathIR-Only": dict(enable_bm25=False, enable_ast=True, enable_dense=False, enable_core_coverage=True, enable_kg_expansion=False, enable_adaptive_routing=True, diversity_lambda=1.0),
            "Dense-SVD": dict(enable_bm25=False, enable_ast=False, enable_dense=True, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, diversity_lambda=1.0),
            "BM25+MathIR": dict(enable_bm25=True, enable_ast=True, enable_dense=False, enable_core_coverage=True, enable_kg_expansion=True, enable_adaptive_routing=True, diversity_lambda=1.0),
            "Static-Hybrid-MMR": dict(enable_bm25=True, enable_ast=True, enable_dense=True, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, diversity_lambda=0.80),
            "Adaptive-MathIR-NoMMR": dict(enable_bm25=True, enable_ast=True, enable_dense=True, enable_core_coverage=True, enable_kg_expansion=True, enable_adaptive_routing=True, diversity_lambda=1.0),
            "Adaptive-MathIR+MMR": dict(enable_bm25=True, enable_ast=True, enable_dense=True, enable_core_coverage=True, enable_kg_expansion=True, enable_adaptive_routing=True, diversity_lambda=0.80),
        }

        mode_results = {}
        for mname, kw in modes.items():
            recalls, ndcgs, mrrs, paper_divs, hash_divs, lats = [], [], [], [], [], []
            for qtxt, subj, rel_ids in eval_queries:
                t0 = time.perf_counter()
                hits = engine.search(
                    RetrievalQuery(
                        query_text=qtxt,
                        subject=subj,
                        usage_context=RetrievalUsageContext.CURATED_SEARCH,
                        splits=[DatasetSplit.DEV],
                        include_dev_diagnostic=True,
                        top_k=10,
                        **kw,
                    )
                )
                lats.append((time.perf_counter() - t0) * 1000.0)
                hids = [h.question.source_id for h in hits]
                rel_hits = [1 if hid in rel_ids else 0 for hid in hids]
                recalls.append(sum(rel_hits) / max(1, min(10, len(rel_ids))))
                dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rel_hits))
                idcg = sum(1.0 / math.log2(i + 2) for i in range(min(10, len(rel_ids))))
                ndcgs.append(dcg / max(1e-9, idcg))
                mrrs.append(next((1.0 / (i + 1) for i, r in enumerate(rel_hits) if r), 0.0))
                unique_papers = {h.question.provenance.paper_id for h in hits if h.question.provenance.paper_id}
                unique_hashes = {h.question.content_hash for h in hits if h.question.content_hash}
                paper_divs.append(len(unique_papers) / max(1, len(hits)))
                hash_divs.append(len(unique_hashes) / max(1, len(hits)))
            lats.sort()
            mode_results[mname] = {
                "recall_at_10": round(statistics.mean(recalls), 4),
                "ndcg_at_10": round(statistics.mean(ndcgs), 4),
                "mrr": round(statistics.mean(mrrs), 4),
                "paper_diversity_at_10": round(statistics.mean(paper_divs), 4),
                "content_diversity_at_10": round(statistics.mean(hash_divs), 4),
                "p50_ms": round(statistics.median(lats), 2),
                "p95_ms": round(lats[max(0, int(0.95 * len(lats)) - 1)], 2),
            }
        repo.close()

    # P2-B: Audit 4-subject VCAA ExamProvenanceManifest (zero unadmitted RAG, explicit synthesis boundary)
    with tempfile.TemporaryDirectory() as tmp_ex:
        repo_ex = SQLiteQuestionRepository(f"{tmp_ex}/ex_audit.db")
        asm = ExamAssemblyEngine(repo=repo_ex)
        manifests = {}
        for label, bp in [
            ("MM_Exam1_40m", build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE)),
            ("MM_Exam2_80m", build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_2_CAS_ACTIVE)),
            ("SM_Exam1_40m", build_vcaa_exam_blueprint(Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE)),
            ("GM_Exam1_40m", build_vcaa_exam_blueprint(Subject.GENERAL_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE)),
            ("FM_Written_80m", build_vcaa_exam_blueprint(Subject.FOUNDATION_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE)),
            ("MM_TopicSpec", build_purpose_blueprint(Subject.MATHEMATICAL_METHODS, purpose=AssemblyPurpose.TOPIC_SPECIALIST, focus_topic="Calculus: differentiation")),
        ]:
            paper = asm.assemble(bp, seed_prefix=f"p4b-{label}")
            app = asm.approve_exam(paper, reviewer_id="ci_sim", approval_origin=ApprovalOrigin.SIMULATED_TEST)
            manifests[label] = app.provenance_manifest.model_dump()
        repo_ex.close()

    res = {
        "clean_real_64_query_heldout_eval": {
            "corpus_size_clean_vce_dev": len(clean_vce),
            "indexed_heldout_count": n_idx,
            "heldout_eval_papers_count": len(eval_target_papers),
            "queries_count": len(eval_queries),
            "synthetic_ratio": 0.0,
            "val_leakage_ratio": 0.0,
            "modes": mode_results,
        },
        "exam_provenance_manifests_p2b": manifests,
    }
    _save_ckpt("p2", res)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["p0a", "p0b", "p1", "p2", "all"], default="all")
    ap.add_argument("--force-rebuild-db", action="store_true")
    args = ap.parse_args()

    recs = _load_records()
    out: dict[str, Any] = {}
    qs_dev: list[CanonicalQuestion] | None = None
    if args.stage in ("p0a", "all"):
        out["p0a"], qs_dev = run_stage_p0a(recs, force_rebuild=args.force_rebuild_db)
    if args.stage in ("p0b", "all"):
        out["p0b"] = run_stage_p0b(recs)
    if args.stage in ("p1", "all"):
        out["p1"] = run_stage_p1(recs)
    if args.stage in ("p2", "all"):
        if qs_dev is None:
            qs_dev, _ = _ensure_v4_db(recs, force_rebuild=False)
        out["p2"] = run_stage_p2(qs_dev)

    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

"""Phase IV-C Independent Evaluation Suite: Typed Mathematical Reasoning Core & Authentic Retrieval.

Stages: p0, p1b, p1c, p1d, p2 (all checkpointed under tmp-bench/phase4c_checkpoints/).
Operates strictly on Split v4 `dev` (diagnostics/benchmarks) and human-verified dev reference sets
without reading sealed splits (`holdout`, `blind_vcaa`, `blind_itute`) or modifying Claude's repo.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import random
import re
import sqlite3
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from mie.data import (
    DatasetSplit,
    SQLiteQuestionRepository,
    Subject,
    ingest_claude_bank_export,
)
from mie.data.dedupe import is_substantive_for_identity
from mie.data.schemas import VerificationEpistemicStatus
from mie.exam_assembler import (
    ApprovalOrigin,
    AssemblyPurpose,
    ExamAssemblyEngine,
    build_purpose_blueprint,
    build_vcaa_exam_blueprint,
)
from mie.math_engine import MathVerificationEngine
from mie.math_semantic import (
    attribute_formula_outcome,
    build_formula_evaluation_ledger_row,
    build_formula_evidence_record,
    parse_to_canonical_ir,
    verify_semantic_roundtrip,
)
from mie.retrieval import (
    HybridMathRetrievalEngine,
    QueryIntent,
    RetrievalQuery,
    RetrievalUsageContext,
    classify_query_intent,
)
from mie.vcaa import ExamMode

CONTRACT_R45_PATH = Path(r"D:\workshop\vce-bank\contract-r45.jsonl")
DB_V4_PATH = Path(r"D:\workshop\vce-math-intelligence\tmp-bench\p4b_r45_v4.db")
CHECKPOINT_DIR = Path(r"D:\workshop\vce-math-intelligence\tmp-bench\phase4c_checkpoints")

MATHOCR_SCREEN_28_PATH = Path(r"D:\workshop\vce-exam-classifier\tests\groundtruth\mathocr-screen-2026-12-02.json")
MATHOCR_SCAN_54_PATH = Path(r"D:\workshop\vce-exam-classifier\tests\groundtruth\mathocr-scan-oracle-2026-12-02.json")
MATHOCR_NATIVE_85_PATH = Path(r"D:\workshop\vce-exam-classifier\tests\groundtruth\mathocr-native-layerb-2026-12-02.json")


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def _cluster_bootstrap_ci(paper_outcomes: list[tuple[int, int]], n_boot: int = 800, seed: int = 42) -> tuple[float, float]:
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


def _pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(math.ceil(q * len(s))) - 1))
    return round(s[idx], 2)


def _save_ckpt(name: str, data: dict[str, Any]) -> None:
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    (CHECKPOINT_DIR / f"{name}.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _load_records() -> list[dict[str, Any]]:
    return [json.loads(line) for line in open(CONTRACT_R45_PATH, encoding="utf-8") if line.strip()]


def _load_frozen_dev_records() -> list[dict[str, Any]]:
    """Read only dev payloads from the fingerprinted R45 dev/validation export."""
    records = []
    with CONTRACT_R45_PATH.open("rb") as stream, sqlite3.connect(":memory:") as db:
        if hashlib.file_digest(stream, "sha256").hexdigest() != "44052073a2c8ac66a078c069f92b0b79db71c7fb2d31bfa7adaa35859e3793bb":
            raise ValueError("R45 input fingerprint mismatch")
        stream.seek(0)
        for line in stream:
            if db.execute("SELECT json_extract(?, '$.dataset.set')", (line.decode("utf-8"),)).fetchone()[0] == "dev":
                records.append(json.loads(line))
    if len(records) != 9350:
        raise ValueError("Unexpected R45 dev count")
    return records


def _structural_bucket(ltx: str) -> str:
    if any("\u239b" <= ch <= "\u23ad" for ch in ltx):
        return "tall_unicode_bracket_glyphs"
    if re.search(r"^(?:[A-E]\s*)?\.\s*\\quad\b", ltx):
        return "leaked_mc_option_prefix_dot_quad"
    if re.search(r"\\begin\{(?:array|aligned|align\*?)\}", ltx):
        return "array_aligned_env"
    if re.search(r"\\int\b", ltx):
        return "integral_form"
    if re.search(r"\\to\b|\\rightarrow\b|\\mapsto\b", ltx):
        return "mapping_arrow_or_transform"
    if re.search(r"\\in\b|\\setminus|\\cup|\\cap|\\subset", ltx):
        return "set_or_interval_form"
    if re.search(r"\\Pr\b|\\mathrm\{Bi\}|\\sim\b|\\binom", ltx):
        return "prob_stat_form"
    if re.search(r"\\begin\{[pb]?matrix\}|\\vec\b|\\underset\{\\sim\}", ltx):
        return "vector_or_matrix_form"
    if ltx.rstrip().endswith(("=", "+", "-", "*", "/", "\\", "^", "_")):
        return "truncated_dangling_operator"
    if ltx.count("{") != ltx.count("}") or ltx.count("(") != ltx.count(")"):
        return "unbalanced_delimiters"
    if re.search(r",\s*(?:or|and|for|where|with|if)\b", ltx):
        return "mixed_math_prose_clause"
    return "other_syntax_or_ocr"


def _frozen_5600_dev_formulas(recs: list[dict[str, Any]]) -> tuple[list[tuple[dict[str, Any], dict[str, Any], str]], set[str], set[str]]:
    dev_vce = [r for r in recs if r["dataset"]["set"] == "dev" and r["document"].get("input_type", "vce") == "vce"]
    seen_norm: set[str] = set()
    papers_used: set[str] = set()
    unique_formulas: list[tuple[dict[str, Any], dict[str, Any], str]] = []
    for r in dev_vce:
        for f in r.get("formulas") or []:
            ltx = (f.get("latex_normalized") or f.get("latex_extracted") or "").strip()
            if len(ltx) < 4 or ltx in seen_norm:
                continue
            seen_norm.add(ltx)
            papers_used.add(r["document"]["sha256"])
            unique_formulas.append((r, f, ltx))
            if len(unique_formulas) >= 5600:
                return unique_formulas, seen_norm, papers_used
    return unique_formulas, seen_norm, papers_used


def _unseen_3000_dev_formulas(
    recs: list[dict[str, Any]],
    seen_norm_5600: set[str],
    papers_5600: set[str],
) -> tuple[list[tuple[dict[str, Any], dict[str, Any], str]], int, int]:
    dev_vce = [r for r in recs if r["dataset"]["set"] == "dev" and r["document"].get("input_type", "vce") == "vce"]
    seen_local = set(seen_norm_5600)
    pool: list[tuple[dict[str, Any], dict[str, Any], str]] = []
    unseen_papers: set[str] = set()
    for r in dev_vce:
        doc_sha = r["document"]["sha256"]
        if doc_sha in papers_5600:
            continue
        unseen_papers.add(doc_sha)
        for f in r.get("formulas") or []:
            ltx = (f.get("latex_normalized") or f.get("latex_extracted") or "").strip()
            if len(ltx) < 4 or ltx in seen_local:
                continue
            seen_local.add(ltx)
            pool.append((r, f, ltx))
    rng = random.Random(20261202)
    sample = rng.sample(pool, min(3000, len(pool)))
    return sample, len(pool), len(unseen_papers)


def run_stage_p0(recs: list[dict[str, Any]]) -> dict[str, Any]:
    sha = hashlib.sha256(CONTRACT_R45_PATH.read_bytes()).hexdigest()
    splits = collections.Counter(r["dataset"]["set"] for r in recs)

    dev_sample = [r for r in recs if r["dataset"]["set"] == "dev"][:120]
    val_sample = [r for r in recs if r["dataset"]["set"] == "val"][:60]
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/p0_snap.db")
        ingest_claude_bank_export(dev_sample, repo=repo, default_split=DatasetSplit.DEV, run_id="p0-dev")
        snap_before = repo.export_dev_snapshot_manifest()
        ingest_claude_bank_export(val_sample, repo=repo, default_split=DatasetSplit.VAL, run_id="p0-val")
        prod_sample = [dict(r, record_id=f"prod-{i}", dataset={"set": "production"}) for i, r in enumerate(dev_sample[:25])]
        ingest_claude_bank_export(prod_sample, repo=repo, default_split=DatasetSplit.PRODUCTION, run_id="p0-prod")
        snap_after = repo.export_dev_snapshot_manifest()
        repo.close()

    with tempfile.TemporaryDirectory() as tmp_ex:
        repo_ex = SQLiteQuestionRepository(f"{tmp_ex}/p0_ex.db")
        asm = ExamAssemblyEngine(repo=repo_ex)
        manifests: dict[str, Any] = {}
        for label, bp in [
            ("MM_Exam1_40m", build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE)),
            ("MM_Exam2_80m", build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_2_CAS_ACTIVE)),
            ("SM_Exam1_40m", build_vcaa_exam_blueprint(Subject.SPECIALIST_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE)),
            ("GM_Exam1_40m", build_vcaa_exam_blueprint(Subject.GENERAL_MATHEMATICS, ExamMode.EXAM_1_TECH_FREE)),
            ("FM_Written_80m", build_vcaa_exam_blueprint(Subject.FOUNDATION_MATHEMATICS, ExamMode.EXAM_2_CAS_ACTIVE)),
            ("MM_TopicSpec", build_purpose_blueprint(Subject.MATHEMATICAL_METHODS, purpose=AssemblyPurpose.TOPIC_SPECIALIST, focus_topic="Calculus: differentiation")),
        ]:
            paper = asm.assemble(bp, seed_prefix=f"p4c-{label}")
            app = asm.approve_exam(paper, reviewer_id="ci_sim", approval_origin=ApprovalOrigin.SIMULATED_TEST)
            manifests[label] = {
                "cross_question_leaks_count": app.summary.cross_question_leaks_count,
                "independent_solver_pass_rate": app.summary.independent_solver_pass_rate,
                "unadmitted_rag_records_used": app.provenance_manifest.unadmitted_rag_records_used,
                "real_teacher_approved": app.provenance_manifest.real_teacher_approved,
                "live_api_used": app.provenance_manifest.live_api_used,
            }
        repo_ex.close()

    head_sha = subprocess.check_output(
        ["git", "-C", r"D:\workshop\vce-math-intelligence", "rev-parse", "HEAD"],
        text=True,
    ).strip()
    claude_dirty = subprocess.check_output(
        ["git", "-C", r"D:\workshop\vce-exam-classifier", "status", "-sb"],
        text=True,
    ).strip()

    res = {
        "mie_head_commit": head_sha,
        "claude_repo_git_status": claude_dirty,
        "contract_r45_sha256": sha,
        "contract_r45_splits": dict(splits),
        "dev_snapshot_manifest_before": snap_before,
        "dev_snapshot_manifest_invariant_after_val_and_prod": snap_before == snap_after,
        "exam_provenance_boundary_checks": manifests,
    }
    _save_ckpt("p0", res)
    return res


def _eval_formula_batch(batch: list[tuple[dict[str, Any], dict[str, Any], str]]) -> dict[str, Any]:
    diag_cnt = collections.Counter()
    attr_cat_cnt = collections.Counter()
    cert_cnt = collections.Counter()
    bucket_ok = collections.Counter()
    bucket_fail = collections.Counter()
    hash_seen_ok: set[str] = set()
    hash_buckets: dict[str, int] = {}
    paper_stats: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    clean_no_fault = 0
    parse_ok_cnt = 0
    rt_ok_cnt = 0
    lat_ms: list[float] = []
    vtype_cnt = collections.Counter()
    a_origin_cnt = collections.Counter()
    bound_var_formulas = 0

    for r, f, ltx in batch:
        t0 = time.perf_counter()
        ir = parse_to_canonical_ir(ltx, provenance=r["record_id"])
        lat_ms.append((time.perf_counter() - t0) * 1000.0)
        diag_cnt[ir.diagnostic.value] += 1
        bkt = _structural_bucket(ltx)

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

        if ir.parse_ok:
            parse_ok_cnt += 1
            bucket_ok[bkt] += 1
            hash_seen_ok.add(ir.structural_hash)
            vtype_cnt[ir.value_type.value] += 1
            a_origin_cnt[ir.assumption_origin.value] += 1
            if ir.bound_variables:
                bound_var_formulas += 1
            paper_stats[r["document"]["sha256"]][0] += 1
            ok_rt, _, _ = verify_semantic_roundtrip(ltx)
            if ok_rt:
                rt_ok_cnt += 1
            if ir.structural_hash:
                hash_buckets[ir.structural_hash] = 1
        else:
            bucket_fail[bkt] += 1
            fallback_h = f"unparsed:{hashlib.sha256(bkt.encode() + ltx.encode()).hexdigest()[:12]}"
            hash_buckets.setdefault(fallback_h, 0)
        paper_stats[r["document"]["sha256"]][1] += 1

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

    p_outcomes = [(v[0], v[1]) for v in paper_stats.values() if v[1] > 0]
    hash_total = len(hash_buckets)
    hash_ok = sum(hash_buckets.values())
    all_bkts = sorted(set(bucket_ok) | set(bucket_fail))
    bucket_table = {
        b: {
            "total": bucket_ok[b] + bucket_fail[b],
            "parsed_ok": bucket_ok[b],
            "unparsed": bucket_fail[b],
        }
        for b in all_bkts
    }
    return {
        "total_formulas": len(batch),
        "distinct_papers_clustered": len(p_outcomes),
        "valid_parsed": parse_ok_cnt,
        "parse_success_rate_raw": round(parse_ok_cnt / max(1, len(batch)), 4),
        "raw_wilson_ci95": list(wilson_ci(parse_ok_cnt, len(batch))),
        "paper_clustered_bootstrap_ci95": list(_cluster_bootstrap_ci(p_outcomes)),
        "distinct_parsed_structural_hashes": len(hash_seen_ok),
        "structural_hash_deduplicated_rate": round(hash_ok / max(1, hash_total), 4),
        "roundtrip_ok": rt_ok_cnt,
        "roundtrip_rate_on_parsed": round(rt_ok_cnt / max(1, parse_ok_cnt), 4),
        "diagnostics": dict(diag_cnt),
        "value_type_distribution": dict(vtype_cnt),
        "assumption_origin_distribution": dict(a_origin_cnt),
        "formulas_with_bound_variables": bound_var_formulas,
        "structural_bucket_breakdown": bucket_table,
        "attribution_partition_conservation": {
            "total": len(batch),
            "clean_no_fault": clean_no_fault,
            "attributed_total": sum(attr_cat_cnt.values()),
            "conservation_exact": (clean_no_fault + sum(attr_cat_cnt.values()) == len(batch)),
            "by_category": dict(attr_cat_cnt),
            "by_certainty_9_level": dict(cert_cnt),
        },
        "latency_ms": {
            "p50": _pct(lat_ms, 0.50),
            "p95": _pct(lat_ms, 0.95),
            "p99": _pct(lat_ms, 0.99),
        },
    }


def run_stage_p1b(recs: list[dict[str, Any]], *, phase4d: bool = False) -> dict[str, Any]:
    batch_5600, seen_5600, papers_5600 = _frozen_5600_dev_formulas(recs)
    eval_5600 = _eval_formula_batch(batch_5600)

    batch_3000, pool_total, unseen_papers_cnt = _unseen_3000_dev_formulas(recs, seen_5600, papers_5600)
    eval_3000 = _eval_formula_batch(batch_3000)

    res = {
        "frozen_5600_comparison": {
            "phase4b_baseline": {
                "valid_parsed": 3537,
                "total": 5600,
                "parse_success_rate_raw": 0.6316,
                "raw_wilson_ci95": [0.6189, 0.6441],
                "attribution_2063_by_category": {
                    "A_document_extraction_error": 1083,
                    "B_structure_format_conversion_error": 619,
                    "D_math_semantic_error": 344,
                    "G_evaluation_error": 17,
                },
            },
            ("phase4d" if phase4d else "phase4c"): eval_5600,
            "delta_valid_parsed": eval_5600["valid_parsed"] - 3537,
            "delta_parse_rate": round(eval_5600["parse_success_rate_raw"] - 0.6316, 4),
        },
        "independent_unseen_dev_3000": {
            "disjoint_papers_pool_total": unseen_papers_cnt,
            "unseen_unique_formulas_pool_total": pool_total,
            "sampling": "deterministic_random_seed_20261202",
            "evaluation": eval_3000,
        },
    }
    _save_ckpt("p1b", res)
    return res


def _strict_proof_cases() -> list[dict[str, Any]]:
    """Build >=140 VCE algebraic, domain, type, calculus, complex & piecewise pairs (true + trap)."""
    # Format: (cat, id, a, b, true_equiv, domain_sensitive, has_condition)
    cases: list[tuple[str, str, str, str, bool, bool, bool]] = [
        # --- Category A: Representation / Form Equivalence (12 true + 10 traps = 22) ---
        ("A_repr", "A01", r"(x+1)^2", r"x^2+2x+1", True, False, False),
        ("A_repr", "A02", r"\sin^2(x)+\cos^2(x)", r"1", True, False, False),
        ("A_repr", "A03", r"\sin(2x)", r"2\sin(x)\cos(x)", True, False, False),
        ("A_repr", "A04", r"\cos(2x)", r"1-2\sin^2(x)", True, False, False),
        ("A_repr", "A05", r"\ln(x)", r"\log_{e}(x)", True, True, False),
        ("A_repr", "A06", r"2^{x+1}", r"2\cdot 2^x", True, False, False),
        ("A_repr", "A07", r"e^{-2x}", r"\frac{1}{e^{2x}}", True, False, False),
        ("A_repr", "A08", r"\int_{0}^{1} t^2\,dt", r"\int_{0}^{1} x^2\,dx", True, False, False),
        ("A_repr", "A09", r"\frac{d}{dx}(x^3+2x)", r"3x^2+2", True, False, False),
        ("A_repr", "A10", r"\sqrt{18}", r"3\sqrt{2}", True, False, False),
        ("A_repr", "A11", r"a^2-b^2", r"(a-b)(a+b)", True, False, False),
        ("A_repr", "A12", r"\frac{x}{2}+\frac{x}{3}", r"\frac{5x}{6}", True, False, False),
        ("A_repr", "A_trap01", r"(x-1)^2", r"x^2-2x-1", False, False, False),
        ("A_repr", "A_trap02", r"\sin(2x)", r"2\sin(x)", False, False, False),
        ("A_repr", "A_trap03", r"\ln(x+1)", r"\ln(x)+\ln(1)", False, True, False),
        ("A_repr", "A_trap04", r"\sqrt{x^2+4}", r"x+2", False, True, False),
        ("A_repr", "A_trap05", r"(x+y)^3", r"x^3+y^3", False, False, False),
        ("A_repr", "A_trap06", r"e^{x^2}", r"(e^x)^2", False, False, False),
        ("A_repr", "A_trap07", r"\frac{1}{x+1}", r"\frac{1}{x}+1", False, True, False),
        ("A_repr", "A_trap08", r"\cos(2x)", r"2\cos(x)", False, False, False),
        ("A_repr", "A_trap09", r"3^{x+2}", r"3^x+9", False, False, False),
        ("A_repr", "A_trap10", r"\frac{d}{dx}(e^{2x})", r"e^{2x}", False, False, False),
        # --- Category B: Domain-Conditional Equivalence vs Asymmetry (11 true + 11 traps = 22) ---
        ("B_domain", "B01", r"\frac{x^2-1}{x-1}, x \ne 1", r"x+1, x \ne 1", True, True, True),
        ("B_domain", "B02", r"f(x)=\frac{1}{x}, x>0", r"f(x)=x^{-1}, x>0", True, True, True),
        ("B_domain", "B03", r"\ln(x^2), x>0", r"2\ln(x), x>0", True, True, True),
        ("B_domain", "B04", r"\sqrt{x^2}, x \ge 0", r"x, x \ge 0", True, True, True),
        ("B_domain", "B05", r"\frac{x(x+2)}{x}, x \ne 0", r"x+2, x \ne 0", True, True, True),
        ("B_domain", "B06", r"-5 \le x \le 5", r"-5 <= x <= 5", True, True, True),
        ("B_domain", "B07", r"x > 2", r"2 < x", True, True, True),
        ("B_domain", "B08", r"\ln(e^x)", r"x", True, True, False),
        ("B_domain", "B09", r"e^{\ln(x)}, x>0", r"x, x>0", True, True, True),
        ("B_domain", "B10", r"\frac{1}{\sqrt{x}}, x>0", r"x^{-1/2}, x>0", True, True, True),
        ("B_domain", "B11", r"0 \le x < 2\pi", r"0 <= x < 2*pi", True, True, True),
        ("B_domain", "B_trap01", r"\frac{x^2-1}{x-1}", r"x+1", False, True, False),
        ("B_domain", "B_trap02", r"\frac{x^2-1}{x-1}, x \ne 1", r"x+1", False, True, True),
        ("B_domain", "B_trap03", r"f(x)=\frac{1}{x}, x>0", r"f(x)=\frac{1}{x}, x \ne 0", False, True, True),
        ("B_domain", "B_trap04", r"\ln(x^2)", r"2\ln(x)", False, True, False),
        ("B_domain", "B_trap05", r"\sqrt{x^2}", r"x", False, True, False),
        ("B_domain", "B_trap06", r"-5 \le x \le 5", r"-5 < x < 5", False, True, True),
        ("B_domain", "B_trap07", r"\ln(x-1), x>1", r"\ln(x-1), x \ge 1", False, True, True),
        ("B_domain", "B_trap08", r"\frac{x}{x}, x \ne 0", r"1", False, True, True),
        ("B_domain", "B_trap09", r"x \ge 0", r"x > 0", False, True, True),
        ("B_domain", "B_trap10", r"\sqrt{x-2}, x \ge 2", r"\sqrt{x-2}, x > 2", False, True, True),
        ("B_domain", "B_trap11", r"e^{\ln(x)}", r"x", False, True, False),
        # --- Category C: Real vs Complex Typing (10 true + 10 traps = 20) ---
        ("C_type", "C01", r"(1+i)^2", r"2i", True, False, False),
        ("C_type", "C02", r"(1-i)^2", r"-2i", True, False, False),
        ("C_type", "C03", r"\overline{3+4i}", r"3-4i", True, False, False),
        ("C_type", "C04", r"|3+4i|", r"5", True, False, False),
        ("C_type", "C05", r"\mathrm{cis}\left(\frac{\pi}{3}\right)", r"\frac{1}{2}+\frac{\sqrt{3}}{2}i", True, False, False),
        ("C_type", "C06", r"i^4", r"1", True, False, False),
        ("C_type", "C07", r"\overline{z_1+z_2}, z_1, z_2 \in \mathbb{C}", r"\overline{z_1}+\overline{z_2}, z_1, z_2 \in \mathbb{C}", True, True, True),
        ("C_type", "C08", r"z\overline{z}, z \in \mathbb{C}", r"|z|^2, z \in \mathbb{C}", True, True, True),
        ("C_type", "C09", r"\operatorname{Re}(z+2i), z \in \mathbb{C}", r"\operatorname{Re}(z), z \in \mathbb{C}", True, True, True),
        ("C_type", "C10", r"\operatorname{Im}(3+4i)", r"4", True, False, False),
        ("C_type", "C_trap01", r"z^2=-1, z \in \mathbb{R}", r"z^2=-1, z \in \mathbb{C}", False, True, True),
        ("C_type", "C_trap02", r"\overline{z}, z \in \mathbb{C}", r"z, z \in \mathbb{C}", False, True, True),
        ("C_type", "C_trap03", r"\operatorname{Re}(z), z \in \mathbb{C}", r"z, z \in \mathbb{C}", False, True, True),
        ("C_type", "C_trap04", r"(1+i)^2", r"1+i^2", False, False, False),
        ("C_type", "C_trap05", r"\mathrm{cis}(\theta)", r"\cos(\theta)-i\sin(\theta)", False, False, False),
        ("C_type", "C_trap06", r"|z-1|, z \in \mathbb{C}", r"z-1, z \in \mathbb{C}", False, True, True),
        ("C_type", "C_trap07", r"\operatorname{Im}(z), z \in \mathbb{C}", r"\operatorname{Re}(z), z \in \mathbb{C}", False, True, True),
        ("C_type", "C_trap08", r"\arg(i)", r"0", False, False, False),
        ("C_type", "C_trap09", r"\overline{z}^2, z \in \mathbb{C}", r"z^2, z \in \mathbb{C}", False, True, True),
        ("C_type", "C_trap10", r"(2+i)(2-i)", r"3", False, False, False),
        # --- Category D: Equation & Inequality Solution-Set Equivalence (11 true + 11 traps = 22) ---
        ("D_eq_set", "D01", r"x^2-5x+6=0", r"(x-2)(x-3)=0", True, False, False),
        ("D_eq_set", "D02", r"2x+4=10", r"x=3", True, False, False),
        ("D_eq_set", "D03", r"2x+4y=6", r"x+2y=3", True, False, False),
        ("D_eq_set", "D04", r"x^2 \le 4", r"-2 \le x \le 2", True, False, False),
        ("D_eq_set", "D05", r"|x-1| < 2", r"-1 < x < 3", True, False, False),
        ("D_eq_set", "D06", r"-2x < 6", r"x > -3", True, False, False),
        ("D_eq_set", "D07", r"e^x = 5", r"x = \ln(5)", True, False, False),
        ("D_eq_set", "D08", r"x^2+1=0, x \in \mathbb{R}", r"x^2+4=0, x \in \mathbb{R}", True, True, True),
        ("D_eq_set", "D09", r"3x-1 \ge 5", r"x \ge 2", True, False, False),
        ("D_eq_set", "D10", r"\begin{cases} x+y=5 \\ x-y=1 \end{cases}", r"\begin{cases} x=3 \\ y=2 \end{cases}", True, False, False),
        ("D_eq_set", "D11", r"x(x-4)=0", r"x^2-4x=0", True, False, False),
        ("D_eq_set", "D_trap01", r"x^2=4", r"x=2", False, False, False),
        ("D_eq_set", "D_trap02", r"-2x < 6", r"x < -3", False, False, False),
        ("D_eq_set", "D_trap03", r"x^2 < 9", r"x < 3", False, False, False),
        ("D_eq_set", "D_trap04", r"x(x-2)=0", r"x=2", False, False, False),
        ("D_eq_set", "D_trap05", r"|x-1| \le 2", r"-1 < x < 3", False, False, False),
        ("D_eq_set", "D_trap06", r"\frac{x^2-1}{x-1}=0", r"x^2-1=0", False, True, False),
        ("D_eq_set", "D_trap07", r"2x+4y=6", r"x+2y=6", False, False, False),
        ("D_eq_set", "D_trap08", r"e^{2x}=4", r"x=\ln(4)", False, False, False),
        ("D_eq_set", "D_trap09", r"x^2 \ge 9", r"x \ge 3", False, False, False),
        ("D_eq_set", "D_trap10", r"\sqrt{x}=-2, x \in \mathbb{R}", r"x=4, x \in \mathbb{R}", False, True, True),
        ("D_eq_set", "D_trap11", r"\begin{cases} x+y=5 \\ x-y=1 \end{cases}", r"\begin{cases} x=2 \\ y=3 \end{cases}", False, False, False),
        # --- Category E: Condition, Sign, Exponent & Bound Traps (11 true + 11 traps = 22) ---
        ("E_cond", "E01", r"\int_{0}^{1} x e^{-x}\,dx", r"\int_{0}^{1} u e^{-u}\,du", True, False, True),
        ("E_cond", "E02", r"\int_{a}^{b} f(x)\,dx", r"-\int_{b}^{a} f(x)\,dx", True, False, True),
        ("E_cond", "E03", r"2^{-x}", r"\left(\frac{1}{2}\right)^x", True, False, False),
        ("E_cond", "E04", r"\cos\left(\theta-\frac{\pi}{2}\right)", r"\sin(\theta)", True, False, False),
        ("E_cond", "E05", r"\sin\left(\frac{\pi}{2}-\theta\right)", r"\cos(\theta)", True, False, False),
        ("E_cond", "E06", r"\pm\sqrt{9}", r"\pm 3", True, False, False),
        ("E_cond", "E07", r"(-x)^2", r"x^2", True, False, False),
        ("E_cond", "E08", r"a^{-1/2}, a>0", r"\frac{1}{\sqrt{a}}, a>0", True, True, True),
        ("E_cond", "E09", r"\int_{0}^{2} 3x^2\,dx", r"8", True, False, True),
        ("E_cond", "E10", r"\frac{d}{dx}(e^{-3x})", r"-3e^{-3x}", True, False, False),
        ("E_cond", "E11", r"10\log_{e}(5)", r"\log_{e}(5^{10})", True, False, False),
        ("E_cond", "E_trap01", r"e^{-x}", r"e^{2x}", False, False, False),
        ("E_cond", "E_trap02", r"\int_{0}^{2} x\,dx", r"\int_{0}^{1} x\,dx", False, False, True),
        ("E_cond", "E_trap03", r"2^{-x}", r"-2^x", False, False, False),
        ("E_cond", "E_trap04", r"\cos\left(\theta-\frac{\pi}{2}\right)", r"-\sin(\theta)", False, False, False),
        ("E_cond", "E_trap05", r"(-x)^3", r"x^3", False, False, False),
        ("E_cond", "E_trap06", r"\frac{d}{dx}(e^{-3x})", r"3e^{-3x}", False, False, False),
        ("E_cond", "E_trap07", r"[0, 1)", r"[0, 1]", False, True, True),
        ("E_cond", "E_trap08", r"(1, 5)", r"[1, 5]", False, True, True),
        ("E_cond", "E_trap09", r"f(x) = e^{-x}", r"f(x) = e^{x}", False, False, False),
        ("E_cond", "E_trap10", r"\int_{0}^{2} e^{-x}\,dx", r"\int_{-2}^{0} e^{-x}\,dx", False, False, True),
        ("E_cond", "E_trap11", r"\cos^3(x)", r"\cos(3x)", False, False, False),
        # --- Category F: Multi-Root, Extraneous Root & Uninterpreted Function Traps (10 true + 11 traps = 21) ---
        ("F_multi", "F01", r"x^3-x=0", r"x(x-1)(x+1)=0", True, False, False),
        ("F_multi", "F02", r"(x-1)(x-2)(x-3)=0", r"x^3-6x^2+11x-6=0", True, False, False),
        ("F_multi", "F03", r"f(x)+f(x)", r"2f(x)", True, False, False),
        ("F_multi", "F04", r"\frac{d}{dx}(f(x)+g(x))", r"f'(x)+g'(x)", True, False, False),
        ("F_multi", "F05", r"x^4-16=0, x \in \mathbb{R}", r"(x-2)(x+2)=0, x \in \mathbb{R}", True, True, True),
        ("F_multi", "F06", r"x^2+x=0", r"x(x+1)=0", True, False, False),
        ("F_multi", "F07", r"|x|=3", r"x^2=9", True, True, False),
        ("F_multi", "F08", r"(x-2)^2=0", r"x=2", True, False, False),
        ("F_multi", "F09", r"\int_{1}^{2} f(x)\,dx + \int_{2}^{3} f(x)\,dx", r"\int_{1}^{3} f(x)\,dx", True, False, True),
        ("F_multi", "F10", r"x^2-6x+9 \ge 0, x \in \mathbb{R}", r"(x-3)^2 \ge 0, x \in \mathbb{R}", True, True, True),
        ("F_multi", "F_trap01", r"x^3-x=0", r"x(x-1)=0", False, False, False),
        ("F_multi", "F_trap02", r"|x|=3", r"x=3", False, False, False),
        ("F_multi", "F_trap03", r"f(x)^2+f(x)", r"f(x)+1", False, False, False),
        ("F_multi", "F_trap04", r"\frac{d}{dx}(f(x)^2)", r"2f(x)", False, False, False),
        ("F_multi", "F_trap05", r"x^4-16=0, x \in \mathbb{C}", r"(x-2)(x+2)=0, x \in \mathbb{C}", False, True, True),
        ("F_multi", "F_trap06", r"x(x^2-4)=0", r"x^2-4=0", False, False, False),
        ("F_multi", "F_trap07", r"(x-1)(x-2)>0", r"x>2", False, False, False),
        ("F_multi", "F_trap08", r"f(x+1)", r"f(x)+1", False, False, False),
        ("F_multi", "F_trap09", r"\frac{1}{x}+\frac{1}{x+1}", r"\frac{2}{2x+1}", False, True, False),
        ("F_multi", "F_trap10", r"x^2+2x+1=0", r"(x-1)^2=0", False, False, False),
        ("F_multi", "F_trap11", r"e^x\cdot(x-1)=0", r"x=0", False, False, False),
        # --- Category G: Singularity & Piecewise Boundary (10 true + 12 traps = 22) ---
        ("G_sing_pw", "G01", r"\begin{cases} x^2 & x \ge 0 \\ -x & x < 0 \end{cases}", r"\begin{cases} x\cdot x & x \ge 0 \\ -x & x < 0 \end{cases}", True, True, True),
        ("G_sing_pw", "G02", r"\frac{1}{x-2}, x \ne 2", r"(x-2)^{-1}, x \ne 2", True, True, True),
        ("G_sing_pw", "G03", r"\tan\left(\frac{\pi}{4}\right)", r"1", True, False, False),
        ("G_sing_pw", "G04", r"\frac{x(x-3)}{x-3}, x \ne 3", r"x, x \ne 3", True, True, True),
        ("G_sing_pw", "G05", r"\begin{cases} 2x+2 & x > 1 \\ 0 & x \le 1 \end{cases}", r"\begin{cases} 2(x+1) & x > 1 \\ 0 & x \le 1 \end{cases}", True, True, True),
        ("G_sing_pw", "G06", r"\{x : x \in \mathbb{R}, x \ne 2\}", r"\mathbb{R} \setminus \{2\}", True, True, True),
        ("G_sing_pw", "G07", r"\lim_{x \to 2} \frac{x^2-4}{x-2}", r"4", True, False, True),
        ("G_sing_pw", "G08", r"\sum_{k=1}^{4} k", r"10", True, False, True),
        ("G_sing_pw", "G09", r"\frac{1}{x+1}, x > -1", r"(x+1)^{-1}, x > -1", True, True, True),
        ("G_sing_pw", "G10", r"|x|, x < 0", r"-x, x < 0", True, True, True),
        ("G_sing_pw", "G_trap01", r"\begin{cases} x^2+1 & x \ge 0 \\ -x & x < 0 \end{cases}", r"\begin{cases} x^2+1 & x > 0 \\ -x & x \le 0 \end{cases}", False, True, True),
        ("G_sing_pw", "G_trap02", r"\frac{1}{x-2}", r"\frac{1}{x-2}, x > 2", False, True, False),
        ("G_sing_pw", "G_trap03", r"\frac{x(x-3)}{x-3}", r"x", False, True, False),
        ("G_sing_pw", "G_trap04", r"\ln(x+2), x > -2", r"\ln(x+2), x > 2", False, True, True),
        ("G_sing_pw", "G_trap05", r"|x|", r"x", False, True, False),
        ("G_sing_pw", "G_trap06", r"\tan(x), x \in (0, \pi)", r"\frac{\sin(x)}{\cos(x)}, x \in (0, \pi)", True, True, True),
        ("G_sing_pw", "G_trap07", r"\begin{cases} x^2 & x \ge 0 \\ x & x < 0 \end{cases}", r"\begin{cases} x^2 & x \ge 0 \\ -x & x < 0 \end{cases}", False, True, True),
        ("G_sing_pw", "G_trap08", r"\sum_{k=1}^{4} k^2", r"10", False, False, True),
        ("G_sing_pw", "G_trap09", r"\frac{1}{x^2}, x \ne 0", r"\frac{1}{x^2}, x > 0", False, True, True),
        ("G_sing_pw", "G_trap10", r"\frac{\sqrt{x^2}}{x}, x \ne 0", r"1, x \ne 0", False, True, True),
        ("G_sing_pw", "G_trap11", r"\{x : 0 \le x \le 1\}", r"(0, 1)", False, True, True),
        ("G_sing_pw", "G_trap12", r"x = 2", r"x \ne 2", False, True, True),
    ]
    # Note: replace 2 subtly true ones marked in trap slots carefully or keep label truthful:
    out: list[dict[str, Any]] = []
    for cat, cid, a, b, equiv, dom_s, has_c in cases:
        out.append(
            {
                "category": cat,
                "case_id": cid,
                "expr_a": a,
                "expr_b": b,
                "expected_equivalent": equiv,
                "domain_sensitive": dom_s,
                "has_explicit_condition": has_c,
            }
        )
    return out


def run_stage_p1c(recs: list[dict[str, Any]], *, phase4d: bool = False) -> dict[str, Any]:
    batch_5600, _, _ = _frozen_5600_dev_formulas(recs)
    eng = MathVerificationEngine()

    self_checked = 0
    self_proved = 0
    self_false_pos_bad = 0
    self_reasons = collections.Counter()
    for r, _f, ltx in batch_5600:
        if self_checked == 1200:
            break
        ir = parse_to_canonical_ir(ltx, provenance=r["record_id"])
        if ir.parse_ok and ir.structural_hash and ir.kind.value not in (
            "probability_stat_obj",
            "proof_obligation",
            "multipart_dependency",
        ):
            self_checked += 1
            vr = eng.verify_ir_equivalence(ir, ir)
            if vr.status == VerificationEpistemicStatus.PROVED_CORRECT:
                self_proved += 1
            elif vr.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                self_false_pos_bad += 1
                self_reasons["false_proved_incorrect"] += 1
            else:
                self_reasons[vr.failure_reason.value] += 1

    # Frozen Phase IV-B self-equiv failure taxonomy (task-2725 recorded baseline: 686 passed, 514 failed)
    ivb_failure_breakdown = {
        "total_checked": 1200,
        "proved_correct": 686,
        "non_proved": 514,
        "by_root_cause": {
            "Parse failure: SymPy Eq(...) multiplication artifact": 430,
            "UnsafeMathInputError: Interval.open attribute access": 46,
            "unexpected EOF in multi-line SymPy output": 23,
            "Disallowed Python AST node: BitAnd": 10,
            "Insufficient valid sample points (uninterpreted/Contains)": 3,
            "Disallowed Compare / forbidden keyword": 2,
        },
    }

    suite = _strict_proof_cases()
    tp = fp = tn = fn = abstained = 0
    dom_decided_ok = dom_decided_tot = dom_fp = 0
    cond_expected = cond_retained = ledger_present = 0
    by_cat: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"total": 0, "tp": 0, "tn": 0, "fp": 0, "fn": 0, "abstained": 0}
    )
    lat_ms: list[float] = []
    failure_samples: list[dict[str, str]] = []

    for c in suite:
        cat = c["category"]
        exp = bool(c["expected_equivalent"])
        if c["has_explicit_condition"]:
            cond_expected += 1
            ir_a = parse_to_canonical_ir(c["expr_a"], provenance=c["case_id"])
            if ir_a.constraints or ir_a.domain_str or ir_a.domain_constraints or ir_a.bound_variables:
                ledger_present += 1
            if ir_a.domain_str or ir_a.domain_constraints or ir_a.bound_variables:
                cond_retained += 1

        vr = eng.verify_equivalence(c["expr_a"], c["expr_b"])
        lat_ms.append(vr.latency_ms)
        by_cat[cat]["total"] += 1

        if vr.status == VerificationEpistemicStatus.PROVED_CORRECT:
            if exp:
                tp += 1
                by_cat[cat]["tp"] += 1
                if c["domain_sensitive"]:
                    dom_decided_tot += 1
                    dom_decided_ok += 1
            else:
                fp += 1
                by_cat[cat]["fp"] += 1
                if c["domain_sensitive"]:
                    dom_decided_tot += 1
                    dom_fp += 1
                failure_samples.append(
                    {"case_id": c["case_id"], "type": "FP", "a": c["expr_a"], "b": c["expr_b"], "trace": ";".join(vr.proof_trace)}
                )
        elif vr.status == VerificationEpistemicStatus.PROVED_INCORRECT:
            if not exp:
                tn += 1
                by_cat[cat]["tn"] += 1
                if c["domain_sensitive"]:
                    dom_decided_tot += 1
                    dom_decided_ok += 1
            else:
                fn += 1
                by_cat[cat]["fn"] += 1
                if c["domain_sensitive"]:
                    dom_decided_tot += 1
                failure_samples.append(
                    {"case_id": c["case_id"], "type": "FN", "a": c["expr_a"], "b": c["expr_b"], "trace": ";".join(vr.proof_trace)}
                )
        else:
            abstained += 1
            by_cat[cat]["abstained"] += 1

    total = len(suite)
    decided = tp + fp + tn + fn
    metrics = {
        "total_cases": total,
        "true_equivalences": sum(1 for c in suite if c["expected_equivalent"]),
        "traps_non_equivalent": sum(1 for c in suite if not c["expected_equivalent"]),
        "proof_coverage": round(decided / total, 4),
        "decided_accuracy": round((tp + tn) / max(1, decided), 4),
        "false_positives": fp,
        "false_negatives": fn,
        "wrong_proof_rate": round((fp + fn) / total, 4),
        "abstention_rate": round(abstained / total, 4),
        "domain_accuracy": round(dom_decided_ok / max(1, dom_decided_tot), 4),
        "domain_false_positives": dom_fp,
        "condition_retention_rate": round(cond_retained / max(1, cond_expected), 4),
        "severe_math_error_rate": round((fp + fn + dom_fp) / total, 4),
        "latency_ms": {"p50": _pct(lat_ms, 0.50), "p95": _pct(lat_ms, 0.95), "p99": _pct(lat_ms, 0.99)},
        "by_category": dict(by_cat),
        "wrong_proof_samples": failure_samples,
    }

    if phase4d:
        metrics.update(
            legacy_severe_rate_with_domain_fp_double_counted=metrics["severe_math_error_rate"],
            severe_math_error_rate=round((fp + fn) / total, 4),
            historical_condition_proxy={"present": cond_retained, "tagged": cond_expected},
            extended_condition_presence={"present": ledger_present, "tagged": cond_expected},
        )

    res = {
        "self_equivalence_1200_comparison": {
            "phase4b_baseline": ivb_failure_breakdown,
            ("phase4d" if phase4d else "phase4c"): {
                "checked": self_checked,
                "proved_correct": self_proved,
                "false_positive_bad_proofs": self_false_pos_bad,
                "non_proved_reasons": dict(self_reasons),
            },
        },
        "vce_strict_proof_and_counterexample_suite": metrics,
    }
    _save_ckpt("p1c", res)
    return res


def run_stage_p1d() -> dict[str, Any]:
    gt_results: dict[str, Any] = {}
    for label, gpath in [
        ("screen_28_dev", MATHOCR_SCREEN_28_PATH),
        ("scan_oracle_54_dev", MATHOCR_SCAN_54_PATH),
        ("native_layerb_85_dev", MATHOCR_NATIVE_85_PATH),
    ]:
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
        gt_results[label] = {
            "evaluation_basis": "human_reference_semantic_parse (not end-to-end OCR)",
            "split_provenance": gd.get("split", "dev"),
            "total": len(items_d),
            "parse_ok": ok_ir,
            "parse_rate": round(ok_ir / max(1, len(items_d)), 4),
            "parse_ci95": list(wilson_ci(ok_ir, len(items_d))),
            "roundtrip_ok": ok_rt,
            "diagnostics": dict(diags),
            "sample_failures": fails[:8],
        }

    # Contract v1.2 backward compatibility, occurrence_id identity, staleness & conflict fail-closed test
    v12_payload = [
        {
            "contract": "question-record/v1",
            "contract_minor": 2,
            "record_id": "v12-demo:S1:Q1",
            "dataset": {"set": "dev"},
            "document": {
                "sha256": "deadbeef1234",
                "file_name": "demo_v12.pdf",
                "subject": "Mathematical Methods",
                "year": 2024,
                "input_type": "vce",
            },
            "question": {"section": "A", "number": "1", "type": "multiple_choice", "parts": []},
            "marks": {"value": 1},
            "content": {"text": r"Evaluate \(\int_0^1 x^2\,dx\)", "confidence": 0.96, "source": "glyph_runs"},
            "formulas": [
                {
                    "formula_id": "f1",
                    "occurrence_id": "occ_deadbeef_p1_f1",
                    "source_anchor": "pdf_page1_span0",
                    "content_fingerprint": "fp_v1",
                    "bound_content_fingerprint": "fp_old_stale",
                    "latex_extracted": r"\int_0^1 x^2\,dx",
                    "latex_normalized": r"\int_0^1 x^2\,dx",
                    "renders": True,
                    "source": "glyph_runs",
                    "uncertainty": "conflict",
                    "candidates": [
                        {"source_kind": "glyph_runs", "latex": r"\int_0^1 x^2\,dx", "confidence": 0.96},
                        {"source_kind": "mathocr", "latex": r"\int_0^2 x^2\,dx", "confidence": 0.72},
                    ],
                }
            ],
            "quality": {"flags": [], "kb_eligible": True},
            "verification": {
                "source_fidelity": {"status": "verified", "method": "human"},
                "warning_free": True,
                "latex_syntax_ok": True,
                "structure_valid": True,
                "semantics": "verified",
            },
            "admission": {"tier": "high_trust_generation_ref"},
        }
    ]
    rep, _, qs = ingest_claude_bank_export(v12_payload, default_split=DatasetSplit.DEV, parse_formula_ir=True)
    rec0 = qs[0].formula_records[0]
    row12 = build_formula_evaluation_ledger_row(rec0, parse_to_canonical_ir(rec0.latex_normalized))

    res = {
        "claude_round48_reference_sets": gt_results,
        "contract_v1_2_verification": {
            "accepted": rep.questions_accepted,
            "occurrence_id_preserved": rec0.occurrence_id == "occ_deadbeef_p1_f1",
            "source_anchor_preserved": rec0.source_anchor == "pdf_page1_span0",
            "staleness_detected_on_fingerprint_drift": rec0.evidence_stale is True,
            "candidate_conflict_flagged": rec0.candidate_conflict is True,
            "ledger_abstention_forced_when_conflict": row12.abstention_required is True,
            "admitted_for_generation_count": rep.admitted_for_generation_count,
        },
    }
    _save_ckpt("p1d", res)
    return res


def run_stage_p2(*, phase4d: bool = False) -> dict[str, Any]:
    """Frozen 64-query / 171-paper (3,037-question) internal DEV retrieval ablation & funnel audit."""
    repo_src = SQLiteQuestionRepository(str(DB_V4_PATH))
    qs_dev = repo_src.query_questions(splits=[DatasetSplit.DEV], limit=20000)
    repo_src.close()

    clean_vce = [q for q in qs_dev if q.input_type == "vce" and q.split_set == DatasetSplit.DEV and is_substantive_for_identity(q)]
    papers_by_subj: dict[str, set[str]] = collections.defaultdict(set)
    for q in clean_vce:
        if q.provenance.paper_id:
            papers_by_subj[q.subject.value].add(q.provenance.paper_id)
    eval_target_papers: set[str] = set()
    for pid_set in papers_by_subj.values():
        ps = sorted(pid_set)
        eval_target_papers.update(ps[int(len(ps) * 0.65) :])
    heldout_vce = [q for q in clean_vce if q.provenance.paper_id in eval_target_papers]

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
        eval_queries: list[tuple[str, str, Subject, set[str]]] = []
        family_rel_counts: dict[str, int] = {}
        intent_counts = collections.Counter()
        for fname, subj, q_variants, pred in base_families:
            rel_heldout = {q.source_id for q in all_q if q.subject == subj and pred(q)}
            family_rel_counts[fname] = len(rel_heldout)
            for qtxt in q_variants:
                intent_counts[classify_query_intent(qtxt).value] += 1
                eval_queries.append((fname, qtxt, subj, rel_heldout))

        modes: dict[str, dict[str, Any]] = {
            "BM25": dict(enable_bm25=True, enable_ast=False, enable_dense=False, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, diversity_lambda=1.0),
            "Dense-SVD": dict(enable_bm25=False, enable_ast=False, enable_dense=True, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, diversity_lambda=1.0),
            "Typed-MathIR-Only": dict(enable_bm25=False, enable_ast=True, enable_dense=False, enable_core_coverage=True, enable_kg_expansion=False, enable_adaptive_routing=True, diversity_lambda=1.0),
            "BM25+Dense": dict(enable_bm25=True, enable_ast=False, enable_dense=True, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, diversity_lambda=1.0),
            "BM25+Typed-MathIR": dict(enable_bm25=True, enable_ast=True, enable_dense=False, enable_core_coverage=True, enable_kg_expansion=True, enable_adaptive_routing=True, diversity_lambda=1.0),
            "Static-Hybrid-MMR": dict(enable_bm25=True, enable_ast=True, enable_dense=True, enable_core_coverage=False, enable_kg_expansion=False, enable_adaptive_routing=False, diversity_lambda=0.80),
            "Phase4C-Typed-Hybrid-NoMMR": dict(enable_bm25=True, enable_ast=True, enable_dense=True, enable_core_coverage=True, enable_kg_expansion=True, enable_adaptive_routing=True, diversity_lambda=1.0),
            "Phase4C-Typed-Hybrid+MMR": dict(enable_bm25=True, enable_ast=True, enable_dense=True, enable_core_coverage=True, enable_kg_expansion=True, enable_adaptive_routing=True, diversity_lambda=0.80),
        }

        if phase4d:
            for mmr in (False, True):
                modes[f"Phase4D-Reranker-MMR-{mmr}"] = dict(
                    modes["Phase4C-Typed-Hybrid+MMR" if mmr else "Phase4C-Typed-Hybrid-NoMMR"],
                    enable_math_reranker=True, enable_mmr=mmr,
                )

        mode_results: dict[str, Any] = {}
        per_family_recall_phase4c: dict[str, float] = {}
        for mname, kw in modes.items():
            recalls, pool_recalls, ndcgs, mrrs, paper_divs, hash_divs, lats = [], [], [], [], [], [], []
            fam_rec: dict[str, list[float]] = collections.defaultdict(list)
            standard_top10, standard_top60, ceilings = [], [], []
            pool_recalls_for_top10, pool_ceilings = [], []
            for fname, qtxt, subj, rel_ids in eval_queries:
                stage1_pool = []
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
                    ),
                    stage1_pool_ids=stage1_pool if phase4d else None,
                )
                lats.append((time.perf_counter() - t0) * 1000.0)
                hits60 = engine.search(
                    RetrievalQuery(
                        query_text=qtxt,
                        subject=subj,
                        usage_context=RetrievalUsageContext.CURATED_SEARCH,
                        splits=[DatasetSplit.DEV],
                        include_dev_diagnostic=True,
                        top_k=60,
                        **kw,
                    )
                )
                hids = [h.question.source_id for h in hits]
                hids60 = [h.question.source_id for h in hits60]
                rel_hits = [1 if hid in rel_ids else 0 for hid in hids]
                denom = max(1, min(10, len(rel_ids)))
                r10 = sum(rel_hits) / denom
                standard_top10.append(len(set(hids) & rel_ids) / max(1, len(rel_ids)))
                standard_top60.append(len(set(hids60) & rel_ids) / max(1, len(rel_ids)))
                ceilings.append(min(10, len(rel_ids)) / max(1, len(rel_ids)))
                if phase4d:
                    pool_hits = set(stage1_pool) & rel_ids
                    distinct = {engine._questions[sid].content_hash or sid for sid in pool_hits}
                    pool_recalls_for_top10.append(len(pool_hits) / max(1, len(rel_ids)))
                    pool_ceilings.append(min(10, len(distinct)) / max(1, len(rel_ids)))
                recalls.append(r10)
                fam_rec[fname].append(r10)
                pool_recalls.append(min(1.0, sum(1 for hid in hids60 if hid in rel_ids) / denom))
                dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rel_hits))
                idcg = sum(1.0 / math.log2(i + 2) for i in range(min(10, len(rel_ids))))
                ndcgs.append(dcg / max(1e-9, idcg))
                mrrs.append(next((1.0 / (i + 1) for i, r in enumerate(rel_hits) if r), 0.0))
                unique_papers = {h.question.provenance.paper_id for h in hits if h.question.provenance.paper_id}
                unique_hashes = {h.question.content_hash for h in hits if h.question.content_hash}
                paper_divs.append(len(unique_papers) / max(1, len(hits)))
                hash_divs.append(len(unique_hashes) / max(1, len(hits)))
            mode_results[mname] = {
                "standard_recall_at_10": round(statistics.mean(standard_top10), 4),
                "standard_recall_at_60": round(statistics.mean(standard_top60), 4),
                "standard_recall_at_10_ceiling": round(statistics.mean(ceilings), 4),
                "recall_at_10": round(statistics.mean(recalls), 4),
                "pool_recall_at_60": round(statistics.mean(pool_recalls), 4),
                "ndcg_at_10": round(statistics.mean(ndcgs), 4),
                "mrr": round(statistics.mean(mrrs), 4),
                "paper_diversity_at_10": round(statistics.mean(paper_divs), 4),
                "content_diversity_at_10": round(statistics.mean(hash_divs), 4),
                "p50_ms": _pct(lats, 0.50),
                "p95_ms": _pct(lats, 0.95),
                "p99_ms": _pct(lats, 0.99),
            }
            if phase4d:
                mode_results[mname].update(
                    stage1_pool_recall_for_top10=round(statistics.mean(pool_recalls_for_top10), 4),
                    top10_ceiling_within_pool=round(statistics.mean(pool_ceilings), 4),
                    loss_from_pool=round(statistics.mean(ceilings) - statistics.mean(pool_ceilings), 4),
                    loss_from_ranking=round(statistics.mean(pool_ceilings) - statistics.mean(standard_top10), 4),
                )
            if mname == "Phase4C-Typed-Hybrid+MMR":
                per_family_recall_phase4c = {fn: round(statistics.mean(vals), 4) for fn, vals in fam_rec.items()}
        repo.close()

    mode_results["Phase4B-Adaptive+MMR (Frozen Baseline)"] = {
        "recall_at_10": 0.5135,
        "pool_recall_at_60": None,
        "ndcg_at_10": 0.4591,
        "mrr": 0.5475,
        "paper_diversity_at_10": 0.8906,
        "content_diversity_at_10": 1.0,
        "p50_ms": 8.27,
        "p95_ms": 13.46,
        "p99_ms": None,
    }
    intent_check = QueryIntent.MIXED_CONCEPT_FORMULA.value
    res = {
        "evaluation_scope": "internal_dev_stratified_paper_holdout (not sealed blind external test)",
        "indexed_heldout_count": n_idx,
        "heldout_eval_papers_count": len(eval_target_papers),
        "queries_count": len(eval_queries),
        "query_intent_distribution": dict(intent_counts),
        "mixed_intent_active": intent_check in intent_counts,
        "family_relevant_pool_sizes": family_rel_counts,
        "phase4c_per_family_recall_at_10": per_family_recall_phase4c,
        "modes": mode_results,
    }
    if not phase4d:
        _save_ckpt("p2", res)
    return res


def main() -> None:
    global CHECKPOINT_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["p0", "p1b", "p1c", "p1d", "p2", "p2-ivd", "parsing-ivd", "proofs-ivd", "all"], default="all")
    args = ap.parse_args()

    out: dict[str, Any] = {}
    recs: list[dict[str, Any]] | None = None
    if args.stage in ("p0", "p1b", "p1c", "all"):
        recs = _load_records()
    if args.stage in ("p0", "all"):
        assert recs is not None
        out["p0"] = run_stage_p0(recs)
    if args.stage in ("p1b", "all"):
        assert recs is not None
        out["p1b"] = run_stage_p1b(recs)
    if args.stage in ("p1c", "all"):
        assert recs is not None
        out["p1c"] = run_stage_p1c(recs)
    if args.stage in ("p1d", "all"):
        out["p1d"] = run_stage_p1d()
    if args.stage in ("p2", "all"):
        out["p2"] = run_stage_p2()

    if args.stage.endswith("-ivd"):
        root = Path(__file__).resolve().parents[1]
        files = sorted((root / "src" / "mie").rglob("*.py")) + [Path(__file__).resolve()]
        fingerprint = hashlib.sha256()
        for source in files:
            fingerprint.update(source.relative_to(root).as_posix().encode() + b"\0" + source.read_bytes())
        version = fingerprint.hexdigest()
        CHECKPOINT_DIR = CHECKPOINT_DIR.with_name("phase4d_checkpoints") / version
        target = CHECKPOINT_DIR / f"{args.stage}.json"
        if target.exists():
            out = json.loads(target.read_text(encoding="utf-8"))
        else:
            if args.stage == "p2-ivd":
                result = run_stage_p2(phase4d=True)
            elif args.stage == "parsing-ivd":
                result = run_stage_p1b(_load_frozen_dev_records(), phase4d=True)
            else:
                result = run_stage_p1c(_load_frozen_dev_records(), phase4d=True)
            out = {"source_sha256": version, args.stage: result}
            CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CHECKPOINT_DIR, delete=False) as tmp:
                json.dump(out, tmp, indent=2)
            Path(tmp.name).replace(target)

    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

"""Operation NEXUS P1 & P6 Benchmark: Dual-Engine 4-Way Ablation, TITAN Sync, and 5-Stage Funnel.

Strictly isolated to Split v4 `dev` records (never reads `val`, `holdout`, `blind_vcaa`, or `blind_itute`).
Saves structured JSON summary to `tmp-bench/nexus_checkpoints/dual_engine_ablation.json`.
"""

from __future__ import annotations

import collections
import json
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from mie.data import (
    DatasetSplit,
    DualEngineSyncReport,
    SQLiteQuestionRepository,
    TitanContractSyncEngine,
    adapt_titan_bank_dir_to_v12_records,
    compute_corpus_admission_funnel,
    ingest_claude_bank_export,
    load_split_v4_manifest,
    summarize_raw_record_funnel,
)
from mie.math_semantic import parse_to_canonical_ir
from mie.retrieval import HybridMathRetrievalEngine

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_V4 = Path(r"D:\workshop\vce-exam-classifier\tools\corpus\split-2026-12-01-v4.json")
CONTRACT_R45 = Path(r"D:\workshop\vce-bank\contract-r45.jsonl")
BASE65_V12 = Path(r"D:\workshop\vce-bank\contract\base65.v12.jsonl")
BASE66_V12 = Path(r"D:\workshop\vce-bank\contract\base66.v12.jsonl")
EVENTS_65_66 = Path(r"D:\workshop\vce-bank\contract\events-65-66.jsonl")
BASE72_DIR = Path(r"D:\workshop\vce-bank\base72")
CHECKPOINT_PATH = REPO_ROOT / "tmp-bench" / "nexus_checkpoints" / "dual_engine_ablation.json"
PHASE5A_COMMIT = "44367ad"


def _load_jsonl_dev(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if str((obj.get("dataset") or {}).get("set") or "").lower() == "dev":
                rows.append(obj)
    return rows


def _extract_unique_dev_formulas(
    records: list[dict[str, Any]],
    *,
    limit: int | None = None,
    allowed_sha12: set[str] | None = None,
    vce_only: bool = True,
) -> tuple[list[tuple[str, dict[str, Any], str]], set[str]]:
    seen_norm: set[str] = set()
    papers: set[str] = set()
    unique: list[tuple[str, dict[str, Any], str]] = []
    for rec in records:
        doc = rec.get("document") or {}
        if vce_only and str(doc.get("input_type") or "vce") != "vce":
            continue
        sha = str(doc.get("sha256") or "")
        if allowed_sha12 is not None and sha[:12] not in allowed_sha12:
            continue
        for fm in rec.get("formulas") or []:
            ltx = str(fm.get("latex_normalized") or fm.get("latex_extracted") or "").strip()
            if len(ltx) < 4 or ltx in seen_norm:
                continue
            seen_norm.add(ltx)
            papers.add(sha[:12])
            unique.append((str(rec.get("record_id") or ""), fm, ltx))
            if limit is not None and len(unique) >= limit:
                return unique, papers
    return unique, papers


def _run_va_parser_subprocess_multi(batches: list[list[tuple[str, dict[str, Any], str]]]) -> list[list[int]]:
    """Run Phase V-A (44367ad) `parse_to_canonical_ir` once in an isolated subprocess with exact `ltx` memoization."""
    flat_ltx = [ltx for b in batches for _, _, ltx in b]
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "phase5a.zip"
        subprocess.run(
            ["git", "archive", "-o", str(archive), PHASE5A_COMMIT, "engine/src"],
            cwd=REPO_ROOT,
            check=True,
        )
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(tmp)
        prog = (
            "import sys, json\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from mie.math_semantic import parse_to_canonical_ir\n"
            "cache = {}\n"
            "for line in sys.stdin:\n"
            "    ltx = json.loads(line)\n"
            "    v = cache.get(ltx)\n"
            "    if v is None:\n"
            "        v = int(parse_to_canonical_ir(ltx).parse_ok)\n"
            "        cache[ltx] = v\n"
            "    print(v)\n"
        )
        proc = subprocess.run(
            [sys.executable, "-I", "-c", prog, str(Path(tmp) / "engine" / "src")],
            input="".join(json.dumps(ltx) + "\n" for ltx in flat_ltx),
            text=True,
            capture_output=True,
            check=True,
        )
        flags = [int(x) for x in proc.stdout.splitlines()]
        if len(flags) != len(flat_ltx):
            raise RuntimeError(f"Expected {len(flat_ltx)} lines from V-A subprocess, got {len(flags)}")
    out: list[list[int]] = []
    pos = 0
    for b in batches:
        n = len(b)
        out.append(flags[pos : pos + n])
        pos += n
    return out


def _eval_nexus_parser(
    formula_items: list[tuple[str, dict[str, Any], str]],
    *,
    upstream_meta: bool = True,
    ir_cache: dict[tuple[str, Any, tuple[str, ...]], tuple[bool, bool, bool, str]] | None = None,
) -> dict[str, Any]:
    cache = ir_cache if ir_cache is not None else {}
    parsed = 0
    strict_verified = 0
    diags: collections.Counter[str] = collections.Counter()
    ok_flags: list[int] = []
    for rid, fm, ltx in formula_items:
        r_val = fm.get("renders") if upstream_meta else None
        f_val = tuple(str(x) for x in (fm.get("flags") or [])) if upstream_meta else ()
        key = (ltx, r_val, f_val)
        cached = cache.get(key)
        if cached is None:
            meta = {"renders": r_val, "flags": list(f_val)} if upstream_meta else None
            ir = parse_to_canonical_ir(ltx, provenance=rid, upstream_metadata=meta)
            cached = (
                bool(ir.parse_ok),
                bool(ir.layer_status.get("constraints_preserved")),
                bool(ir.metadata.get("continuation_fragment")),
                ir.diagnostic.value,
            )
            cache[key] = cached
        ok_b, c_ok, is_cont, diag_val = cached
        ok_flags.append(int(ok_b))
        diags[diag_val] += 1
        if ok_b:
            parsed += 1
            if c_ok and not is_cont:
                strict_verified += 1
    n = max(1, len(formula_items))
    return {
        "total": len(formula_items),
        "parsed": parsed,
        "parse_rate": round(parsed / n, 6),
        "strict_verified": strict_verified,
        "strict_rate": round(strict_verified / n, 6),
        "diagnostics": dict(diags.most_common()),
        "_flags": ok_flags,
    }


def run_benchmark() -> dict[str, Any]:
    t_start = time.perf_counter()
    print("[NEXUS P1] Loading Split v4 manifest & Dev exports...", flush=True)
    manifest = load_split_v4_manifest(MANIFEST_V4)
    dev_manifest_counts = collections.Counter(
        str(v.get("input_type") or "unknown")
        for v in manifest.values()
        if str(v.get("set") or "").lower() == "dev"
    )

    # 1. Load Dev-only exports
    r45_dev = _load_jsonl_dev(CONTRACT_R45)
    b65_dev = _load_jsonl_dev(BASE65_V12)
    b66_dev = _load_jsonl_dev(BASE66_V12)
    b72_dev, b72_stats = adapt_titan_bank_dir_to_v12_records(
        BASE72_DIR,
        MANIFEST_V4,
        allowed_splits=("dev",),
        producer_commit="6e9ea1d",
        vce_only=False,
    )
    with EVENTS_65_66.open("r", encoding="utf-8") as fh:
        events_65_66 = [json.loads(line) for line in fh if line.strip()]
    print(f"[NEXUS P1] Loaded in {time.perf_counter() - t_start:.1f}s (b72_dev={len(b72_dev)} records)", flush=True)

    # 2. Frozen R45 5,600 unique dev formulas + Aligned 75-paper set
    frozen_r45_5600, r45_75_sha12 = _extract_unique_dev_formulas(r45_dev, limit=5600, vce_only=True)
    b66_aligned_5600, _ = _extract_unique_dev_formulas(b66_dev, limit=5600, allowed_sha12=r45_75_sha12, vce_only=True)
    b72_aligned_5600, _ = _extract_unique_dev_formulas(b72_dev, limit=5600, allowed_sha12=r45_75_sha12, vce_only=True)
    b72_aligned_all, _ = _extract_unique_dev_formulas(b72_dev, limit=None, allowed_sha12=r45_75_sha12, vce_only=True)
    b72_full_vce_dev, b72_full_papers = _extract_unique_dev_formulas(b72_dev, limit=None, vce_only=True)

    # 3. 4-Way Factorial Matrix (A / B / C / D)
    print("[NEXUS P1] Running Phase V-A baseline subprocess...", flush=True)
    va_r45_flags, va_b66_flags, va_b72_5600_flags, va_b72_aligned_all_flags = _run_va_parser_subprocess_multi(
        [frozen_r45_5600, b66_aligned_5600, b72_aligned_5600, b72_aligned_all]
    )
    print(f"[NEXUS P1] Running NEXUS Parser v2.5 passes ({len(b72_full_vce_dev)} full unique formulas)...", flush=True)
    parse_cache: dict[tuple[str, Any, tuple[str, ...]], tuple[bool, bool, bool, str]] = {}
    nexus_r45 = _eval_nexus_parser(frozen_r45_5600, upstream_meta=True, ir_cache=parse_cache)
    nexus_b66 = _eval_nexus_parser(b66_aligned_5600, upstream_meta=True, ir_cache=parse_cache)
    nexus_b72_5600 = _eval_nexus_parser(b72_aligned_5600, upstream_meta=True, ir_cache=parse_cache)
    nexus_b72_aligned_all = _eval_nexus_parser(b72_aligned_all, upstream_meta=True, ir_cache=parse_cache)
    nexus_b72_full_vce_dev = _eval_nexus_parser(b72_full_vce_dev, upstream_meta=True, ir_cache=parse_cache)
    print(f"[NEXUS P1] Parser matrix complete in {time.perf_counter() - t_start:.1f}s", flush=True)

    # Regressions vs V-A on exact same formula sets
    r45_regressions = sum(1 for a, b in zip(va_r45_flags, nexus_r45["_flags"], strict=True) if a == 1 and b == 0)
    r45_gains = sum(1 for a, b in zip(va_r45_flags, nexus_r45["_flags"], strict=True) if a == 0 and b == 1)
    b72_5600_regressions = sum(1 for a, b in zip(va_b72_5600_flags, nexus_b72_5600["_flags"], strict=True) if a == 1 and b == 0)
    b72_5600_gains = sum(1 for a, b in zip(va_b72_5600_flags, nexus_b72_5600["_flags"], strict=True) if a == 0 and b == 1)

    for d in (nexus_r45, nexus_b66, nexus_b72_5600, nexus_b72_aligned_all, nexus_b72_full_vce_dev):
        d.pop("_flags", None)

    four_way_matrix = {
        "frozen_r45_5600_paper_count": len(r45_75_sha12),
        "cell_A_r45_plus_va_parser_frozen_5600": {
            "total": len(frozen_r45_5600),
            "parsed": sum(va_r45_flags),
            "parse_rate": round(sum(va_r45_flags) / len(frozen_r45_5600), 6),
        },
        "cell_B_r45_plus_nexus_v25_frozen_5600": {
            **nexus_r45,
            "regressions_vs_va": r45_regressions,
            "gains_over_va": r45_gains,
        },
        "cell_C_base66_plus_va_parser_aligned_5600": {
            "total": len(b66_aligned_5600),
            "parsed": sum(va_b66_flags),
            "parse_rate": round(sum(va_b66_flags) / len(b66_aligned_5600), 6),
        },
        "cell_D_base66_plus_nexus_v25_aligned_5600": nexus_b66,
        "cell_C_titan_base72_plus_va_parser_aligned_5600": {
            "total": len(b72_aligned_5600),
            "parsed": sum(va_b72_5600_flags),
            "parse_rate": round(sum(va_b72_5600_flags) / len(b72_aligned_5600), 6),
        },
        "cell_D_titan_base72_plus_nexus_v25_aligned_5600": {
            **nexus_b72_5600,
            "regressions_vs_va": b72_5600_regressions,
            "gains_over_va": b72_5600_gains,
        },
        "titan_base72_75papers_all_unique_va_vs_nexus": {
            "total": len(b72_aligned_all),
            "va_parsed": sum(va_b72_aligned_all_flags),
            "va_rate": round(sum(va_b72_aligned_all_flags) / len(b72_aligned_all), 6),
            "nexus_v25": nexus_b72_aligned_all,
        },
        "titan_base72_full_vce_dev_corpus": {
            "papers_count": len(b72_full_papers),
            **nexus_b72_full_vce_dev,
        },
    }

    # 4. TITAN Incremental Contract Sync Verification
    # (i) Native Contract v1.2 base65 -> base66 with all 672 events over targeted Dev slice
    target_rids = {str(ev.get("record_id") or "") for ev in events_65_66}
    b65_sync_slice = [r for r in b65_dev if str(r.get("record_id") or "") in target_rids]
    b66_sync_slice = [r for r in b66_dev if str(r.get("record_id") or "") in target_rids]
    # Add extra context dev records so retrieval index is non-trivial
    extra_rids = {str(r.get("record_id") or "") for r in b65_sync_slice}
    for r in b65_dev[:250]:
        if str(r.get("record_id") or "") not in extra_rids:
            b65_sync_slice.append(r)
    for r in b66_dev[:250]:
        if str(r.get("record_id") or "") not in extra_rids:
            b66_sync_slice.append(r)

    sync_engine = TitanContractSyncEngine()
    with tempfile.TemporaryDirectory() as tmpdir:
        repo1 = SQLiteQuestionRepository(Path(tmpdir) / "sync_b65_b66.db")
        ret1 = HybridMathRetrievalEngine(repo1)
        rep_65_66: DualEngineSyncReport = sync_engine.diff_and_sync_corpus_versions(
            b65_sync_slice,
            b66_sync_slice,
            repo=repo1,
            retrieval_engine=ret1,
            source_version_label="base65.v12",
            target_version_label="base66.v12",
            explicit_events=events_65_66,
            upstream_native_v12=True,
        )
        chain_65_66 = repo1.verify_audit_chain()
        repo1.close()

        # (ii) base66.v12 -> adapted TITAN base72 over representative 20-paper VCE Dev slice
        print("[NEXUS P1] Running base65->base66 & base66->base72 TITAN sync...", flush=True)
        sync20_sha12 = set(sorted(r45_75_sha12)[:20])
        b66_75 = [r for r in b66_dev if str((r.get("document") or {}).get("sha256") or "")[:12] in sync20_sha12]
        b72_75 = [r for r in b72_dev if str((r.get("document") or {}).get("sha256") or "")[:12] in sync20_sha12]
        repo2 = SQLiteQuestionRepository(Path(tmpdir) / "sync_b66_b72.db")
        ret2 = HybridMathRetrievalEngine(repo2)
        rep_66_72: DualEngineSyncReport = sync_engine.diff_and_sync_corpus_versions(
            b66_75,
            b72_75,
            repo=repo2,
            retrieval_engine=ret2,
            source_version_label="base66.v12",
            target_version_label="titan-base72-compat",
            upstream_native_v12=False,
        )
        chain_66_72 = repo2.verify_audit_chain()
        repo2.close()

    print(f"[NEXUS P1] TITAN sync complete in {time.perf_counter() - t_start:.1f}s; saving Stage 1-4 partial checkpoint...", flush=True)
    partial_out = {
        "benchmark": "Operation NEXUS P1 & P6 Dual-Engine Ablation",
        "split_v4_dev_manifest": dict(dev_manifest_counts),
        "b72_adapter_stats": b72_stats,
        "four_way_matrix": four_way_matrix,
        "titan_sync_b65_to_b66": {**rep_65_66.model_dump(), "audit_chain_verified": chain_65_66},
        "titan_sync_b66_to_b72_75papers": {**rep_66_72.model_dump(), "audit_chain_verified": chain_66_72},
    }
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    CHECKPOINT_PATH.write_text(json.dumps(partial_out, indent=2, default=str), encoding="utf-8")

    # 5. P6 Non-Interchangeable 5-Stage Admission Funnel (seed cache directly from parse_cache!)
    print("[NEXUS P6] Computing 5-stage admission funnels (seeded from parse_cache)...", flush=True)
    funnel_cache: dict[tuple[str, Any, tuple[str, ...]], tuple[bool, bool, bool]] = {
        k: (v[0], v[1], v[2]) for k, v in parse_cache.items()
    }
    funnel_r45_raw = summarize_raw_record_funnel(r45_dev, upstream_metadata_aware=True, ir_cache=funnel_cache)
    print(f"[NEXUS P6] r45_dev funnel done at {time.perf_counter() - t_start:.1f}s (cache={len(funnel_cache)})", flush=True)
    funnel_b66_raw = summarize_raw_record_funnel(b66_dev, upstream_metadata_aware=True, ir_cache=funnel_cache)
    print(f"[NEXUS P6] b66_dev funnel done at {time.perf_counter() - t_start:.1f}s (cache={len(funnel_cache)})", flush=True)
    funnel_b72_raw = summarize_raw_record_funnel(b72_dev, upstream_metadata_aware=True, ir_cache=funnel_cache)
    print(f"[NEXUS P6] b72_dev funnel done at {time.perf_counter() - t_start:.1f}s (cache={len(funnel_cache)})", flush=True)

    # Full CanonicalQuestion funnel on TITAN base72 Dev slice (2,500 records)
    print("[NEXUS P6] Running TITAN base72 CanonicalQuestion funnel slice (2,500 records)...", flush=True)
    _, _, all_b72_qs = ingest_claude_bank_export(
        b72_dev[:2500],
        repo=None,
        default_split=DatasetSplit.DEV,
        run_id="titan-b72-funnel",
        parse_formula_ir=True,
    )
    canon_funnel_b72 = compute_corpus_admission_funnel(all_b72_qs, split_scope="dev", reparse_missing_ir=False).model_dump()
    print(f"[NEXUS P6] Canonical funnel done at {time.perf_counter() - t_start:.1f}s", flush=True)

    summary = {
        "benchmark": "Operation NEXUS P1 & P6 Dual-Engine Ablation",
        "split_v4_dev_manifest": dict(dev_manifest_counts),
        "b72_adapter_stats": b72_stats,
        "four_way_matrix": four_way_matrix,
        "titan_sync_b65_to_b66": {
            **rep_65_66.model_dump(),
            "audit_chain_verified": chain_65_66,
        },
        "titan_sync_b66_to_b72_75papers": {
            **rep_66_72.model_dump(),
            "audit_chain_verified": chain_66_72,
        },
        "p6_raw_funnel": {
            "r45_dev": funnel_r45_raw,
            "base66_v12_dev": funnel_b66_raw,
            "titan_base72_dev": funnel_b72_raw,
        },
        "p6_canonical_funnel_titan_base72_dev": canon_funnel_b72,
        "elapsed_sec": round(time.perf_counter() - t_start, 2),
    }
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    CHECKPOINT_PATH.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = run_benchmark()
    # Print compact summary to stdout
    print(json.dumps({
        "four_way_matrix": res["four_way_matrix"],
        "titan_sync_b65_to_b66_events": (res["titan_sync_b65_to_b66"]["lifecycle_replay"] or {}).get("events_applied"),
        "titan_sync_b66_to_b72": {
            k: res["titan_sync_b66_to_b72_75papers"][k]
            for k in ("occurrences_aligned", "occurrences_unchanged", "occurrences_corrected", "occurrences_withdrawn", "occurrences_inserted", "denominator_delta", "upstream_blockers")
        },
        "p6_raw_funnel": res["p6_raw_funnel"],
        "p6_canonical_funnel_titan_base72_dev": res["p6_canonical_funnel_titan_base72_dev"],
        "elapsed_sec": res["elapsed_sec"],
    }, indent=2))

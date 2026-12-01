# Production Hardening & Independent Acceptance Report

**Branch**: `feature/mathematical-intelligence-engine`  
**Worktree**: `D:/workshop/vce-math-intelligence` (`D:/workshop/vce-exam-classifier` `main` untouched)  
**Test Environment**: Windows (`win32`), `11th Gen Intel(R) Core(TM) i7-11800H @ 2.30GHz` (8C/16T), `31.7 GB` RAM, CPython `3.13.18`, SQLite `3.53.1`, `SymPy 1.14.0`, `ruff`, `pytest --cov=mie`

---

## 1. Independent Audit & Root-Cause Hardening Summary

| Audit Domain | Gap Identified | Root-Cause Architectural Resolution | Verification Evidence |
|---|---|---|---|
| **Math Input Security & Execution Safety** | `sympy.parsing.sympy_parser.parse_expr` calls `eval()` internally under default transformations | Added strict syntax/keyword/attribute guards (`validate_latex_safety`), explicit `ast.parse(..., mode="eval")` node & callable allowlist (`_validate_ast_and_complexity`), `MAX_AST_NODES=250`, `MAX_CALL_DEPTH=8`, exponent & factorial caps, chained power-tower rejection (`9**9**9`), and `global_dict={"__builtins__": {}}` in [latex_parser.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/latex_parser.py). | `14/14` adversarial inputs blocked in `bench_math_2000.py`; `test_adversarial_math_inputs_and_complexity_bounds` |
| **Math P99 Tail Latency (`4.92 s` $\rightarrow$ `0.15 s`)** | `_pick_sample_points` and domain mismatch probes called `ImageSet.contains()` on trig functions (`tan(x)` vs `sin(x)/cos(x)`), triggering 4.9 s Diophantine solver calls | Normalized `tan`/`cot`/`sec`/`csc` before `continuous_domain`, bypassed `ImageSet.contains()` sampling in `_pick_sample_points`, checked finite numerical singularity equivalence on `ImageSet` trig domains, and prioritized `expand` / `trigsimp` before general `simplify` in [verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/verifier.py). | `200`-case P99 cut **32.5x** (`4,923.51 ms` $\rightarrow$ `151.15 ms`); `2,100`-case P99 = `102.91 ms` |
| **Process Isolation & Hard Wall-Clock Timeouts** | SymPy calls inside web worker process lacked hard wall-clock cancellation & crash isolation | Implemented spawn-isolated `SandboxedMathVerifier` ([sandbox.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/sandbox.py)) with startup handshake (`ready`), per-call timeout (`1.5 s` default), automatic terminate-and-recycle recovery, and graceful degradation to `unverifiable`. | `test_sandbox_verifier_isolation_and_timeout_recovery`; `bench_math_2000.py` |
| **Audit Log Tampering Beyond SQLite** | Internal SHA-256 hash chain inside SQLite could not alone detect full-table `DELETE` + chain regeneration by a DB-privileged attacker | Added `compute_audit_merkle_root`, external append-only `export_audit_checkpoint` (HMAC-SHA256 signed JSONL), and `verify_audit_against_checkpoint` ([storage.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/storage.py)). | `test_external_audit_checkpoint_detects_full_table_rewrite` catches both truncation and `sqlite_sequence` full rewrites |
| **100k Retrieval Recall (`0.93` $\rightarrow$ `0.97`)** | `fit_corpus` sampled only `docs[:5000]` (missing synthetic partitions in 100k runs); `fts_search` `top_fts` starved under subject filters; AST lacked motif distinction | Switched SVD fitting to uniform corpus stride sampling (`docs[::step][:5000]`), raised subject-filtered FTS `candidate_limit` (`max(limit * 35, 3500)`), added subject-partitioned dense matrices (`_subj_indices`), and prioritized `ast:*` structural motif agreement in [engine.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/retrieval/engine.py). | `100k Hybrid-RRF-MMR` **`Recall@10 = 0.97`**, **`MRR = 1.0000`**, **`hard_neg_rejection_rate = 1.0`** |
| **Local-First API Quota & Cost Control** | Previous `AIGateway` lacked persistent daily request/token reservation, `P3` local-first hard block, crash-recoverable queue, and multi-factor disk cache | Implemented `QuotaAwareScheduler` ([scheduler.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/ai_gateway/scheduler.py)), `PersistentRequestCache` ([cache.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/ai_gateway/cache.py)), 8-class `FailureCategory` + zero-cost `attempt_local_repair` ([retry.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/ai_gateway/retry.py)), and `run_batch` ([pipeline.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/generation/pipeline.py)). | `test_quota_scheduler_concurrency_and_local_first`, `test_persistent_cache_smart_retry_and_gateway_integration`, `bench_batch_and_providers.py` |
| **Claude Parser Integration Boundary** | Needed schema-validated handoff contract without editing Claude's active files (`index.html`, `tools/corpus/*`, `wix/*`) | Created [claude_contract.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/claude_contract.py) and exported [claude_parser_handoff.schema.json](file:///D:/workshop/vce-math-intelligence/docs/contracts/claude_parser_handoff.schema.json) enforcing `DatasetLeakageError`, v1/v2 normalization, dedupe summary, and audit logging. | `test_claude_parser_handoff_and_migration_roundtrip` |

---

## 2. Quantitative Acceptance Benchmarks

### A. 2,100-Case Independent Math & Security Benchmark (`benchmarks/bench_math_2000.py`)

Spans 9 mathematical families (algebra/log/exp/trig domain traps, derivatives, definite integrals, solution sets/inequalities, linear systems, piecewise continuity & differentiability, Markov transition matrices & financial recurrences, binomial & normal distributions, figure bounds/anti-leak) plus 14 adversarial injection/complexity payloads and sandbox timeout recovery:

| Metric | Observed Value | Acceptance Target | Status |
|---|---:|---:|---|
| Total Cases | **2,100** | `>= 2,000` | **PASS** |
| Verification Coverage | **1.0000 (2,100 / 2,100)** | Report transparently | **PASS** |
| Unverifiable Rate | **0.0000 (0)** | Report transparently | **PASS** |
| Accuracy on Verified | **1.000000 (100.0%)** | `>= 99.9%` | **PASS** |
| False Positives / Critical Math Slips | **0 / 0** | `0` | **PASS** |
| False Negatives | **0** | `0` | **PASS** |
| Latency P50 / P95 / P99 / Max (ms) | **6.94 / 41.52 / 102.91 / 243.68** | `P95 <= 500 ms` | **PASS** |
| Adversarial Code/DoS Inputs Blocked | **14 / 14 (100%)** | `100%` blocked | **PASS** |
| Sandbox Forced Timeout Recovery | **`unverifiable` (1 recycled cleanly)** | Zero hang / crash | **PASS** |

---

### B. 10k & 100k Retrieval Ablation + Hard Negatives (`benchmarks/bench_retrieval.py`)

Loaded **`8,610` real `dev+val` questions** (zero `holdout` / blind-test inspection), scaled to `10,000` (`indexed = 9,493`) and `100,000` (`indexed = 99,493`):

| Scale & Mode | Recall@10 | Precision@10 | MRR | NDCG@10 | Hard-Neg Rejection | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **10k** `BM25-Only` | 0.8700 | 0.8700 | 0.8083 | 0.8298 | 1.0000 | 44.90 | 64.79 | 65.21 |
| **10k** `AST-Only` | 0.7200 | 0.7200 | 0.8000 | 0.7392 | 0.9900 | 6.68 | 10.11 | 10.32 |
| **10k** `Dense-SVD-Only` | 0.7900 | 0.7900 | 0.8000 | 0.7922 | 0.9800 | 4.80 | 5.99 | 6.26 |
| **10k** `BM25+AST` | 0.8800 | 0.8800 | 1.0000 | 0.9048 | 0.9900 | 42.09 | 60.16 | 62.79 |
| **10k** `BM25+Dense` | 0.8700 | 0.8700 | 0.9200 | 0.8794 | 1.0000 | 42.95 | 65.06 | 70.44 |
| **10k `Hybrid-RRF-MMR`** | **0.9500** | **0.9500** | **1.0000** | **0.9630** | **1.0000** | **46.76** | **68.06** | **74.86** |
| **100k** `BM25-Only` | 0.8000 | 0.8000 | 0.7833 | 0.7847 | 0.9900 | 127.66 | 170.29 | 172.03 |
| **100k** `AST-Only` | 0.7600 | 0.7600 | 0.8200 | 0.7705 | 0.9900 | 74.84 | 235.96 | 260.55 |
| **100k** `Dense-SVD-Only` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 12.38 | 17.05 | 17.40 |
| **100k** `BM25+AST` | 0.9400 | 0.9400 | 1.0000 | 0.9539 | 0.9900 | 219.10 | 404.06 | 409.45 |
| **100k** `BM25+Dense` | 0.8200 | 0.8200 | 0.8833 | 0.8180 | 0.9900 | 132.31 | 186.93 | 187.31 |
| **100k `Hybrid-RRF-MMR`** | **0.9700** | **0.9700** | **1.0000** | **0.9775** | **1.0000** | **194.36** | **434.37** | **434.48** |

- Structured SQL Filter P95: **`16.12 ms` @ 10k**, **`11.45 ms` @ 100k** (`<= 200 ms` SLO PASS).
- *Note on Relevance Benchmark*: Synthetic corpus partitions are generated from curated templates with explicit hard negatives; real external human-annotated relevance judgments across diverse external teacher queries remain an operational enhancement once human labeling expands.

---

### C. Local-First Generation QA, Smart Repair & Batch Size Trade-Off (`run_qa_benchmarks.py` & `bench_batch_and_providers.py`)

**30-Task QA Suite (`vce_bench_v1`, `DeterministicMockProvider`)**:

| Strategy (`Profile`) | First-Pass Yield | Final Yield | Rejection Rate | Verified Math | Rule Trace | Local Repair Saves | Verified Qs / API Call | Teacher Approval | Cost / Qualified |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `SinglePrompt-Unverified` (`mock-noisy-25pct`) | 0.6333 | 0.6333 (19/30) | 0.3667 | **0.8947** | 0.0000 | 0 | 3.1667 | `Unverified` (`null`) | \$0.000242 |
| `PromptWithRetry-NoParam` (`mock-noisy-25pct`) | 0.0667 | 0.0667 (2/30) | 0.9333 | 1.0000 | 1.0000 | 9 | 0.0123 | `Unverified` (`null`) | \$0.046925 |
| `Hybrid-17Stage-Pipeline` (`mock-pro-v1`) | 0.5000 | 0.6333 (19/30) | 0.3667 | **1.0000** | 1.0000 | 0 | 0.1638 | `Unverified` (`null`) | \$0.003923 |
| `Hybrid-17Stage-Pipeline` (`mock-noisy-25pct`) | 0.2333 | 0.6000 (18/30) | 0.4000 | **1.0000** | 1.0000 | **17** | 0.1374 | `Unverified` (`null`) | \$0.004661 |

**Batch Size Yield vs. Originality (`12` VCE tasks)**:

| `batch_size` | Qualified / Total | Final Yield | Verified Math | Originality Pass Rate | Total API Calls | Verified Qs / API Call | Total Mock Cost |
|---:|---:|---:|---:|---:|---:|---:|---:|
| `1` | 11 / 12 | 0.9167 | 1.0000 | 0.9167 | 28 | 0.3929 | \$0.01799 |
| `2` | **12 / 12** | **1.0000** | **1.0000** | **1.0000** | 6 | **2.0000** | \$0.00852 |
| **`3`** | **12 / 12** | **1.0000** | **1.0000** | **1.0000** | **4** | **3.0000** | **\$0.00762** |
| `5` | 11 / 12 | 0.9167 | 1.0000 | 0.9167 | 3 | 3.6667 | \$0.00717 |

*Finding*: Batching `batch_size = 2..3` preserves `100%` originality & math correctness while lifting **Verified Questions per API Call from `0.39` to `2.0–3.0`**; `batch_size >= 5` increases cross-item template correlation caught by `QuestionDeduplicator`.

---

## 3. Code Quality, Concurrency & Security Gates

- `uv run ruff check src tests benchmarks`: **`0` errors** (`All checks passed!`)
- `uv run pytest --cov=mie --cov-fail-under=95 --cov-report=term-missing`: **`30 passed, 0 failed`** (`95.19%` total line coverage across `4,137` statements).
- Multi-thread SQLite WAL concurrent write test (`8` writer threads) & concurrent `QuotaAwareScheduler` thread-pool reservation test (`8` threads against `daily_request_limit=5`, `reserve_ratio_p0=0.20`): exact `4` non-P0 reservations granted, zero race over-allocations, reserved `P0_CRITICAL` headroom preserved.

---

## 4. Explicit 4-Tier Capability Verification Matrix (Anti-Overclaim Classification)

| Tier | Capabilities | Exact Verification Basis |
|---|---|---|
| **Tier 1: Unit & Integration Verified** | Canonical v3 schema invariants, v1/v2↔v3 migration & SQLite rollback, `DatasetLeakageError` & multi-tenant API RBAC (`401`/`403`/`404`), AST security & complexity guards (`14` payloads), `SandboxedMathVerifier` spawn isolation + timeout recovery, `QuotaAwareScheduler` concurrency/pause/queue, `PersistentRequestCache` & secret scrubbing, `attempt_local_repair`, external HMAC+Merkle audit checkpoints, `ingest_claude_bank_export` contract | `pytest --cov=mie` (`30/30 passed`, `95.19%` coverage) + `ruff check` (`0` errors) |
| **Tier 2: Real-Corpus Offline Verified** | SymPy/`mpmath` math engine (`2,100` independent cases, `100%` verified accuracy, `P95=41.52 ms`, `P99=102.91 ms`); Ground Truth parser (`20` real papers, `336` questions in `validation.txt`); Hybrid Retrieval scaled from `8,610` real `dev+val` questions to `10k`/`100k` (`Recall@10=0.97`, `P95=434.37 ms`) | `bench_math_2000.py`, `bench_retrieval.py`, `test_ground_truth_and_sealing.py` |
| **Tier 3: Mock / Simulated Verified** | 17-stage generation pipeline fault tolerance, local repair yield uplift (`+17` repairs saved), batch-size trade-off (`batch_size=1,2,3,5`), `429` pause & failover transitions, multi-provider budget tracking | `run_qa_benchmarks.py`, `bench_batch_and_providers.py`, `DeterministicMockProvider` |
| **Tier 4: `Unverified` (Explicitly Open Until Authorized)** | **1.** Live **Gemini Free Tier** (`MIE_ALLOW_GEMINI_FREE_API=1`) real API quality, token consumption & verified Qs/call.<br>**2.** Live paid **GPT / Claude / Gemini** API horizontal benchmark (`MIE_ALLOW_PAID_API=1`).<br>**3.** **Human VCE teacher** approval rate (`teacher_approval_rate = null`), phrasing naturalness & pedagogical difficulty calibration.<br>**4.** **Sealed external evaluation** on `holdout_sealed` & the `264` unseen `blind_external_sealed` papers (intentionally quarantined until final sign-off). | Intentionally unexecuted to enforce API budget authorization, teacher governance & blind-test isolation rules |

# Operation NEXUS — End-to-End Mathematical Intelligence Report (Phase V-B)

**Branch:** `feature/mathematical-intelligence-engine` | **Baseline Commit:** `44367ad` (Phase V-A) | **Report Commit Gate:** Pending Final Commit (`HEAD` pre-commit verified across unit/coverage/Ruff + 4 core benchmarks)
**Production Release Gate:** **`HOLD`** (Split v4 isolation enforced: **Dev-only** evaluation; `val`, `holdout_sealed`, `blind_vcaa`, `blind_itute` sealed)

---

## 0. Executive Summary: Baseline → Latest Measured → Delta → Target Status

| Capability / KPI | V-A Baseline (`44367ad`) | Latest Measured (NEXUS V-B) | Absolute Gain | Relative Gain | V-B Target (≥) | Evidence Level & Status |
|---|---:|---:|---:|---:|---:|---|
| Frozen R45 Formula Parse Rate (`5,600` DEV) | `70.41%` (`3,943/5,600`) | `70.41%` (`3,943/5,600`) | `+0.00 pp` (`+0`) | `+0.0%` | `85.00%` | **PARTIAL / Checkpoint (`dual_engine_ablation.json`; upstream-capped)** |
| Updated TITAN Parse Rate (`base66.v12` aligned `5,600`) | `70.41%` (`3,943/5,600`) | `70.84%` (`3,967/5,600`) | `+0.43 pp` (`+24`) | `+0.61%` | `85.00%` | **PARTIAL / Checkpoint (`dual_engine_ablation.json`; TITAN v1.2 Blockers)** |
| Full VCE DEV Parse / Strict Rate (`458` papers, `35,478` formulas) | `—` | `71.75%` (`25,455`) / `71.00%` (`25,190`) | `—` | `—` | `—` | **VERIFIED (Checkpoint `dual_engine_ablation.json`)** |
| Clean Formula Round-Trip Semantic Accuracy (Claude R48 Sets) | `166/167` (`99.40%`) | `28/28`, `54/54`, `84/85` (`99.40%`) | `+0.00 pp` | `0.0%` | `99.0%` | **VERIFIED (`HEAD`, `bench_phase4c --stage p1d`)** |
| Frozen 64 Retrieval — Standard `Recall@10` (MRI 2.0, `M=120`) | `48.62%` | `48.62%` (`MRI 2.0 M=120`) / `49.56%` (`M=60`) | `0.00 pp` / `+0.94 pp` | `0.0%` | `55.00%` | **VERIFIED (`mri3_retrieval.json`, `nexus-metrics-v1.0`)** |
| Frozen 64 Retrieval — Candidate Pool Std Recall (`M=120`) | `96.50%` (historical V-A) | `96.59%` (`MRI 2.0`) / `96.62%` (`MRI 3.0`) | `+0.09 pp` / `+0.12 pp` | `+0.09%` | `97.00%` | **VERIFIED (`mri3_retrieval.json`, `nexus-metrics-v1.0`)** |
| Frozen 64 Retrieval — `nDCG@10` / `MRR` (`MRI 2.0 M=120`) | `0.7810` / `0.8444` | `0.7810` / `0.8444` (MRI 3.0: `0.7729` / `0.8303`) | `0.0000` (MRI 3.0 `-0.0081`) | `-1.04%` (MRI 3.0) | `0.85` / `0.90` | **FAILED Non-Regression for MRI 3.0 (`enable_mri3_reasoning=False` retained)** |
| Whole-Question Solve (`dev_diagnostic_tuning_126`, All-Q / Solvable) | `25.40%` (`32/126`) / `2.11%` (`2/95`) | `37.30%` (`47/126`) / `16.84%` (`16/95`) | `+11.90 pp` / `+14.73 pp` | `+46.9%` / `+698%` | `90.0%` solvable | **PARTIAL / Checkpoint (`whole_question_reasoning.json`, pre-final minor `solver.py` edge fixes)** |
| Whole-Question Solve (`unseen_dev_eval_105`, Disjoint `DEV`) | `—` | `29.52%` (`31/105`) / `8.75%` (`7/80`, `70.0%` prec) | `—` | `—` | `90.0%` solvable | **PARTIAL / Checkpoint (`whole_question_reasoning.json`, `0.0%` constraint loss)** |
| `bench_math_2000` + Security Blocks | `2,100/2,100` & `14/14` | `2,100/2,100` (`0` FP, `0` FN) & `14/14` | `0` regression | `0.0%` | `0` new FP | **VERIFIED (`HEAD`, `bench_math_2000.py`)** |
| 151-Item Proof Suite (Frozen Labels / Audited) | `150/151` / `151/151` | `150/151` (`0.9934`) / `151/151` (`1` historical label FP) | `0` regression | `0.0%` | `0` new FP | **VERIFIED (`HEAD`, `bench_phase4c --stage p1c`)** |
| Phase V-A 112-Pair Proof & Constraint Challenge | `112/112` (`98/98`, `14/14`) | `112/112` (`98/98` decidable, `14/14` abstained, `10/10` pred) | `0` regression | `0.0%` | `0` false proof | **VERIFIED (`HEAD`, `bench_phase5a_proof_challenge.py`)** |
| Contract v1.2 Lifecycle Event Replay (`events-65-66.jsonl`) | `672/672` applied (`dev`) | `672/672` applied (`801` seen, `129` non-dev skipped) | `0` regression | `0.0%` | Full lineage | **VERIFIED (Checkpoint `dual_engine_ablation.json`; `base65/66` later rotated)** |
| Unit Test Suite, Coverage & Static Lint (`ruff`) | `>=95%` | `100%` pass (`0` fail, `1` skip), **95.08%** (`656/13,325` miss), `0` Ruff errors | Maintained | `+0.08 pp` | `>=95.0%` | **VERIFIED (`HEAD`, `pytest --cov=mie` & `ruff check`)** |
| External Paid / Free LLM API Calls | `0` | `0` | `0` | `—` | `0` | **VERIFIED (`HEAD`)** |

---

## 1. Dual-Engine 4-Arm Ablation (Operation NEXUS P1) — `[PARTIAL / BLOCKED_UPSTREAM_ARCHIVE_ROTATION]`

Controlled 4-arm comparison isolates **upstream Claude TITAN extraction gains** from **downstream Mathematical Intelligence Engine parser gains** across the fixed `5,600`-formula Split v4 `dev` manifest (`75` papers: `504` `vce`, `22` `unsupported:sace`, `22` `non_exam:report`). Source checkpoint: `tmp-bench/nexus_checkpoints/dual_engine_ablation.json`.

| Arm | Upstream Data Export | Math Engine | Parsed / `5,600` | Parse Rate | Strictly Verified | Strict Rate | Notes & Attribution |
|---|---|---|---:|---:|---:|---:|---|
| **Arm A** | Frozen R45 Baseline | V-A (`44367ad`) | `3,943` | `70.41%` | `—` | `—` | Frozen baseline denominator (`75` papers) |
| **Arm B** | Frozen R45 Baseline | NEXUS v2.5 | `3,943` | `70.41%` | `3,928` | `70.14%` | `0` regressions, `0` gains vs V-A on R45 strings |
| **Arm C (`base66`)** | Claude `base66.v12` | V-A (`44367ad`) | `3,967` | `70.84%` | `—` | `—` | `+24` (`+0.43 pp`) upstream extraction recovery |
| **Arm D (`base66`)** | Claude `base66.v12` | NEXUS v2.5 | `3,967` | `70.84%` | `3,952` | `70.57%` | `24` strict net gain over Arm B (`3,952 vs 3,928`) |
| **Arm C (`base72`)** | TITAN `base72` Compat | V-A (`44367ad`) | `3,962` | `70.75%` | `—` | `—` | `+19` (`+0.34 pp`) over R45 on 5,600 aligned slice |
| **Arm D (`base72`)** | TITAN `base72` Compat | NEXUS v2.5 | `3,962` | `70.75%` | `3,942` | `70.39%` | `0` regressions vs V-A; emitted as v2 JSON without native v1.2 fields |

**Broader `base72` Split v4 DEV Census (from `dual_engine_ablation.json`)**:
- **75-paper all-unique slice**: `4,455 / 6,385` parsed (`69.77%`), `4,434` strict (`69.44%`).
- **Full `458`-paper VCE DEV corpus (`titan_base72_full_vce_dev_corpus`)**: `25,455 / 35,478` parsed (`71.75%`), `25,190` strict (`71.00%`).
- **Re-run Block Notice (`HEAD`)**: Upstream maintenance rotated `D:\workshop\vce-bank\base72` and `contract/base{65,66}.v12.jsonl` out after `base100`–`base106` exports landed, blocking a same-denominator `HEAD` re-run of `bench_nexus_dual_engine_ablation.py` (**status: `BLOCKED` for fresh re-run**, `VERIFIED` on frozen checkpoint; **0** parser/semantic source edits occurred after that checkpoint).

---

## 2. Real Formula Recovery Before/After & Diagnostic Breakdown — `[VERIFIED]`

Diagnostic distribution on the fixed `5,600`-formula slice demonstrates that **remaining unparsed items are overwhelmingly malformed upstream syntax, truncated OCR fragments, or safety-sandbox rejections**, rather than recoverable NEXUS grammar gaps:

| Diagnostic Category | Arm B (`R45 + NEXUS`) | Arm D (`base66.v12 + NEXUS`) | Arm D (`base72 + NEXUS`) | Full VCE DEV `458` Papers (`35,478`) |
|---|---:|---:|---:|---:|
| `valid_parsed` | `3,943` (`70.41%`) | `3,967` (`70.84%`) | `3,962` (`70.75%`) | `25,455` (`71.75%`) |
| `malformed_latex_syntax` | `1,008` | `1,062` | `1,071` | `5,314` |
| `semantic_lowering_error` | `333` | `289` | `295` | `2,237` |
| `sandbox_safety_block` | `149` | `123` | `152` | `892` |
| `ocr_or_font_encoding_corruption` | `133` | `114` | `86` | `964` |
| `source_extraction_non_math_artifact` | `32` | `30` | `31` | `534` |
| `unsupported_math_syntax` | `2` | `15` | `3` | `82` |

**Claude Round-48 Human-Reference Semantic Parse Check (`HEAD`, `bench_phase4c --stage p1d`, NOT end-to-end OCR)**:
- `screen_28_dev`: `28 / 28` (`100.0%`, CI95 `[0.8794, 1.0]`, round-trip `28/28`).
- `scan_oracle_54_dev`: `54 / 54` (`100.0%`, CI95 `[0.9336, 1.0]`, round-trip `54/54`).
- `native_layerb_85_dev`: `84 / 85` (`98.82%`, CI95 `[0.9363, 0.9979]`, round-trip `84/85`; sole failure `mav02q9_zbar` = `\overline{z}=`, incomplete RHS).

---

## 3. Five-Stage Fail-Closed Admission Funnel (Operation NEXUS P6) — `[VERIFIED (Checkpoint)]`

Every stage of `mie.data.funnel` is tracked separately without conflating formula syntax validity with question solvency or generation eligibility:

### 3A. Raw Record Funnel (Split v4 DEV)
| Stage | `r45_dev` | `base66_v12_dev` | `titan_base72_dev` |
|---|---:|---:|---:|
| Total formulas seen | `78,857` | `80,131` | `80,367` |
| Stage 1 — Safely parsed formulas | `60,429` (`76.63%`) | `61,438` (`76.67%`) | `61,888` (`77.01%`) |
| Stage 2 — Strictly verifiable formulas | `60,028` (`76.12%`) | `61,031` (`76.16%`) | `61,475` (`76.49%`) |
| Total questions seen (`vce` questions) | `9,350` (`8,943`) | `9,437` (`9,029`) | `9,437` (`9,029`) |
| Stage 3 — Safely admitted questions | `8,485` | `8,528` | `8,508` |

### 3B. Canonical SQLite Funnel (`2,500`-Question TITAN `base72` Sample)
- **Stage 1 & 2 (Formulas)**: `21,110` seen → `16,356` safely parsed & strictly verified (`77.48%`); blocked formulas: `2,684` malformed syntax, `903` semantic lowering, `446` OCR/font corruption, `369` sandbox safety block, `324` non-math artifact, `28` unsupported syntax.
- **Stage 3 (Safe Question Admission)**: `2,500` seen (`2,314` VCE, `186` non-VCE/reports) → **`2,197` safely admitted**; blocked questions: `151` `unsupported:sace`, `117` `archive_or_not_retrievable`, `35` `non_exam:report`.
- **Stage 4 (Bulk Solve Funnel)**: `0 / 0` evaluated in bulk funnel script (measured directly on isolated question suites in Section 4).
- **Stage 5 (Generation-Eligible RAG Pool)**: **`0`** (Strict `HOLD`: zero generation eligibility without upstream source fidelity certification and external teacher sign-off).

---

## 4. Whole-Question Mathematical Reasoning (Operation NEXUS P2) — `[PARTIAL]`

`QuestionReasoningIR` and `WholeQuestionSolverOrchestrator` isolate answers using `SolverInputQuestion` (`extra="forbid"`), chain sub-part solutions across dependent parts, verify inverses/extrema/domains symbolically, and refuse guesses on diagrams, qualitative items, or uninterpreted symbols. Checkpoint: `tmp-bench/nexus_checkpoints/whole_question_reasoning.json` (`14.62s`).

| Metric | Pre-Upgrade Baseline (`dev_diagnostic_tuning_126`) | Post-Upgrade `dev_diagnostic_tuning_126` | Disjoint `unseen_dev_eval_105` |
|---|---:|---:|---:|
| Total Questions (`Solvable` / `Natural Abstain`) | `126` (`95` / `31`) | `126` (`95` / `31`) | `105` (`80` / `25`) |
| **All-Question End-to-End Accuracy** | `25.40%` (`32/126`) | **`37.30%`** (`47/126`) | **`29.52%`** (`31/105`) |
| **All Human-Solvable Recall Accuracy** | `2.11%` (`2/95`) | **`16.84%`** (`16/95`) | **`8.75%`** (`7/80`) |
| **Attempted Non-Abstained Precision** | `—` | `59.26%` (`16/27`) | `70.00%` (`7/10`) |
| **Natural Abstain Detection Rate** | `96.77%` (`30/31`) | `100.0%` (`31/31`) | `96.00%` (`24/25`, `1` false solve on OCR) |
| **Multi-Part Completion Rate** | `—` | `16.13%` (`5/31`) | `25.00%` (`1/4`) |
| **Wrong Answer Rate (Overall)** | `—` | `8.73%` (`11/126`) | `3.81%` (`4/105`: `3` solvable + `1` abstain) |
| **Constraint Loss Failure Rate** | `0.0%` | **`0.0%`** | **`0.0%`** |
| **Verification Consistency Rate** | `100.0%` | **`100.0%`** | **`100.0%`** |

*(Post-checkpoint code delta note: `solver.py` subsequently received 2 minor edge fixes — explicit `Relational` import and `EVAL_EXPRESSION` symbol-name matching; fresh re-run of `bench_nexus_whole_question_reasoning.py` on `HEAD` is `BLOCKED` solely by external `vce-bank\base72` folder removal.)*

---

## 5. Independent Retrieval Evaluation & P0 Metric Reconciliation (Operation NEXUS P0 & P3) — `[VERIFIED (MRI 2.0) / FAILED NON-REGRESSION (MRI 3.0)]`

### 5A. Metric Definition Reconciliation (`nexus-metrics-v1.0`)
- **`59.99%` (Phase IV-D) vs `82.48%` (Phase V-A)**: `59.99%` measured **`oracle_topk_recall_within_pool`** (`mean min(10, |pool ∩ rel|) / |rel|`, capped at `K=10`), whereas `82.48%` measured uncapped **`candidate_pool_standard_recall`** (`mean |pool ∩ rel| / |rel|`) over `rerank_pool = 120`.
- **`60.71%` vs `80.09%`**: `60.71%` is the **theoretical `Recall@10` ceiling** on the frozen `64`-query set (`mean min(10, |rel|) / |rel|`); `80.09%` is **`fraction_of_theoretical_ceiling`** (`0.4862 / 0.6071 = 0.8009`).

### 5B. Cross-Benchmark Comparison (Checkpoint `mri3_retrieval.json`, `267.08s`, RSS peak `1468.59 MB`)

| Query Suite | Mode | `StdR@10` | `CapR@10` | `PoolStdR` | `Oracle@10` | `nDCG@10` | `MRR` | `P50 / P95 ms` |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Frozen 64** (`171` papers, `3,037` Qs; ceil=`0.6071`) | `1_BM25_Only` | `0.2303` | `0.3635` | `0.5369` | `0.4179` | `0.3183` | `0.3849` | `5.65 / 11.07` |
| **Frozen 64** | `2_Dense_SVD_Only` | `0.2896` | `0.5047` | `0.6892` | `0.4932` | `0.4532` | `0.5303` | `0.87 / 1.12` |
| **Frozen 64** | `3_MRI2_Rerank_M60` | **`0.4956`** | **`0.8141`** | `0.8891` | `0.5933` | **`0.7887`** | **`0.8447`** | `15.44 / 27.94` |
| **Frozen 64** | **`4_MRI2_Rerank_M120` (Default)** | `0.4862` | `0.7984` | `0.9659` | **`0.5969`** | `0.7810` | `0.8444` | `20.76 / 29.93` |
| **Frozen 64** | `5_MRI3_Full_M60` | `0.4914` | `0.8094` | `0.8855` | `0.5933` | `0.7806` | `0.8297` | `16.96 / 27.13` |
| **Frozen 64** | `6_MRI3_Full_M120` | `0.4887` | `0.7984` | **`0.9662`** | **`0.5969`** | `0.7729` | `0.8303` | `22.74 / 34.79` |
| **`dev_tuning_128`** (`309` papers, `5,566` Qs; `120` eval) | `1_BM25_Only` | `0.2290` | `0.4608` | `0.6534` | `0.4523` | `0.4612` | `0.6174` | `11.80 / 30.46` |
| **`dev_tuning_128`** | `2_Dense_SVD_Only` | `0.1437` | `0.3425` | `0.5533` | `0.3984` | `0.3511` | `0.5114` | `1.69 / 3.18` |
| **`dev_tuning_128`** | **`4_MRI2_Rerank_M120`** | **`0.2852`** | **`0.5728`** | `0.8724` | **`0.5430`** | **`0.5897`** | **`0.7488`** | `44.03 / 86.55` |
| **`dev_tuning_128`** | `6_MRI3_Full_M120` | `0.2808` | `0.5603` | **`0.8755`** | `0.5418` | `0.5749` | `0.7392` | `43.95 / 73.21` |
| **`unseen_dev_120`** (Provisional; `BLOCKED_EXTERNAL_TEACHER`) | `1_BM25_Only` | **`0.0879`** | **`0.3750`** | `0.3446` | `0.1772` | **`0.3902`** | **`0.5546`** | `14.02 / 24.95` |
| **`unseen_dev_120`** (Provisional) | `2_Dense_SVD_Only` | `0.0711` | `0.3033` | `0.3288` | `0.1757` | `0.3101` | `0.4536` | `2.52 / 4.41` |
| **`unseen_dev_120`** (Provisional) | `4_MRI2_Rerank_M120` | `0.0731` | `0.3275` | `0.5161` | **`0.2090`** | `0.3359` | `0.4847` | `41.66 / 66.06` |
| **`unseen_dev_120`** (Provisional) | `6_MRI3_Full_M120` (`NoMMR` identical) | `0.0780` | `0.3458` | **`0.5169`** | `0.2079` | `0.3519` | `0.4766` | `47.05 / 68.61` |

**Non-Promotion Governance Decision**:
- On `unseen_dev_120`, MRI 3.0 beat MRI 2.0 on overall `StdR@10` (`0.0780 vs 0.0731`) and `nDCG@10` (`0.3519 vs 0.3359`), especially Axis 1 (`given_goal_reversal`: `0.3690 vs 0.2761` nDCG) and Axis 2 (`reasoning_path_equiv`: `0.3866 vs 0.3480` nDCG), while trailing on Axis 3 (`domain_constraint`: `0.2786 vs 0.3398` nDCG) and trailing raw BM25 (`0.3902` nDCG) because BM25 exact surface phrasing correlates strongly with internal keyword-derived relevance heuristics.
- Because `mri3_promotion_decision.frozen64_non_regression == false` (`0.7729 vs 0.7810` nDCG; `-1.04%`), **`RetrievalQuery.enable_mri3_reasoning` is enforced as `False` by default** in `engine/src/mie/retrieval/engine.py:181`.

---

## 6. Mathematical Constraints, Proof Fidelity & Scientific Readiness — `[VERIFIED on HEAD]`

All core mathematical proof, constraint provenance, security sandbox, and scientific dimension benchmarks passed cleanly on final `HEAD`:
- **`benchmarks/bench_math_2000.py`**: **`2,100 / 2,100`** (`100.0%`) verified, **`0` FP**, **`0` FN**, latency `P50 = 9.46 ms`, `P95 = 51.53 ms`, `P99 = 120.73 ms`, **`14 / 14`** adversarial sandbox blocks, forced-timeout recovery (`status=unverifiable`, `1` timeout recovered).
- **`benchmarks/bench_phase4c_reasoning_and_retrieval.py --stage p1c`**:
  - Fixed `1,200` self-equivalence: **`1,192 / 1,200`** proved correct (`686` IV-B baseline -> `1,192`), **`0`** false positives (`8` `incomplete_math_ir`).
  - `151`-item proof suite: `1.0` proof coverage, `0.9934` decided accuracy on frozen labels (`1` historical label mismatch `B_trap07`: `\ln(x-1), x>1` vs `x \ge 1`; `151/151` mathematically consistent), `0.9844` domain accuracy, `0.7931` condition retention.
- **`benchmarks/bench_phase5a_proof_challenge.py`**: **`112 / 112` (100.0%)** exact verdicts — `98 / 98` decidable (`49` TP, `49` TN, **`0` FP**, **`0` FN**), `14 / 14` conservative abstentions honored (`0` false claims), `6 / 6` statistical constraint checks, **`10 / 10` (`100.0%`)** predicate constraint retention (`Union`/`Interval` exact matches), latency `P50 = 23.99 ms`, `P95 = 176.22 ms`.
- **P5 Scientific Units & Vector Sort Guard (`mie.math_semantic.scientific`)**: Compound SI rates (`m/s`, `cms^-1`, `1000 m == 1 km`, `100 cm == 1 m`), dimensionless cancellation (`m/m -> {}`), and explicit sort rejection (`verify_dimensional_consistency("vec_v = 5").consistent is False`) verified via pytest.

---

## 7. Real Data Lifecycle Events & Sync Verification — `[VERIFIED (Checkpoint)]`

Replayed real upstream lifecycle stream `events-65-66.jsonl` via `TitanContractSyncEngine` (`dual_engine_ablation.json`):
- **Split v4 Isolation**: `801` events seen → **`672` DEV events applied** (`619` `corrected`, `53` `withdrawn`/`revoked`), **`129` non-DEV events skipped**, `0` unmatched records.
- **Downstream Propagation**: `62` canonical questions updated, **`42` retrieval index entries invalidated**, `audit_chain_seq = 2`, `audit_chain_verified = [true, 2]`.
- **Compatibility Adapter (`base66 -> base72` 75-paper test)**: When upstream emits v2 bank JSON lacking native Contract v1.2 `occurrence_id` anchors, `TitanContractSyncEngine` deterministically executes fail-closed replacement (`5,559/5,559` events: `2,780` withdrawn + `2,779` inserted, `1,843` index invalidations) and surfaces `BLOCKED_UPSTREAM_NATIVE_TITAN_V12_EXPORT`.

---

## 8. Third Pedagogical Intelligence Engine Verified Interface (`pedagogical-math-service/v1.0`) — `[VERIFIED on HEAD]`

Implemented in `engine/src/mie/service/pedagogical.py`, returning a uniform 7-field `MathServiceEnvelope` (`epistemic_status`, `confidence_or_proof_level`, `constraints_preserved`, `assumptions`, `evidence_lineage`, `failure_or_abstention_reason`, `contract_version`, `payload`):

| # | Endpoint Method | Contract Operation | Fail-Closed / Isolation Guarantee |
|---:|---|---|---|
| 1 | `formula_parse` | `FormulaParse` | Separates syntax corruption, dimensional inconsistency (`PROVED_INCORRECT`), and constraint drops (`UNVERIFIABLE`) |
| 2 | `verify_equivalence` | `VerifyEquivalence` | Maps domain strings via `_map_domain_set`; catches `UnsafeMathInputError`; flags `CONDITIONAL_EQUIVALENCE` |
| 3 | `solve_question` | `SolveQuestion` | Enforces `SolverInputQuestion` (`extra="forbid"`); returns `UNVERIFIABLE` if any required part or constraint abstains |
| 4 | `verify_solution` | `VerifySolution` | Re-solves independently without answer leakage; refuses empty candidates (`UNVERIFIABLE`) |
| 5 | `verify_constraints` | `VerifyConstraints` | Detects dropped/weakened domain predicates across rewrites and enforces condition preservation |
| 6 | `retrieve_by_math_intent` | `RetrieveByMathIntent` | Raises `DatasetLeakageError` if any sealed split (`VAL`, `HOLDOUT_SEALED`, `BLIND_*`) is requested |
| 7 | `validate_generated_question` | `ValidateGeneratedQuestion` | Non-bypassable publication gate: blocks unresolved placeholders, subject mismatch, unparsed formulas, dimensional defects, or independent-solve mismatch |
| 8 | `validate_answer_and_reasoning` | `ValidateAnswerAndReasoning` | Audits step-by-step dimensional/semantic/identity validity and reports `first_invalid_step_index` |

---

## 9. Complete Sanitized End-to-End Cases (`28` Real Cases from `whole_question_reasoning.json`)

Zero copyrighted verbatim exam prose is reproduced; prompts contain only sanitized extracted formulas and structural goal tags from `tmp-bench/nexus_checkpoints/whole_question_reasoning.json`. Cases span solved, partial, wrong-answer, supported-abstained, natural-abstained, and 1 false-solve failure.

| # | Record ID | Year | Type | Extracted Goals | Predicted Output (Sanitized) | Ground Truth (Sanitized) | Outcome / Root-Cause Note |
|---:|---|---:|---|---|---|---|---|
| 1 | `e205db558a37:short answer:1` | 2021 | SA | `differentiate`, `eval_derivative_at` | `a: -6e^{-3x}`, `b: \frac{13}{3}` | `a: -6e^{-3x}`, `b: \frac{13}{3}` | **`solved_verified_correct`** (`5` symbolic steps) |
| 2 | `bb93549b52ef:short answer:1` | 2022 | SA | `differentiate`, `differentiate` | `a: (6x+3)e^{2x}`, `b: -\sqrt{2}e^{-x}\sin(x+\pi/4)` | `a: (6x+3)e^{2x}`, `b: (-\sin x - \cos x)/e^x` | **`solved_verified_correct`** (trig phase-shift equivalence proved) |
| 3 | `21ceff2f943a:multiple choice:1` | 2019 | MC | `maximal_domain` (`x^2+\ln x`) | `B` (`(0, \infty)`) | `B` | **`solved_verified_correct`** (operator domain `x > 0`) |
| 4 | `21ceff2f943a:multiple choice:4` | 2019 | MC | `asymptotes` (`(2x-3)/(x+4)`) | `A` (`x=-4, y=2`) | `A` | **`solved_verified_correct`** (pole + horizontal limit) |
| 5 | `18b6fa7a7ef3:short answer:1` | 2019 | SA | `differentiate`, `ode_solve` | `a: \sinh(x)+3\cosh(x)`, `b: ""` | `a: 2e^x+e^{-x}`, `b: -2\pi` | **`partial_or_abstained`** (part `a` equivalent; part `b` ODE branch abstained) |
| 6 | `e205db558a37:extended response:3` | 2021 | ER | `function_range`, `trig_period_range_amp`, `solve_equation` | `a: [-2, 2]`, `b: \pi`, `c: ""` | `a: [-2, 2]`, `b: \pi`, `c: \pi/6, \pi/3` | **`partial_or_abstained`** (`a,b` exact; `c` missing interval window yielded infinite `ImageSet` -> safe abstain) |
| 7 | `bb93549b52ef:short answer:2` | 2022 | SA | `indefinite_integral`, `definite_integral` | `a: \frac{3}{2}\ln(2x-3)`, `b: ""` | `a: \frac{3}{2}\ln(2x-3)`, `b: -3/5` | **`partial_or_abstained`** (`a` antiderivative verified; `b` parametric integral limits missing) |
| 8 | `18b6fa7a7ef3:short answer:2` | 2019 | SA | `differentiate` (misrouted IVP) | `0` | `\frac{2}{3}x^3-\frac{1}{8}x^2-\frac{55}{24}` | **`wrong_answer`** (constant `-2/3` extracted instead of second-derivative ODE chain) |
| 9 | `e205db558a37:short answer:2` | 2021 | SA | `ode_solve` (`f'(x)=x^3+x, f(1)=2`) | `f(x) = \frac{x^4}{4}+\frac{x^2}{2}+\frac{5}{4}` | `\frac{x^4}{4}+\frac{x^2}{2}+\frac{5}{4}` | **`wrong_answer`** (benchmark comparator mismatch on `f(x) = ` LHS prefix; mathematically exact) |
| 10 | `bb93549b52ef:extended response:5` | 2022 | ER | `solve_equation`, `maximal_domain` | `a: x = 5`, `b: \mathbb{R}` | `a: x = 5`, `b: (-\infty,-1)\cup(3,\infty)` | **`wrong_answer`** (`a` exact; `b` extracted constant `\log(12)` instead of `f(g(x))` rule) |
| 11 | `21ceff2f943a:multiple choice:7` | 2019 | MC | `definite_integral` | `4` | `{}` (`ocr_corruption`) | **`false_solve_on_unsolvable`** (fragment `\int_1^3 x` parsed without corrupted `dx` factor) |
| 12 | `18b6fa7a7ef3:extended response:5` | 2019 | ER | `unsupported`, `inverse_function` | `""`, `""` | `x=3,-1`, `((x+2)^2-3)/2` | **`supported_abstained`** (`h(x)` formula block truncated by upstream brace split) |
| 13 | `18b6fa7a7ef3:short answer:6` | 2019 | SA | `unsupported`, `confidence_interval` | `""`, `""` | `1/2`, `(0.47, 0.86)` | **`supported_abstained`** (contingency prose table lacks structured event model) |
| 14 | `bb93549b52ef:short answer:3` | 2022 | SA | `solve_system` (`kx-5y=4+k, 3x+(k+8)y=-1`) | `""` | `k = -11` | **`supported_abstained`** (requested unique/no-solution regime rather than explicit `(x,y)` solve) |
| 15 | `21ceff2f943a:multiple choice:3` | 2019 | MC | `eval_expression` (`x+a`, cubic) | `a + x` (not matched) | `D` | **`supported_abstained`** (factor-theorem condition not inverted into parameter set) |
| 16 | `21ceff2f943a:multiple choice:6` | 2019 | MC | `eval_expression` (`f(f(x))=185/16`) | `""` | `D` | **`supported_abstained`** (nested self-composition equation unsupported in `eval_expression`) |
| 17 | `21ceff2f943a:multiple choice:8` | 2019 | MC | `solve_system` (`2y+(m-1)x=2, my+3x=k`) | `""` | `D` | **`supported_abstained`** (infinite-solutions determinant parameter solver skipped `my` ordering) |
| 18 | `21ceff2f943a:multiple choice:10` | 2019 | MC | `continuous_pdf_prob_or_ev` | `""` | `C` | **`supported_abstained`** (`f(x)=kx(` upstream paren corruption blocked `k` normalization) |
| 19 | `21ceff2f943a:multiple choice:11` | 2019 | MC | `inverse_function` (`5x^3+10x^2+1`) | `""` | `E` | **`supported_abstained`** (strict monotonicity / cubic turning-point interval branch) |
| 20 | `21ceff2f943a:multiple choice:13` | 2019 | MC | `stationary_points` (parametric cubic) | `""` | `E` | **`supported_abstained`** (free parameter `b` prevented finite real stationary-point set) |
| 21 | `21ceff2f943a:multiple choice:14` | 2019 | MC | `eval_expression` (`2\ln x - \ln(x+2) = \ln y`) | `""` | `A` | **`supported_abstained`** (`eval_expression` did not invert log equation for `x(y)` with `x > 0`) |
| 22 | `21ceff2f943a:multiple choice:19` | 2019 | MC | `confidence_interval` (`(0.6668, 0.8147)`) | `""` | `C` | **`supported_abstained`** (confidence level / `z` score missing or non-standard prose formatting) |
| 23 | `18b6fa7a7ef3:extended response:7` | 2019 | ER | `visual_diagram` (`f(x)=\sin(\pi x)`) | Abstained | `{}` | **`correct_abstention`** (`visual_diagram`) |
| 24 | `18b6fa7a7ef3:extended response:8` | 2019 | ER | `sketch_or_proof` (`W`) | Abstained | `{}` | **`correct_abstention`** (`sketch_or_proof` + missing dist params) |
| 25 | `e205db558a37:short answer:4` | 2021 | SA | `sketch_or_proof` | Abstained | `{}` | **`correct_abstention`** (`sketch_or_proof`) |
| 26 | `21ceff2f943a:multiple choice:2` | 2019 | MC | `trig_period_range_amp` (`has_visual=True`) | Abstained | `{}` | **`correct_abstention`** (`visual_diagram_context_required`) |
| 27 | `21ceff2f943a:multiple choice:16` | 2019 | MC | `unsupported` (`y=f(x), y=g(x)`) | Abstained | `{}` | **`correct_abstention`** (`visual_diagram`) |
| 28 | `21ceff2f943a:extended response:1` | 2019 | ER | `partial_solved` (only `c.i, c.ii` derivs) | `c.i, c.ii` solved; rest abstained | `{}` | **`correct_abstention`** (`visual_diagram` + open proof parts refused) |

---

## 10. Remaining Root Causes & Recoverable Ceiling

1. **Formula Parsing (`70.84%` `base66` / `71.75%` full `base72`)**:
   - The `85%` target is **unreachable purely through downstream parser changes**: `1,633 / 5,600` (`base66`) and `10,023 / 35,478` (`full base72`) formulas fail upstream due to truncated PDF brackets/parens (`f(x)=kx(`), OCR replacement characters/tall stacked bracket glyphs, and non-math prose tables inside math spans (`1,062 + 114 + 30 = 1,206 / 1,633`, **73.9%** of remaining failures in `base66`).
   - Realistic MIE parser ceiling without upstream spatial/glyph repair: `~73–75%`; exceeding `85%` requires clean upstream Contract v1.2 re-extraction from Claude's spatial model.
2. **Whole-Question Solvable Recall (`16.84%` tuning / `8.75%` disjoint unseen; `59–70%` precision)**:
   - Top remaining abstention causes: multi-step prose word problems routed to `eval_expression` (`19` unseen), MC candidates lacking exact symbolic tie-break or inverse parameter matching (`14`), multi-sentence probability table/text inference (`10`), and compositional self-function equations (`f(f(x))=...`).
   - Importantly, false-solve errors are low (`3/80` solvable wrong on unseen, `1/25` false solve on OCR-corrupted MC7), and **constraint loss is `0.0%`**.
3. **Retrieval Generalization (`unseen_dev_120` `0.3519` nDCG MRI 3.0 vs `0.3902` BM25 vs `0.7810` MRI 2.0 Frozen 64)**:
   - Without external VCE teacher gold relevance judgments (`BLOCKED_EXTERNAL_TEACHER_ANNOTATION`), internal heuristics overweight BM25 lexical overlap, making end-to-end semantic reranker advantage unreadable on `unseen_dev_120` until teacher annotations arrive.

---

## 11. Git, Resource Overhead, Security & Data Isolation Audit — `[VERIFIED on HEAD]`

- **Test Suite & Coverage (`HEAD`)**: `pytest --cov=mie --cov-report=term-missing -q` → **100% pass** (`0` failures, `1` existing skip), **95.08%** statement coverage (`656 / 13,325` missed), `ruff check src tests benchmarks` → **`All checks passed!` (`0` errors)**.
- **Security & Resource Discipline**:
  - `14 / 14` adversarial expressions blocked; sandbox worker timeout recovery verified (`bench_math_2000.py`).
  - Zero external paid or free LLM calls (`live_api_used = False`, `real_teacher_approved = False`, `admitted_for_generation = 0`).
  - Sequential Python execution enforced (`OMP_NUM_THREADS=1`); MRI 3.0 benchmark peak RSS `1468.59 MB` (`267.08s`); whole-question reasoning benchmark `14.62s`.
- **Cross-Repo Boundary & Split v4 Isolation**:
  - `D:\workshop\vce-exam-classifier` and `D:\workshop\vce-bank` untouched by Gemini. All experiments strictly restricted to Split v4 `dev` (zero leakage of `val`, `holdout_sealed`, `blind_vcaa`, or `blind_itute`).
- **External `vce-bank` Rotation Note**:
  - During final `HEAD` validation, upstream workshop maintenance rotated `D:\workshop\vce-bank\base72` and `contract/base{65,66}.v12.jsonl` off disk in favor of `base100`–`base106`. Consequently, fresh re-runs of `bench_nexus_whole_question_reasoning.py` and `bench_nexus_dual_engine_ablation.py` on `HEAD` are **`BLOCKED`** on upstream snapshot restoration (without swapping frozen denominators), while `dual_engine_ablation.json`, `whole_question_reasoning.json`, and `mri3_retrieval.json` checkpoints remain preserved and intact.

> **FINAL GATE DETERMINATION: `HOLD`**
> Production unlock remains **HOLD** until: (1) upstream native Contract v1.2 clean exports restore corrupted scan/OCR fragments, (2) external VCE teacher annotations verify `unseen_dev_120` retrieval and whole-question accuracy targets, (3) MRI 3.0 passes `frozen64_non_regression`, and (4) explicit user authorization permits `val` / blind testing.

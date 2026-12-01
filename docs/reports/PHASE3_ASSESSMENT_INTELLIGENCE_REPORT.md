# Phase III Assessment Intelligence & Permanent Engineering Mandate Acceptance Report

**Repository**: `RyanWang688/vce-exam-classifier`
**Isolated Development Worktree & Branch**: `D:\workshop\vce-math-intelligence` (`feature/mathematical-intelligence-engine`)
**Parallel Core Parser Protection**: Zero modifications made to `D:\workshop\vce-exam-classifier` (`main`), zero inspection or ingestion of sealed `holdout` splits or external blind-test PDFs, and zero unauthorized paid or free external LLM API calls.

---

## Executive Summary & Permanent Engineering Mandate Compliance

Phase III transitioned the Mathematical Intelligence Engine (MIE) from passing Phase I/II regression suites to **independent reality auditing, epistemic rigor, authentic VCAA assessment intelligence, and world-class long-term governance**. Specifically:

1. **Permanent Engineering Mandate Embedded**: Codified the 12 permanent engineering standards, strict 5-tier verification classification rules, Local-First API governance, and architectural boundary between **Persistent Structured Memory**, **RAG**, **Parametric Symbolic Synthesis**, and **Model Weight Training** inside [AGENTS.md](file:///D:/workshop/vce-math-intelligence/AGENTS.md) and [engine/AGENTS.md](file:///D:/workshop/vce-math-intelligence/engine/AGENTS.md).
2. **Five Real Phase II Epistemic, Precision, Retrieval & Multi-Subject Defects Identified and Fixed** (Section 1).
3. **Genuine VCAA Assessment Intelligence & Quality Assurance Stack Implemented**:
   - VCAA 2023–2027 Study Design Knowledge Layer ([intelligence.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/vcaa/intelligence.py))
   - Independent 13-Dimension Quality Evaluator separating 9 deterministic programmatic dimensions from 4 strictly human-teacher-only subjective dimensions ([quality.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/evaluation/quality.py))
   - Continual Pedagogical Memory with Regression Gate ([store.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/memory/store.py))
   - Claude Parser Quality Quarantine Gate ([claude_contract.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/claude_contract.py))
   - Full VCE Mock Exam Assembly Engine with Local-First Reuse/Synthesis & Cross-Question Leakage Blocking ([assembler.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/exam_assembler/assembler.py))
   - Hard-Gated Gemini Free-Tier HTTP Adapter (`MIE_ALLOW_GEMINI_FREE_API=1`) + Quota-Aware Scheduler + Offline Replay Cache ([providers.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/ai_gateway/providers.py)).
4. **Verification Gate Results (Post-Final Edit)**:
   - `ruff check src tests benchmarks`: **0 errors** (`All checks passed!`)
   - `pytest --cov=mie --cov-fail-under=95 --cov-report=term-missing`: **38 passed, 0 failed**, **95.04% statement coverage** (`4,956` stmts, `246` missed)
   - `bench_math_2000.py`: **2,100 / 2,100 (100%)**, `14 / 14` adversarial inputs blocked, `P99 = 77.12 ms`
   - `bench_phase3_independent_audit.py`: **23 / 23 (100%)** distinct structural/epistemic cases, **8,103** pure-real `dev+val` retrieval Top-10 topic precision = **0.9667**, and **0-API-call** assembly of MM Exam 1 (40m) and Exam 2 (20m).

---

## 1. Independent Reality Audit of Phase II: Root Bugs Exposed & Fixed

Instead of assuming Phase II's 100% pass rates implied real-world infallibility, our Phase III audit stressed epistemic soundness, IEEE-754 numeric corner cases, Windows OS sandbox enforcement, synthetic benchmark correlation, and multi-subject template coverage. This exposed five concrete defects—all fixed at root cause:

| Defect Discovered | Root Cause | Fix & Location | Verified Post-Fix Behavior |
|---|---|---|---|
| **Numeric PDF sampling masquerading as symbolic proof** | `verify_continuous_pdf` checked `integral == 1` + 19 point samples and emitted `PROVED_CORRECT`, missing oscillatory negatives or unresolved inequalities. | [verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/verifier.py): Replaced with `sp.solveset(f < 0, x, Interval(lo, hi))`; returns `PROVED_CORRECT` iff `neg_set is sp.EmptySet`, `PROVED_INCORRECT` on concrete intervals/sets, and `NUMERICALLY_PLAUSIBLE_UNPROVED` on `ConditionSet`. | `(1/2) - (3/2)*sin(50*x)` -> `PROVED_INCORRECT`; `1/2 + x*cos(x^2)/4` on `[-1,1]` -> `NUMERICALLY_PLAUSIBLE_UNPROVED`. |
| **Antiderivative domain hole (`1/x` -> `ln(x)` false positive)** | `verify_antiderivative` defaulted `positive_assumptions=True` and ignored domain boundary singularities. | [verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/verifier.py) & [latex_parser.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/latex_parser.py): Defaulted `positive_assumptions=False`, added `"sign"` for `d/dx ln(\|x\|)`, added real-domain coverage check & singular-point exclusion. | `1/x -> ln(x)` over $\mathbb{R}$ -> `PROVED_INCORRECT`; `ln(\|x\|)` over $\mathbb{R}$ -> `PROVED_CORRECT`; `ln(x)` on `(0, oo)` -> `PROVED_CORRECT`. |
| **Markov steady-state IEEE-754 float-vs-rational bug** | Decimal `T = [[0.7, 0.4], [0.3, 0.6]]` times exact rational `S = [4/7, 3/7]^T` yielded `-5.551e-17` rounding residual, failing `.is_zero_matrix`. | [verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/verifier.py): Rationalized matrix entries via `sp.nsimplify(..., rational=True)`, added column-stochasticity checks & `1e-12` irrational fallback. | Exact `0.7/0.4` transition matrix with `[4/7, 3/7]^T` now proves `PROVED_CORRECT` in ~16 ms. |
| **OS Resource Caps on Windows 64-bit + Untrusted API Bypass** | `CreateJobObjectW` lacked `wintypes.HANDLE` `restype`/`argtypes` (`os_limits_active = False` on 64-bit Python), and `/v1/verify/equivalence` called unsandboxed `MathVerificationEngine`. | [sandbox.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/sandbox.py) & [app.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/api/app.py): Added 64-bit ctypes bindings (`os_limits_active = True`) and wired `SandboxedMathVerifier` into `/v1/verify/equivalence`. | Spawned worker sets Windows Job Object 512 MB cap (`os_limits_active=True`); `/v1/verify/equivalence` passes API & adversarial tests in `TestClient`. |
| **Multi-Subject Template Collision & Dense Hashing Dilution** | `_specialist_complex_or_calculus` emitted complex conjugates even for `"Differential equations"`, triggering intra-paper dedupe rejection; Phase II RRF weighted noisy 64-dim SVD (`0.90`) near BM25 (`1.0`). | [parametric_templates.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/generation/parametric_templates.py) & [engine.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/retrieval/engine.py): Added dedicated ODE/Vector/Markov synthesis + multi-part mark splits; rebalanced RRF (`bm25=1.65`, `ast=1.10`, `dense=0.45`, BM25+AST agreement `1.15`). | Specialist 10m & MM Exam 1/2 assemble cleanly (`1.0` pass rate); 50-template `Hybrid-RRF-MMR` Recall@10 improved from `0.74` -> `0.82` (`0.99` hard-neg reject). |

> [!WARNING]
> **Critical Windows Job Object Engineering Lesson**: Calling `_apply_os_resource_limits(512)` in-process inside the test runner attaches the 512 MB Job Object limit to `pytest` itself, causing teardown `MemoryError`. OS caps MUST run strictly inside the spawned child worker (`apply_os_limits=True`), with in-process worker unit tests passing `apply_os_limits=False`.

---

## 2. De-Correlated Symbolic Audit & Real `Dev+Val` Formula Mining

Measured in [bench_phase3_independent_audit.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/bench_phase3_independent_audit.py) (`run_decorrelated_math_audit`):

- **Distinct Structural & Epistemic Cases (De-Correlated)**: **23 / 23 (1.0000)**
  - `proved_correct`: `14`
  - `proved_incorrect`: `8`
  - `numerically_plausible_unproved`: `1` (`1/2 + (x*cos(x^2))/4` on `[-1, 1]`)
- **Real `Dev+Val` Extracted VCE Expressions (`n = 150`)**:
  - Parseable expressions verified `PROVED_CORRECT` (self-equivalence round-trip): **68 / 150 (45.3%)**
  - Honest `UNVERIFIABLE` (multi-symbol prose notation, differential equations, implicit relations, OCR artifacts intentionally rejected rather than guessed): **80 / 150 (53.3%)**
  - `PROVED_INCORRECT` false contradictions: **0 / 150 (0.0%)**
  - Guarded `UnsafeMathInputError` (chained comparisons like `0 <= x <= 2`): **2 / 150 (1.3%)**

---

## 3. Retrieval Audit: Phase II Clone Bias Exposed vs. Pure Real & 50-Template Confounders

Testing the exact same engine on non-clone corpora revealed the **synthetic 10-template bias** hidden inside Phase II:

| Audit Regime | Corpus Size | Real `Dev+Val` | Synthetic Templates | Mode | Recall@10 / Top-10 Metric | Hard-Neg Rejection | p50 Latency |
|---|---|---|---|---|---|---|---|
| **Pure Real `Dev+Val` (0% Synthetic)** | `8,103` | `8,103` (100%) | `0` | `Hybrid-RRF-MMR` | **0.9667** *(topic precision)* | N/A | `45.02 ms` |
| **50-Template Confounder Audit** | `24,493` | `8,610` | `50` | `Dense-SVD-Only` | **0.5200** *(Recall@10)* | **0.7500** | `4.36 ms` |
| **50-Template Confounder Audit** | `24,493` | `8,610` | `50` | `AST-Only` | **0.5500** | **0.9800** | `5.18 ms` |
| **50-Template Confounder Audit** | `24,493` | `8,610` | `50` | `BM25-Only` | **0.8600** | **1.0000** | `39.31 ms` |
| **50-Template Confounder Audit** | `24,493` | `8,610` | `50` | `BM25+AST` | **0.8400** | **1.0000** | `51.62 ms` |
| **50-Template Confounder Audit** | `24,493` | `8,610` | `50` | `Hybrid-RRF-MMR` | **0.8200** | **0.9900** | `45.62 ms` |

**Engineering Observation**: When 50 confounder templates share overlapping calculus/probability vocabulary, `Dense-SVD-Only` collapses from its Phase II clone score (`0.96`) down to **0.52 Recall@10** and leaks **25% hard negatives**. Lexical `BM25-Only` + structural `AST` remain far more reliable; future replacement of hashing-SVD with trained dense math embeddings is warranted before increasing dense RRF weight.

---

## 4. Authentic VCE Assessment Intelligence, Quality Evaluator, Memory & Claude Quarantine

1. **VCAA Study Design (2023–2027) Knowledge Layer (`mie.vcaa`)**:
   - Covers priority topics across Mathematical Methods, Specialist Mathematics, General Mathematics, and Foundation Mathematics, encoding VCAA Assessment Objectives (`AO1`, `AO2`, `AO3`), allowed methods, forbidden out-of-syllabus concepts, Exam 1 Tech-Free vs Exam 2 CAS profiles (`EXAM_FORMAT_PROFILES`), cognitive workload/timing (`1.5 min/mark`), misconception-driven MC distractors proved non-equivalent by SymPy (`generate_diagnostic_distractors`), and pre-2023 curriculum applicability guards (`check_historical_applicability`).
2. **13-Dimension Quality Evaluator (`mie.evaluation`)**:
   - Computes 9 programmatic deterministic dimensions (`math_correctness`, `condition_sufficiency`, `solution_uniqueness_completeness`, `domain_boundary_integrity`, `syllabus_alignment`, `marks_workload_consistency`, `solution_step_completeness`, `originality_score`, `figure_and_multipart_coherence`).
   - Strictly locks the 4 subjective pedagogical dimensions (`TeacherSubjectiveRubric`) to `None` / `subjective_status = "Unverified"` unless a human `reviewer_id` supplies ratings—zero LLM self-grading.
3. **Continual Pedagogical Memory & Regression Gate (`mie.memory`)**:
   - Persists `TeacherRevisionRecord`, `VerifiedStructurePattern`, and `TeacherPreferenceProfile` cleanly in SQLite without falsely claiming weight fine-tuning.
   - `run_rule_regression_gate` blocks unsafe rules (such as attempting to skip verification) from activating in `approve_rule`.
4. **Claude Parser Quality Quarantine Gate (`mie.data.claude_contract` + `pipeline.py` Stage 3)**:
   - Detects OCR glyphs (`\ufffd`, `[OCR_ERROR]`), broken math delimiters, unbalanced `{}` braces, empty `\frac{}{}`/`\sqrt{}`, low extraction confidence (`< 0.85`), missing answers, and mark mismatches. Quarantined items are stamped `QualityTier.RAW_PARSED` and excluded from generation RAG queries (`Stage 3` accepts only `GOLD_GROUND_TRUTH`, `TEACHER_APPROVED`, `AUTO_VERIFIED`).

---

## 5. Controlled 6-Arm Generation Ablation & Gemini Free-Tier Experiment Readiness

### 5.1 Controlled Offline 6-Arm Ablation (`DeterministicMockProvider`, `noisy_math_rate=0.25`, `10 tasks/arm`)

> [!NOTE]
> This benchmark uses `DeterministicMockProvider(noisy_math_rate=0.25)` strictly to isolate pipeline architecture, memory/RAG wiring, batching overhead, and local-repair recovery under fault injection (`0` external LLM API calls). It does **not** measure live Gemini/Claude/GPT generation quality.

| Arm | Qualified / 10 | First-Pass Yield | Final Yield | Math Correctness | Avg Det. Score | Simulated API Calls | Local Repairs | Verified Qs / API Call |
|---|---|---|---|---|---|---|---|---|
| `1_Direct_SingleCall` | `2 / 10` | `0.20` | `0.20` | `1.0` | `1.0` | `20` | `1` | `0.1000` |
| `2_RAG_Enhanced` | `2 / 10` | `0.20` | `0.20` | `1.0` | `1.0` | `19` | `1` | `0.1053` |
| `3_Rules_Memory_Enhanced` | `2 / 10` | `0.20` | `0.20` | `1.0` | `1.0` | `19` | `1` | `0.1053` |
| `4_Parametric_Assisted` | `1 / 10` | `0.10` | `0.10` | `1.0` | `1.0` | `18` | `4` | `0.0556` |
| `5_Full_MultiStage_Verified` | `4 / 10` | `0.00` | `0.40` | `1.0` | `1.0` | `53` | `6` | `0.0755` |
| `6_Batched_Verified (batch=2)` | `5 / 10` | `0.50` | `0.50` | `1.0` | `1.0` | `5` | `0` | `1.0000` |

*Why Arms 4–6 filtered 5–6/10 items*: All 10 balanced tasks shared just 2 topics (`Calculus: differentiation` and `Calculus: anti-differentiation and integration`), intentionally triggering Stage 10 `QuestionDeduplicator` once distinct parametric families on a single topic were exhausted—demonstrating active anti-cloning protection rather than silent repetition.

### 5.2 Gemini Free-Tier Guarded Experiment Activation Guide (**0 Calls Made So Far**)

`GeminiAdapter.complete_structured` in [providers.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/ai_gateway/providers.py) enforces strict JSON structured output over `httpx` with `Retry-After` `429` handling, backed by `QuotaAwareScheduler` and `PersistentRequestCache` offline replay archival. Live external calls remain hard-blocked until explicitly authorized by setting:
1. `$env:GEMINI_API_KEY = "<your-key>"`
2. `$env:MIE_ALLOW_GEMINI_FREE_API = "1"`
3. Passing explicit model ID (e.g., `gemini-2.5-flash` or `gemini-2.5-flash-lite`) and conservative daily request cap inside `QuotaAwareScheduler` (recommending batched 2–3-item generation paired with local SymPy verification and offline cache archival).

---

## 6. Full VCE Mock Exam Assembly Engine (`mie.exam_assembler`)

Verified offline in both [test_phase3_vcaa_and_exam_assembly.py](file:///D:/workshop/vce-math-intelligence/engine/tests/test_phase3_vcaa_and_exam_assembly.py) and `bench_phase3_independent_audit.py`:

| Assembled Paper | Marks Target / Actual | Questions | Max Topic Share | Difficulty Mix | Intra-Paper Dupes | Cross-Question Leaks | Det. Pass Rate | API Calls | Initial -> Approved State |
|---|---|---|---|---|---|---|---|---|---|
| **MM Exam 1 (Tech-Free)** | `40 / 40` (`60.0 min`) | `9` (`6 SA + 3 ER`) | `0.225` | `3E / 4M / 2H` | `0` | `0` | `1.0` | `0` | `pending_teacher_review` -> `teacher_approved` (`v2`) |
| **MM Exam 2 (CAS Mini-Mock)** | `20 / 20` (`30.0 min`) | `8` (`5 MC + 3 ER`) | `0.300` | `2E / 3M / 3H` | `0` | `0` | `1.0` | `0` | `pending_teacher_review` |

---

## 7. Explicit 5-Tier Verification Classification & Remaining Objective Blockers

| Capability / Component | Verification Tier | Observed Scope & Evidence | Objective Boundary / Caveat |
|---|---|---|---|
| **SymPy Symbolic Verifier, AST Sandbox, Markov/PDF/Domain Fixes** | **Offline Deterministic Verified** | `bench_math_2000.py` (`2,100/2,100`, `14/14` blocked, `P99=77.12ms`); `bench_phase3` (`23/23` structural); `sandbox.py` Win32 Job Object (`os_limits_active=True`). | Finite curated test suites do not imply 100% coverage of arbitrary wild VCE notation (`80/150` real expressions cleanly returned `UNVERIFIABLE`). |
| **Real `Dev+Val` Formula Parsing & Pure Real Retrieval** | **Independent Real-Corpus Verified (`Dev+Val` Only)** | `150` extracted real expressions (`68 PROVED_CORRECT`, `80 UNVERIFIABLE`, `2 chained`, `0 false negatives`); `8,103` real `dev+val` indexed (`0.9667` top-10 topic precision). | Holdout split & 264 blind PDFs remain completely untouched/unmeasured; `Dense-SVD-Only` Recall@10 drops to `0.52` under 50 confounders. |
| **VCAA Intelligence, 13-Dim Evaluator, Exam Assembler, Memory Regression Gate, Claude Quarantine** | **Offline Deterministic + Mock Verified** | `pytest --cov=mie --cov-fail-under=95` (**38 passed**, **95.04%** cov); `ruff check` (**0** errors); 0-API-call 40m Exam 1 & 20m Exam 2 assembly. | 4 subjective teacher rubric dims intentionally remain `Unverified` without human teacher review. |
| **6-Arm Generation Pipeline, Quota Scheduler, Cache & Guarded Gemini HTTP** | **Simulated / Mock Verified** | Tested under `DeterministicMockProvider` + mocked `httpx.post` (200 JSON + 429 retry/quota). | Zero real Gemini/Claude/GPT API calls executed; real-world model accuracy and cost remain **Live Production Unverified** until API key + cap authorization. |
| **Remote Push & Clinical Human Teacher Blind Grading** | **Live Production Unverified / Blocked** | Local branch `feature/mathematical-intelligence-engine` holds full clean commit history. | Blocked externally by: (1) GitHub OAuth missing `workflow` scope (`.github/workflows/mie-ci.yml`), (2) pending human teacher blind evaluation, and (3) pending free/paid API key authorization. |

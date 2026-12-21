# Operation NEXUS — Phase VI: SAPIENCE Report
**Universal Mathematical Reasoning, Visual Evidence Boundary, TITAN `f631fd6` Governance & ATHENA Isolated Blind Solve**

- **Date**: 2026-12-14
- **Engine / Branch**: `vce-math-intelligence` (`feature/mathematical-intelligence-engine`)
- **Pre-Phase-VI Base Commit**: `df6c7c72bc2b766f54df977d504b8ee000bcbe3a`
- **Architecture Decision**: [ADR-016-sapience-cognitive-mathematical-reasoning-and-tri-engine-governance.md](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-016-sapience-cognitive-mathematical-reasoning-and-tri-engine-governance.md)
- **API Contract Spec**: [nexus-blind-solve-v1.md](file:///D:/workshop/vce-math-intelligence/docs/contracts/nexus-blind-solve-v1.md)
- **Production Status**: **HOLD** (research & verification release only; not cleared for autonomous production publishing)

---

## Executive Capability Deltas (Baseline -> Phase VI SAPIENCE)

| Metric / Capability | Previous Baseline | Phase VI Measured | Absolute Delta | Relative Delta | Status |
|---|---:|---:|---:|---:|---|
| Unseen Cognitive Math Suite (16Q Solvable Recall) | 0/16 Naive (0.00%) / 2/16 V-B (12.50%) | **15/16 (93.75%)** | +13/16 vs V-B (+81.25 pp) | +650% vs V-B | `VERIFIED` (internal unseen suite) |
| Unseen Cognitive Suite Attempted Precision | 0.00% Naive / 40.00% V-B (2/5) | **93.75% (15/16)** | +53.75 pp vs V-B | +134.4% vs V-B | `VERIFIED` |
| Causal Knowledge Ablation Drops | N/A | **15/16 -> 0/16 when ablated** | -15/16 (-93.75 pp) | 100% causal necessity | `VERIFIED` |
| `apex3-dev` Overlap w/ 231 Frozen Specs (`173` matched solvable) | 27 correct / 8 silent wrong (V-B) | **31 correct / 4 silent wrong** | +4 correct, -4 silent wrong | +14.8% correct, -50% wrong | `VERIFIED` (`base72` removed on disk) |
| Legacy `base72` Whole-Question Suite | 7/80 V-B baseline | **BLOCKED** | — | — | `BLOCKED` (`D:\workshop\vce-bank\base72` absent) |
| Visual Boundary Safety (`has_figure=True`, missing/unverified) | Abstention only via regex | **100% (6/6) Abstention, 0 guesses** | Strict verified gate | Fail-closed enforced | `VERIFIED` |
| Visual Math Reasoning w/ Verified `VisualMathEvidence` (6Q) | 0/6 (no visual IR) | **5/6 (83.33%), 0 wrong** | +5/6 (+83.33 pp) | — | `VERIFIED` (`vis_pmf_2` conservative abstain) |
| TITAN `f631fd6` Word OMML Regression Cases | Partial failure (`b{x}^{3}`, `{W}_{2}(t)`) | **8/8 (100%)** | Resolved braced OMML + 5 `cases` | — | `VERIFIED` |
| `apex3-dev` Stratified 60-Paper Formula Parse | Unmeasured on `apex3-dev` | **68.08% raw (6,616/9,718) / 90.88% clean (4,385/4,825)** | — | — | `VERIFIED` |
| `known_defect` Quarantine & `CURATED_SEARCH` Leakage | `include_dev_diagnostic=True` risk | **10/10 quarantined; 0/25 leaked** | Eliminated defect leak | 100% exclusion | `VERIFIED` |
| `CorpusRelationshipGraph.structural_links` Accounting | Hard-coded `0` | **Populated (`1 == 1` on real slice)** | Fixed count wiring | Exact match | `VERIFIED` |
| ATHENA 33-Q Isolated Blind Solve (`apex-athena-96aac03`) | `0/10 BLOCKED` | **6/33 full + 2/33 partial (8/66 parts); 33/33 SHA-256 frozen** | Live student-only endpoint | End-to-end frozen | `PARTIAL` (author grading `BLOCKED_NO_AUTHOR_KEY_IN_STUDENT_BANK`) |
| Core Mathematical Regression (`bench_math_2000.py`) | 2,100/2,100, 14/14 security | **2,100/2,100, 14/14 security, 0 FP/FN** | Preserved | No regression | `VERIFIED` |
| Strict Proof & Constraint Challenge (`bench_phase5a_proof_challenge.py`) | 112/112, 10/10 predicate retention | **112/112, 98/98 decidable = 1.00, 10/10 predicate** | Preserved | No regression | `VERIFIED` |
| Engineering Test & Coverage Gate (`pytest --cov=mie -q`) | 95.08% | **95.08% (14,420 stmts, 710 missed; zero failures)** | Maintained | `>=95.0%` gate passed | `VERIFIED` |

---

## Responses to All 12 Phase VI Section-16 Research Questions

### 1. Which root causes truly limited mathematical understanding?
- **Fixed `GoalKind` Dispatch Bottleneck**: `WholeQuestionSolverOrchestrator` relied on `QuestionStructureExtractor` mapping text into fixed `GoalKind` buckets. Multi-concept tasks (e.g., parameter elimination via factor theorem, domain-filtered equation inversion, `g(f(x))` compositions, 2x2 determinant/augmented linear classification, and second-order IVPs) fell into `GoalKind.UNSUPPORTED`.
- **Silent Single-Heuristic Collisions**: `WholeQuestionSolverOrchestrator` treated `f''(x) = 6x` as a first-order ODE (`y = 3x^2 + 1`, missing `f(0) = 2`) and emitted `\mathbb{R}` on `GoalKind.MAXIMAL_DOMAIN` when log/radical syntax wasn't extracted into the target rule.
- **Multi-Part Context Pollution**: Sub-part solvers needed isolation from stem-only keywords (`"factor"`) once a binding was already resolved or an explicit calculus goal (`differentiate`) took over in part `b`.
- **Word OMML & Delimiter Loss**: `latex_parser.py` mis-parsed braced OMML scripts such as `b{x}^{3}` and `{W}_{2}(t)`, and legacy MC matchers did not consistently strip `A. ` prefixes prior to AST checks (`UnsafeMathInputError: Attribute`).

### 2. Which competing mathematical cognitive architectures were studied?
We evaluated three distinct routes on the identical 16-question unseen cognitive suite (`Exp 1`):
1. **Naive CAS (`_naive_sympy_baseline`)**: Direct SymPy extraction/solving without typed world state or domain filtering — achieved **0/16 (`0.0%`)** solvable recall (`0/1` attempted).
2. **Fixed-Goal Orchestration (Phase V-B `WholeQuestionSolverOrchestrator`)**: Finite `GoalKind` dispatcher — achieved **2/16 (`12.5%`)** solvable recall and **2/5 (`40.0%`)** attempted precision (`3` wrong answers including false 1st-order ODE collision on `f''(x) = 6x`).
3. **SAPIENCE World-State + Composable Executable Theorem Search (`engine/src/mie/sapience/`)**: Explicitly builds `MathProblemState` + `ProblemTarget` intents, applies prioritized `ExecutableTheorem` objects with self-verification and cross-path equivalence checks — achieved **15/16 (`93.75%`)** solvable recall and **15/16 (`93.75%`)** attempted precision.

### 3. Which prior technical assumptions were refuted by evidence?
- **Refuted**: *"Higher parser formula coverage + finite `GoalKind` rules naturally yields high whole-question accuracy."* Evidence: Phase V-B held 70.41% R45 parse & 95.08% code coverage yet scored only `7/80` (`8.75%`) on unseen whole questions and `2/16` (`12.5%`) on the cognitive theorem suite.
- **Refuted**: *"A single `QuestionStructureExtractor` goal label per part captures VCE question semantics."* Evidence: Multi-tag intent synthesis + AST operator domain walking (`THM_DOMAIN_FROM_OPERATORS`) + expression-level composition (`THM_FUNCTION_COMPOSITION_CLOSURE`) unlocked real questions (`df6c4dfe21f6` Q1, Q2; `cog_dom_1`, `cog_comp_2`, `cog_fac_2`) that fixed extractors dropped as `UNSUPPORTED`.
- **Refuted**: *"Multi-path equivalence checking works safely on raw string LaTeX."* Evidence: Comparing `x^{3} + 3` against `f(x) = x^{3} + 3` caused false self-check conflicts until `SapienceReasoner.solve` and the benchmark evaluator unwrapped single-symbol/single-function LHS equalities consistently.

### 4. What new executable mathematical reasoning capabilities were acquired?
Implemented under [engine/src/mie/sapience/](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sapience/__init__.py) (`world_model.py`, `knowledge.py`, `reasoner.py`):
- `THM_VISUAL_EVIDENCE_CONSTRAINTS` (`VisualMathEvidence` -> discrete PMF normalization, shaded definite integrals, parametric curve fitting from plotted points/intercepts).
- `THM_FACTOR_REMAINDER` (divisor root extraction + parameter solving with `a \neq 0` / `a > 0` filtering and multi-part collision guard).
- `THM_EQUATION_INVERSION_FILTERED` (`express ... in terms of ...` / `make ... the subject` with complex & log-domain extraneous branch rejection).
- `THM_FUNCTION_COMPOSITION_CLOSURE` (nested `f(g(x)) = c` solving over inner/outer domains + algebraic `g(f(x))` expansion).
- `THM_PARAMETRIC_LINEAR_REGIME` (2x2 matrix determinant & augmented ratio classifier for unique, zero, and infinite solution regimes).
- `THM_DOMAIN_FROM_OPERATORS` (`log`, even-root `Pow`, and negative-exponent denominator domain intersection via `sp.solveset`).
- `THM_IVP_ANTIDERIVATIVE_RECONSTRUCTION` (1st- and 2nd-order IVPs verified by symbolic differentiation + boundary value substitution).
- `THM_MONOTONIC_RESTRICTED_INVERSE` (stationary-point analysis for maximal `[a, \infty)` / `(-\infty, a]` inverse domains across interval & scalar MC options).
- `THM_MC_COUNTEREXAMPLE_ELIMINATION` (direct substitution + domain refutation across MC options, abstaining conservatively when `>1` valid root or unparseable `"none"` appears).
- **Visual Boundary Gate**: `has_figure=True` questions abstain **100%** whenever `VisualMathEvidence` is absent or `source_verified=False`.

### 5. Quantitative gain on unseen solvable problems (Solvable Recall vs Attempted Precision)
Reported separately as required (`tmp-bench/sapience_checkpoints/phase6_sapience_eval.json`, `task-5887`):
- **Unseen Cognitive Challenge Suite (`16` questions)**:
  - Naive SymPy: `0/16` solvable recall (`0.00%`), `1` attempted, `1` wrong (`0.00%` precision).
  - Phase V-B Orchestrator: `2/16` solvable recall (`12.50%`), `5` attempted (`40.00%` precision), `3` silent wrong, `11` abstained.
  - **Phase VI SAPIENCE**: **`15/16` solvable recall (`93.75%`)**, `16` attempted (**`93.75%` attempted precision**), `1` wrong (`cog_mono_2`, due to `Unsupported` fallback interaction on open `"largest domain [a, oo)"`), latency P50 `50.99 ms`, P95 `266.42 ms`.
- **Historical `DEV_EVAL_SPECS` + `UNSEEN_DEV_EVAL_SPECS` Overlap on `apex3-dev` (`231` specs present -> `173` solvable)**:
  - Phase V-B Orchestrator: `27/173` (`15.61%`) correct, `8` silent wrong.
  - **Phase VI SAPIENCE**: **`31/173` (`17.92%`) correct**, **`4` silent wrong** (`-50%` silent error rate via `\mathbb{R}` & 1st-order ODE guards). Note: remaining misses on `apex3-dev` mostly reflect missing/different inline MC options format or multi-step exam word problems beyond current natural-language synthesis (`base72` original snapshot is `BLOCKED_REMOVED_ON_DISK`).

### 6. How are mathematical errors & false proofs controlled?
- **Core Equivalence & Trap Regression (`bench_math_2000.py`, `task-5891`)**: **`2,100 / 2,100`** exact verification coverage (`1.00`), **`0` false positives**, **`0` false negatives**, **`14 / 14` adversarial AST/sandbox inputs blocked**, latency P50 `14.62 ms`, P95 `74.26 ms`, P99 `184.21 ms`.
- **Adversarial Proof Challenge (`bench_phase5a_proof_challenge.py`, `task-5895`)**: **`112 / 112`** overall exact verdict (`98 / 98` decidable accuracy `1.00`, `14 / 14` legitimate abstentions honored, `0` false claims, **`10 / 10` predicate constraint retention**, `6 / 6` statistical constraint checks passed), latency P50 `36.14 ms`, P95 `295.92 ms`.
- **Multi-Path Self-Check Detector**: Verified via custom mock conflict tests (`test_sapience_self_check_conflict_and_abstentions`) and real conflict detection (`ivp2` catching V-B's buggy `y = 3x^2 + 1` before Applicability Guard activation).

### 7. Cross-structure transfer & causal theorem ablation
- Every cognitive theorem is causally tested via `SapienceReasoner(disabled_theorems={...})` in **Exp 1**: disabling each case's target theorem dropped accuracy from **`15/16` (`93.75%`)** down to **`0/16` (`0.00%`)** (`15/16` causal necessity confirmations; only `cog_mono_2` stayed unsolved in both).
- **Visual Ablation (`Exp 2`, 6 visual VCE problems)**:
  - Without visual evidence (`has_figure=True, visual_evidence=None`): **`6/6` (`100%`) abstained**, `0` guessed answers.
  - With unverified visual evidence (`source_verified=False`): **`6/6` (`100%`) abstained**, `0` guessed answers.
  - With verified `VisualMathEvidence` (`source_verified=True`): **`5/6` (`83.33%`) solved correctly**, `0` wrong (`vis_pmf_2` conservatively abstained due to ambiguous non-positive root).

### 8. Real gains from TITAN `f631fd6` upstream improvements
- **Word OMML Parser Fixes ([latex_parser.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/latex_parser.py))**: `8/8` OMML regression cases verified (`b{x}^{3} -> b*x**3`, `{W}_{2}(t) -> W_2(t)`, `2\log_{e}(x) -> 2*log(x)`, and `5/5` piecewise `\begin{cases}...\end{cases}` expressions).
- **Real `apex3-dev` Corpus Audit (`Exp 3`)**: Audited all **`529` papers / `9,439` questions** on `D:\workshop\vce-bank\apex3-dev`:
  - Stratified 60-paper sample (`9,718` formulas): **`6,616 / 9,718` (`68.08%`)** raw parse success; among clean formulas (excluding `known_defect` and `\ufffd`), **`4,385 / 4,825` (`90.88%`)** parsed cleanly.
  - Legacy `D:\workshop\vce-bank\base72` was removed externally prior to Phase VI (`BLOCKED_REMOVED_ON_DISK`).

### 9. Consumption of source identity, `titan-evidence/v1`, `evidence-slice/v1`, & quarantine governance
- **`titan-evidence/v1` Census Across 9,439 `apex3-dev` Questions**: `not_verified: 7,016`, `known_defect: 1,883`, `insufficient_evidence: 540`.
- **Fail-Closed Ingestion & Quarantine ([claude_contract.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/claude_contract.py), [admission.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/admission.py))**:
  - Unknown `dataset.set` values immediately raise `DatasetLeakageError`.
  - Records with `known_defect` or syntactically damaged content receive `retrievable=False` and `UsagePermissionTier.DEV_DIAGNOSTIC` (`10/10` real `known_defect` records verified in `Exp 3`).
  - Fixed `PedagogicalMathService.retrieve_by_math_intent` (`include_dev_diagnostic=False`) so **`0 / 25` curated search hits** came from quarantined `known_defect` records (`CURATED_SEARCH` leakage = `0`).
- **`evidence-slice/v1` Consumer ([titan_sync.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/titan_sync.py))**: Consumed real `D:\workshop\vce-bank\contract\p7-slice-2026-12-11\evidence-slice-v1.0.0.jsonl` (`20` dev records, categories `abstain: 5, conflict: 5, partial: 5, success: 5`, `122` accepted / `3` abstained structure decisions, `26` conflicts, `63` events) via `load_titan_evidence_slice_v1` without fabricating missing formula-level `source_ids`.
- **`structural_links` Fix ([dedupe.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/dedupe.py))**: `CorpusRelationshipGraph.structural_links` now counts actual `STRUCTURAL_SIMILARITY` edges (`1 == 1` on real `apex3-dev` ingest slice, plus dedicated unit verification).

### 10. Real ATHENA services integrated
- Implemented **`IsolatedBlindSolveCoordinator`** ([blind_coordinator.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/service/blind_coordinator.py)) supporting both `nexus-blind-solve/v1` and ATHENA's `athena-student-document-v1` payloads (`BlindSolveRequest` with `ConfigDict(extra="forbid")` rejecting any `author_answer`, `mark_scheme`, seeds, or hidden keys).
- Exposed `PedagogicalMathService.blind_solve_student_document(...)` ([pedagogical.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/service/pedagogical.py)) and **`POST /v1/pedagogical/blind-solve`** ([app.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/api/app.py)), tested via FastAPI `TestClient` (`200 OK` on valid student text; `422 Unprocessable Entity` on injected `author_answer`), plus trap-retrieval verification proving zero retrieval calls occur during blind solving.
- ATHENA source tree (`C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier`) remained strictly read-only.

### 11. Formal isolated blind-solve results on 33 real ATHENA questions
Evaluated over all **`33` student-visible questions** (`66` sub-parts/targets) in `D:\workshop\vce-bank\apex-athena-96aac03` (`d5530e4be9cf.bank.json`: `8` Qs; `df6c4dfe21f6.bank.json`: `25` Qs) using `IsolatedBlindSolveCoordinator.freeze_predictions`:
- **Isolation & Integrity Verification**: **`33/33` `prediction_sha256` integrity checks passed**; **`33/33` `IsolationAttestation` verified (`retrieval_disabled=True`, `retrieval_calls_during_solve=0`, `schema_extra_forbidden=True`)**. Frozen artifact saved to `engine/tmp-bench/sapience_checkpoints/athena_blind_frozen.json` (`frozen_at_utc: 2026-12-14T20:14:29.338492+00:00`).
- **Solve Outcomes**: **`6` `solved_verified`**, **`2` `partial_solved`** (**`8/66` parts solved** across `THM_BASE_DIFFERENTIATE`, `THM_DOMAIN_FROM_OPERATORS`, `THM_FUNCTION_COMPOSITION_CLOSURE`, `THM_BASE_TRIG_PERIOD_RANGE_AMP`, `THM_BASE_ASYMPTOTES`, `THM_BASE_CONDITIONAL_PROB`, `THM_BASE_NORMAL_PROB`, `THM_BASE_EVAL_EXPRESSION`), **`25` `abstained`** (including all `4` `has_figure=True` visual questions abstained cleanly without visual coordinates).
- **Latency**: P50 **`22.75 ms`**, P95 **`119.38 ms`**.
- **External Grading Status**: **`BLOCKED_NO_AUTHOR_KEY_IN_STUDENT_BANK`** — because `apex-athena-96aac03` strictly omits ground-truth answers, accuracy grading must be executed externally by ATHENA against our frozen `prediction_sha256` manifest.

### 12. Capabilities still unachieved & next-phase priorities
1. **Natural-Language Multi-Sentence Word Problem Synthesis**: `25/33` ATHENA student questions abstained cleanly because free-text word problems (combinatorics `Pr(different colours)`, tangent-intersection discriminant problems, continuous PDF mean/interval probability wordings, and `f'(2)` numeric derivative evaluation) are not yet synthesized into multi-constraint symbolic graphs.
2. **Live Upstream Visual Extraction Binding (`TITAN -> VisualMathEvidence`)**: Visual reasoning currently scores `5/6` when structured `VisualMathEvidence` is supplied, and `0/4` on raw PDF figure questions (`apex-athena-96aac03` abstracts cleanly when figures are unparsed diagrams without extracted coordinate/table payloads).
3. **Cross-Engine Graded Blind Verification**: Run external accuracy grading against ATHENA's held author keys using `athena_blind_frozen.json`.
4. **`cog_mono_2` Open-Domain Fallback**: Cleanly bypass `GoalKind.UNSUPPORTED` earlier when monotonic interval patterns appear inside short-answer prompts.

---

## Governance, Resource, Reproducibility & Rollback Audit

- **Corpus Gateway (CC1)**: Verified `D:\workshop\vce-corpus.cmd NEXUS status` exited `0` (`version: cc1-d7190edc0269-40731c7fc171`, `role: NEXUS`, `available: 32`, `verified_bytes: null`). Zero access to sealed/holdout/blind splits; `D:\workshop\vce-exam-classifier` and ATHENA worktree kept strictly read-only.
- **External Paid APIs**: `0` external LLM/Gemini API calls.
- **Resource Protection**: Executed sequentially in single-process mode (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`); benchmark duration `88.81s`, proof suite `17s`, math regression `52s`, full coverage suite `4m33s` (`95.08%`). Zero `.db` or temporary files left inside `engine/`.
- **Reproducible Commands** (run from `D:\workshop\vce-math-intelligence\engine`):
  ```powershell
  $env:OMP_NUM_THREADS="1"; $env:OPENBLAS_NUM_THREADS="1"; $env:MKL_NUM_THREADS="1"
  .\.venv\Scripts\ruff.exe check src tests benchmarks
  .\.venv\Scripts\pytest.exe --cov=mie -q
  .\.venv\Scripts\python.exe benchmarks\bench_phase6_sapience.py
  .\.venv\Scripts\python.exe benchmarks\bench_math_2000.py
  .\.venv\Scripts\python.exe benchmarks\bench_phase5a_proof_challenge.py
  ```
- **Rollback Method**:
  ```powershell
  git checkout feature/mathematical-intelligence-engine
  git reset --hard df6c7c72bc2b766f54df977d504b8ee000bcbe3a
  ```
- **Git Artifacts & Commit SHA**: Recorded in commit on `feature/mathematical-intelligence-engine` (`Production Status: HOLD`).

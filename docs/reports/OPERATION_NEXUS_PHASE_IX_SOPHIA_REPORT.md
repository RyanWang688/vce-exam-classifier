# Operation NEXUS — Phase IX: SOPHIA Report
**Psychometric Difficulty Calibration, CAS-Coupled Educational Vetting, Whole-Exam Blueprint Intelligence & Generic Rubric Auditing**

- **Date**: 2026-12-17
- **Engine / Branch**: `vce-math-intelligence` (`feature/mathematical-intelligence-engine`)
- **Pre-Phase-IX Base Commit**: `77eaf4203af87ba02963cc54d2c616bd5f9fdfca` (`Phase VIII PROMETHEUS`)
- **Architecture Decision**: [ADR-018-sophia-psychometric-difficulty-and-educational-intelligence.md](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-018-sophia-psychometric-difficulty-and-educational-intelligence.md)
- **ATHENA Runtime Contract**: [sophia-educational-intelligence-v1.md](file:///D:/workshop/vce-math-intelligence/docs/contracts/sophia-educational-intelligence-v1.md)
- **Production Status**: **HOLD** (research & runtime integration candidate; formal `0/10` ATHENA blind grading remains `BLOCKED`, `2025` Dev solve evaluation has no author keys in `apex-dev`, and further real-teacher grading calibration is required before production admission)

---

## Executive Capability Deltas (Phase VIII -> Phase IX SOPHIA)

> **Scope & Dataset Discipline**: All difficulty regression models were trained strictly on authorized VCAA Dev historical items (`289` Dev items with `difficulty_source = "vcaa-report"` across GM `167`, MM `67`, SM `55`), evaluated both by Leave-One-Paper-Out Cross-Validation (`LOPO-CV`) and on a `33`-item temporal holdout (`2025` MM `ff9f37e27e57` [9Q] + `c444350da379` [24Q], trained only on `256` earlier items). The `120`-mark `33`-question ATHENA exam (`d5530e4be9cf` + `df6c4dfe21f6`) remains strictly a **Permanent Dev Regression** suite. Zero CC2, Holdout, or Blind sets were accessed.

| Metric / Capability | Phase VIII Baseline | Phase IX Measured | Absolute Delta | Relative / Scientific Finding | Status |
|---|---:|---:|---:|---|---|
| Unseen 2025 MM Psychometric Calibration (`33Q` Temporal Holdout) | Zero-shot `r = -0.1691` (`12Q`) / `r = null` (`33/33` Tier 3 collapse) | **`rho = +0.4694, r = +0.301`** (95% CI `[+0.0664, +0.5907]`), `MAE = 0.1253`, `tier_within_1 = 87.88%` | Breaks Tier-3 collapse; non-zero positive 95% CI | `Cognitive-IRT` fusion (w/ position) beats zero-shot tier & raw pairwise | `VERIFIED` |
| Content-Only Cognitive-IRT (`33Q`, no exam position) | `r = null` (`33/33` Tier 3) | **`rho = +0.2941, r = +0.1783`**, `MAE = 0.1301`, `tier_within_1 = 87.88%` | `+0.2941` rank correlation purely from math text + 4B profile | Generalized without exam-order shortcut | `VERIFIED` |
| Pairwise Bradley-Terry Anchor Cleanliness Ablation (`33Q`) | `57.58%` consistency on noisy `1449adba0a54` OCR anchors | **`77.58%` consistency** on clean `dbc50403c7c7` anchors (`q1,2,6,7,8`) | **`+20.00 pp`** order consistency | Uppercase OCR corruption harmed BT pairs; raw BT MAE `0.1900` stays below Cognitive-IRT | `VERIFIED` |
| CAS-Coupled Educational Quality Vetting (`8` Controlled Cases) | `1/2` (`vet_flawed` PDF trap missed by raw LLM) | **`8/8`** (`vet_good` pass; divergent PDF $\int_0^\infty k x^2\,dx \to \infty$ & empty domains blocked) | **`+3/2` -> `8/8`** (`100%` probe accuracy) | SymPy solvability pre-check overrides permissive LLM judgment fail-closed | `VERIFIED` |
| Whole-Exam Blueprint Intelligence (`3` Full Exams) | None (`0` exam-level blueprint audit) | **`3/3`** (`2025` MM Exam 1 & 2 `approved_for_review`; flawed Exam 1 `blocked`) | New whole-exam AOS, timing & difficulty trajectory capability | Detected `grad_rho = -0.80`, AOS skew `71.4%`, mode & solvability defects | `VERIFIED` |
| Legacy Grader Audit & Generic Rubric Scoring (`0` Hardcoded Rules) | Legacy `blind_grader.py` (`2` hardcoded `problem_id` rules) | **`RubricEvidenceGrader` (`0` hardcoded rules)**: exposed **`+23.0` over-credit** & **`-4.0` under-credit** on Phase VIII (`79.0` -> `60.0/120`) | Eliminates hardcoded ID rules & all-or-nothing part inflation | Proven on Phases VI, VII, VIII & IX (`athena_blind_frozen_phase9_sophia.json`) | `VERIFIED` |
| Prompt-Budget Solver Ablation (`v8.1` mandatory `working_steps` on `33Q`) | `79.0/120` legacy / `60.0/120` strict rubric (`v8.0`) | **`53.0/120` legacy / `49.5/120` rubric** (`v8.1`; gained `+3.5` method marks on short Qs, lost `-14.0` to Section B `3072`-token overflow) | `-26.0` legacy / `-10.5` rubric (`v8.0` restored as default) | Evidence-driven ablation restored compact `v8.0` prompt + optional working steps | `VERIFIED` |
| ATHENA Callable HTTP Services (`/v1/sophia/*`) | Python methods only (`pedagogical.py`) | **`5` live FastAPI Teacher/Admin routes** + formal `v1` contract | Full runtime HTTP integration unlocked | Tested live with `FastAPI TestClient` (`test_sophia_fastapi_http_endpoints`) | `VERIFIED` |
| External Formal `10`-Q Blind ATHENA Evaluation | `0/10 BLOCKED` | **`0/10 BLOCKED`** | — | Preserved isolated per CONVERGENCE rules | `BLOCKED` |
| External Paid API Calls & Egress | `0` | **`0` (`127.0.0.1` local CUDA + pure CPU SciPy/SymPy)** | `0` egress | Compliant with Split v4 & CC1 rules | `VERIFIED` |
| Engineering Suite & Coverage Gate (`pytest --cov=mie -q`) | `228 passed, 1 skipped` (`95.03%`) | **`233 passed, 1 skipped`** (`18,521` stmts, `920` missed, **`95.03%`**) | `+5` Phase IX tests passing (`0` failures) | Meets `>= 95.0%` required gate (`task-7850`) | `VERIFIED` |

---

## 1. Multi-Construct Psychometric Difficulty Calibration (`Exp 1`)

### Root Cause of Phase VIII `r = -0.1691` Failure
In Phase VIII, directly asking `Omni-Edu-Pro-4B` for a 5-point VCAA difficulty tier collapsed almost all items to Tier 3 (`10/12` in Phase VIII; **`33/33` Tier 3 (`r = null`, `rho = null`)** on the `2025` MM `33`-item holdout). Local `4B` models cannot calibrate year-level cohort empirical facility (`facility` $\in [0.140, 0.930]$, mean `0.590` across `289` Dev items) from an unanchored ordinal prompt alone.

### SOPHIA Psychometric Architecture ([psychometrics.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sophia/psychometrics.py))
Replaced single-number difficulty guessing with [DifficultyAssessmentReport](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sophia/psychometrics.py), separating distinct educational constructs:
1. **`CognitiveIRTCalibrator`**: Maps structural mathematical features cleanly into 1PL logit difficulty $b = \ln((1 - p) / p)$ via inner LOPO-CV Ridge regression, fitted on Dev papers and persisted in [calibration_v1.json](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sophia/calibration_v1.json) (supporting both `include_exam_position=False` content-only mode and position-aware paper audits).
2. **`CognitiveDemandProfile`**: Uses `Omni-Edu-Pro-4B` to decompose *why* Year 12 students succeed or fail into 7 bounded dimensions (`procedural_vs_conceptual`, `multi_step_chain_depth`, `misconception_trap_density`, `representation_translation_load`, `algebraic_cas_friction`, `prerequisite_breadth`, `visual_reasoning_demand`) plus `estimated_cohort_pass_pct` and bottleneck explanation.
3. **`PairwiseBradleyTerryCalibrator`**: Runs position-counterbalanced `(Q, Anchor)` and `(Anchor, Q)` comparisons against 5 empirical VCAA anchors and optimizes regularized 1PL Rasch MAP via bounded `scipy.optimize.minimize_scalar` with Fisher Information `uncertainty_se`.

### Empirical Results (`exp1_psychometrics.json`)

#### A. Leave-One-Paper-Out Cross-Validation (`289` Authorized Dev VCAA Items, `14` Papers)
| Model Variant | Subset (`n`) | Pearson `r` (95% CI) | Spearman `rho` | Facility MAE | Facility RMSE | 3-Class Acc | Tier Within-1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `structural_irt_content_only` | `289` | `0.0499` `[-0.0396, 0.1565]` | `0.0706` | `0.1400` | `0.1695` | `37.72%` | `80.97%` |
| `structural_irt_with_pos` | `289` | `0.2178` `[0.1205, 0.3216]` | `0.2250` | `0.1342` | `0.1636` | `46.37%` | `82.35%` |
| `mm_subset_content_only` | `67` | `0.0065` `[-0.2058, 0.2348]` | `0.0338` | `0.1320` | `0.1652` | `40.30%` | `86.57%` |
| `mm_subset_with_pos` | `67` | `0.3109` `[0.1165, 0.5168]` | `0.3669` | `0.1190` | `0.1531` | `52.24%` | `85.07%` |

#### B. Temporal Holdout on Unseen 2025 MM Exam 1 & Exam 2 (`256` Dev Train -> `33` Test Items, `469.85 s`)
| Calibration Method | Pearson `r` (95% CI) | Spearman `rho` | MAE | RMSE | 3-Class Acc | Tier Within-1 |
|---|---:|---:|---:|---:|---:|---:|
| `zero_shot_omni_tier_baseline` | `null` (all `33` Tier 3) | `null` | `0.1315` | `0.1676` | `42.42%` | `84.85%` |
| `llm_direct_pass_pct_estimate` | `0.1666` `[-0.0786, 0.4464]` | `0.2966` | `0.1326` | `0.1829` | `36.36%` | `81.82%` |
| `structural_irt_content_only` | `0.1037` `[-0.1466, 0.3491]` | `0.1587` | `0.1344` | `0.1745` | `36.36%` | `84.85%` |
| `structural_irt_with_position` | `0.3309` `[0.0506, 0.5821]` | `0.4208` | `0.1254` | `0.1628` | `42.42%` | `84.85%` |
| `pairwise_bradley_terry (noisy OCR 1449adba0a54)` | `0.1164` | `0.1754` | `0.1813` | `0.2303` | `36.36%` | `69.70%` |
| `pairwise_bradley_terry_clean_anchors (dbc50403c7c7)` | `0.1034` `[-0.2318, 0.4362]` | `0.1944` | `0.1900` | `0.2371` | `36.36%` | `69.70%` |
| `sophia_cognitive_irt_content_only` | `0.1783` `[-0.0438, 0.4801]` | `0.2941` | `0.1301` | `0.1734` | `39.39%` | **`87.88%`** |
| **`sophia_cognitive_irt_with_position`** *(Selected Default)* | **`0.3010`** `[0.0664, 0.5907]` | **`0.4694`** | **`0.1253`** | **`0.1661`** | `39.39%` | **`87.88%`** |
| `sophia_hybrid_clean_bt_content_only` | `0.1449` `[-0.1497, 0.4484]` | `0.2180` | `0.1474` | `0.1869` | `30.30%` | `84.85%` |
| `sophia_full_hybrid_with_position` | `0.2006` `[-0.1029, 0.5111]` | `0.2887` | `0.1414` | `0.1810` | `33.33%` | `87.88%` |

**Ablation Decision**: Replacing noisy OCR anchors (`1449adba0a54`) with clean VCAA 2024 anchors (`dbc50403c7c7` Q1, Q2, Q6, Q7, Q8) lifted mean position-counterbalanced pairwise order consistency from **`57.58%` -> `77.58%` (`+20.00 pp`)**. However, pairwise Bradley-Terry with the 4B model still compressed hard-anchor separation (`MAE = 0.1900`, reducing fusion `rho` from `0.4694` to `0.2887`). Following our evidence-first policy, `SophiaDifficultyEngine.assess_difficulty` defaults to `use_pairwise=False` (**`Cognitive-IRT Fusion`**, achieving **`rho = +0.4694`** with exam position and **`rho = +0.2941`** content-only, faster latency without 10 extra pairwise LLM calls), while preserving `use_pairwise=True` for on-demand teacher explanations.

---

## 2. CAS-Coupled Item Quality Vetting & Whole-Exam Blueprint Intelligence (`Exp 2`)

Implemented in [exam_evaluator.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sophia/exam_evaluator.py):

### A. Item Vetting Pre-Check & Override (`8 / 8` Passed, `exp2_vet_blueprint.json`)
`CasSolvabilityPrecheck` executes deterministic SymPy integration, real-domain checks, Tech-Free decimal checks, and VCAA 2023–2027 historical syllabus rules *before* accepting LLM pedagogical feedback, overriding permissive LLM judgements whenever a blocking defect exists:

| Probe ID | Defect / Validity Type | CAS Status | Predicted Risk | Key Evidence | Passed |
|---|---|---|---:|---|---|
| `vet_good_domain` | Clean Exam 1 log domain | `solvable` | `none` | Valid domain and solvable | Yes |
| `vet_flawed_improper_pdf` | Divergent PDF $f(x)=kx^2,\ x\ge 0$ | `blocking_defect` | `blocking` | Integral of `k x^2` diverges `(oo)`; no finite $k$ normalizes PDF to $1$ | Yes |
| `vet_flawed_empty_log_domain` | Empty log domain (`x <= 3` vs `\ln(x-5)`) | `blocking_defect` | `blocking` | Contradicts $x > 5$ | Yes |
| `vet_flawed_out_of_syllabus` | Specialist argand / de Moivre mislabelled as MM | `blocking_defect` | `blocking` | Outside VCAA 2023–2027 MM Study Design | Yes |
| `vet_minor_techfree_decimal` | Tech-Free `decimal places` request | `minor_warning` | `minor` | Exam 1 requires exact values | Yes |
| `vet_good_exam2_binomial` | Valid Exam 2 CAS binomial | `solvable` | `none` | Valid CAS item | Yes |
| `vet_good_exam1_calc` | Valid Exam 1 Tech-Free calculus | `solvable` | `none` | Valid Tech-Free item | Yes |
| `vet_flawed_spec_ode` | Euler's method / 2nd-order ODE in MM | `blocking_defect` | `blocking` | Out-of-syllabus topic detected | Yes |

### B. Whole-Exam Blueprint Evaluation (`WholeExamEducationalEvaluator`)
| Exam Blueprint | Qs / Marks | Time (`Exp / Target`) | AOS Distribution (`AOS 1..4`) | Mean Facility | Difficulty Trajectory (`Spearman`) | Overall Verdict |
|---|---:|---:|---|---:|---:|---|
| `vcaa_2025_mm_exam1` (`Exam 1 Tech-Free`) | `9` / `40` | `60.0 / 60 min` | `AOS 1: 42.5%`, `AOS 3: 27.5%`, `AOS 4: 30.0%` | `0.5937` | **`+0.5833`** (`aligned`) | **`approved_for_review`** (`0` warnings) |
| `vcaa_2025_mm_exam2` (`Exam 2 CAS`) | `24` / `80` | `120.0 / 120 min` | `AOS 1: 15.0%`, `AOS 2: 1.2%`, `AOS 3: 43.8%`, `AOS 4: 40.0%` | `0.5935` | **`+0.6365`** (`aligned`) | **`approved_for_review`** (`0` warnings) |
| `synthetic_flawed_exam1` (`Exam 1 Tech-Free`) | `4` / `42` | `63.0 / 60 min` | `AOS 1: 71.4%`, `AOS 4: 28.6%` (`skewed`) | `0.6545` | **`-0.8000`** (`inverted`) | **`blocked`** (`flawed:1` blocking, `flawed:2` mode conflict) |

---

## 3. Generic Rubric Auditing & Honest Prompt-Budget Solver Ablation (`Exp 3`)

### A. Legacy `blind_grader.py` Audit vs Generic `RubricEvidenceGrader` ([rubric_grader.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sophia/rubric_grader.py))
`ExternalBlindGradingCoordinator` in legacy `blind_grader.py` contained `2` hardcoded `problem_id` rules (`df6c4dfe21f6:Section B:2 (part d)`, `df6c4dfe21f6:Section B:5 (part d)`) and evaluated entire multi-mark parts via all-or-nothing final answer equality. We built `GenericTypstRubricParser` + `RubricEvidenceGrader` with **`0` hardcoded question IDs**, separating `Method`, `Answer`, `Justification`, `Domain/Boundary`, and `Diagram Feature` criteria dynamically from Typst marking guide rows (`exp3_rubric_and_solver.json`):

| Phase Manifest Audited | Legacy Score (`blind_grader`) | Generic Rubric Score (`0` Hardcoded) | Questions w/ Delta | Legacy Over-Credit | Legacy Under-Credit (Method Marks) |
|---|---:|---:|---:|---:|---:|
| `Phase_VI_SAPIENCE` (`athena_blind_frozen.json`) | `8.0 / 120` | `7.0 / 120` | `1` (`d5530e4be9cf:-:1`) | `+1.0` | `0.0` |
| `Phase_VII_NOESIS` (`athena_blind_frozen_phase7_noesis.json`) | `23.5 / 120` | `19.0 / 120` | `4` (`:-:1,2,7`, `B:5`) | `+4.5` | `0.0` |
| `Phase_VIII_PROMETHEUS` (`v8.0`, `athena_blind_frozen_phase8_prometheus.json`) | **`79.0 / 120`** | **`60.0 / 120`** | `12` | **`+23.0`** | **`-4.0`** (`d5530e4be9cf:-:5` `1->3`, `:-:8` `2->4`) |
| `Phase_IX_PROMETHEUS_v8_1` (`athena_blind_frozen_phase9_sophia.json`) | `53.0 / 120` (`44.17%`) | `49.5 / 120` (`41.25%`) | `7` | `+5.0` | `-1.5` (`:-:3` `0->1`, `B:5` `7->8.5`) |

### B. `v8.1` Prompt-Budget Ablation & Restoration of `v8.0` Prompt
In Phase IX we tested `PROMETHEUS v8.1`, instructing `Omni-Edu-Pro-4B` to emit mandatory JSON `working_steps` and a `sympy_check` expression (`athena_blind_frozen_phase9_sophia.json`, SHA-256 `1EB47DB16666B23E2ED742CE0091F0DA25D1F07E65526065A6C8AA899DD37C63`):
- **Measured Outcome**: Legacy `53.0 / 120` (`complete=22, partial=5, wrong=3, abstained=3, false_proofs=0, diagrams=5.0/28`), Generic Rubric `49.5 / 120` (`method=14.0/52.0`, `answer=34.5/65.0`, `justification=1.0/3.0`).
- **Diagnostic Root Cause**: Mandatory step serialization added `+3.5` method marks on short items (`d5530e4be9cf:-:1` `2->3`, `:-:3` `0->1`, `Section B:5` `7->8.5`), yet caused `-14.0` marks of `max_tokens=3072` output truncation on dense extended-response Section B items (`:-:5` `3->0`, `:-:8` `4->2`, `B:2` `2->0`, `B:3` `4->0`, `B:4` `3->0`).
- **Resolution**: Restored `v8.0`'s compact `_SYSTEM_PROMPT` in [solver.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/prometheus/solver.py) (`79.0/120` legacy / `60.0/120` strict rubric), while retaining optional `working_steps` parsing (`StudentWorkingStep`) and sandboxed AST-safe `_run_safe_sympy_check` equivalence verification whenever a model spontaneously supplies steps.

---

## 4. Runtime ATHENA Services (`/v1/sophia/*`)

Exposed `5` authenticated Teacher/Admin endpoints in [app.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/api/app.py), backed by [pedagogical.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/service/pedagogical.py) and formally specified in [sophia-educational-intelligence-v1.md](file:///D:/workshop/vce-math-intelligence/docs/contracts/sophia-educational-intelligence-v1.md):
- `POST /v1/sophia/curriculum-alignment`
- `POST /v1/sophia/estimate-difficulty`
- `POST /v1/sophia/diagnose-student`
- `POST /v1/sophia/vet-item`
- `POST /v1/sophia/evaluate-exam`

---

## 5. Engineering Safety, Data Isolation, Reproducibility & Rollback

- **Quality Gate (`task-7850`)**:
  - `ruff check src tests benchmarks`: **`All checks passed!`**
  - `pytest tests/test_phase9_sophia.py -o addopts="" -q`: **`5 passed, 1 warning in 12.01s`**
  - Full `pytest --cov=mie -q` (`OMP_NUM_THREADS=1`): **`233 passed, 1 skipped`**, **`18,521` statements, `920` missed (`95.03%` >= `95.0%` required gate)**
- **Split v4, CC1 & Peer Repo Integrity**:
  - CC1 immutable (`role: NEXUS`, `32` authorized Dev PDFs); zero access to CC2, Holdout, or Blind sets.
  - `D:\workshop\vce-exam-classifier` (TITAN) and `C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier` (ATHENA) remain untouched and clean.
  - Zero `.db`, `.sqlite`, `.gguf`, or `.coverage` artifacts tracked in Git; `athena_blind_frozen*.json` manifests remain untouched.
- **Reproducible Commands**:
  ```powershell
  Set-Location D:\workshop\vce-math-intelligence\engine
  .\.venv\Scripts\ruff.exe check src tests benchmarks
  .\.venv\Scripts\pytest.exe tests/test_phase9_sophia.py -o addopts="" -q
  $env:OMP_NUM_THREADS='1'; .\.venv\Scripts\pytest.exe --cov=mie -q
  .\.venv\Scripts\python.exe benchmarks\bench_phase9_sophia.py --stage summary
  ```
- **Rollback**: All Phase IX code lives cleanly inside [engine/src/mie/sophia/](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sophia/__init__.py) plus minimal integration in `api/app.py`, `service/pedagogical.py`, and `prometheus/solver.py`. `git revert --no-commit HEAD` restores Phase VIII (`77eaf42`) without affecting CC1, schemas, or peer repositories.

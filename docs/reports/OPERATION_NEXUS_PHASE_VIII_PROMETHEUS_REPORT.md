# Operation NEXUS — Phase VIII: PROMETHEUS Report
**Educational Foundation Intelligence, Local Multimodal Neuro-Symbolic Reasoning & Real VCE Exam Breakthrough**

- **Date**: 2026-12-16
- **Engine / Branch**: `vce-math-intelligence` (`feature/mathematical-intelligence-engine`)
- **Pre-Phase-VIII Base Commit**: `44f528820dbfe4952cdf40e8e6ccacfa7fb61159` (`Phase VII NOESIS`)
- **Architecture Decision**: [ADR-017-prometheus-neuro-symbolic-educational-foundation-intelligence.md](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-017-prometheus-neuro-symbolic-educational-foundation-intelligence.md)
- **Production Status**: **HOLD** (research & local evaluation candidate; formal `0/10` ATHENA blind grading remains `BLOCKED`, `2025` unexposed dev keys are absent in `apex-dev`, and zero-shot psychometric difficulty calibration requires calibration before production deployment)

---

## Executive Capability Deltas (Baseline -> Phase VIII PROMETHEUS)

> **Scope Distinction**: The `120`-mark `33`-question ATHENA exam (`d5530e4be9cf` Exam 1 + `df6c4dfe21f6` Exam 2) is strictly classified as **Permanent Dev Regression** (unified Typst rubric scoring). It is kept strictly separate from the formal `0/10` `BLOCKED` challenge and is never presented as an unseen blind test.

| Metric / Capability | Previous Baseline | Phase VIII Measured | Absolute Delta | Relative / Multiplier | Status |
|---|---|---:|---:|---:|---|
| 120-Mark VCE Permanent Dev Exam (Unified Grader) | `8.0/120` (SAPIENCE) / `23.5/120` (NOESIS) | **`79.0/120` (`65.83%`)** | `+71.0` vs SAPIENCE / `+55.5` vs NOESIS | `9.88x` SAPIENCE / `3.36x` NOESIS (`+54.9%` vs Raw `51.0`) | `VERIFIED` (Perm Dev Reg) |
| Complete-Correct / Partial / Wrong / Abstained (`33Q`) | SAPIENCE `6/1/1/25`; NOESIS `11/3/1/18` | **`23 / 8 / 1 / 1`** | `+12` complete vs NOESIS, `-17` abstained | `31/33` full/partial credit (`93.9%`) | `VERIFIED` |
| Diagram-Dependent Questions (`4Q`, `28` Marks) | `0.0/28` (`0/4` SAPIENCE & NOESIS) | **`14.0/28` (`3/4` w/ credit)** | `+14.0` marks (`+50.0 pp`) | Unlocked `Sec A:20`, `Sec B:1`, `Sec B:3` | `VERIFIED` (`d5530e4be9cf:-:3` `0/5`) |
| False Proof Rate on 120-Mark Exam | NOESIS `1`; Raw Omni-Edu `2` (`A:14`, `A:20`) | **`0` (`0` missed goal tags)** | `-1` vs NOESIS; `-2` vs Raw Omni-Edu | Zero false-proof hallucinations | `VERIFIED` |
| Unexposed 2025 VCAA Dev Solve Coverage (`19Q` Total) | NOESIS `3/19` (`2` solved, `1` partial, `16` abst) | **`15/19` (`13` solved, `2` partial, `4` abst; `34` parts)** | `+12/19` (`+63.16 pp`) | `5.0x` question coverage | `PARTIAL` (no author keys in `apex-dev`) |
| VCE Misconception Diagnosis (`4` Structured Cases) | OpenMath-Nemotron `1/4` (`0` method marks) | **`Omni-Edu-Pro-4B 4/4` (`M`/`A` + Socratic)** | `+3/4` (`+75.0 pp`) | `4.0x` diagnostic accuracy | `VERIFIED` (`exp3`) |
| VCAA Exam Paper (Exam 1 vs 2) & AOS Classification (`12Q`) | OpenMath `0/12` paper, `6/12` AOS | **Omni-Edu `7/12` paper, `9/12` keyword (`10/12` semantic)** | `+7/12` paper, `+3/12` AOS | Outperforms math-only baseline | `VERIFIED` |
| Zero-Shot Difficulty Tier vs VCAA Cohort `facility` (`12Q`) | Uncalibrated heuristic | **`r = -0.1691` (clustered at Tier 3)** | Negative finding confirmed | Zero-shot LLM tier does NOT track `facility` | `FAILED` (needs calibration) |
| ATHENA Question Quality Vetting (`2` Controlled Probes) | OpenMath `1/2` (missed improper PDF) | **`1/2` (`vet_good` pass; `vet_flawed` miss)** | `0` net improvement | Missed $\int_0^\infty k x^2\,dx$ divergence trap | `PARTIAL` |
| External Formal `10`-Q Blind ATHENA Evaluation | `0/10 BLOCKED` | **`0/10 BLOCKED`** | — | Awaiting formal external grading coordination | `BLOCKED` |
| External Paid API Calls & Egress (`network_connect_calls`) | `0` | **`0` (`33/33` loopback-only attested)** | `0` egress | All models local `127.0.0.1` CUDA | `VERIFIED` |
| Engineering Suite & Coverage Gate (`pytest --cov=mie -q`) | `95.08%` | **`95.03%` (`228` passed, `1` skipped; `17,616` stmts, `876` miss)** | Zero test failures (`10/10` Phase VIII) | Meets `>=95.0%` gate | `VERIFIED` |

---

## 1. Local Open-Model Acquisition, Licensing & CUDA Hardware Benchmarks (`Exp 4`)

All foundation models were acquired cleanly via HuggingFace GGUF quantized distributions, verified by exact byte size and SHA-256 checksum inside gitignored `engine/tmp-models/manifest.json`, and executed locally on **RTX 3070 Laptop GPU (`8,192 MiB` VRAM, Driver `616.92`, CUDA UMD `13.4`)** using **`ggml-org/llama.cpp` Windows CUDA build `b13358`** (`llama-server.exe 1.1.1-dev`) bound strictly to `127.0.0.1`.

| Model Key | HF Repo & Quantized Artifact | License | File Size (Bytes) | Load Latency | Load VRAM (`used / free` MiB) | Text Decode (`tok/s`) | Vision Smoke |
|---|---|---|---:|---:|---:|---:|---|
| `omni-edu-pro-4b` | `OpenDCAI/Omni-Edu-Pro-4B-GGUF` (`OmniEdu-Pro-4B-Q4_K_M.gguf` + `mmproj-OmniEdu-Pro-4B-F16.gguf`) | `apache-2.0` | `2,708,804,896` + `672,423,776` | `7.51 s` | `7,718 / 301` | `42.95 tok/s` | **`12.79 s`** on Q3 PNG |
| `qwen3-4b-thinking-2507` | `unsloth/Qwen3-4B-Thinking-2507-GGUF` (`Qwen3-4B-Thinking-2507-Q4_K_M.gguf`) | `apache-2.0` | `2,497,281,152` | `3.16 s` | `7,450 / 569` | `46.87 tok/s` | N/A (text-only) |
| `openmath-nemotron-1.5b` | `bartowski/nvidia_OpenMath-Nemotron-1.5B-GGUF` (`nvidia_OpenMath-Nemotron-1.5B-Q4_K_M.gguf`) | `cc-by-4.0` | `986,046,976` | `2.11 s` | `5,298 / 2,721` | `120.69 tok/s` | N/A (text-only) |

All three licenses (`Apache-2.0`, `CC-BY-4.0`) are commercially permissive. Subprocess management in [runtime.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/prometheus/runtime.py) redirects server streams to temp log files (fixing a 64 KB Windows `stdout=subprocess.PIPE` shader-init deadlock) with `startup_timeout_s=90.0`.

---

## 2. Six-Way Competition on 120-Mark VCE Permanent Dev Regression (`Exp 1`)

All six systems were evaluated under the identical answer-isolated protocol (`BlindSolveRequest`), scored by [ExternalBlindGradingCoordinator](file:///D:/workshop/vce-math-intelligence/engine/src/mie/service/blind_grader.py) against Typst author keys (`d5530e4be9cf` + `df6c4dfe21f6`), totaling **`120` marks across `33` questions** (`Phase VIII` unified mark-weighted rubric):

| Competing Architecture | Total Marks | Score % | Complete | Partial | Wrong | Abstained | False Proofs | Missed Goal | Diagrams (`28`m, `4Q`) | Manifest SHA-256 Prefix |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Phase VI `SAPIENCE` Baseline | `8.0 / 120` | `6.67%` | `6` | `1` | `1` | `25` | `0` | `2` | `0.0 / 28` (`0/4`) | `CA7B6D9B2A62E432` |
| Phase VII `NOESIS` Baseline | `23.5 / 120` | `19.58%` | `11` | `3` | `1` | `18` | `1` | `4` | `0.0 / 28` (`0/4`) | `92B1B8113C483C6B` |
| Raw `OpenMath-Nemotron-1.5B` | `12.0 / 120` | `10.00%` | `12` | `0` | `1` | `20` | `0` | `0` | `0.0 / 28` (`0/4`) | `31E5005EC57CADA0` |
| Raw `Qwen3-4B-Thinking-2507` | `21.0 / 120` | `17.50%` | `17` | `0` | `0` | `16` | `0` | `0` | `0.0 / 28` (`0/4`) | `504430EE0ECFA9CB` |
| Raw `Omni-Edu-Pro-4B (+Vision)` | `51.0 / 120` | `42.50%` | `19` | `6` | `4` | `4` | `2` | `0` | `5.0 / 28` (`2/4`) | `FBA5BF9D5AE2B0E6` |
| **PROMETHEUS Neuro-Symbolic** | **`79.0 / 120`** | **`65.83%`** | **`23`** | **`8`** | **`1`** | **`1`** | **`0`** | **`0`** | **`14.0 / 28` (`3/4`)** | `0A447C5A0E030302` |

### Key Analytical Findings from `Exp 1`
1. **Why Neuro-Symbolic Fusion Outperforms Raw LLMs by `+28.0` Marks (`51.0 -> 79.0`)**:
   - Raw math-only models (`OpenMath-Nemotron-1.5B` `12/120`, `Qwen3-4B-Thinking-2507` `21/120`) excel on self-contained multiple-choice algebra (`Qwen3` solved `17/19` valid MC items with `0` wrong!), yet abstain on `100%` of figures (`0.0/28`) and fail multi-part extended-response JSON formatting (`Section B: 0/60`).
   - Raw `Omni-Edu-Pro-4B (+Vision)` unlocks multi-part text and diagrams (`51.0/120`), yet emitted **2 false proofs** (`df6c4dfe21f6:Section A:14`, `df6c4dfe21f6:Section A:20` marked `certified_exact_proof` on wrong choices `B!=E` and `A!=C`), wrote long prose in `Section B:1` (`3/10`) that failed symbolic equivalence extraction, and suffered JSON/budget exhaustion on `d5530e4be9cf:-:5` (`0/6`).
   - Adding PROMETHEUS Stage-1 LaTeX-JSON sanitization + thinking-budget wrap-up + Stage-2 SymPy/`NOESIS` verification + Stage-3 self-correction raised Section A to **`19/20`** (`1` honest fail-closed abstention on `Section A:1` where `formula_evidence_clean=False`), recovered **`Section B:1` (`3/10 -> 7/10`), `Section B:3` (`2/12 -> 6/12`), `Section B:5` (`2/14 -> 11/14`)**, `d5530e4be9cf:-:7` (`5/5` certified exact proof), and drove **`false_proof_tags` to `0`**.
2. **Diagram Questions Breakdown (`14.0/28` marks, `3/4` with credit)**:
   - `df6c4dfe21f6:Section A:20` (**`1.0/1`**, `mc_match:C`): Solved accurately via multimodal PNG crop; Raw Omni-Edu missed (`A`), symbolic baselines abstained (`0/1`).
   - `df6c4dfe21f6:Section B:1` (**`7.0/10`**, `partial_correct`): Correctly recovered parabola equation `a` (`y=4-x^2/4`), area rule `b` (`A(x)=4x-x^3/4`, `0<x<4`), and numerical comparison `d` (`6`); part `c` failed strict key check because output omitted `m` simplification text vs raw `'4/sqrt(3)'`/`'8/3'` formatting (`Width: \frac{4}{\sqrt{3}} \text{ m}`).
   - `df6c4dfe21f6:Section B:3` (**`6.0/12`**, `partial_correct`): Correctly solved velocity roots `a` and position comparison `e`; missed signed displacements `b`, total distance `c` (`4` vs `7/2`), and position range `d` (`[-0.5, 0.5]` vs `[-3/2, 0]`) from reading the piecewise velocity-time graph coordinates.
   - `d5530e4be9cf:-:3` (**`0.0/5`**, `complete_incorrect`): Sketch description in prose failed strict coordinate list rubric in part `a`, and part `b` gave `x = pi/6, 5pi/6` (omitting `sin(x)=1/2` intermediate / missing period domain details expected by key).
3. **Remaining Non-Diagram Failure Modes (`41/120` Lost Marks)**:
   - `df6c4dfe21f6:Section A:1` (`0/1` `abstained`): Deliberate fail-closed guard (`Abstained fail-closed: upstream formula evidence marked unclean`).
   - `df6c4dfe21f6:Section B:2` (`4.0/13`): Multi-stage conditional probability tree (`d`, `e`, `f` parameter inequalities `3/8 < q <= 1`, `1/5 r + 3/10 (1-r)`).
   - `df6c4dfe21f6:Section B:4` (`7.0/11`): Ferris wheel `2sin`/`-12cos` time-interval reading (`a` verbosity, `e` `H(2.5)` vs `H(4)` reasoning).
   - `d5530e4be9cf:-:5`, `:-:6c`, `:-:8a/c` (`7/17`): Particle reversal count, parameter multiplicity `c` / `h`, and boundary value omission (`m > 7/4` missed `m = 4` equality edge).
4. **Verified Isolation & Latency**:
   - `_RuntimeIsolationMonitor` audit across all `33/33` PROMETHEUS solves: **`isolation_breaches = 0`**, **`external_network_connect_calls = 0`**, **`forbidden_file_accesses = 0`**.
   - Wall latency: **`mean = 18.14 s`**, **`p95 = 46.75 s`**, total 33-Q exam **`598.63 s`** (`~10.0 min` for a 180-min double VCE exam), **`peak_vram_mib = 5,452 MiB`** during inference.

---

## 3. Unexposed 2025 VCAA Dev Generalization (`Exp 2`)

Evaluated `PROMETHEUS` vs `NOESIS` on **`19` unexposed 2025 VCAA Mathematical Methods Dev questions** (`ff9f37e27e57` 2025 Exam 1 `9Q` + `c444350da379` 2025 Exam 2 slice `10Q` = `6` Section A MC + `4` Section B extended response; note the raw JSON metadata string `"papers"` displays `"11Q"` while `total_questions` and actual slice elements are `19`):

- **`NOESIS` Baseline**: `2` `solved_verified`, `1` `partial_solved`, **`16` `abstained`** (`3/19` = **`15.79%`** attempted coverage; `0/7` on figure questions).
- **`PROMETHEUS`**: **`13` `solved_verified`**, **`2` `partial_solved`**, **`4` `abstained`** (**`15/19`** = **`78.95%`** coverage, **`5.0x`** expansion), **`34` solved sub-parts**, **`2` SymPy-certified** (`ff9f37e27e57:-:1a`, `ff9f37e27e57:-:2`).
  - Multimodal vision unlocked `ff9f37e27e57:-:3` (`3` parts), `ff9f37e27e57:-:4` (`1` partial), `ff9f37e27e57:-:7` (`5` partial parts), `c444350da379:Section A:3` (option `B`), and `c444350da379:Section B:2` (`10` parts solved).
  - Honestly abstained on `ff9f37e27e57:-:9` and `c444350da379:Section B:{1,3,4}` rather than fabricating outputs when complex multi-diagram reasoning timed out or could not emit consistent JSON.
  - **Verification Limit**: Author marking keys are NOT present in `apex-dev` for these 2025 papers; therefore `Exp 2` proves **`5.0x` generalization of structural/multimodal solving coverage and abstention**, NOT external marking-key accuracy.

---

## 4. VCE Educational & Pedagogical Intelligence (`Exp 3`)

Implemented in [educator.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/prometheus/educator.py) (`VceEducationalIntelligence`) and exposed as three Pydantic-validated methods on [PedagogicalMathService](file:///D:/workshop/vce-math-intelligence/engine/src/mie/service/pedagogical.py) (`analyze_curriculum_alignment`, `diagnose_student_work`, `review_pedagogical_quality`; HTTP FastAPI routes remain Endpoints 1–9 pending router exposure):

| Educational Capability Probe | `OpenMath-Nemotron-1.5B` | `Omni-Edu-Pro-4B` | Detailed Observations (`exp3_educational_eval.json`) |
|---|---:|---:|---|
| VCAA Exam Paper Suitability (Exam 1 Tech-Free vs Exam 2 CAS, `12Q`) | `0/12` (always predicted `"Both"`) | **`7/12`** | Correctly discriminated Tech-Free vs CAS features (`2.3–2.9 s/item`) |
| VCAA Area of Study Alignment (`12Q` real 2023/2024 items) | `6/12` (always predicted `AOS 3`) | **`9/12` strict / `10/12` semantic** | `dbc50403c7c7:-:6` predicted `AOS 4: Data analysis...` against `Statistics` (keyword check missed `stats` substring) |
| Student Misconception Diagnosis (`4` VCE `M`/`A`/Socratic cases) | `1/4` (`0` method marks, empty hints) | **`4/4`** | Exact categories (`chain_rule_omission`, `log_domain_error`, `conditional_denom_error`, `arithmetic_slip`), `M` vs `A` marks (`M1, A0` on `diag_log`, `M2, A0` on `diag_arith`), targeted Socratic questions |
| ATHENA Pedagogical Quality Vetting (`2` probes) | `1/2` | **`1/2`** (`PARTIAL`) | Caught `vet_good` (`4/5`), failed to catch improper PDF normalization $\int_0^\infty kx^2 dx \to \infty$ in `vet_flawed` without invoking CAS solvability oracle |
| Difficulty Tier vs Cohort Psychometric `facility` (`12Q`) | `None` (constant Tier 3) | **`r = -0.1691`** (`FAILED`) | Zero-shot `Omni-Edu-Pro-4B` predicted Tier 3 on `10/12` items (even `facility = 0.81` vs `0.27`); psychometric calibration using regression/historical IRT features is mandatory |

---

## 5. Engineering Safety, Data Isolation, Reproducibility & Rollback

- **Quality Gate (`task-7480`)**:
  - `ruff check src tests benchmarks`: **`All checks passed!`**
  - `pytest tests/test_phase8_prometheus.py -o addopts="" -q`: **`10 passed in 16.92s`**
  - Full `pytest --cov=mie -q` (`OMP_NUM_THREADS=1`): **`228 passed, 1 skipped`**, **`17,616` statements, `876` missed (`95.03%` >= `95.0%` required gate)**
- **Split v4 & Peer Repo Integrity**:
  - CC1 corpus checked via `vce-corpus.cmd NEXUS status`; Holdout and Blind sets untouched.
  - `D:\workshop\vce-exam-classifier` (TITAN) and `C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier` (ATHENA) confirmed clean (`git status -s` empty).
  - Zero `.db` / `.sqlite` or `.coverage` build artifacts tracked; GGUFs and JSON checkpoints reside solely inside gitignored `engine/tmp-models/` and `engine/tmp-bench/`.
- **Reproducible Commands**:
  ```powershell
  Set-Location D:\workshop\vce-math-intelligence\engine
  .\.venv\Scripts\ruff.exe check src tests benchmarks
  .\.venv\Scripts\pytest.exe tests/test_phase8_prometheus.py -o addopts="" -q
  $env:OMP_NUM_THREADS='1'; .\.venv\Scripts\pytest.exe --cov=mie -q
  .\.venv\Scripts\python.exe benchmarks\bench_phase8_prometheus.py --stage summary
  ```
- **Rollback**: All Phase VIII code is modular under [engine/src/mie/prometheus/](file:///D:/workshop/vce-math-intelligence/engine/src/mie/prometheus/__init__.py) plus minimal extensions in `blind_coordinator.py`, `blind_grader.py`, `pedagogical.py`, and `noesis/{compiler,planner}.py`. Running `git revert --no-commit HEAD` restores Phase VII (`44f5288`) without touching CC1, schemas, or peer repositories.

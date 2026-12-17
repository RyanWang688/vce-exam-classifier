# Operation NEXUS — Phase X: PEDAGOGY FRONTIER Report
**Multi-Model Open-Source Competition, Position-Free Intrinsic Difficulty, 10-Dimension Teacher Vetting & Real ATHENA Closed-Loop Workshop**

- **Date**: 2026-12-17
- **Engine / Branch**: `vce-math-intelligence` (`feature/mathematical-intelligence-engine`)
- **Pre-Phase-X Base Commit**: `a81f288f015a280cd860829d026a4609842852fa` (`Phase IX SOPHIA`)
- **Architecture Decision**: [ADR-019-pedagogy-frontier-intrinsic-difficulty-and-closed-loop.md](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-019-pedagogy-frontier-intrinsic-difficulty-and-closed-loop.md)
- **Classroom Deliverables**:
  - [01_vce_mathematical_methods_exam.md](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/01_vce_mathematical_methods_exam.md) ([HTML](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/01_vce_mathematical_methods_exam.html))
  - [02_vce_specialist_mathematics_exam.md](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/02_vce_specialist_mathematics_exam.md) ([HTML](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/02_vce_specialist_mathematics_exam.html))
  - [03_k12_year7_to_10_practice_pack.md](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/03_k12_year7_to_10_practice_pack.md) ([HTML](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/03_k12_year7_to_10_practice_pack.html))
- **Production Status**: **HOLD** (research & local evaluation candidate; formal `0/10` ATHENA blind grading remains `BLOCKED`, and independent practicing-teacher classroom validation is required prior to production admission)

---

## Executive Capability Deltas (Phase IX -> Phase X PEDAGOGY FRONTIER)

> **Dataset & Holdout Rigor**: All difficulty regressors were trained strictly on `189` Dev 2023–2024 VCAA items (`9` papers: `GM 109`, `MM 34`, `SM 46`) and evaluated on a newly frozen **`100`-item 2025 independent holdout** (`5` papers: **`67` fresh non-MM items [`58` GM + `9` SM]** + `33` MM items, [frozen_2025_100q_split.json](file:///D:/workshop/vce-math-intelligence/engine/tmp-bench/frontier_checkpoints/frozen_2025_100q_split.json)). No exam position index was visible to any intrinsic difficulty predictor (`max_prediction_shift = 0.0`). Zero CC2, Holdout, or Blind sets were accessed.

| Metric / Capability | Phase IX Baseline | Phase X Measured | Delta / Scientific Finding | Status |
|---|---:|---:|---|---|
| Unseen `100Q` 2025 Intrinsic Difficulty (Zero Position) | `r = 0.2205, rho = 0.2673` (structural content-only) | **`r = +0.4173, rho = +0.4745`** (`frontier_ensemble_qwen3-8b`, 95% CI `[+0.2819, +0.5471]`, `MAE = 0.1255`, `tier_w1 = 88.0%`) | **`+0.1968` `r`, `+0.2072` `rho`, `+15.0 pp` 3-class acc** (`33% -> 48%`); beats `position_only_baseline` (`r = 0.3419, rho = 0.3390`) without position | `VERIFIED` |
| Pure Dense Embedding IRT (`0` LLM calls, `Qwen3-Embedding-0.6B`) | `r = 0.2205` (content linear) | **`r = +0.3972, rho = +0.4706`** (`All 100`) / **`r = +0.5003, rho = +0.5287`** (`Fresh 67 GM+SM`, 95% CI `[+0.3534, +0.6489]`) | Strong `1024`-dim neural math representation at `~15 ms/item` | `VERIFIED` |
| 10-Seed Position-Randomization Control Test (`100Q`) | Depended on `pos_fraction` (`0.2941 -> 0.4694`) | **`position_only`: `r = 0.3419 -> -0.0034` (`max_shift=0.1950`); `frontier`: `delta_r = 0.0000` (`max_shift = 0.0`)** | Proves zero circular exam-order reliance | `VERIFIED` |
| Thinking vs Computational Burden Decomposition (`qwen3-8b`) | Unseparated single scalar | `thinking_burden`: **`rho = +0.2771`** vs `computational_burden`: `rho = +0.1815` | Conceptual thinking correlates `1.53x` higher with difficulty | `VERIFIED` |
| Teacher-Grade 10-Dim Pedagogy Competition (`20Q`) | Pure LLM missed valid-but-flawed traps | **`qwen3-8b_frontier_hybrid`: `100%` verdict (`20/20`), `100%` trap rejection (`8/8`)** vs ALL pure LLMs (`55%` / `0–12.5%`) | Proves `math_valid != pedagogically_acceptable` | `VERIFIED` |
| Closed-Loop ATHENA <-> NEXUS Workshop (`11` Multi-Track Items) | Single-pass static vetting only | **`2/11 -> 11/11` (`100%`) publishable** across VCE MM (`0/4 -> 4/4`), Specialist (`1/3 -> 3/3`), K–12 (`1/4 -> 4/4`) | 3 printable Student+Teacher `.md`/`.html` packs delivered | `VERIFIED` |
| Cross-Subject Zero-Shot Transfer (`2 -> 1` subject) | Untested | `GM r=-0.0305`, `MM rho=+0.0733`, `SM rho=+0.1203` | Negative finding: within-subject IRT anchors remain necessary | `PARTIAL` |
| Formal `10`-Q Blind ATHENA Evaluation & External APIs | `0/10 BLOCKED`, `0` paid APIs | **`0/10 BLOCKED`, `0` external API calls (`127.0.0.1` only)** | Preserved isolated per CONVERGENCE rules | `BLOCKED` / `VERIFIED` |
| Engineering Suite & Coverage Gate (`pytest --cov=mie -q`) | `233 passed, 1 skipped` (`95.03%`) | **`238 passed, 1 skipped`** (`19,244` stmts, `952` missed, **`95.05%`**) | `+5` Phase X tests (`10/10` Phase IX+X pass, `task-8238`) | `VERIFIED` |

---

## 1. Open-Source Model Acquisition & RTX 3070 8GB Hardware Benchmarks (`smoke_models.json`)

Acquired and SHA-256 verified three permissively licensed open-weight GGUF models alongside `omni-edu-pro-4b` inside gitignored `engine/tmp-models/` (`manifest.json`), with dynamic single-slot (`-np 1`) and `auto_vram_guard` shared-GPU management in [runtime.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/prometheus/runtime.py):

| Model Key | HF Repo & Quantized Artifact | License | Bytes | `effective_gpu_layers` | VRAM (`used / free` MiB) | Latency | Throughput / Dim |
|---|---|---|---:|---:|---:|---:|---|
| `qwen3-embedding-0.6b` | `Qwen/Qwen3-Embedding-0.6B-GGUF` (`Q8_0`) | `Apache-2.0` | `639,150,592` | `0` (shared GPU busy) | `7,687 / 332` | `291.14 ms` (`2` texts) | `1024`-dim L2-norm |
| `omni-edu-pro-4b` | `OpenDCAI/Omni-Edu-Pro-4B-GGUF` (`Q4_K_M`) | `Apache-2.0` | `2,708,804,896` | `0` (shared) / `99` (Exp 1) | `7,761 / 258` | `18,158 ms` (`ngl=0`) | `5.01 tok/s` (`ngl=0`) |
| `phi-4-mini-instruct` | `unsloth/Phi-4-mini-instruct-GGUF` (`Q4_K_M`) | `MIT` | `2,491,874,272` | `99` | `3,679 / 4,340` | `522.81 ms` | **`100.23 tok/s`** |
| `qwen3-8b` | `Qwen/Qwen3-8B-GGUF` (`Q4_K_M`) | `Apache-2.0` | `5,027,783,488` | `99` (smoke) / `23` (Exp 1) | `5,914 / 2,105` | `2,695.06 ms` | **`60.64 tok/s`** |

**Runtime Note**: Because `TITAN` concurrently executed GPU tasks during portions of Exp 1–2 (`~3.7–7.1 GB` baseline VRAM occupied), `auto_vram_guard` cleanly dropped `-ngl` (`99 -> 23 -> 0`) rather than crashing or OOMing sibling workloads. Measured Exp 1 total runtimes over `100` items were `phi-4-mini-instruct` (`289.82 s`), `omni-edu-pro-4b` (`405.38 s`), and `qwen3-8b` (`3,755.28 s` under `ngl=23` shared VRAM paging).

---

## 2. Position-Free Intrinsic Difficulty Competition & Control Audits (`Exp 1`)

Implemented in [intrinsic_difficulty.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/frontier/intrinsic_difficulty.py) (`EmbeddingIRTRegressor` + `IntrinsicDifficultyEngine`). Trained **strictly** on `189` Dev 2023–2024 items (`9` papers) and evaluated blind to exam position on `100` unseen 2025 VCE items (`67` fresh GM+SM + `33` MM, [exp1_intrinsic_difficulty.json](file:///D:/workshop/vce-math-intelligence/engine/tmp-bench/frontier_checkpoints/exp1_intrinsic_difficulty.json)):

### A. 8-Way Competition on Unseen `100Q` 2025 VCE Holdout
| Predictor | `All 100` `r` (95% CI) | `All 100` `rho` | `All 100` `MAE` | `All 100` `3-Class` | `Fresh 67 (GM+SM)` `r` / `rho` | `MM 33` `r` / `rho` |
|---|---:|---:|---:|---:|---:|---:|
| `position_only_baseline` *(uses exam order)* | `0.3419` `[0.1510, 0.4961]` | `0.3390` | `0.1331` | `45.00%` | `0.2436 / 0.2488` | **`0.5603 / 0.5544`** |
| `phase9_structural_content_only` | `0.2205` `[0.0876, 0.3654]` | `0.2673` | `0.1419` | `33.00%` | `0.2186 / 0.2006` | `0.1466 / 0.3116` |
| `phase10_rich_content_irt` | `0.2621` `[0.1301, 0.4129]` | `0.3397` | `0.1387` | `35.00%` | `0.3123 / 0.3727` | `0.0313 / 0.0981` |
| **`qwen3_embedding_0_6b_irt`** *(zero LLM)* | `0.3972` `[0.2734, 0.5285]` | `0.4706` | `0.1334` | `37.00%` | **`0.5003 / 0.5287`** | `0.0939 / 0.1953` |
| `llm_intrinsic_phi-4-mini-instruct` | `0.0018` `[-0.1710, 0.1641]` | `0.0838` | `0.1565` | `40.00%` | `-0.0496 / 0.0586` | `0.2454 / 0.2798` |
| `llm_intrinsic_omni-edu-pro-4b` | `0.2068` `[0.0047, 0.3992]` | `0.2688` | `0.1490` | `41.00%` | `0.0936 / 0.1935` | **`0.4811 / 0.5175`** |
| `llm_intrinsic_qwen3-8b` | `0.3147` `[0.1666, 0.4590]` | `0.3681` | `0.1582` | **`48.00%`** | `0.2863 / 0.3310` | `0.3335 / 0.4476` |
| `frontier_ensemble_phi-4-mini-instruct` | `0.2539` `[0.1142, 0.3870]` | `0.3388` | `0.1359` | `47.00%` | `0.2403 / 0.3427` | `0.2015 / 0.3044` |
| `frontier_ensemble_omni-edu-pro-4b` | `0.3609` `[0.1962, 0.5216]` | `0.3954` | `0.1318` | **`48.00%`** | `0.2993 / 0.3509` | `0.4088 / 0.4905` |
| **`frontier_ensemble_qwen3-8b`** *(Selected)* | **`0.4173`** `[0.2819, 0.5471]` | **`0.4745`** | **`0.1255`** | **`48.00%`** | `0.4338 / 0.4631` | `0.2779 / 0.4556` |

### B. 10-Seed Position-Randomization Control & Cross-Subject Transfer
- **Position Randomization (`10` seeds across `100` items)**: `position_only_baseline` collapsed from `r = 0.3419 -> -0.0034` (`delta = -0.3453`, `rho = 0.3390 -> 0.0076`, `max_prediction_shift = 0.1950`); **`frontier_intrinsic_engine` (`frontier_ensemble_qwen3-8b`) maintained `r = 0.4173 -> 0.4173`, `rho = 0.4745 -> 0.4745` (`delta = 0.0000`, `max_prediction_shift = 0.0`)**.
- **Cross-Subject Zero-Shot Transfer (`2 -> 1` subject across `289` items)**: General Mathematics `r = -0.0305` (`MAE = 0.1620`), Mathematical Methods `r = +0.0701, rho = +0.0733` (`MAE = 0.1377`), Specialist Mathematics `r = +0.0148, rho = +0.1203` (`MAE = 0.1186`). Zero-shot transfer between subjects remains weak because VCAA cohorts, calculators, and question formats differ substantially across GM, MM, and SM.

---

## 3. Teacher-Grade 10-Dimension & 5-Tier Pedagogy Competition (`Exp 2`)

Evaluated `20` controlled cases (`10` clean publishable items spanning all 5 `InstructionalContextTier`s across Year 7–12 + **`8` mathematically valid yet pedagogically flawed traps** [mark bloat, duplicate MC options, absurd distractors, Year 7 calculus, unscaffolded 10-mark optimization, under-marked 4-part, Year 8 6-decimal manual burden, MM out-of-syllabus Specialist] + `2` math-invalid traps) across all 3 LLMs in pure mode vs Hybrid (`TeacherGradePedagogyEvaluator`, [exp2_pedagogy_competition.json](file:///D:/workshop/vce-math-intelligence/engine/tmp-bench/frontier_checkpoints/exp2_pedagogy_competition.json)):

| Candidate Architecture | Verdict Acc (`20Q`) | Math Validity Acc | **Valid-but-Flawed Trap Rejection (`8Q`)** | Math Trap Reject (`2Q`) | 5-Tier Acc | Elapsed (`s`) |
|---|---:|---:|---:|---:|---:|---:|
| `omni-edu-pro-4b_pure_llm` | `55.00%` | `95.00%` | **`0.00%` (`0/8`)** | `50.00%` | `45.00%` | `984.18 s` |
| `phi-4-mini-instruct_pure_llm` | `55.00%` | `95.00%` | **`0.00%` (`0/8`)** | `50.00%` | `15.00%` | `540.65 s` |
| `qwen3-8b_pure_llm` | `55.00%` | `85.00%` | **`12.50%` (`1/8`)** | `0.00%` | `25.00%` | `1,476.07 s` |
| `phi-4-mini-instruct_frontier_hybrid` | `60.00%` | `100.00%` | `100.00%` | `100.00%` | **`70.00%`** | `540.65 s` |
| `omni-edu-pro-4b_frontier_hybrid` | `95.00%` | `100.00%` | `100.00%` | `100.00%` | `50.00%` | `984.18 s` |
| **`qwen3-8b_frontier_hybrid`** *(Selected)* | **`100.00%` (`20/20`)** | **`100.00%`** | **`100.00%` (`8/8`)** | **`100.00%` (`2/2`)** | `15.00%` | `1,476.07 s` |

**Key Pedagogical Insight**: Every unconstrained pure LLM rubber-stamped mathematically valid yet educationally broken items (`0/8` or `1/8` rejection) because surface algebraic correctness masked distractor, scaffolding, mark-balance, and year-level failures. Notice also a genuine model asymmetry: `phi-4-mini` hybrid led 5-tier classification (`70.0%`) yet over-rejected `8` clean non-MC items (`60%` verdict acc), whereas `qwen3-8b_frontier_hybrid` achieved **`20/20 = 100.0%`** publishability discrimination while `_deterministic_tier_classify` / `Phi-4-mini` excels at coarse instructional tiering.

---

## 4. Real ATHENA <-> NEXUS Closed-Loop Exam Workshop (`Exp 3`)

Executed `ClosedLoopExamWorkshop` live (`161.61 s`, [exp3_closed_loop.json](file:///D:/workshop/vce-math-intelligence/engine/tmp-bench/frontier_checkpoints/exp3_closed_loop.json)) ingesting live read-only ATHENA `vce_pie` drafts (`PYTHONDONTWRITEBYTECODE=1`) plus flawed & valid VCE Specialist and K–12 Year 7–10 drafts (`2/11 -> 11/11` publishable after targeted revision, resolving all initial blocking math/pedagogy defects — including fixing the bounded PDF `_BOUNDED_SUPPORT_RE` regex trap on `MM-Q2` in [exam_evaluator.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sophia/exam_evaluator.py)):

| Track | Items (`Marks`, `Est. Min`) | Before Publishable | After Publishable | Mean 10-Dim Score (`Before -> After`) | Printable Classroom Deliverable |
|---|---:|---:|---:|---:|---|
| Track 1: VCE Mathematical Methods | `4` (`14m`, `42.0 min`) | `0/4` | **`4/4`** | `3.67 ->` **`4.45 / 5.0`** (`+0.78`) | [01_vce_mathematical_methods_exam.md](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/01_vce_mathematical_methods_exam.md) |
| Track 2: VCE Specialist Mathematics | `3` (`10m`, `27.0 min`) | `1/3` | **`3/3`** | `4.02 ->` **`4.55 / 5.0`** (`+0.53`) | [02_vce_specialist_mathematics_exam.md](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/02_vce_specialist_mathematics_exam.md) |
| Track 3: K–12 Year 7 to Year 10 Pack | `4` (`9m`, `19.5 min`) | `1/4` | **`4/4`** | `3.50 ->` **`4.38 / 5.0`** (`+0.88`) | [03_k12_year7_to_10_practice_pack.md](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase10_classroom_samples/03_k12_year7_to_10_practice_pack.md) |
| **Total Across All 3 Tracks** | **`11` (`33m`, `88.5 min`)** | **`2/11`** | **`11/11` (`100%`)** | — | Full Student Papers + Marking Guides + Audit Logs (`.md` & `.html`) |

Exposed two additional Teacher-authenticated runtime endpoints in [app.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/api/app.py) via [pedagogical.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/service/pedagogical.py): `POST /v1/frontier/intrinsic-difficulty` and `POST /v1/frontier/evaluate-pedagogy`.

---

## 5. Engineering Safety, Data Isolation, Reproducibility & Rollback

- **Quality Gate (`task-8238`)**:
  - `ruff check src tests benchmarks`: **`All checks passed!`**
  - `pytest tests/test_phase10_frontier.py tests/test_phase9_sophia.py -o addopts="" -q`: **`10 passed, 1 warning in 13.11s`**
  - Full `pytest --cov=mie -q` (`OMP_NUM_THREADS=1`): **`238 passed, 1 skipped`**, **`19,244` statements, `952` missed (`95.05%` >= `95.0%` required gate)**
- **Split v4, CC1 & Peer Repo Integrity**:
  - CC1 immutable (`role: NEXUS`, `32` authorized Dev PDFs); zero access to CC2, Holdout, or Blind sets; `D:\workshop\vce-exam-classifier` (TITAN) and `C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier` (ATHENA) untouched and unpolluted (`PYTHONDONTWRITEBYTECODE=1`).
- **Reproducible Commands**:
  ```powershell
  Set-Location D:\workshop\vce-math-intelligence\engine
  .\.venv\Scripts\ruff.exe check src tests benchmarks
  .\.venv\Scripts\pytest.exe tests/test_phase10_frontier.py -o addopts="" -q
  $env:OMP_NUM_THREADS='1'; .\.venv\Scripts\pytest.exe --cov=mie -q
  .\.venv\Scripts\python.exe benchmarks\bench_phase10_frontier.py --stage summary
  ```
- **Rollback**: Phase X modules reside cleanly under [engine/src/mie/frontier/](file:///D:/workshop/vce-math-intelligence/engine/src/mie/frontier/__init__.py) plus additive hooks in `runtime.py`, `exam_evaluator.py`, `pedagogical.py`, and `app.py`. Running `git revert --no-commit HEAD` restores Phase IX (`a81f288`) without touching CC1, schemas, or peer repositories.

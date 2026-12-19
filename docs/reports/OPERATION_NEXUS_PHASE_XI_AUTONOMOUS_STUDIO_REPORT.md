# Operation NEXUS — Phase XI: Autonomous Exam Studio Report

- **Date**: 2026-12-19
- **Branch**: `feature/mathematical-intelligence-engine`
- **Production Status**: **HOLD**
- **External Paid API Calls**: `0`
- **Data Governance**: Split v4 preserved; CC1 immutable; `TITAN` (`D:\workshop\vce-exam-classifier`) and `ATHENA` (`C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier`) read-only (`PYTHONDONTWRITEBYTECODE=1`).
- **Hardware Safety**: Ran under `--perf-cap 85` (`13/16` CPU cores, `BelowNormal` priority, `OMP/MKL/OPENBLAS_NUM_THREADS=1`, GPU duty-cycle pacing + `79°C` thermal guard + desktop-aware `[GPU-GUARD]` yielding whenever `util > 40%`).

---

## 1. Executive Summary — Autonomous Exam Quality & Unfiltered Pass Rates

Phase XI replaced Phase X's pre-written revised candidates, worked solutions, and marking guides with a **zero-pre-written autonomous closed loop** (`ATHENA vce_pie` seed kernels + `OmniEdu-Pro-4B` drafting → `Qwen3-Embedding-0.6B` subject-calibrated difficulty & originality → `Phi-4-mini` tiering & anti-inflation → `SymPy CAS + Qwen3-8B` strictly answer-isolated blind verification & 10-dimension teacher audit → non-leaking autonomous revision → independent re-audit → separated Student/Teacher PDF publication).

| Evaluation Cohort | Slots | First-Pass Publishable | Final Publishable | First-Pass Indep. Verified | Final Indep. Verified | Revision Recovery | Mean Max Dev Cosine | Wall Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`vce_mm_exam1` (frozen pre-upgrade baseline)** | 9 | 2/9 (22.2%) | 3/9 (33.3%) | 2/9 (22.2%) | 3/9 (33.3%) | 1/7 (14.3%) | 0.650 | 812.0s (90.2s/item) |
| **`vce_mm_exam2` (unseen upgraded)** | 24 | 10/24 (41.7%) | **14/24 (58.3%)** | 14/24 (58.3%) | **18/24 (75.0%)** | 4/14 (28.6%) | 0.666 | 1652.0s (68.8s/item) |
| **`vce_sm_comprehensive` (unseen upgraded)** | 8 | 0/8 (0.0%) | 1/8 (12.5%) | 0/8 (0.0%) | 1/8 (12.5%) | 1/8 (12.5%) | 0.632 | 1217.6s (152.2s/item) |
| **`k12_year7` (unseen upgraded)** | 8 | 6/8 (75.0%) | **8/8 (100.0%)** | 7/8 (87.5%) | **8/8 (100.0%)** | 2/2 (100.0%) | 0.542 | 451.6s (56.5s/item) |
| **`k12_year9` (unseen upgraded)** | 8 | 2/8 (25.0%) | **6/8 (75.0%)** | 3/8 (37.5%) | **6/8 (75.0%)** | 4/6 (66.7%) | 0.538 | 685.2s (85.6s/item) |
| **`k12_year10` (unseen upgraded)** | 8 | 1/8 (12.5%) | 2/8 (25.0%) | 3/8 (37.5%) | 2/8 (25.0%) | 1/7 (14.3%) | 0.599 | 938.0s (117.3s/item) |
| **5 Upgraded Unseen Tracks Subtotal** | **56** | **19/56 (33.9%)** | **31/56 (55.4%)** | **27/56 (48.2%)** | **35/56 (62.5%)** | **12/37 (32.4%)** | **—** | **4944.4s (88.3s/item)** |
| **Exp 3 — 24Q Fresh Random-Seed Batch** (`seed_base=900100`) | **24** | **7/24 (29.2%)** | **14/24 (58.3%)** | **8/24 (33.3%)** | **15/24 (62.5%)** | **7/17 (41.2%)** | **0.590** | **2704.8s (112.7s/item)** |

### Key Takeaways on Actual Autonomous Capability
1. **Unseen Generalization Confirmed on Exp 3 (24Q Random Seeds)**: On 24 completely fresh random seeds across all 6 tracks, autonomous non-leaking revision **doubled publishable pass rate** (`7/24 = 29.2% → 14/24 = 58.3%`) and nearly **doubled independent verification** (`8/24 = 33.3% → 15/24 = 62.5%`), with `24/24` originality (`mean_max_dev_cosine = 0.5898`, all `< 0.90`).
2. **Per-Track Breakdown in Exp 3 (4 fresh random items each)**:
   - `vce_mm_exam1` (`seed=900100`): `publishable 0→2/4`, `verified 0→2/4` (`548.3s`)
   - `vce_mm_exam2` (`seed=900200`): `publishable 2→3/4`, `verified 2→3/4` (`399.0s`)
   - `vce_sm_comprehensive` (`seed=900300`): `publishable 0→0/4`, `verified 0→1/4` (`724.4s`) — hardest track
   - `k12_year7` (`seed=900400`): `publishable 2→3/4`, `verified 2→3/4` (`319.8s`)
   - `k12_year9` (`seed=900500`): `publishable 1→3/4`, `verified 2→3/4` (`395.6s`)
   - `k12_year10` (`seed=900600`): `publishable 2→3/4`, `verified 2→3/4` (`317.7s`)
3. **Clear Capability Gradient**: Year 7 (`100%` on full exam / `75%` on fresh batch), Year 9 (`75%` / `75%`), Year 10 (`25%` / `75%`), and VCE MM Exam 2 (`58.3%` / `75%`) are already strong enough for teacher-reviewed autonomous drafting; **VCE Specialist Mathematics (`12.5%` / `0%` publishable, `1/4` verified)** remains the primary bottleneck requiring stronger proof/complex-analysis authoring and verification.

---

## 2. Four-Way Failure Root-Cause Attribution

Across the **56 unseen upgraded exam items** (`vce_mm_exam2`, `vce_sm_comprehensive`, `k12_year7`, `k12_year9`, `k12_year10`):

| Root-Cause Category | Count | Share (of 56) | Notes |
|---|---:|---:|---|
| `none` (passed math + 10-dim pedagogy) | 31 | 55.4% | Verified & publishable |
| `author_math_or_structure_error` | 19 | 33.9% | Genuine author arithmetic/sign/domain/prose-in-answer discrepancies (or derivation disagreement vs blind solver) |
| `pedagogical_or_blueprint_defect` | 3 | 5.4% | Passed math verification but rejected on scaffolding/context/blueprint rubric |
| `verifier_format_mismatch` | 2 | 3.6% | Down from widespread MC/LaTeX mismatches after atomic `answer_format_hints` + MC option-value resolution (`0` on MM2!) |
| `blind_solver_abstention` | 1 | 1.8% | Honest abstention on ambiguous/difficult prompt |

In the **frozen pre-upgrade `vce_mm_exam1` baseline (`9` items)**, `failure_root_cause` was not yet logged (`unknown: 9`). Earlier diagnostic inspection established that `3/9` passed while the remaining `6/9` were driven by antiderivative `+C` formatting, prose in `expected_final_answers`, complex conditional binomial abstention, and author PDF-normalization arithmetic error (`MM1-Q7`).

In **Exp 3 (24Q fresh batch)**, `after_math` was `independently_verified: 15` and `math_mismatch_rejected: 9` (`0` abstentions, `mean revs = 1.21`), while `after_ped` was `publishable: 14`, `rejected_math_defect: 9`, and `revision_required: 1` (`SM-Q6`, verified mathematically but flagged for scaffolding guidance). Representative genuine catch: on `MM1-Q1` (`seed=900100`), the author wrote `9x^2 - 22x - 6` plus natural-language prose inside `expected_final_answers['b']`; the blind solver independently derived `9x^2 - 30x + 78` and the anti-prose guard simultaneously flagged the schema violation.

---

## 3. Mathematical Methods Difficulty Calibration Diagnosis & Lift (Exp 1)

Trained strictly on `189` authorized Dev 2023–2024 items and evaluated on `100` unseen 2025 Dev holdout items (strictly position-free, zero LLM calls):

| Cohort (2025 Holdout) | Phase X Pooled Pearson `r` | Phase XI Pearson `r` | Phase X Spearman `ρ` | Phase XI Spearman `ρ` | MAE | RMSE | 3-Class Acc | Within-1 Tier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **All 100** | 0.3972 `[0.2734, 0.5285]` | **0.5236 `[0.3846, 0.6554]`** | 0.4706 | **0.5194** | 0.1334 → **0.1253** | 0.1590 → **0.1505** | 37.0% → **46.0%** | 80.0% → **87.0%** |
| **General Mathematics (`n=58`)** | 0.5348 `[0.3433, 0.6905]` | **0.5985 `[0.4084, 0.7608]`** | 0.5281 | **0.5705** | 0.1437 → **0.1297** | 0.1617 → **0.1504** | 32.8% → **46.6%** | 75.9% → **86.2%** |
| **Mathematical Methods (`n=33`)** | 0.0939 `[-0.1326, 0.3306]` | **0.2076 `[-0.0675, 0.4732]`** | 0.1953 | **0.2431** | 0.1328 → 0.1333 | 0.1693 → **0.1645** | 39.4% → **42.4%** | 81.8% → **84.8%** |
| **Specialist Mathematics (`n=9`)** | 0.8738 `[0.6893, 0.9668]` | 0.8132 `[0.5356, 0.9767]` | 0.7833 | **0.8000** | 0.0691 → **0.0670** | 0.0845 → **0.0812** | 55.6% → 55.6% | 100.0% → 100.0% |

**Why Mathematical Methods remains constrained**:
- 2023–2024 authorized Dev contains only **`34` MM items across `2` papers** (`1449adba0a54`, `dbc50403c7c7`). Introducing a shrunk 4-feature symbolic cognitive-load head (`log1p(len)`, distinct parameter count, explicit domain/parameter restriction indicator, distinct function symbol count; `alpha=25.0`) lifted MM Pearson `r` from `0.0939 → 0.2076` (`+0.1137`) and Spearman `ρ` from `0.1953 → 0.2431`.
- **Honest limitation (calibration collapse to `medium`)**: Because `alpha=25.0` strongly shrinks predictions toward the subject mean (`0.55`), generated MM2 (`0/24/0`), SM (`0/8/0`), Year 10 (`0/8/0`), and Exp 3 (`5/19/0` E/M/H) items cluster in `medium`, whereas Year 7 (`8/0/0`) and Year 9 (`3/5/0`) separate cleanly via developmental cohort offsets. Expanding authorized MM training papers beyond `2` papers is required to calibrate extreme easy/hard tails reliably.

---

## 4. Delivered Printable Exam Packs (12 Separated Student/Teacher PDFs)

Verified: **`12 / 12` PDFs exist**, **all start with `%PDF-`**, and **`0` Teacher-only strings** (`Worked Solution:`, `Marking Rubric:`, `Alternative Method:`) appear in any `*_STUDENT.html`.

| Exam Pack | Student PDF | Teacher PDF |
|---|---|---|
| 01. VCE MM Exam 1 (Tech-Free, 40m) | [01_vce_mm_exam1_techfree_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/01_vce_mm_exam1_techfree_STUDENT.pdf) (316,455 B) | [01_vce_mm_exam1_techfree_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/01_vce_mm_exam1_techfree_TEACHER.pdf) (269,850 B) |
| 02. VCE MM Exam 2 (CAS, 80m) | [02_vce_mm_exam2_cas_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/02_vce_mm_exam2_cas_STUDENT.pdf) (282,408 B) | [02_vce_mm_exam2_cas_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/02_vce_mm_exam2_cas_TEACHER.pdf) (492,826 B) |
| 03. VCE SM Comprehensive (40m) | [03_vce_sm_comprehensive_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/03_vce_sm_comprehensive_STUDENT.pdf) (327,117 B) | [03_vce_sm_comprehensive_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/03_vce_sm_comprehensive_TEACHER.pdf) (263,318 B) |
| 04. K–12 Year 7 Practice (20m) | [04_k12_year7_practice_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/04_k12_year7_practice_STUDENT.pdf) (292,469 B) | [04_k12_year7_practice_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/04_k12_year7_practice_TEACHER.pdf) (270,173 B) |
| 05. K–12 Year 9 Practice (25m) | [05_k12_year9_practice_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/05_k12_year9_practice_STUDENT.pdf) (319,742 B) | [05_k12_year9_practice_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/05_k12_year9_practice_TEACHER.pdf) (243,838 B) |
| 06. K–12 Year 10 Practice (30m) | [06_k12_year10_practice_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/06_k12_year10_practice_STUDENT.pdf) (292,848 B) | [06_k12_year10_practice_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase11_autonomous_exams/06_k12_year10_practice_TEACHER.pdf) (249,530 B) |

---

## 5. Architecture & Verification Artifacts

- **ADR**: [ADR-020-autonomous-exam-studio-and-multimodel-scheduling.md](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-020-autonomous-exam-studio-and-multimodel-scheduling.md)
- **Source Package**: `engine/src/mie/studio/` (`standards.py`, `scheduler.py`, `publisher.py`, `autonomous_loop.py`)
- **Offline Quality Gate** (unchanged `src/mie/` since run): `ruff check src tests benchmarks` passed; full offline `pytest --cov=mie -q` passed with `0` failures, `1` pre-existing skip, and **`95.01%`** statement coverage (`20,425` statements, `1,020` missed).
- **Consolidated Evaluation JSON**: [phase11_studio_eval.json](file:///D:/workshop/vce-math-intelligence/engine/tmp-bench/studio_checkpoints/phase11_studio_eval.json)

## 6. Reproducible Commands

```powershell
Set-Location D:\workshop\vce-math-intelligence\engine
$env:OMP_NUM_THREADS='1'; $env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe benchmarks/bench_phase11_studio.py --stage calibrate_subjects
.\.venv\Scripts\python.exe benchmarks/bench_phase11_studio.py --stage generate_exams --perf-cap 85
.\.venv\Scripts\python.exe benchmarks/bench_phase11_studio.py --stage independent_batch --perf-cap 85
.\.venv\Scripts\python.exe benchmarks/bench_phase11_studio.py --stage summary
```

## 7. Remaining Gaps & Next Priorities

1. **Specialist Mathematics Authoring/Verification (`0–12.5%` publishable)**: Requires a stronger symbolic/proof solver backend (e.g., dedicated SymPy/Lean-assisted verification for complex loci, differential equations, and multi-step proofs) rather than pure 4B/8B generation.
2. **Author Algebra Accuracy (`author_math_or_structure_error: 19/56`)**: Adding a lightweight SymPy self-check step inside `OmniEdu-Pro-4B` drafting before blind verification will eliminate preventable sign/arithmetic slips before Stage 2.
3. **Mathematical Methods Difficulty Spread**: Only `34` MM training items (`2` papers) exist in authorized 2023–2024 Dev; more authorized MM papers are needed to un-shrink the MM IRT head and restore Easy/Hard discrimination.
4. **Diagram Coverage on MM2 (`1/24`)**: Ensure visual slots in `vce_mm_exam2` consistently emit validated `visual_spec` JSON during generation (instead of relying on revision reminders).
5. **Production Status**: Maintain **`HOLD`** pending formal blind evaluation, teacher review, and independent cross-engine `ATHENA` verification.

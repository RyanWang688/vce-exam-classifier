# Operation NEXUS — Phase XIII: Independent Student-Facing Verification, Composable Construction & Three-Engine Fusion Report

**Date**: 2026-12-19
**Branch**: `feature/mathematical-intelligence-engine`
**Production Status**: **HOLD**
**External Paid API Calls**: `0`
**GPU Usage**: `0%` (CPU-only SymPy + PyMuPDF)

---

## 1. Honest Audit of Phase XII (`b7e3d23`) Defects — Reproduced & Resolved

Every defect identified in the user's independent review of `b7e3d23` was **directly reproduced** before applying fixes:

| Defect in Phase XII (`b7e3d23`) | Independent Reproduction | Root Cause | Phase XIII Resolution |
|---|---|---|---|
| `MM2-B2` area condition mismatch | **`6/10` seeds failed** (`L=12`: `13.5` truncated to `13`; `L=18`: `30.375` truncated to `30`) | `int(A_max * sp.Rational(3, 4))` silently truncated rational threshold in stem while teacher used exact roots | Replaced with exact `b2_thresh = sp.Rational(3, 4) * A_max` formatted via `fmt_math`; **independent verifier catches `ADV-MM2-B2`** |
| `MM2-A18` impossible sample stats | **`4/10` seeds failed** (`n=100, p̂=2/3 ⇒ n·p̂=66.667 ∉ ℤ`) | `n_s` and `p̂` sampled independently without integer-count constraint | Sample `p̂` only from feasible `c/n_s` (`denominator ≤ 10`); **independent verifier catches `ADV-MM2-A18`** |
| Hardcoded `, True)` flags | **`20` occurrences** in `MM2-B1..B4` | `all_verified` blindly trusted generator `m.verified` | Removed **all 20** hardcoded `, True)` flags (plus 1 in vector composer); routed every published question through `verify_student_question()` |
| Hardcoded difficulty / `estimated_facility` | Fixed constants (`0.56`, `0.51`, etc.) | Conflated author intent with predicted difficulty | Separated `target_tier` intent from **independent LOOCV ridge estimator** calibrated on `n=67` TITAN Dev MM items |
| SM/K–12 only `4` templates | `40` questions across `4` fixed generators | Parameter-only resampling | Built [composable_engine.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/synthesis/composable_engine.py): **`37` distinct structural families** across MM, SM, Y7, Y9, Y10 (`260/260` independently verified) |

---

## 2. Independent Student-Facing Verifier Results

[student_verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/synthesis/student_verifier.py) accepts **only** student-facing inputs (`context`, `conditions`, `part_texts`, `options`, `plot`) plus claimed `(answer_texts, key)`. It never reads generator flags or internal SymPy objects, and returns explicit statuses: **`verified`**, **`failed`**, or **`unverified`** (never defaulting unknown checks to `True`).

### Adversarial Defect Detection (Self-Test)
- `caught_mm2_b2_truncation`: **`True`**
- `caught_mm2_a18_impossible_count`: **`True`**
- `caught_stale_plot`: **`True`**

### 10-Seed Evaluation (`seeds = 1001..1658`)

| Suite | Total Q | Distinct Structural Families | `verified` (Indep.) | `unverified` (Honest Abstain) | `failed` |
|---|---:|---:|---:|---:|---:|
| MM Exam 1 + Exam 2 (fixed templates) | `330` | Template set | **`20`** | **`310`** | **`0`** |
| **Composable Suite (MM, SM, Y7, Y9, Y10)** | **`260`** | **`37`** | **`260` (`100.0%`)** | **`0`** | **`0`** |

> [!IMPORTANT]
> **Why MM Exam 1+2 honestly reports `verified=20, unverified=310, failed=0`:**
> Under Phase XII we overstated `330/330` because we trusted internal generator flags. Under Phase XIII's **independent student-facing verifier**, only the `20` items whose stems were fully parsed and re-solved from scratch are counted as `verified`, while `310` items are honestly labelled `unverified` pending richer natural-language math parsing — **zero** are silently stamped `True`.

---

## 3. Three-Engine Fusion: TITAN → NEXUS → ATHENA

- **TITAN (`D:\workshop\vce-bank\apex3-dev`, read-only Dev split)** via [titan_priors.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/synthesis/titan_priors.py):
  - `303` MM papers, `5,078` questions, `figure_rate = 0.3306`.
  - Empirical VCAA `facility` available on **`67` items** (`mean = 0.5505`, `std = 0.1503`).
- **NEXUS (Composable Construction + Independent Verification)**:
  - `260/260` composable items across **`37` distinct structural families** independently verified from student text (`0` failures).
- **ATHENA (Read-only native `vce_pie` PyMuPDF + Cambria publication)** via [athena_bridge.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/synthesis/athena_bridge.py):
  - Fail-closed gate now runs `verify_student_question()` before `Edition` creation.
  - [01_vce_mm_exam1_verified_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase13_verified_exams/01_vce_mm_exam1_verified_STUDENT.pdf) (`10p`, `0` leaks) · [01_vce_mm_exam1_verified_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase13_verified_exams/01_vce_mm_exam1_verified_TEACHER.pdf) (`11p`)
  - [02_vce_mm_exam2_verified_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase13_verified_exams/02_vce_mm_exam2_verified_STUDENT.pdf) (`16p`, `0` leaks) · [02_vce_mm_exam2_verified_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase13_verified_exams/02_vce_mm_exam2_verified_TEACHER.pdf) (`23p`)

---

## 4. Honest Educational Difficulty Verification

- **Independent Ridge Regression Estimator (LOOCV on `n=67` TITAN Dev MM items)**:
  - `LOOCV Pearson r = 0.1623`
  - `LOOCV MAE = 0.1192` vs mean-only baseline `MAE = 0.1202` (`ΔMAE = -0.0010`)
- **Target Intent vs Independent Prediction (330 MM questions)**:
  - Author `target_intent`: `easy=90, medium=160, hard=80`
  - Independent model prediction: `medium=330` (`easy=0, hard=0`)
- **Honest Conclusion**: With only `n=67` authorized MM Dev items carrying empirical `facility`, observable student-text features are **insufficient for calibrated psychometric IRT**. We explicitly do **not** claim difficulty calibration is solved.

---

## 5. Performance Cap, Hygiene & Remaining Gaps

- **85% Resource Cap (now verified `True` on 64-bit Windows)**:
  - `SetPriorityClass(BelowNormal)` → **`True`**
  - `SetProcessAffinityMask(13/16 = 81.25% max instantaneous)` → **`True`**
  - Single-threaded share: **`6.25%` CPU**, **`0%` GPU**, total runtime **`41.36 s`**.
- **Sibling repos untouched**: `TITAN` and `ATHENA` both verified clean (`git status -s` empty).
- **Remaining gaps**:
  1. Expand `student_verifier.py` parsers to cover the remaining `310` `unverified` MM template items (especially prose modelling parts like `MM2-B1..B4` subparts).
  2. Couple ATHENA prose authoring around locked NEXUS composable math DAGs for richer authentic contexts.
  3. Acquire more legally authorized empirical facility data (beyond `n=67`) before claiming real psychometric difficulty calibration.

**Production Status: HOLD.**

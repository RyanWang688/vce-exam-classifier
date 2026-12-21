# Operation NEXUS — Open-Source Convergence Report

**Date**: 2026-12-19
**Branch**: `feature/mathematical-intelligence-engine`
**Production Status**: **HOLD**
**External Paid API Calls**: `0`
**Hardware Cap**: `85%` CPU (`13/16` logical cores = `81.25%` max instantaneous, `priority_below_normal=True`, `affinity_applied=True`), **`0%` GPU**

---

## 1. Open-Source Architecture & License Evaluation

| Project | Role / Pattern Adopted | License | Adoption Status |
|---|---|---|---|
| `Z3Prover/z3` (`z3-solver 5.5.0.0`) | Formal SMT satisfiability & refutation proofs (`int_sample_count`, `fencing_inequality`, `quadratic_roots`, `linear_solution`, `linear_system_coincident`, `domain_nonneg`, `pythagorean_triple`, `vector_dot`) | **MIT** | **Integrated & benchmarked (`8/8`)** |
| `huggingface/Math-Verify` (`0.9.0`) | Independent LaTeX/symbolic equivalence backend (single-process safe mode avoiding Windows `WinError 6` spawn crash) | **Apache-2.0** | **Integrated & benchmarked (`6/6`)** |
| `maths/moodle-qtype_stack` | Potential Response Tree (`PRTNode`) per-mark grading nodes with `answer_note` & formative feedback | **GPL-3.0** | Architectural pattern implemented cleanly in [ir.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/convergence/ir.py) (zero GPL code copied) |
| `numbas/Numbas` | Symbolic variable-dependency records & adaptive follow-through DAG (`uses`) | **Apache-2.0** | Architectural pattern implemented in `QuestionIR` / `PartIR` |
| `PrairieLearn/PrairieLearn` | Strict separation of generation, student prompt, and independent grading | **GPL-3.0** | Architectural pattern enforced in [verifier_backends.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/convergence/verifier_backends.py) |
| `google-deepmind/mathematics_dataset` | Compositional multi-family problem generation benchmark principles | **Apache-2.0** | Evaluated (prioritised Z3/STACK/Numbas for VCE curriculum fidelity) |
| `cortex-js/compute-engine` | MathJSON / symbolic AST interchange concept | **MIT** | Evaluated for future web-frontend input parsing |
| `QwenLM/Qwen2.5-Math` / `NVIDIA-NeMo/Skills` | Tool-integrated reasoning & evaluation pipelines | **Apache-2.0** (1.5B/7B/NeMo) | Evaluated (kept CPU-only per 85% cap & local-first constraint) |

---

## 2. Unified Backend Benchmark (Z3 SMT vs HuggingFace Math-Verify)

| Backend | Cases Passed | Key Verified Capabilities |
|---|---:|---|
| **Z3 SMT (`5.5.0.0`)** | **`8/8` (`100%`)** | Proves `n=100, p=2/3` is `unsat` vs `n=120, p=2/3` `sat`; catches truncated `L=12, A=13` fencing inequality vs exact `A=27/2`; detects incomplete quadratic root sets & non-coincident linear systems |
| **HuggingFace `Math-Verify` (`0.9.0`)** | **`6/6` (`100%`)** | Verifies `3/2 == 1.5`, rejects `3/2 == 1.4`, proves `x²−5x+6 == (x−2)(x−3)`, rejects sign error `(x+2)(x+3)`, verifies `√12 == 2√3` and `sin²(x)+cos²(x) == 1` |

- **Real Windows engineering finding**: Default `math_verify` multiprocessing timeouts raise `OSError: [WinError 6]` under stdin/spawned contexts on Windows; single-process safe mode (`parsing_timeout=None`, `timeout_seconds=None`) resolves this cleanly.

---

## 3. Delivered Exam Suite — All 6 Tracks (12 Native ATHENA PyMuPDF PDFs)

All PDFs were rendered via ATHENA's read-only native `vce_pie.oracle.examiner_pdf.publish` (Cambria typography + vector plots) with **zero Student leaks** and per-mark PRT node evidence saved in `engine/tmp-bench/convergence_per_mark_evidence.json`.

| Track | Q / Marks | `verified` | `unverified` | `failed` | Z3 Proofs | PRT Nodes | Student / Teacher PDF |
|---|---:|---:|---:|---:|---:|---:|---|
| `vce_mm_exam1` | `9Q / 40m` | `1` | `8` | **`0`** | `0` | `40` | [Student (10p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/01_vce_mm_exam1_STUDENT.pdf) · [Teacher (11p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/01_vce_mm_exam1_TEACHER.pdf) |
| `vce_mm_exam2` | `24Q / 80m` | `4` | `20` | **`0`** | `4` | `80` | [Student (16p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/02_vce_mm_exam2_STUDENT.pdf) · [Teacher (23p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/02_vce_mm_exam2_TEACHER.pdf) |
| `vce_sm_practice` | `10Q / 21m` | **`10`** | `0` | **`0`** | `1` | `21` | [Student (12p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/03_vce_sm_practice_STUDENT.pdf) · [Teacher (11p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/03_vce_sm_practice_TEACHER.pdf) |
| `k12_year7` | `10Q / 16m` | **`10`** | `0` | **`0`** | `0` | `16` | [Student (11p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/04_k12_year7_STUDENT.pdf) · [Teacher (11p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/04_k12_year7_TEACHER.pdf) |
| `k12_year9` | `10Q / 18m` | **`10`** | `0` | **`0`** | `6` | `18` | [Student (11p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/05_k12_year9_STUDENT.pdf) · [Teacher (11p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/05_k12_year9_TEACHER.pdf) |
| `k12_year10` | `10Q / 18m` | **`10`** | `0` | **`0`** | `3` | `18` | [Student (11p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/06_k12_year10_STUDENT.pdf) · [Teacher (11p)](file:///D:/workshop/vce-math-intelligence/docs/deliverables/convergence_exams/06_k12_year10_TEACHER.pdf) |

---

## 4. 5-Seed Blind Random-Variant Sweep (`365` Questions)

- **Total Questions**: `365` across all 6 tracks (`seeds = 3001..3389`)
- **Distinct Structural Families**: **`69`**
- **Statuses**: **`verified = 225`**, **`unverified = 140`** (honest abstention on unparsed MM prose templates), **`failed = 0`**
- **Formal Z3 SMT Proofs**: **`72`**

---

## 5. Runnable Three-Engine Teacher-Assisted Web Studio

[studio_server.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/convergence/studio_server.py) implements the complete closed loop over local FastAPI (`http://127.0.0.1:8788`, zero external APIs):

1. `GET /api/tracks` → lists all 6 tracks + real **TITAN** `apex3-dev` priors.
2. `POST /api/generate` → **NEXUS** constructs `QuestionIR` + runs independent **Z3 SMT / Math-Verify / Student Resolver** (all questions start `unverified`).
3. `POST /api/review` → **Teacher** approves/rejects individual questions (`failed` IDs hard-blocked).
4. `POST /api/publish` → **ATHENA** exports separated **Student PDF** (`0` leaks) + **Teacher PDF**.

- **End-to-end smoke test result**: `session_id=dfadd3e0ea11`, `verified=10/10`, `approved=10`, `published=10Q`, `student=11p (0 leaks)`, `teacher=11p`.

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
& "D:\workshop\vce-math-intelligence\engine\.venv\Scripts\uvicorn.exe" mie.convergence.studio_server:app --app-dir "D:\workshop\vce-math-intelligence\engine\src" --host 127.0.0.1 --port 8788
```

---

## 6. Reproducibility & Honest Remaining Gaps

- Runner: [run_convergence_suite.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/run_convergence_suite.py) (`29.64 s` total)
- Metrics JSON: [convergence_eval.json](file:///D:/workshop/vce-math-intelligence/engine/tmp-bench/convergence_eval.json) · Per-mark PRT evidence: [convergence_per_mark_evidence.json](file:///D:/workshop/vce-math-intelligence/engine/tmp-bench/convergence_per_mark_evidence.json)
- Sibling repos (`TITAN` and `ATHENA`) verified untouched (`git status -s` empty).
- **Remaining gaps before lifting HOLD**:
  1. Complete Z3/student-resolver coverage for the remaining `140` `unverified` MM prose items across the 5-seed sweep.
  2. Add rich real-world context authoring (e.g., ATHENA prose wrapper around locked Z3-verified `QuestionIR` skeletons) and human teacher rubric review.
  3. Expand empirical VCAA `facility` data beyond `n=67` authorized MM Dev items before claiming calibrated psychometric difficulty.

**Production Status: HOLD.**

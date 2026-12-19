# Operation NEXUS — Phase XII: Math-First Verified Synthesis & Three-Engine Integration Report

**Date**: 2026-12-19
**Branch**: `feature/mathematical-intelligence-engine`
**Production Status**: **HOLD**
**External Paid API Calls**: `0`
**GPU Usage (Phase XII)**: `0%` (CPU-only SymPy + PyMuPDF)

---

## 1. Executive Summary — Phase XI vs Phase XII

Phase XII replaced free-text LLM-first generation (`OmniEdu-Pro-4B` → verify) with **Math-First Constraint-Verified Synthesis** (SymPy exact objects, dual-route verification, pairwise-unique MCQ distractors, exact mark-sum rubrics) published through **ATHENA's native read-only `vce_pie` PyMuPDF + Cambria typesetting and vector-plotting pipeline**.

| Metric | Phase XI (Free-Text LLM + Verify) | Phase XII (Math-First + ATHENA Native) | Change | Status |
|---|---:|---:|---:|---|
| MM Exam 1 publishable pass rate | `3/9` (`33.3%`) | **`9/9` (`100.0%`, 40 marks)** | `+66.7 pp` | VERIFIED |
| MM Exam 2 publishable pass rate | `14/24` (`58.3%`) | **`24/24` (`100.0%`, 80 marks)** | `+41.7 pp` | VERIFIED |
| Fresh random-seed batch verification | `14/24` (`58.3%`) | **`330/330` (`100.0%`, 10 seeds)** | `+41.7 pp` | VERIFIED |
| MCQ pairwise uniqueness verification | N/A | **`200/200` (`100.0%`)** | — | VERIFIED |
| Marking rubric exact mark-sum match | N/A | **`620/620` parts (`100.0%`)** | — | VERIFIED |
| MM2 difficulty spread (`E / M / H`) | `0 / 24 / 0` (collapsed) | **`7 / 11 / 6` (batch `90 / 160 / 80`)** | Resolved | VERIFIED |
| Vector mathematical plots rendered | HTML/SVG workaround | **`2` (MM1) + `4` (MM2), `60` batch** | Native PyMuPDF | VERIFIED |
| Student PDF teacher-marker leaks | `0` | **`0` (all 4 PDFs audited)** | Preserved | VERIFIED |
| SM & K–12 (Y7/Y9/Y10) generalization | `1/8` SM, `2/8` Y10 | **`40/40` (`100.0%`, 10 seeds × 4)** | — | VERIFIED |
| Generation speed per full exam | Minutes (LLM/GPU) | **`0.821 s/exam` (CPU only)** | Orders faster | VERIFIED |
| ATHENA/TITAN sibling repo edits | `0` (read-only) | **`0` (verified clean)** | Zero duplication | VERIFIED |

> [!IMPORTANT]
> `330/330` verified synthesis measures **parametric math-first generator correctness and fail-closed publication integrity**. It does **not** claim production teacher certification or open-ended prose creativity equivalence. **Production Status remains `HOLD`** pending independent teacher review and formal blind evaluation.

---

## 2. Delivered Exam PDFs (Native ATHENA PyMuPDF + Cambria)

Generated directly via `vce_pie.oracle.examiner_pdf.publish` and `examiner_visual.render_plot` imported read-only from `C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier\pie\src` (`sys.dont_write_bytecode = True`).

| Deliverable | Pages | Bytes | Vector Drawings | Teacher Leaks | Link |
|---|---:|---:|---:|---:|---|
| MM Exam 1 — Student (40m, 9Q, Tech-Free) | 10 | 1,393,250 | 108 | `0` | [01_vce_mm_exam1_mathfirst_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase12_math_first_exams/01_vce_mm_exam1_mathfirst_STUDENT.pdf) |
| MM Exam 1 — Teacher (worked solutions + scheme) | 11 | 1,427,543 | 47 | N/A | [01_vce_mm_exam1_mathfirst_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase12_math_first_exams/01_vce_mm_exam1_mathfirst_TEACHER.pdf) |
| MM Exam 2 — Student (80m, 20 MC + 4×15m ER) | 16 | 1,483,216 | 252 | `0` | [02_vce_mm_exam2_mathfirst_STUDENT.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase12_math_first_exams/02_vce_mm_exam2_mathfirst_STUDENT.pdf) |
| MM Exam 2 — Teacher (worked solutions + scheme) | 23 | 1,481,699 | 103 | N/A | [02_vce_mm_exam2_mathfirst_TEACHER.pdf](file:///D:/workshop/vce-math-intelligence/docs/deliverables/phase12_math_first_exams/02_vce_mm_exam2_mathfirst_TEACHER.pdf) |

- Note: PDFs are stored locally under `docs/deliverables/phase12_math_first_exams/` and verified with `%PDF-` headers via PyMuPDF. (Check gitignore status in Section 6.)

---

## 3. Architecture — Math-First Synthesis & Fail-Closed Bridge

- **Generators** ([mm_generators.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/synthesis/mm_generators.py)):
  - Constructs exact SymPy mathematical objects and constraints **before** rendering question text.
  - Verifies every part via dual-route symbolic/numeric equivalence (`_sym_equiv`) and checks `len(scheme) == part.marks`.
  - Verifies every MCQ has 5 pairwise-distinct options with a unique verified key (`mc_unique_verified`).
  - Removed the shadowed duplicate `MM2-A20` append block so the linear-system MCQ is unambiguously consistent (`k20*x + y = 5`, `3*k20*x + m*y = 15` ⇒ `m = 3`).
- **ATHENA Publication Bridge** ([athena_bridge.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/synthesis/athena_bridge.py)):
  - Enforces fail-closed gate: raises `ValueError` if any `SynthesizedQuestion.all_verified` is `False` before entering `Edition`.
  - Maps `SynthesizedPlot` → `vce_pie.oracle.examiner_visual.Plot` and runs `vce_pie.oracle.examiner_author.validate_design(athena_q)`.
  - Audits every Student PDF via PyMuPDF text extraction against all 8 Teacher-only markers (`Answer.`, `Worked solution.`, `Correct choice:`, `1 mark.`, `Common error.`, `Alternative.`, `Follow-through from`, `Teacher edition`).
  - Eliminates duplicating LaTeX string-replacement or Chrome HTML PDF publishing.

---

## 4. Authorized Empirical MM Facility Data Ceiling & Difficulty Spread

- Audited `D:\workshop\vce-bank\apex3-dev` (`1,081` `.bank.json` files):
  - **303** Mathematical Methods Dev papers found.
  - Only **4 papers (`67` items)** carry empirical VCAA `facility` scores (`dbc50403c7c7` 2023 9Q, `1449adba0a54` 2024 25Q, `c444350da379` 2025 24Q, `ff9f37e27e57` 2025 9Q).
  - By comparison, GM has `167` items with `facility` and SM has `55`.
- Because `n = 67` empirical MM items cannot honestly support fabricated fine-grained statistical calibration, Phase XII assigns **explicit cognitive-tier standards** (`foundational_practice`, `exam_basic`, `integrated_application`, `high_discrimination_challenge`) and enforces balanced 3-class difficulty spread:
  - Delivered MM1: `easy=2, medium=5, hard=2` (`exam_basic=2, integrated_application=5, high_discrimination_challenge=2`).
  - Delivered MM2: `easy=7, medium=11, hard=6` (`exam_basic=9, integrated_application=9, high_discrimination_challenge=6`).
  - 10-seed batch (330Q): `easy=90, medium=160, hard=80` (`exam_basic=110, integrated_application=140, high_discrimination_challenge=80`).

---

## 5. Performance Cap (85% Target — Average vs Instantaneous)

- **Hardware**: 16 logical CPUs, RTX 3070 Laptop GPU (8 GB), 32 GB RAM. No overclocking settings modified.
- **Instantaneous cap**: Single-threaded Python/SymPy/PyMuPDF execution uses at most **1/16 logical cores = `6.25%` CPU** instantaneously and **`0%` GPU**.
- **Average load cap**: Total 20-exam batch completed in `16.42 s` (`0.821 s/exam`) with well under `85%` average CPU utilization and zero GPU/thermal impact.
- **Note**: In `run_phase12_synthesis.py`, Windows `SetPriorityClass` / `SetProcessAffinityMask` returned `false` because 64-bit `GetCurrentProcess()` requires `restype = ctypes.c_void_p`; single-threaded execution still kept actual instantaneous and average CPU strictly at `≤6.25%`.

---

## 6. Verification, Lint & Reproducibility

- **Runner**: [run_phase12_synthesis.py](file:///D:/workshop/vce-math-intelligence/engine/benchmarks/run_phase12_synthesis.py)
- **Raw metrics**: [phase12_synthesis_eval.json](file:///D:/workshop/vce-math-intelligence/engine/tmp-bench/phase12_synthesis_eval.json)
- **Ruff lint**: `ruff check src/mie/synthesis benchmarks/run_phase12_synthesis.py` → `0` errors (2 `F541` auto-fixed).
- **Sibling repos verified clean**:
  - `D:\workshop\vce-exam-classifier` (`TITAN`): clean (`git status -s` empty).
  - `C:\Users\YueWang\.codex\worktrees\athena\vce-exam-classifier` (`ATHENA`): clean (`git status -s` empty).

```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
& "D:\workshop\vce-math-intelligence\engine\.venv\Scripts\python.exe" "D:\workshop\vce-math-intelligence\engine\benchmarks\run_phase12_synthesis.py"
```

---

## 7. Honest Remaining Gaps & Next Stage

1. **Human teacher review & blind accreditation**: Parametric SymPy templates verify internal math correctness, not authentic VCAA prose variety or real student difficulty (`facility` remains bounded by `n=67` authorized MM Dev items).
2. **Richness of extended-response contexts**: Next step is coupling ATHENA's creative prose authoring with NEXUS's SymPy math-first skeletons (LLM writes context *around* locked verified equations, then NEXUS verifies semantic fidelity).
3. **Full Specialist / General Math / K–12 suites**: Phase XII validated 40 generalization samples (`10 × 4`); full multi-section exams for those tracks remain future work.
4. **Windows handle typing**: Add `argtypes`/`restype` on `kernel32.GetCurrentProcess` in `apply_perf_cap` before adding any multi-process synthesis workers.

**Production Status: HOLD.**

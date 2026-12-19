# ADR-020: Autonomous Exam Studio, Multi-Model Scheduling & GPU Resource Guard

- **Status**: Accepted (Research & Local Verification Stage; `Production Status: HOLD`)
- **Date**: 2026-12-18
- **Predecessor**: [ADR-019-pedagogy-frontier-intrinsic-difficulty-and-closed-loop.md](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-019-pedagogy-frontier-intrinsic-difficulty-and-closed-loop.md) (`Phase X PEDAGOGY FRONTIER`)

## 1. Context & Architectural Problem

Phase X established open-model competition (`Qwen3-Embedding-0.6B`, `Phi-4-mini`, `OmniEdu-Pro-4B`, `Qwen3-8B`), position-free difficulty prediction (`r = +0.4173`), and 10-dimension teacher evaluation, yet had two critical gaps:

1. **Non-Autonomous Evaluation Fixtures**: End-to-end closed-loop exams relied on pre-authored revised candidates, worked solutions, and marking guides, rather than dynamic model-authored -> answer-isolated blind solving -> autonomous revision -> separated Student/Teacher PDF publication.
2. **Calibration Generalization & Shared-GPU Safety**: Pooled IRT difficulty (`189` Dev 2023–2024 items) achieved `r = +0.3972` overall on `100` unseen 2025 VCE items, but scored only `r = +0.0939` on Mathematical Methods (`n = 33`), while sequential 8 GB RTX 3070 inference could contend with sibling `TITAN` OCR processes or hit Windows WDDM PCIe spillover at `-ngl 99`.

## 2. Decisions

1. **Zero Pre-Written Closed-Loop Exam Studio ([autonomous_loop.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/studio/autonomous_loop.py))**:
   - Implemented `AutonomousExamStudio` drafting directly from read-only `ATHENA vce_pie` kernels (`PYTHONDONTWRITEBYTECODE=1`) and `OmniEdu-Pro-4B`, recovering LaTeX-unescaped or truncated JSON outputs via `_parse_lenient_json_dict` + 1 automatic repair retry and `_safe_author_chat` timeout protection.
   - Added atomic `answer_format_hints`, anti-prose validation in `_extra_blueprint_defects`, `>= 1` mark/sub-part enforcement, and non-leaking revision critiques (redacting blind solver answers so authors re-derive independently from first principles).
   - Added explicit 4-way failure root-cause classification (`_classify_failure_root_cause`: `author_math_or_structure_error`, `blind_solver_abstention`, `verifier_format_mismatch`, `pedagogical_or_blueprint_defect`).

2. **RTX 3070 8 GB Multi-Model Specialist Scheduler & GPU Guard ([scheduler.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/studio/scheduler.py))**:
   - Orchestrates four open-weight models strictly sequentially (`n_parallel=1`, `-np 1`): `Qwen3-Embedding-0.6B` (calibration & originality cosine `< 0.90`), `Phi-4-mini-instruct` (instructional tier & grade screening + deterministic `check_anti_inflation_tier`), `OmniEdu-Pro-4B` (authoring & revision), and `SymPy CAS + Qwen3-8B` (strictly answer-isolated blind solver with `"working"`-first JSON schema + 10-dimension teacher audit).
   - Added `query_gpu_status()` and `wait_for_gpu_vram()` polling both free VRAM (`>= 5800 MiB` for 4B/8B models; `>= 2500 MiB` for 0.6B/3.8B) and GPU utilization (`<= 40%`), yielding cleanly without disturbing external `TITAN` jobs. Added a safe Windows WDDM layer cap (`safe_ngl`) for `qwen3-8b` when free VRAM `< 7200 MiB`.
   - Upgraded verification equivalence (`_answers_mathematically_equivalent`, `_mc_answer_matches`, and explicitly gated `_sympy_antiderivative_equiv` for antiderivative prompts) to normalize canonical LaTeX, resolve MC option bodies without matching ambiguous duplicate distractors, and check permutation-invariant multi-root sets.

3. **Subject-Calibrated Difficulty & Mathematical Methods Symbolic Head ([scheduler.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/studio/scheduler.py), [standards.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/studio/standards.py))**:
   - Codified empirical VCAA Dev norms across GM (`167`), MM (`67`), and SM (`55`) in `vcaa_standards_v1.json` and defined 6 `ExamBlueprintSpec` curricula (`vce_mm_exam1`, `vce_mm_exam2`, `vce_sm_comprehensive`, `k12_year7`, `k12_year9`, `k12_year10`).
   - Fitted `SubjectSpecificIRTCalibrator` strictly on `189` Dev 2023–2024 items (`subject_irt_v1.json`): subject-specific embedding-IRT heads for `GM`/`SM` (`>= 45` items, `>= 3` papers) plus a shrunk 4-feature symbolic cognitive-load head (`extract_symbolic_cognitive_features`) for low-N subjects (`25 <= n < 45`, Mathematical Methods). Verified on `100` 2025 VCE holdout items: All-100 Pearson `r` improved `0.3972 -> 0.5236` (`rho: 0.4706 -> 0.5194`) and Mathematical Methods `r` improved `0.0939 -> 0.2076` (`rho: 0.1953 -> 0.2431`).

4. **Separated Vector-SVG & Headless-Chrome PDF Publishing ([publisher.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/studio/publisher.py))**:
   - Built pure-Python SymPy/NumPy vector SVG generators (`function_plot`, `shaded_area`, `argand_circle`, `right_triangle`, `normal_curve`, `data_table`) and enforced Student/Teacher HTML isolation before rendering printable PDFs via Chrome headless `--print-to-pdf`.

## 3. Consequences

- All Phase XI components live cleanly inside `engine/src/mie/studio/`, leaving Split v4, immutable CC1, untouched `TITAN`/`ATHENA` repositories, formal `0/10 BLOCKED`, `0` paid API calls, and **`Production Status: HOLD`** intact.
- Reverting `HEAD` (`git revert --no-commit HEAD`) cleanly restores Phase X without schema or data loss.

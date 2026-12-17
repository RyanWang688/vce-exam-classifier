# ADR-018: SOPHIA Psychometric Item Difficulty, CAS-Coupled Quality Vetting & Criterion Rubric Grading

- **Status**: Accepted (`Operation NEXUS — Phase IX: SOPHIA`)
- **Date**: 2026-12-17
- **Branch**: `feature/mathematical-intelligence-engine`
- **Contract**: [sophia-educational-intelligence-v1.md](file:///D:/workshop/vce-math-intelligence/docs/contracts/sophia-educational-intelligence-v1.md)
- **Production Gate**: **HOLD** (`0/10` formal ATHENA blind challenge remains `BLOCKED`; 2025 unexposed Dev bank has no author marking keys; Cohort psychometric difficulty (`rho=+0.4694`) is strong for screening/blueprint ordering and still reflects VCAA cohort calibration rather than multi-population IRT)

## 1. Context & Problem Statement

In Phase VIII (`PROMETHEUS`, `77eaf42`), neuro-symbolic fusion lifted 120-mark Permanent Dev Exam performance to **`79.0/120`**, yet revealed three fundamental educational intelligence gaps blocking ATHENA co-design and professional VCE assessment:

1. **Uncalibrated Difficulty Prediction (`r = -0.1691`)**: Zero-shot `Omni-Edu-Pro-4B` Likert tier estimation (`1..5`) collapsed `10/12` items into Tier 3 (and `33/33` items into Tier 3 in follow-up), failing to track empirical VCAA cohort `facility`.
2. **Permissive LLM Vetting & Blind Grading Flaws**:
   - Unassisted LLM vetting missed a divergent improper PDF normalization trap ($\int_0^\infty k x^2\,dx \to \infty$ in `vet_flawed`, `1/2`).
   - Legacy [blind_grader.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/service/blind_grader.py) granted all-or-nothing part marks based primarily on final-expression equivalence, embedded hardcoded `problem_id` special cases (`df6c4dfe21f6:Section B:2d`, `Section B:5d`), and failed to separate Method (`M`), Answer (`A`), and Justification/Explanation criteria.
3. **Service Exposure Gap**: Educational endpoints existed on `PedagogicalMathService` methods without FastAPI HTTP routes for runtime ATHENA consumption.

## 2. Architectural Decisions

### 2.1 Multi-Construct Educational Psychometrics (`engine/src/mie/sophia/psychometrics.py`)

We decouple educational item difficulty into five explicit, non-conflated constructs in `DifficultyAssessmentReport`:
- **Empirical Cohort Facility & 1PL Logit IRT** (`predicted_facility` $\hat{p} \in [0.05, 0.98]$, `irt_difficulty_logit` $\hat{b} = \ln\frac{1-\hat{p}}{\hat{p}}$, Fisher/epistemic `uncertainty_se`, quantile-mapped `calibrated_difficulty_tier` and `difficulty_3class`), trained via Ridge-regularized LOPO-CV (`CognitiveIRTCalibrator`) strictly on Dev papers (`calibration_v1.json`).
- **Intrinsic Structural Complexity (`structural_complexity_score`)**: Deterministic AST operator depth, constraint count, symbol parameter count, sub-parts, and justification syntax (`extract_structural_features`), explicitly toggleable (`include_exam_position: bool = False`) to separate math content difficulty from VCAA paper order.
- **Eight-Dimensional Cognitive Demand Profile (`CognitiveDemandProfile`)**: Procedural vs conceptual load, chain depth, misconception trap density, representation translation, CAS friction, prerequisite breadth, visual load, and model-estimated cohort pass percentage.
- **Time & Syllabus Load (`TimeCurriculumLoad`)**: Expected minutes (`1.5 min/mark`), Tech-Free vs CAS suitability, `out_of_syllabus_risk`, and `time_pressure_index`.
- **Subjective Teacher Tier vs Cohort Ability Note**: Explicitly isolates subjective `1..5` expert ratings from empirical cohort difficulty.

**Key Empirical Architecture Selection (`Exp 1`)**:
- Evaluating 9 models on **289 Dev VCAA items** (LOPO-CV) and **33 unseen 2025 Mathematical Methods items** (`ff9f37e27e57` + `c444350da379` temporal holdout trained strictly on pre-2025 Dev items) showed:
  - Cleaning Pairwise Bradley-Terry anchors from garbled OCR (`1449adba0a54`: `57.58%` order consistency) to verified clean items (`dbc50403c7c7`: `77.58%` consistency) improved internal pairwise judge consistency by `+20.0 pp`.
  - However, 4B Pairwise Bradley-Terry still drifted upward on multi-part Exam 2 items (`rho=+0.1944`, `MAE=0.1900`, ~14s/item), whereas **`Cognitive-IRT`** (fusing `Omni-Edu-Pro-4B` cognitive pass-percentage estimation with calibrated `CognitiveIRTCalibrator` logits) achieved **`Spearman rho = +0.4694` (`Pearson r = +0.301`, 95% CI `[+0.0664, +0.5907]`, `MAE = 0.1253`, `tier_within_1 = 87.88%`)** with `include_exam_position=True` and **`rho = +0.2941`, `MAE = 0.1301`, `tier_within_1 = 87.88%`** purely content-only (`use_pairwise=False` by default, keeping Pairwise Bradley-Terry optional when `use_pairwise=True`).

### 2.2 CAS-Coupled Item Vetting & Whole-Exam Blueprint Auditor (`engine/src/mie/sophia/exam_evaluator.py`)

- **`CasSolvabilityPrecheck`**: Deterministically executes SymPy improper-integral divergence checks ($\int_a^\infty f(x)\,dx$), real log/radical empty-domain contradictions, Tech-Free decimal conflicts, and VCAA 2023–2027 Study Design out-of-syllabus detection (`Argand`, `de Moivre`, `Euler's method`, `2nd-order ODE`), overriding permissive LLM outputs (`epistemic_status="proved_incorrect"`, `blocking`) whenever a symbolic defect is proven.
- **`WholeExamEducationalEvaluator`**: Evaluates an entire paper (`ExamBlueprintEvaluationReport`) for VCAA time/mark alignment (`40m / 60min`, `80m / 120min`), Area of Study balance, predicted 3-class difficulty distribution, Spearman difficulty gradient across question order, Tech-Free conflicts, and blocking defects.

### 2.3 Zero-Hardcoded-ID `RubricEvidenceGrader` & Legacy Audit (`engine/src/mie/sophia/rubric_grader.py`)

- `GenericTypstRubricParser` decomposes arbitrary `#mark[part][row]` criteria into typed `RubricCriterion` atoms (`method`, `answer`, `justification`, `domain_boundary`, `diagram_feature`) with zero hardcoded `problem_id` special cases.
- `RubricEvidenceGrader` evaluates both `answer_latex` and `SolvedPartResult.steps` cleanly (guarded against long English prose SymPy blowups), refusing justification/method credit for bare single-letter outputs while awarding legitimate partial method marks.
- Auditing `athena_blind_frozen_phase8_prometheus.json` confirmed that legacy `blind_grader.py` over-credited `+23.0` marks (granting full `M+A` credit on final-expression matches without derivation evidence) and under-credited `-4.0` partial method marks (`79.0/120` legacy -> `60.0/120` strict generic rubric).

### 2.4 Evidence-Driven Prompt-Budget Control (`engine/src/mie/prometheus/solver.py`)

- Forcing `working_steps` and `sympy_check` fields in `_SYSTEM_PROMPT` on 4B (`PROMETHEUS v8.1`) gained `+3.5` method marks on three short problems (`d5530e4be9cf:-:1`, `:-:3`, `Section B:5`) under `RubricEvidenceGrader`, yet overflowed completion token budgets on long 5-part Section B problems (`abstained=3` vs `1`), dropping total scores from `79.0 -> 53.0` (legacy) / `60.0 -> 49.5` (rubric).
- **Decision**: Retain optional `working_steps` and safe AST-whitelisted `_run_safe_sympy_check` parsing in `solver.py`, while keeping `v8.0`'s compact `_SYSTEM_PROMPT` JSON schema as default and archiving `athena_blind_frozen_phase9_sophia.json` as an honest empirical ablation.

### 2.5 Live ATHENA HTTP Integration (`engine/src/mie/api/app.py`, `service/pedagogical.py`)

- Exposed Endpoints 10–14 under `/v1/sophia/{curriculum-alignment,estimate-difficulty,diagnose-student,vet-item,evaluate-exam}` returning standardized `MathServiceEnvelope` responses with teacher/admin auth and strict Pydantic schemas.

## 3. Rollback & Preservation

- `calibration_v1.json`, `engine/src/mie/sophia/*`, `/v1/sophia/*` routes, and solver/service additions are modular and backward-compatible. Reverting via `git revert --no-commit HEAD` cleanly restores Phase VIII (`77eaf42`) without affecting CC1, Split v4 schemas, or ATHENA/TITAN repositories.

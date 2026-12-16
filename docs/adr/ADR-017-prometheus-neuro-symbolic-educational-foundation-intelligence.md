# ADR-017: PROMETHEUS Neuro-Symbolic Mathematical & Educational Foundation Intelligence

- **Status**: Accepted (`Operation NEXUS — Phase VIII: PROMETHEUS`)
- **Date**: 2026-12-16
- **Branch**: `feature/mathematical-intelligence-engine`
- **Production Gate**: **HOLD** (research & local evaluation candidate; formal blind grading `0/10 BLOCKED`, telemetry/calibration & independent evaluation gates incomplete)

## 1. Context & Problem Statement

Through Phase VI (`SAPIENCE`, `cc9525e`) and Phase VII (`NOESIS`, `44f5288`), deterministic symbolic orchestration and executable theorem search raised clean formula parsing (`>95%` tests, `2,100/2,100` math regression) and prevented false-proof hallucinations, yet real multi-part VCE Mathematical Methods exam solving remained capped at **`8.0/120` (`6.67%`)** in Phase VI and **`23.5/120` (`19.58%`)** in Phase VII under unified Typst rubric grading:

1. **Deterministic Pattern Exhaustion**: Hard-coded extractors (`WholeQuestionSolverOrchestrator`, `SemanticProblemCompiler`, `ExecutableTheorem`) could not generalize reliably across contextual VCE modelling word problems (trees/rates/Ferris wheel kinematics, multi-step parameter constraints) or complex compound prompts.
2. **Visual & Diagram Blindness**: Every diagram-dependent question in the 120-mark regression (`4/4` questions worth `28/120` marks) was forced to abstain (`0.0/28`), because `VisualMathEvidence` required external/manual coordinate annotation rather than direct multimodal image comprehension.
3. **Pedagogical Cognition Deficit**: Deterministic knowledge graphs alone lacked natural-language VCE misconception diagnosis (distinguishing `M` vs `A` marks and Socratic scaffolding) and ATHENA curriculum/quality review capabilities.

At the same time, deploying raw open LLMs without symbolic discipline proved unsafe or insufficient on RTX 3070 Laptop 8 GB VRAM:
- Pure math reasoning checkpoints without vision or multi-part JSON discipline solved MC computation (`Qwen3-4B-Thinking-2507` `21.0/120`, `OpenMath-Nemotron-1.5B` `12.0/120`) while scoring **`0.0/28`** on diagrams and missing extended-response structures.
- Unverified multimodal `Omni-Edu-Pro-4B (+Vision)` reached **`51.0/120` (`42.5%`)**, but emitted `2` false proofs (`false_proof_tags=2`) and occasional formatting/budget truncation failures.

## 2. Architectural Decisions

### 2.1 Local CUDA Open-Model Serving (`engine/src/mie/prometheus/runtime.py`)

We deploy open-weight, commercially permissive GGUF quantized models locally via `ggml-org/llama.cpp` Windows CUDA `b13358` (`llama-server.exe`) bound strictly to loopback (`127.0.0.1` / `localhost`, validated by `validate_loopback_url`), preserving zero external API traffic and zero data egress:

| Model Key | Quantization / Upstream Repo | License | Verified Disk Size | Initial Load VRAM (8 GB GPU) | Measured Decode Speed | Role in PROMETHEUS |
|---|---|---|---:|---:|---:|---|
| `omni-edu-pro-4b` | `Q4_K_M` + `F16 mmproj` (`OpenDCAI/Omni-Edu-Pro-4B-GGUF`) | `apache-2.0` | `2,708.8 MB` + `672.4 MB` | `7,718 / 8,192 MiB` | `42.95 tok/s` | Primary Multimodal Solver & VCE Educator |
| `qwen3-4b-thinking-2507` | `Q4_K_M` (`unsloth/Qwen3-4B-Thinking-2507-GGUF`) | `apache-2.0` | `2,497.3 MB` | `7,450 / 8,192 MiB` | `46.87 tok/s` | Pure-Text Reasoning Competitor Benchmark |
| `openmath-nemotron-1.5b` | `Q4_K_M` (`bartowski/nvidia_OpenMath-Nemotron-1.5B-GGUF`) | `cc-by-4.0` | `986.0 MB` | `5,298 / 8,192 MiB` | `120.69 tok/s` | Fast Compact Symbolic/MC Competitor Benchmark |

Engineering safeguards in `LocalLlamaServerManager`:
- Subprocess output is redirected to temporary log files instead of `stdout=subprocess.PIPE` to avoid the 64 KB Windows pipe deadlock during `mmproj` shader compilation; `startup_timeout_s=90.0` accommodates cold CUDA initialization.
- Model artifacts live under gitignored `engine/tmp-models/` with SHA-256 verification tracked in `manifest.json`.

### 2.2 PROMETHEUS Three-Stage Neuro-Symbolic Solver (`engine/src/mie/prometheus/solver.py`)

`PrometheusNeuroSymbolicSolver` (`engine_version="mie-prometheus-v8.0"`) pairs foundation-model mathematical & visual reasoning with deterministic symbolic certification:

1. **Stage 1 — Multimodal Reasoning + Structured Extraction (`_call_with_budget_recovery`, `_sanitize_latex_json`, `_extract_parts_map`)**:
   - Encodes up to `max_images=4` local TITAN diagram PNGs as base64 data URLs (`encode_image_data_url`), resolves inline `graph.mc_options`, and runs `enable_thinking` when needed, automatically issuing a non-thinking follow-up recovery pass if a response exhausts `thinking` tokens without emitting `</think>` JSON.
   - Sanitizes unescaped LaTeX backslashes before `json.loads` (`_JSON_BAD_ESCAPE_RE` preserving `\\`, `\"`, `\n`, `\t`, etc. so `\frac` is never corrupted into `\x0c`), coerces flat/list/prose outputs to per-part mappings, and enforces `UnsafeMathInputError` input guards.
2. **Stage 2 — Independent SymPy + NOESIS Verification (`IndependentProofCertifier`)**:
   - Cross-checks model answers deterministically via SymPy / `IndependentProofCertifier` + `NOESIS` symbolic planner when applicable, without blindly overriding unverified parts or allowing SymPy to accept unsafe strings.
3. **Stage 3 — Calibrated Self-Correction & Conservative Epistemic Tagging**:
   - Runs a targeted single self-correction turn when symbolic checks detect a provable discrepancy.
   - Strictly assigns `PROVED_CORRECT` only when deterministic symbolic verification certifies all parts; otherwise reports `NUMERICALLY_PLAUSIBLE_UNPROVED` or fail-closed `ABSTAINED_HONEST`.
   - Continues fail-closed abstention whenever `requires_visual_context=True` and neither image files nor verified `VisualMathEvidence` are attached, or when upstream `formula_evidence_clean=False`.

### 2.3 VCE Educational Intelligence & Service Extensions (`engine/src/mie/prometheus/educator.py`, `service/pedagogical.py`)

- `VceEducationalIntelligence` combines the local open educational model with deterministic `VCEKnowledgeGraph` prerequisite/strategy lookup (`build_default_vcaa_knowledge_graph`) to provide three Pydantic-validated service methods on `PedagogicalMathService`:
  1. `analyze_curriculum_alignment` (`CurriculumAlignmentReport`)
  2. `diagnose_student_work` (`StudentDiagnosisReport`: separating `method_soundness`, `estimated_method_marks`, `estimated_answer_marks`, `misconception_category`, and Socratic hints)
  3. `review_pedagogical_quality` (`PedagogicalQualityReport`)

### 2.4 Security, Runtime Isolation & Unified Grader Hygiene (`service/blind_coordinator.py`, `service/blind_grader.py`)

- `_RuntimeIsolationMonitor` (`sys.addaudithook`) enforces `external_network_connect_calls == 0` by permitting `socket.connect` **only** to `127.0.0.1` / `localhost` on explicitly whitelisted `allowed_loopback_ports`, failing closed on any other IP/host/port.
- `ExternalBlindGradingCoordinator` extends strict rubric comparison to exact mark-weighted `/120` scoring (`marks_available`, `marks_earned`), Typst `times`, inline `\(...\)` stripping, interval regex fix `[a-zA-Z]`, `(x, y)` tuple matching, `x = 1, x = 7` multi-root normalization, and `UnsafeMathInputError` resilience.

## 3. Consequences, Limitations & Rollback

### Positive
- Unified 120-mark VCE Exam Permanent Dev Regression jumped from **`8.0/120` (SAPIENCE)** and **`23.5/120` (NOESIS)** to **`79.0/120` (`65.83%`)**, with **`0` false proof tags**, **`0` missed goal tags**, and **`3/4` diagram questions (`14.0/28` marks)** earning credit (`0/4` previously).
- Unexposed 2025 VCAA Dev generalization (`19Q`) expanded solver coverage **5x**, from **`3/19` (NOESIS: 2 solved, 1 partial)** to **`15/19` (PROMETHEUS: 13 solved, 2 partial, 34 solved parts)**.
- Student misconception diagnosis reached **`4/4`** (`Omni-Edu-Pro-4B`) vs **`1/4`** (`OpenMath-Nemotron-1.5B`).

### Honest Negative Findings & Constraints Preserved
- **Zero-Shot Difficulty Uncalibrated**: Zero-shot `Omni-Edu-Pro-4B` difficulty tiers correlated at `r = -0.1691` against true VCAA cohort `facility` (`exp3_educational_eval.json`), clustering at Tier 3; psychometric difficulty calibration remains future work.
- **Vetting & Section B Reasoning Gaps**: Uncalibrated zero-shot vetting missed an improper-PDF normalization trap (`1/2`), and multi-step Section B kinematics / conditional probability / parametric cases still lost `41/120` marks.
- **Production Gate**: Remains **`HOLD`**; formal `0/10` ATHENA blind evaluation and external grading on the unexposed 2025 19Q dev slice (no author keys in `apex-dev`) remain open.
- **Rollback**: All Phase VIII code is isolated inside `engine/src/mie/prometheus/` plus surgical extensions in `blind_coordinator.py`, `blind_grader.py`, `pedagogical.py`, and `noesis/{compiler,planner}.py`; reverting cleanly restores Phase VII commit `44f5288` (`git revert --no-commit <phase8-commit>`) without touching CC1, SQLite schemas, or TITAN/ATHENA repositories.

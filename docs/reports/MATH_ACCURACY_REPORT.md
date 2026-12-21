# Mathematical Accuracy & QA Verification Report

## 1. Epistemic Verification Architecture

`mie.math_engine.MathVerificationEngine` replaces brittle string normalization and naive numerical sampling with a bounded **LaTeX / OMML AST parser** (`parse_math_expression`, `parse_omml_to_latex`), **SymPy** symbolic proof engine (`continuous_domain`, `simplify`, `trigsimp`, `expand`, `solveset`, `limit`, `Matrix`), and **50-digit `mpmath` numerical counterexample search**.

Every verification returns a structured `VerificationResult` with an explicit 4-state `VerificationEpistemicStatus`:

| Status | Semantics | Downstream Promotion Policy |
|---|---|---|
| `proved_correct` | Symbolic proof closed **and** natural/specified domain agrees | Eligible for `PENDING_TEACHER_REVIEW` |
| `proved_incorrect` | Domain mismatch, symbolic contradiction, solution-set diff, or counterexample | Rejected / routed to targeted repair |
| `numerically_plausible_unproved` | At least 8 valid 50-digit interior sample points matched, symbolic proof inconclusive | Never marked `proved_correct`; requires secondary review |
| `unverifiable` | Unparseable syntax, unsupported construct, empty interior samples, or missing answers | Blocked from silent promotion; routed to review |

---

## 2. Domain-Trap & Symbolic Verification Benchmark (200 Cases)

Executed via `uv run python benchmarks/bench_math_engines.py` across **200 cases** (`120` equivalence pairs including domain traps, `30` derivatives, `20` definite integrals, and `30` equations/inequalities):

| Engine | Total Cases | Verified Cases | Unverifiable | Accuracy (Verified / Overall) | False Positives | False Negatives | Latency P50 / P95 / P99 (ms) |
|---|---|---|---|---|---|---|---|
| **`MathVerificationEngine` (`mie.math_engine`)** | **200** | **200** | **0** | **1.0000 (100%)** | **0** | **0** | **13.90 / 82.30 / 4526.11** |
| Naive 5-Point Numeric Baseline (`_baseline_numeric_only_equiv`, equiv subset only) | 120 | 120 | — | 0.8667 (86.67%) | **16** | — | — |

### Key Domain Traps Caught (`0` False Positives)
- **Removable discontinuity**: `\frac{x^2-9}{x+3}` vs `x-3` $\rightarrow$ `proved_incorrect` (domain mismatch at $x = -3$).
- **Logarithm negative-domain trap**: `\ln(x^2)` vs `2\ln(x)` and `\log(xy)` vs `\log(x)+\log(y)` $\rightarrow$ `proved_incorrect` on $\mathbb{R}$ when `positive_assumptions=False`.
- **Radical sign trap**: `\sqrt{x^2}` vs `x` $\rightarrow$ `proved_incorrect`; `\sqrt{x^2}` vs `|x|` $\rightarrow$ `proved_correct`.
- **Piecewise continuity & differentiability** (`verify_piecewise_continuity`): Left/right branch isolation around boundary $k \pm 10^{-5}$ catches piecewise discontinuities and sharp corners without triggering SymPy's `limit(Piecewise)` single-branch bug.
- **Matrix, Recurrence & Figure Anti-Leak** (`verify_transition_steady_state`, `verify_recurrence_term`, `verify_figure_consistency`, `verify_question_package`): Validates Markov steady-state $TS = S$ and $\sum S = 1$, first-order linear recurrences $u_{n+1} = r u_n + d$, viewport visibility across 41 sample points, declared vertical asymptotes, pairwise distinctness of multiple-choice options, sub-part mark totals, and leaks of answer coordinates in plot labels.

---

## 3. End-to-End Question Generation QA Benchmark (`vce_bench_v1`)

Executed via `uv run python benchmarks/run_qa_benchmarks.py` across **30 reproducible tasks** spanning all 5 VCE Mathematics subjects (`Mathematical Methods`, `Specialist Mathematics`, `General Mathematics`, and `Foundation Mathematics` tasks in `build_vce_bench_v1_tasks`), comparing baseline prompting against `AutonomousGenerationPipeline` using `DeterministicMockProvider` profiles (`mock-pro-v1` cleanly aligned, and `mock-noisy-25pct` injecting simulated math/format faults at rate `0.25`):

| Strategy (`Model Profile`) | Succeeded / Total | Rejected | Verification Coverage | Unverified Ratio | Verified Math Correctness | JSON Schema Compliance | Curriculum Align | Mark Consistency | Rule Traceability | First-Pass Yield | Cost / Qualified (USD) | Latency P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `SinglePrompt-Unverified` (`mock-noisy-25pct`) | 19 / 30 | 11 | 1.0000 | 0.0 | **0.8947** | 0.6333 | 1.0000 | 0.8947 | 0.0000 | 0.6333 | \$0.000242 | 0.11 / 19.91 |
| `PromptWithRetry-NoParam` (`mock-noisy-25pct`) | 2 / 30 | 28 | 1.0000 | 0.0 | **1.0000** | 0.0667 | 1.0000 | 1.0000 | 1.0000 | 0.0667 | \$0.026135 | 93.86 / 116.63 |
| `Hybrid-17Stage-Pipeline` (`mock-pro-v1`) | 19 / 30 | 11 | 1.0000 | 0.0 | **1.0000** | 0.6333 | 1.0000 | 1.0000 | 1.0000 | 0.5000 | \$0.003715 | 143.36 / 316.25 |
| `Hybrid-17Stage-Pipeline` (`mock-noisy-25pct`) | 14 / 30 | 16 | 1.0000 | 0.0 | **1.0000** | 0.4667 | 1.0000 | 1.0000 | 1.0000 | 0.3000 | \$0.005427 | 130.14 / 267.41 |

### Observed Rejection & Fault Interception Clusters
- **`SinglePrompt-Unverified` (`mock-noisy-25pct`)**: Failed to intercept wrong math on succeeded items (`verified_math_correctness = 0.8947`, `unverified_or_wrong_math: 2`), `schema_invariant_violation: 11`, and had `0.0` rule-version traceability.
- **`PromptWithRetry-NoParam` (`mock-noisy-25pct`)**: Without parametric variation, 22 / 30 attempts were intercepted by the `QuestionDeduplicator` duplicate gate (`near_duplicate_detected: 22`, `schema_invariant_error: 5`, `missing_required_figure: 1`), dropping yield to `2 / 30`.
- **`Hybrid-17Stage-Pipeline` (`mock-pro-v1`)**: `100%` (`1.0000`) math correctness, schema invariants, curriculum alignment, mark consistency, provenance completeness, and rule traceability; all 11 rejections (`near_duplicate_detected: 11`) occurred when deterministic benchmark seeds exhausted unique variants in repeated topic slots rather than leaking duplicates.
- **`Hybrid-17Stage-Pipeline` (`mock-noisy-25pct`)**: Intercepted all noisy math/schema faults (`blind_solver_answer_mismatch: 7`, `schema_invariant_error: 6`, `near_duplicate_detected: 3`), preserving **`100%` (`1.0000`) verified math correctness** on every qualified output.

---

## 4. Ground Truth & Split Isolation Verification

- **Ground-Truth Parser**: Validated against `D:\workshop\vce-exam-classifier\tests\groundtruth\validation.txt` (`20` papers, `336` questions parsed and validated in `tests/test_ground_truth_and_sealing.py`).
- **Automated Test Suite**: `pytest --cov=mie --cov-fail-under=95` passed (`23 passed`, `95.49%` line coverage across `3,256` statements), including Hypothesis property-based algebraic equivalence fuzzing (`tests/test_math_properties.py`).

---

## 5. `Unverified` Claims & Scope Disclosures

1. **Live Paid External LLM Generation Quality — `Unverified`**: Per project safety constraints (`MIE_ALLOW_PAID_API` unset), no external paid LLM API (`GeminiAdapter`, `OpenAIAdapter`, `AnthropicAdapter`) was invoked. Pipeline runs used `DeterministicMockProvider`.
2. **Human Teacher Subjective Quality — `Unverified`**: Pedagogical originality, exam-style phrasing nuance, and cohort difficulty calibration by human VCE teachers have not been evaluated in live classroom trials.
3. **Unseen Blind-Test Evaluation — Intentionally Sealed**: External blind-test corpora (`holdout_sealed`, `blind_external_sealed`) remain strictly sealed inside `SealedEvaluationEngine` and were never inspected or tuned against.

# ADR-002: Domain-Aware Symbolic + Numerical Math Verification Engine

## Status
Accepted (Verified on 200-Case VCE Math Verification Benchmark)

## Context
The baseline system verifies generated questions using KaTeX syntax rendering (`latexProblems`), 51-point `math.js` plot checks (`checkFigure`), string normalization (`sameAnswer`), and an LLM self-judge (`COMPARE_SCHEMA`). This leads to silent mathematical errors on domain restrictions (e.g., $\ln(x^2)$ vs $2\ln(x)$), equivalent algebraic/trigonometric forms, calculus antiderivatives, probability distributions, and interval solution sets.

## Decision
Implement a 4-valued epistemic verification engine (`mie.math_engine`) combining a bounded **VCE LaTeX/OMML AST parser** with **SymPy** symbolic reasoning and 50-digit `mpmath` interior-domain sampling:
- `PROVED_CORRECT`: Symbolic proof + domain agreement.
- `PROVED_INCORRECT`: Explicit domain mismatch, symbolic contradiction, or numeric counterexample.
- `NUMERICALLY_PLAUSIBLE_UNPROVED`: High-precision sampling passes at interior points, but symbolic simplification did not close within latency budget.
- `UNVERIFIABLE`: Unsupported domain/construct or parse timeout; routed to secondary verifier / teacher review.

## Alternatives Considered
1. **Pure `math.js` numerical sampling**: Fast, but cannot prove equivalence, misses removable discontinuities/domain holes, and cannot solve symbolic calculus/ODE/equation sets.
2. **LLM-as-a-Judge**: Unacceptable hallucination rate and non-deterministic; violates the rule against relying on LLM self-evaluation.

## Consequences & Observed Benchmark Summary
- Tested on the 200-case VCE verification benchmark (`benchmarks/bench_math_engines.py`) spanning 120 equivalence cases, 30 derivatives, 20 definite integrals, and 30 equation/inequality solution sets:
  - **`MathVerificationEngine`**: `200 / 200` verified (`0` unverifiable), **`1.0` (`100.0%`) accuracy**, **`0` false positives**, **`0` false negatives**; latency `p50 = 13.9 ms`, `p95 = 82.3 ms` (`<= 500 ms` SLO), `p99 = 4526.11 ms`.
  - **Naive 5-Point Numeric-Only Equivalence Baseline (`_baseline_numeric_only_equiv`, 120 equivalence cases)**: **`0.8667` (`86.67%`) accuracy**, **`16` false positives on domain traps** (such as $\ln(x^2)$ vs $2\ln(x)$, $\frac{x^2-9}{x+3}$ vs $x-3$, $\sqrt{x^2}$ vs $x$, and $\log(xy)$ vs $\log(x)+\log(y)$).
- Detailed QA pipeline & verification metrics are recorded in `docs/reports/MATH_ACCURACY_REPORT.md`.
- Rollback: Legacy `localChecks` in `index.html` remains untouched; API callers can degrade gracefully to `UNVERIFIABLE` flagging.

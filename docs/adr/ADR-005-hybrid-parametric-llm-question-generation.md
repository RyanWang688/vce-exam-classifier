# ADR-005: 17-Stage Hybrid Parametric-Symbolic & Multi-Verifier Generation Pipeline

## Status
Accepted

## Context
The baseline `generateQuestion` loop in `index.html` performs a single LLM draft + naive `localChecks` + LLM self-compare (`independentCheck`), with a 2-attempt retry. Mathematical correctness depends heavily on LLM arithmetic accuracy.

## Decision
Implement a 17-stage pipeline (`AutonomousGenerationPipeline`) that:
1. Grounds generation in retrieved active memory rules (`rule_versions`) and non-leaking exemplars.
2. Uses SymPy-backed **Parametric Math Synthesis** (`ParametricMathSynthesizer`) wherever exact symbolic/numeric constraints can be solved deterministically, restricting the LLM to pedagogical framing and human-readable wording (or verifying LLM-authored math through the full symbolic/numeric `MathVerificationEngine` + independent blind solver).
3. Enforces near-duplicate interception (`>= 99.5%`), VCAA taxonomy bounds, figure-to-formula/anti-leak validation, targeted root-cause repair, and strict staging in `PENDING_TEACHER_REVIEW` prior to production promotion.

## Consequences
- Eliminates unverified AI questions from production banks and provides per-stage observability (`GenerationRunTrace`).
- Benchmarks comparing single-prompt vs retry vs 17-stage hybrid pipeline will be documented in `docs/reports/`.

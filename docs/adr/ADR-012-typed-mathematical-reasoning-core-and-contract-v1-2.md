# ADR-012: Typed Mathematical Reasoning Core, Strict Proof Separation, and Contract v1.2 Compatibility

## Status
Accepted (Phase IV-C)

## Context
Phase IV-B exposed four coupled architectural flaws in `engine/src/mie/math_semantic/` and `engine/src/mie/math_engine/`:
1. **Representation / CAS / Evaluation Coupling**: `parse_to_canonical_ir()` overwrote `CanonicalMathIR.cleaned_latex` with Python SymPy input strings (`Eq(y, ...)`, `Interval.open(-oo, 6)`), and `MathVerificationEngine.verify_equivalence()` re-parsed raw strings directly via `parse_math_expression()` instead of consuming typed `CanonicalMathIR`. This caused `509 / 514` non-proved self-equivalence cases on `1,200` parsed formulas and forced downstream stages to re-parse strings repeatedly.
2. **Ungrounded Real Assumptions & Loss of Binding/Precision**: Variables defaulted to `real=True` regardless of mathematical evidence, bound dummy variables (`dx`, `\sum_k`, `\{x : P(x)\}`) were indistinguishable from free parameters, and decimal/approximate relations (`\approx`) collapsed into exact floats.
3. **Brittle Lexical / Regex Parsing Borders**: `\mathrm{f}'(3)` became `(f)'(3)`, nested integral limits (`\int_{e^3}^{e^4}`) failed non-balanced regexes, grouping `[...]` became Python `list` subscripts, and PDF Symbol-font OCR corruption (`f:R"R`, `0\#x\#r`) fell into `SANDBOX_SAFETY_BLOCK` instead of `OCR_OR_FONT_ENCODING_CORRUPTION`.
4. **Retrieval Channel Blindness**: `Adaptive-MathIR` turned off `Dense-SVD` whenever any LaTeX symbol appeared, retained LaTeX command names (`frac`, `int`, `mid`) inside `core_terms`, did not index typed `CanonicalMathIR` nodes, and falsely applied a `0.08x` derivative-vs-integral veto on multi-part calculus problems.

Simultaneously, Claude's Round 48 introduced a spatial Layer B prototype and `docs/handoff/contract-v1.2-proposal.md` requiring 9-part separation of stable location identity (`source_anchor` / `occurrence_id`) from mutable extraction content (`content_fingerprint`) and semantic structure (`structural_fingerprint`).

## Decision
1. **In-Place Typed Extension of `CanonicalMathIR` v2 (No Duplicate v3 Pipeline)**:
   - Extend [ir.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_semantic/ir.py) with `MathValueType`, `AssumptionOrigin` (`explicit | inferred_from_operator | unknown`), `VariableBinding` (`free | bound_integral | bound_sum | bound_limit | bound_set_builder | function_arg | parameter`), `bound_variables`, `variable_bindings`, `numeric_precision`, and `conversion_warnings`.
   - Keep `CanonicalMathIR.cleaned_latex` strictly as cleaned source LaTeX, storing SymPy lowering text in `metadata["sympy_input_expr"]`.
   - Default unconstrained general symbols to `AssumptionOrigin.UNKNOWN` (`assumptions=["unconstrained"]`) unless explicit set/domain declarations (`\in \mathbb{R}`, `\to \mathbb{R}`, `\in \mathbb{C}`) or order relations (`<, \le, >, \ge`) justify `REAL_SCALAR`/`COMPLEX_SCALAR`.
2. **Strict Proof Routing via Typed IR (`verify_ir_equivalence`)**:
   - Upgrade [verifier.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/math_engine/verifier.py) with `VerificationFailureReason` and `verify_ir_equivalence()` handling function domain mismatches, set/interval/set-builder equivalence, logical `Or`/piecewise equivalence, alpha-normalized bound integral limits, multivariate equation proportionality, complex conjugate checks, and uninterpreted function abstention — preserving strict AST/complexity/timeout sandboxing.
3. **Contract v1.2 Compatibility & Snapshot Determinism**:
   - Extend `FormulaEvidenceRecord` in [schemas.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/schemas.py) and [claude_contract.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/claude_contract.py) with backward-compatible optional fields (`occurrence_id`, `source_anchor`, `content_fingerprint`, `structural_fingerprint`, `localisation`, `extraction_meta`, `semantic_version`, `verification_version`, `bound_content_fingerprint`, `evidence_stale`) while preserving v1.0/v1.1/legacy-v2 behavior and fail-closed admission (`source_fidelity.status == "verified"`).
   - Add `export_dev_snapshot_manifest()` in [storage.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/data/storage.py) so future `production` growth cannot silently drift `dev` evaluations.
4. **Typed Multi-Channel Retrieval Routing**:
   - Keep `Dense-SVD` active across `CONCEPT_METHOD`, `MIXED_CONCEPT_FORMULA`, and `FORMULA_STRUCTURAL` intents in [engine.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/retrieval/engine.py), strip TeX commands from `core_terms`, emit `CanonicalMathIR` typed index tokens in [math_features.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/retrieval/math_features.py), and remove the harmful integral-vs-derivative veto.

## Consequences
- **Positive**: Eliminates the 509-case verifier double-parsing bottleneck cleanly; raises authentic real-corpus formula understanding and retrieval relevance through general structural fixes rather than per-paper rules; establishes full v1.2 readiness with zero modifications to `vce-exam-classifier`.
- **Trade-offs**: Indexing typed `CanonicalMathIR` tokens adds ~1–2s to offline index build for 3k–9k questions; mitigated by bounded per-question formula caps (`[:6]`) and preserving Schema v4 without database migration churn.

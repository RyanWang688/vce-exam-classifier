# ADR-013: Constraint-Preserving Mathematical Reasoning, Multi-Subject Domain Boundary, and Stage-2 Mathematical Relevance Reranking

## Status
Implementation under evaluation (Phase IV-D, building on `cf4dd28b9b6412d409f051194874fac678af35af`)

## Context
Phase IV-C established typed `CanonicalMathIR` v2.2 (`MathValueType`, `AssumptionOrigin`, `VariableBinding`), eliminated false-positive proofs on the 151-item VCE counterexample suite (`decided_accuracy = 1.0`, `0 FP`, `0 FN`), and lifted candidate `PoolRecall@60` on the 64-query stratified `dev` retrieval benchmark to `98.12%` (`Top-10 = 56.82%`).

Forensic auditing at the start of Phase IV-D identified four root-cause architectural gaps:
1. **Silent Constraint Loss & Split Truth (`condition_retention_rate = 75.86% = 44/58`)**:
   - `CanonicalMathIR` lacked a unified `MathConstraint` provenance ledger. Implicit preconditions cancelled during SymPy `parse_expr(..., evaluate=True)`—such as removable singularities (`\frac{x(x-3)}{x-3} -> x`), cancelled exponential-logarithms (`e^{\ln(x)} -> x`), even-root non-negativity (`\sqrt{u} -> u \ge 0`), inverse-trig domains (`\arcsin(u) -> -1 \le u \le 1`), and tangent/secant poles—were recovered only by ad-hoc regexes inside `MathVerificationEngine` rather than preserved on `CanonicalMathIR`.
   - `_collect_bindings_and_assumptions` checked legacy S-expression prefixes `(Lt ` / `(Le ` instead of `LessThan` / `StrictLessThan`, leaving standalone inequalities as `unconstrained`; multi-variable comma clauses (`z_1, z_2 \in \mathbb{C}`) and set-builder conjunctions (`\{x : x \in \mathbb{R}, x \ne 2\}`) failed clause splitting; piecewise branch guards were not surfaced in the constraint ledger.
2. **Undifferentiated Proof Equivalence Semantics**:
   - `VerificationResult` did not explicitly separate *expression equivalence*, *function equivalence* (domain + codomain + rule), *solution-set equivalence* (accounting for denominator poles and radical extraneous roots), and *conditional equivalence* under explicit side-constraints.
3. **Pool@60 (`98.12%`) to Top-10 (`56.82%`) Retrieval Ranking Bottleneck**:
   - Stage-1 RRF fused BM25, Dense-SVD, MathAST, and KG rank reciprocals without an explicit Stage-2 task/constraint reranker. Unconditional `\Pr(X=k)` questions lacked `uncond_prob` polarity flags and intruded into conditional probability Top-10; single-concept matches (`derivative` without `stationary`) outranked multi-concept conjunctions; generic complex algebra (`z`) outranked Argand/polar/modulus/conjugate items.
4. **Future Multi-Subject Extensibility (VCE Physics, Chemistry)**:
   - Core mathematical representations (`CanonicalMathIR`, `MathConstraint`, `units`) and symbolic verification must stay decoupled from VCE Mathematics curriculum taxonomy (`mie.vcaa`, `mie.knowledge_graph`) so future physical quantities, units, and dimensional constraints can plug in without rewriting the reasoning core.

## Decision
1. **In-Place Constraint Provenance Ledger on `CanonicalMathIR` v2.2 (`mie.math_semantic.ir`, `parser`)**:
   - Add `ConstraintKind` and `MathConstraint` (`kind`, `origin`, `condition_latex`, `canonical_sexpr`, `variables`, `preserved_in_lowering`) as `constraints: list[MathConstraint]` on `CanonicalMathIR`, preserving 100% backward compatibility with `domain_str` and `domain_constraints`.
   - Extract both explicit constraints (signature domains, comma/quad side-conditions including multi-symbol `z_1, z_2 \in \mathbb{C}`, set-builder predicates, piecewise branch guards, interval bounds) and operator-inferred preconditions (`denominator_nonzero`, `removable_singularity`, `log_positive`, `even_root_nonnegative`, `inverse_trig_bounds`, `trig_pole_exclusion`) *before* SymPy simplification can erase them.
2. **Four-Mode Constraint-Preserving Verification (`mie.math_engine.verifier`)**:
   - Add `ProofEquivalenceMode` (`EXPRESSION_EQUIVALENCE`, `FUNCTION_EQUIVALENCE`, `SOLUTION_SET_EQUIVALENCE`, `CONDITIONAL_EQUIVALENCE`) and `constraint_audit` fields on `VerificationResult`.
   - Route `verify_ir_equivalence` through the unified `CanonicalMathIR.constraints` ledger, enforcing pole/extraneous-root exclusion in `SOLUTION_SET_EQUIVALENCE` (e.g., `\frac{x^2-1}{x-1}=0` -> `\{-1\}` vs `x^2-1=0` -> `\{-1, 1\}`; `\sqrt{x+2}=x` -> `\{2\}` vs `x+2=x^2` -> `\{-1, 2\}`), signature domain/codomain equality in `FUNCTION_EQUIVALENCE`, and conservative `UNVERIFIABLE` abstention whenever symbolic proof cannot close.
3. **Deterministic CPU Stage-2 `MathRelevanceReranker` (`mie.retrieval.reranker`)**:
   - Keep existing FTS5, Dense-SVD, and MathAST indexes unchanged.
   - Rerank the Stage-1 `Pool@60` candidates using five interpretable, zero-API-cost signals: (a) solve-target / task alignment, (b) IDF-weighted multi-concept synonym-group conjunction, (c) `CanonicalMathIR` structural & constraint alignment, (d) symbol-only confounder suppression (including strict `\Pr(... \mid ...)` vs unconditional `\Pr(...)` separation), and (e) optional MMR diversity.
4. **Domain-Agnostic Core vs Curriculum Layer Separation**:
   - Keep `mie.math_engine` and `mie.math_semantic` free of VCE Mathematics syllabus assumptions; normalize physical unit suffixes (`\text{ms}^{-2}`, `\mathrm{cm}^3/\mathrm{s}`) into `CanonicalMathIR.units` without introducing speculative Physics engines in Phase IV-D.

## Implementation review

The stage-two reranker is opt-in. The frozen evaluation's historical Recall@10 divides by min(10, relevant count). Its pool metric also caps the denominator at 10. The IV-D audit additionally records ordinary recall against all relevant documents and the per-query top-ten ceiling. Query labels come from eight lexical family predicates. Independently judged retrieval results are recorded separately.

The verifier compares effective scalar domains and exact branch supports. A retained predicate records its origin, variables and whether lowering cancelled it. Identical fully parsed IR objects use reflexivity. The self-comparison benchmark consequently measures identity handling, including refusal for incomplete fragments. Independent pairs exercise the reasoning path.

For univariate real piecewise proofs, the verifier reads the original ordered cases using the same row parser as the LaTeX parser. It intersects operator preconditions with the selected branch region before comparing effective domains. A selected branch still takes precedence if its rule is undefined at a point. The original rows preserve these distinctions when lowering merges the branches or cancels a denominator.

Revoked, superseded, stale and conflicting formula evidence vetoes question admission, including for a question carrying an earlier verified verdict. Successful IR parsing cannot supply a missing semantic review. The consumer retains candidate producer metadata for audit. Real v1.2 integration awaits a versioned producer dev export.

The measurements, remaining limitations and release gates are recorded in the Phase IV-D handover report. Latency and domain retention depend on the benchmark population and are measured separately.

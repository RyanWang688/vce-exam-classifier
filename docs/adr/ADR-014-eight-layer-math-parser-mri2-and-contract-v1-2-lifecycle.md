# ADR-014: Eight-Layer Semantic Parser, Physics-Ready QuantitySpec IR, MRI 2.0 Retrieval, and Contract v1.2 Lifecycle Propagation

## Status
Accepted on `feature/mathematical-intelligence-engine` (Phase V-A, building on Phase IV-D `eb8cbb8`).

## Context
Phase IV-D (`ADR-013`) established the unified `MathConstraint` ledger on `CanonicalMathIR`, four-mode equivalence semantics, and opt-in Stage-2 reranking. However, four structural bottlenecks limited genuine mathematical intelligence across parsing, symbolic verification, mathematical retrieval, and cross-engine synchronization:

1. **Undifferentiated Parser Conditioning & Non-Math Refusal**:
   - Presentation-only LaTeX wrappers (leaked MC option prefixes `C.\quad`, phantom spacing `\hphantom`, `\overset` annotations, outer equation parentheses `(z = 1.96)`, Unicode math operators `²³±→↦⇒≤≥≠`, norm bars `||...||`, vector dot periods `\mathbf{c}.\mathbf{i}`, standalone physical units `\text{ms}^{-1}`) were handled ad hoc rather than through explicit evidence-preserving stages.
   - Four standalone unit forms were blocked alongside four genuinely invalid/corrupted strings in the IV-C → IV-D transition. Meanwhile, over 75% of unparsed items in the frozen R45 export traced to upstream PDF/OCR corruption or torn glyph fragments that must never be guessed.
2. **9 Symbolic Proof Abstentions (`142 / 151`)**:
   - Un-evaluated closed-form `sp.Derivative` terms, definite-integral alpha-renaming / orientation reversal / Chasles interval additivity, simultaneous `\begin{cases}` linear systems, multivariate polynomial inequality traps, and shifted half-line log domain comparisons `(a, \infty)` / `(-\infty, b)` conservatively abstained despite being symbolically decidable.
3. **Retrieval Synonym & Structural Representation Gap**:
   - Literal lexical matching missed VCE textbook/curriculum paraphrases (e.g., *strips with sloping upper edges* ↔ *trapezoidal rule*, *secant slope* ↔ *average rate of change*), confounded primary-stem targets with tangential sub-part mentions, conflated forward vs inverse statistical/numerical operation directions, and treated formula similarity as flat tokens without alpha-normalized sub-expression AST skeletons.
4. **Cross-Engine Contract v1.2 Occurrence Lifecycle Propagation**:
   - Upstream Claude v1.2 exports emit structured `content_fingerprint` (`{"value": ..., "scorer_version": ...}`) and `events` streams (`corrected`, `withdrawn`, `inserted`) anchored by `occurrence_id`. Downstream MIE admission and serving indexes needed deterministic fail-closed invalidation without full index rebuilds.

## Decision

1. **Explicit 8-Layer Mathematical Semantic Parsing Pipeline (`mie.math_semantic.layers`, `diagnostics`, `parser`, `ir`)**:
   - **Layer 1 (`run_layer1_source_evidence`)**: Inspects upstream `renders=False`, `structure-damaged` / `revoked`, and `glyph_uncertainty` flags; unwraps clean presentation wrappers and leaked MC option labels (while refusing bare labels without payload) and strips trailing equation sentence periods without corrupting decimals.
   - **Layer 2 (`run_layer2_lossless_tokenization`)**: Losslessly canonicalizes Unicode operators, dot products, and Euclidean norms, and extracts standalone (`UNIT_SPEC`) and compound-rate (`QUANTITY_WITH_UNIT`) expressions into `QuantitySpec` (`magnitude_sexpr`, `unit_raw`, `canonical_unit`, SI base dimension vectors `{"L", "M", "T", "Theta", "angle"}`, and `si_scale_factor`).
   - **Layers 3–8**: Structural grammar (`EQUATION_SYSTEM`, `\begin{array}`, split matrices, subscripted/overdot functions, interval validation, `\setminus` brace fix), typed `MathASTNode`, canonical S-expression + `extract_subexpression_skeletons`, `MathConstraint` provenance, bounded CAS lowering with `_contains_uncalled_callable`, and `compute_layer_status_ledger` separating syntax, structure, semantics, constraints, and evidence readiness.
2. **Symbolic Proof Engine Closure (`mie.math_engine.verifier`)**:
   - Evaluate closed-form `sp.Derivative` prior to comparison.
   - Canonicalize finite 1D definite integrals via formal antiderivative 0-chain algebra `F_body(hi) - F_body(lo)` (strictly excluding improper `oo` / `-oo` bounds, which remain `UNVERIFIABLE`).
   - Solve and compare simultaneous linear `\begin{cases}` equation systems via `sp.linsolve` and compare against coordinate tuple solutions.
   - Refute non-equivalent multivariate polynomial equations with constructive rational-anchor witnesses.
   - Substitute shifted positive/negative coordinates (`x = a + _p`, `x = b - _p`) for half-line log/radical proofs, retain cancelled variable names for pole checks, and compare `QuantitySpec.canonical_unit` before defaulting to `units`.
3. **Mathematical Relevance Intelligence 2.0 (`mie.retrieval.math_features`, `reranker`, `engine`)**:
   - Extract alpha-invariant `sub_skel:*` sub-expression skeletons (up to 8 substantive blocks), `ir_ckind:*` constraint tags, a 29-node `concept:*` hierarchy (requiring explicit probability cues before emitting `concept:cond_prob`), and a 10-node `op_intent:*` forward/inverse operation-direction classifier.
   - Apply BM25F-style primary-stem zone weighting (`_stem_tags`, `_stem_tasks`, `_has_stem`), expand `rerank_pool = 120`, and promote `RetrievalQuery.enable_math_reranker: bool = True` as default after verifying consistent gains across both the frozen `64`-query / `6`-query benchmarks and an independent `128`-query disjoint-paper Dev suite (`enable_math_reranker=False` remains supported for ablation/comparison).
4. **Cross-Engine Contract v1.2 Lifecycle Propagation (`mie.data.claude_contract`, `mie.retrieval.engine`)**:
   - Support v1.2 dict fingerprints (`_normalize_fingerprint`) and propagate formula `revoked` / `evidence_stale` / `candidate_conflict` vetoes to question-level `retrievable=False`, `admitted_for_generation=False`, and `UsagePermissionTier.ARCHIVE_ONLY`.
   - Implement `apply_contract_v12_events` to replay `withdrawn`/`revoked`, `corrected` (`reparse_corrected_ir=False` fail-closed staleness vs explicit `reparse_corrected_ir=True` re-binding), and `inserted` events across SQLite and live index eviction (`invalidate_occurrence`, `invalidate_questions`, `sync_question`).

## Consequences
- Every parse stage emits explicit ledger booleans preventing upstream scan/OCR corruption from polluting semantic parse or retrieval gates while remaining 100% deterministic (`0` paid external API calls).
- Physics and Chemistry extensions can attach new SI unit entries to `_UNIT_DIMENSION_TABLE` without rewriting core IR, AST, or verification logic.
- Full upstream v1.2 re-extraction of legacy corrupted scans and an external VCE teacher retrieval gold standard remain prerequisites before moving the production release gate from `HOLD`.

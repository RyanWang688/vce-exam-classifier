# ADR-007: Query-Adaptive Mathematical Knowledge Retrieval Replacing Static 3-Channel RRF

## Status
Accepted (Phase IV — Supersedes static RRF defaults in ADR-003)

## Context
Phase III's 50-template hard confounder benchmark (with `8,610` real `Dev+Val` questions) showed static `Hybrid-RRF-MMR` (`Recall@10 = 0.82`) **underperforming `BM25-Only` (`0.86`)**, while 64-dim TF-IDF + TruncatedSVD (`Dense-SVD-Only`) degraded to `0.52 Recall@10` with `0.75` hard-negative rejection. Root-cause profiling identified three causes:
1. FTS5 `build_fts_query` emitted loose `OR`-synonym clauses, allowing single-token overlaps in unrelated questions to outrank queries matching all core concepts (e.g., `"Cubic polynomial derivative stationary point"`).
2. Generic character 3-grams (`m3:*` like `\int_0`) flooded inverted-index overlap scoring and drowned out sign/operator polarity (`e^{2x}` vs `e^{-x}`, `\mid` conditional binomials).
3. Static fusion applied Dense-SVD across all queries—including conceptual queries with zero formulas—allowing random SVD confounder collisions to displace exact matches.

## Candidates Considered
1. **Keep static 3-channel RRF and tune magic constants further**: Brittle, fails conceptually across query types, preserves character 3-gram & SVD dilution.
2. **Adopt `BM25-Only` everywhere**: Simple and strong on prose queries (`0.86`), but collapses on formula-sensitive queries when LaTeX syntax varies or hard negatives share identical prose words with opposite math polarity (`e^{2x}` vs `e^{-x}`, `\frac{dy}{dx} = axy` vs Euler `h=0.1`).
3. **Query-Adaptive Mathematical Retrieval (`AdaptiveMathRetrievalEngine`)**:
   - Indexes explicit verbalized `CanonicalMathIR` semantic tokens + Knowledge Graph strategy tags alongside clean prose inside SQLite FTS5.
   - Separates high-precision `ir:*` / `ast:*` operator-polarity signatures from low-weight character 3-grams.
   - Classifies query intent (`FORMULA_STRUCTURAL` vs `CONCEPT_METHOD` vs `FACET_ONLY`), scores **Core-Term Coverage** deterministically, activates Knowledge Graph strategy bridging, and applies a **Stage-2 Exact Polarity & Task Veto Reranker** on top candidates.

## Decision
Adopt **Option 3** (`mie.retrieval`), keeping `LocalSVDEmbeddingProvider` strictly as an optional weak tie-breaker for prose paraphrasing (`<= 0.10` only on pure concept queries when core lexical ties occur) and completely disabling it when exact formula polarity governs relevance. If a simpler channel (`BM25-CoreCoverage`) beats a complex channel on any query class in ablation, dynamic routing routes that class to the simpler winner.

## Consequences
- **Positive**: Eliminates confounder dilution while preserving sub-200 ms `P95` latency at 100k scale and achieving decisive gains over `BM25-Only` on both formula polarity traps and conceptual VCE queries.
- **Trade-off**: Rebuilding the index extracts `CanonicalMathIR` signatures (~3–5s for 25k questions using fast regex + bounded structural pass, well within offline index build budgets).

## Rollback Plan
`HybridMathRetrievalEngine.search` preserves existing `enable_bm25`, `enable_ast`, `enable_dense` flags and can fall back to `BM25-CoreCoverage` via `enable_adaptive_routing=False`.

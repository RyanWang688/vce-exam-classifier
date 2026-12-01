# ADR-003: Hybrid Mathematical Retrieval (FTS5 BM25 + MathAST + Dense SVD + RRF/MMR)

## Status
Accepted (Verified on 10k Real Dev+Val and 100k Scale Benchmarks)

## Context
Existing search (`searchScore` in `index.html`) strips LaTeX into plain words and scans all records in browser RAM. Mathematical retrieval fails when symbols/operators determine meaning (e.g., `\int x e^{2x} dx` vs `\int x e^{-x} dx`, or conditional probability `Pr(X >= 2 | X >= 1)`).

## Decision
Implement a 3-channel hybrid retrieval engine in SQLite + NumPy/SciPy:
1. **Channel 1**: SQLite FTS5 BM25 over weighted lexical fields (`topic`, `stem+parts`, `math_tags`, `skill`) using a `top_fts` CTE joined on `questions.rowid`.
2. **Channel 2**: Structural MathAST n-gram (`m3:*`) & domain-motif tokens (`ast:*`) via inverted index with rarest-tag-first pruning.
3. **Channel 3**: L2-normalized 96-dim TruncatedSVD dense semantic embeddings (fit on up to 5,000 sampled documents, with pluggable `EmbeddingProviderPort`).
Combine via **Reciprocal Rank Fusion ($k=60$)**, quality-tier reranking, and **MMR** diversity + `content_hash` deduplication after strict SQL/in-memory facet & split-isolation pre-filtering.

## Alternatives Considered
1. **BM25-Only**: Fast, misses structural formula intent and semantic paraphrases.
2. **Dense-Embedding-Only**: Poor exact-symbol/notation precision; external embedding APIs add network latency and cost.

## Consequences & Observed Benchmark Summary
- Tested on **8,610 real Dev+Val questions** padded to **10,000** (`indexed_count = 9,493` after `content_hash` dedupe) and **100,000** (`indexed_count = 99,493`), strictly excluding `holdout` / blind-test splits, after adding Migration v2 deferred-payload covering indexes (`idx_q_ordered_filter`, `idx_q_tenant_ordered`):
  - **10k (`index_build_ms = 5,729.76 ms`, `sql_filter_p95_ms = 6.84 ms`)**: `BM25-Only` (`Recall@10=0.87`, `MRR=0.8083`, `NDCG@10=0.8298`, `P95=31.97 ms`), `AST-Only` (`Recall@10=0.74`, `P95=7.25 ms`), `Dense-SVD-Only` (`Recall@10=0.69`, `P95=3.33 ms`), **`Hybrid-RRF-MMR`** achieved **`Recall@10=0.96`, `Precision@10=0.96`, `MRR=1.0000`, `NDCG@10=0.9703`** (`P50=22.81 ms`, `P95=32.87 ms`, `P99=33.43 ms`).
  - **100k (`index_build_ms = 21,967.58 ms`, `sql_filter_p95_ms = 5.38 ms`)**: `BM25-Only` (`Recall@10=0.80`, `P95=131.68 ms`), `AST-Only` (`Recall@10=0.77`, `MRR=0.9000`, `P95=19.73 ms`), `Dense-SVD-Only` (`Recall@10=0.69`, `P95=4.74 ms`), **`Hybrid-RRF-MMR`** achieved **`Recall@10=0.92`, `Precision@10=0.92`, `MRR=1.0000`, `NDCG@10=0.9395`** (`P50=90.57 ms`, **`P95=109.87 ms`**, `P99=110.49 ms`).
- Rollback: Every channel is independently toggleable via `RetrievalQuery` (`enable_bm25`, `enable_ast`, `enable_dense`); Migration v2 indexes are reversible via `MigrationRunner.rollback_to(1)`.

# Performance, Retrieval Quality & 1M Scaling Report

## 1. Test Environment & Workload Scope

- **OS / Platform**: Windows (`win32`)
- **CPU**: `11th Gen Intel(R) Core(TM) i7-11800H @ 2.30GHz` (8 cores / 16 logical processors)
- **RAM**: `31.7 GB`
- **Runtime**: CPython `3.13.18`, SQLite `3.53.1` (WAL mode + FTS5 + Migration v2 covering indexes), `SymPy 1.14.0`, `NumPy` + `SciPy`
- **Real Corpus Isolation**: Retrieval benchmarks loaded `8,610` real VCE questions strictly from `dev` and `val` splits (`split-2026-12-01-v2.json`), excluding all `holdout_sealed` and `blind_external_sealed` papers, and scaled deterministically via `bench_retrieval.py` to `10,000` (`indexed_count = 9,493` unique) and `100,000` (`indexed_count = 99,493` unique) questions.

---

## 2. SLO Compliance Scorecard

| Operation | Target SLO | Observed @ 10k | Observed @ 100k | Status |
|---|---|---|---|---|
| Structured SQL Filter (`query_questions`) | `P95 <= 200 ms` | **6.84 ms** | **5.38 ms** | **PASS** |
| Keyword BM25 Search (`FTS5` via `top_fts` CTE) | `P95 <= 300 ms` | **31.97 ms** | **131.68 ms** | **PASS** |
| Hybrid Retrieval (`BM25 + AST + SVD + RRF + MMR`) | `P95 <= 1,000 ms` | **32.87 ms** | **109.87 ms** | **PASS** |
| Symbolic + Numeric Math Verification (`200` cases) | `P95 <= 500 ms` | **82.30 ms** (`P50=13.90 ms`) | — | **PASS** |
| Cached Memory Context Read (`200` warm calls) | `P95 <= 50 ms` | **0.0055 ms** (`P50=0.0031 ms`) | — | **PASS** |

---

## 3. Retrieval Quality & Latency Benchmarks (`bench_retrieval.py`)

### A. 10,000-Question Bank (`real_dev_val = 8,610`, `synthetic = 1,390`, `indexed = 9,493`, `index_build = 5,729.76 ms`)

| Channel / Mode | Recall@10 | Precision@10 | MRR | NDCG@10 | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `BM25-Only` | 0.8700 | 0.8700 | 0.8083 | 0.8298 | 21.12 | 31.97 | 32.31 |
| `AST-Only` | 0.7400 | 0.7400 | 0.8000 | 0.7535 | 3.28 | 7.25 | 7.36 |
| `Dense-SVD-Only` | 0.6900 | 0.6900 | 0.7000 | 0.6922 | 2.67 | 3.33 | 3.74 |
| **`Hybrid-RRF-MMR`** | **0.9600** | **0.9600** | **1.0000** | **0.9703** | **22.81** | **32.87** | **33.43** |

### B. 100,000-Question Bank (`real_dev_val = 8,610`, `synthetic = 91,390`, `indexed = 99,493`, `index_build = 21,967.58 ms`)

| Channel / Mode | Recall@10 | Precision@10 | MRR | NDCG@10 | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `BM25-Only` | 0.8000 | 0.8000 | 0.7750 | 0.7771 | 72.94 | 131.68 | 134.34 |
| `AST-Only` | 0.7700 | 0.7700 | 0.9000 | 0.8003 | 11.26 | 19.73 | 19.99 |
| `Dense-SVD-Only` | 0.6900 | 0.6900 | 0.7000 | 0.6922 | 3.63 | 4.74 | 5.59 |
| **`Hybrid-RRF-MMR`** | **0.9200** | **0.9200** | **1.0000** | **0.9395** | **90.57** | **109.87** | **110.49** |

### Key Performance Optimizations Verified
1. **Migration v2 Covering Index + Deferred Payload Lookup**: Adding `idx_q_ordered_filter` and `idx_q_tenant_ordered` with `WHERE rowid IN (SELECT rowid ... ORDER BY source_id LIMIT ? OFFSET ?)` reduced 100k `sql_filter_p95_ms` from `1,398.72 ms` down to **`5.38 ms`** (~260x faster).
2. **`top_fts` CTE + `rowid` Join**: Ranking top FTS5 matches inside a bounded CTE before joining `questions` via integer `rowid` cut 100k `BM25-Only` P95 to `131.68 ms` and `Hybrid-RRF-MMR` P95 to `109.87 ms`.
3. **5,000-Doc SVD Sampling + Keyset Pagination**: Capping `LocalSVDEmbeddingProvider.fit_corpus` tokenization to `<= 5,000` documents and iterating via `rowid > ?` cut 100k `index_build_ms` to `21,967.58 ms`.

---

## 4. Symbolic Verification, Memory & Pipeline Latency

- **Math Verification (`benchmarks/bench_math_engines.py`, 200 cases)**: `p50 = 13.90 ms`, `p95 = 82.30 ms`, `p99 = 4,526.11 ms` (tail driven by nested transcendental simplification; `<= 500 ms` P95 SLO passed cleanly).
- **Persistent Memory Context Compilation (`compile_generation_context`, 200 warm calls)**: `p50 = 0.0031 ms`, `p95 = 0.0055 ms`, `p99 = 0.0105 ms`, `max = 0.0516 ms` (LRU rule cache keyed by DAG rule-version epoch).
- **End-to-End 17-Stage Generation Pipeline (`vce_bench_v1`, `DeterministicMockProvider`)**:
  - `Hybrid-17Stage-Pipeline` (`mock-pro-v1`): `p50 = 143.36 ms`, `p95 = 316.25 ms`, `p99 = 341.05 ms` (includes SymPy parametric synthesis, hybrid retrieval check, blind verification, duplicate check, and repair budget).
  - *Note*: Live paid external LLM network round-trip latency is **Unverified** because `MIE_ALLOW_PAID_API` remained unset.

---

## 5. Architecture Path to 1,000,000+ Questions

Because `HybridMathRetrievalEngine` depends on repository and embedding ports rather than SQLite internals directly:
1. **Vector Channel (`EmbeddingProviderPort`)**: Replace in-memory `np.ndarray` (`100k x 96 x 4B ~ 38 MB`, vs `~384 MB` at 1M) with **PostgreSQL `pgvector` HNSW** or **FAISS `IVF-PQ`** sharded by `subject`.
2. **Lexical & Structured Channel**: Migrate `SQLiteQuestionRepository` to **PostgreSQL partitioned tables** (partitioned by `subject` / `split_set`) with GIN `tsvector` + keyset cursors for `O(1)` deep pagination.
3. **Horizontal Math Verification Pool**: Run `MathVerificationEngine` statelessly across worker processes behind an async queue for long-running generation jobs while serving sub-100ms `/v1/verify/equivalence` and `/v1/questions/search` requests synchronously.
